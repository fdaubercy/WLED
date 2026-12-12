"""Banc de outils_wled.commun.client_wled et outils_wled.commun.detection (client HTTP WLED, fusion liste + detection).

Lancement depuis la racine du depot : python -m outils_wled.tests.test_detection
Les modules sont de vrais faux modules (outils_wled.outils.faux_module) sur 127.0.0.1, port 0, arretes a la fin ;
mDNS est remplace par une fonction `cherche` factice : aucun reseau reel. Code de sortie 0 = vert.
"""
import os
import shutil
import socket
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread

DOSSIER_BANC = tempfile.mkdtemp(prefix="banc_detection_")      # pose AVANT l'import : le vrai poste n'est jamais touche
os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER_BANC

from outils_wled.commun import acces_web, client_wled, detection  # noqa: E402
from outils_wled.outils.faux_module import faux_module  # noqa: E402

ECHECS = []


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def m(nom, env="", mac="", ip="", projet=""):
    return {"nom": nom, "env": env, "mdns": "", "ip": ip, "mac": mac, "projet": projet}


def vu(mac, hote, nom="WLED", live=False, lm="", ver="0.15.0"):
    return {"ver": ver, "name": nom, "mac": mac, "live": live, "lm": lm, "hote": hote}


def demarre(**etat):
    """Faux module sur 127.0.0.1:0 dans un thread ; rend (serveur, "127.0.0.1:port")."""
    complet = {"nom": "Faux WLED", "mac": "0a0b0c0d0e0f", "temps_reel": False, "noeuds": []}
    complet.update(etat)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), faux_module.fabrique_gestionnaire(complet, acces_web.Acces(0, True, "banc")))
    srv.daemon_threads = True
    Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"127.0.0.1:{srv.server_address[1]}"


def demarre_scripte(statut=200, type_="text/html", corps=b"<html>pas du JSON</html>", attente=None):
    """Petit serveur qui rend toujours (statut, type_, corps), ou qui attend l'evenement `attente` sans rien repondre."""
    class Gestionnaire(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            pass

        def do_GET(self):
            if attente is not None:
                attente.wait(10)
                self.close_connection = True
                return
            self.send_response(statut)
            self.send_header("Content-Type", type_)
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Gestionnaire)
    srv.daemon_threads = True
    Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"127.0.0.1:{srv.server_address[1]}"


def arrete(*serveurs):
    for s in serveurs:
        s.shutdown()
        s.server_close()


def port_ferme():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    hote = f"127.0.0.1:{s.getsockname()[1]}"
    s.close()
    return hote


