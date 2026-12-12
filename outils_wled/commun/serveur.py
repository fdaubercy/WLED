"""Serveur HTTP commun des outils PC WLED (annuaire, faux module, build) : adresse exclusive, delai de socket, port valide.

    srv = serveur.cree(acces.hote, args.http, Gestionnaire)     # OSError si le port est deja pris
    options.add_argument("--http", type=serveur.port_valide)    # 1024 a 65535
    class Gestionnaire(BaseHTTPRequestHandler): timeout = serveur.DELAI_SOCKET
    n = serveur.longueur_corps(self.headers, 64 * 1024)         # POST : 0 si absent, -1 si illisible (400), > plafond (413)
    serveur.jette(self.rfile, n)                                # corps refuse : le vider apres la reponse, sans quoi la fermeture envoie un RST
"""
import argparse
import re
import socket
from http.server import ThreadingHTTPServer

DELAI_SOCKET = 30     # s : un client qui n'envoie plus rien est lache (attribut `timeout` des gestionnaires)
PORT_MIN, PORT_MAX = 1024, 65535


class _Serveur(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def server_bind(self):
        # Windows : adresse exclusive. Sans elle, un autre programme lie a 127.0.0.1:port n'empeche pas ce bind sur
        # 0.0.0.0, et SO_REUSEADDR laisserait deux outils sur le meme port. Absente ailleurs : sans effet.
        exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if exclusive is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        super().server_bind()


def cree(hote, port, gestionnaire):
    """ThreadingHTTPServer lie a (hote, port) ; leve OSError si le port est pris (meme par un autre programme)."""
    return _Serveur((hote, port), gestionnaire)


def port_valide(texte):
    """Type argparse : port entre 1024 et 65535 (les ports bas sont reserves au systeme)."""
    try:
        port = int(texte)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError(f"port invalide : {texte!r}") from None
    if not PORT_MIN <= port <= PORT_MAX:
        raise argparse.ArgumentTypeError(f"port hors de {PORT_MIN} a {PORT_MAX} : {port}")
    return port


def longueur_corps(en_tetes, plafond):
    """Content-Length des `en_tetes` (celles d'un gestionnaire) : l'entier >= 0 (absent : 0), -1 si illisible ou negatif.

    Chiffres ASCII seulement : ni « 1_0 », ni « 5 » avec une espace, ni « 1e3 », ni un chiffre d'une autre ecriture. Une valeur
    au-dela de `plafond` est rendue telle quelle (plus de 18 chiffres : plafond + 1) : l'appelant compare pour son 413, sans que
    int() ait a lire des milliers de chiffres."""
    valeur = en_tetes.get("Content-Length")
    if valeur is None:
        return 0
    if not re.fullmatch(r"[0-9]+", valeur):
        return -1
    chiffres = valeur.lstrip("0") or "0"
    return int(chiffres) if len(chiffres) <= 18 else plafond + 1


def jette(rfile, restant):
    """Lit et jette `restant` octets du corps d'une requete refusee : fermer la connexion avec un corps non lu enverrait un RST qui
    efface la reponse chez le client. S'arrete au bout du flux ; un delai ou une coupure (OSError) est avale."""
    try:
        while restant > 0:
            morceau = rfile.read(min(restant, 65536))
            if not morceau:
                break
            restant -= len(morceau)
    except OSError:
        pass
