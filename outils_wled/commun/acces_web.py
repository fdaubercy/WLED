"""Acces web des outils PC WLED : lien cliquable, ouverture du navigateur, acces depuis le reseau local.

Porte de l'annuaire des outils du fork Tasmota (meme comportement) ; utilise par l'annuaire WLED et par chaque outil
qu'il lance (configurateur, controle, build...). Donnees, variables et port propres a WLED : les deux annuaires
peuvent tourner en meme temps sur le meme poste sans partager de jeton.

Regle d'acces (decidee le 2026-10-17) :
  - depuis CE PC (127.0.0.1, ::1) : comme avant, sans jeton. La protection contre une page tierce
    ouverte dans le navigateur reste celle de chaque outil : en-tete X-... sur les POST et meme
    origine, comparee a 127.0.0.1 / localhost seulement (pas au Host : parade au DNS rebinding) ;
  - depuis un autre appareil du reseau : jeton obligatoire. Tire au lancement, il figure dans le
    lien « reseau » affiche par la console. Au premier passage le serveur le pose en cookie
    (HttpOnly, SameSite=Strict, un nom par port) et redirige vers l'URL sans jeton : la page, ses
    fetch et ses EventSource n'ont rien a transmettre ;
  - --local : ecoute sur 127.0.0.1 seulement (le comportement d'avant).
  - jeton COMMUN (2026-11-14) : un outil lance par l'annuaire recoit son jeton (variable OUTILS_WLED_JETON,
    16 caracteres au moins) et l'adopte : un seul lien depuis un autre appareil. Les cookies ignorent le port,
    donc le cookie d'un outil frere (jeton_<port>, meme valeur) ouvre aussi les autres : la barre « Annuaire »
    marche depuis un autre appareil. Un outil lance a la main garde son jeton propre (cookie frere refuse).
    Portee : ce jeton ouvre TOUS les outils de l'annuaire, donc le lancement et l'arret de processus et les routes
    d'ecriture (build, configuration des modules) : acceptable sur le reseau prive de la maison seulement.
    La variable est retiree de l'environnement des la lecture (pio, git, claude lances par un outil ne l'heritent pas).
    L'annuaire est l'EMETTEUR (partage = True) : il accepte le cookie d'un outil frere. Un outil qui survit a un
    redemarrage de l'annuaire garde son ancien jeton ET accepte le jeton courant, publie par l'annuaire dans
    jeton_commun.json (jeton + PID de l'annuaire, efface a sa sortie) tant que ce PID vit ; un outil lance a la main
    ne lit jamais ce fichier. Icones PNG : dessinees une fois par poste, puis lues dans %LOCALAPPDATA%/outils_wled/icones/.
    Barre (acces_barre.py) : lien « Annuaire », liste « En cours » (fiches de presence vivantes, route_occupe du registre)
    et signal « termine » quand un outil passe d'occupe a libre ; GET /_barre.json derriere le controle d'acces.

Application (2026-11-14) : habille(html) ajoute a chaque page le manifeste, les icones (SVG et PNG 192/512/maskable,
dessinees par acces_icone.py), theme-color, un script d'enregistrement du service worker /sw.js (page de repli
quand l'outil est arrete : acces_repli.py) et la barre « Annuaire ». Routes publiques (aucun secret) :
/manifest.webmanifest, /icone.svg, /icone-192.png, /icone-512.png, /icone-maskable.png, /sw.js.

Integration dans un outil :
    acces_web.ajoute_options(parser)                       # --local, --sans-navigateur
    acces = acces_web.Acces(args.http, args.local, "Controle WLED")
    srv = serveur.cree(acces.hote, args.http, Gestionnaire)   # outils_wled.commun.serveur : adresse exclusive, delai de socket
    acces.annonce(not args.sans_navigateur)                # liens + ouverture du navigateur
    # en tete de do_GET et do_POST :
    if not acces.controle(self): return
    # controle d'origine des POST :
    acces.origine_autorisee(self)

Fiche de presence (annuaire des outils, port PORT_ANNUAIRE) : annonce() depose presence/<port>.json dans le
dossier de donnees (%LOCALAPPDATA%/outils_wled, ou OUTILS_WLED_DOSSIER s'il est defini) avec
nom, port, pid, debut, jeton (None si --local), local, lance_par (variable OUTILS_WLED_LANCE_PAR,
posee par l'annuaire quand c'est lui qui lance l'outil). L'annuaire s'en sert pour savoir qui tourne,
avec quel PID et quel jeton. La fiche est ecrite de facon atomique et effacee a la sortie normale
(atexit) ; apres un arret brutal elle reste : l'annuaire verifie le PID avant de la croire.
"""

import atexit
import ctypes
import hmac
import html as _html
import json
import os
import re
import secrets
import socket
import threading
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

