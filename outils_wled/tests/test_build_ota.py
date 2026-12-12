"""Banc de outils_wled.outils.build.build_ota (televersement d'un firmware par le reseau). Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_build_ota
Cible : le faux module (fil, 127.0.0.1:0, etat en dict), cree vieux de 100 s pour que l'uptime redescende apres l'envoi ; il se
tait 0,3 s en redemarrant. Ce qu'il ne sait pas produire (refus 500 ou 401 de sous-reseau, coupure, module qui ne redemarre pas
ou revient avec une autre release) passe par un espion autour de build_http.poste_multipart. Aucun reseau reel.
L'attente du retour est celle de build_http.attend_retour (testee dans test_build_http) : ici, ses trois issues vues d'envoie_firmware.
"""
import contextlib
import inspect
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

DOSSIER_BANC = tempfile.mkdtemp(prefix="banc_build_ota_")      # pose AVANT l'import : le vrai poste n'est jamais touche
os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER_BANC

from outils_wled.commun import acces_web  # noqa: E402
from outils_wled.outils.build import build_http, build_ota  # noqa: E402
from outils_wled.outils.faux_module import faux_module  # noqa: E402
from outils_wled.tests.aide_firmware import binaire  # noqa: E402

ECHECS = []
build_http.ATTENTE_PIN = 0.05       # le faux module n'impose pas le delai de 3 s entre deux saisies : le banc ne l'attend pas
PIN = "x7Q9"                        # des lettres : jamais confondu avec un chiffre d'un message ou d'un pourcentage
RELEASE = "ESP32-S3_16MB_opi"
RETOUR = (5.0, 0.5, 0.05)           # delai total, attente minimale, intervalle (s)
VERROU = "OTA verrouillée dans les réglages de sécurité du module"
SOUS_RESEAU = "refusé : client hors du sous-réseau autorisé (réglage OTA same-subnet du module) ou PIN reverrouillé entre-temps"
PAS_REDEMARRE = "le module n'a pas redémarré après l'envoi (uptime pas redescendu)"


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def issue(appel):
    try:
        return appel()
    except Exception as erreur:
        return erreur


@contextlib.contextmanager
def module(controle=None, **etat):
    """Faux module sur 127.0.0.1:0 dans un thread, demarre il y a 100 s ; rend ("127.0.0.1:port", etat)."""
    complet = {"nom": "Faux WLED", "mac": "0a0b0c0d0e0f", "temps_reel": False, "noeuds": [], "coupure": 0.3, "release": RELEASE,
               "demarre_a": time.monotonic() - 100}
    complet.update(etat)
    acces = acces_web.Acces(0, True, "faux module WLED")
    if controle:
        acces.controle = controle
    srv = ThreadingHTTPServer(("127.0.0.1", 0), faux_module.fabrique_gestionnaire(complet, acces))
    threading.Thread(target=srv.serve_forever, args=(0.05,), daemon=True).start()
    try:
        yield f"127.0.0.1:{srv.server_address[1]}", complet
    finally:
        srv.shutdown()
        srv.server_close()


@contextlib.contextmanager
def espion(remplace=None):
    """Enveloppe build_http.poste_multipart : rend la liste des (chemin, champs, champ du fichier, nom du fichier, delai)
    envoyes. `remplace(reel, hote, chemin, champs, fichier, delai, *a, **k)` tient lieu de l'envoi."""
    vus, reel = [], build_http.poste_multipart

    def enveloppe(hote, chemin, champs, fichier, delai, *a, **k):
        vus.append((chemin, list(champs), fichier[0], fichier[1], delai))
        if remplace:
            return remplace(reel, hote, chemin, champs, fichier, delai, *a, **k)
        return reel(hote, chemin, champs, fichier, delai, *a, **k)

    build_http.poste_multipart = enveloppe
    try:
        yield vus
    finally:
        build_http.poste_multipart = reel


