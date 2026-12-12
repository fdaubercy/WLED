"""Serveur de l'outil « Build et téléversement » WLED (port 7813) : compiler, téléverser par câble ou par le réseau, sauvegarder.

Lancement depuis la racine du depot : python -m outils_wled.outils.build.build_web [--http 7813] [--local] [--sans-navigateur]
L'annuaire (port 7810) le lance ; la console affiche le lien. Regle d'acces : acces_web.py (ce PC sans jeton, autre appareil avec le jeton).
Les actions s'enchainent dans build_serie.Serie ; ici, seulement le serveur HTTP. Multi-fil : `/lancer` peut durer jusqu'a ~50 s (la requete
CIM des builds en cours), `/execution`, `/envs` et `/flux` repondent pendant ce temps.

GET :
  /            la page (build_page.PAGE)
  /envs        {envs: [champs de build_envs.Env + hote (module vu par la detection, "" sinon) + port_memorise (dernier COM utilise)],
               ports: [{port, description}], derniers: contenu de derniers.json} ; detection gardee DUREE_CACHE s
  /execution   {en_cours, numero (dernier evenement de la serie)} ; l'annuaire ne lit que en_cours
  /flux        evenements de la serie en SSE, rejoues depuis `Last-Event-ID` ou `?depuis=n` ; un n plus grand que le dernier (outil
               redemarre) repart de 0 ; `: veille` toutes les VEILLE s quand rien n'arrive (detecte un onglet ferme)
  /sortie      ?env=<env>&octet=<n> : suite de la sortie de pio de l'env pour le dernier lancement accepte, lignes entieres, au plus
               MAX_SORTIE octets : {texte (sans ANSI), octet (position suivante), reste, lancement} ; `lancement` change a chaque
               lancement (la page repart de 0)
  /sauvegardes ?env=<env> : {sauvegardes: [{nom, origine, date, presets}]}, la plus recente d'abord
POST (en-tete X-Build: 1, meme origine, corps JSON d'au plus 64 Ko, Content-Length valide) :
  /lancer {lignes: [{env, methode, port, hote}], actions, pins: {env: PIN}, forcer: [env]} -> {ok} ; pins et forcer facultatifs
  /arreter {immediat: bool} -> {ok}
  /sauvegarde/prendre {env} -> {sauvegarde} ; /sauvegarde/comparer {env, nom, autre} -> {ecarts} (autre vide : le module en ligne) ;
  /sauvegarde/restaurer {env, nom, pin} -> {ecarts, note} ; /sauvegarde/supprimer {env, noms} -> {supprimees}. Ces quatre routes
  prennent aussi un `hote` facultatif ; sans lui, l'adresse est celle du module vu par la detection, sinon l'ip de modules.json.
Exclusion : un lancement (de la requete des builds en cours jusqu'au depart de la serie) et une operation de sauvegarde (prendre, comparer,
restaurer, supprimer) ne se chevauchent jamais, ni avec une serie en cours : le second venu recoit 409, sans attente (un seul verrou non
bloquant). Comparer en fait partie : build_sauvegarde la tient sous son propre verrou, que la sauvegarde d'avant flash trouverait pris.
Host : un client de ce PC doit nommer 127.0.0.1, localhost ou [::1] et le port de l'outil (403 « Hote refuse » sinon, toutes les
routes) : parade au DNS rebinding, comme l'annuaire (acces_web.hote_autorise).
Statuts : PermissionError 403, LookupError 404, ValueError et TypeError 400, RuntimeError 409, autre OSError (module injoignable)
502 ; le message est rendu tel quel, jamais avec un PIN. Le PIN de /lancer et de /sauvegarde/restaurer ne sert qu'a l'appel : ni garde,
ni journalise. derniers.json (dossier de donnees de l'outil) garde les lignes et actions du dernier lancement accepte et, par env,
le dernier port COM : platformio_wled_cenv.ini n'est jamais ecrit.
Banc : outils_wled/tests/test_build_web*.py.
"""
import argparse
import contextlib
import json
import os
import re
import sys
import threading
import time
import traceback
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from outils_wled.annuaire import annuaire_presence
from outils_wled.commun import acces_web, detection, modules, serveur
from outils_wled.outils.build import build_envs, build_page, build_progression, build_sauvegarde, build_serie