def test_fusion():
    liste = [m("Cuisine", mac="0a0b0c0d0e0f", ip="192.168.1.20"), m("Ambilight TV")]
    vus = [vu("0a0b0c0d0e0f", "192.168.1.21"), vu("aabbccddeeff", "192.168.1.30", nom="WLED-Salon", live=True, lm="DDP")]
    r = detection.fusionne(liste, vus)
    verifie([(e["nom"], e["en_ligne"], e["connu"]) for e in r],
            [("Cuisine", True, True), ("Ambilight TV", False, True), ("WLED-Salon", True, False)], "fusion par MAC")
    verifie((r[0]["ip_changee"], r[2]["temps_reel"]), (True, "DDP"), "IP changee et temps reel")
    verifie(sorted(r[0]), sorted(["nom", "env", "projet", "mac", "hote", "ip_liste", "en_ligne", "ver", "nom_module",
                                  "temps_reel", "connu", "ip_changee"]), "champs d'une entree fusionnee")
    verifie((r[0]["hote"], r[0]["ip_liste"], r[0]["ver"], r[0]["nom_module"], r[0]["temps_reel"]),
            ("192.168.1.21", "192.168.1.20", "0.15.0", "WLED", ""), "entree appariee : valeurs du module vu")
    verifie((r[1]["hote"], r[1]["ver"], r[1]["nom_module"], r[1]["temps_reel"], r[1]["ip_changee"]),
            ("", "", "", "", False), "entree hors ligne : champs vides")
    verifie((r[2]["nom"], r[2]["nom_module"], r[2]["mac"], r[2]["hote"], r[2]["ip_liste"], r[2]["env"], r[2]["projet"]),
            ("WLED-Salon", "WLED-Salon", "aabbccddeeff", "192.168.1.30", "", "", ""), "entree inconnue : nom = nom du module")

    # sans MAC dans la liste : appariement par IP ; IP inchangee
    r = detection.fusionne([m("A", ip="192.168.1.20")], [vu("0a0b0c0d0e0f", "192.168.1.20", live=True, lm="Hyperion")])
    verifie((len(r), r[0]["en_ligne"], r[0]["ip_changee"], r[0]["mac"], r[0]["temps_reel"]),
            (1, True, False, "0a0b0c0d0e0f", "Hyperion"), "appariement par IP, MAC lue du module vu")
    # le MAC prime : un module avec MAC ne s'apparie pas par IP a un autre module
    r = detection.fusionne([m("A", mac="0a0b0c0d0e0f", ip="192.168.1.20")], [vu("aabbccddeeff", "192.168.1.20")])
    verifie([(e["nom"], e["en_ligne"], e["connu"]) for e in r], [("A", False, True), ("WLED", True, False)],
            "MAC non vide : pas d'appariement par IP")
    # temps reel : lm ignore quand live est faux
    r = detection.fusionne([], [vu("0a0b0c0d0e0f", "192.168.1.5", live=False, lm="DDP")])
    verifie(r[0]["temps_reel"], "", "temps_reel vide quand live est faux")
    # inconnus triees par nom ; meme module vu deux fois (meme MAC) une seule fois ; un vu sert a un seul module
    r = detection.fusionne([], [vu("aa", "1.1.1.2", nom="Zeta"), vu("bb", "1.1.1.3", nom="Alpha"), vu("bb", "1.1.1.4", nom="Alpha")])
    verifie([e["nom"] for e in r], ["Alpha", "Zeta"], "inconnus par nom, doublon de MAC ecarte")
    r = detection.fusionne([m("A", ip="1.1.1.2"), m("B", ip="1.1.1.2")], [vu("aa", "1.1.1.2")])
    verifie([(e["nom"], e["en_ligne"]) for e in r], [("A", True), ("B", False)], "un vu n'apparie qu'un module")
    # le MAC passe avant l'IP, quel que soit l'ordre de la liste
    r = detection.fusionne([m("B", ip="1.1.1.2"), m("A", mac="0a0b0c0d0e0f")], [vu("0a0b0c0d0e0f", "1.1.1.2")])
    verifie([(e["nom"], e["en_ligne"]) for e in r], [("B", False), ("A", True)], "appariement par MAC avant l'IP")
    vus = [vu("aa", "1.1.1.2")]
    detection.fusionne([m("A", ip="1.1.1.2")], vus)
    verifie(sorted(vus[0]), sorted(["ver", "name", "mac", "live", "lm", "hote"]), "fusionne ne modifie pas les vus")
    verifie(detection.fusionne([], []), [], "rien du tout")
    # faux modules de ce PC rattaches a un env (option --env, fiche de presence) : l'env va a l'entree vue a leur adresse
    faux = [{"hote": "127.0.0.1:7820", "env": "wled-b"}, {"hote": "127.0.0.1:7821", "env": "wled-c"}, {"hote": "127.0.0.1:7822", "env": ""}]
    r = detection.rattache(detection.fusionne([m("A", env="wled-a", mac="aa")],
                                              [vu("aa", "1.1.1.2"), vu("bb", "127.0.0.1:7820", nom="Faux"), vu("cc", "127.0.0.1:7822", nom="Faux 2")]), faux)
    verifie([(e["nom"], e["env"]) for e in r], [("A", "wled-a"), ("Faux", "wled-b"), ("Faux 2", "")],
            "rattache : env du faux module pose sur l'entree vue a son adresse (sans env : rien)")
    r = detection.rattache(detection.fusionne([m("A", env="wled-a", mac="aa")], [vu("aa", "127.0.0.1:7820")]), faux)
    verifie(r[0]["env"], "wled-a", "rattache : l'env de modules.json prime sur celui du faux module")
    verifie(detection.rattache([], faux), [], "rattache : rien vu, rien a rattacher")


