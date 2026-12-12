"""Banc de outils_wled.outils.build.build_web (1/2) : lecture, garde des POST, /lancer, flux SSE, sortie, derniers choix.
Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_build_web
Serveur reel (127.0.0.1:0, dans un fil) devant une vraie Serie : faux pio, faux module et dossiers temporaires (aide_serie), detection
et ports factices (aide_web) ; aucun mDNS, aucun port COM, aucun vrai module. Les routes de sauvegarde sont dans test_build_web_sauvegarde.
"""
import contextlib
import http.client
import io
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest import mock

from outils_wled.tests.aide_web import ENT, PIN, PORTS, VU, FauxDetecte, Site, empreinte, evenements, fuites  # d'abord : pose OUTILS_WLED_DOSSIER
from outils_wled.tests.aide_serie import DONNEES, Banc, attend, fin_env, lance_bancs, module, verifie, RELEASE
from outils_wled.commun import acces_web
from outils_wled.outils.build import build_web
from outils_wled.outils.build.build_serie import Ligne

A, B = "wled-a", "wled-b"
COM = {"env": A, "methode": "cable", "port": "COM7", "hote": ""}
LENT = {"build": {"lignes": ["debut", "@pause 30"]}}        # un pio qui ne finit pas tout seul


def essai_lecture():
    with Banc() as b, Site(b) as s:
        statut, brut, genre = s.appel("GET", "/")
        page = brut.decode("utf-8")
        verifie((statut, genre, "Build et téléversement" in page, 'id="lancer"' in page, "barre-outils" in page), (200, "text/html; charset=utf-8", True, True, True),
                "GET / : la page de l'outil (build_page.PAGE), habillee de la barre de l'annuaire")
        verifie(s.get("/execution"), (200, {"en_cours": False, "numero": 0}), "GET /execution : rien en cours")
        statut, j = s.get("/envs")
        envs = {e["nom"]: e for e in j["envs"]}
        verifie((statut, list(envs)), (200, [A, B, "wled-c", "wled-sans-ota"]), "GET /envs : les envs du cenv, dans l'ordre")
        verifie([envs[A][cle] for cle in ("hote", "ip_liste", "module", "port_memorise", "release", "ota")],
                ["192.0.2.10", "192.0.2.10", "Cuisine", "", RELEASE, True], "GET /envs : champs de l'env, hote detecte")
        verifie(([e["hote"] for e in j["envs"][1:]], envs["wled-sans-ota"]["ota"]), (["", "", ""], False), "GET /envs : hote vide sans module vu")
        verifie((j["ports"], j["derniers"]), (PORTS, {}), "GET /envs : ports COM et derniers choix")
        verifie(s.get("/nimporte")[0], 404, "GET route inconnue -> 404")
        (b.depot / "platformio_wled_cenv.ini").write_text("[env:x\n", encoding="utf-8")
        verifie(s.get("/envs")[0], 400, "GET /envs : .ini illisible -> 400 avec le message")
        verifie(s.erreurs, [], "lecture : aucune exception hors du gestionnaire")


