"""Sauvegardes de configuration des modules WLED (cfg.json et presets.json), rangees par env.

Une sauvegarde est une paire de fichiers de `<dossier>/<env>/` : `<AAAAMMJJ-HHMMSS>_<origine>_cfg.json` et, si le module en
avait un, `..._presets.json`. Son `nom` est le prefixe commun `<AAAAMMJJ-HHMMSS>_<origine>` (origines : manuelle, avant-flash,
avant-restauration) ; la date vient du nom, il n'y a pas de fiche annexe. Le cfg.json du firmware ne porte ni mot de passe
Wi-Fi, MQTT ou OTA ni PIN (ils sont dans wsec.json, que le module ne sert pas ; cfg.json n'a que `pskl`, leur longueur) :
une restauration ne les retablit pas. Il porte le reseau, les broches et les reglages d'usermods : le dossier par defaut
reste ignore par git.

  prend      lit /cfg.json puis /presets.json du module (404 = pas de presets ; cfg.json en 404, module flashe apres effacement :
             ModuleVierge, une RuntimeError) ; une prise automatique lance `purge`
             (`purger=False` : sans, pour restaure, dont la purge pourrait effacer la sauvegarde restauree)
  liste      sauvegardes d'un env, la plus recente d'abord
  compare    ecarts d'une sauvegarde avec une autre ou avec le module en ligne (jamais enregistre) : cles « a.b[2].c » du
             JSON aplati, `avant` = la sauvegarde, `apres` = l'autre, une cle absente vaut null ; les presets (cles
             `presets.<n>...`) ne sont compares que si les deux cotes en ont ; les mots de passe (psk, pass, pwd, secret,
             token) sont masques dans les ecarts, car un reglage d'usermod peut en porter
  restaure   prend « avant-restauration », deverrouille, envoie presets.json puis cfg.json par POST /upload, attend le
             retour du module (a l'IP fixe de la sauvegarde s'il y en a une : hote_apres), rend les ecarts restants
  supprime   efface des sauvegardes ; tous les noms sont controles avant d'en effacer une
  purge      automatiques au-dela des GARDE_NOMBRE plus recentes de chaque origine ET de plus de GARDE_JOURS jours ; jamais une manuelle

Le PIN se reverrouille au redemarrage du module : presets.json part avant cfg.json (qui fait redemarrer). Les lectures
(/cfg.json, /presets.json, /json/info) ne sont pas protegees par le PIN : aucune relecture n'a besoin de redeverrouiller.
Le PIN ne voyage que dans le corps d'un POST (build_http) : il n'est ni dans un fichier ni dans un message d'erreur.
Erreurs : ValueError (env, nom ou origine invalide), LookupError (sauvegarde absente), PermissionError (seulement PinRefuse :
PIN requis ou refuse par le module ; une erreur systeme de ce type, droit refuse ou WinError 10013, devient RuntimeError),
RuntimeError (reponse inattendue du module, fichier illisible, retour attendu en vain, autre operation en cours), OSError
(module injoignable : levee telle quelle par build_http). Une erreur de `restaure` apres la prise « avant-restauration »
cite cette sauvegarde. Une seule operation a la fois (verrou non bloquant).
Banc : outils_wled/tests/test_build_sauvegarde.py.
"""
import functools
import json
import re
import threading
import time
from pathlib import Path

from outils_wled.outils.build import build_http

DOSSIER_DEFAUT = Path(__file__).resolve().parents[3] / "outils_wled" / "sauvegardes"     # racine du depot
ORIGINES = ("manuelle", "avant-flash", "avant-restauration")
AUTOMATIQUES = ("avant-flash", "avant-restauration")
GARDE_NOMBRE, GARDE_JOURS = 5, 90
ENV = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")        # ni "." ni ".." : rien hors du dossier des sauvegardes
NOM = re.compile(r"([0-9]{8}-[0-9]{6})_(" + "|".join(ORIGINES) + ")")
SECRET = re.compile(r"(?:^|[.\]])(?:psk|pass(?:word)?|pwd|secret|token)$", re.I)     # derniere composante de la cle ; pas pskl (longueur)
MASQUE = "***"
CFG = "_cfg.json"
PRESETS = "_presets.json"
DELAI = 20.0                    # s par operation reseau : un module charge est lent a servir cfg.json et presets.json
_VERROU = threading.RLock()     # reentrant : restaure appelle prend, compare et purge


