"""Banc de outils_wled.outils.build.build_http (client HTTP de l'outil de build vers un module WLED). Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_build_http
Cible : le faux module (fil, 127.0.0.1:0, etat en dict) et, pour ce qu'il ne fait pas, de petits serveurs bruts (`brut`) :
reponse tronquee, coupure, refus precoce suivi d'un blocage de l'envoi. Aucun reseau reel.
Le faux module n'impose pas le delai de 3 s entre deux saisies du PIN : le banc abaisse build_http.ATTENTE_PIN et mesure,
sur l'horloge du serveur, qu'il est applique entre deux saisies.
Refus precoce : sous Windows, un module qui repond 401 puis ferme sans lire le corps envoie un RST qui efface le 401 deja
recu (mesure : 90 essais sur 90, l'envoi et la lecture levent). Ce cas n'est donc pas assertable ; la branche de repli
l'est par un envoi qui echoue alors que le 401 attend dans le tampon (essai_refus_precoce).
"""
import contextlib
import email
import http.client
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import time
from http.server import ThreadingHTTPServer
from threading import Event, Thread

DOSSIER_BANC = tempfile.mkdtemp(prefix="banc_build_http_")      # pose AVANT l'import : le vrai poste n'est jamais touche
os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER_BANC

from outils_wled.commun import acces_web  # noqa: E402
from outils_wled.outils.build import build_http  # noqa: E402
from outils_wled.outils.faux_module import faux_module  # noqa: E402
from outils_wled.tests.aide_firmware import binaire  # noqa: E402

ECHECS = []
ENTETE_JSON = {"Content-Type": "application/json"}
PIN = "7391"
RELEASE = "ESP32-S3_16MB_opi"
REPONSE_401 = b"HTTP/1.1 401 Unauthorized\r\nContent-Length: 4\r\nConnection: close\r\n\r\nrefu"
REPONSE_VIDE = b"HTTP/1.1 %d X\r\nContent-Length: 0\r\n\r\n"


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


@contextlib.contextmanager
def module(controle=None, **etat):
    """Faux module sur 127.0.0.1:0 dans un thread ; rend ("127.0.0.1:port", etat complete)."""
    complet = {"nom": "Faux WLED", "mac": "0a0b0c0d0e0f", "temps_reel": False, "noeuds": []}
    complet.update(etat)
    acces = acces_web.Acces(0, True, "faux module WLED")
    if controle:
        acces.controle = controle
    srv = ThreadingHTTPServer(("127.0.0.1", 0), faux_module.fabrique_gestionnaire(complet, acces))
    Thread(target=srv.serve_forever, args=(0.05,), daemon=True).start()      # sondage court : shutdown() n'attend pas 0,5 s
    try:
        yield f"127.0.0.1:{srv.server_address[1]}", complet
    finally:
        srv.shutdown()
        srv.server_close()


@contextlib.contextmanager
def brut(*scenarios, tampon=None):
    """Serveur de test minimal sur 127.0.0.1:0, une connexion par scenario (reponse, suite) : apres les entetes de la requete
    il envoie `reponse` (octets ou None) puis `suite` : "lit" (lit le corps jusqu'a la fermeture du client), "ferme" (ferme
    sans lire : RST s'il reste du corps), "bloque" (ne lit plus rien, ne ferme pas, jusqu'a la fin du with). `tampon` :
    tampon de reception en octets, petit pour que le client bloque a l'envoi. Rend (hote, vus), vus[i] = {"entetes", "corps"}."""
    ecoute = socket.socket()
    if tampon:
        ecoute.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, tampon)      # avant listen : les connexions acceptees l'heritent
    ecoute.bind(("127.0.0.1", 0))
    ecoute.listen(len(scenarios))
    ecoute.settimeout(0.1)
    vus = [{"entetes": "", "corps": b""} for _ in scenarios]
    fin = Event()

    def sert():
        for vu, (reponse, suite) in zip(vus, scenarios):
            c = None
            while c is None and not fin.is_set():
                try:
                    c, _ = ecoute.accept()
                except TimeoutError:
                    pass
            if c is None:
                return
            with c:
                c.settimeout(10)
                tete = b""
                try:
                    while b"\r\n\r\n" not in tete:
                        morceau = c.recv(65536)
                        if not morceau:
                            break
                        tete += morceau
                    entetes, _, vu["corps"] = tete.partition(b"\r\n\r\n")
                    vu["entetes"] = entetes.decode("latin-1")
                    if reponse is not None:
                        c.sendall(reponse)
                    if suite == "lit":
                        while morceau := c.recv(65536):
                            vu["corps"] += morceau
                    elif suite == "bloque":
                        fin.wait(10)
                except OSError:
                    pass

    fil = Thread(target=sert, daemon=True)
    fil.start()
    try:
        yield f"127.0.0.1:{ecoute.getsockname()[1]}", vus
    finally:
        fin.set()
        fil.join(15)
        ecoute.close()