def essai_detection():
    detecte = FauxDetecte(pause=0.3)
    with Banc() as b, Site(b, detecte=detecte) as s:
        reponses = []
        fils = [threading.Thread(target=lambda: reponses.append(s.get("/envs")[0])) for _ in range(2)]
        for fil in fils:
            fil.start()
        for fil in fils:
            fil.join(20)
        verifie((reponses, detecte.appels), ([200, 200], 1), "detection : deux /envs en meme temps, une seule detection")
        s.get("/envs")
        verifie(detecte.appels, 1, "detection : resultat garde 10 s")
        with mock.patch.object(build_web, "DUREE_CACHE", 0.0):
            s.get("/envs")
        verifie(detecte.appels, 2, "detection : refaite quand le cache a expire")
    with Banc() as b, Site(b, detecte=FauxDetecte(erreur=RuntimeError("detection cassee"))) as s:
        with contextlib.redirect_stderr(io.StringIO()) as trace:
            statut, j = s.get("/envs")
        verifie((statut, [e["hote"] for e in j["envs"]], s.detecte.appels), (200, [""] * 4, 1), "detection : en echec, les envs sont listes sans hote")
        verifie(("Traceback" in trace.getvalue(), "detection cassee" in trace.getvalue()), (True, True), "detection : en echec, la trace va sur stderr (comme build_serie)")
    with Banc() as b, Site(b, fiches=[]) as s:
        verifie((s.get("/envs")[0], s.detecte.appels), (200, 0), "detection : aucun module rattache a un env, rien a chercher")
        (b.depot / "outils_wled" / "modules.json").write_text("pas du json", encoding="utf-8")
        statut, j = s.get("/envs")
        verifie((statut, [e["hote"] for e in j["envs"]]), (200, [""] * 4), "detection : modules.json invalide, liste d'envs rendue sans hote")
    faux = [{"hote": "127.0.0.1:7820", "env": "wled-b"}]
    detecte = FauxDetecte(vus=[dict(VU, mac="0a0b0c0d0e01", hote="127.0.0.1:7820")])
    with Banc() as b, Site(b, detecte=detecte, fiches=[], faux=faux) as s:
        envs = {e["nom"]: e["hote"] for e in s.get("/envs")[1]["envs"]}
        verifie((envs["wled-b"], envs["wled-a"], detecte.en_plus), ("127.0.0.1:7820", "", [("127.0.0.1:7820",)]),
                "detection : un faux module lance avec --env est interroge et donne l'adresse de son env")
    faux = [{"hote": "127.0.0.1:7901", "env": A}]
    detecte = FauxDetecte(vus=[VU, dict(VU, mac="0a0b0c0d0e01", hote="127.0.0.1:7901")])
    with Banc() as b, Site(b, detecte=detecte, faux=faux) as s:
        verifie(s.get("/envs")[1]["envs"][0]["hote"], "192.0.2.10", "detection : le module de modules.json prime sur un faux module du meme env")
        faux.append({"hote": "127.0.0.1:7902", "env": B})
        detecte.vus.append(dict(VU, mac="0a0b0c0d0e02", hote="127.0.0.1:7902"))
        envs = {e["nom"]: e["hote"] for e in s.get("/envs")[1]["envs"]}
        verifie((envs[B], detecte.appels), ("127.0.0.1:7902", 2), "detection : un faux module qui demarre est vu sans attendre la fin du cache")


def essai_hote():
    """DNS rebinding : un client de ce PC doit nommer la boucle locale et le port de l'outil dans Host, comme pour l'annuaire."""
    with Banc() as b, Site(b) as s:
        p = s.port
        for chemin in ("/", "/envs", "/execution"):
            verifie(s.get(chemin, entetes={"Host": f"evil.example:{p}"}), (403, "Hote refuse"), f"GET {chemin}, Host evil.example -> 403")
        verifie(s.flux(entetes={"Host": f"evil.example:{p}"}, jusqu_a=lambda _: True)[0], 403, "GET /flux, Host evil.example -> 403")
        verifie(s.get("/envs", entetes={"Host": f"127.0.0.1:{p + 1}"})[0], 403, "GET, Host 127.0.0.1 mais autre port -> 403")
        verifie(post_brut(s, "X-Build: 1\r\n", b"{}", f"evil.example:{p}"), (403, True), "POST, Host evil.example -> 403, corps vide")
        verifie((s.serie.en_cours(), b.appels()), (False, []), "POST refuse : rien lance")
        for hote in ("127.0.0.1", "localhost", "[::1]"):
            verifie(s.get("/execution", entetes={"Host": f"{hote}:{p}"})[0], 200, f"TEMOIN GET /execution, Host {hote} -> 200")
        verifie(s.erreurs, [], "hote : aucune exception hors du gestionnaire")


