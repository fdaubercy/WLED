"""Serie d'actions de l'outil build WLED : compiler, sauvegarder, televerser (cable ou reseau), verifier, avec arret doux et immediat.

Un lancement = des lignes (env, methode "cable" ou "reseau", port COM, hote du module) et des actions cochees parmi compiler /
upload / erase_upload (upload ou erase_upload, pas les deux ; erase_upload par cable seulement). Les envs passent l'un apres
l'autre, un seul fils pio a la fois, dans un fil de la serie. Ordre fixe par env (spec 6.7), un echec arrete CET env (actions
suivantes « annulee ») et les envs suivants continuent :
  1  `pio run -e <env>` si « compiler » est coche, et toujours avant un envoi par le reseau (l'OTA envoie firmware.bin) ; par
     cable sans « compiler », pas de pio ici : celui de l'envoi reconstruit ce qui est perime (un pio de moins, pas de bilan memoire)
  2  sauvegarde « avant-flash » (build_sauvegarde.prend) : par cable, module sans hote ou injoignable = avertissement et on
     continue ; par le reseau, l'env echoue avant tout envoi
  3  envoi : par cable `pio run -e <env> -t <cible> --upload-port <COM>` (sans nobuild : avec lui, la plateforme tasmota 2026.05.50
     n'ajoute ni l'adresse 0x10000 ni bootloader, partitions et boot_app0, esptool v5 refuse ; apres l'etape 1, pio ne recompile
     rien) ; par le reseau build_ota.envoie_firmware
     avec le PIN de l'env (`pins`) et `forcer` (autre release)
  4  verification par cable : module vu muet puis revenu (build_http.attend_retour), uptime plus petit que celui d'avant l'envoi
     (lu avant le pio d'envoi, augmente du temps ecoule comme build_ota) et release egale a celle du binaire. Sans hote, ou apres
     erase_upload (flash vide : reglages du module perdus), « non vérifié » : un avertissement, pas un echec. Uptime d'avant
     inconnu (module muet avant l'envoi) : la release seule prouve. Par le reseau, la verification est celle de build_ota.
Arret doux : l'env en cours finit, aucun env suivant. Arret immediat : arbre du pio tue (tue_arbre) et `arret()` vrai pour l'envoi
reseau et l'attente du retour (InterruptedError) ; la sauvegarde (lectures courtes) ne s'interrompt pas, mais l'etape suivante
ne part pas. Un envoi reseau interrompu peut avoir ete applique : le message ne dit jamais « ancienne release ».
Le PIN reste dans `_pins` le temps de la serie : ni evenement, ni journal, ni message.

Evenements numerotes, rejoues par `depuis` (`n` et `type` + `env`, None pour la serie) :
  debut    env=None : lignes (asdict) et actions ; env=X : actions, methode, port, hote
  etape    env, action, etape, pourcent, detail (+ commande au depart d'un fils pio) ; avertissements : detail « avertissement : … »
  ligne    env, action, texte (sans ANSI, derniere mise a jour d'une ligne a retours chariot)
  echec    env, action, motif, extrait (lignes d'erreur de pio)
  memoire  env, flash [utilise, total], ram [utilise, total] : bilan d'une compilation reussie (build_progression.lit_memoire)
  fin_env  env, resultat (succes | echec | arrete), statuts {action: succes | echec | annulee}, avertissements, secondes
  fin      env=None, resultat (termine | arrete), succes, echecs, arretes, non_lances ; emis AVANT que en_cours() devienne faux
Journal du fils pio (sortie brute, couleurs ANSI) : <dossier>/journaux/<AAAAMMJJ>-<HHMMSS>-<env>-<action>.log ; nombre de .o du
dernier build reussi par env dans <dossier>/references.json (base du pourcentage de compilation).
Banc : outils_wled/tests/test_build_serie*.py.
"""
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path

from outils_wled.commun import client_wled
from outils_wled.outils.build import (build_envs, build_http, build_metadonnees, build_ota, build_progression,
                                      build_sauvegarde)