def repond_501(handler):
    """controle du faux module : GET /update rendu en 501 (firmware compile sans OTA)."""
    if handler.command == "GET" and handler.path == "/update":
        handler.send_response(501)
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return False
    return True


def fichier(release, bourrage=0, nom="firmware.bin"):
    """firmware.bin d'essai de la release donnee (None : sans metadonnees) ; rend son chemin."""
    chemin = Path(DOSSIER_BANC) / nom
    chemin.write_bytes(binaire(release) + b"\0" * bourrage)
    return chemin


def lance(hote, firmware, rapports=None, **kw):
    kw.setdefault("retour", RETOUR)
    rapports = [] if rapports is None else rapports
    return build_ota.envoie_firmware("essai", hote, firmware, lambda *a: rapports.append(a), **kw)


def posts(etat, chemin):
    return len([r for r in etat["requetes"] if r == ("POST", chemin)])


def essai_succes():
    firmware = fichier(RELEASE)
    with module(release=RELEASE + "_V4") as (hote, etat), espion() as vus:          # _V4 : meme release une fois normalisee
        rapports = []
        resultat = lance(hote, firmware, rapports)
        verifie((sorted(resultat), resultat["release"], etat["release"]), (["release", "uptime_apres", "uptime_avant"], RELEASE, RELEASE),
                "succes : release du module relue apres le redemarrage (celle du binaire, sans _V4)")
        verifie((resultat["uptime_avant"] >= 100, resultat["uptime_apres"] < 5), (True, True), "succes : uptime redescendu")
        verifie(etat["requetes"][:4], [("GET", "/json/info"), ("GET", "/update"), ("GET", "/json/cfg"), ("POST", "/update")],
                "succes : info, etat OTA (2 lectures), puis POST /update, sans saisie de PIN")
        verifie(("GET", "/json/info") in etat["requetes"][4:], True, "succes : /json/info relu apres l'envoi")
        verifie([v[:4] for v in vus], [("/update", [], "update", "firmware.bin")], "succes : un seul envoi, sans skipValidation")
        verifie(vus[0][4] >= 60, True, "succes : delai de l'envoi large (>= 60 s)")
        etapes = [e for e, _, _ in rapports]
        pourcents = [p for _, p, _ in rapports]
        verifie(([e for i, e in enumerate(etapes) if not i or e != etapes[i - 1]], pourcents == sorted(pourcents),
                 pourcents[0], pourcents[-1], all(isinstance(p, int) for p in pourcents)),
                (["controle", "envoi", "redemarrage", "termine"], True, 0, 100, True), "succes : evenements croissants, de 0 a 100 %")
    with module() as (hote, etat):
        rapports = []
        lance(hote, fichier(RELEASE, 1_300_000, "gros.bin"), rapports)          # ~160 morceaux de 8 Kio pour 70 pourcents
        envoi = [p for e, p, _ in rapports if e == "envoi"]
        verifie((envoi == sorted(set(envoi)), envoi[0], envoi[-1]), (True, 15, 85), "succes : un evenement par pourcent gagne, strictement croissant, de 15 a 85 %")
    parametres = inspect.signature(build_ota.envoie_firmware).parameters
    verifie([parametres[n].default for n in ("pin", "forcer", "arret", "retour")], ["", False, None, (90.0, 15.0, 2.0)], "signature : valeurs par defaut")


