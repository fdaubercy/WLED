"""Banc des routes du serveur de l'annuaire WLED (annuaire_outils) : routes de base, lancement et arret des outils, controle
du Host (DNS rebinding), routes des modules (/modules, /modules/apercu, /modules/ecrit). Porte des sections de Tasmota
(test_annuaire, test_annuaire_securite).

Lancement depuis la racine du depot : python -m outils_wled.tests.test_annuaire_routes ; code de sortie 0 = vert.
Reprend le banc de test_annuaire_serveur (son import pose OUTILS_WLED_DOSSIER sur un dossier temporaire, efface a la fin).
Aucun vrai outil ni navigateur : lanceur.lance/arrete et detecte sont des faux, modules.json est un fichier temporaire.
"""
import os
import shutil
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

from outils_wled.tests.test_annuaire_serveur import (AJOUT, DOSSIER, ECHECS, ENT, Banc, FauxDetecte, ecrit_fiche,
                                                     pid_mort, serveur_libre, verifie, vide_presence)
from outils_wled.annuaire import annuaire_outils as ann
from outils_wled.commun import acces_web, detection, modules, serveur

LISTE = [{"nom": "LEDs de Cuisine", "env": "wled-slwf03", "mdns": "", "ip": "", "mac": "", "projet": "leds-cuisine"},
         {"nom": "Ambilight TV", "env": "wled-waveshare-s3-rs485", "mdns": "", "ip": "", "mac": "", "projet": "ambilight-tv"}]


