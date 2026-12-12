"""Aides des bancs du serveur de l'outil build (test_build_web*.py) : serveur reel dans un fil, client HTTP, lecture du flux SSE.

Pas de test_ en tete du nom : test_tout ne lance pas ce fichier. Importe aide_serie, qui pose OUTILS_WLED_DOSSIER sur un dossier
temporaire avant tout autre module du paquet : a importer en premier. Aucun vrai pio, aucun vrai module, aucun port COM, aucune
detection reseau (la detection est factice).
"""
import hashlib
import http.client
import json
import sys
import threading
import time

from outils_wled.tests import aide_serie as aide      # d'abord : pose OUTILS_WLED_DOSSIER
from outils_wled.tests.aide_serie import attend
from outils_wled.commun import acces_web, detection, serveur
from outils_wled.outils.build import build_web

ENT = {"X-Build": "1"}
FICHE = {"nom": "Cuisine", "env": "wled-a", "mdns": "", "ip": "192.0.2.10", "mac": "", "projet": ""}
VU = {"name": "WLED-Essai", "mac": "0a0b0c0d0e0f", "ver": "0.16.0", "hote": "192.0.2.10"}      # un module vu par la detection
PORTS = [{"port": "COM7", "description": "Port d'essai"}, {"port": "COM9", "description": "Autre port d'essai"}]
PIN = "x7Q9"            # des lettres : jamais confondu avec un chiffre d'un message, d'un nom ou d'une date


class FauxDetecte:
    """detecte(liste) factice : compte ses appels et fusionne la liste avec les modules `vus` (vraie fusion)."""

    def __init__(self, vus=(VU,), pause=0.0, erreur=None):
        self.appels, self.vus, self.pause, self.erreur, self.en_plus = 0, list(vus), pause, erreur, []

    def __call__(self, liste, hotes_en_plus=(), **_):
        self.appels += 1
        self.en_plus.append(tuple(hotes_en_plus))
        time.sleep(self.pause)
        if self.erreur:
            raise self.erreur
        return detection.fusionne(liste, self.vus)


def empreinte(chemin):
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


def fuites(banc, secret, *textes):
    """Ou le secret apparait : les textes donnes et les fichiers des dossiers de donnees, de sauvegardes et du depot."""
    trouve = [f"texte {i}" for i, texte in enumerate(textes) if secret in texte]
    for dossier in (banc.donnees, banc.sauvegardes, banc.depot):
        trouve += [str(f.relative_to(banc.tmp)) for f in dossier.rglob("*") if f.is_file() and secret.encode() in f.read_bytes()]
    return trouve


def evenements(texte):
    """Evenements (dict) d'un texte de flux SSE ; les lignes `id:` et les commentaires sont ignores."""
    return [json.loads(ligne[6:]) for ligne in texte.splitlines() if ligne.startswith("data: ")]


def fini(texte):
    return any(e["type"] == "fin" for e in evenements(texte))


class Site:
    """Outil sur 127.0.0.1:0 (local) ou 0.0.0.0 (jeton exige hors de ce PC) dans un fil, devant la serie de `banc` et sa detection
    factice. `fiches` : modules.json du depot d'essai. Les erreurs qui sortent d'un gestionnaire sont gardees dans `erreurs`."""

    def __init__(self, banc, serie=None, detecte=None, fiches=(FICHE,), local=True, faux=()):
        (banc.depot / "outils_wled").mkdir(exist_ok=True)
        (banc.depot / "outils_wled" / "modules.json").write_text(json.dumps(list(fiches)), encoding="utf-8")
        self.banc, self.serie, self.erreurs = banc, serie or banc.serie(), []
        self.detecte = detecte if detecte is not None else FauxDetecte()
        self.acces = acces_web.Acces(0, local, "Build et téléversement WLED")
        gestionnaire = build_web.fabrique_gestionnaire(self.serie, self.acces, banc.depot, banc.donnees, detecte=self.detecte,
                                                       ports=lambda: PORTS, faux=lambda: list(faux))
        self.srv = serveur.cree("127.0.0.1" if local else "0.0.0.0", 0, gestionnaire)
        self.srv.handle_error = lambda *_: self.erreurs.append(sys.exc_info()[1])
        self.actifs, self._verrou, traite = 0, threading.Lock(), self.srv.finish_request      # requetes en cours de ce serveur (un flux en compte une)

        def suivi(requete, adresse):
            with self._verrou:
                self.actifs += 1
            try:
                traite(requete, adresse)
            finally:
                with self._verrou:
                    self.actifs -= 1
        self.srv.finish_request = suivi
        self.port = self.srv.server_address[1]
        self.acces.port, self.acces.cookie = self.port, f"jeton_{self.port}"       # l'origine admise est celle du vrai port
        self.cenv = banc.depot / "platformio_wled_cenv.ini"

    def __enter__(self):
        threading.Thread(target=self.srv.serve_forever, args=(0.05,), daemon=True).start()
        return self

    def __exit__(self, *_):
        self.serie.arrete(True)
        attend(lambda: not self.serie.en_cours(), 10.0)
        self.srv.shutdown()
        self.srv.server_close()

    def appel(self, methode, chemin, corps=None, entetes=None, hote="127.0.0.1"):
        """(statut, octets, type de contenu) ; `corps` : objet JSON ou octets bruts."""
        c = http.client.HTTPConnection(hote, self.port, timeout=30)
        donnees = corps if corps is None or isinstance(corps, bytes) else json.dumps(corps).encode("utf-8")
        try:
            c.request(methode, chemin, body=donnees, headers=dict(entetes or {}))
            r = c.getresponse()
            return r.status, r.read(), r.getheader("Content-Type", "")
        finally:
            c.close()

    def _decode(self, reponse):
        statut, brut, _ = reponse
        texte = brut.decode("utf-8")
        try:
            return statut, json.loads(texte)
        except ValueError:
            return statut, texte

    def get(self, chemin, **kw):
        return self._decode(self.appel("GET", chemin, **kw))

    def post(self, chemin, corps=None, entetes=ENT, **kw):
        return self._decode(self.appel("POST", chemin, corps if corps is not None else {}, entetes, **kw))

    def flux(self, chemin="/flux", entetes=None, jusqu_a=fini, limite_s=15.0):
        """(statut, texte) du flux SSE lu jusqu'a ce que jusqu_a(texte) soit vrai, ou jusqu'a la limite ; connexion fermee ensuite."""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=limite_s)
        texte = ""
        try:
            c.request("GET", chemin, headers=dict(entetes or {}))
            r = c.getresponse()
            while not jusqu_a(texte):
                ligne = r.readline()
                if not ligne:
                    break
                texte += ligne.decode("utf-8")
            return r.status, texte
        except OSError:
            return 0, texte
        finally:
            c.close()

    def lance(self, lignes, actions, limite_s=60.0, **kw):
        """POST /lancer puis attente de la fin de la serie ; (statut, reponse) du POST. `kw` : pins, forcer."""
        reponse = self.post("/lancer", {"lignes": lignes, "actions": actions, **kw})
        if reponse[0] == 200:
            self.banc.attend(self.serie, limite_s)
        return reponse
