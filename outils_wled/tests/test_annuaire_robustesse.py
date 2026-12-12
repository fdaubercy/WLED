"""Banc de robustesse du serveur de l'annuaire WLED : modules.json inaccessible, Content-Length invalide, POST vers un
chemin inconnu, faux module de ce PC dans le bloc Modules, fiches de presence invalides (port infini, PID mort, dossier
impossible a creer).

Lancement depuis la racine du depot : python -m outils_wled.tests.test_annuaire_robustesse ; code de sortie 0 = vert.
Reprend le banc de test_annuaire_serveur (son import pose OUTILS_WLED_DOSSIER sur un dossier temporaire, efface a la fin).
"""
import functools
import os
import shutil
import socket
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from outils_wled.tests.test_annuaire_serveur import (AJOUT, DOSSIER, ECHECS, Banc, FauxDetecte, appel, ecrit_fiche,
                                                     pid_mort, port_libre, verifie, vide_presence)
from outils_wled.commun import acces_web, detection
from outils_wled.outils.faux_module import faux_module


def section_modules_inaccessible():
    """Un repertoire a la place de modules.json : lire ses octets leve PermissionError (comme un verrou d'editeur)."""
    print("== modules.json inaccessible ==")
    repertoire = Path(tempfile.mkdtemp(prefix="modules_rep_", dir=DOSSIER))
    banc = Banc(detecte=FauxDetecte(), fichier_modules=repertoire)
    try:
        s, j = banc.get("/modules")
        verifie((s, bool((j or {}).get("erreur")), [m["nom"] for m in (j or {}).get("modules", [])]),
                (200, True, ["WLED-Faux"]), "GET /modules : 200, erreur renseignee, modules detectes presents")
        s, j = banc.post("/modules/apercu", {"ajout": AJOUT})
        verifie((s, "erreur" in (j or {})), (500, True), "POST /modules/apercu : 500 avec erreur, pas de coupure")
        s, j = banc.post("/modules/ecrit", {"ajout": AJOUT, "empreinte": ""})
        verifie((s, "erreur" in (j or {})), (500, True), "POST /modules/ecrit : 500 avec erreur, pas de coupure")
        verifie((repertoire.is_dir(), list(repertoire.iterdir())), (True, []), "repertoire intact, aucun .tmp")
        verifie(banc.get("/registre")[0], 200, "TEMOIN le serveur repond toujours")
    finally:
        banc.ferme()


def echange(port, donnees):
    """(octets recus, ferme) : ferme est False si le serveur garde la connexion plus de 3 s apres le dernier octet."""
    with socket.create_connection(("127.0.0.1", port), timeout=3) as s:
        s.sendall(donnees)
        recu = b""
        try:
            while True:
                morceau = s.recv(4096)
                if not morceau:
                    return recu, True
                recu += morceau
        except socket.timeout:
            return recu, False


def brut(port, chemin, longueur, corps=b"{}"):
    """Code de statut d'un POST ecrit a la main ; longueur : ligne Content-Length (None = absente)."""
    lignes = [f"POST {chemin} HTTP/1.1", f"Host: 127.0.0.1:{port}", "X-Annuaire: 1", "Connection: close"]
    lignes += [] if longueur is None else [f"Content-Length: {longueur}"]
    recu, ferme = echange(port, ("\r\n".join(lignes) + "\r\n\r\n").encode("ascii") + corps)
    if not ferme:
        return "sans reponse en 3 s"
    return recu.split(b" ", 2)[1].decode("ascii") if recu.startswith(b"HTTP/") else repr(recu[:40])


def section_post_inconnu():
    """POST vers un chemin inconnu, connexion gardee ouverte : son corps (ici une requete) ne doit pas etre servi."""
    print("== POST vers un chemin inconnu ==")
    banc = Banc(detecte=FauxDetecte(), fichier_modules=Path(DOSSIER) / "absent.json")
    try:
        cachee = f"GET /registre HTTP/1.1\r\nHost: 127.0.0.1:{banc.port}\r\n\r\n".encode("ascii")
        entete = (f"POST /inconnu HTTP/1.1\r\nHost: 127.0.0.1:{banc.port}\r\nX-Annuaire: 1\r\n"
                  f"Content-Length: {len(cachee)}\r\n\r\n").encode("ascii")
        recu, ferme = echange(banc.port, entete + cachee)
        verifie(recu.startswith(b"HTTP/1.1 404"), True, "POST /inconnu -> 404")
        verifie((ferme, recu.count(b"HTTP/1.1 ")), (True, 1),
                "POST /inconnu : connexion fermee, corps jamais lu comme une requete")
    finally:
        banc.ferme()