# Avant les imports internes : acces_barre et acces_repli lisent PORT_ANNUAIRE pendant cet import circulaire.
PORT_ANNUAIRE = 7810                     # seule source du port de l'annuaire WLED
VAR_JETON = "OUTILS_WLED_JETON"      # jeton commun, pose par l'annuaire aux outils qu'il lance

from outils_wled.commun import acces_barre, acces_icone, acces_repli  # noqa: E402

COULEUR = "#1f2937"
# Icones PNG (manifeste) : chemin -> (taille, maskable)
ICONES_PNG = {"/icone-192.png": (192, False), "/icone-512.png": (512, False), "/icone-maskable.png": (512, True)}
ICONE = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='12' "
         "fill='" + COULEUR + "'/><path d='M14 22h36M14 32h36M14 42h24' stroke='#fff' stroke-width='6' "
         "stroke-linecap='round'/></svg>")
PAGE_REFUSEE = ("<!doctype html><html lang=fr><meta charset=utf-8><title>Acces refuse</title>"
                "<body style='font-family:sans-serif;margin:2em'><h1>Acces refuse</h1>"
                "<p>Depuis un autre appareil, ouvrez le lien <b>« depuis le reseau »</b> affiche par la "
                "console de l'outil : il contient le jeton de cette session (un nouveau a chaque lancement).</p>")


def ajoute_options(parser):
    parser.add_argument("--local", action="store_true",
                        help="n'ecouter que sur 127.0.0.1 (pas d'acces depuis un autre appareil du reseau)")
    parser.add_argument("--sans-navigateur", action="store_true",
                        help="ne pas ouvrir la page dans le navigateur au lancement")


def ips_reseau():
    """IPv4 de ce PC sur le reseau local (hors 127.x et 169.254.x), celle de la route par defaut d'abord."""
    ips = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))     # UDP : aucun paquet emis, seule la route est choisie
            ips.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return [ip for ip in ips if not ip.startswith(("127.", "169.254.", "0."))]


def est_local(adresse):
    """Adresse cliente de ce PC (boucle locale IPv4, IPv6, ou IPv4 projetee en IPv6)."""
    ip = str(adresse[0] if isinstance(adresse, tuple) else adresse)
    if ip.startswith("::ffff:"):
        ip = ip[7:]
    return ip.startswith("127.") or ip == "::1"


def hote_autorise(handler, port):
    """Client de ce PC : Host doit nommer la boucle locale et notre port (parade au DNS rebinding). Autre appareil : True (jeton)."""
    if not est_local(handler.client_address):
        return True
    hote = (handler.headers.get("Host", "") or "").strip().lower()
    return hote in {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}


def dossier_donnees():
    """Dossier de donnees des outils : OUTILS_WLED_DOSSIER, sinon %LOCALAPPDATA%\\outils_wled."""
    force = os.environ.get("OUTILS_WLED_DOSSIER")
    if force:
        return Path(force)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "outils_wled"