ACTIONS = build_progression.ACTIONS
TELEVERSEMENTS = ("upload", "erase_upload")                 # l'un OU l'autre
METHODES = ("cable", "reseau")
PIO_PENV = Path.home() / ".platformio" / "penv" / "Scripts" / "pio.exe"
VAR_PIO = "OUTILS_WLED_PIO"
RETOUR = (90.0, 15.0, 2.0)          # (delai total, attente minimale, intervalle) de build_ota.envoie_firmware, aussi pour le cable
MAX_EVENEMENTS = 50000
FIN_SORTIE = 400                    # lignes gardees de la sortie de pio pour le bilan memoire (RAM et Flash sont tout pres du [SUCCESS])
DELAI_TASKKILL = 15.0
INCONNU = 2 ** 31                   # uptime d'avant inconnu : le premier uptime relu est plus petit
# incident de la plateforme tasmota 2026.05.50 (penv_setup.py : import d'esptool au-dela de 5 s sur poste charge, reinstallation
# expiree, builder/main.py:52 plante) : avant SCons et toute cible, rien n'est compile ni flashe ; un pio qui l'ecrit est relance une fois
SIGNATURES_PENV = ("Error in package configuration: TimeoutExpired", "cannot unpack non-iterable NoneType")
HERITEES = ("MSYSTEM", "PLATFORMIO_UPLOAD_PORT", "PLATFORMIO_EXTRA_SCRIPTS")     # MSYSTEM : idf_tools.py refuse MSYS ; les autres : empreinte du projet
ETAPE_PORT, ETAPE_SAUVEGARDE, ETAPE_VERIFICATION = "Port", "Sauvegarde", "Vérification"
ETAPES_OTA = {"controle": "Contrôle du module", "deverrouillage": "Déverrouillage", "envoi": build_progression.ETAPE_ENVOI,
              "redemarrage": "Redémarrage", "termine": ETAPE_VERIFICATION}      # etapes rapportees par build_ota


@dataclass
class Ligne:
    env: str
    methode: str          # "cable" | "reseau"
    port: str = ""        # COMn (cable)
    hote: str = ""        # adresse du module, avec :port eventuel (reseau ; cable : sauvegarde et verification)


class _Echec(Exception):
    """Echec d'une etape : l'action touchee, le motif (montre tel quel) et l'extrait d'erreur de pio."""

    def __init__(self, action, motif, extrait=()):
        super().__init__(motif)
        self.action, self.motif, self.extrait = action, motif, list(extrait)


def commande_pio(pio=None):
    """Commande de pio : `pio`, sinon OUTILS_WLED_PIO (bancs), sinon le pio du penv. Un `.py` (le faux pio) part avec le Python
    courant, sans `site` (-S) et sans tampon (-u)."""
    chemin = str(pio or os.environ.get(VAR_PIO) or PIO_PENV)
    return [sys.executable, "-S", "-u", chemin] if chemin.lower().endswith(".py") else [chemin]


def tue_arbre(proc):
    """Tue pio et ses petits-fils (taskkill /T /F) ; taskkill en echec ou trop long : tue au moins pio. Rien si pio est fini."""
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        try:
            if subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=DELAI_TASKKILL,
                              creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0:
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
    proc.kill()


def _parametres(pins, forcer):
    """(pins, forcer) copies et verifiees, ou RuntimeError : {env: PIN} de textes ; une collection d'envs (jamais un texte seul)."""
    pins, forcer = {} if pins is None else pins, () if forcer is None else forcer
    if not (isinstance(pins, dict) and all(isinstance(env, str) and isinstance(pin, str) for env, pin in pins.items())):
        raise RuntimeError("pins : un dictionnaire {env: PIN} de textes est attendu")
    try:
        envs = set(forcer)
    except TypeError:
        envs = {None}                        # pas une collection, ou des elements non hachables
    if isinstance(forcer, str) or not all(isinstance(env, str) for env in envs):
        raise RuntimeError("forcer : une collection d'envs (textes) est attendue, pas un texte seul")
    return dict(pins), envs