def post_brut(s, entetes, corps, hote=None):
    """(statut, corps entierement recu par le serveur ?) d'un POST envoye en deux temps sur une socket : les en-tetes et 10 000 octets du
    corps, puis, la reponse lue et 0,2 s d'attente, le reste. Un serveur qui refuse puis ferme sans vider le corps envoie un RST : le reste
    ne passe plus (ou la reponse est perdue). Un serveur qui vide le corps attend ce reste, le lit et ferme proprement."""
    tete = f"POST /arreter HTTP/1.1\r\nHost: {hote or f'127.0.0.1:{s.port}'}\r\n{entetes}Content-Length: {len(corps)}\r\n\r\n".encode()
    recu, statut = b"", 0
    with socket.create_connection(("127.0.0.1", s.port), timeout=10) as c:
        try:
            c.sendall(tete + corps[:10000])
            while b"\r\n" not in recu and (morceau := c.recv(4096)):
                recu += morceau
            statut = int(recu.split(b" ")[1]) if recu else 0
            time.sleep(0.2)
            c.sendall(corps[10000:])
            while c.recv(4096):
                pass
        except OSError:                                    # RST (reset, abort, tube casse) ou delai
            return statut, False
    return statut, True


def essai_garde_post():
    with Banc() as b, Site(b) as s:
        corps = b'{"x": "' + b"a" * 40000 + b'"}'
        verifie(post_brut(s, "", corps), (403, True), "POST sans X-Build, corps de 40 Ko : 403 rendu, corps vide, le client finit son envoi")
        verifie(post_brut(s, "X-Build: 1\r\nOrigin: http://evil.example\r\n", corps), (403, True),
                "POST d'une autre origine, corps de 40 Ko : 403 rendu, corps vide, le client finit son envoi")
        verifie(s.post("/arreter", corps)[0], 200, "TEMOIN POST permis avec le meme corps (40 Ko, sous la borne de 64 Ko) : 200")
        verifie(s.post("/arreter", {}, {})[0], 403, "POST sans X-Build -> 403")
        verifie(s.post("/arreter", {}, dict(ENT, Origin="http://evil.example"))[0], 403, "POST d'une autre origine -> 403")
        verifie(s.post("/arreter", {}, dict(ENT, Origin=f"http://127.0.0.1:{s.port}"))[0], 200, "TEMOIN POST de la meme origine -> 200")
        verifie(s.post("/inconnue", {})[0], 404, "POST route inconnue -> 404")
        verifie(s.post("/arreter", b'{"x": "' + b"a" * (64 * 1024) + b'"}')[0], 413, "POST de plus de 64 Ko -> 413")
        verifie(s.post("/arreter", b'{"x": "' + b"a" * (64 * 1024 - 20) + b'"}')[0], 200, "TEMOIN POST de 64 Ko -> 200")
        debut = time.monotonic()
        for libelle, longueur in (("negatif", "-5"), ("illisible", "abc"), ("decimal", "1e3")):
            verifie(s.appel("POST", "/arreter", None, dict(ENT, **{"Content-Length": longueur}))[0], 400, f"POST, Content-Length {libelle} -> 400")
        verifie(time.monotonic() - debut < 10, True, "Content-Length invalide : refuse tout de suite, sans attendre un corps")
        for libelle, corps in (("JSON invalide", b"{pas du json"), ("pas un objet", b"[]"), ("pas de l'UTF-8", b"\xff\xfe"),
                               ("trop imbrique", b"[" * 60000)):
            verifie(s.post("/arreter", corps)[0], 400, f"POST, corps {libelle} -> 400")
        verifie(s.erreurs, [], "garde des POST : aucune exception hors du gestionnaire")