def pid_vivant(pid):
    """True si le processus existe et n'est pas termine (Windows : OpenProcess + GetExitCodeProcess)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k32.OpenProcess(0x1000, 0, pid)                  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = ctypes.c_uint32()
        k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        return bool(k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259     # STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


def dossier_presence():
    """Dossier des fiches de presence (cree a la demande)."""
    dossier = dossier_donnees() / "presence"
    dossier.mkdir(parents=True, exist_ok=True)
    return dossier


class Acces:
    def __init__(self, port, local=False, nom="outil"):
        self.port = int(port)
        self.local = bool(local)
        self.nom = nom
        self.hote = "127.0.0.1" if self.local else "0.0.0.0"
        # pop : le jeton ne doit pas passer aux sous-processus de l'outil (pio, git, claude...), qui n'en ont pas l'usage
        commun = os.environ.pop(VAR_JETON, "")
        self.partage = bool(re.fullmatch(r"[A-Za-z0-9_-]{16,}", commun))   # jeton de l'annuaire, commun a ses outils
        self.jeton = commun if self.partage else secrets.token_urlsafe(18)
        self.cookie = f"jeton_{self.port}"      # les cookies ignorent le port : un nom par outil
        self.presence_en_plus = {}              # champs ajoutes a la fiche de presence (env d'un faux module)

    def lien_local(self, chemin="/"):
        return f"http://127.0.0.1:{self.port}{chemin}"

    def liens_reseau(self, chemin="/"):
        if self.local:
            return []
        return [f"http://{ip}:{self.port}{chemin}?jeton={self.jeton}" for ip in ips_reseau()]

    def annonce(self, ouvrir=True, chemin="/"):
        """Affiche les liens (Ctrl+clic dans le terminal VS Code) et ouvre la page sur ce PC."""
        print(f"{self.nom} -> {self.lien_local(chemin)}   (ce PC : Ctrl+clic sur le lien)", flush=True)
        reseau = self.liens_reseau(chemin)
        for lien in reseau:
            print(f"   depuis un autre appareil du reseau : {lien}", flush=True)
        if self.local:
            print("   (--local : pas d'acces depuis le reseau)", flush=True)
        elif not reseau:
            print("   (aucune adresse reseau trouvee : acces depuis ce PC seulement)", flush=True)
        self._ecrit_presence()
        if ouvrir:
            threading.Timer(0.6, webbrowser.open, (self.lien_local(chemin),)).start()

    def _fiche(self):
        return dossier_presence() / f"{self.port}.json"

    def _ecrit_presence(self):
        """Depose la fiche de presence (atomique : .tmp puis replace) ; n'empeche jamais l'outil de demarrer."""
        try:
            fiche = self._fiche()
            contenu = {**self.presence_en_plus, "nom": self.nom, "port": self.port, "pid": os.getpid(),
                       "debut": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                       "jeton": None if self.local else self.jeton, "local": self.local,
                       "lance_par": os.environ.get("OUTILS_WLED_LANCE_PAR", "")}     # presence_en_plus en tete : il n'ecrase aucune cle commune
            tmp = fiche.with_name(fiche.name + ".tmp")
            tmp.write_text(json.dumps(contenu, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, fiche)
            atexit.register(self.efface_presence)
        except OSError as e:
            print(f"   (fiche de presence non ecrite : {e})", flush=True)

    def efface_presence(self):
        """Supprime la fiche si elle porte notre PID ; silencieux sinon (autre processus, fiche absente)."""
        try:
            fiche = self._fiche()
            if json.loads(fiche.read_text(encoding="utf-8")).get("pid") == os.getpid():
                fiche.unlink()
        except (OSError, ValueError):
            pass

    def _jeton_valide(self, donne):
        if not isinstance(donne, str):
            return False
        brut = donne.encode("utf-8")
        if hmac.compare_digest(brut, self.jeton.encode("utf-8")):
            return True
        courant = self._jeton_commun_courant()           # outil survivant a un redemarrage de l'annuaire
        return bool(courant) and hmac.compare_digest(brut, courant.encode("utf-8"))

    def fichier_jeton_commun(self):
        return dossier_donnees() / "jeton_commun.json"

    def publie_jeton_commun(self):
        """Annuaire : depose son jeton courant (+ son PID) pour les outils qu'il a lances AVANT un redemarrage : ils
        gardent leur ancien jeton mais acceptent aussi celui-ci tant que ce PID vit. Efface a la sortie normale."""
        try:
            fichier = self.fichier_jeton_commun()
            fichier.parent.mkdir(parents=True, exist_ok=True)
            tmp = fichier.with_name(fichier.name + ".tmp")
            tmp.write_text(json.dumps({"jeton": self.jeton, "pid": os.getpid()}), encoding="utf-8")
            os.replace(tmp, fichier)
            atexit.register(self._efface_jeton_commun)
        except OSError as e:
            print(f"   (jeton commun non publie : {e})", flush=True)

    def _efface_jeton_commun(self):
        try:
            fichier = self.fichier_jeton_commun()
            if json.loads(fichier.read_text(encoding="utf-8")).get("pid") == os.getpid():
                fichier.unlink()
        except (OSError, ValueError):
            pass

    def _jeton_commun_courant(self):
        """Jeton publie par l'annuaire vivant, pour un outil lance par lui (partage) ; None sinon. Jamais le sien."""
        if not self.partage:
            return None
        try:
            donnees = json.loads(self.fichier_jeton_commun().read_text(encoding="utf-8"))
            jeton = donnees["jeton"]
            if re.fullmatch(r"[A-Za-z0-9_-]{16,}", jeton) and pid_vivant(donnees.get("pid")):
                return jeton
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def _jeton_cookie(self, handler):
        propre = None
        for morceau in (handler.headers.get("Cookie", "") or "").split(";"):
            nom, _, valeur = morceau.strip().partition("=")
            if nom == self.cookie:
                propre = valeur
            elif self.partage and nom.startswith("jeton_") and self._jeton_valide(valeur):
                return valeur          # cookie d'un outil frere (meme jeton) : les cookies ignorent le port
        return propre

    def autorise(self, handler):
        """Requete autorisee sans rien envoyer : ce PC, ou jeton valide (URL ou cookie)."""
        if est_local(handler.client_address):
            return True
        donne = dict(parse_qsl(urlsplit(handler.path).query, keep_blank_values=True)).get("jeton")
        return self._jeton_valide(donne) or self._jeton_valide(self._jeton_cookie(handler))

    def manifeste(self):
        return json.dumps({"name": self.nom, "short_name": self.nom, "start_url": "/", "display": "standalone",
                           "theme_color": COULEUR, "background_color": COULEUR,
                           "icons": [{"src": "/icone.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"},
                                     {"src": "/icone-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                                     {"src": "/icone-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                                     {"src": "/icone-maskable.png", "sizes": "512x512", "type": "image/png",
                                      "purpose": "maskable"}]}, ensure_ascii=False)

    def habille(self, html):
        """Ajoute a une page HTML le manifeste, l'icone, theme-color et la barre de retour a l'annuaire."""
        if "id='barre-outils'" in html or "</head>" not in html:
            return html
        tete = ("<link rel='manifest' href='/manifest.webmanifest'><link rel='icon' href='/icone.svg'>"
                "<link rel='apple-touch-icon' href='/icone-192.png'>"
                f"<meta name='theme-color' content='{COULEUR}'>" + acces_repli.ENREGISTREMENT)
        html = html.replace("</head>", tete + "</head>", 1)
        return re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + acces_barre.html(_html.escape(self.nom), self.partage), html, count=1,
                      flags=re.I)

    def _statique(self, handler):
        """Manifeste, icones et service worker de repli : publics (le navigateur les demande sans cookie), rien de secret. True si servi."""
        chemin = urlsplit(handler.path).path
        if handler.command != "GET" or chemin not in ("/manifest.webmanifest", "/icone.svg", "/sw.js", *ICONES_PNG):
            return False
        if chemin in ICONES_PNG:
            corps, genre = acces_icone.png(*ICONES_PNG[chemin]), "image/png"
        elif chemin == "/sw.js":
            corps, genre = acces_repli.service_worker(self.nom), "text/javascript; charset=utf-8"
        elif chemin.endswith("webmanifest"):
            corps, genre = self.manifeste(), "application/manifest+json"
        else:
            corps, genre = ICONE, "image/svg+xml"
        corps = corps if isinstance(corps, bytes) else corps.encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", genre)
        handler.send_header("Cache-Control", "no-cache")
        handler.send_header("Content-Length", str(len(corps)))
        handler.end_headers()
        handler.wfile.write(corps)
        return True

    def controle(self, handler):
        """En tete de do_GET / do_POST. True : continuer. False : reponse deja envoyee (403, redirection, route de la
        barre /_barre.json)."""
        if self._statique(handler):
            return False
        if not self._controle_acces(handler):
            return False
        if handler.command == "GET" and urlsplit(handler.path).path == "/_barre.json":
            corps = acces_barre.barre_json().encode("utf-8")
            handler.send_response(200)
            handler.send_header("Content-Type", "application/json; charset=utf-8")
            handler.send_header("Cache-Control", "no-store")
            handler.send_header("Content-Length", str(len(corps)))
            handler.end_headers()
            handler.wfile.write(corps)
            return False
        return True

    def _controle_acces(self, handler):
        if est_local(handler.client_address):
            return True
        url = urlsplit(handler.path)
        params = parse_qsl(url.query, keep_blank_values=True)
        donne = dict(params).get("jeton")
        if self._jeton_valide(donne) and handler.command == "GET":
            # Jeton pose en cookie, puis retire de l'adresse (historique, copie du lien, en-tete Referer).
            reste = urlencode([(k, v) for k, v in params if k != "jeton"])
            handler.send_response(303)
            handler.send_header("Location", url.path + ("?" + reste if reste else ""))
            handler.send_header("Set-Cookie", f"{self.cookie}={self.jeton}; HttpOnly; SameSite=Strict; Path=/")
            handler.send_header("Content-Length", "0")
            handler.end_headers()
            return False
        if self._jeton_valide(donne) or self._jeton_valide(self._jeton_cookie(handler)):
            return True
        # Corps de la requete non lu : en HTTP/1.1 la connexion ne doit pas resservir (sinon ce corps
        # serait lu comme la requete suivante).
        handler.close_connection = True
        corps = PAGE_REFUSEE.encode("utf-8")
        handler.send_response(403)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(corps)))
        handler.end_headers()
        handler.wfile.write(corps)
        return False

    def origines(self, handler):
        """Origines admises pour un POST. Ce PC : 127.0.0.1 / localhost seulement (pas le Host, que le
        DNS rebinding controle). Autre appareil (jeton deja verifie) : en plus, l'hote qu'il a vise."""
        admises = {f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}"}
        if not est_local(handler.client_address):
            hote = handler.headers.get("Host", "")
            if hote:
                admises.add(f"http://{hote}")
        return admises

    def origine_autorisee(self, handler):
        origine = handler.headers.get("Origin", "")
        return not origine or origine in self.origines(handler)
