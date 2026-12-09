"""Banc du serveur de l'annuaire WLED (annuaire_outils), porte des sections serveur de Tasmota (test_annuaire,
test_annuaire_securite), plus les routes des modules (/modules, /modules/apercu, /modules/ecrit).

Lancement depuis la racine du depot : python -m outils_wled.tests.test_annuaire_serveur ; code de sortie 0 = vert.
Aucun vrai outil ni navigateur : lanceur.lance/arrete et detecte sont des faux, modules.json est un fichier temporaire.
Processus crees : pid_mort() (python -c pass) et, pour le double demarrage, de vrais annuaires (tues dans un finally).
"""
import http.client
import inspect
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

DOSSIER = tempfile.mkdtemp(prefix="banc_annuaire_wled_")
os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER          # avant tout import d'acces_web

from outils_wled.annuaire import annuaire_outils as ann  # noqa: E402
from outils_wled.annuaire import annuaire_registre as reg  # noqa: E402
from outils_wled.annuaire.annuaire_lanceur import CREATE_BREAKAWAY_FROM_JOB, CREATE_NO_WINDOW, Lanceur  # noqa: E402
from outils_wled.commun import acces_web, detection, modules  # noqa: E402

ECHECS = []
RACINE = Path(__file__).resolve().parents[2]
ENT = {"X-Annuaire": "1"}
FAUX = reg.par_id("faux_module")
LISTE = [{"nom": "LEDs de Cuisine", "env": "wled-slwf03", "mdns": "", "ip": "", "mac": "", "projet": "leds-cuisine"},
         {"nom": "Ambilight TV", "env": "wled-waveshare-s3-rs485", "mdns": "", "ip": "", "mac": "", "projet": "ambilight-tv"}]
VU = {"name": "WLED-Faux", "mac": "aabbccddeeff", "ver": "0.15.0", "hote": "192.0.2.99"}
AJOUT = {"nom": "Faux module", "env": "", "mdns": "", "ip": "192.0.2.99", "mac": "aabbccddeeff", "projet": ""}


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def serveur_libre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(128)
    return s, s.getsockname()[1]


def port_libre():
    s, p = serveur_libre()
    s.close()
    return p


def pid_mort():
    pr = subprocess.Popen([sys.executable, "-c", "pass"])
    pr.wait()
    return pr.pid


def ecrit_fiche(port, pid, lance_par="annuaire", nom=FAUX.nom_acces):
    from datetime import datetime
    (acces_web.dossier_presence() / f"{port}.json").write_text(json.dumps(
        {"nom": nom, "port": port, "pid": pid, "debut": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), "jeton": "jt",
         "local": False, "lance_par": lance_par}), encoding="utf-8")


def vide_presence():
    for f in acces_web.dossier_presence().iterdir():
        f.unlink()


def appel(port, methode, chemin, corps=None, entetes=None, hote="127.0.0.1"):
    """(statut, json ou None) ; corps : objet JSON ou octets bruts ; un Host dans entetes remplace celui d'http.client."""
    c = http.client.HTTPConnection(hote, port, timeout=10)
    donnees = corps if corps is None or isinstance(corps, bytes) else json.dumps(corps).encode("utf-8")
    c.request(methode, chemin, body=donnees, headers=dict(entetes or {}))
    r = c.getresponse()
    brut = r.read()
    c.close()
    try:
        return r.status, json.loads(brut.decode("utf-8"))
    except ValueError:
        return r.status, None


class FauxDetecte:
    """detecte(liste, delai) factice : compte ses appels, fusionne la liste avec VU (ou leve `erreur`)."""

    def __init__(self, pause=0.0, erreur=None):
        self.appels, self.pause, self.erreur = 0, pause, erreur

    def __call__(self, liste, delai=2.0, hotes_en_plus=()):
        self.appels += 1
        time.sleep(self.pause)
        if self.erreur:
            raise self.erreur
        return detection.fusionne(liste, [VU])