def section_routes(banc):
    print("== routes ==")
    verifie(banc.srv.RequestHandlerClass.timeout, serveur.DELAI_SOCKET, "gestionnaire : timeout = serveur.DELAI_SOCKET")
    verifie((ann.PORT_DEFAUT, ann.NOM_ACCES), (7810, "Annuaire WLED"), "port 7810 et nom d'acces")
    s, j = banc.get("/registre")
    verifie((s, [o["id"] for o in j["outils"]]), (200, ["faux_module", "build"]), "GET /registre")
    s, j = banc.get("/etat")
    verifie((s, len(j["outils"]), isinstance(j["liens_reseau"], list), isinstance(j["derniers"], dict)),
            (200, 2, True, True), "GET /etat : outils, liens_reseau, derniers")
    verifie(banc.get("/console?id=inconnu")[0], 404, "GET /console inconnue -> 404")
    verifie(banc.get("/console?id=faux_module")[1], {"lignes": []}, "GET /console vide")
    verifie(banc.get("/")[0], 200, "GET / : page")
    verifie(banc.get("/ports")[0], 404, "GET /ports retiree -> 404")
    verifie(banc.get("/nimporte")[0], 404, "TEMOIN route inconnue -> 404")

    verifie(banc.post("/lance", {"id": "faux_module", "valeurs": {}}), (200, {"pid": 4242}), "lance_ok : reponse")
    verifie(banc.lances, [("faux_module", ["--http", "7819"], {})], "lance_ok : arguments valides")
    del banc.lances[:]
    verifie(banc.post("/lance", {"id": "faux_module", "valeurs": {"http": "80"}})[0], 400, "lance : port 80 -> 400")
    s, j = banc.post("/lance", {"id": "faux_module", "valeurs": {"inconnue": "1"}})
    verifie((s, "erreur" in j), (400, True), "lance : parametre inconnu -> 400 avec erreur")
    verifie(banc.post("/lance", {"id": "faux_module"}, entetes={})[0], 403, "lance sans X-Annuaire -> 403")
    verifie(banc.post("/lance", {"id": "faux_module"}, dict(ENT, Origin="http://evil"))[0], 403, "lance, Origin etrangere -> 403")
    verifie(banc.post("/lance", b"{pas du json")[0], 400, "lance : JSON invalide -> 400")
    verifie(banc.post("/lance", {"id": "zzz"})[0], 404, "lance : id inconnu -> 404")
    verifie(banc.post("/arrete", {"id": "zzz"})[0], 404, "arrete : id inconnu -> 404")
    verifie(banc.lances, [], "lances refuses : rien lance")
    verifie(banc.post("/lance", {"id": "faux_module"}, dict(ENT, Origin=f"http://127.0.0.1:{banc.port}"))[0], 200,
            "TEMOIN lance, meme origine -> 200")
    del banc.lances[:]

    srv_outil, p_outil = serveur_libre()
    ecrit_fiche(p_outil, os.getpid())
    verifie((banc.post("/lance", {"id": "faux_module"})[0], banc.lances), (409, []), "lance : outil en marche -> 409")
    verifie(banc.post("/arrete", {"id": "faux_module"}), (200, {"ok": True}), "arrete_ok : 200")
    verifie(banc.arrets, [("faux_module", os.getpid())], "arrete_ok : pid de la fiche")
    banc.reponse_arret = False
    verifie(banc.post("/arrete", {"id": "faux_module"}), (500, {"erreur": ann.MSG_ARRET}), "arrete : mort non confirmee -> 500")
    banc.reponse_arret = True
    banc.lanceur.lances["faux_module"] = {"pid": 4343, "valeurs": {}}
    del banc.arrets[:]
    banc.post("/arrete", {"id": "faux_module"})
    verifie(banc.arrets, [("faux_module", 4343)], "arrete : pid de lanceur.lances prioritaire")
    del banc.lanceur.lances["faux_module"]
    ecrit_fiche(p_outil, os.getpid(), lance_par="")
    verifie(banc.post("/arrete", {"id": "faux_module"})[0], 409, "arrete : outil lance ailleurs -> 409")
    srv_outil.close()
    vide_presence()
    banc.lanceur.lances["faux_module"] = {"pid": os.getpid(), "valeurs": {}}
    verifie(banc.post("/lance", {"id": "faux_module"})[0], 409, "lance : demarrage en cours (pid vivant) -> 409")
    banc.lanceur.lances["faux_module"] = {"pid": pid_mort(), "valeurs": {}}
    verifie(banc.post("/lance", {"id": "faux_module"})[0], 200, "TEMOIN lance : ancien pid mort -> 200")
    banc.lanceur.lances.clear()

    def lance_lent(outil, args, valeurs=None):
        banc.lances.append(outil.id)
        time.sleep(0.4)
        banc.lanceur.lances[outil.id] = {"pid": os.getpid(), "valeurs": {}}
        return 4242
    del banc.lances[:]
    banc.lanceur.lance = lance_lent
    reponses = []
    fils = [threading.Thread(target=lambda: reponses.append(banc.post("/lance", {"id": "faux_module"})[0])) for _ in range(2)]
    [t.start() for t in fils]
    [t.join() for t in fils]
    verifie((sorted(reponses), len(banc.lances)), ([200, 409], 1), "lance concurrent : un 200, un 409, un seul lancement")
    banc.lanceur.lances.clear()

    def lance_casse(outil, args, valeurs=None):
        raise OSError(2, "Le fichier specifie est introuvable")
    banc.lanceur.lance = lance_casse
    s, j = banc.post("/lance", {"id": "faux_module"})
    verifie((s, "introuvable" in (j or {}).get("erreur", "")), (500, True), "lance leve OSError -> 500, message transmis")