def section_content_length():
    print("== Content-Length ==")
    banc = Banc(detecte=FauxDetecte(), fichier_modules=Path(DOSSIER) / "absent.json")
    try:
        for chemin in ("/modules/ecrit", "/modules/apercu", "/lance", "/arrete"):
            verifie(brut(banc.port, chemin, "-1"), "400", f"{chemin}, Content-Length -1 -> 400 sans lire le corps")
        verifie(brut(banc.port, "/lance", "abc"), "400", "Content-Length non entier -> 400")
        for libelle, longueur in (("signe (+2)", "+2"), ("avec un souligne (0_2)", "0_2")):
            verifie(brut(banc.port, "/lance", longueur), "400", f"Content-Length {libelle} -> 400 (chiffres ASCII seulement, serveur.longueur_corps)")
        verifie(brut(banc.port, "/lance", None, b""), "400", "Content-Length absent -> 400")
        verifie(brut(banc.port, "/modules/ecrit", str(64 * 1024 + 1), b""), "413", "Content-Length > 64 Ko -> 413, corps non attendu")
        verifie(brut(banc.port, "/lance", "2"), "404", "TEMOIN Content-Length juste : corps lu, id inconnu -> 404")
        verifie(appel(banc.port, "POST", "/lance", {"id": "zzz"}, {"X-Annuaire": "1"})[0], 404, "TEMOIN client HTTP normal -> 404")
    finally:
        banc.ferme()


def section_faux_module():
    """Le faux module de ce PC (fiche de presence, 127.0.0.1:<port>) sort dans /modules, meme avant la fin du cache."""
    print("== faux module dans /modules ==")
    etat = {"nom": "Faux WLED", "mac": "0a0b0c0d0e0f", "temps_reel": False, "noeuds": []}
    faux = ThreadingHTTPServer(("127.0.0.1", 0), faux_module.fabrique_gestionnaire(etat, acces_web.Acces(0, True, "banc")))
    threading.Thread(target=faux.serve_forever, daemon=True).start()
    port = faux.server_address[1]
    # vraie detection sans mDNS : aucun paquet sur le reseau reel
    detecte = functools.partial(detection.detecte, delai=0.1, cherche=lambda d: [])
    banc = Banc(detecte=detecte, fichier_modules=Path(DOSSIER) / "absent.json")
    garde = detection.DELAI_INFO
    detection.DELAI_INFO = 5          # poste charge : la reponse du faux module ne doit pas etre ecartee a l'echeance du tour
    try:
        s, j = banc.get("/modules")
        verifie((s, j["modules"]), (200, []), "TEMOIN sans fiche du faux module : aucun module")
        ecrit_fiche(port, os.getpid())           # apres Banc() : son vide_presence() l'effacerait
        s, j = banc.get("/modules")
        verifie([(m["nom"], m["connu"], m["en_ligne"], m["hote"]) for m in j["modules"]],
                [("Faux WLED", False, True, f"127.0.0.1:{port}")],
                "fiche du faux module : inconnu, en ligne, 127.0.0.1:<port>, sans attendre la fin du cache")
    finally:
        detection.DELAI_INFO = garde
        banc.ferme()
        faux.shutdown()
        faux.server_close()
        vide_presence()


def section_fiche_port_infini():
    """Fiche {"port": Infinity} (JSON l'accepte) : int() leve OverflowError ; /modules repond, sans hote en plus."""
    print("== fiche de presence au port infini ==")
    detecte = FauxDetecte()
    banc = Banc(detecte=detecte, fichier_modules=Path(DOSSIER) / "absent.json")
    try:
        ecrit_fiche(float("inf"), os.getpid())               # apres Banc() : son vide_presence() l'effacerait
        s, j = banc.get("/modules")
        verifie((s, [m["nom"] for m in (j or {}).get("modules", [])], detecte.hotes), (200, ["WLED-Faux"], [()]),
                "GET /modules : 200, modules detectes, aucun hote en plus")
        port = port_libre()
        ecrit_fiche(port, os.getpid())
        banc.get("/modules")
        verifie(detecte.hotes[-1], (f"127.0.0.1:{port}",), "TEMOIN fiche valide : son hote est ajoute")
    finally:
        banc.ferme()
        vide_presence()