def essai_acces_distant():
    ips = acces_web.ips_reseau()
    if not ips:
        print("SAUTE  acces distant : aucune adresse reseau sur ce PC")
        return
    with Banc() as b, Site(b, local=False) as s:
        faux = {"Cookie": f"{s.acces.cookie}=faux"}
        refus = [s.appel(m, c, None if m == "GET" else b"{}", e, ips[0])[0] for m, c, e in (
            ("GET", "/", None), ("GET", "/envs", None), ("GET", "/flux", None), ("POST", "/arreter", ENT), ("GET", "/envs", faux))]
        verifie(refus, [403] * 5, "client distant sans jeton : pages, flux et POST refuses")
        cookie = {"Cookie": f"{s.acces.cookie}={s.acces.jeton}"}
        verifie((s.get("/envs", entetes=cookie, hote=ips[0])[0], s.post("/arreter", {}, dict(ENT, **cookie), hote=ips[0])[0]), (200, 200),
                "client distant avec le jeton : lecture et POST permis")
        verifie(s.post("/arreter", {}, dict(ENT, **cookie, Origin="http://evil.example"), hote=ips[0])[0], 403,
                "client distant avec jeton, Origin etrangere -> 403")
        verifie(s.post("/arreter", {}, cookie, hote=ips[0])[0], 403, "client distant avec jeton, sans X-Build -> 403")


def essai_validation():
    with Banc() as b, Site(b) as s:
        sans = lambda cle: {k: v for k, v in COM.items() if k != cle}      # noqa: E731
        cas = [("lignes absentes", {"actions": ["compiler"]}), ("lignes : pas une liste", {"lignes": COM, "actions": ["compiler"]}),
               ("ligne : pas un objet", {"lignes": [A], "actions": ["compiler"]}),
               ("ligne : cle inconnue", {"lignes": [{**COM, "ip": "x"}], "actions": ["compiler"]}),
               ("ligne : cle manquante", {"lignes": [sans("hote")], "actions": ["compiler"]}),
               ("ligne : valeur qui n'est pas du texte", {"lignes": [{**COM, "port": 7}], "actions": ["compiler"]}),
               ("actions : un texte seul", {"lignes": [COM], "actions": "compiler"}), ("actions : element qui n'est pas du texte", {"lignes": [COM], "actions": [1]}),
               ("pins : pas un objet", {"lignes": [COM], "actions": ["compiler"], "pins": [PIN]}),
               ("pins : valeur qui n'est pas du texte", {"lignes": [COM], "actions": ["compiler"], "pins": {A: 1234}}),
               ("forcer : un texte seul", {"lignes": [COM], "actions": ["compiler"], "forcer": A}),
               ("forcer : element qui n'est pas du texte", {"lignes": [COM], "actions": ["compiler"], "forcer": [3]})]
        for libelle, corps in cas:
            statut, message = s.post("/lancer", corps)
            verifie((statut, b.appels(), s.serie.en_cours(), PIN in message), (400, [], False, False), f"/lancer, {libelle} : 400, rien n'est lance")
        verifie(s.post("/lancer", {"lignes": [{**COM, "env": "wled-z"}], "actions": ["compiler"]}),
                (409, "wled-z : environnement inconnu"), "/lancer refuse par la serie : 409 avec ses motifs")
        verifie(s.post("/lancer", {"lignes": [COM], "actions": []})[0], 409, "/lancer sans action : 409")
        verifie((b.donnees / "derniers.json").exists(), False, "derniers.json : jamais ecrit par un lancement refuse (12 corps en 400, 2 refus de la serie en 409)")
        verifie(s.erreurs, [], "validation : aucune exception hors du gestionnaire")


class Theiere(Exception):
    """Exception de route inconnue de STATUTS : n'a de statut que si elle y est ajoutee."""


def essai_statuts():
    verifie([build_web.statut_de(e) for e in (PermissionError(), FileNotFoundError(), OSError(), LookupError(), KeyError(), ValueError(), UnicodeDecodeError("utf-8", b"", 0, 1, "x"),
                                                TypeError(), RuntimeError(), Exception())],
            [403, 502, 502, 404, 404, 400, 400, 400, 409, None], "statuts : PermissionError avant OSError, sous-classes comprises, inconnue = None")
    with Banc() as b, Site(b) as s:
        def panne(*_):
            raise Theiere("je suis une theiere")
        with mock.patch.object(build_web.build_sauvegarde, "liste", panne):
            try:
                reponse = s.get(f"/sauvegardes?env={A}")
            except (OSError, http.client.HTTPException):
                reponse = "connexion coupee"
        verifie((reponse, [type(e) for e in s.erreurs]), ("connexion coupee", [Theiere]), "statuts : une exception hors de STATUTS n'est pas rattrapee par la route (laissee a http.server)")
        with mock.patch.object(build_web, "STATUTS", build_web.STATUTS + ((Theiere, 418),)), mock.patch.object(build_web.build_sauvegarde, "liste", panne):
            verifie(s.get(f"/sauvegardes?env={A}"), (418, "je suis une theiere"), "statuts : une exception ajoutee a STATUTS est rattrapee et rendue avec son statut (un seul endroit fait foi)")
        s.erreurs.clear()