def test_client():
    srv, hote = demarre(noeuds=["127.0.0.1:7820", "192.168.1.9"])
    try:
        r = client_wled.info(hote)
        verifie((r["mac"], r["name"], r["ver"]), ("0a0b0c0d0e0f", "Faux WLED", "17.0.0-faux"), "info contre le faux module")
        verifie(client_wled.noeuds(hote), ["127.0.0.1:7820", "192.168.1.9"], "noeuds contre le faux module")
        verifie(client_wled.info(hote, 1.0)["mac"], "0a0b0c0d0e0f", "info avec delai explicite")
    finally:
        arrete(srv)
    for libelle, args in [("HTML", {}), ("404", {"statut": 404, "type_": "application/json", "corps": b"{}"}),
                          ("JSON sans mac", {"type_": "application/json", "corps": b'{"name": "x"}'}),
                          ("JSON pas un objet", {"type_": "application/json", "corps": b"[1]"}),
                          ("mac pas une chaine", {"type_": "application/json", "corps": b'{"mac": 5}'}),
                          ("JSON trop imbrique", {"type_": "application/json", "corps": b"[" * 100000}),
                          ("statut 500", {"statut": 500, "type_": "application/json", "corps": b'{"mac": "0a0b0c0d0e0f"}'})]:
        srv, hote = demarre_scripte(**args)
        try:
            verifie(client_wled.info(hote), None, f"info : {libelle} -> None")
            verifie(client_wled.noeuds(hote), [], f"noeuds : {libelle} -> []")
        finally:
            arrete(srv)
    srv, hote = demarre_scripte(type_="application/json", corps=b'{"nodes": [{"ip": "1.2.3.4"}, {"name": "x"}, {"ip": ""}, {"ip": 5}]}')
    try:
        verifie(client_wled.noeuds(hote), ["1.2.3.4"], "noeuds : entrees sans ip texte ignorees")
    finally:
        arrete(srv)
    ferme = port_ferme()
    t = time.monotonic()
    verifie(client_wled.info(ferme), None, "info : port ferme -> None")
    duree = time.monotonic() - t      # Windows retente la connexion refusee : c'est le delai (1,5 s) qui coupe
    verifie(duree < 2.0, True, f"port ferme en moins de 2 s ({duree:.2f} s)")
    verifie(client_wled.noeuds(ferme), [], "noeuds : port ferme -> []")
    verifie(client_wled.info("hote invalide:xx"), None, "hote invalide -> None, sans lever")
    attente = Event()
    srv, hote = demarre_scripte(attente=attente)
    try:
        t = time.monotonic()
        verifie(client_wled.info(hote, 0.3), None, "reponse plus lente que le delai -> None")
        duree = time.monotonic() - t
        verifie(0.25 <= duree < 1.5, True, f"reponse lente : rendu dans un temps borne ({duree:.2f} s)")
    finally:
        attente.set()
        arrete(srv)