class PinRefuse(PermissionError):
    """Refus venu du module (statut 401, PIN absent ou faux) : la seule PermissionError qui sort de ce module."""


class ModuleVierge(RuntimeError):
    """GET /cfg.json en 404 : module flashe apres effacement, qui n'a encore rien ecrit. `prend` le refuse, `compare` le
    voit vide, `restaure` continue sans sauvegarde d'avant."""


def _exclusif(operation):
    """Une operation a la fois : une autre en cours -> RuntimeError sans attendre. Une PermissionError qui n'est pas un refus
    du module (droit refuse, WinError 10013, fichier verrouille) devient RuntimeError : l'appelant la lit comme un refus de PIN."""
    @functools.wraps(operation)
    def enveloppe(*args, **kwargs):
        if not _VERROU.acquire(blocking=False):
            raise RuntimeError("une autre opération de sauvegarde est en cours")
        try:
            return operation(*args, **kwargs)
        except PermissionError as erreur:
            if isinstance(erreur, PinRefuse):
                raise
            raise RuntimeError(f"erreur système : {erreur}") from erreur
        finally:
            _VERROU.release()
    return enveloppe


def _dossier(dossier, env):
    if not isinstance(env, str) or not ENV.fullmatch(env):
        raise ValueError("nom d'env invalide")
    return Path(dossier) / env


def _controle(d, nom):
    """ValueError si `nom` n'a pas la forme d'un nom de sauvegarde, LookupError si son _cfg.json manque ; rend ce chemin."""
    if not isinstance(nom, str) or not NOM.fullmatch(nom):
        raise ValueError("nom de sauvegarde invalide")
    if not (d / (nom + CFG)).is_file():
        raise LookupError(f"sauvegarde absente : {nom}")
    return d / (nom + CFG)


def _fiche(nom, presets):
    horodatage, origine = NOM.fullmatch(nom).groups()
    date = f"{horodatage[6:8]}/{horodatage[4:6]}/{horodatage[:4]} {horodatage[9:11]}:{horodatage[11:13]}:{horodatage[13:15]}"
    return {"nom": nom, "origine": origine, "date": date, "presets": presets}


def _noms(d):
    """Noms des sauvegardes de `d` (celles qui ont un _cfg.json), la plus recente d'abord."""
    noms = (p.name[:-len(CFG)] for p in d.glob("*" + CFG))
    return sorted((n for n in noms if NOM.fullmatch(n)), reverse=True)


def liste(dossier, env):
    d = _dossier(dossier, env)
    return [_fiche(nom, (d / (nom + PRESETS)).is_file()) for nom in _noms(d)]


def _lit_module(hote):
    """(cfg.json, presets.json ou None) du module, en octets tels que rendus ; RuntimeError sur un statut inattendu."""
    statut, cfg = build_http.requete(hote, "GET", "/cfg.json", delai=DELAI)
    if statut == 404:
        raise ModuleVierge("le module n'a pas encore de cfg.json (flash effacée) : rien à sauvegarder")
    if statut != 200:
        raise RuntimeError(f"GET /cfg.json : statut {statut} inattendu")
    statut, presets = build_http.requete(hote, "GET", "/presets.json", delai=DELAI)
    if statut == 404:
        return cfg, None
    if statut != 200:
        raise RuntimeError(f"GET /presets.json : statut {statut} inattendu")
    return cfg, presets