def essai_refus():
    """Refus avant l'envoi du firmware : message exact, aucun POST /update, release du module intacte."""
    petit, autre, sans = fichier(RELEASE), fichier("ESP32", nom="autre.bin"), fichier(None, nom="sans.bin")
    differente = f"release différente : module {RELEASE}, firmware ESP32"
    cas = [("OTA absente (501)", {"controle": repond_501}, petit, "", "OTA absente de ce firmware", 0),
           ("OTA verrouillee", {"ota_lock": True}, petit, "", VERROU, 0),
           ("verrou et release differente : le verrou d'abord", {"ota_lock": True}, autre, "", VERROU, 0),
           ("release differente", {}, autre, "", differente, 0),
           ("firmware sans metadonnees", {}, sans, "", f"release différente : module {RELEASE}, firmware sans métadonnées", 0),
           ("PIN requis, aucun donne (aucune saisie : elle compterait comme un echec)", {"pin": PIN}, petit, "", "PIN requis ou refusé", 0),
           ("PIN requis et release differente : la release d'abord", {"pin": PIN}, autre, PIN, differente, 0),
           ("PIN faux (deux saisies)", {"pin": PIN}, petit, "zzzz", "PIN requis ou refusé", 2)]
    for libelle, etat_module, firmware, pin, message, saisies in cas:
        with module(**etat_module) as (hote, etat):
            rapports = []
            erreur = issue(lambda: lance(hote, firmware, rapports, pin=pin))
            verifie((type(erreur), str(erreur), posts(etat, "/update"), posts(etat, "/json"), etat["release"]), (RuntimeError, message, 0, saisies, RELEASE),
                    f"refus : {libelle}")
            verifie([s for s in (PIN, "zzzz") if s in f"{erreur}{rapports}{etat['requetes']}"], [],
                    f"refus : {libelle} : aucun PIN dans le message, les evenements ni les adresses")


def essai_pin():
    with module(pin=PIN) as (hote, etat):
        rapports = []
        resultat = lance(hote, fichier(RELEASE), rapports, pin=PIN)
        requetes = etat["requetes"]
        verifie((requetes.index(("POST", "/json")) < requetes.index(("POST", "/update")), "deverrouillage" in [e for e, _, _ in rapports], resultat["release"]),
                (True, True, RELEASE), "PIN : saisi par POST /json avant l'envoi, puis succes")
        verifie(PIN in f"{rapports}{resultat}{requetes}", False, "PIN : absent des evenements, du resultat et des adresses demandees")
    with module() as (hote, etat):
        lance(hote, fichier(RELEASE), pin=PIN)
        verifie(posts(etat, "/json"), 0, "PIN : donne mais pas demande par le module -> aucune saisie")
    reel = build_http.deverrouille
    with module(pin=PIN) as (hote, etat):
        def perd_le_pin(*a, **k):               # le module reverrouille ses reglages entre la saisie et l'envoi
            ok = reel(*a, **k)
            etat["pin_ok"] = False
            return ok

        build_http.deverrouille = perd_le_pin
        try:
            erreur = issue(lambda: lance(hote, fichier(RELEASE), pin=PIN))
        finally:
            build_http.deverrouille = reel
        verifie((type(erreur), str(erreur), etat["release"]), (RuntimeError, SOUS_RESEAU, RELEASE),
                "401 au POST alors que le PIN a ete accepte (faux module) -> refus de sous-reseau")


def essai_statuts():
    """Statut du POST /update : seul 200 passe ; le texte de la page ne compte jamais ; une coupure devient RuntimeError."""
    def coupe(reel, *a, **k):
        raise ConnectionResetError("coupee")

    cas = [("401 sans PIN (sous-reseau)", lambda reel, *a, **k: (401, b"Access Denied"), SOUS_RESEAU),
           ("500", lambda reel, *a, **k: (500, b"<h2>Update failed!</h2>"), "refusé par le module : 500"),
           ("404", lambda reel, *a, **k: (404, b""), "refusé par le module : 404"),
           ("204 (seul 200 passe)", lambda reel, *a, **k: (204, b""), "refusé par le module : 204"),
           ("coupure pendant l'envoi", coupe, "échange avec le module impossible : coupee")]
    for libelle, remplace, message in cas:
        with module() as (hote, etat), espion(remplace):
            rapports = []
            erreur = issue(lambda: lance(hote, fichier(RELEASE), rapports))
            verifie((type(erreur), str(erreur), "redemarrage" in [e for e, _, _ in rapports], etat["release"]), (RuntimeError, message, False, RELEASE),
                    f"statut : {libelle}")