def section_hote(banc):
    print("== hote (DNS rebinding) ==")
    p = banc.port
    for chemin in ("/etat", "/", "/registre", "/modules"):
        verifie(banc.get(chemin, f"evil.example:{p}")[0], 403, f"GET {chemin}, Host evil.example -> 403")
    verifie(banc.get("/etat", f"127.0.0.1:{p + 1}")[0], 403, "GET /etat, Host 127.0.0.1 mais autre port -> 403")
    verifie(banc.post("/arrete", {"id": "faux_module"}, hote=f"evil.example:{p}")[0], 403, "POST, Host evil.example -> 403")
    for hote in ("127.0.0.1", "localhost", "[::1]"):
        verifie(banc.get("/etat", f"{hote}:{p}")[0], 200, f"TEMOIN GET /etat, Host {hote} -> 200")
    distant = types.SimpleNamespace(client_address=("192.0.2.9", 5000), headers={"Host": "192.0.2.3:7810"})
    verifie(acces_web.hote_autorise(distant, 7810), True, "client distant : Host non controle (le jeton decide)")
    local = types.SimpleNamespace(client_address=("127.0.0.1", 5000), headers={"Host": "192.0.2.3:7810"})
    verifie(acces_web.hote_autorise(local, 7810), False, "client local, Host = IP reseau -> refuse")