def _lit_sauvegarde(d, nom):
    chemin = _controle(d, nom)
    presets = d / (nom + PRESETS)
    return chemin.read_bytes(), presets.read_bytes() if presets.is_file() else None


def _objets(cfg, presets):
    """(cfg, presets ou None) decodes ; RuntimeError si l'un n'est pas un objet JSON (page d'erreur, corps coupe ou vide)."""
    res = []
    for libelle, octets in (("cfg.json", cfg), ("presets.json", presets)):
        if octets is None:
            res.append(None)
            continue
        try:
            objet = json.loads(octets)
        except (ValueError, RecursionError):
            objet = None
        if not isinstance(objet, dict):
            raise RuntimeError(f"{libelle} illisible : ce n'est pas un objet JSON")
        res.append(objet)
    return tuple(res)


def _nom_libre(d, origine):
    """Nom horodate de l'instant ; deux prises dans la meme seconde : la seconde suivante, sans attendre."""
    instant = time.time()
    while True:
        nom = time.strftime("%Y%m%d-%H%M%S", time.localtime(instant)) + f"_{origine}"
        if not (d / (nom + CFG)).exists():
            return nom
        instant += 1


@_exclusif
def prend(dossier, env, hote, origine, purger=True):
    """Sauvegarde cfg.json et presets.json du module `hote` -> {nom, origine, date, presets}. Rien n'est ecrit si une lecture
    echoue. Une prise automatique purge ensuite, sauf `purger=False`."""
    d = _dossier(dossier, env)
    if origine not in ORIGINES:
        raise ValueError("origine de sauvegarde inconnue")
    cfg, presets = _lit_module(hote)
    _objets(cfg, presets)
    nom = _nom_libre(d, origine)
    d.mkdir(parents=True, exist_ok=True)
    try:
        if presets is not None:
            (d / (nom + PRESETS)).write_bytes(presets)
        (d / (nom + CFG)).write_bytes(cfg)          # en dernier : `liste` ne voit une sauvegarde qu'a ce fichier ; le voir en cours
                                                    # d'ecriture est sans consequence (elle ne le lit pas, les autres operations sont refusees)
    except OSError:
        for suffixe in (PRESETS, CFG):
            (d / (nom + suffixe)).unlink(missing_ok=True)
        raise
    if purger and origine in AUTOMATIQUES:
        try:
            purge(dossier, env)
        except (OSError, RuntimeError):             # RuntimeError : _exclusif rend ainsi une PermissionError (WinError 32 : fichier ouvert)
            pass                                    # la sauvegarde est prise ; une purge manquee attendra la suivante
    return _fiche(nom, presets is not None)


def _aplati(objet, prefixe=""):
    """{cle: valeur} des feuilles d'un JSON, dans l'ordre du document ; cle « a.b[2].c » ; {} et [] vides sont des feuilles."""
    plat, pile = {}, [(prefixe, objet)]
    while pile:
        cle, valeur = pile.pop()
        if isinstance(valeur, dict) and valeur:
            pile.extend((f"{cle}.{k}" if cle else k, v) for k, v in reversed(valeur.items()))
        elif isinstance(valeur, list) and valeur:
            pile.extend((f"{cle}[{i}]", v) for i, v in reversed(list(enumerate(valeur))))
        else:
            plat[cle] = valeur
    return plat


def _vu(cle, valeur):
    return MASQUE if SECRET.search(cle) and valeur not in (None, "") else valeur


def _ecarts(a, b):
    """Ecarts entre deux (cfg, presets) decodes ; les presets seulement si les deux cotes en ont."""
    paires = [(_aplati(a[0]), _aplati(b[0]))]
    if a[1] is not None and b[1] is not None:
        paires.append((_aplati(a[1], "presets"), _aplati(b[1], "presets")))
    ecarts = []
    for x, y in paires:
        for cle in {**x, **y}:
            avant, apres = x.get(cle), y.get(cle)       # une cle absente vaut null : sans importance pour une configuration
            if avant != apres:
                ecarts.append({"cle": cle, "avant": _vu(cle, avant), "apres": _vu(cle, apres)})
    return ecarts