def essai_retour():
    """Apres un envoi accepte (200) : le module doit se taire puis revenir, redemarrer, et rapporter la release du binaire."""
    def sans_redemarrer(etat):
        return lambda reel, *a, **k: (200, b"")

    def silence(secondes, uptime):                  # se tait `secondes` s puis revient avec cet uptime (le faux module ne sait pas etre muet avec
        def fabrique(etat):                         # un uptime choisi : on tient /json/info) ; le POST est accepte sans rien appliquer
            def remplace(reel, *a, **k):
                fin = time.monotonic() + secondes
                build_http.client_wled.info = lambda h, delai=1.5: None if time.monotonic() < fin else dict(info_reel(h, delai), uptime=uptime)
                return 200, b""
            return remplace
        return fabrique

    def autre_release(etat):                        # revient apres le redemarrage avec une autre release (retour arriere du bootloader)
        def remplace(reel, *a, **k):
            resultat = reel(*a, **k)
            etat["release"] = "AUTRE"
            return resultat
        return remplace

    info_reel = build_http.client_wled.info
    cas = [("jamais revenu", {"coupure": None}, None, (1.0, 0.3, 0.05), "le module n'a pas répondu 1 s après l'envoi", 0.9, 4),
           ("repond sans redemarrer : jugee des attente_min, pas du delai total", {}, sans_redemarrer, (10.0, 0.4, 0.05), PAS_REDEMARRE, 0.35, 3),
           ("silence puis uptime pas redescendu", {}, silence(0.2, 1000), RETOUR, PAS_REDEMARRE, 0.2, 4),
           ("silence puis uptime dans la continuite (coupure Wi-Fi : 100 s avant, 100 s apres 0,2 s, troncature comprise)", {}, silence(0.2, 100), RETOUR, PAS_REDEMARRE, 0.2, 4),
           ("release inattendue", {}, autre_release, RETOUR, f"release inattendue après l'envoi : AUTRE au lieu de {RELEASE}", 0.3, 4)]
    for libelle, etat_module, fabrique, retour, message, mini, maxi in cas:
        with module(**etat_module) as (hote, etat), espion(fabrique(etat) if fabrique else None):
            debut = time.monotonic()
            try:
                erreur = issue(lambda: lance(hote, fichier(RELEASE), retour=retour, pin=PIN))
            finally:
                build_http.client_wled.info = info_reel
            duree = time.monotonic() - debut
            verifie((type(erreur), str(erreur), mini <= duree < maxi), (RuntimeError, message, True), f"retour : {libelle} ({duree:.2f} s)")
    # module demarre depuis 1 s : revenu apres 4 s de silence avec 2 s d'uptime (reconnexion Wi-Fi), donc pas plus petit que l'uptime d'avant
    with module(demarre_a=time.monotonic() - 1) as (hote, etat), espion(silence(4.0, 2)(etat)):
        try:
            resultat = issue(lambda: lance(hote, fichier(RELEASE), retour=(10.0, 0.5, 0.05)))
        finally:
            build_http.client_wled.info = info_reel
        verifie((resultat["uptime_apres"], resultat["uptime_avant"] <= 2, resultat["release"]) if isinstance(resultat, dict) else resultat, (2, True, RELEASE),
                "retour : module demarre depuis 1 s, revenu apres 4 s avec 2 s d'uptime -> redemarrage reconnu (l'uptime ne baisse pas)")