class Serie:
    def __init__(self, racine, dossier, *, pio=None, builds=build_envs.builds_bloquants, port_libre=build_envs.port_libre,
                 ota=build_ota.envoie_firmware, sauvegarde=build_sauvegarde.prend, info=client_wled.info,
                 dossier_sauvegardes=None, retour=RETOUR):
        self.racine, self.dossier = Path(racine), Path(dossier)
        self.commande_pio = commande_pio(pio)
        self.builds, self.port_libre, self.ota, self.sauvegarde, self.info = builds, port_libre, ota, sauvegarde, info
        self.dossier_sauvegardes = Path(dossier_sauvegardes) if dossier_sauvegardes else build_sauvegarde.DOSSIER_DEFAUT
        self.retour = retour
        self.verrou = threading.Condition()
        self.evenements, self.numero = [], 0
        self._actif, self._arret, self._immediat = False, False, False
        self._proc = None
        self._pins, self._forcer = {}, set()
        self._inconnus = set()           # ports COM « inconnus » du controle de la serie en cours (ecrits par lance, sous le verrou)
        self._action = ""                # action de l'env en cours : celle que le garde-fou met en cause

    # -- evenements et etat -----------------------------------------------------------------------------

    def _ajoute(self, type_, env, **champs):
        with self.verrou:
            self.numero += 1
            self.evenements.append({"n": self.numero, "type": type_, "env": env, **champs})
            del self.evenements[:-MAX_EVENEMENTS]
            self.verrou.notify_all()

    def depuis(self, n, attente=15.0):
        """Evenements de numero > n ; attend au plus `attente` s qu'il y en ait (flux SSE), sans attente active."""
        with self.verrou:
            self.verrou.wait_for(lambda: self.numero > n, attente)
            # numeros consecutifs : celui de n + 1 est au rang n + 1 - premier (0 si n precede les evenements gardes)
            return self.evenements[max(0, n + 1 - self.evenements[0]["n"]):] if self.evenements else []

    def en_cours(self):
        with self.verrou:
            return self._actif

    def _arret_demande(self):
        with self.verrou:
            return self._arret

    def _immediat_demande(self):
        with self.verrou:
            return self._immediat

    def _point_arret(self):
        """InterruptedError si l'arret immediat est demande : l'etape qui suit ne part pas (elle reste « annulee »)."""
        if self._immediat_demande():
            raise InterruptedError("arrêt immédiat demandé")

    def _avertit(self, env, action, etape, detail, avertissements):
        avertissements.append(f"{etape} : {detail}")
        self._ajoute("etape", env, action=action, etape=etape, pourcent=None, detail=f"avertissement : {detail}")

    # -- controle, lancement, arret ---------------------------------------------------------------------

    def controle(self, lignes, actions):
        """Motifs de refus d'un lancement (liste vide : possible). `builds` (requete CIM, 49 s mesurees) n'est interroge qu'une
        fois, en dernier et seulement si rien d'autre ne refuse ; jamais pendant une serie. Un port « inconnu » (pyserial absent
        ou illisible) ne refuse pas : la serie le dit en avertissement a l'env."""
        return self._controle(lignes, actions)[0]

    def _controle(self, lignes, actions):
        """(motifs, ports « inconnus ») : rien n'est ecrit dans l'objet, deux controles concurrents ne se genent pas."""
        if self.en_cours():
            return ["un lancement est déjà en cours"], set()
        actions, motifs, inconnus = set(actions), [], set()
        motifs += [f"action inconnue : {a!r}" for a in sorted(actions - set(ACTIONS), key=str)]
        if not actions:
            motifs.append("aucune action cochée")
        if set(TELEVERSEMENTS) <= actions:
            motifs.append("upload et erase_upload : l'un ou l'autre, pas les deux")
        if not lignes:
            motifs.append("aucun environnement coché")
        envoi = bool(actions & set(TELEVERSEMENTS))
        try:
            connus = {e.nom: e for e in build_envs.liste_envs(self.racine)}
        except ValueError as erreur:
            connus = {}
            motifs.append(f"environnements illisibles : {erreur}")
        vus, ports = [], {}                      # liste : un nom qui n'est pas du texte peut ne pas etre hachable
        for ligne in lignes:
            if not isinstance(ligne, Ligne):
                motifs.append("ligne invalide : une Ligne est attendue")
                continue
            nom = ligne.env
            if nom in vus:
                motifs.append(f"{nom} : coché deux fois")
                continue
            vus.append(nom)
            if not isinstance(nom, str) or not build_sauvegarde.ENV.fullmatch(nom) or nom not in connus:
                motifs.append(f"{nom} : environnement inconnu")
            elif ligne.methode not in METHODES:
                motifs.append(f"{nom} : méthode invalide {ligne.methode!r}")
            elif not isinstance(ligne.port, str) or not isinstance(ligne.hote, str):
                motifs.append(f"{nom} : port et adresse du module : du texte attendu")
            elif envoi and ligne.methode == "cable":
                if build_envs.PORT_VALIDE.fullmatch(ligne.port or ""):
                    ports.setdefault(ligne.port, []).append(nom)
                else:
                    motifs.append(f"{nom} : port COM invalide {ligne.port!r} (COMn attendu)")
            elif envoi:
                if "erase_upload" in actions:
                    motifs.append(f"{nom} : erase_upload se fait par câble seulement")
                if not connus[nom].ota:
                    motifs.append(f"{nom} : pas d'OTA dans ce firmware (WLED_DISABLE_OTA)")
                if not ligne.hote:
                    motifs.append(f"{nom} : adresse du module à saisir")
        for port, noms in ports.items():
            if len(noms) > 1:
                motifs.append(f"{port} : port demandé par plusieurs envs ({', '.join(noms)})")
            etat = self.port_libre(port)
            if etat in ("tenu", "absent"):
                motifs.append(f"{port} : port " + ("tenu par un autre programme" if etat == "tenu" else "absent"))
            elif etat == "inconnu":
                inconnus.add(port)
        if not motifs:
            builds = self.builds()
            if builds is None:
                motifs.append("builds en cours : vérification impossible")
            elif builds:
                motifs.append(f"un build est déjà en cours ({', '.join(builds)})")
        return motifs, inconnus

    def lance(self, lignes, actions, pins=None, forcer=None):
        """Lance la serie dans un fil. `pins` : {env: PIN du module} ; `forcer` : envs dont le firmware part malgre une autre
        release. RuntimeError (les motifs de `controle` joints par « ; ») si le lancement est refuse."""
        lignes, actions = list(lignes), set(actions)
        pins, forcer = _parametres(pins, forcer)             # avant le verrou : un mauvais type ne laisse pas la serie « en cours »
        motifs, inconnus = self._controle(lignes, actions)
        fil = threading.Thread(target=self._execute, args=(lignes, [a for a in ACTIONS if a in actions]), daemon=True)
        with self.verrou:
            if self._actif:
                motifs = motifs or ["un lancement est déjà en cours"]
            if motifs:
                raise RuntimeError(" ; ".join(motifs))
            self._arret, self._immediat, self._pins, self._forcer, self._inconnus = False, False, pins, forcer, inconnus
            self._actif = True
            try:
                fil.start()
            except BaseException:                            # le fil ne part pas : la serie redevient libre, sans PIN
                self._actif, self._pins, self._forcer = False, {}, set()
                raise

    def arrete(self, immediat=False):
        """Arret doux (aucun env suivant) ou, avec `immediat`, arret de l'etape en cours : arbre du pio tue, `arret()` vrai
        pour l'envoi reseau. Sans effet si rien ne tourne."""
        with self.verrou:
            if not self._actif:
                return
            self._arret = True
            self._immediat = self._immediat or bool(immediat)
            proc = self._proc if immediat else None
            self.verrou.notify_all()
        if proc is not None:
            tue_arbre(proc)

    # -- execution --------------------------------------------------------------------------------------

    def _execute(self, lignes, actions):
        succes, echecs, arretes, faits = [], [], [], set()
        try:
            self._ajoute("debut", None, lignes=[asdict(ligne) for ligne in lignes], actions=actions)
            for ligne in lignes:
                if self._arret_demande():
                    break
                resultat = self._execute_env(ligne, actions)
                faits.add(ligne.env)
                {"succes": succes, "arrete": arretes}.get(resultat, echecs).append(ligne.env)
        finally:
            # `fin` puis liberation sous la meme prise du verrou : personne ne voit une serie libre sans son `fin`
            with self.verrou:
                self._ajoute("fin", None, resultat="arrete" if self._arret else "termine", succes=succes, echecs=echecs,
                             arretes=arretes, non_lances=[ligne.env for ligne in lignes if ligne.env not in faits])
                self._actif, self._proc, self._pins, self._forcer = False, None, {}, set()

    def _execute_env(self, ligne, actions):
        env, debut, self._action = ligne.env, time.monotonic(), ""
        statuts, avertissements, resultat = dict.fromkeys(actions, "annulee"), [], "succes"
        self._ajoute("debut", env, actions=actions, methode=ligne.methode, port=ligne.port, hote=ligne.hote)
        try:
            self._etapes(ligne, actions, statuts, avertissements)
        except _Echec as echec:
            statuts[echec.action] = "echec"
            resultat = "arrete" if self._immediat_demande() else "echec"
            # arret : la page montre le motif tel quel des cet evenement, sans « Échec : » en attendant fin_env
            self._ajoute("echec", env, action=echec.action, motif=echec.motif, extrait=echec.extrait, arret=resultat == "arrete")
        except InterruptedError:                 # arret immediat avant une etape : rien a signaler, le reste est « annulee »
            resultat = "arrete"
        except Exception as erreur:              # noqa: BLE001 - garde-fou : un env qui plante n'empeche ni les suivants ni `fin`
            traceback.print_exc()
            if self._action in statuts:
                statuts[self._action] = "echec"
            self._ajoute("echec", env, action=self._action, motif=f"erreur inattendue : {erreur!r}", extrait=[])
            resultat = "echec"
        self._ajoute("fin_env", env, resultat=resultat, statuts=statuts, avertissements=avertissements,
                     secondes=round(time.monotonic() - debut, 2))
        return resultat

    def _etapes(self, ligne, actions, statuts, avertissements):
        env, cable = ligne.env, ligne.methode == "cable"
        televerse = next((a for a in TELEVERSEMENTS if a in actions), None)
        # par cable sans « compiler » coche, le pio d'envoi reconstruit lui-meme ce qui est perime : un pio de moins (cout fixe de
        # 160 a 210 s par pio run, mesure du 2026-12-12), mais pas de bilan memoire ; par le reseau, l'OTA envoie le firmware compile
        if "compiler" in actions or not cable:
            self._action = "compiler" if "compiler" in actions else televerse
            self._pio(ligne, self._action, ())
        if "compiler" in actions:
            statuts["compiler"] = "succes"
        if televerse is None:
            return
        self._action = televerse
        if cable and ligne.port in self._inconnus:
            self._avertit(env, televerse, ETAPE_PORT, f"{ligne.port} : état inconnu (pyserial absent ou illisible), envoi tenté",
                          avertissements)
        self._sauvegarde(ligne, televerse, avertissements)
        if cable:
            self._televerse_cable(ligne, televerse, avertissements)
        else:
            self._televerse_reseau(ligne)
        statuts[televerse] = "succes"

    def _sauvegarde(self, ligne, action, avertissements):
        self._point_arret()
        try:
            if not ligne.hote:
                raise OSError("adresse du module inconnue")
            fiche = self.sauvegarde(self.dossier_sauvegardes, ligne.env, ligne.hote, "avant-flash")
        except (OSError, RuntimeError, ValueError) as erreur:
            if ligne.methode == "reseau":
                raise _Echec(action, f"sauvegarde avant-flash impossible, rien n'a été envoyé : {erreur}") from None
            self._avertit(ligne.env, action, ETAPE_SAUVEGARDE, f"sauvegarde sautée ({erreur})", avertissements)
            return
        self._ajoute("etape", ligne.env, action=action, etape=ETAPE_SAUVEGARDE, pourcent=100, detail=f"sauvegarde {fiche['nom']}")

    def _televerse_reseau(self, ligne):
        env = ligne.env
        self._point_arret()

        def rapporte(etape, pourcent, detail):
            self._ajoute("etape", env, action="upload", etape=ETAPES_OTA.get(etape, etape), pourcent=pourcent, detail=detail)

        try:
            self.ota(env, ligne.hote, self._build(env) / "firmware.bin", rapporte, pin=self._pins.get(env, ""),
                     forcer=env in self._forcer, arret=self._immediat_demande, retour=self.retour)
        except InterruptedError:
            raise _Echec("upload", "arrêt immédiat : envoi interrompu, état du module non garanti (il a pu appliquer le "
                                   "nouveau firmware : contrôlez sa release)") from None
        except (RuntimeError, ValueError) as erreur:     # les messages de build_ota vont tels quels a la page
            raise _Echec("upload", str(erreur)) from None

    def _televerse_cable(self, ligne, action, avertissements):
        env, hote = ligne.env, ligne.hote
        avant = self.info(hote) if hote and action == "upload" else None
        lu_a = time.monotonic()
        uptime_avant = avant.get("uptime") if isinstance(avant, dict) else None
        uptime_avant = uptime_avant if type(uptime_avant) is int else None
        # pas de nobuild : il fait perdre a write-flash ses adresses et ses images annexes (recette du 2026-12-12, module TV)
        self._pio(ligne, action, (action,))
        if action == "erase_upload" or not hote:
            raison = "flash effacée, réglages du module perdus" if action == "erase_upload" else "adresse du module inconnue"
            self._avertit(env, action, ETAPE_VERIFICATION, f"non vérifié : {raison}", avertissements)
            return
        delai, attente_min, intervalle = self.retour
        self._ajoute("etape", env, action=action, etape=ETAPE_VERIFICATION, pourcent=None, detail=f"attente du retour de {hote}")
        try:
            muet, apres = build_http.attend_retour(hote, INCONNU if uptime_avant is None else uptime_avant, delai, intervalle,
                                                   attente_min, self._immediat_demande)
        except InterruptedError:
            raise _Echec(action, "arrêt immédiat pendant la vérification : état du module non garanti") from None
        if apres is None:
            raise _Echec(action, f"le module n'a pas répondu {delai:g} s après le téléversement" if muet
                         else "le module n'a pas redémarré après le téléversement (uptime pas redescendu)")
        uptime = apres.get("uptime")
        if uptime_avant is not None and not build_http.preuve_redemarrage(apres, uptime_avant, lu_a):
            raise _Echec(action, "le module n'a pas redémarré après le téléversement (uptime pas redescendu)")
        try:
            meta = build_metadonnees.lit((self._build(env) / "firmware.bin").read_bytes())
        except OSError:
            meta = None
        if meta is None:
            self._avertit(env, action, ETAPE_VERIFICATION, "release non comparée (firmware illisible ou sans métadonnées)",
                          avertissements)
        elif build_metadonnees.release_normale(str(apres.get("release"))) != build_metadonnees.release_normale(meta["release"]):
            raise _Echec(action, f"release inattendue après le téléversement : {apres.get('release')} au lieu de {meta['release']}")
        self._ajoute("etape", env, action=action, etape=ETAPE_VERIFICATION, pourcent=100,
                     detail=f"release {apres.get('release')}, uptime {uptime} s")

    def _build(self, env):
        return self.racine / ".pio" / "build" / env

    # -- un fils pio ------------------------------------------------------------------------------------

    def _pio(self, ligne, action, cibles, essai=1):
        """Un `pio run -e <env>` avec ses cibles ; _Echec s'il echoue, InterruptedError s'il ne part pas (arret immediat).
        Echec sur SIGNATURES_PENV au premier essai, sans arret demande : relance unique (journal suivant, -2.log)."""
        env = ligne.env
        args = ["run", "-e", env] + [x for cible in cibles for x in ("-t", cible)]
        envoi = next((c for c in cibles if c in TELEVERSEMENTS), None)
        if envoi:
            args += ["--upload-port", ligne.port]
        commande = "pio " + " ".join(args)
        suivi = build_progression.Suivi(envoi or "compiler", None if envoi else self._reference(env))
        etape = {"upload": build_progression.ETAPE_ENVOI, "erase_upload": build_progression.ETAPE_EFFACEMENT}.get(envoi, suivi.etape)
        environ = {k: v for k, v in os.environ.items() if k not in HERITEES}
        environ.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONUNBUFFERED="1", PLATFORMIO_FORCE_ANSI="true")
        try:
            journal = self._journal(env, action, commande)           # avant le fils : un journal impossible ne laisse pas de pio vivant
        except OSError as erreur:
            raise _Echec(action, f"journal impossible à ouvrir, pio non lancé : {erreur}") from None
        with journal:
            with self.verrou:                    # drapeau, Popen et _proc d'une traite : un arret ne peut pas s'intercaler
                if self._immediat:
                    journal.write("--- non lancé : arrêt immédiat demandé\n")
                    raise InterruptedError("arrêt immédiat demandé")
                try:
                    proc = subprocess.Popen(self.commande_pio + args, cwd=self.racine, env=environ, stdin=subprocess.DEVNULL,
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                except OSError as erreur:
                    motif = f"pio introuvable ou non lançable : {erreur}"
                    journal.write(f"--- non lancé : {motif}\n")
                    raise _Echec(action, motif) from None
                self._proc = proc
            self._ajoute("etape", env, action=action, etape=etape, pourcent=None, detail="", commande=commande)
            fin_sortie = deque(maxlen=FIN_SORTIE)
            try:
                with proc:
                    for brut in proc.stdout:     # octets : un texte decoderait les \r d'esptool en \n, la barre resterait figee
                        texte = brut.decode("utf-8", errors="replace")
                        fin_sortie.append(texte)
                        journal.write(texte.rstrip("\r\n") + "\n")
                        self._ajoute("ligne", env, action=action,
                                     texte=build_progression.retire_ansi(texte).rstrip("\r\n").rsplit("\r", 1)[-1])
                        if (evenement := suivi.ligne(texte)) is not None:
                            self._ajoute("etape", env, action=action, **evenement)
                    code = proc.wait()
                    journal.write(f"--- code de sortie {code}\n")
            finally:
                with self.verrou:
                    self._proc = None
        if code != 0 and essai == 1 and not self._immediat_demande() and any(s in "".join(fin_sortie) for s in SIGNATURES_PENV):
            self._ajoute("etape", env, action=action, etape=etape, pourcent=None,
                         detail="incident connu de la plateforme (vérification d'esptool expirée) : pio relancé une fois")
            return self._pio(ligne, action, cibles, essai=2)
        if code != 0:
            motif = ("arrêt immédiat : arbre de processus pio tué" + (", le module peut être à moitié flashé" if envoi else "")
                     if self._immediat_demande() else f"pio a échoué (code de sortie {code})")
            raise _Echec(action, motif, suivi.extrait_erreur)
        if envoi:                                # bilan et reference : ceux de la compilation qui precede l'envoi
            return
        if (memoire := build_progression.lit_memoire("".join(fin_sortie))) is not None:
            self._ajoute("memoire", env, flash=list(memoire["flash"]), ram=list(memoire["ram"]))
        self._memorise_reference(env)

    def _journal(self, env, action, commande):
        dossier = self.dossier / "journaux"
        dossier.mkdir(parents=True, exist_ok=True)
        base = f"{time.strftime('%Y%m%d-%H%M%S')}-{env}-{action}"
        chemin, i = dossier / f"{base}.log", 1
        while chemin.exists():
            i += 1
            chemin = dossier / f"{base}-{i}.log"
        fichier = open(chemin, "w", encoding="utf-8", newline="\n", buffering=1)      # ligne a ligne : la page le lit en direct
        fichier.write(f"--- {commande}\n")
        return fichier

    def _references(self):
        try:
            donnees = json.loads((self.dossier / "references.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return donnees if isinstance(donnees, dict) else {}

    def _reference(self, env):
        total = self._references().get(env)
        return total if type(total) is int and total > 0 else None

    def _memorise_reference(self, env):
        """Nombre de .o du build qui vient de reussir, base du pourcentage de la prochaine compilation ; jamais un echec."""
        build = self._build(env)
        total = sum(1 for _ in build.rglob("*.o")) if build.is_dir() else 0
        if total <= 0:
            return
        references = {**self._references(), env: total}
        try:
            self.dossier.mkdir(parents=True, exist_ok=True)
            provisoire = self.dossier / "references.json.tmp"
            provisoire.write_text(json.dumps(references, indent=1, sort_keys=True), encoding="utf-8")
            os.replace(provisoire, self.dossier / "references.json")
        except OSError:
            pass
