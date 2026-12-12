"""Faux module WLED : petit serveur HTTP qui imite un controleur WLED (API JSON, sauvegarde, PIN, mise a jour OTA), pour les essais sans carte.

Lancement depuis la racine du depot : python -m outils_wled.outils.faux_module.faux_module --http 7819
Routes (GET) : /json/info (avec release et uptime), /json/nodes, /json/state, /json/cfg, /cfg.json, /presets.json, /edit?func=list,
/update ; / renvoie (302) vers /json/info. POST : /json (PIN), /upload (fichiers, cfg.json redemarre), /update (firmware.bin).
Les routes du lot 2, l'etat d'essai et leurs ecarts avec le firmware sont decrits dans faux_module_routes.py.
Regle d'acces : acces_web.py (ce PC sans jeton, autre appareil avec le jeton de la console).

    --nom         nom du module (defaut « Faux WLED »)
    --mac         adresse MAC sans separateurs (defaut 0a0b0c0d0e0f)
    --temps-reel  le module se dit en reception temps reel (live vrai, mode DDP)
    --noeud IP    voisin annonce par /json/nodes, repetable ; la valeur est reprise telle quelle (elle peut porter :port)
    --release     release du firmware en place (defaut ESP32-S3_16MB_opi) ; une mise a jour exige la meme (sauf skipValidation)
    --pin         PIN des reglages (defaut aucun) : /upload, /edit et /update refusent tant qu'il n'est pas saisi par POST /json
    --ota-lock    mises a jour OTA verrouillees dans les reglages de securite
    --coupure S   secondes de mutisme apres un redemarrage (defaut 3)
    --env NOM     env PlatformIO auquel l'annuaire et l'outil de build rattachent ce module (ecrit dans sa fiche de presence)
"""
import argparse
import re
import sys
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qsl

from outils_wled.commun import acces_web, serveur
from outils_wled.outils.faux_module import faux_module_routes as routes

PORT_DEFAUT = 7819
VERSION = "17.0.0-faux"
TAILLE_MAX = 16 * 1024 * 1024         # octets : un firmware.bin fait environ 2 Mio
MEMOIRE_REQUETES = 5000               # requetes gardees dans etat["requetes"]


def info(etat):
    return {"ver": VERSION, "name": etat["nom"], "mac": etat["mac"], "live": etat["temps_reel"],
            "lm": "DDP" if etat["temps_reel"] else "", "lip": "", "arch": "esp32", "release": etat["release"],
            "uptime": int(time.monotonic() - etat["demarre_a"]),
            "leds": {"count": 30, "pwr": 0, "maxpwr": 0}}


def noeuds(etat):
    return {"nodes": [{"name": f"{etat['nom']} {n + 2}", "type": 32, "ip": ip, "age": 0, "vid": 0}
                      for n, ip in enumerate(etat["noeuds"])]}


def fabrique_gestionnaire(etat, acces):
    routes.complete(etat)
    routes_json = {"/json/info": lambda: info(etat), "/json/nodes": lambda: noeuds(etat),
                   "/json/state": lambda: {"on": True, "bri": 128, "seg": []}}
    introuvable = (404, routes.JSON, b"{}")

    class Gestionnaire(BaseHTTPRequestHandler):
        timeout = serveur.DELAI_SOCKET

        def log_message(self, format, *args):  # noqa: A002
            pass

        def _debut(self):
            """Debut de do_GET et de do_POST : (chemin, parametres) ; None si la requete est deja traitee."""
            if routes.muet(etat):
                self.close_connection = True      # module qui redemarre : aucune reponse, le client voit la connexion coupee
                return None
            if not acces.controle(self):
                return None
            chemin, _, requete = self.path.partition("?")
            etat["requetes"].append((self.command, self.path))
            del etat["requetes"][:-MEMOIRE_REQUETES]      # un module laisse allume des jours ne grossit pas sans fin
            return chemin, dict(parse_qsl(requete))

        def _envoie(self, statut, type_contenu, corps, location=None):
            try:
                self.send_response(statut)
                if location:
                    self.send_header("Location", location)
                self.send_header("Content-Type", type_contenu)
                self.send_header("Access-Control-Allow-Origin", "*")      # comme WLED : les pages d'un autre port le lisent
                self.send_header("Content-Length", str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)
            except OSError:                       # client parti avant la fin de la reponse : rien a rendre
                self.close_connection = True

        def do_GET(self):
            debut = self._debut()
            if debut is None:
                return
            chemin, requete = debut
            if chemin == "/":                     # la page ouverte par annonce() : le module n'en a pas, on montre son info
                self._envoie(302, routes.JSON, b"", "/json/info")
                return
            route = routes_json.get(chemin)
            reponse = routes.reponse_json(route()) if route else routes.reponse_get(etat, chemin, requete)
            self._envoie(*(reponse or introuvable))

        def do_POST(self):
            debut = self._debut()
            if debut is None:
                return
            longueur = serveur.longueur_corps(self.headers, TAILLE_MAX)
            if not 0 <= longueur <= TAILLE_MAX:
                self.close_connection = True
                self._envoie(400 if longueur < 0 else 413, routes.JSON, b"{}")
                return
            refus = routes.refus_poste(etat, debut[0])
            if refus:
                self._envoie(*refus)
                serveur.jette(self.rfile, longueur)
                return
            try:
                corps = self.rfile.read(longueur)
            except OSError:
                corps = b""
            if len(corps) < longueur:             # envoi coupe : le firmware n'applique rien, il ne repond a personne
                self.close_connection = True
                return
            self._envoie(*(routes.reponse_poste(etat, debut[0], corps, self.headers.get("Content-Type", "")) or introuvable))

    return Gestionnaire