@_exclusif
def compare(dossier, env, nom, autre="", hote=""):
    """Ecarts de la sauvegarde `nom` avec la sauvegarde `autre`, sinon avec le module `hote` en ligne (lu, jamais enregistre)."""
    d = _dossier(dossier, env)
    ici = _objets(*_lit_sauvegarde(d, nom))
    if autre:
        ailleurs = _objets(*_lit_sauvegarde(d, autre))
    elif hote:
        try:
            ailleurs = _objets(*_lit_module(hote))
        except ModuleVierge:
            ailleurs = ({}, None)                   # rien d'ecrit sur le module : toute la sauvegarde est en ecart
    else:
        raise ValueError("une autre sauvegarde ou un module en ligne est attendu")
    return _ecarts(ici, ailleurs)


def _ouvre(hote, pin):
    """PinRefuse si les reglages du module restent verrouilles. Sans PIN, aucune saisie : une saisie vide compterait comme un
    echec et le module ignorerait la suivante pendant 3 s."""
    if pin:
        ouvert = build_http.deverrouille(hote, pin)
    else:
        statut = build_http.requete(hote, "GET", "/edit?func=list", delai=DELAI)[0]
        if statut not in (200, 401):
            raise RuntimeError(f"sonde du PIN (/edit?func=list) : statut {statut} inattendu")
        ouvert = statut == 200
    if not ouvert:
        raise PinRefuse("PIN requis ou refusé")


def _envoie(hote, fichier, octets, coupure_permise=False):
    """POST /upload d'un fichier sous le nom `fichier` ; le statut decide : 401 PinRefuse, autre que 200 RuntimeError."""
    try:
        statut = build_http.poste_multipart(hote, "/upload", [], ("data", fichier, octets), DELAI)[0]
    except OSError as erreur:
        if coupure_permise and not isinstance(erreur, PermissionError):     # une PermissionError est une erreur du poste, pas une coupure
            return              # le module a pu redemarrer avant de repondre : le retour et la relecture jugent
        raise
    if statut == 401:
        raise PinRefuse("PIN requis ou refusé")
    if statut != 200:
        raise RuntimeError(f"{fichier} refusé par le module (statut {statut})")


def _attend_retour(hote, uptime_avant, attente):
    """Attend le retour du module redemarre (attente = (delai total, intervalle) en s) : voir build_http.attend_retour."""
    muet, etat = build_http.attend_retour(hote, uptime_avant, attente[0], attente[1])
    if etat is None:
        raise RuntimeError(f"le module n'est pas revenu en {attente[0]:g} s" if muet
                           else f"le module n'a pas redémarré en {attente[0]:g} s (uptime pas redescendu)")


def _ip(valeur):
    """« a.b.c.d » d'un tableau de 4 octets non tous nuls (forme de cfg.json), sinon None."""
    if isinstance(valeur, list) and len(valeur) == 4 and all(type(o) is int and 0 <= o <= 255 for o in valeur) and any(valeur):
        return ".".join(map(str, valeur))
    return None


def hote_apres(hote, cfg):
    """Adresse du module apres l'envoi de `cfg` (dict) : son IP fixe s'il en porte une (ip et passerelle non nulles, comme
    wled.cpp), port de `hote` garde ; sinon `hote`.
    shortcut: seule la premiere entree de nw.ins est lue, alors que WLED choisit selon le reseau vu ; a revoir avec le multi-Wi-Fi."""
    nw = cfg.get("nw")
    ins = nw.get("ins") if isinstance(nw, dict) else None
    wifi = ins[0] if isinstance(ins, list) and ins and isinstance(ins[0], dict) else {}
    ip = _ip(wifi.get("ip"))
    if not ip or not _ip(wifi.get("gw")):
        return hote
    _, deux_points, port = hote.rpartition(":")
    return ip + (":" + port if deux_points else "")


