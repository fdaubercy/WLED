"""Banc de outils_wled.outils.build.build_sauvegarde (sauvegardes de cfg.json et presets.json). Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_build_sauvegarde
Cible : le faux module (fil, 127.0.0.1:0), sauvegardes dans un dossier temporaire (jamais outils_wled/sauvegardes/, qui en
contient de vraies). Le faux module n'inscrit rien pendant son mutisme : un GET /json/info apres le dernier POST /upload prouve
l'attente du retour. Ce qu'il ne sait pas produire (envoi refuse, coupure, erreur systeme) passe par un espion autour de
build_http.poste_multipart.
"""
import contextlib
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

DOSSIER_BANC = tempfile.mkdtemp(prefix="banc_build_sauvegarde_")      # pose AVANT l'import : le vrai poste n'est jamais touche
os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER_BANC

from outils_wled.commun import acces_web  # noqa: E402
from outils_wled.outils.build import build_http, build_sauvegarde as bs  # noqa: E402
from outils_wled.outils.faux_module import faux_module  # noqa: E402

ECHECS = []
build_http.ATTENTE_PIN = 0.05       # le faux module n'impose pas le delai de 3 s entre deux saisies : le banc ne l'attend pas
SAUV = Path(DOSSIER_BANC) / "sauvegardes"
PIN = "x7Q9"          # des lettres : jamais confondu avec les chiffres d'un horodatage dans un message ou un nom
# psk : absent d'un vrai cfg.json (pskl seulement ; mots de passe dans wsec.json), mis ici pour tester le masquage
CFG1 = {"id": {"mdns": "wled-essai", "name": "Cuisine"},
        "nw": {"ins": [{"ssid": "Maison", "psk": "wifi-secret-1", "pskl": 13}]},
        "hw": {"led": {"total": 30, "ins": [{"start": 0, "len": 30, "pin": [16]}]}},
        "if": {"mqtt": {"en": False, "psk": ""}}, "um": {}}
CFG2 = {"id": {"mdns": "wled-essai", "name": "Salon"},
        "nw": {"ins": [{"ssid": "Maison", "psk": "wifi-secret-2", "pskl": 13}]},
        "hw": {"led": {"total": 30, "ins": [{"start": 0, "len": 60, "pin": [16]}, {"start": 60, "len": 10, "pin": [17]}]}},
        "if": {"mqtt": {"en": False, "psk": "mqtt-secret"}}}
PRESETS1 = {"0": {}, "1": {"n": "Chaud", "seg": [{"col": [[255, 160, 0]]}]}}
PRESETS2 = {"0": {}, "1": {"n": "Froid", "seg": [{"col": [[255, 160, 0]]}]}, "2": {"n": "Nuit"}}
ECARTS_CFG = [{"cle": "id.name", "avant": "Cuisine", "apres": "Salon"},
              {"cle": "nw.ins[0].psk", "avant": "***", "apres": "***"},
              {"cle": "hw.led.ins[0].len", "avant": 30, "apres": 60},
              {"cle": "if.mqtt.psk", "avant": "", "apres": "***"},
              {"cle": "um", "avant": {}, "apres": None},
              {"cle": "hw.led.ins[1].start", "avant": None, "apres": 60},
              {"cle": "hw.led.ins[1].len", "avant": None, "apres": 10},
              {"cle": "hw.led.ins[1].pin[0]", "avant": None, "apres": 17}]
ECARTS_PRESETS = [{"cle": "presets.1.n", "avant": "Chaud", "apres": "Froid"},
                  {"cle": "presets.2.n", "avant": None, "apres": "Nuit"}]


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def octets(objet):
    return json.dumps(objet, separators=(",", ":")).encode("utf-8")


@contextlib.contextmanager
def module(cfg=CFG1, presets=PRESETS1, **etat):
    """Faux module sur 127.0.0.1:0 dans un thread ; rend ("127.0.0.1:port", etat). `presets` None : pas de presets.json."""
    fichiers = {"/cfg.json": octets(cfg)}
    if presets is not None:
        fichiers["/presets.json"] = octets(presets)
    complet = {"nom": "Faux WLED", "mac": "0a0b0c0d0e0f", "temps_reel": False, "noeuds": [], "coupure": 0.3, "fichiers": fichiers}
    complet.update(etat)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), faux_module.fabrique_gestionnaire(complet, acces_web.Acces(0, True, "faux module WLED")))
    threading.Thread(target=srv.serve_forever, args=(0.05,), daemon=True).start()
    try:
        yield f"127.0.0.1:{srv.server_address[1]}", complet
    finally:
        srv.shutdown()
        srv.server_close()