class Banc:
    """Annuaire sur un port libre ; lanceur.lance/arrete enregistres. local=False : 0.0.0.0, jeton exige."""

    def __init__(self, local=True, git=None, **kw):
        derniers = acces_web.dossier_donnees() / "derniers.json"     # port de page libre : aucun vrai outil sonde
        derniers.write_text(json.dumps({"faux_module": {"http": port_libre()}}), encoding="utf-8")
        vide_presence()                   # une section interrompue ne laisse pas de fiche aux suivantes
        self.lances, self.arrets, self.reponse_arret = [], [], True
        self.lanceur = Lanceur(RACINE)
        self.lanceur.lance = lambda outil, args, valeurs=None: self.lances.append((outil.id, args, valeurs)) or 4242
        self.lanceur.arrete = lambda outil, pid: self.arrets.append((outil.id, pid)) or self.reponse_arret
        self.acces = acces_web.Acces(0, local, "Annuaire WLED")
        self.srv = ann.Serveur(("127.0.0.1" if local else "0.0.0.0", 0),
                               ann.fabrique_gestionnaire(self.lanceur, self.acces, git, **kw))
        self.port = self.srv.server_address[1]
        self.acces.port, self.acces.cookie = self.port, f"jeton_{self.port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def get(self, chemin, hote=None):
        return appel(self.port, "GET", chemin, entetes={"Host": hote} if hote else None)

    def post(self, chemin, corps, entetes=ENT, hote=None):
        return appel(self.port, "POST", chemin, corps, dict(entetes, **({"Host": hote} if hote else {})))

    def ferme(self):
        self.srv.shutdown()
        self.srv.server_close()


def section_routes(banc):
    print("== routes ==")
    verifie((ann.PORT_DEFAUT, ann.NOM_ACCES), (7810, "Annuaire WLED"), "port 7810 et nom d'acces")
    s, j = banc.get("/registre")
    verifie((s, [o["id"] for o in j["outils"]]), (200, ["faux_module"]), "GET /registre")
    s, j = banc.get("/etat")
    verifie((s, len(j["outils"]), isinstance(j["liens_reseau"], list), isinstance(j["derniers"], dict)),
            (200, 1, True, True), "GET /etat : outils, liens_reseau, derniers")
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
    verifie(ann.hote_autorise(distant, 7810), True, "client distant : Host non controle (le jeton decide)")
    local = types.SimpleNamespace(client_address=("127.0.0.1", 5000), headers={"Host": "192.0.2.3:7810"})
    verifie(ann.hote_autorise(local, 7810), False, "client local, Host = IP reseau -> refuse")


def section_distant():
    print("== acces distant ==")
    ips = acces_web.ips_reseau()
    if not ips:
        print("SAUTE  acces_distant : aucune adresse reseau sur ce PC")
        return
    ip, banc = ips[0], Banc(local=False, detecte=FauxDetecte(), fichier_modules=Path(DOSSIER) / "absent.json")
    try:
        p, cookie = banc.port, {"Cookie": f"{banc.acces.cookie}={banc.acces.jeton}"}
        refus = sum(appel(p, m, c, None if m == "GET" else b"", e, ip)[0] == 403 for m, c, e in (
            ("GET", "/", None), ("GET", "/?jeton=faux", None), ("POST", "/x", None),
            ("GET", "/", {"Cookie": f"{banc.acces.cookie}=faux"})))
        verifie(refus, 4, f"client distant sans jeton : 4 refus ({ip})")
        verifie(appel(p, "GET", "/modules", hote=ip)[0], 403, "GET /modules sans jeton -> 403")
        verifie(appel(p, "POST", "/modules/ecrit", {"ajout": AJOUT, "empreinte": ""}, ENT, ip)[0], 403,
                "POST /modules/ecrit sans jeton -> 403")
        s, j = appel(p, "GET", "/etat", entetes=cookie, hote=ip)
        verifie((s, j["liens_reseau"]), (200, []), "avec jeton -> 200, pas de liens reseau")
        s, _ = appel(p, "POST", "/lance", {"id": "faux_module", "valeurs": {"http": "80"}},
                     dict(ENT, **cookie, Origin=f"http://{ip}:{p}"), ip)
        verifie(s, 400, "POST avec jeton atteint la validation")
    finally:
        banc.ferme()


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