@_exclusif
def restaure(dossier, env, nom, hote, pin, attente=(90.0, 2.0)):
    """Restaure la sauvegarde `nom` sur le module `hote` -> ecarts restants (liste de compare, relue sur le module).

    Ordre : sauvegarde controlee, prise « avant-restauration » (sans purge : elle pourrait effacer `nom`), deverrouillage,
    lecture de l'uptime, presets.json (s'il y en a un), cfg.json (le module redemarre), attente du retour et relecture a
    `hote_apres` (l'IP fixe de la sauvegarde, s'il y en a une). Module sans cfg.json (flash effacee) : pas de sauvegarde
    d'avant. Toute erreur apres la prise cite la sauvegarde d'avant. Mots de passe et PIN du module ne sont pas retablis (wsec.json)."""
    d = _dossier(dossier, env)
    cfg, presets = _lit_sauvegarde(d, nom)
    apres = hote_apres(hote, _objets(cfg, presets)[0])     # un fichier illisible n'ecrase jamais la configuration du module
    try:
        avant = prend(dossier, env, hote, "avant-restauration", purger=False)["nom"]
    except ModuleVierge:
        avant = "aucune (module sans cfg.json)"
    try:
        _ouvre(hote, pin)
        uptime = build_http.info_module(hote)["uptime"]    # avant le premier envoi : un echec ici ne laisse rien de moitie restaure
        if presets is not None:
            _envoie(hote, "/presets.json", presets)
        _envoie(hote, "/cfg.json", cfg, coupure_permise=True)
        try:
            _attend_retour(apres, uptime, attente)
        except RuntimeError as erreur:
            raise RuntimeError(f"{erreur} à {apres}, l'IP fixe de la sauvegarde" if apres != hote else str(erreur)) from None
        try:
            return compare(dossier, env, nom, hote=apres)
        except (RuntimeError, OSError) as erreur:
            raise RuntimeError(f"configuration envoyée, mais relecture impossible : {erreur}") from None
    except PinRefuse as erreur:
        raise PinRefuse(f"{erreur} ; sauvegarde d'avant : {avant}") from None
    except (RuntimeError, OSError, LookupError) as erreur:
        raise RuntimeError(f"{erreur} ; sauvegarde d'avant : {avant}") from None


@_exclusif
def supprime(dossier, env, noms):
    """Efface les sauvegardes `noms` (liste) -> noms effaces. Un nom invalide ou absent : rien n'est efface."""
    d = _dossier(dossier, env)
    if not isinstance(noms, (list, tuple)) or not noms:
        raise ValueError("aucune sauvegarde choisie")
    noms = list(dict.fromkeys(noms))
    for nom in noms:
        _controle(d, nom)
    for nom in noms:
        for suffixe in (CFG, PRESETS):
            (d / (nom + suffixe)).unlink(missing_ok=True)
    return noms


@_exclusif
def purge(dossier, env, maintenant=None):
    """Efface les sauvegardes automatiques au-dela des GARDE_NOMBRE plus recentes de leur origine et de plus de GARDE_JOURS
    jours (`maintenant` : instant en s, defaut l'heure actuelle) -> noms effaces."""
    d = _dossier(dossier, env)
    instant = time.time() if maintenant is None else maintenant
    limite = time.strftime("%Y%m%d-%H%M%S", time.localtime(instant - GARDE_JOURS * 86400))
    noms = _noms(d)
    effacees = []
    for origine in AUTOMATIQUES:
        de_l_origine = [n for n in noms if n.endswith("_" + origine)]
        effacees += [n for n in de_l_origine[GARDE_NOMBRE:] if n[:15] < limite]
    return supprime(dossier, env, effacees) if effacees else []