@contextlib.contextmanager
def espion(remplace=None):
    """Enveloppe build_http.poste_multipart : rend la liste des (chemin, nom de fichier) envoyes. `remplace` : {nom de
    fichier: f(reel, hote, chemin, champs, fichier, delai)} remplace l'envoi de ce fichier."""
    vus, reel = [], build_http.poste_multipart

    def enveloppe(hote, chemin, champs, fichier, delai, *a, **k):
        vus.append((chemin, fichier[1]))
        faux = (remplace or {}).get(fichier[1])
        return faux(reel, hote, chemin, champs, fichier, delai) if faux else reel(hote, chemin, champs, fichier, delai, *a, **k)

    build_http.poste_multipart = enveloppe
    try:
        yield vus
    finally:
        build_http.poste_multipart = reel


def issue(appel):
    try:
        return appel()
    except Exception as erreur:
        return erreur


def port_ferme():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def fichiers(env):
    d = SAUV / env
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else []


def cree(env, nom, presets=True, cfg=b"{}"):
    """Sauvegarde fabriquee a la main (nom et contenu choisis)."""
    d = SAUV / env
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{nom}_cfg.json").write_bytes(cfg)
    if presets:
        (d / f"{nom}_presets.json").write_bytes(octets(PRESETS1))


def lit(env, nom):
    presets = SAUV / env / f"{nom}_presets.json"
    return (SAUV / env / f"{nom}_cfg.json").read_bytes(), presets.read_bytes() if presets.exists() else None


def pose(etat, cfg, presets):
    etat["fichiers"]["/cfg.json"] = octets(cfg)
    if presets is not None:
        etat["fichiers"]["/presets.json"] = octets(presets)


def essai_prend():
    env = "essai-prend"
    with module() as (hote, etat):
        fiche = bs.prend(SAUV, env, hote, "manuelle")
        nom = fiche["nom"]
        verifie((sorted(fiche), bool(re.fullmatch(r"\d{8}-\d{6}_manuelle", nom)), bool(re.fullmatch(r"\d\d/\d\d/\d{4} \d\d:\d\d:\d\d", fiche["date"])),
                 fiche["origine"], fiche["presets"]), (["date", "nom", "origine", "presets"], True, True, "manuelle", True),
                "prend : fiche {nom AAAAMMJJ-HHMMSS_origine, origine, date JJ/MM/AAAA HH:MM:SS, presets}")
        verifie((fichiers(env), lit(env, nom)), ([f"{nom}_cfg.json", f"{nom}_presets.json"], (octets(CFG1), octets(PRESETS1))),
                "prend : _cfg.json et _presets.json ecrits, octets du module gardes tels quels")
        verifie((etat["requetes"], bs.liste(SAUV, env)), ([("GET", "/cfg.json"), ("GET", "/presets.json")], [fiche]), "prend : lectures seulement, sauvegarde listee")
        verifie((bs.prend(SAUV, env, hote, "manuelle")["nom"] != nom, len(bs.liste(SAUV, env))), (True, 2), "prend : deux prises dans la meme seconde, deux sauvegardes")
    sans = "essai-sans-presets"
    with module(presets=None, pin=PIN) as (hote, _):
        fiche = bs.prend(SAUV, sans, hote, "avant-flash")
        verifie((fiche["presets"], fiche["origine"], fichiers(sans)), (False, "avant-flash", [f"{fiche['nom']}_cfg.json"]),
                "prend : presets.json absent (404) -> sauvegarde sans presets ; un module a PIN se lit sans PIN (GET non protege)")
    rien = "essai-rien"
    # cfg.json absent (404) : essai_module_vierge
    cas = [("cfg.json qui n'est pas du JSON", lambda e: e["fichiers"].update({"/cfg.json": b"<html>"})),
           ("cfg.json qui n'est pas un objet", lambda e: e["fichiers"].update({"/cfg.json": b"[1]"})),
           ("cfg.json vide", lambda e: e["fichiers"].update({"/cfg.json": b""})),
           ("presets.json tronque", lambda e: e["fichiers"].update({"/presets.json": b'{"0":{'})),
           ("cfg.json plus long que ce que requete lit",
            lambda e: e["fichiers"].update({"/cfg.json": b'{"x":"' + b"a" * (build_http.CORPS_MAX + 10) + b'"}'}))]
    for libelle, abime in cas:
        with module() as (hote, etat):
            abime(etat)
            erreur = issue(lambda: bs.prend(SAUV, rien, hote, "manuelle"))
        verifie((type(erreur), fichiers(rien)), (RuntimeError, []), f"prend : {libelle} -> RuntimeError, rien d'ecrit")
    for libelle, statuts in [("cfg.json en 500", {"/cfg.json": 500, "/presets.json": 200}), ("presets.json en 500", {"/cfg.json": 200, "/presets.json": 500})]:
        with mock.patch.object(build_http, "requete", lambda hote, methode, chemin, *a, **k: (statuts[chemin], b"{}")):
            erreur = issue(lambda: bs.prend(SAUV, rien, "127.0.0.1:9", "manuelle"))
        verifie((type(erreur), fichiers(rien)), (RuntimeError, []), f"prend : {libelle} -> RuntimeError, rien d'ecrit")
    verifie((isinstance(issue(lambda: bs.prend(SAUV, rien, f"127.0.0.1:{port_ferme()}", "manuelle")), OSError), fichiers(rien)), (True, []), "prend : module injoignable -> OSError, rien d'ecrit")
    with module() as (hote, etat):
        erreurs = [issue(lambda: bs.prend(SAUV, rien, hote, "inconnue")), issue(lambda: bs.prend(SAUV, "..", hote, "manuelle")),
                   issue(lambda: bs.prend(SAUV, "a/b", hote, "manuelle")), issue(lambda: bs.prend(SAUV, "", hote, "manuelle"))]
        verifie(([type(e) for e in erreurs], etat["requetes"]), ([ValueError] * 4, []), "prend : origine ou env invalide -> ValueError, module pas interroge")
    original = Path.write_bytes

    def echoue(self, donnees):
        if self.name.endswith("_cfg.json"):
            raise OSError("disque plein")
        return original(self, donnees)

    with module() as (hote, _), mock.patch.object(Path, "write_bytes", echoue):
        erreur = issue(lambda: bs.prend(SAUV, rien, hote, "manuelle"))
    verifie((isinstance(erreur, OSError), fichiers(rien)), (True, []), "prend : ecriture de cfg.json qui echoue -> OSError, pas de _presets.json orphelin")


