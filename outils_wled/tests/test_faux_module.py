"""Banc de outils_wled.outils.faux_module.faux_module (faux module WLED pour les essais sans carte). Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_faux_module
Serveurs sur le port 0 (127.0.0.1), arretes proprement a la fin ; aucun reseau reel.
"""
import http.client
import json
import os
import shutil
import sys
import tempfile
from http.server import ThreadingHTTPServer
from threading import Thread

DOSSIER_BANC = tempfile.mkdtemp(prefix="banc_faux_module_")      # pose AVANT l'import : le vrai poste n'est jamais touche
os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER_BANC

from outils_wled.commun import acces_web  # noqa: E402
from outils_wled.outils.faux_module import faux_module  # noqa: E402

ECHECS = []


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def demarre(controle=None, **etat):
    """Faux module sur 127.0.0.1:0 dans un thread ; rend (serveur, port). `controle` remplace acces.controle."""
    complet = {"nom": "Faux WLED", "mac": "0a0b0c0d0e0f", "temps_reel": False, "noeuds": []}
    complet.update(etat)
    acces = acces_web.Acces(0, True, "faux module WLED")
    if controle:
        acces.controle = controle
    srv = ThreadingHTTPServer(("127.0.0.1", 0), faux_module.fabrique_gestionnaire(complet, acces))
    Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def requete(port, chemin):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("GET", chemin)
    r = c.getresponse()
    corps = r.read()
    c.close()
    return r.status, dict(r.getheaders()), corps


def get(port, chemin):
    return json.loads(requete(port, chemin)[2].decode("utf-8"))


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
        verifie(requete(port, "/json/cfg")[0], 404, "hors lot 1 : /json/cfg absent")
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
        h.send_response(403)
        h.send_header("Content-Length", "0")
        h.end_headers()
        return False

    srv, port = demarre(controle=refuse)       # acces.controle() est bien appele en tete de do_GET et son refus coupe la route
    try:
        verifie(requete(port, "/json/info")[0], 403, "controle d'acces appele en tete de do_GET")
    finally:
        srv.shutdown()
        srv.server_close()

    shutil.rmtree(DOSSIER_BANC, ignore_errors=True)
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(main())
