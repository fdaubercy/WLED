"""Banc de outils_wled.outils.faux_module (faux module WLED pour les essais sans carte). Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_faux_module
Serveurs sur le port 0 (127.0.0.1), arretes proprement a la fin ; aucun reseau reel. Les binaires d'essai portent la
structure WSTS fabriquee par aide_firmware (hash djb2 juste). Un redemarrage dure `coupure` = 2 s ; les essais n'attendent
pas : ils ramenent le module en reglant `demarre_a`, et verifient la duree sur l'etat plutot qu'a l'horloge.
"""
import contextlib
import http.client
import io
import json
import os
import shutil
import socket
import sys
import tempfile
import time
from http.server import ThreadingHTTPServer
from threading import Thread

DOSSIER_BANC = tempfile.mkdtemp(prefix="banc_faux_module_")      # pose AVANT l'import : le vrai poste n'est jamais touche
os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER_BANC

from outils_wled.commun import acces_web, serveur  # noqa: E402
from outils_wled.outils.faux_module import faux_module, faux_module_routes  # noqa: E402
from outils_wled.tests.aide_firmware import binaire, corps_multipart  # noqa: E402

ECHECS = []
ENTETE_JSON = {"Content-Type": "application/json"}
UNLOCK_PIN = "Please unlock settings using PIN code!"
UNLOCK_OTA = "Please unlock OTA in security settings!"


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def demarre(controle=None, **etat):
    """Faux module sur 127.0.0.1:0 dans un thread ; rend (serveur, port), l'etat complete est dans serveur.etat."""
    complet = {"nom": "Faux WLED", "mac": "0a0b0c0d0e0f", "temps_reel": False, "noeuds": []}
    complet.update(etat)
    acces = acces_web.Acces(0, True, "faux module WLED")
    if controle:
        acces.controle = controle
    srv = ThreadingHTTPServer(("127.0.0.1", 0), faux_module.fabrique_gestionnaire(complet, acces))
    srv.etat = complet
    Thread(target=srv.serve_forever, args=(0.05,), daemon=True).start()      # sondage court : shutdown() n'attend pas 0,5 s
    return srv, srv.server_address[1]


@contextlib.contextmanager
def module(**etat):
    srv, port = demarre(**etat)
    try:
        yield port, srv.etat
    finally:
        srv.shutdown()
        srv.server_close()