def essai_liste_et_noms():
    env = "essai-liste"
    verifie(bs.liste(SAUV, env), [], "liste : env sans dossier -> []")
    cree(env, "20261209-211542_manuelle")                    # le format des vraies sauvegardes de la cuisine
    cree(env, "20261210-080000_avant-flash", presets=False)
    cree(env, "20261208-235959_avant-restauration")
    for etranger in ("notes_cfg.json", "20261209-211542_inconnue_cfg.json", "20261209-211542_manuelle_cfg.json.bak",
                     "2026120-211542_manuelle_cfg.json", "20261211-000000_manuelle_presets.json"):
        (SAUV / env / etranger).write_bytes(b"{}")
    verifie([(f["nom"], f["origine"], f["date"], f["presets"]) for f in bs.liste(SAUV, env)],
            [("20261210-080000_avant-flash", "avant-flash", "10/12/2026 08:00:00", False),
             ("20261209-211542_manuelle", "manuelle", "09/12/2026 21:15:42", True),
             ("20261208-235959_avant-restauration", "avant-restauration", "08/12/2026 23:59:59", True)],
            "liste : plus recente d'abord, date lue du nom, fichiers etrangers et presets orphelin ignores")
    avant = fichiers(env)
    invalides = ["..\\x", "../x", "x", "", "20261209-211542_manuelle_cfg.json", "20261209-211542_manuelle\n", "20261209-211542_inconnue",
                 "..\\..\\20261209-211542_manuelle", "٢٠٢٦١٢٠٩-٢١١٥٤٢_manuelle", None, 7]
    with module() as (hote, etat):
        for nom in invalides:
            appels = [lambda: bs.compare(SAUV, env, nom, hote=hote), lambda: bs.compare(SAUV, env, "20261209-211542_manuelle", autre=nom),
                      lambda: bs.restaure(SAUV, env, nom, hote, PIN), lambda: bs.supprime(SAUV, env, [nom])]
            verifie([type(issue(a)) for a in appels], [ValueError] * 4, f"nom {nom!r} refuse (ValueError) par compare, autre, restaure, supprime")
        absent = "20261201-000000_manuelle"
        appels = [lambda: bs.compare(SAUV, env, absent, hote=hote), lambda: bs.compare(SAUV, env, "20261209-211542_manuelle", autre=absent),
                  lambda: bs.restaure(SAUV, env, absent, hote, PIN), lambda: bs.supprime(SAUV, env, [absent])]
        verifie([type(issue(a)) for a in appels], [LookupError] * 4, "nom valide mais absent -> LookupError")
        verifie((etat["requetes"], fichiers(env)), ([], avant), "noms refuses : module pas interroge, dossier intact")
        for env_mauvais in ("..", "a/b", "a\\b", "", ".x", "-x", None):
            appels = [lambda: bs.liste(SAUV, env_mauvais), lambda: bs.prend(SAUV, env_mauvais, hote, "manuelle"),
                      lambda: bs.compare(SAUV, env_mauvais, "20261209-211542_manuelle", hote=hote), lambda: bs.supprime(SAUV, env_mauvais, ["x"]),
                      lambda: bs.restaure(SAUV, env_mauvais, "20261209-211542_manuelle", hote, PIN), lambda: bs.purge(SAUV, env_mauvais)]
            verifie([type(issue(a)) for a in appels], [ValueError] * 6, f"env {env_mauvais!r} refuse (ValueError) partout")