@contextlib.contextmanager
def attente_pin(secondes):
    avant, build_http.ATTENTE_PIN = build_http.ATTENTE_PIN, secondes
    try:
        yield
    finally:
        build_http.ATTENTE_PIN = avant


def port_ferme():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def issue(appel):
    """Ce que rend appel(), ou l'exception qu'il leve."""
    try:
        return appel()
    except Exception as erreur:
        return erreur


def est_erreur_reseau(obtenu):
    """OSError, mais ni un arret (InterruptedError) ni une erreur de protocole non convertie."""
    return isinstance(obtenu, OSError) and not isinstance(obtenu, InterruptedError)


def firmware(release="ESP32", bourrage=0):
    return ("update", "firmware.bin", binaire(release) + b"\0" * bourrage)      # lit() prend la premiere structure valide


def essai_requete():
    with module() as (hote, etat):
        statut, corps = build_http.requete(hote, "GET", "/json/info")
        verifie((statut, json.loads(corps)["release"]), (200, RELEASE), "requete : statut et corps rendus (hote avec :port)")
        verifie(build_http.requete(hote, "GET", "/introuvable")[0], 404, "requete : un statut d'erreur est rendu, pas leve")
        verifie(build_http.requete(hote, "POST", "/json", b'{"pin":""}', ENTETE_JSON), (200, b'{"success":true}'),
                "requete : POST avec corps et en-tetes")
        verifie(build_http.requete(hote, "POST", "/json", b'{"pin":""}')[0], 404, "requete : sans l'en-tete donne, 404 (les en-tetes passent)")
        etat["fichiers"]["/cfg.json"] = b"x" * (build_http.CORPS_MAX + 5000)
        verifie(len(build_http.requete(hote, "GET", "/cfg.json")[1]), build_http.CORPS_MAX, "requete : corps lu jusqu'a 2 Mio")
        sauve = {cle: os.environ.pop(cle, None) for cle in ("http_proxy", "HTTP_PROXY", "no_proxy", "NO_PROXY")}
        os.environ["http_proxy"] = os.environ["HTTP_PROXY"] = f"http://127.0.0.1:{port_ferme()}"
        try:
            verifie(build_http.requete(hote, "GET", "/json/info")[0], 200, "requete : proxy d'environnement ignore")
        finally:
            for cle in ("http_proxy", "HTTP_PROXY"):
                os.environ.pop(cle, None)
            os.environ.update({cle: v for cle, v in sauve.items() if v is not None})
    with module(demarre_a=time.monotonic() + 60) as (hote, _):
        verifie(est_erreur_reseau(issue(lambda: build_http.requete(hote, "GET", "/json/info"))), True,
                "requete : module muet (connexion coupee sans reponse) -> OSError")
    erreur = issue(lambda: build_http.requete(f"127.0.0.1:{port_ferme()}", "POST", "/json", json.dumps({"pin": PIN}).encode(), ENTETE_JSON, 2))
    verifie((est_erreur_reseau(erreur), PIN in str(erreur)), (True, False), "requete : port ferme -> OSError, sans le PIN dans le message")
    verifie(est_erreur_reseau(issue(lambda: build_http.requete("", "GET", "/"))), True, "requete : hote vide -> OSError (pas ce PC)")
    verifie(est_erreur_reseau(issue(lambda: build_http.requete("127.0.0.1:abc", "GET", "/"))), True, "requete : port invalide -> OSError")
    with brut((None, "lit")) as (hote, _):
        debut = time.monotonic()
        erreur = issue(lambda: build_http.requete(hote, "GET", "/", delai=0.3))
        verifie((isinstance(erreur, TimeoutError), time.monotonic() - debut < 3), (True, True), "requete : delai depasse -> TimeoutError")
    with brut((b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\nabc", "ferme")) as (hote, _):
        verifie(type(issue(lambda: build_http.requete(hote, "GET", "/"))), OSError, "requete : reponse tronquee (IncompleteRead) -> OSError")
    with brut((b"pas du http\r\n\r\n", "ferme")) as (hote, _):
        verifie(type(issue(lambda: build_http.requete(hote, "GET", "/"))), OSError, "requete : reponse qui n'est pas HTTP -> OSError")
    with module() as (hote, _):                 # UnicodeError (hote invalide pour IDNA) et UnicodeEncodeError (chemin non ASCII) : OSError aussi
        cas = [("hote a..b", lambda: build_http.requete("a..b", "POST", "/json", json.dumps({"pin": PIN}).encode())),
               ("etiquette de 64 caracteres", lambda: build_http.requete("a" * 64 + ".b", "GET", "/")),
               ("chemin non ASCII", lambda: build_http.requete(hote, "GET", "/é")),
               ("multipart, hote a..b", lambda: build_http.poste_multipart("a..b", "/u", [], firmware(), 1)),
               ("multipart, chemin non ASCII", lambda: build_http.poste_multipart(hote, "/é", [], firmware(), 2)),
               ("deverrouille, hote a..b", lambda: build_http.deverrouille("a..b", PIN))]
        for libelle, appel in cas:
            erreur = issue(appel)
            verifie((est_erreur_reseau(erreur), PIN in str(erreur)), (True, False), f"requete : {libelle} -> OSError, sans le PIN")


def essai_multipart():
    donnees = binaire("ESP32") + b"\0\xff\r\n" * 8000                       # plusieurs morceaux, des fins de ligne dans le fichier
    envoyes = []
    with brut((REPONSE_VIDE % 200, "lit")) as (hote, vus):
        resultat = build_http.poste_multipart(hote, "/update", [("skipValidation", "1"), ("note", "é")],
                                              ("update", "firmware.bin", donnees), 5, lambda a, b: envoyes.append((a, b)))
    verifie(resultat, (200, b""), "multipart : statut et corps de la reponse rendus")
    entetes, corps = vus[0]["entetes"], vus[0]["corps"]
    longueur = int(re.search(r"(?im)^content-length:\s*(\d+)", entetes).group(1))
    type_contenu = re.search(r"(?im)^content-type:\s*(.+?)\s*$", entetes).group(1)
    message = email.message_from_bytes(b"Content-Type: " + type_contenu.encode() + b"\r\n\r\n" + corps)     # decodeur independant
    parties = [(p.get_param("name", header="content-disposition"), p.get_filename(), p.get_payload(decode=True))
               for p in message.get_payload()]
    verifie((type_contenu.startswith("multipart/form-data; boundary="), len(corps)), (True, longueur), "multipart : type annonce, corps entier recu")
    verifie(parties, [("skipValidation", None, b"1"), ("note", None, "é".encode()), ("update", "firmware.bin", donnees)],
            "multipart : champs texte d'abord (skipValidation avant le fichier), puis le fichier intact")
    verifie([a for a, _ in envoyes], sorted({a for a, _ in envoyes}), "progression : octets envoyes croissants")
    verifie((len(envoyes), envoyes[0][0], envoyes[-1], {b for _, b in envoyes}),
            (-(-longueur // build_http.MORCEAU), build_http.MORCEAU, (longueur, longueur), {longueur}),
            "progression : un appel par morceau de 8192 octets, le dernier a (total, total)")

    with module(release=RELEASE) as (hote, etat):                           # le faux module lit le meme corps
        statut, _ = build_http.poste_multipart(hote, "/update", [], firmware(), 5)
        verifie((statut, etat["release"]), (500, RELEASE), "faux module : release differente sans skipValidation -> 500, rien d'applique")
        statut, _ = build_http.poste_multipart(hote, "/update", [("skipValidation", "1")], firmware(), 5)
        verifie((statut, etat["release"], etat["demarre_a"] > time.monotonic()), (200, "ESP32", True),
                "faux module : skipValidation avant le fichier -> 200, release du binaire, module qui redemarre")
    with module(release=RELEASE) as (hote, etat):
        verifie(build_http.poste_multipart(hote, "/update", [], firmware(RELEASE), 5)[0], 200, "faux module : meme release -> 200")
    with module() as (hote, etat):
        nouveau = b'{"id":{"name":"Neuf"}}'
        statut, _ = build_http.poste_multipart(hote, "/upload", [], ("data", "/cfg.json", nouveau), 5)
        verifie((statut, etat["fichiers"]["/cfg.json"]), (200, nouveau), "faux module : /upload ecrit le fichier sous son nom")
    for champs, fich in [([('a"b', "1")], ("f", "f.bin", b"")), ([], ("f", "f\r\n.bin", b""))]:
        verifie(type(issue(lambda: build_http.poste_multipart("127.0.0.1:9", "/u", champs, fich, 1))), ValueError,
                "multipart : nom de champ ou de fichier avec guillemet ou fin de ligne -> ValueError")
    verifie(est_erreur_reseau(issue(lambda: build_http.poste_multipart(f"127.0.0.1:{port_ferme()}", "/update", [], firmware(), 2))),
            True, "multipart : port ferme -> OSError (pas de reponse a lire)")


def essai_refus_precoce():
    """Le module refuse avant la fin du corps : 401 rendu comme statut, jamais comme exception."""
    with module(pin="1234", release=RELEASE) as (hote, etat):
        statut, corps = build_http.poste_multipart(hote, "/update", [], firmware(RELEASE, 3_000_000), 10)
        verifie((statut, b"PIN" in corps, etat["release"]), (401, True, RELEASE), "refus precoce (faux module, PIN non saisi) : statut 401")

    class Coupe(http.client.HTTPConnection):
        """Connexion dont le 3e envoi echoue (BrokenPipe) : l'envoi echoue sur OSError alors que le 401 est deja la."""
        envois = 0

        def send(self, data):
            self.envois += 1
            if self.envois == 3:
                raise BrokenPipeError("coupure simulee")
            super().send(data)

    envoyes = []
    original, build_http.HTTPConnection = build_http.HTTPConnection, Coupe
    try:
        with module(pin="1234") as (hote, _):
            resultat = issue(lambda: build_http.poste_multipart(hote, "/update", [], firmware("ESP32", 100_000), 5,
                                                                lambda a, b: envoyes.append(a)))
            verifie((resultat[0] if isinstance(resultat, tuple) else resultat, len(envoyes)), (401, 1),
                    "repli : envoi coupe sur OSError apres un 401 deja arrive -> statut 401 (premier morceau seul envoye)")
        with brut((None, "lit")) as (hote, _):
            erreur = issue(lambda: build_http.poste_multipart(hote, "/update", [], firmware("ESP32", 100_000), 0.3))
            verifie((type(erreur), str(erreur)), (BrokenPipeError, "coupure simulee"), "repli : sans reponse, l'OSError de l'envoi est levee")
    finally:
        build_http.HTTPConnection = original

    envoyes.clear()
    with brut((REPONSE_401, "bloque"), tampon=4096) as (hote, _):          # le module repond 401 puis n'a plus de place : l'envoi bloque
        resultat = issue(lambda: build_http.poste_multipart(hote, "/update", [], ("update", "firmware.bin", b"\0" * 8_000_000), 0.5,
                                                            lambda a, b: envoyes.append((a, b))))
    verifie((resultat, envoyes[-1][0] < envoyes[-1][1]), ((401, b"refu"), True),
            "repli : envoi bloque par un tampon plein (delai), le 401 deja recu est rendu, envoi inacheve")

    with brut((REPONSE_401, "ferme")) as (hote, _):                        # RST : le 401 est perdu sous Windows, rendu ailleurs
        resultat = issue(lambda: build_http.poste_multipart(hote, "/update", [], firmware("ESP32", 3_000_000), 5))
    verifie(resultat == (401, b"refu") or est_erreur_reseau(resultat), True,
            "refus precoce puis coupure (RST) : statut 401 ou OSError selon le systeme, jamais autre chose")
    with brut((None, "ferme")) as (hote, _):
        verifie(est_erreur_reseau(issue(lambda: build_http.poste_multipart(hote, "/update", [], firmware("ESP32", 3_000_000), 5))), True,
                "coupure sans reponse -> OSError")


def essai_arret():
    appels, envoyes = [], []

    def arret():
        appels.append(1)
        return len(appels) >= 3

    with brut((REPONSE_401, "lit")) as (hote, vus):                        # un 401 deja la : l'arret n'est pas un refus precoce
        erreur = issue(lambda: build_http.poste_multipart(hote, "/update", [], firmware("ESP32", 3_000_000), 5,
                                                          lambda a, b: envoyes.append(a), arret))
    longueur = int(re.search(r"(?im)^content-length:\s*(\d+)", vus[0]["entetes"]).group(1))
    verifie((type(erreur), len(appels), envoyes), (InterruptedError, 3, [build_http.MORCEAU, 2 * build_http.MORCEAU]),
            "arret : vrai au 3e appel -> InterruptedError (pas le 401 deja recu), deux morceaux envoyes")
    verifie(len(vus[0]["corps"]) < longueur, True, "arret : le serveur a recu moins que le Content-Length (envoi coupe)")
    with module() as (hote, etat):
        verifie(build_http.poste_multipart(hote, "/upload", [], ("data", "/presets.json", b"{}"), 5, None, lambda: False)[0], 200,
                "arret : jamais vrai -> l'envoi va au bout")
    with brut((None, "lit")) as (hote, _):                                 # lit tout le corps puis ne repond pas : le module flashe
        debut = time.monotonic()
        erreur = issue(lambda: build_http.poste_multipart(hote, "/update", [], firmware(), 30, None, lambda: time.monotonic() - debut > 0.3))
        duree = time.monotonic() - debut
    verifie((type(erreur), duree < 1.0), (InterruptedError, True), f"arret : coupe aussi l'attente de la reponse (delai de 30 s) apres {duree:.2f} s")
    with brut((None, "lit")) as (hote, _):
        debut = time.monotonic()
        erreur = issue(lambda: build_http.poste_multipart(hote, "/update", [], firmware(), 0.5, None, lambda: False))
        verifie((type(erreur), 0.4 < time.monotonic() - debut < 3), (TimeoutError, True), "attente de la reponse : delai total depasse -> TimeoutError")


def essai_deverrouille():
    def enregistre(journal):
        def controle(handler):
            journal.append((time.monotonic(), handler.command, handler.path))
            return True
        return controle

    def ignore_la_premiere_saisie():
        """Imite le delai du firmware : la premiere saisie du PIN est ignoree (200, rien d'applique)."""
        vues = []

        def controle(handler):
            if handler.command == "POST" and handler.path == "/json" and not vues:
                vues.append(1)
                handler.rfile.read(int(handler.headers["Content-Length"]))
                handler.send_response(200)
                handler.send_header("Content-Length", "0")
                handler.end_headers()
                return False
            return True
        return controle

    SAISIE = [("POST", "/json"), ("GET", "/edit?func=list")]
    verifie((build_http.ATTENTE_PIN, build_http.ATTENTE_PIN > 3.0), (3.2, True), "deverrouille : attente de 3,2 s, au-dela des 3 s du firmware")
    with module() as (hote, etat):
        verifie((build_http.deverrouille(hote, ""), etat["requetes"]), (True, SAISIE), "deverrouille : module sans PIN -> vrai, une seule saisie")
    with attente_pin(2.0), module(pin=PIN) as (hote, etat):
        debut = time.monotonic()
        verifie((build_http.deverrouille(hote, PIN), etat["pin_ok"], etat["requetes"]), (True, True, SAISIE),
                "deverrouille : bon PIN -> vrai, une seule saisie (en-tete JSON accepte par le module)")
        verifie(time.monotonic() - debut < 1.0, True, "deverrouille : bon PIN, aucune attente")
        verifie(PIN in repr(etat["requetes"]), False, "deverrouille : le PIN n'est dans aucune adresse demandee")
    journal = []
    with attente_pin(0.5), module(pin=PIN, controle=enregistre(journal)) as (hote, etat):
        verifie((build_http.deverrouille(hote, "0000"), etat["pin_ok"], etat["requetes"]), (False, False, SAISIE + SAISIE),
                "deverrouille : mauvais PIN -> faux apres deux saisies")
        ecart = journal[2][0] - journal[1][0]
        verifie((ecart >= 0.45, ecart < 3), (True, True), f"deverrouille : l'attente est appliquee entre les deux saisies ({ecart:.2f} s)")
    with attente_pin(0.3), module(pin=PIN, controle=ignore_la_premiere_saisie()) as (hote, etat):
        verifie((build_http.deverrouille(hote, PIN), etat["requetes"]), (True, SAISIE[1:] + SAISIE),
                "deverrouille : saisie ignoree (delai du module) puis acceptee apres l'attente -> vrai")
    erreur = issue(lambda: build_http.deverrouille(f"127.0.0.1:{port_ferme()}", PIN))
    verifie((est_erreur_reseau(erreur), PIN in str(erreur)), (True, False), "deverrouille : module injoignable -> OSError, sans le PIN")
    with brut((REPONSE_VIDE % 200, "lit"), (REPONSE_VIDE % 404, "lit")) as (hote, vus):
        erreur = issue(lambda: build_http.deverrouille(hote, PIN))
    verifie((type(erreur), json.loads(vus[0]["corps"]), "application/json" in vus[0]["entetes"]),
            (RuntimeError, {"pin": PIN}, True), "deverrouille : sonde en 404 -> RuntimeError (pas un faux), PIN dans le corps du POST")
    verifie(PIN in str(erreur), False, "deverrouille : le PIN n'est pas dans le message de l'erreur")
    for statut in (500, 404):                                              # POST /json en erreur : pas un faux « PIN refuse » apres 3,2 s
        with attente_pin(2.0), brut((REPONSE_VIDE % statut, "lit")) as (hote, _):
            debut = time.monotonic()
            erreur = issue(lambda: build_http.deverrouille(hote, PIN))
        verifie((type(erreur), str(statut) in str(erreur), PIN in str(erreur), time.monotonic() - debut < 1.0), (RuntimeError, True, False, True),
                f"deverrouille : POST /json en {statut} -> RuntimeError (statut dans le message, sans le PIN), sans attente")
    debut = time.monotonic()
    with attente_pin(3.0), module(pin=PIN) as (hote, etat):
        erreur = issue(lambda: build_http.deverrouille(hote, "0000", lambda: time.monotonic() - debut > 0.4))
        duree = time.monotonic() - debut
    verifie((type(erreur), etat["requetes"], duree < 1.5), (InterruptedError, SAISIE, True),
            f"deverrouille : arret vrai pendant l'attente -> InterruptedError apres {duree:.2f} s (ATTENTE_PIN 3 s), une seule saisie")
    with module() as (hote, etat):
        verifie((type(issue(lambda: build_http.deverrouille(hote, PIN, lambda: True))), etat["requetes"]), (InterruptedError, []),
                "deverrouille : arret deja vrai -> InterruptedError avant toute saisie")


def essai_etat_ota():
    libre = {"ota": True, "verrou": False, "pin_requis": False}
    with module() as (hote, _):
        verifie(build_http.etat_ota(hote), libre, "etat_ota : OTA libre, pas de PIN")
    with module(ota_lock=True) as (hote, _):
        verifie(build_http.etat_ota(hote), {"ota": True, "verrou": True, "pin_requis": False}, "etat_ota : OTA verrouillee (401 sans PIN requis)")
    with module(ota_lock=True, pin="1234") as (hote, _):
        verifie(build_http.etat_ota(hote), {"ota": True, "verrou": True, "pin_requis": False}, "etat_ota : verrou et PIN : le verrou prime")
    with module(pin="1234") as (hote, etat):
        verifie(build_http.etat_ota(hote), {"ota": True, "verrou": False, "pin_requis": True}, "etat_ota : PIN requis (GET /update = 401 sans verrou)")
        etat["pin_ok"] = True
        verifie(build_http.etat_ota(hote), libre, "etat_ota : PIN saisi -> plus requis")
    with brut((REPONSE_VIDE % 501, "lit")) as (hote, vus):
        verifie((build_http.etat_ota(hote), vus[0]["entetes"].startswith("GET /update ")),
                ({"ota": False, "verrou": False, "pin_requis": False}, True), "etat_ota : GET /update = 501 -> pas d'OTA")
    for cfg in (REPONSE_VIDE % 404, b"HTTP/1.1 200 OK\r\nContent-Length: 6\r\n\r\n<html>", b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}'):
        with brut((REPONSE_VIDE % 200, "lit"), (cfg, "lit")) as (hote, _):
            verifie(type(issue(lambda: build_http.etat_ota(hote))), RuntimeError, "etat_ota : /json/cfg sans ota.lock lisible -> RuntimeError")
    verifie(est_erreur_reseau(issue(lambda: build_http.etat_ota(f"127.0.0.1:{port_ferme()}"))), True, "etat_ota : module injoignable -> OSError")
    for statut in (404, 500):                                              # seuls 200, 401 et 501 sont attendus de GET /update
        with brut((REPONSE_VIDE % statut, "lit")) as (hote, _):
            erreur = issue(lambda: build_http.etat_ota(hote))
        verifie((type(erreur), str(statut) in str(erreur)), (RuntimeError, True), f"etat_ota : GET /update en {statut} -> RuntimeError (statut dans le message)")


def essai_retour():
    """info_module et attend_retour : revenu apres un silence ou a l'uptime plus petit, jamais cesse de repondre, jamais revenu, arret."""
    def attend(hote, avant, delai, mini, maxi, intervalle=0.05, **kw):
        """((vu muet, revenu) ou type de l'erreur, duree dans [mini, maxi[ ?) de attend_retour(hote, avant, delai, intervalle, **kw)."""
        debut = time.monotonic()
        obtenu = issue(lambda: build_http.attend_retour(hote, avant, delai, intervalle, **kw))
        return ((obtenu[0], obtenu[1] is not None) if isinstance(obtenu, tuple) else type(obtenu)), mini <= time.monotonic() - debut < maxi

    with module(demarre_a=time.monotonic() + 0.3) as (hote, _):          # muet 0,3 s : un silence suffit, meme sans uptime plus petit
        verifie(attend(hote, 0, 5.0, 0.25, 2.0), ((True, True), True), "attend_retour : repond de nouveau apres un silence -> (vu muet, etat)")
    with module() as (hote, _):
        verifie(attend(hote, 100, 5.0, 0, 1.0), ((False, True), True), "attend_retour : uptime plus petit qu'avant, sans silence -> revenu aussitot")
    with module(demarre_a=time.monotonic() - 200) as (hote, _):
        verifie((attend(hote, 100, 5.0, 0.35, 2.0, attente_min=0.4), attend(hote, 100, 0.6, 0.55, 2.0)), (((False, False), True),) * 2,
                "attend_retour : repond sans redemarrer -> (pas muet, None) a attente_min, sinon au delai")
        verifie(build_http.info_module(hote)["uptime"] >= 200, True, "info_module : /json/info du module")
    with module(demarre_a=float("inf")) as (hote, _):
        debut = time.monotonic()
        verifie((attend(hote, 100, 0.6, 0.55, 2.0), attend(hote, 100, 30.0, 0.25, 2.0, arret=lambda: time.monotonic() - debut > 1.0),
                 attend(hote, 100, 30.0, 0.0, 3.0, 10.0, arret=lambda: time.monotonic() - debut > 2.0)),       # arret vrai pendant un sommeil de 10 s
                (((True, False), True), (InterruptedError, True), (InterruptedError, True)),
                "attend_retour : jamais revenu -> (muet, None) au delai ; arret vrai -> InterruptedError, aussi pendant l'intervalle")
    corps = b'{"mac":"a1"}'
    with brut((b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(corps) + corps, "lit")) as (hote, _):
        verifie(type(issue(lambda: build_http.info_module(hote))), RuntimeError, "info_module : pas d'uptime entier -> RuntimeError")
    verifie(type(issue(lambda: build_http.info_module(f"127.0.0.1:{port_ferme()}"))), RuntimeError, "info_module : module injoignable -> RuntimeError")
    lu_a = time.monotonic() - 10                       # uptime d'avant (100 s) lu il y a 10 s : un module reste allume en serait a 110 s
    preuve = lambda uptime: build_http.preuve_redemarrage({"uptime": uptime}, 100, lu_a)      # noqa: E731
    verifie([preuve(u) for u in (3, 106, 110, 115, True, 3.0, None)], [True, True, False, False, False, False, False],
            "preuve_redemarrage : uptime entier sous celui d'avant plus le temps ecoule, moins la marge ; ni booleen, ni flottant, ni absent")


def main():
    essai_requete()
    essai_multipart()
    essai_refus_precoce()
    essai_arret()
    essai_deverrouille()
    essai_etat_ota()
    essai_retour()
    shutil.rmtree(DOSSIER_BANC, ignore_errors=True)
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(main())
