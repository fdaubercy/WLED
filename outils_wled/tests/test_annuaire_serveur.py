"""Banc du serveur de l'annuaire WLED (annuaire_outils), porte des sections serveur de Tasmota (test_annuaire,
test_annuaire_securite) : acces distant, route_occupee, navigateur hors du job, annuaire deja actif, double demarrage.
Les routes (base, lancement, Host, modules) sont dans test_annuaire_routes, qui reprend les outils de ce banc.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_annuaire_serveur ; code de sortie 0 = vert.
Aucun vrai outil ni navigateur : lanceur.lance/arrete et detecte sont des faux, modules.json est un fichier temporaire.
Processus crees : pid_mort() (python -c pass) et, pour le double demarrage, de vrais annuaires (tues dans un finally).
"""
import contextlib
import http.client
import inspect
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

DOSSIER = tempfile.mkdtemp(prefix="banc_annuaire_wled_")
os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER          # avant tout import d'acces_web

from outils_wled.annuaire import annuaire_outils as ann  # noqa: E402
from outils_wled.annuaire import annuaire_registre as reg  # noqa: E402
from outils_wled.annuaire.annuaire_lanceur import CREATE_BREAKAWAY_FROM_JOB, CREATE_NO_WINDOW, Lanceur  # noqa: E402
from outils_wled.commun import acces_web, detection, serveur  # noqa: E402

ECHECS = []
RACINE = Path(__file__).resolve().parents[2]
ENT = {"X-Annuaire": "1"}
FAUX = reg.par_id("faux_module")
VU ={"name": "WLED-Faux", "mac": "aabbccddeeff", "ver": "0.15.0", "hote": "192.0.2.99"}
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


def ecrit_fiche(port, pid, lance_par="annuaire", nom=FAUX.nom_acces, **en_plus):
    from datetime import datetime
    (acces_web.dossier_presence() / f"{port}.json").write_text(json.dumps(
        {"nom": nom, "port": port, "pid": pid, "debut": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), "jeton": "jt",
         "local": False, "lance_par": lance_par, **en_plus}), encoding="utf-8")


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
    """detecte(liste, delai) factice : compte ses appels, note les hotes_en_plus, fusionne la liste avec VU (ou leve `erreur`)."""

    def __init__(self, pause=0.0, erreur=None):
        self.appels, self.pause, self.erreur, self.hotes = 0, pause, erreur, []

    def __call__(self, liste, delai=2.0, hotes_en_plus=()):
        self.appels += 1
        self.hotes.append(tuple(hotes_en_plus))
        time.sleep(self.pause)
        if self.erreur:
            raise self.erreur
        return detection.fusionne(liste, [VU])


class Banc:
    """Annuaire sur un port libre ; lanceur.lance/arrete enregistres. local=False : 0.0.0.0, jeton exige."""

    def __init__(self, local=True, git=None, **kw):
        derniers = acces_web.dossier_donnees() / "derniers.json"     # port de page libre : aucun vrai outil sonde
        derniers.write_text(json.dumps({o.id: {"http": port_libre()} for o in reg.OUTILS}), encoding="utf-8")
        vide_presence()                   # une section interrompue ne laisse pas de fiche aux suivantes
        self.lances, self.arrets, self.reponse_arret = [], [], True
        self.lanceur = Lanceur(RACINE)
        self.lanceur.lance = lambda outil, args, valeurs=None: self.lances.append((outil.id, args, valeurs)) or 4242
        self.lanceur.arrete = lambda outil, pid: self.arrets.append((outil.id, pid)) or self.reponse_arret
        self.acces = acces_web.Acces(0, local, "Annuaire WLED")
        self.srv = serveur.cree("127.0.0.1" if local else "0.0.0.0", 0,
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

        build = reg.par_id("build")                     # l'entree reelle du registre : route /execution, motif propre a l'outil
        FauxOutil.reponse = b'{"en_cours": true}'
        ecrit_fiche(p, os.getpid(), nom=build.nom_acces)
        del banc.arrets[:]
        verifie(banc.post("/arrete", {"id": "build"}), (409, {"erreur": build.arret_refuse}), "build en cours : arret refuse (409) avec son motif")
        verifie((banc.arrets, build.arret_refuse != ann.MSG_SYNCHRO), ([], True), "build en cours : rien arrete, motif propre a l'outil")
        FauxOutil.reponse = b'{"en_cours": false}'
        verifie((banc.post("/arrete", {"id": "build"})[0], banc.arrets), (200, [("build", os.getpid())]), "TEMOIN build libre -> arret permis")
        FauxOutil.reponse = b"pas du json"
        del banc.arrets[:]
        verifie((banc.post("/arrete", {"id": "build"})[0], banc.arrets), (409, []), "build muet (reponse illisible), depot propre : arret refuse, pas de repli sur git")
        verifie((ann.route_occupee(ferme, "/execution", git, muet_occupe=True), build.muet_occupe, FAUX.muet_occupe), (True, True, False),
                "outil muet a repli « occupe » (build) -> refus ; le faux module garde le repli sur git")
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
    sauve = (serveur.cree, ann.annuaire_deja_actif, ann.ouvre_navigateur, ann.rattache_au_job, sys.argv)
    serveur.cree, ann.rattache_au_job = serveur_pris, lambda: True
    ann.ouvre_navigateur = lambda url, *a: ouverts.append(url)
    try:
        sys.argv = ["annuaire_outils", "--http", "80"]
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                ann.principal()
            code = None
        except SystemExit as e:
            code = e.code
        verifie((code, ouverts), (2, []), "--http 80 : refuse par argparse (port_valide), rien demarre")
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
        serveur.cree, ann.annuaire_deja_actif, ann.ouvre_navigateur, ann.rattache_au_job, sys.argv = sauve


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
        for section in (section_distant, lambda: section_route_occupee(banc, git), section_navigateur,
                        section_deja_actif, section_double_demarrage):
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