def essai_lancer():
    builds = []
    with Banc() as b, module(pin=PIN) as (hote, etat), Site(b, serie=b.serie(builds=lambda: builds.append(1) or [])) as s:
        b.firmware(B)
        avant = empreinte(s.cenv)
        verifie(s.post("/lancer", {"lignes": [COM], "actions": ["compiler"], "pins": {}, "forcer": []}), (200, {"ok": True}), "/lancer : 200")
        b.attend(s.serie)
        verifie(len(builds), 1, "/lancer : la serie est interrogee une seule fois (builds_wled coute 49 s)")
        derniers = json.loads((b.donnees / "derniers.json").read_text(encoding="utf-8"))
        verifie(derniers, {"lignes": [COM], "actions": ["compiler"], "ports": {A: "COM7"}}, "derniers.json : lignes, actions et port COM de l'env")
        reseau = {"env": B, "methode": "reseau", "port": "", "hote": hote}
        verifie(s.lance([reseau], ["compiler", "upload"], pins={B: PIN})[0], 200, "/lancer : envoi par le reseau vers un module protege")
        verifie((fin_env(s.serie.depuis(0, 0), B)["resultat"], etat["release"]), ("succes", RELEASE), "/lancer : le PIN de l'env deverrouille l'envoi")
        derniers = json.loads((b.donnees / "derniers.json").read_text(encoding="utf-8"))
        verifie((derniers["lignes"], derniers["ports"]), ([reseau], {A: "COM7"}), "derniers.json : le dernier lancement, le port COM d'un autre env est garde")
        envs = {e["nom"]: e for e in s.get("/envs")[1]["envs"]}
        verifie((envs[A]["port_memorise"], envs[B]["port_memorise"], s.get("/envs")[1]["derniers"]["actions"]), ("COM7", "", ["compiler", "upload"]),
                "GET /envs : port memorise par env, derniers choix")
        verifie(empreinte(s.cenv), avant, "platformio_wled_cenv.ini inchange (empreinte avant et apres)")
        flux = s.flux("/flux?depuis=0")[1]
        verifie(fuites(b, PIN, flux), [], "PIN : absent du flux, de derniers.json, des journaux et des sauvegardes")
        verifie(s.erreurs, [], "/lancer : aucune exception hors du gestionnaire")


def essai_multifil():
    entre, libere = threading.Event(), threading.Event()

    def builds():
        entre.set()
        libere.wait(30)
        return []
    with Banc() as b, Site(b, serie=b.serie(builds=builds)) as s, mock.patch.object(build_web, "VEILLE", 0.2):
        reponses = []
        fil = threading.Thread(target=lambda: reponses.append(s.post("/lancer", {"lignes": [COM], "actions": ["compiler"]})))
        fil.start()
        verifie(entre.wait(10), True, "multi-fil : /lancer attend la requete des builds en cours")
        debut = time.monotonic()
        verifie((s.get("/execution"), s.get("/envs")[0], s.flux("/flux", jusqu_a=lambda t: ": veille" in t, limite_s=5)[0]),
                ((200, {"en_cours": False, "numero": 0}), 200, 200), "multi-fil : /execution, /envs et /flux repondent pendant /lancer")
        verifie(time.monotonic() - debut < 10, True, "multi-fil : sans attendre la fin de /lancer")
        libere.set()
        fil.join(30)
        verifie(reponses, [(200, {"ok": True})], "multi-fil : /lancer finit par repondre 200")