def essai_compare():
    env = "essai-compare"
    with module() as (hote, etat):
        b1 = bs.prend(SAUV, env, hote, "manuelle")["nom"]
        verifie(bs.compare(SAUV, env, b1, hote=hote), [], "compare : identique au module -> []")
        pose(etat, CFG2, PRESETS2)
        b2 = bs.prend(SAUV, env, hote, "avant-flash")["nom"]
        verifie(bs.compare(SAUV, env, b1, autre=b2), ECARTS_CFG + ECARTS_PRESETS,
                "compare : deux sauvegardes, cles a.b[2].c, ajouts et retraits, vide {} gardes, presets prefixes")
        avant = fichiers(env)
        ecarts = bs.compare(SAUV, env, b1, hote=hote)
        verifie((ecarts, fichiers(env)), (ECARTS_CFG + ECARTS_PRESETS, avant), "compare : contre le module en ligne, rien d'enregistre")
        verifie((bs.compare(SAUV, env, b2, autre=b1)[0], "secret" in repr(ecarts)), ({"cle": "id.name", "avant": "Salon", "apres": "Cuisine"}, False), "compare : sens nom -> autre ; psk masques")
        verifie(type(issue(lambda: bs.compare(SAUV, env, b1))), ValueError, "compare : ni autre ni hote -> ValueError")
    with module(presets=None) as (hote, etat):
        sans = bs.prend(SAUV, env, hote, "manuelle")["nom"]
        pose(etat, CFG2, PRESETS2)
        verifie(bs.compare(SAUV, env, sans, autre=b2), ECARTS_CFG, "compare : sans presets d'un cote, seuls les cfg.json sont compares")
        verifie(bs.compare(SAUV, env, sans, hote=hote), ECARTS_CFG, "compare : presets du module ignores si la sauvegarde n'en a pas")
    verifie(isinstance(issue(lambda: bs.compare(SAUV, env, b1, hote=f"127.0.0.1:{port_ferme()}")), OSError), True, "compare : module injoignable -> OSError")
    cree(env, "20261201-000000_manuelle", cfg=b"pas du json")
    verifie(type(issue(lambda: bs.compare(SAUV, env, "20261201-000000_manuelle", autre=b1))), RuntimeError, "compare : sauvegarde illisible -> RuntimeError")


def restaure(env, hote, etat, nom, pin=PIN, attente=(10.0, 0.05)):
    """restaure() sur un module age de 100 s : le retour se prouve par un uptime plus petit."""
    etat["demarre_a"] -= 100
    return bs.restaure(SAUV, env, nom, hote, pin, attente)