class FauxOutil(BaseHTTPRequestHandler):
    reponse = b'{"en_cours": true}'

    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.reponse)))
        self.end_headers()
        self.wfile.write(self.reponse)


def section_route_occupee(banc, git):
    print("== route_occupee ==")
    ferme = port_libre()
    verifie(ann.route_occupee(ferme, "/execution", git), False, "outil muet, depot propre -> arret permis")
    merge = os.path.join(git, "MERGE_HEAD")
    for nom in ("MERGE_HEAD", "rebase-merge", "rebase-apply"):
        chemin = os.path.join(git, nom)
        os.mkdir(chemin) if nom != "MERGE_HEAD" else open(chemin, "w").close()
        verifie(ann.route_occupee(ferme, "/execution", git), True, f"outil muet, {nom} present -> refus")
        os.rmdir(chemin) if nom != "MERGE_HEAD" else os.remove(chemin)
    faux = HTTPServer(("127.0.0.1", 0), FauxOutil)
    threading.Thread(target=faux.serve_forever, daemon=True).start()
    p = faux.server_address[1]
    sauve = {k: os.environ.pop(k, None) for k in ("http_proxy", "HTTP_PROXY", "no_proxy", "NO_PROXY")}
    try:
        os.environ["http_proxy"] = f"http://127.0.0.1:{port_libre()}"
        verifie(ann.route_occupee(p, "/execution", git), True, "en_cours true (proxy d'environnement ignore) -> refus")
        FauxOutil.reponse = b'{"en_cours": false}'
        open(merge, "w").close()
        verifie(ann.route_occupee(p, "/execution", git), False, "en_cours false : l'outil repond, il est cru")
        os.remove(merge)
        FauxOutil.reponse = b"pas du json"
        verifie(ann.route_occupee(p, "/execution", git), False, "reponse non JSON, depot propre -> arret permis")

        FAUX.route_occupe = "/execution"                # aucun outil du lot 1 n'en a : on en prete une au faux module
        FauxOutil.reponse = b'{"en_cours": true}'
        ecrit_fiche(p, os.getpid())
        del banc.arrets[:]
        verifie(banc.post("/arrete", {"id": "faux_module"}), (409, {"erreur": ann.MSG_SYNCHRO}), "POST /arrete outil occupe -> 409")
        verifie(banc.arrets, [], "409 : rien arrete")
        FauxOutil.reponse = b'{"en_cours": false}'
        verifie(banc.post("/arrete", {"id": "faux_module"})[0], 200, "TEMOIN outil libre -> 200")
        verifie(any(t in ann.MSG_SYNCHRO + str(ann.MSG_OCCUPE) for t in ("ftp", "build", "synchro")), False,
                "messages sans ids Tasmota")
    finally:
        FAUX.route_occupe = ""
        os.environ.pop("http_proxy", None)
        os.environ.update({k: v for k, v in sauve.items() if v is not None})
        faux.shutdown()
        faux.server_close()
        vide_presence()


def section_navigateur():
    print("== navigateur hors du job ==")
    url, appels = "http://127.0.0.1:7810/", []

    def popen(erreur=None):
        def faux(commande, **kw):
            appels.append((commande, kw.get("creationflags")))
            if erreur is not None and len(appels) == 1:
                raise erreur
        return faux
    ann.ouvre_navigateur(url, popen())
    commande, drapeaux = appels[0]
    verifie((commande, drapeaux), (["cmd", "/c", "start", "", url], CREATE_BREAKAWAY_FROM_JOB | CREATE_NO_WINDOW),
            "cmd /c start, breakaway + sans fenetre")
    del appels[:]
    ann.ouvre_navigateur(url, popen(OSError(None, "Acces refuse", None, 5)))
    verifie([a[1] for a in appels], [CREATE_BREAKAWAY_FROM_JOB | CREATE_NO_WINDOW, CREATE_NO_WINDOW], "winerror 5 : sans breakaway")
    del appels[:]
    ann.ouvre_navigateur(url, popen(FileNotFoundError(2, "cmd introuvable")))
    verifie(len(appels), 1, "TEMOIN FileNotFoundError : pas de relance, pas d'exception")
    src = inspect.getsource(ann.principal)
    verifie(("acces.annonce(False)" in src, "rattache_au_job()" in src), (True, True), "principal : annonce(False), job")