def essai_execution_arret():
    with Banc() as b, Site(b) as s:
        b.scenario({A: LENT})
        verifie(s.post("/lancer", {"lignes": [COM], "actions": ["compiler"]})[0], 200, "execution : lancement")
        verifie(attend(lambda: len(b.appels()) == 1 and s.get("/execution")[1]["numero"] >= 3), True, "execution : le pio tourne")
        verifie(s.get("/execution")[1]["en_cours"], True, "GET /execution : en_cours vrai pendant une serie")
        verifie(s.post("/lancer", {"lignes": [COM], "actions": ["compiler"]})[0], 409, "/lancer pendant une serie -> 409")
        verifie((s.post("/arreter", {"immediat": "oui"})[0], s.get("/execution")[1]["en_cours"]), (400, True), "/arreter : immediat doit etre un booleen (400), rien arrete")
        verifie(s.post("/arreter", {"immediat": True}), (200, {"ok": True}), "/arreter immediat : 200")
        verifie(attend(lambda: not s.get("/execution")[1]["en_cours"]), True, "execution : en_cours retombe apres l'arret immediat")
        fin = [e for e in s.serie.depuis(0, 0) if e["type"] == "fin"]
        verifie([e["resultat"] for e in fin], ["arrete"], "/arreter immediat : la serie finit « arrete »")
        verifie(s.post("/arreter", {}), (200, {"ok": True}), "/arreter sans serie : sans effet, 200")


def essai_flux():
    with Banc() as b, Site(b) as s, mock.patch.object(build_web, "VEILLE", 0.2):
        s.lance([COM], ["compiler"])
        total = s.get("/execution")[1]["numero"]
        statut, texte = s.flux("/flux", jusqu_a=lambda t: ": veille" in t)
        vus = [e["n"] for e in evenements(texte)]
        verifie((statut, vus), (200, list(range(1, total + 1))), "flux : tous les evenements rejoues depuis le debut, puis « : veille »")
        premier = lambda **kw: [e["n"] for e in evenements(s.flux(jusqu_a=lambda t: ": veille" in t, **kw)[1])][:1]      # noqa: E731
        verifie(premier(chemin="/flux?depuis=5"), [6], "flux : ?depuis=5 reprend a 6")
        verifie(premier(entetes={"Last-Event-ID": "5"}), [6], "flux : Last-Event-ID 5 reprend a 6")
        verifie(premier(chemin=f"/flux?depuis={total}"), [], "flux : rien a rejouer quand le client est a jour")
        for libelle, depuis in (("plus grand que le dernier (outil redemarre)", total + 1000), ("illisible", "abc"), ("non ASCII", "%C2%B2")):
            verifie(premier(chemin=f"/flux?depuis={depuis}"), [1], f"flux : numero {libelle} -> reprise a 1")
        vus = []
        fil = threading.Thread(target=lambda: vus.append(s.flux(f"/flux?depuis={total}")[1]))
        fil.start()
        s.lance([{**COM, "env": B}], ["compiler"])
        fil.join(20)
        verifie(([e["n"] for e in evenements(vus[0])][:1], "fin" in [e["type"] for e in evenements(vus[0])]), ([total + 1], True),
                "flux : un client connecte suit la serie en direct jusqu'a « fin »")


def essai_client_parti():
    with Banc() as b, Site(b) as s, mock.patch.object(build_web, "VEILLE", 0.2):
        c = http.client.HTTPConnection("127.0.0.1", s.port, timeout=10)
        c.request("GET", "/flux")
        c.getresponse().readline()
        verifie(s.actifs, 1, "flux : la requete du flux reste ouverte tant que le client est la")
        c.close()
        verifie(attend(lambda: s.actifs == 0, 10.0), True, "flux : client parti, le fil du flux se termine")
        verifie(s.erreurs, [], "flux : client parti, aucune trace")