def requete(port, chemin, methode="GET", corps=None, entetes=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request(methode, chemin, corps, entetes or {})
    r = c.getresponse()
    reponse = r.read()
    c.close()
    return r.status, dict(r.getheaders()), reponse


def get(port, chemin):
    return json.loads(requete(port, chemin)[2].decode("utf-8"))


def poste_json(port, objet):
    return requete(port, "/json", "POST", json.dumps(objet).encode("utf-8"), ENTETE_JSON)


def envoie(port, chemin, parties):
    corps, type_contenu = corps_multipart(parties)
    return requete(port, chemin, "POST", corps, {"Content-Type": type_contenu})


def poste_tronque(port, chemin, corps, type_contenu, garde):
    """POST qui annonce len(corps) octets mais n'en envoie que `garde`, puis ferme son cote ecriture et lit jusqu'a la
    fermeture par le module (sans sleep : un TimeoutError fait echouer le banc). Rend les octets recus."""
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        entetes = f"POST {chemin} HTTP/1.0\r\nContent-Type: {type_contenu}\r\nContent-Length: {len(corps)}\r\n\r\n"
        s.sendall(entetes.encode() + corps[:garde])
        s.shutdown(socket.SHUT_WR)
        recu = b""
        while morceau := s.recv(4096):
            recu += morceau
    return recu


def muet(port):
    try:
        requete(port, "/json/info")
    except ConnectionError:                  # RemoteDisconnected : le module coupe sans repondre ; un delai depasse n'en est pas un
        return True
    return False


def revient(etat):
    """Fin du redemarrage sans attendre la coupure."""
    etat["demarre_a"] = time.monotonic()


def essai_info_et_fichiers():
    with module(demarre_a=time.monotonic() - 100) as (port, etat):
        info = get(port, "/json/info")
        verifie(info["release"], "ESP32-S3_16MB_opi", "info : release par defaut")
        verifie(isinstance(info["uptime"], int) and 99 <= info["uptime"] <= 101, True, "info : uptime entier depuis demarre_a")
        statut, entetes, corps = requete(port, "/cfg.json")
        verifie((statut, entetes.get("Content-Type"), json.loads(corps)),
                (200, "application/json; charset=utf-8", {"id": {"name": "Faux WLED"}}), "GET /cfg.json")
        verifie(requete(port, "/presets.json")[2], b'{"0":{}}', "GET /presets.json")
        del etat["fichiers"]["/presets.json"]
        verifie(requete(port, "/presets.json")[0], 404, "GET /presets.json absent : 404")
        verifie(get(port, "/json/cfg"), {"ota": {"lock": False, "same-subnet": True}}, "GET /json/cfg : OTA libre")
        etat["ota_lock"] = True
        verifie(get(port, "/json/cfg"), {"ota": {"lock": True, "same-subnet": True}}, "GET /json/cfg : OTA verrouillee")
    with module(release="ESP32") as (port, _):
        verifie(get(port, "/json/info")["release"], "ESP32", "info : release donnee")


def essai_requetes():
    with module(demarre_a=time.monotonic() - 100) as (port, etat):
        get(port, "/json/info")
        requete(port, "/edit?func=list")
        poste_json(port, {"on": True})
        requete(port, "/inconnu")
        verifie(etat["requetes"], [("GET", "/json/info"), ("GET", "/edit?func=list"), ("POST", "/json"), ("GET", "/inconnu")],
                "requetes : (methode, adresse complete avec sa requete) dans l'ordre")
        etat["demarre_a"] = time.monotonic() + 60
        muet(port)
        verifie(len(etat["requetes"]), 4, "requetes : une requete restee sans reponse n'est pas comptee")
        etat["demarre_a"] = time.monotonic() - 1
        etat["requetes"][:] = [("GET", "/vieille")] * 6000
        get(port, "/json/info")
        verifie((len(etat["requetes"]), etat["requetes"][-1]), (faux_module.MEMOIRE_REQUETES, ("GET", "/json/info")),
                "requetes : les plus recentes seulement")


def essai_pin():
    with module() as (port, etat):
        verifie(requete(port, "/edit?func=list")[0], 200, "sans PIN : /edit?func=list libre")
        verifie(requete(port, "/update")[0], 200, "sans PIN ni verrou : GET /update libre")
    with module(pin="1234") as (port, etat):
        verifie(etat["pin_ok"], False, "avec un PIN : verrouille au depart")
        statut, _, corps = requete(port, "/edit?func=list")
        verifie((statut, UNLOCK_PIN in corps.decode()), (401, True), "verrouille : /edit?func=list 401 et texte du firmware")
        verifie(requete(port, "/update")[0], 401, "verrouille : GET /update 401")
        statut, _, corps = poste_json(port, {"pin": "0000"})
        verifie((statut, corps, etat["pin_ok"]), (200, b'{"success":true}', False), "mauvais PIN : success quand meme, reste verrouille")
        verifie(requete(port, "/edit?func=list")[0], 401, "mauvais PIN : /edit toujours 401")
        statut, _, corps = poste_json(port, {"pin": "1234"})
        verifie((statut, corps, etat["pin_ok"]), (200, b'{"success":true}', True), "bon PIN : deverrouille")
        statut, _, corps = requete(port, "/edit?func=list")
        taille = {nom: len(donnees) for nom, donnees in etat["fichiers"].items()}
        verifie((statut, json.loads(corps)), (200, [{"name": "cfg.json", "type": "file", "size": taille["/cfg.json"]},
                                                    {"name": "presets.json", "type": "file", "size": taille["/presets.json"]}]),
                "deverrouille : liste des fichiers du module")
        verifie(requete(port, "/update")[0], 200, "deverrouille : GET /update 200")
        verifie(requete(port, "/edit")[0], 404, "deverrouille : /edit sans func : pas imite, 404")
        poste_json(port, {"pin": 1234})
        poste_json(port, {"on": True})
        verifie(etat["pin_ok"], True, "PIN qui n'est pas une chaine, ou absent : sans effet")
        poste_json(port, {"pin": "9999"})
        verifie((etat["pin_ok"], requete(port, "/edit")[0]), (False, 401), "mauvais PIN apres un bon : reverrouille, /edit sans func 401")
        poste_json(port, {"pin": "12345"})
        verifie(etat["pin_ok"], True, "PIN compare sur 4 caracteres, comme strncmp du firmware")
        statut, _, corps = requete(port, "/json", "POST", b"{pas du json", ENTETE_JSON)
        verifie((statut, corps), (400, b'{"error":9}'), "POST /json illisible : 400 {error:9}")
        verifie(requete(port, "/json", "POST", b"[1]", ENTETE_JSON)[0], 400, "POST /json qui n'est pas un objet : 400")
        etat["pin_ok"] = False
        pin = b'{"pin":"1234"}'
        verifie((requete(port, "/json", "POST", pin)[0], etat["pin_ok"]), (404, False), "POST /json sans Content-Type : 404, PIN non lu")
        verifie((requete(port, "/json", "POST", pin, {"Content-Type": "text/plain"})[0], etat["pin_ok"]), (404, False),
                "POST /json en text/plain : 404, PIN non lu")
        verifie((requete(port, "/json", "POST", pin, {"Content-Type": "Application/JSON ; charset=utf-8"})[0], etat["pin_ok"]),
                (200, True), "POST /json : type compare sans parametres ni casse")


def essai_upload():
    cfg = b'{"id":{"name":"Restauree"}}'
    with module(pin="1234", coupure=2, demarre_a=time.monotonic() - 100) as (port, etat):
        avant = dict(etat["fichiers"])
        statut, _, corps = envoie(port, "/upload", [("data", "/presets.json", b'{"1":{}}')])
        verifie((statut, UNLOCK_PIN in corps.decode(), etat["fichiers"]), (401, True, avant), "upload verrouille : 401, rien ecrit")
        poste_json(port, {"pin": "1234"})
        corps, type_contenu = corps_multipart([("data", "/cfg.json", cfg)])
        verifie(poste_tronque(port, "/upload", corps, type_contenu, len(corps) - 10), b"", "upload tronque : aucune reponse")
        verifie((etat["fichiers"], muet(port)), (avant, False), "upload tronque : fichier non ecrit, module non muet")
        statut, entetes, corps = envoie(port, "/upload", [("data", "presets.json", b'{"1":{}}')])
        verifie((statut, corps, entetes.get("Content-Type")), (200, b"File Uploaded!", "text/plain; charset=utf-8"),
                "upload de presets.json : File Uploaded!")
        verifie(etat["fichiers"]["/presets.json"], b'{"1":{}}', "upload : « / » ajoute au nom du fichier")
        verifie(requete(port, "/presets.json")[2], b'{"1":{}}', "upload : lisible par GET /presets.json")
        verifie(get(port, "/json/info")["uptime"] >= 99, True, "upload de presets.json : pas de redemarrage")
        statut, _, corps = envoie(port, "/upload", [("data", "/cfg.json", cfg)])
        verifie((statut, corps), (200, b"Config restore ok.\nRebooting..."), "upload de cfg.json : Config restore ok")
        verifie(etat["fichiers"]["/cfg.json"], cfg, "upload de cfg.json : ecrit")
        verifie(muet(port), True, "upload de cfg.json : module muet")
        revient(etat)
        verifie(get(port, "/json/info")["uptime"] < 5, True, "upload de cfg.json : revient, uptime remis a zero")
        verifie((etat["pin_ok"], etat["fichiers"]["/cfg.json"]), (False, cfg), "redemarrage : PIN reverrouille, fichiers gardes")
        poste_json(port, {"pin": "1234"})
        envoie(port, "/upload", [("data", "/ancienne_cfg.json", b"{}")])
        verifie(muet(port), True, "cfg.json dans le nom du fichier : redemarrage aussi")
        revient(etat)
        poste_json(port, {"pin": "1234"})
        verifie(envoie(port, "/upload", [("texte", None, b"seul")])[0], 400, "upload sans fichier : 400")
        verifie(requete(port, "/upload", "POST", b"x", {"Content-Type": "text/plain"})[0], 400, "upload sans multipart : 400")


def essai_update():
    kw = dict(release="ESP32-S3_16MB_opi", coupure=2)
    avec = [("update", "firmware.bin", binaire("ESP32"))]
    with module(**kw, demarre_a=time.monotonic() - 100) as (port, etat):
        def intact(libelle):
            verifie((etat["release"], get(port, "/json/info")["uptime"] >= 99), ("ESP32-S3_16MB_opi", True), libelle + " : release gardee, pas de redemarrage")

        statut, _, corps = envoie(port, "/update", avec)
        texte = corps.decode()
        verifie(statut, 500, "release differente : 500")
        verifie(("Update failed!" in texte, "current='ESP32-S3_16MB_opi', uploaded='ESP32'" in texte,
                 "Enable 'Ignore firmware validation' to proceed anyway." in texte), (True, True, True), "release differente : textes du firmware")
        intact("release differente")
        verifie(envoie(port, "/update", avec + [("skipValidation", None, b"1")])[0], 500, "skipValidation apres le fichier : ignore, 500")
        intact("skipValidation apres le fichier")
        verifie(envoie(port, "/update", [("skipValidation", None, b"0")] + avec)[0], 500, "skipValidation=0 : 500")
        statut, _, corps = envoie(port, "/update", [("update", "firmware.bin", binaire(None))])
        verifie((statut, b"missing compatibility metadata" in corps), (500, True), "binaire sans structure WSTS : 500")
        intact("binaire sans structure")
        statut, _, corps = envoie(port, "/update", [("autre", None, b"1")])
        verifie((statut, b"Internal server fault" in corps), (500, True), "mise a jour sans fichier : 500 Internal server fault")
        intact("mise a jour sans fichier")
        corps, type_contenu = corps_multipart([("skipValidation", None, b"1")] + avec)
        verifie(poste_tronque(port, "/update", corps, type_contenu, len(corps) - 40), b"", "envoi tronque : aucune reponse")
        verifie((etat["release"], muet(port), get(port, "/json/info")["uptime"] >= 99), ("ESP32-S3_16MB_opi", False, True),
                "envoi tronque : release gardee, module non muet, pas de redemarrage")
        avant = time.monotonic()
        statut, _, corps = envoie(port, "/update", [("skipValidation", None, b"1")] + avec)
        apres = time.monotonic()
        verifie((statut, b"Update successful!" in corps), (200, True), "skipValidation avant le fichier : 200 Update successful!")
        verifie(avant + 2 <= etat["demarre_a"] <= apres + 2, True, "mise a jour : le mutisme dure `coupure` secondes")
        verifie((etat["release"], muet(port)), ("ESP32", True), "mise a jour : release du binaire, module muet")
        time.sleep(0.1)
        verifie(muet(port), True, "mise a jour : toujours muet pendant la coupure")
        revient(etat)
        info = get(port, "/json/info")
        verifie((info["uptime"] < 5, info["release"]), (True, "ESP32"), "mise a jour : uptime remis a zero, release du binaire")
    with module(**kw, demarre_a=time.monotonic() - 100) as (port, etat):
        verifie(envoie(port, "/update", [("update", "firmware.bin", binaire("ESP32-S3_16MB_opi_V4"))])[0], 200,
                "release du binaire en _V4 : normalisee, 200")
        verifie(etat["release"], "ESP32-S3_16MB_opi_V4", "release _V4 du binaire reprise telle quelle")
    with module(**kw, demarre_a=time.monotonic() - 100) as (port, etat):
        verifie(envoie(port, "/update", [("skipValidation", None, b"1"), ("update", "f.bin", binaire(None))])[0], 200,
                "binaire sans structure mais skipValidation : 200")
        verifie(etat["release"], "ESP32-S3_16MB_opi", "binaire sans structure : release gardee")
    with module(release="ESP32-S3_16MB_opi", coupure=None) as (port, etat):
        envoie(port, "/update", [("skipValidation", None, b"1")] + avec)
        verifie((muet(port), etat["release"], etat["demarre_a"]), (True, "ESP32", float("inf")),
                "coupure None : muet, retour jamais (demarre_a infini)")


def essai_update_refuse():
    avec = [("skipValidation", None, b"1"), ("update", "firmware.bin", binaire("ESP32"))]
    with module(ota_lock=True, pin="1234", demarre_a=time.monotonic() - 100) as (port, etat):
        def intact(libelle):
            verifie((etat["release"], get(port, "/json/info")["uptime"] >= 99), ("ESP32-S3_16MB_opi", True), libelle + " : release gardee, pas de redemarrage")

        statut, entetes, corps = envoie(port, "/update", avec)
        verifie((statut, UNLOCK_PIN in corps.decode(), entetes.get("Content-Type")), (401, True, "text/html; charset=utf-8"),
                "POST /update : le PIN passe avant le verrou OTA")
        intact("POST /update sans PIN")
        corps = requete(port, "/update")[2].decode()
        verifie((UNLOCK_OTA in corps, UNLOCK_PIN in corps), (True, False), "GET /update : le verrou OTA passe avant le PIN")
        poste_json(port, {"pin": "1234"})
        statut, _, corps = envoie(port, "/update", avec)
        verifie((statut, UNLOCK_OTA in corps.decode()), (401, True), "POST /update, PIN bon, OTA verrouillee : 401")
        intact("POST /update, OTA verrouillee")
        statut, _, corps = requete(port, "/update")
        verifie((statut, UNLOCK_OTA in corps.decode()), (401, True), "GET /update, OTA verrouillee : 401")
        # refus immediat : la reponse arrive alors que la plus grande partie du corps n'est pas encore envoyee
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.putrequest("POST", "/update")
        c.putheader("Content-Length", "1000000")
        c.endheaders()
        c.send(b"x" * 100)
        statut = c.getresponse().status
        c.close()
        verifie(statut, 401, "POST /update : 401 rendu avant la fin du corps")
        intact("refus immediat")


def essai_multipart():
    brut = (b'--B\r\nContent-Disposition: form-data; name="a"\r\n\r\n1\r\n--B\r\n'
            b'Content-Disposition: form-data; name="f"; filename="x y.bin"\r\nContent-Type: application/octet-stream\r\n\r\n'
            b'\x00\r\n--\r\na--Bidon\r\n\r\n--B--\r\nepilogue')
    verifie(faux_module_routes.multipart(brut, "multipart/form-data; boundary=B"),
            [("a", None, b"1"), ("f", "x y.bin", b"\x00\r\n--\r\na--Bidon\r\n")],
            "multipart : champ, puis fichier dont les donnees portent \\r\\n, -- et --B en milieu de ligne")
    verifie(faux_module_routes.multipart(brut, 'multipart/form-data; charset=x; boundary="B"')[0], ("a", None, b"1"), "multipart : frontiere entre guillemets")
    verifie(faux_module_routes.multipart(brut, "application/json"), [], "multipart : type qui n'en est pas un")
    verifie(faux_module_routes.multipart(b"", "multipart/form-data; boundary=B"), [], "multipart : corps vide")
    corps, type_contenu = corps_multipart([("update", "firmware.bin", binaire("ESP32"))])
    verifie(faux_module_routes.multipart(corps, type_contenu), [("update", "firmware.bin", binaire("ESP32"))], "multipart : binaire entier rendu octet pour octet")


def essai_options():
    pris, acces_pris = {}, []

    def fabrique(etat, acces):
        pris.update(etat)
        acces_pris.append(acces)

    def refuse(*a):
        raise OSError("le banc ne demarre aucun serveur")
    sauve = faux_module.fabrique_gestionnaire, serveur.cree
    faux_module.fabrique_gestionnaire, serveur.cree = fabrique, refuse
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            faux_module.principal(["--local"])
            defauts = dict(pris)
            pris.clear()
            faux_module.principal(["--local", "--release", "ESP32", "--pin", "4321", "--ota-lock", "--coupure", "0.5"])
            choisis = dict(pris)
            faux_module.principal(["--local", "--env", "wled-s3-N16R8"])
        codes = []
        for mauvais in (["--coupure", "-1"], ["--coupure", "abc"], ["--coupure", "nan"], ["--env", "../x"], ["--env", ""]):
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    faux_module.principal(["--local"] + mauvais)
            except SystemExit as e:
                codes.append(e.code)
    finally:
        faux_module.fabrique_gestionnaire, serveur.cree = sauve
    cles = ("release", "pin", "ota_lock", "coupure")
    verifie({k: defauts[k] for k in cles}, {"release": "ESP32-S3_16MB_opi", "pin": "", "ota_lock": False, "coupure": 3.0}, "options : valeurs par defaut")
    verifie({k: choisis[k] for k in cles}, {"release": "ESP32", "pin": "4321", "ota_lock": True, "coupure": 0.5}, "options : --release --pin --ota-lock --coupure")
    verifie(codes, [2, 2, 2, 2, 2], "--coupure negatif, illisible ou nan, --env invalide ou vide : refuse par argparse")
    verifie([a.presence_en_plus for a in acces_pris], [{}, {}, {"env": "wled-s3-N16R8"}],
            "--env : ajoute a la fiche de presence (rattachement du faux module a un env), rien sans l'option")
    acces = acces_web.Acces(0, True, "faux module WLED")
    acces.presence_en_plus = {"env": "wled-b"}
    with contextlib.redirect_stdout(io.StringIO()):
        acces.annonce(False)
    fiche = json.loads((acces_web.dossier_presence() / "0.json").read_text(encoding="utf-8"))
    acces.efface_presence()
    verifie((fiche["env"], fiche["nom"]), ("wled-b", "faux module WLED"), "fiche de presence : champs en plus ecrits avec les autres")


def main():
    srv, port = demarre(noeuds=["127.0.0.1:7820"])
    try:
        info = get(port, "/json/info")
        verifie((info["name"], info["mac"], info["ver"]), ("Faux WLED", "0a0b0c0d0e0f", "17.0.0-faux"), "info de base")
        verifie((info["live"], info["lm"]), (False, ""), "pas de temps reel par defaut")
        verifie((info["lip"], info["arch"], info["leds"]), ("", "esp32", {"count": 30, "pwr": 0, "maxpwr": 0}),
                "info : lip, arch, leds")
        verifie(get(port, "/json/nodes"),
                {"nodes": [{"name": "Faux WLED 2", "type": 32, "ip": "127.0.0.1:7820", "age": 0, "vid": 0}]}, "noeuds")
        verifie(get(port, "/json/state"), {"on": True, "bri": 128, "seg": []}, "etat")
        statut, entetes, corps = requete(port, "/json/info")
        verifie(entetes.get("Access-Control-Allow-Origin"), "*", "CORS ouvert comme WLED")
        verifie(entetes.get("Content-Type"), "application/json; charset=utf-8", "JSON en UTF-8")
        verifie(requete(port, "/inconnu")[0], 404, "route inconnue")
        verifie(requete(port, "/inconnu", "POST", b"{}")[0], 404, "POST sur une route inconnue : 404")
        statut, entetes, corps = requete(port, "/")
        verifie((statut, entetes.get("Location"), corps), (302, "/json/info", b""), "GET / : 302 vers /json/info")
        verifie(requete(port, "/?x=1")[0], 302, "GET /?x=1 : 302 aussi")
        verifie(requete(port, "/json/info/")[0], 404, "TEMOIN /json/info/ : 404, pas de 302")
        verifie(faux_module.fabrique_gestionnaire({}, acces_web.Acces(0, True, "t")).timeout, serveur.DELAI_SOCKET,
                "gestionnaire : timeout = serveur.DELAI_SOCKET")
    finally:
        srv.shutdown()
        srv.server_close()

    srv, port = demarre(nom="Salon été", temps_reel=True, noeuds=["a:1", "b"])
    try:
        info = get(port, "/json/info")
        verifie((info["live"], info["lm"]), (True, "DDP"), "temps reel demande : live et DDP")
        verifie(info["name"], "Salon été", "nom non ASCII aller-retour UTF-8")
        verifie([(n["name"], n["ip"]) for n in get(port, "/json/nodes")["nodes"]],
                [("Salon été 2", "a:1"), ("Salon été 3", "b")], "plusieurs noeuds numerotes, ip telle quelle")
    finally:
        srv.shutdown()
        srv.server_close()

    srv, port = demarre()
    try:
        verifie(get(port, "/json/nodes"), {"nodes": []}, "sans --noeud : liste vide")
    finally:
        srv.shutdown()
        srv.server_close()

    def refuse(h):
        h.rfile.read(int(h.headers.get("Content-Length") or 0))      # corps lu : sinon la fermeture enverrait un RST avant le 403
        h.send_response(403)
        h.send_header("Content-Length", "0")
        h.end_headers()
        return False

    srv, port = demarre(controle=refuse)       # acces.controle() est bien appele en tete de do_GET et do_POST, son refus coupe la route
    try:
        verifie((requete(port, "/json/info")[0], requete(port, "/json", "POST", b"{}")[0]), (403, 403),
                "controle d'acces appele en tete de do_GET et de do_POST")
    finally:
        srv.shutdown()
        srv.server_close()

    def pas_de_serveur(*a):
        raise OSError("le banc ne demarre aucun serveur")      # une regression sur --http ne doit pas lier le port 80
    cree, serveur.cree = serveur.cree, pas_de_serveur
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            code = faux_module.principal(["--http", "80"])
    except SystemExit as e:
        code = e.code
    finally:
        serveur.cree = cree
    verifie(code, 2, "--http 80 : refuse par argparse (port_valide), rien demarre")

    essai_info_et_fichiers()
    essai_requetes()
    essai_pin()
    essai_upload()
    essai_update()
    essai_update_refuse()
    essai_multipart()
    essai_options()

    shutil.rmtree(DOSSIER_BANC, ignore_errors=True)
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(main())