def _secondes(texte):
    try:
        valeur = float(texte)
    except ValueError:
        raise argparse.ArgumentTypeError(f"nombre de secondes invalide : {texte!r}") from None
    if not 0 <= valeur <= 3600:               # nan et inf sont refuses par la comparaison
        raise argparse.ArgumentTypeError(f"secondes hors de 0 a 3600 : {texte}")
    return valeur


def _env(texte):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", texte):            # meme regle que l'env de modules.json
        raise argparse.ArgumentTypeError(f"env invalide (lettres, chiffres, _ et - seulement) : {texte!r}")
    return texte


def principal(argv=None):
    opt = argparse.ArgumentParser(description="Faux module WLED : imite un controleur (API JSON, PIN, OTA, sauvegarde), sans carte.")
    opt.add_argument("--http", type=serveur.port_valide, default=PORT_DEFAUT, help=f"port du serveur (defaut {PORT_DEFAUT})")
    opt.add_argument("--nom", default="Faux WLED", help="nom du module (defaut « Faux WLED »)")
    opt.add_argument("--mac", default="0a0b0c0d0e0f", help="adresse MAC sans separateurs (defaut 0a0b0c0d0e0f)")
    opt.add_argument("--temps-reel", action="store_true", help="se dire en reception temps reel (live vrai, mode DDP)")
    opt.add_argument("--noeud", action="append", default=[], metavar="IP",
                     help="voisin annonce par /json/nodes (repetable, valeur reprise telle quelle)")
    opt.add_argument("--release", default=routes.RELEASE_DEFAUT, help=f"release du firmware en place (defaut {routes.RELEASE_DEFAUT})")
    opt.add_argument("--pin", default="", help="PIN des reglages (defaut : aucun)")
    opt.add_argument("--ota-lock", action="store_true", help="mises a jour OTA verrouillees (reglages de securite)")
    opt.add_argument("--coupure", type=_secondes, default=routes.COUPURE_DEFAUT, metavar="S",
                     help=f"secondes de mutisme apres un redemarrage (defaut {routes.COUPURE_DEFAUT:g})")
    opt.add_argument("--env", type=_env, default=None, help="env auquel rattacher ce module dans l'annuaire et l'outil de build")
    acces_web.ajoute_options(opt)
    args = opt.parse_args(argv)
    etat = {"nom": args.nom, "mac": args.mac, "temps_reel": args.temps_reel, "noeuds": args.noeud, "release": args.release,
            "pin": args.pin, "ota_lock": args.ota_lock, "coupure": args.coupure}
    acces = acces_web.Acces(args.http, args.local, "faux module WLED")    # = nom_acces du registre (fiche de presence)
    if args.env:
        acces.presence_en_plus = {"env": args.env}
    try:
        srv = serveur.cree(acces.hote, args.http, fabrique_gestionnaire(etat, acces))
    except OSError as erreur:
        print(f"ERREUR : port {args.http} indisponible ({erreur}). L'outil tourne peut-etre deja.")
        return 1
    acces.annonce(not args.sans_navigateur)
    print("Ctrl+C pour arreter.", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        acces.efface_presence()
    return 0


if __name__ == "__main__":
    sys.exit(principal())