def lit_par_increments(s, env, plafond):
    """Texte de /sortie lu par morceaux sous une borne de `plafond` octets par reponse : (morceaux, dernier octet)."""
    morceaux, octet = [], 0
    with mock.patch.object(build_web, "MAX_SORTIE", plafond):
        for _ in range(80):
            _, m = s.get(f"/sortie?env={env}&octet={octet}")
            morceaux.append(m["texte"])
            octet = m["octet"]
            if not m["reste"]:
                break
    return morceaux, octet


def essai_sortie():
    with Banc() as b, Site(b) as s:
        verifie(s.get(f"/sortie?env={A}&octet=0"), (200, {"texte": "", "octet": 0, "reste": False, "lancement": "inf"}),
                "sortie : aucun journal, rien")
        b.scenario({A: {"build": {"lignes": ["\x1b[32mdebut\x1b[0m", "milieu", "fin"]}},
                    B: {"build": {"lignes": ["abcdefghijklmnopqrstuvwxyz", "a\u00e9\u00e9\u00e9\u00e9\u00e9\u00e9", "fin"]}}})
        s.lance([COM], ["compiler"])
        plein = f"--- pio run -e {A}\ndebut\nmilieu\nfin\n--- code de sortie 0\n"
        taille = sum(f.stat().st_size for f in (b.donnees / "journaux").glob(f"*-{A}-*.log"))
        statut, j = s.get(f"/sortie?env={A}&octet=0")
        verifie((statut, j["texte"], j["octet"], j["reste"]), (200, plein, taille, False), "sortie : toute la sortie du lancement, sans codes ANSI")
        lancement = j["lancement"]
        verifie(s.get(f"/sortie?env={A}&octet={taille}"), (200, {"texte": "", "octet": taille, "reste": False, "lancement": lancement}),
                "sortie : a jour, rien de plus")
        morceaux, octet = lit_par_increments(s, A, 30)
        verifie(("".join(morceaux), octet, all(t.endswith("\n") for t in morceaux if t), len(morceaux) > 1), (plein, taille, True, True),
                "sortie : lecture par increments de lignes entieres, bornee par reponse")
        s.lance([{**COM, "env": B}], ["compiler"])
        morceaux, _ = lit_par_increments(s, B, 10)
        verifie("".join(morceaux), f"--- pio run -e {B}\nabcdefghijklmnopqrstuvwxyz\na\u00e9\u00e9\u00e9\u00e9\u00e9\u00e9\nfin\n--- code de sortie 0\n",
                "sortie : une ligne plus longue que la borne est servie en morceaux, sans couper un caractere UTF-8")
        lancement_b = s.get(f"/sortie?env={B}&octet=0")[1]["lancement"]
        verifie((lancement_b != lancement, s.get(f"/sortie?env={A}&octet=0")[1]["lancement"]), (True, lancement_b),
                "sortie : « lancement » change a chaque lancement accepte et reste stable entre deux")
        s.lance([COM], ["compiler", "upload"])
        j = s.get(f"/sortie?env={A}&octet=0")[1]
        verifie((j["lancement"] != lancement, j["texte"].startswith(plein), j["texte"].count("--- pio run"), j["texte"].endswith("--- code de sortie 0\n")),
                (True, True, 2, True), "sortie : nouveau lancement, ses journaux mis bout a bout (compiler puis upload) et eux seuls")
        envoi = j["texte"][len(plein):]
        verifie(("-t upload --upload-port COM7" in envoi, "nobuild" in envoi), (True, False),
                "sortie : le journal de l'envoi par cable (sans nobuild) suit celui de la compilation")
        for libelle, requete in (("env avec ..", "env=..%2F..&octet=0"), ("env vide", "env=&octet=0"), ("env absent", "octet=0"),
                                 ("octet negatif", f"env={A}&octet=-1"), ("octet illisible", f"env={A}&octet=abc"),
                                 ("octet non ASCII", f"env={A}&octet=%C2%B2")):
            verifie(s.get("/sortie?" + requete)[0], 400, f"sortie : {libelle} -> 400")
        verifie(s.erreurs, [], "sortie : aucune exception hors du gestionnaire")