def essai_restaure():
    env = "essai-restaure"
    with module(pin=PIN) as (hote, etat):
        b1 = bs.prend(SAUV, env, hote, "manuelle")["nom"]
        pose(etat, CFG2, PRESETS2)
        age = etat["demarre_a"] - 100
        etat["requetes"].clear()
        with espion() as envois:
            ecarts = restaure(env, hote, etat, b1)
        verifie(ecarts, [], "restaure : sauvegarde restauree, aucun ecart restant")
        verifie(envois, [("/upload", "/presets.json"), ("/upload", "/cfg.json")], "restaure : presets.json envoye AVANT cfg.json (cfg.json fait redemarrer)")
        verifie((etat["fichiers"]["/cfg.json"], etat["fichiers"]["/presets.json"]), (octets(CFG1), octets(PRESETS1)), "restaure : fichiers du module remplaces")
        avants = [f for f in bs.liste(SAUV, env) if f["origine"] == "avant-restauration"]
        verifie((len(avants), lit(env, avants[0]["nom"])), (1, (octets(CFG2), octets(PRESETS2))), "restaure : sauvegarde avant-restauration (etat d'avant) creee")
        dernier = max(i for i, r in enumerate(etat["requetes"]) if r == ("POST", "/upload"))
        verifie((("GET", "/json/info") in etat["requetes"][dernier + 1:], etat["demarre_a"] > age), (True, True),
                "restaure : redemarrage attendu (info relu apres le dernier envoi, module redemarre)")
    with module(presets=None, pin=PIN) as (hote, etat):          # sauvegarde sans presets : ceux du module restent
        sans = bs.prend(SAUV, env, hote, "manuelle")["nom"]
        pose(etat, CFG2, PRESETS2)
        with espion() as envois:
            ecarts = restaure(env, hote, etat, sans)
        verifie((ecarts, envois, etat["fichiers"]["/cfg.json"], etat["fichiers"]["/presets.json"]),
                ([], [("/upload", "/cfg.json")], octets(CFG1), octets(PRESETS2)), "restaure : sauvegarde sans presets -> presets du module intacts, hors des ecarts")
    with module(pin=PIN) as (hote, etat):
        b1 = bs.prend(SAUV, env, hote, "manuelle")["nom"]
        pose(etat, CFG2, PRESETS2)
        avant = dict(etat["fichiers"])
        with espion() as envois:
            sans_pin = issue(lambda: restaure(env, hote, etat, b1, pin=""))
            faux_pin = issue(lambda: restaure(env, hote, etat, b1, pin="zzzz"))
        verifie((type(sans_pin), type(faux_pin), "avant-restauration" in f"{sans_pin}{faux_pin}", isinstance(faux_pin, PermissionError)),
                (bs.PinRefuse, bs.PinRefuse, True, True), "restaure : PIN absent ou faux -> PinRefuse (une PermissionError), qui cite la sauvegarde d'avant")
        verifie((envois, etat["fichiers"] == avant, [r for r in etat["requetes"] if r[0] == "POST"], "zzzz" in f"{sans_pin}{faux_pin}"),
                ([], True, [("POST", "/json")] * 2, False), "restaure : sans PIN aucune saisie ; PIN faux deux essais ; rien d'envoye ; PIN absent du message")
    verifie(any(PIN.encode() in p.read_bytes() for p in SAUV.rglob("*") if p.is_file()), False, "restaure : le PIN n'est dans aucun fichier du dossier de sauvegardes")