def section_modules():
    print("== modules ==")
    fichier = Path(tempfile.mkdtemp(prefix="modules_", dir=DOSSIER)) / "modules.json"
    fichier.write_bytes(modules.texte(LISTE).encode("utf-8"))
    faux = FauxDetecte(pause=0.3)
    banc = Banc(detecte=faux, fichier_modules=fichier)
    try:
        reponses = []
        fils = [threading.Thread(target=lambda: reponses.append(banc.get("/modules"))) for _ in range(2)]
        [t.start() for t in fils]
        [t.join() for t in fils]
        verifie((faux.appels, reponses[0] == reponses[1]), (1, True), "deux GET /modules rapproches : un seul detecte")
        s, j = reponses[0]
        verifie((s, len(j["modules"]), j["erreur"], j["empreinte"]), (200, 3, "", modules.empreinte(fichier)),
                "GET /modules : liste valide -> 3 modules, erreur vide, empreinte du fichier")
        verifie([m["connu"] for m in j["modules"]], [True, True, False], "GET /modules : la liste puis le module inconnu")
        banc.get("/modules")
        verifie((ann.DUREE_CACHE, faux.appels), (10, 1), "cache de 10 s : pas de nouvelle detection")
        ann.DUREE_CACHE = 0
        banc.get("/modules")
        ann.DUREE_CACHE = 10
        verifie(faux.appels, 2, "TEMOIN cache perime : detection relancee")

        avant = fichier.read_bytes()
        s, j = banc.post("/modules/apercu", {"ajout": AJOUT})
        verifie((s, '+    "nom": "Faux module",' in j["diff"], j["empreinte"]), (200, True, modules.empreinte(fichier)),
                "apercu : diff avec le module ajoute, empreinte du fichier")
        verifie(fichier.read_bytes(), avant, "apercu : fichier inchange")
        s, j = banc.post("/modules/apercu", {"ajout": dict(AJOUT, mac="ZZ")})
        verifie((s, "mac" in j["erreur"]), (400, True), "apercu : mac invalide -> 400 avec le message de modules")
        verifie(banc.post("/modules/apercu", {"ajout": dict(AJOUT, nom=LISTE[0]["nom"])})[0], 400, "apercu : nom en double -> 400")
        empreinte = modules.empreinte(fichier)
        verifie(banc.post("/modules/ecrit", {"ajout": dict(AJOUT, ip="300.1.1.1"), "empreinte": empreinte})[0], 400,
                "ecrit : ajout invalide -> 400")
        verifie(banc.post("/modules/ecrit", {"ajout": AJOUT})[0], 400, "ecrit : sans empreinte -> 400")
        verifie(banc.post("/modules/ecrit", {"ajout": AJOUT, "empreinte": empreinte}, entetes={})[0], 403,
                "ecrit sans X-Annuaire -> 403")
        verifie(banc.post("/modules/ecrit", {"ajout": AJOUT, "empreinte": empreinte},
                          dict(ENT, Origin="http://evil.example"))[0], 403, "ecrit, Origin http://evil.example -> 403")
        verifie(banc.post("/modules/ecrit", {"ajout": AJOUT, "empreinte": empreinte}, hote=f"evil.example:{banc.port}")[0],
                403, "ecrit, Host evil.example -> 403")
        verifie(banc.post("/modules/ecrit", b"{")[0], 400, "ecrit : JSON invalide -> 400")
        verifie(banc.post("/modules/ecrit", [AJOUT])[0], 400, "ecrit : corps liste -> 400")
        verifie(fichier.read_bytes(), avant, "refus : fichier intact")

        verifie(banc.post("/modules/ecrit", {"ajout": AJOUT, "empreinte": empreinte}), (200, {"ok": True}), "ecrit -> 200")
        verifie(modules.lit(fichier), LISTE + [AJOUT], "ecrit : le fichier contient le nouveau module")
        s, j = banc.get("/modules")
        verifie(([m["connu"] for m in j["modules"]], j["empreinte"]), ([True, True, True], modules.empreinte(fichier)),
                "apres ecriture : /modules relit la liste (le module detecte devient connu)")

        ajout2 = dict(AJOUT, nom="Deuxieme", ip="", mac="")
        s, j = banc.post("/modules/apercu", {"ajout": ajout2})
        modifie = modules.texte(LISTE + [AJOUT, ajout2]).encode("utf-8")
        fichier.write_bytes(modifie)          # un autre a ajoute le meme module entre apercu et ecrit : 409, pas 400
        s, r = banc.post("/modules/ecrit", {"ajout": ajout2, "empreinte": j["empreinte"]})
        verifie((s, "modifié entre-temps" in r["erreur"]), (409, True), "ecrit, fichier modifie apres l'apercu -> 409")
        verifie((fichier.read_bytes(), sorted(p.name for p in fichier.parent.iterdir())), (modifie, ["modules.json"]),
                "409 : fichier inchange octet pour octet, aucun .tmp")
    finally:
        banc.ferme()

    fichier.write_text("{", encoding="utf-8")
    try:
        modules.lit(fichier)
        message = ""
    except ValueError as e:
        message = str(e)
    banc = Banc(detecte=FauxDetecte(), fichier_modules=fichier)
    try:
        s, j = banc.get("/modules")
        verifie((s, j["erreur"], [m["nom"] for m in j["modules"]]), (200, message, ["WLED-Faux"]),
                "modules.json illisible : 200, erreur = message de lit, modules detectes presents")
        verifie(banc.post("/modules/apercu", {"ajout": AJOUT})[0], 400, "apercu, modules.json illisible -> 400")
    finally:
        banc.ferme()
    fichier.write_bytes(modules.texte(LISTE).encode("utf-8"))
    banc = Banc(detecte=FauxDetecte(erreur=RuntimeError("reseau en panne")), fichier_modules=fichier)
    try:
        s, j = banc.get("/modules")
        verifie((s, "reseau en panne" in j["erreur"], [m["en_ligne"] for m in j["modules"]]), (200, True, [False, False]),
                "detecte leve : 200, erreur renseignee, liste hors ligne")
        verifie(banc.get("/registre")[0], 200, "detecte leve : le serveur repond toujours")
    finally:
        banc.ferme()
    verifie(ann.fabrique_gestionnaire.__defaults__[-2:], (detection.detecte, None), "defauts : vraie detection, chemin_defaut")


def principal():
    git = tempfile.mkdtemp(prefix="faux_git_", dir=DOSSIER)
    banc = Banc(git=git, detecte=FauxDetecte(), fichier_modules=Path(DOSSIER) / "absent.json")
    try:
        for section in (lambda: section_routes(banc), lambda: section_hote(banc), section_modules):
            try:
                section()
            except Exception as e:          # une section cassee ne doit pas empecher le nettoyage
                verifie(repr(e), "", "section : exception")
            print()
    finally:
        banc.ferme()
        shutil.rmtree(DOSSIER, ignore_errors=True)
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(principal())