PORT_DEFAUT = 7813
MAX_CORPS = 64 * 1024
MAX_SORTIE = 256 * 1024         # octets de journal au plus par reponse de /sortie
VEILLE = 15.0                   # s sans evenement avant « : veille » sur le flux
DUREE_CACHE = 10.0              # s pendant lesquelles /envs reutilise la detection des modules
CLES_LIGNE = {"env", "methode", "port", "hote"}
# Exceptions de route rattrapees et leur statut : la seule source (_repond et statut_de la lisent). PermissionError avant OSError, sa classe mere.
STATUTS = ((PermissionError, 403), (LookupError, 404), (ValueError, 400), (TypeError, 400), (RuntimeError, 409), (OSError, 502))
NOTE_RESTAURATION = "Les mots de passe Wi-Fi, MQTT et OTA et le PIN du module ne sont pas rétablis : cfg.json ne les contient pas."


def statut_de(erreur):
    """Statut HTTP d'une exception de route (voir STATUTS) ; None si elle n'en a pas."""
    return next((statut for type_, statut in STATUTS if isinstance(erreur, type_)), None)


def entier(texte, libelle):
    """Entier >= 0 ecrit en chiffres ASCII ; ValueError sinon (« ² » passerait isdigit() puis ferait echouer int())."""
    if not re.fullmatch(r"[0-9]{1,15}", texte):
        raise ValueError(f"{libelle} : un entier positif ou nul est attendu")
    return int(texte)