def essai_restaure_echecs():
    env = "essai-echecs"

    def coupe(reel, *envoi):
        reel(*envoi)
        raise ConnectionResetError("coupee par le redemarrage")

    def systeme(*envoi):
        raise PermissionError(10013, "acces refuse")            # une erreur du poste, pas un refus du module

    with module(pin=PIN) as (hote, etat):
        b1 = bs.prend(SAUV, env, hote, "manuelle")["nom"]
        pose(etat, CFG2, PRESETS2)
        with espion({"/cfg.json": coupe}):
            ecarts = restaure(env, hote, etat, b1)
        verifie((ecarts, etat["fichiers"]["/cfg.json"]), ([], octets(CFG1)), "restaure : connexion coupee par le redemarrage -> tolere, le retour et la relecture jugent")
        pose(etat, CFG2, None)
        def normalise(reel, *envoi):                                  # le module reecrit sa configuration apres l'envoi
            reel(*envoi)
            etat["fichiers"]["/cfg.json"] = octets(dict(CFG1, id={"mdns": "wled-essai", "name": "Normalise"}))
            return 200, b""

        with espion({"/cfg.json": normalise}):
            ecarts = restaure(env, hote, etat, b1)
        verifie(ecarts, [{"cle": "id.name", "avant": "Cuisine", "apres": "Normalise"}], "restaure : ecarts restants rendus (module qui reecrit sa configuration)")
        for libelle, remplace, type_erreur, mot in [
                ("presets refuse (500)", {"/presets.json": lambda *a: (500, b"")}, RuntimeError, "500"),
                ("cfg refuse (500)", {"/cfg.json": lambda *a: (500, b"")}, RuntimeError, "500"),
                ("PIN perdu pendant l'envoi (401)", {"/cfg.json": lambda *a: (401, b"")}, bs.PinRefuse, "PIN"),
                ("module qui ne redemarre pas", {"/cfg.json": lambda *a: (200, b"")}, RuntimeError, "redémarré"),
                ("erreur systeme a l'envoi de presets.json", {"/presets.json": systeme}, RuntimeError, "10013"),
                ("erreur systeme a l'envoi de cfg.json (pas une coupure)", {"/cfg.json": systeme}, RuntimeError, "10013")]:
            avant = len(bs.liste(SAUV, env))
            with espion(remplace) as envois:
                erreur = issue(lambda: bs.restaure(SAUV, env, b1, hote, PIN, (0.5, 0.05)))
            verifie((type(erreur), mot in str(erreur), PIN in str(erreur)), (type_erreur, True, False), f"restaure : {libelle} -> {type_erreur.__name__}")
            verifie("avant-restauration" in str(erreur), True, f"restaure : {libelle} -> le message donne la sauvegarde d'avant")
            verifie(len(bs.liste(SAUV, env)), avant + 1, f"restaure : {libelle} -> sauvegarde avant-restauration deja prise")
            if libelle.startswith("presets"):
                verifie(envois, [("/upload", "/presets.json")], "restaure : presets refuse -> cfg.json pas envoye")
        with mock.patch.object(build_http, "deverrouille", side_effect=PermissionError(10013, "acces refuse")):
            erreur = issue(lambda: bs.restaure(SAUV, env, b1, hote, PIN, (0.5, 0.05)))
        verifie((type(erreur), "avant-restauration" in str(erreur)), (RuntimeError, True), "restaure : erreur systeme au deverrouillage -> RuntimeError, pas un refus de PIN")
        with mock.patch.object(bs, "compare", side_effect=LookupError("sauvegarde absente : x")):
            erreur = issue(lambda: bs.restaure(SAUV, env, b1, hote, PIN, (0.5, 0.05)))
        verifie((type(erreur), "avant-restauration" in str(erreur)), (RuntimeError, True), "restaure : sauvegarde disparue avant la relecture -> RuntimeError qui cite la sauvegarde d'avant")
        with espion() as envois, mock.patch.object(build_http.client_wled, "info", return_value=None):      # uptime lu avant le premier envoi
            erreur = issue(lambda: bs.restaure(SAUV, env, b1, hote, PIN, (0.5, 0.05)))
        verifie((type(erreur), envois, "avant-restauration" in str(erreur)), (RuntimeError, [], True), "restaure : uptime illisible -> refuse avant tout envoi (rien de moitie restaure)")
    with module(coupure=0.0) as (hote, etat):                         # redemarre sans jamais se taire : seul l'uptime le prouve
        b1 = bs.prend(SAUV, env, hote, "manuelle")["nom"]
        pose(etat, CFG2, PRESETS2)
        verifie((issue(lambda: restaure(env, hote, etat, b1, "", (5.0, 0.05))), etat["fichiers"]["/cfg.json"]), ([], octets(CFG1)),
                "restaure : module sans PIN (pin vide) ; redemarrage sans silence prouve par l'uptime plus petit")
    with module(pin=PIN) as (hote, etat):
        b1 = bs.prend(SAUV, env, hote, "manuelle")["nom"]
        etat["demarre_a"] -= 100
        etat["coupure"] = None                                       # le module ne revient jamais
        erreur = issue(lambda: bs.restaure(SAUV, env, b1, hote, PIN, (1.0, 0.1)))
        verifie((type(erreur), "revenu" in str(erreur)), (RuntimeError, True), "restaure : module qui ne revient pas -> RuntimeError apres le delai")
    cree(env, "20261201-000000_manuelle", cfg=b"pas du json")
    with module() as (hote, etat):
        avant = fichiers(env)
        erreur = issue(lambda: bs.restaure(SAUV, env, "20261201-000000_manuelle", hote, PIN))
        verifie((type(erreur), etat["requetes"], fichiers(env)), (RuntimeError, [], avant), "restaure : sauvegarde illisible -> refusee avant tout envoi et toute prise")


def essai_module_vierge():
    """Module tout juste flashe apres effacement : GET /cfg.json en 404 tant qu'il n'a rien ecrit (recette du 2026-12-12)."""
    env = "essai-vierge"
    with module() as (hote, _):
        b1 = bs.prend(SAUV, env, hote, "manuelle")["nom"]
    with module(fichiers={}) as (hote, etat):
        erreur = issue(lambda: bs.prend(SAUV, env, hote, "manuelle"))
        verifie((type(erreur), "cfg.json" in str(erreur), len(bs.liste(SAUV, env))), (bs.ModuleVierge, True, 1),
                "prend : module sans cfg.json (404) -> ModuleVierge, rien d'ecrit")
        ecarts = issue(lambda: bs.compare(SAUV, env, b1, hote=hote))
        verifie(isinstance(ecarts, list) and {"cle": "id.name", "avant": "Cuisine", "apres": None} in ecarts, True,
                "compare : module sans cfg.json -> vu vide, les cles de la sauvegarde en ecart")
        ecarts = issue(lambda: restaure(env, hote, etat, b1, pin=""))
        verifie((ecarts, etat["fichiers"].get("/cfg.json"), [f["origine"] for f in bs.liste(SAUV, env)]), ([], octets(CFG1), ["manuelle"]),
                "restaure : module sans cfg.json -> restaure, sans sauvegarde d'avant (rien a sauvegarder)")