def essai_principal():
    """L'outil lance comme l'annuaire le fait (python -m) : fiche de presence, /execution, port deja pris."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    racine = Path(__file__).resolve().parents[2]
    commande = [sys.executable, "-m", "outils_wled.outils.build.build_web", "--http", str(port), "--local", "--sans-navigateur"]
    environ = {**os.environ, "OUTILS_WLED_DOSSIER": DONNEES, "PYTHONIOENCODING": "utf-8"}
    outil = subprocess.Popen(commande, cwd=racine, env=environ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    try:
        def repond():
            try:
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                c.request("GET", "/execution")
                return json.loads(c.getresponse().read())
            except (OSError, ValueError):
                return None
        verifie(attend(lambda: repond() is not None, 20.0), True, "principal : l'outil repond sur le port demande")
        verifie(repond(), {"en_cours": False, "numero": 0}, "principal : /execution de l'outil lance")
        fiche = json.loads((Path(DONNEES) / "presence" / f"{port}.json").read_text(encoding="utf-8"))
        verifie((fiche["nom"], fiche["port"], fiche["local"]), ("Build et téléversement WLED", port, True), "principal : fiche de presence au nom d'acces du registre")
        second = subprocess.run(commande, cwd=racine, env=environ, capture_output=True, text=True, encoding="utf-8", timeout=60)
        verifie((second.returncode, "ERREUR : port" in second.stdout), (1, True), "principal : port deja pris, code 1 et message")
        refus = subprocess.run(commande[:3] + ["--http", "80", "--local", "--sans-navigateur"], cwd=racine, env=environ, capture_output=True, text=True, timeout=60)
        verifie(refus.returncode, 2, "principal : port 80 refuse par argparse")
    finally:
        outil.kill()
        outil.communicate()


def arrete(serie, **kw):
    """arrete_serie sans sa sortie : (ce qu'elle a ecrit)."""
    with contextlib.redirect_stdout(io.StringIO()) as sortie:
        build_web.arrete_serie(serie, **kw)
    return sortie.getvalue()


def essai_arret_serie():
    with Banc() as b:
        s = b.serie()
        verifie(arrete(s), "", "fermeture : rien en cours, rien a faire")
        b.scenario({A: {"build": {"lignes": ["debut", "@pause 1.0", "fin"]}}})
        s.lance([Ligne(A, "cable"), Ligne(B, "cable")], ["compiler"])
        attend(lambda: len(b.appels()) == 1)
        ecrit = arrete(s)
        fin = [e for e in s.depuis(0, 0) if e["type"] == "fin"][0]
        verifie((s.en_cours(), fin["resultat"], fin["succes"], fin["non_lances"], "Ctrl+C" in ecrit), (False, "arrete", [A], [B], True),
                "fermeture : l'env en cours va a son terme, aucun suivant")
    with Banc() as b:
        b.scenario({A: LENT})
        s = b.serie()
        s.lance([Ligne(A, "cable")], ["compiler"])
        attend(lambda: len(b.appels()) == 1)
        coupe = []

        def dort(duree):                                    # le Ctrl+C de l'utilisateur, une fois
            if not coupe:
                coupe.append(1)
                raise KeyboardInterrupt
            time.sleep(duree)
        ecrit = arrete(s, dort=dort)
        fin = [e for e in s.depuis(0, 0) if e["type"] == "fin"][0]
        verifie((s.en_cours(), fin["resultat"], fin["arretes"], "arret force" in ecrit), (False, "arrete", [A], True),
                "fermeture : un second Ctrl+C force l'arret immediat, pio tue")


if __name__ == "__main__":
    sys.exit(lance_bancs(essai_lecture, essai_detection, essai_hote, essai_garde_post, essai_acces_distant, essai_validation, essai_statuts, essai_lancer,
                         essai_multifil, essai_execution_arret, essai_flux, essai_client_parti, essai_sortie, essai_arret_serie, essai_principal))