def section_fiche_pid_mort():
    print("== fiche de presence au PID mort ==")
    detecte = FauxDetecte()
    banc = Banc(detecte=detecte, fichier_modules=Path(DOSSIER) / "absent.json")
    try:
        port = port_libre()
        ecrit_fiche(port, pid_mort())
        s, _ = banc.get("/modules")
        verifie((s, detecte.hotes, (acces_web.dossier_presence() / f"{port}.json").exists()), (200, [()], False),
                "PID mort : aucun hote en plus, fiche supprimee")
    finally:
        banc.ferme()
        vide_presence()


def section_faux_modules_rattaches():
    """Deux faux modules lances (deux fiches) : les deux sont interroges ; celui lance avec --env est rattache a cet env."""
    print("== faux modules rattaches a un env ==")
    hotes = []

    def detecte(liste, delai=2.0, hotes_en_plus=()):
        hotes.append(tuple(sorted(hotes_en_plus)))
        return detection.fusionne(liste, [{"name": f"Faux {h}", "mac": f"0a0b0c0d{h[-4:].zfill(4)}", "ver": "0", "hote": h}
                                          for h in hotes_en_plus])
    banc = Banc(detecte=detecte, fichier_modules=Path(DOSSIER) / "absent.json")
    try:
        p1, p2 = port_libre(), port_libre()
        ecrit_fiche(p1, os.getpid(), env="wled-s3-N16R8")
        ecrit_fiche(p2, os.getpid())
        s, j = banc.get("/modules")
        verifie(hotes[-1], tuple(sorted((f"127.0.0.1:{p1}", f"127.0.0.1:{p2}"))), "deux faux modules lances : les deux sont interroges")
        vu = sorted((m["hote"], m["env"]) for m in (j or {}).get("modules", []))
        verifie((s, vu), (200, sorted([(f"127.0.0.1:{p1}", "wled-s3-N16R8"), (f"127.0.0.1:{p2}", "")])),
                "GET /modules : le faux module lance avec --env porte cet env, l'autre aucun")
    finally:
        banc.ferme()
        vide_presence()


def section_dossier_presence_impossible():
    """Un fichier a la place du dossier presence : mkdir leve FileExistsError (OSError) dans lit_fiches (/modules, /etat)."""
    print("== dossier de presence impossible a creer ==")
    detecte = FauxDetecte()
    banc = Banc(detecte=detecte, fichier_modules=Path(DOSSIER) / "absent.json")
    presence = acces_web.dossier_presence()
    try:
        shutil.rmtree(presence)
        presence.write_text("pas un dossier", encoding="utf-8")
        s, j = banc.get("/modules")
        verifie((s, [m["nom"] for m in (j or {}).get("modules", [])], detecte.hotes), (200, ["WLED-Faux"], [()]),
                "GET /modules : 200, modules detectes, aucun hote en plus")
        s, j = banc.get("/etat")            # etat_outils lit aussi les fiches (POST /arrete passe par la meme lecture)
        verifie((s, [(o["id"], o["etat"]) for o in (j or {}).get("outils", [])]), (200, [("faux_module", "arrete"), ("build", "arrete")]),
                "GET /etat : 200, outils a l'etat arrete")
        verifie(banc.get("/registre")[0], 200, "TEMOIN le serveur repond toujours")
    finally:
        if presence.is_file():
            presence.unlink()
        presence.mkdir(exist_ok=True)
        banc.ferme()


def principal():
    try:
        for section in (section_modules_inaccessible, section_content_length, section_post_inconnu,
                        section_faux_module, section_fiche_port_infini, section_fiche_pid_mort,
                        section_faux_modules_rattaches, section_dossier_presence_impossible):
            try:
                section()
            except Exception as e:          # une section cassee ne doit pas empecher le nettoyage
                verifie(repr(e), "", f"{section.__name__} : exception")
            print()
    finally:
        shutil.rmtree(DOSSIER, ignore_errors=True)
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(principal())