def section_deja_actif():
    print("== annuaire deja actif ==")
    ouverts = []

    def serveur_pris(*a, **k):
        raise OSError(10048, "port pris")
    sauve = (ann.Serveur, ann.annuaire_deja_actif, ann.ouvre_navigateur, ann.rattache_au_job, sys.argv)
    ann.Serveur, ann.rattache_au_job = serveur_pris, lambda: True
    ann.ouvre_navigateur = lambda url, *a: ouverts.append(url)
    try:
        ann.annuaire_deja_actif = lambda port: True
        sys.argv = ["annuaire_outils", "--http", "7999"]
        verifie((ann.principal(), ouverts), (0, ["http://127.0.0.1:7999/"]), "deja actif : code 0 et page ouverte")
        ouverts.clear()
        sys.argv = ["annuaire_outils", "--http", "7999", "--sans-navigateur"]
        verifie((ann.principal(), ouverts), (0, []), "deja actif, --sans-navigateur : code 0, rien ouvert")
        ann.annuaire_deja_actif = lambda port: False
        sys.argv = ["annuaire_outils", "--http", "7999"]
        verifie((ann.principal(), ouverts), (1, []), "TEMOIN port pris par un autre programme : code 1")
    finally:
        ann.Serveur, ann.annuaire_deja_actif, ann.ouvre_navigateur, ann.rattache_au_job, sys.argv = sauve


def section_double_demarrage():
    print("== double demarrage (vrais annuaires) ==")
    python = getattr(sys, "_base_executable", sys.executable)    # pas le lanceur du penv : kill() tue le vrai processus

    def lance_annuaire(p):
        return subprocess.Popen([python, "-m", "outils_wled.annuaire.annuaire_outils", "--http", str(p), "--sans-navigateur"],
                                cwd=str(RACINE), env=dict(os.environ, PYTHONIOENCODING="utf-8"), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW, text=True)
    procs, sock = [], None
    try:
        pa = port_libre()
        procs.append(lance_annuaire(pa))
        fiche = acces_web.dossier_presence() / f"{pa}.json"
        fin = time.monotonic() + 20
        while time.monotonic() < fin and not fiche.exists():
            time.sleep(0.2)
        if not verifie(ann.annuaire_deja_actif(pa), True, "le premier ecoute et sa fiche le dit"):
            print("   premier annuaire :", procs[0].poll(), procs[0].stdout.read() if procs[0].poll() is not None else "")
        procs.append(lance_annuaire(pa))
        sortie, _ = procs[-1].communicate(timeout=30)
        verifie((procs[-1].returncode, sortie), (0, ""), "le second sort en 0 sans rien afficher")
        verifie(procs[0].poll(), None, "le premier tourne toujours")
        sock, q = serveur_libre()
        procs.append(lance_annuaire(q))
        sortie, _ = procs[-1].communicate(timeout=30)
        verifie((procs[-1].returncode, f"Port {q} deja utilise par un autre programme" in sortie), (1, True),
                "port pris par un autre programme -> 1 et message")
    finally:
        for pr in procs:
            if pr.poll() is None:
                pr.kill()
                pr.communicate(timeout=10)
        if sock:
            sock.close()


def principal():
    git = tempfile.mkdtemp(prefix="faux_git_", dir=DOSSIER)
    banc = Banc(git=git, detecte=FauxDetecte(), fichier_modules=Path(DOSSIER) / "absent.json")
    try:
        for section in (lambda: section_routes(banc), lambda: section_hote(banc), section_distant, section_modules,
                        lambda: section_route_occupee(banc, git), section_navigateur, section_deja_actif,
                        section_double_demarrage):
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