def lit_derniers(dossier):
    try:
        donnees = json.loads((Path(dossier) / "derniers.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return donnees if isinstance(donnees, dict) else {}


def ecrit_derniers(dossier, lignes, actions):
    """Ecrit derniers.json : lignes et actions du lancement, et `ports` (dernier COM de chaque env, qu'un lancement par le reseau
    n'efface pas). Seulement des Ligne et des noms d'actions : aucun PIN."""
    dossier = Path(dossier)
    ports = lit_derniers(dossier).get("ports")
    ports = dict(ports) if isinstance(ports, dict) else {}
    ports.update({ligne.env: ligne.port for ligne in lignes if build_envs.PORT_VALIDE.fullmatch(ligne.port)})
    dossier.mkdir(parents=True, exist_ok=True)
    provisoire = dossier / "derniers.json.tmp"
    provisoire.write_text(json.dumps({"lignes": [asdict(ligne) for ligne in lignes], "actions": actions, "ports": ports},
                                     ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(provisoire, dossier / "derniers.json")


def valide_lancement(demande):
    """(lignes, actions, pins, forcer) du corps de /lancer, ou ValueError (400) : mauvaise forme ou mauvais type. Le message ne reprend
    jamais une valeur recue (un PIN peut s'y trouver). `lance` revalide le fond et refuse par RuntimeError (409)."""
    lignes, actions = demande.get("lignes"), demande.get("actions")
    pins, forcer = demande.get("pins", {}), demande.get("forcer", [])
    if not isinstance(lignes, list) or not all(isinstance(ligne, dict) for ligne in lignes):
        raise ValueError("lignes : une liste d'objets {env, methode, port, hote} est attendue")
    if not all(set(ligne) == CLES_LIGNE and all(isinstance(v, str) for v in ligne.values()) for ligne in lignes):
        raise ValueError("lignes : chaque ligne porte exactement env, methode, port et hote, en texte")
    if not isinstance(actions, list) or not all(isinstance(a, str) for a in actions):
        raise ValueError("actions : une liste de textes est attendue")
    if not isinstance(pins, dict) or not all(isinstance(pin, str) for pin in pins.values()):
        raise ValueError("pins : un objet {env: PIN} de textes est attendu")
    if not isinstance(forcer, list) or not all(isinstance(env, str) for env in forcer):
        raise ValueError("forcer : une liste d'envs (textes) est attendue")
    return [build_serie.Ligne(**ligne) for ligne in lignes], actions, pins, forcer


def journaux_env(dossier, env, depuis):
    """Journaux de pio de `env` ecrits depuis `depuis` (heure epoch du lancement), dans l'ordre ou ils ont ete ecrits ; `depuis` infini
    (aucun lancement depuis le demarrage de l'outil) : le dernier journal de cet env. ValueError si `env` n'a pas la forme d'un env.

    Noms de build_serie.Serie._journal : <AAAAMMJJ>-<HHMMSS>-<env>-<action>[-n].log, cherches dans <dossier>/journaux/ seulement. Ordre :
    date de modification (un journal est ferme avant que le suivant ne s'ouvre), puis rang de l'action, puis n ; pas l'heure du nom,
    qui recule au passage a l'heure d'hiver. Un nouveau journal vient donc toujours apres les autres : un octet des journaux mis bout a
    bout ne change pas de place."""
    if not isinstance(env, str) or not build_sauvegarde.ENV.fullmatch(env):
        raise ValueError("nom d'env invalide")
    actions = build_progression.ACTIONS
    nom = re.compile(rf"\d{{8}}-\d{{6}}-{re.escape(env)}-({'|'.join(actions)})(?:-(\d+))?\.log")
    trouves = []
    for f in (Path(dossier) / "journaux").glob("*.log"):
        m = nom.fullmatch(f.name)
        if m:
            try:
                date = f.stat().st_mtime
            except OSError:                                # efface entre-temps
                continue
            trouves.append(((date, actions.index(m[1]), int(m[2] or 1)), f))
    trouves.sort(key=lambda x: x[0])
    if depuis == float("inf"):
        return [f for _, f in trouves[-1:]]
    return [f for (date, _, _), f in trouves if date >= depuis]


def sortie_env(dossier, env, depuis, octet):
    """Suite de la sortie de pio de `env` a partir de l'octet `octet` de ses journaux mis bout a bout (journaux_env) :
    {texte, octet (position suivante), reste (encore a lire)}. Des lignes entieres, au plus MAX_SORTIE octets par appel : une ligne en
    cours d'ecriture attend l'appel suivant, une ligne plus longue que la borne est servie en morceaux (sans couper un caractere UTF-8)."""
    plafond, lu, total = MAX_SORTIE, b"", 0
    for f in journaux_env(dossier, env, depuis):
        try:
            taille = f.stat().st_size
            if octet < total + taille and len(lu) <= plafond:
                debut = max(0, octet - total)
                with open(f, "rb") as fichier:
                    fichier.seek(debut)
                    lu += fichier.read(min(taille - debut, plafond + 1 - len(lu)))
        except OSError:                                    # efface entre-temps
            continue
        total += taille
    fin = lu[:plafond].rfind(b"\n") + 1
    if not fin and len(lu) > plafond:
        fin = plafond
        while fin and lu[fin] & 0xC0 == 0x80:
            fin -= 1
    suivant = octet + fin if octet <= total else octet
    return {"texte": build_progression.retire_ansi(lu[:fin].decode("utf-8", errors="replace")), "octet": suivant, "reste": suivant < total}


def fabrique_gestionnaire(serie, acces, racine, dossier, detecte=detection.detecte, ports=build_envs.liste_ports,
                         faux=annuaire_presence.faux_modules):
    """Gestionnaire HTTP de l'outil. `racine` : depot (platformio.ini, outils_wled/modules.json) ; `dossier` : donnees de l'outil (journaux,
    derniers.json) ; `detecte`, `ports` : detection des modules et liste des ports COM, remplacables par les bancs."""
    racine, dossier = Path(racine), Path(dossier)
    etat = {"debut": float("inf")}                         # heure du dernier lancement accepte (inf : aucun, repli sur le dernier journal)
    verrou_detecte, cache = threading.Lock(), {"t": None, "cle": None, "hotes": {}}
    exclusion = threading.Lock()                           # tenu par un lancement (jusqu'au depart de la serie) ou par une operation de sauvegarde

    @contextlib.contextmanager
    def exclusif(refus):
        """Prend `exclusion` sans attendre : RuntimeError(`refus`), donc 409, si un lancement ou une operation de sauvegarde la tient.
        `lance` fait attendre la serie ~50 s (requete des builds en cours) avant qu'`en_cours()` soit vrai : ce verrou couvre ce trou."""
        if not exclusion.acquire(blocking=False):
            raise RuntimeError(refus)
        try:
            yield
        finally:
            exclusion.release()

    def operation_sauvegarde(operation, apres):
        """`operation()` (prendre, comparer, restaurer, supprimer) hors de tout lancement : refusee avec un lancement en attente de la
        serie, une serie en cours ou une autre operation de sauvegarde."""
        with exclusif(f"un lancement ou une autre opération de sauvegarde est en cours : {apres} après"):
            if serie.en_cours():                           # un envoi et une sauvegarde sur le meme module se marcheraient dessus
                raise RuntimeError(f"un lancement est en cours : {apres} après")
            return operation()

    def hotes_detectes():
        """{env: adresse du module vu} d'apres modules.json et la detection, gardee DUREE_CACHE s ; une detection a la fois. Un module
        de modules.json prime sur un faux module rattache au meme env."""
        with verrou_detecte:
            try:
                lances = [f for f in faux() if f["env"]]    # faux modules de ce PC lances avec --env : rattaches a leur env
            except Exception:                              # noqa: BLE001 - la detection ne doit pas empecher de lister les envs
                traceback.print_exc()                      # mais elle ne tait pas son erreur, comme build_serie
                lances = []
            cle = tuple((f["hote"], f["env"]) for f in lances)   # comme l'annuaire : un faux module qui demarre ou s'arrete est vu tout de suite
            if cache["t"] is None or cache["cle"] != cle or time.monotonic() - cache["t"] >= DUREE_CACHE:
                try:
                    liste = modules.lit(racine / "outils_wled" / "modules.json")
                except ValueError:                         # fichier absent ou invalide : les envs restent listes, sans hote
                    liste = []
                try:
                    vus = (detection.rattache(detecte(liste, hotes_en_plus=tuple(f["hote"] for f in lances)), lances)
                           if lances or any(m["env"] for m in liste) else [])
                except Exception:                          # noqa: BLE001
                    traceback.print_exc()
                    vus = []
                hotes = {}
                for m in sorted(vus, key=lambda m: not m.get("connu")):     # modules connus d'abord : setdefault les fait primer
                    if m["env"] and m["hote"]:
                        hotes.setdefault(m["env"], m["hote"])
                cache.update(t=time.monotonic(), cle=cle, hotes=hotes)
            return cache["hotes"]

    def liste_envs_json():
        envs = build_envs.liste_envs(racine)               # avant la detection : un .ini illisible ne la declenche pas
        derniers = lit_derniers(dossier)
        memorises = derniers.get("ports") if isinstance(derniers.get("ports"), dict) else {}
        hotes = hotes_detectes()
        return {"envs": [{**asdict(env), "hote": hotes.get(env.nom, ""), "port_memorise": memorises.get(env.nom, "")} for env in envs],
                "ports": ports(), "derniers": derniers}

    def sortie(params):
        octet = entier(params.get("octet", ["0"])[0], "octet")
        debut = etat["debut"]
        return dict(sortie_env(dossier, params.get("env", [""])[0], debut, octet), lancement=repr(debut))

    def sauvegardes(params):
        return {"sauvegardes": build_sauvegarde.liste(serie.dossier_sauvegardes, params.get("env", [""])[0])}

    lectures = {"/envs": lambda _: liste_envs_json(), "/execution": lambda _: {"en_cours": serie.en_cours(), "numero": serie.numero},
                "/sortie": sortie, "/sauvegardes": sauvegardes}

    def env_de(demande):
        env = demande.get("env")
        if not isinstance(env, str) or not build_sauvegarde.ENV.fullmatch(env):
            raise ValueError("env : nom d'environnement invalide")
        return env

    def texte_de(demande, cle):
        valeur = demande.get(cle, "")
        if not isinstance(valeur, str):
            raise ValueError(f"{cle} : du texte est attendu")
        return valeur

    def hote_de(env, demande):
        """Adresse du module de `env` : celle de la requete, sinon le module vu par la detection, sinon l'ip de modules.json."""
        hote = texte_de(demande, "hote").strip() or hotes_detectes().get(env) or next((e.ip_liste for e in build_envs.liste_envs(racine)
                                                                                        if e.nom == env), "")
        if not hote:
            raise RuntimeError(f"{env} : adresse du module inconnue (module non détecté, sans ip dans modules.json) : la saisir")
        return hote

    def lance(demande):
        lignes, actions, pins, forcer = valide_lancement(demande)
        with exclusif("une opération de sauvegarde ou un autre lancement est en cours : lancer après"):
            debut = time.time()                            # avant le premier journal de ce lancement
            serie.lance(lignes, actions, pins, forcer)     # seul : `controle` puis `lance` ferait deux fois la requete CIM (49 s)
            etat["debut"] = debut
        try:
            ecrit_derniers(dossier, lignes, actions)
        except OSError:                                    # confort : la serie est partie, un derniers.json illisible ne la defait pas
            pass
        return {"ok": True}

    def poste(chemin, demande):
        if chemin == "/lancer":
            return lance(demande)
        if chemin == "/arreter":
            immediat = demande.get("immediat", False)
            if not isinstance(immediat, bool):
                raise ValueError("immediat : un booleen est attendu")
            serie.arrete(immediat)
            return {"ok": True}
        if chemin == "/sauvegarde/prendre":
            env = env_de(demande)
            hote = hote_de(env, demande)                   # hors du verrou : la detection peut durer
            return operation_sauvegarde(lambda: {"sauvegarde": build_sauvegarde.prend(serie.dossier_sauvegardes, env, hote, "manuelle")}, "prendre")
        if chemin == "/sauvegarde/comparer":
            env, nom, autre = env_de(demande), texte_de(demande, "nom"), texte_de(demande, "autre")
            hote = "" if autre else hote_de(env, demande)
            return operation_sauvegarde(lambda: {"ecarts": build_sauvegarde.compare(serie.dossier_sauvegardes, env, nom, autre, hote)}, "comparer")
        if chemin == "/sauvegarde/restaurer":
            env, nom, pin = env_de(demande), texte_de(demande, "nom"), texte_de(demande, "pin")
            hote = hote_de(env, demande)
            return operation_sauvegarde(lambda: {"ecarts": build_sauvegarde.restaure(serie.dossier_sauvegardes, env, nom, hote, pin),
                                             "note": NOTE_RESTAURATION}, "restaurer")
        if chemin == "/sauvegarde/supprimer":
            env = env_de(demande)
            return operation_sauvegarde(lambda: {"supprimees": build_sauvegarde.supprime(serie.dossier_sauvegardes, env, demande.get("noms"))}, "supprimer")
        raise LookupError("introuvable")

    class Gestionnaire(BaseHTTPRequestHandler):
        timeout = serveur.DELAI_SOCKET

        def log_message(self, *args):
            pass

        def _envoie(self, statut, corps, type_mime="text/plain; charset=utf-8"):
            try:
                self.send_response(statut)
                self.send_header("Content-Type", type_mime)
                self.send_header("Content-Length", str(len(corps)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(corps)
            except OSError:                                # client parti avant la fin de la reponse : rien a rendre
                self.close_connection = True

        def _repond(self, appel):
            """Reponse JSON de `appel()` ; une exception de route devient son statut (STATUTS) avec son message tel quel."""
            try:
                donnees = appel()
            except tuple(type_ for type_, _ in STATUTS) as erreur:
                self._envoie(statut_de(erreur), (str(erreur) or type(erreur).__name__).encode("utf-8"))
                return
            self._envoie(200, json.dumps(donnees, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _flux(self, depuis):
            try:
                depuis = entier(depuis, "depuis")
            except ValueError:                             # illisible : tout rejouer, comme un premier branchement
                depuis = 0
            if depuis > serie.numero:                      # onglet reste ouvert sur un outil redemarre : la numerotation repart de 1
                depuis = 0
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                while True:
                    evenements = serie.depuis(depuis, VEILLE)
                    for e in evenements:
                        self.wfile.write(f"id: {e['n']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n".encode("utf-8"))
                        depuis = e["n"]
                    if not evenements:
                        self.wfile.write(b": veille\n\n")
                    self.wfile.flush()
            except OSError:                                # client parti (reset, abandon, delai d'ecriture) : fin du fil, sans trace
                self.close_connection = True

        def do_GET(self):
            if not acces.controle(self):
                return
            if not acces_web.hote_autorise(self, acces.port):
                self.close_connection = True
                self._envoie(403, "Hote refuse".encode("utf-8"))
                return
            url = urlsplit(self.path)
            params = parse_qs(url.query)
            if url.path == "/":
                self._envoie(200, acces.habille(build_page.PAGE).encode("utf-8"), "text/html; charset=utf-8")
            elif url.path == "/flux":
                self._flux(self.headers.get("Last-Event-ID") or params.get("depuis", ["0"])[0])
            elif url.path in lectures:
                self._repond(lambda: lectures[url.path](params))
            else:
                self._envoie(404, b"introuvable")

        def _refuse(self, statut, texte, longueur):
            """Refus d'un POST avant d'avoir lu son corps : reponse, puis corps (au plus 4 fois la borne) vide, sans quoi la fermeture enverrait un RST."""
            self.close_connection = True
            self._envoie(statut, texte.encode("utf-8"))
            serveur.jette(self.rfile, min(longueur, 4 * MAX_CORPS))

        def do_POST(self):
            if not acces.controle(self):
                return
            longueur = serveur.longueur_corps(self.headers, MAX_CORPS)
            if not acces_web.hote_autorise(self, acces.port):
                self._refuse(403, "Hote refuse", longueur)
                return
            if self.headers.get("X-Build") != "1" or not acces.origine_autorisee(self):
                self._refuse(403, "refuse", longueur)
                return
            if not 0 <= longueur <= MAX_CORPS:             # -1 ne doit pas arriver a read() : il lirait jusqu'au delai de la socket
                self._refuse(400 if longueur < 0 else 413, "Content-Length invalide ou corps trop gros (64 Ko au plus)", longueur)
                return
            try:
                corps = self.rfile.read(longueur)
            except OSError:                                # client muet : delai de la socket
                self.close_connection = True
                return
            try:
                if len(corps) < longueur:
                    raise ValueError("corps incomplet")
                demande = json.loads(corps.decode("utf-8") or "{}")
                if not isinstance(demande, dict):
                    raise ValueError("objet JSON attendu")
            except (ValueError, RecursionError):           # UnicodeDecodeError et JSONDecodeError sont des ValueError
                self.close_connection = True
                self._envoie(400, "corps JSON invalide (un objet est attendu)".encode("utf-8"))
                return
            self._repond(lambda: poste(urlsplit(self.path).path, demande))

    return Gestionnaire


def arrete_serie(serie, attente=15.0, dort=time.sleep):
    """A la fermeture de l'outil : pas de pio orphelin. D'abord un arret doux (l'env en cours va a son terme, aucun suivant : couper un
    envoi laisserait un module a moitie flashe) ; un Ctrl+C de plus pendant l'attente force l'arret immediat (arbre du pio tue)."""
    if not serie.en_cours():
        return
    print("serie en cours : l'env en cours va a son terme, aucun suivant (Ctrl+C de nouveau pour forcer l'arret).", flush=True)
    serie.arrete(immediat=False)
    try:
        while serie.en_cours():
            dort(0.1)
    except KeyboardInterrupt:
        print("arret force : un envoi en cours est coupe (module peut-etre a moitie flashe).", flush=True)
        serie.arrete(immediat=True)
        limite = time.monotonic() + attente
        while serie.en_cours() and time.monotonic() < limite:
            dort(0.1)


def principal(argv=None):
    options = argparse.ArgumentParser(description="Outil « Build et téléversement » WLED : compiler, téléverser par câble ou par le réseau, sauvegarder.")
    options.add_argument("--http", type=serveur.port_valide, default=PORT_DEFAUT, help=f"port de la page (defaut {PORT_DEFAUT})")
    acces_web.ajoute_options(options)
    args = options.parse_args(argv)
    acces = acces_web.Acces(args.http, args.local, "Build et téléversement WLED")    # = nom_acces du registre (fiche de presence)
    dossier = acces_web.dossier_donnees() / "build"
    serie = build_serie.Serie(build_envs.RACINE_DEPOT, dossier)
    try:
        srv = serveur.cree(acces.hote, args.http, fabrique_gestionnaire(serie, acces, build_envs.RACINE_DEPOT, dossier))
    except OSError as erreur:
        print(f"ERREUR : port {args.http} indisponible ({erreur}). L'outil tourne peut-etre deja.")
        return 1
    acces.annonce(not args.sans_navigateur)
    print("Ctrl+C pour arreter (une serie en cours finit d'abord son env en cours).", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        arrete_serie(serie)
    return 0


if __name__ == "__main__":
    sys.exit(principal())