def test_detecte():
    srv_b, hote_b = demarre(nom="Voisin", mac="0a0b0c0d0e10", temps_reel=True)
    srv_a, hote_a = demarre(nom="Module A", noeuds=[hote_b])
    try:
        liste = [m("Cuisine", mac="0a0b0c0d0e0f", ip=hote_a), m("Absent", ip=port_ferme())]
        # repli /json/nodes : mDNS ne rend rien, le module de la liste annonce son voisin. DELAI_INFO large : ces
        # essais jugent le repli, pas le delai (la marge du tour a ses essais plus bas) ; poste charge, pas d'ecart a tort.
        garde = detection.DELAI_INFO
        detection.DELAI_INFO = 5
        try:
            r = detection.detecte(liste, delai=0.2, cherche=lambda d: [])
        finally:
            detection.DELAI_INFO = garde
        verifie([(e["nom"], e["en_ligne"], e["connu"], e["hote"]) for e in r],
                [("Cuisine", True, True, hote_a), ("Absent", False, True, ""), ("Voisin", True, False, hote_b)],
                "repli /json/nodes : les deux modules trouves")
        verifie((r[0]["ip_changee"], r[2]["temps_reel"], r[2]["mac"]), (False, "DDP", "0a0b0c0d0e10"), "voisin : temps reel et MAC")

        # mDNS rend l'adresse : pas de repli, un seul appel d'info par adresse (dedoublonnage avec la liste)
        appels = []

        def info_espion(hote, delai=1.5):
            appels.append(hote)
            return client_wled.info(hote, delai)

        def noeuds_interdit(hote, delai=1.5):
            raise AssertionError("noeuds ne doit pas etre appele quand mDNS repond")
        r = detection.detecte([m("Cuisine", mac="0a0b0c0d0e0f", ip=hote_a)], 0.2, cherche=lambda d: [hote_a],
                              info=info_espion, noeuds=noeuds_interdit)
        verifie((appels, [(e["nom"], e["en_ligne"]) for e in r]), ([hote_a], [("Cuisine", True)]), "mDNS repond : pas de repli, hotes dedoublonnes")

        # une reponse qui arrive juste avant DELAI_INFO (fil lance en retard, poste charge) est gardee ; celle qui arrive
        # apres DELAI_INFO mais dans la marge du tour (MARGE, 0,3 s) l'est aussi
        def info_lente(attente):
            def info(hote, delai=1.5):
                time.sleep(attente)
                return {"mac": "0a0b0c0d0e11", "name": "Lent", "ver": "0.15.0"}
            return info
        garde = detection.DELAI_INFO
        detection.DELAI_INFO = 0.5
        try:
            for libelle, attente in (("0,95 x DELAI_INFO", 0.95 * detection.DELAI_INFO),
                                     ("DELAI_INFO + 0,15 s (dans la marge)", detection.DELAI_INFO + 0.15)):
                for _ in range(3):      # poste charge : un fil retarde de plus que la marge n'est pas un defaut du code
                    r = detection.detecte([], 0.1, cherche=lambda d: ["192.0.2.50"], info=info_lente(attente),
                                          noeuds=noeuds_interdit)
                    if r:
                        break
                verifie([(e["nom"], e["en_ligne"]) for e in r], [("Lent", True)], f"info rendue a {libelle} : gardee")
        finally:
            detection.DELAI_INFO = garde

        # le delai est transmis a cherche
        recu = []
        detection.detecte([], 1.25, cherche=lambda d: recu.append(d) or [])
        verifie(recu, [1.25], "cherche recoit le delai")

        # reseau indisponible : cherche leve OSError, la detection continue (repli /json/nodes compris)
        def cherche_en_panne(delai):
            raise OSError("reseau indisponible")
        detection.DELAI_INFO = 5
        try:
            r = detection.detecte(liste, 0.2, cherche=cherche_en_panne)
        finally:
            detection.DELAI_INFO = garde
        verifie([(e["nom"], e["en_ligne"]) for e in r], [("Cuisine", True), ("Absent", False), ("Voisin", True)],
                "cherche leve OSError : repli /json/nodes quand meme")

        # sans aucune IP ni mDNS : liste hors ligne, rien d'autre
        r = detection.detecte([m("Cuisine"), m("TV")], 0.2, cherche=lambda d: [])
        verifie([(e["nom"], e["en_ligne"], e["connu"]) for e in r], [("Cuisine", False, True), ("TV", False, True)], "aucune adresse : tout hors ligne")
        # l'interrogation est en parallele : 6 modules fermes en moins de 2 s + la marge du tour (6 info et 6 noeuds
        # sur 8 fils : la recolte des noeuds peut attendre l'echeance, DELAI_INFO + MARGE apres le debut)
        t = time.monotonic()
        detection.detecte([m(f"M{i}", ip=port_ferme()) for i in range(6)], 0.2, cherche=lambda d: [])
        verifie(time.monotonic() - t < 2.0 + detection.MARGE, True, "detection bornee en temps")

        # duree totale bornee par delai + 2 (DELAI_INFO + MARGE) meme si info ne rend pas la main (10 hotes, pool de 8)
        bloque = Event()

        def info_bloquee(hote, delai=1.5):
            bloque.wait(5)

        def noeuds_bloques(hote, delai=1.5):
            bloque.wait(5)
            return []
        garde = detection.DELAI_INFO
        detection.DELAI_INFO = 0.2
        try:
            t = time.monotonic()
            r = detection.detecte([m("A", ip="10.0.0.1")], 0.1, cherche=lambda d: [f"10.0.0.{i}" for i in range(2, 12)],
                                  info=info_bloquee, noeuds=noeuds_bloques)
            duree = time.monotonic() - t
            borne = 0.1 + 2 * (0.2 + detection.MARGE) + 1.0     # + 1 s de poste charge ; info bloquee 5 s : bien au-dela
            verifie(([(e["nom"], e["en_ligne"]) for e in r], duree < borne), ([("A", False)], True),
                    f"info bloquee : rendu a l'echeance, module hors ligne ({duree:.2f} s)")
            t = time.monotonic()
            detection.detecte([m("A", ip="10.0.0.1")], 0.1, cherche=lambda d: [], info=info_bloquee, noeuds=noeuds_bloques)
            duree = time.monotonic() - t
            verifie(duree < borne, True, f"repli /json/nodes bloque : rendu a l'echeance ({duree:.2f} s)")
        finally:
            detection.DELAI_INFO = garde
            bloque.set()
    finally:
        arrete(srv_a, srv_b)


def main():
    test_fusion()
    test_client()
    test_detecte()
    shutil.rmtree(DOSSIER_BANC, ignore_errors=True)
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(main())