def essai_restaure_ip_fixe():
    """Sauvegarde qui donne au module une IP fixe : il revient a cette adresse, pas a celle d'avant (recette du 2026-12-12)."""
    def avec(wifi):
        return {**CFG1, "nw": {"ins": [{"ssid": "Maison", "pskl": 13, **wifi}]}}

    fixe = {"ip": [192, 0, 2, 20], "gw": [192, 0, 2, 1], "sn": [255, 255, 255, 0]}
    cas = [("192.0.2.10", avec(fixe)), ("192.0.2.10:8080", avec(fixe)), ("192.0.2.10", avec({**fixe, "gw": [0, 0, 0, 0]})),
           ("192.0.2.10", avec({**fixe, "ip": [0, 0, 0, 0]})), ("192.0.2.10", {}), ("192.0.2.10", avec({**fixe, "ip": [192, 0, 2, "x"]})),
           ("192.0.2.10", avec({**fixe, "ip": [192, 0, 2, 300]})), ("192.0.2.10", {"nw": {"ins": "rien"}}), ("192.0.2.10", {"nw": []})]
    verifie([bs.hote_apres(h, c) for h, c in cas],
            ["192.0.2.20", "192.0.2.20:8080"] + ["192.0.2.10"] * 7,
            "hote_apres : IP fixe si ip et passerelle non nulles (port garde), sinon l'adresse d'avant ; valeurs illisibles ignorees")
    env = "essai-ip-fixe"
    with module(cfg=avec({"ip": [127, 0, 0, 1], "gw": [127, 0, 0, 254], "sn": [255, 0, 0, 0]})) as (hote, etat):
        nom = bs.prend(SAUV, env, hote, "manuelle")["nom"]
        ancien = "localhost:" + hote.rpartition(":")[2]       # le module joint par un autre nom revient a l'IP fixe de la sauvegarde
        vus, reel = [], build_http.attend_retour

        def note(h, *a, **k):
            vus.append(h)
            return reel(h, *a, **k)

        with mock.patch.object(build_http, "attend_retour", note):
            ecarts = issue(lambda: restaure(env, ancien, etat, nom, pin=""))
        verifie((ecarts, vus), ([], [hote]), "restaure : sauvegarde a IP fixe -> retour attendu et relecture a cette adresse, port garde")


def essai_supprime():
    env = "essai-supprime"
    for nom in ("20261201-000000_manuelle", "20261202-000000_avant-flash", "20261203-000000_manuelle"):
        cree(env, nom, presets=nom.endswith("flash"))
    erreurs = [issue(lambda: bs.supprime(SAUV, env, ["20261201-000000_manuelle", "20261209-000000_manuelle"])),
               issue(lambda: bs.supprime(SAUV, env, ["20261201-000000_manuelle", "..\\x"])),
               issue(lambda: bs.supprime(SAUV, env, [])), issue(lambda: bs.supprime(SAUV, env, "20261201-000000_manuelle"))]
    verifie(([type(e) for e in erreurs], len(fichiers(env))), ([LookupError, ValueError, ValueError, ValueError], 4),
            "supprime : un nom absent ou invalide, une liste vide -> erreur, rien d'efface")
    rendu = bs.supprime(SAUV, env, ["20261202-000000_avant-flash", "20261201-000000_manuelle", "20261201-000000_manuelle"])
    verifie((sorted(rendu), fichiers(env)), (["20261201-000000_manuelle", "20261202-000000_avant-flash"], ["20261203-000000_manuelle_cfg.json"]),
            "supprime : _cfg.json et _presets.json effaces, doublon ignore, le reste intact")
    with mock.patch.object(Path, "unlink", side_effect=PermissionError(13, "fichier verrouille")):
        erreur = issue(lambda: bs.supprime(SAUV, env, ["20261203-000000_manuelle"]))
    verifie((type(erreur), len(fichiers(env))), (RuntimeError, 1), "supprime : erreur systeme a l'effacement -> RuntimeError (pas un refus de PIN)")