def essai_forcer():
    autre, sans = fichier("ESP32", nom="autre.bin"), fichier(None, nom="sans.bin")
    with module() as (hote, etat), espion() as vus:
        erreur = issue(lambda: lance(hote, autre))
        verifie((type(erreur), vus, posts(etat, "/update")), (RuntimeError, [], 0), "forcer : sans lui, une autre release est refusee avant tout envoi")
        resultat = lance(hote, autre, forcer=True)
        verifie((resultat["release"], etat["release"], [v[1] for v in vus]), ("ESP32", "ESP32", [[("skipValidation", "1")]]),
                "forcer : skipValidation envoye avant le fichier, le module l'accepte et passe sur la release du binaire")
    with module() as (hote, etat):
        resultat = lance(hote, sans, forcer=True)
        verifie((resultat["release"], etat["release"]), (RELEASE, RELEASE), "forcer : firmware sans metadonnees accepte, rien a comparer apres l'envoi")


def essai_arret():
    gros = fichier(RELEASE, 400_000, "gros.bin")
    with module(release=RELEASE + "_V4") as (hote, etat):
        avant, rapports = etat["demarre_a"], []
        erreur = issue(lambda: lance(hote, gros, rapports, arret=lambda: any(e == "envoi" and p >= 40 for e, p, _ in rapports)))
        verifie((type(erreur), etat["release"], etat["demarre_a"], "redemarrage" in [e for e, _, _ in rapports]), (InterruptedError, RELEASE + "_V4", avant, False),
                "arret : pendant l'envoi -> InterruptedError, le module garde sa release et ne redemarre pas")
    with module() as (hote, etat):
        verifie((type(issue(lambda: lance(hote, gros, arret=lambda: True))), etat["requetes"]), (InterruptedError, []), "arret : deja vrai -> rien n'est envoye")
    with module(pin=PIN) as (hote, etat):
        rapports = []
        erreur = issue(lambda: lance(hote, gros, rapports, pin=PIN, arret=lambda: any(e == "deverrouillage" for e, _, _ in rapports)))
        verifie((type(erreur), posts(etat, "/json"), posts(etat, "/update")), (InterruptedError, 0, 0), "arret : au deverrouillage -> aucune saisie du PIN, rien d'envoye")
    with module(coupure=None, release=RELEASE + "_V4") as (hote, etat):
        rapports, debut = [], time.monotonic()
        erreur = issue(lambda: lance(hote, gros, rapports, retour=(30.0, 15.0, 0.05), arret=lambda: any(e == "redemarrage" for e, _, _ in rapports)))
        verifie((type(erreur), time.monotonic() - debut < 3, etat["release"]), (InterruptedError, True, RELEASE),
                "arret : pendant l'attente du retour (delai de 30 s) -> InterruptedError, mais le corps etait complet : la mise a jour est appliquee")


def essai_entrees():
    with module() as (hote, etat):
        for libelle, mauvais in [("vide", ""), ("avec /", "127.0.0.1/x"), ("avec un espace", "127.0.0.1 x"), ("avec @", "a@127.0.0.1"), ("avec ?", "127.0.0.1?x"),
                                 ("avec une tabulation", "127.0.0.1\t"), ("pas un texte", None)]:
            verifie(type(issue(lambda: lance(mauvais, fichier(RELEASE)))), ValueError, f"entree : hote {libelle} -> ValueError")
        erreur = issue(lambda: lance(hote, Path(DOSSIER_BANC) / "absent.bin"))
        verifie((type(erreur), "firmware illisible" in str(erreur), etat["requetes"]), (RuntimeError, True, []), "entree : firmware illisible -> RuntimeError, module pas sollicite")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    erreur = issue(lambda: lance(f"127.0.0.1:{port}", fichier(RELEASE), pin=PIN))
    verifie((type(erreur), PIN in str(erreur)), (RuntimeError, False), "entree : module injoignable -> RuntimeError, sans le PIN")


def main():
    try:
        for essai in (essai_succes, essai_refus, essai_pin, essai_statuts, essai_retour, essai_forcer, essai_arret, essai_entrees):
            essai()
    finally:
        shutil.rmtree(DOSSIER_BANC, ignore_errors=True)
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(main())
