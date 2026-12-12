"""Banc de outils_wled.commun.serveur (serveur HTTP commun des outils : adresse exclusive, delai de socket, port valide).

Lancement depuis la racine du depot : python -m outils_wled.tests.test_serveur_commun ; code de sortie 0 = vert.
Serveurs sur 127.0.0.1, port 0 puis le port obtenu, fermes a la fin ; aucun reseau reel.
"""
import argparse
import io
import sys
from email.message import Message
from http.server import BaseHTTPRequestHandler

from outils_wled.commun import serveur

ECHECS = []


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def refuse(texte):
    """Libelle de ce que port_valide fait du texte : le port, ou le type d'exception levee."""
    try:
        return serveur.port_valide(texte)
    except argparse.ArgumentTypeError:
        return "ArgumentTypeError"
    except Exception as e:      # le type d'argparse est la seule sortie permise : tout autre type est un echec
        return type(e).__name__


def main():
    print("== adresse exclusive ==")
    premier = serveur.cree("127.0.0.1", 0, BaseHTTPRequestHandler)
    try:
        port = premier.server_address[1]
        verifie((premier.daemon_threads, premier.allow_reuse_address), (True, False), "daemon_threads, pas de reuse d'adresse")
        try:
            second = serveur.cree("127.0.0.1", port, BaseHTTPRequestHandler)
        except OSError:
            second = None
        verifie(second, None, "deux cree() sur le meme port : le second leve OSError")
        if second:
            second.server_close()
    finally:
        premier.server_close()
    verifie(serveur.DELAI_SOCKET, 30, "DELAI_SOCKET = 30 s")

    print("== port_valide ==")
    verifie(serveur.port_valide("7813"), 7813, "7813 -> 7813")
    verifie((serveur.port_valide("1024"), serveur.port_valide("65535")), (1024, 65535), "bornes 1024 et 65535 permises")
    for texte in ("80", "1023", "70000", "65536", "0", "-1", "abc", "", "78.13"):
        verifie(refuse(texte), "ArgumentTypeError", f"port_valide({texte!r}) -> ArgumentTypeError")
    analyseur = argparse.ArgumentParser()
    analyseur.add_argument("--http", type=serveur.port_valide, default=7813)
    verifie(analyseur.parse_args(["--http", "7820"]).http, 7820, "argparse : type=port_valide")

    print("== longueur_corps ==")
    PLAFOND = 65536
    longueur = lambda valeur: serveur.longueur_corps({} if valeur is None else {"Content-Length": valeur}, PLAFOND)      # noqa: E731
    verifie(longueur(None), 0, "Content-Length absent -> 0")
    verifie([longueur(v) for v in ("0", "12", "65536")], [0, 12, 65536], "chiffres ASCII : l'entier, jusqu'au plafond compris")
    verifie([longueur(v) > PLAFOND for v in ("65537", "99999999999999999999", "9" * 5000)], [True, True, True],
            "au-dela du plafond : rendu plus grand que le plafond (le 413), sans exception meme sur 5000 chiffres")
    verifie(longueur("0" * 30 + "7"), 7, "zeros de tete : la valeur")
    for texte in ("-5", "-0", "abc", "", "1_0", " 5", "5 ", "+5", "5.0", "1e3", "0x10", "\u0663", "5\n"):
        verifie(longueur(texte), -1, f"Content-Length {texte!r} -> -1 (illisible ou negatif)")
    en_tetes = Message()
    en_tetes["content-length"] = "42"
    verifie(serveur.longueur_corps(en_tetes, PLAFOND), 42, "en-tetes d'un gestionnaire (Message) : nom insensible a la casse")
    verifie(serveur.longueur_corps(Message(), PLAFOND), 0, "en-tetes d'un gestionnaire sans Content-Length -> 0")

    print("== jette ==")

    class Panne:
        def read(self, n):
            raise OSError("delai de la socket")

    flux = io.BytesIO(b"x" * 100000 + b"suite")
    serveur.jette(flux, 100000)
    verifie(flux.read(), b"suite", "jette(n) lit n octets exactement, le reste est intact (plusieurs morceaux)")
    flux = io.BytesIO(b"abc")
    serveur.jette(flux, 0)
    serveur.jette(flux, -4)
    verifie(flux.read(), b"abc", "jette(0) et jette(negatif) ne lisent rien")
    flux = io.BytesIO(b"abc")
    serveur.jette(flux, 1000)
    verifie(flux.read(), b"", "flux plus court que demande : jette s'arrete a la fin sans boucler")
    try:
        serveur.jette(Panne(), 10)
        sortie = "avalee"
    except OSError as erreur:
        sortie = f"OSError levee : {erreur}"
    verifie(sortie, "avalee", "OSError a la lecture (client muet) : avalee")

    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(main())