def essai_purge():
    env, autre = "essai-purge", "essai-purge-autre"
    maintenant = time.mktime((2026, 12, 10, 12, 0, 0, 0, 0, -1))

    def nom(origine, jours, repere=maintenant):
        return f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(repere - jours * 86400))}_{origine}"

    for jours in (10, 100, 150, 160, 170, 180, 190, 200):
        cree(env, nom("avant-flash", jours))
    for jours in (1, 2, 3, 4, 5, 90, 91):
        cree(env, nom("avant-restauration", jours))
    for jours in (300, 400, 500, 600, 700, 800, 900):
        cree(env, nom("manuelle", jours))
    cree(autre, nom("avant-flash", 400))
    avant = fichiers(env)
    effacees = bs.purge(SAUV, env, maintenant)
    attendu = sorted([nom("avant-flash", j) for j in (180, 190, 200)] + [nom("avant-restauration", 91)])
    verifie((sorted(effacees), sorted(set(avant) - set(fichiers(env)))), (attendu, sorted([f"{n}_{s}.json" for n in attendu for s in ("cfg", "presets")])),
            "purge : automatiques au-dela des 5 plus recentes ET de plus de 90 jours (90 j gardé, 91 j efface), _cfg.json et _presets.json, rien d'autre")
    verifie((len([f for f in fichiers(env) if "manuelle" in f]), len(fichiers(autre)), bs.purge(SAUV, env, maintenant)), (14, 2, []),
            "purge : jamais une manuelle, autre env intact, seconde passe sans rien a effacer")
    neuf = "essai-purge-prise"
    maintenant = time.time()
    for jours in (100, 110, 120, 130, 140, 150, 160):
        cree(neuf, nom("avant-flash", jours, maintenant))
    with module() as (hote, _):
        bs.prend(SAUV, neuf, hote, "manuelle")
        verifie(len(bs.liste(SAUV, neuf)), 8, "prend : une prise manuelle ne purge rien")
        with mock.patch.object(Path, "unlink", side_effect=PermissionError(32, "fichier ouvert")):      # purge impossible (WinError 32)
            verifie((type(issue(lambda: bs.prend(SAUV, neuf, hote, "avant-flash"))), len(bs.liste(SAUV, neuf))), (dict, 9), "prend : purge impossible -> la prise automatique reussit, rien n'est purge")
        bs.prend(SAUV, neuf, hote, "avant-flash")
    verifie(len(bs.liste(SAUV, neuf)), 6, "prend : une prise automatique purge (5 avant-flash gardees, 4 de plus de 90 j tombees, la manuelle reste)")
    env2 = "essai-purge-restaure"                     # 6 avant-flash de plus de 90 j : la plus ancienne est purgeable, et c'est celle qu'on restaure
    for jours in range(100, 106):
        cree(env2, nom("avant-flash", jours, maintenant), cfg=octets(CFG2))
    source = nom("avant-flash", 105, maintenant)
    with module() as (hote, etat):
        ecarts = issue(lambda: restaure(env2, hote, etat, source))
        verifie((ecarts, (SAUV / env2 / (source + "_cfg.json")).exists(), etat["fichiers"]["/cfg.json"], len(bs.liste(SAUV, env2))), ([], True, octets(CFG2), 7),
                "restaure : la prise avant-restauration ne purge pas la sauvegarde restauree (module restaure, aucune erreur)")


def essai_verrou():
    env, nom = "essai-verrou", "20261201-000000_manuelle"
    cree(env, nom)
    with module() as (hote, etat), bs._VERROU, ThreadPoolExecutor(1) as autre:       # le verrou tenu ici : l'autre fil est refuse
        appels = {"prend": lambda: bs.prend(SAUV, env, hote, "manuelle"), "compare": lambda: bs.compare(SAUV, env, nom, hote=hote),
                  "restaure": lambda: bs.restaure(SAUV, env, nom, hote, PIN), "supprime": lambda: bs.supprime(SAUV, env, [nom]),
                  "purge": lambda: bs.purge(SAUV, env)}
        for libelle, appel in appels.items():
            verifie(type(autre.submit(issue, appel).result(10)), RuntimeError, f"verrou : {libelle} pendant une autre operation -> RuntimeError")
        verifie((etat["requetes"], len(bs.liste(SAUV, env))), ([], 1), "verrou : rien d'envoye ni d'efface ; liste reste lisible")
    with module() as (hote, _):
        verifie([type(issue(lambda: bs.compare(SAUV, env, nom, hote=hote))), type(issue(lambda: bs.supprime(SAUV, env, ["20261209-000000_manuelle"])))],
                [list, LookupError], "verrou : libere apres l'operation et apres une erreur (LookupError, pas RuntimeError)")


def main():
    try:
        for essai in (essai_prend, essai_liste_et_noms, essai_compare, essai_restaure, essai_restaure_echecs, essai_module_vierge, essai_restaure_ip_fixe, essai_supprime, essai_purge, essai_verrou):
            essai()
    finally:
        shutil.rmtree(DOSSIER_BANC, ignore_errors=True)
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(main())
