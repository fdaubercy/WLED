"""Faux module WLED : petit serveur HTTP qui imite l'API JSON d'un controleur WLED, pour les essais sans carte.

Lancement depuis la racine du depot : python -m outils_wled.outils.faux_module.faux_module --http 7819
Routes (GET) : /json/info, /json/nodes, /json/state. Les routes des lots suivants (/json/cfg, /update, /upload, PIN)
ne sont pas encore la. Regle d'acces : acces_web.py (ce PC sans jeton, autre appareil avec le jeton de la console).

    --nom         nom du module (defaut « Faux WLED »)
    --mac         adresse MAC sans separateurs (defaut 0a0b0c0d0e0f)
    --temps-reel  le module se dit en reception temps reel (live vrai, mode DDP)
    --noeud IP    voisin annonce par /json/nodes, repetable ; la valeur est reprise telle quelle (elle peut porter :port)
"""
import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from outils_wled.commun import acces_web

PORT_DEFAUT = 7819
VERSION = "17.0.0-faux"


def info(etat):
    return {"ver": VERSION, "name": etat["nom"], "mac": etat["mac"], "live": etat["temps_reel"],
            "lm": "DDP" if etat["temps_reel"] else "", "lip": "", "arch": "esp32",
            "leds": {"count": 30, "pwr": 0, "maxpwr": 0}}


def noeuds(etat):
    return {"nodes": [{"name": f"{etat['nom']} {n + 2}", "type": 32, "ip": ip, "age": 0, "vid": 0}
                      for n, ip in enumerate(etat["noeuds"])]}


def fabrique_gestionnaire(etat, acces):
    routes = {"/json/info": lambda: info(etat), "/json/nodes": lambda: noeuds(etat),
              "/json/state": lambda: {"on": True, "bri": 128, "seg": []}}

    class Gestionnaire(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            pass

        def do_GET(self):
            if not acces.controle(self):
                return
            route = routes.get(self.path.partition("?")[0])
            statut, corps = (200, json.dumps(route(), ensure_ascii=False).encode("utf-8")) if route else (404, b"{}")
            self.send_response(statut)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")      # comme WLED : les pages d'un autre port le lisent
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

    return Gestionnaire


def principal(argv=None):
    opt = argparse.ArgumentParser(description="Faux module WLED : imite l'API JSON d'un controleur, sans carte.")
    opt.add_argument("--http", type=int, default=PORT_DEFAUT, help=f"port du serveur (defaut {PORT_DEFAUT})")
    opt.add_argument("--nom", default="Faux WLED", help="nom du module (defaut « Faux WLED »)")
    opt.add_argument("--mac", default="0a0b0c0d0e0f", help="adresse MAC sans separateurs (defaut 0a0b0c0d0e0f)")
    opt.add_argument("--temps-reel", action="store_true", help="se dire en reception temps reel (live vrai, mode DDP)")
    opt.add_argument("--noeud", action="append", default=[], metavar="IP",
                     help="voisin annonce par /json/nodes (repetable, valeur reprise telle quelle)")
    acces_web.ajoute_options(opt)
    args = opt.parse_args(argv)
    etat = {"nom": args.nom, "mac": args.mac, "temps_reel": args.temps_reel, "noeuds": args.noeud}
    acces = acces_web.Acces(args.http, args.local, "faux module WLED")    # = nom_acces du registre (fiche de presence)
    try:
        serveur = ThreadingHTTPServer((acces.hote, args.http), fabrique_gestionnaire(etat, acces))
    except OSError as erreur:
        print(f"ERREUR : port {args.http} indisponible ({erreur}). L'outil tourne peut-etre deja.")
        return 1
    serveur.daemon_threads = True
    acces.annonce(not args.sans_navigateur)
    print("Ctrl+C pour arreter.", flush=True)
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        serveur.server_close()
        acces.efface_presence()
    return 0


if __name__ == "__main__":
    sys.exit(principal())
