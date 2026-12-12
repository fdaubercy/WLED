"""Banc de outils_wled.commun.acces_web (acces des outils PC depuis le reseau), porte de Tasmota. Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_acces_web
« Autre appareil » simule en appelant le serveur par l'IP reseau de ce PC : le client n'est alors
plus 127.0.0.1. Sans adresse reseau (PC hors ligne), ces cas sont sautes et le banc le dit.
Temoin : un Acces dont controle() laisse tout passer DOIT faire echouer les cas « refuse ».
"""
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

DOSSIER_BANC = tempfile.mkdtemp(prefix="banc_acces_wled_")      # pose AVANT l'import : le vrai poste n'est jamais touche
os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER_BANC

from outils_wled.commun import acces_barre, acces_icone, acces_repli, acces_web  # noqa: E402

RACINE = Path(__file__).resolve().parents[2]
REGISTRE = "outils_wled.annuaire.annuaire_registre"

ECHECS = []


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def serveur(acces):
    class Gestionnaire(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"           # comme les outils : connexions maintenues

        def log_message(self, *a):
            pass

        def _rep(self, statut, corps=b"ok"):
            self.send_response(statut)
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def do_GET(self):
            if acces.controle(self):
                self._rep(200)

        def do_POST(self):
            if not acces.controle(self):
                return
            self._rep(200 if acces.origine_autorisee(self) else 403)

    srv = ThreadingHTTPServer(("0.0.0.0", 0), Gestionnaire)
    acces.port = srv.server_address[1]
    acces.cookie = f"jeton_{acces.port}"
    Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def requete(hote, port, methode="GET", chemin="/", entetes=None):
    c = http.client.HTTPConnection(hote, port, timeout=5)
    c.request(methode, chemin, body=b"" if methode == "POST" else None, headers=entetes or {})
    r = c.getresponse()
    r.read()
    c.close()
    return r.status, dict(r.getheaders())


def cas_refus(acces, ip, port):
    """Les cas qui doivent etre refuses ; rend le nombre de refus obtenus."""
    refus = 0
    refus += requete(ip, port)[0] == 403
    refus += requete(ip, port, chemin="/?jeton=faux")[0] == 403
    refus += requete(ip, port, "POST", "/x")[0] == 403
    refus += requete(ip, port, entetes={"Cookie": f"{acces.cookie}=faux"})[0] == 403
    return refus


def keep_alive_apres_refus(ip, port):
    """POST refuse avec un corps « GET /pirate ... », puis une 2e requete sur la meme connexion.
    Attendu : connexion fermee. Sinon le corps non lu serait servi comme requete suivante."""
    import socket
    corps = b"GET /pirate HTTP/1.1\r\nHost: x\r\n\r\n"
    with socket.create_connection((ip, port), timeout=5) as s:
        s.sendall(b"POST /x HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n" % len(corps) + corps)
        recu = b""
        try:
            while True:
                morceau = s.recv(4096)
                if not morceau:
                    break
                recu += morceau
        except socket.timeout:
            return "ouverte"
    return "fermee" if recu.count(b"HTTP/1.") == 1 else "resservie"


def lit_fiche(dossier, port):
    chemin = os.path.join(dossier, "presence", f"{port}.json")
    if not os.path.exists(chemin):
        return None
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def cas_presence():
    """Fiche de presence ecrite par annonce(), effacee par efface_presence() / a la sortie."""
    dossier = tempfile.mkdtemp(prefix="banc_presence_")
    os.environ["OUTILS_WLED_DOSSIER"] = dossier
    os.environ.pop("OUTILS_WLED_LANCE_PAR", None)
    try:
        verifie(str(acces_web.dossier_donnees()), dossier, "dossier_donnees suit OUTILS_WLED_DOSSIER")
        verifie(acces_web.dossier_presence(), acces_web.dossier_donnees() / "presence",
                "dossier_presence = donnees/presence")

        a = acces_web.Acces(7999, False, "Outil test")
        verifie(lit_fiche(dossier, 7999), None, "pas de fiche avant annonce() (le constructeur n'ecrit rien)")
        a.annonce(ouvrir=False)
        f = lit_fiche(dossier, 7999) or {}
        verifie(f.get("nom"), "Outil test", "presence_ecrite : nom")
        verifie(f.get("port"), 7999, "presence_ecrite : port")
        verifie(f.get("pid"), os.getpid(), "presence_ecrite : pid")
        verifie(f.get("jeton"), a.jeton, "presence_ecrite : jeton")
        verifie(f.get("local"), False, "presence_ecrite : local")
        verifie(f.get("lance_par"), "", "presence_ecrite : lance_par vide par defaut")
        verifie(isinstance(f.get("debut"), str) and len(f["debut"]) == 19 and f["debut"][10] == "T", True,
                "presence_ecrite : debut AAAA-MM-JJTHH:MM:SS")
        verifie(sorted(f), sorted(["nom", "port", "pid", "debut", "jeton", "local", "lance_par"]),
                "presence_ecrite : exactement les 7 cles")
        verifie([n for n in os.listdir(os.path.join(dossier, "presence")) if n.endswith(".tmp")], [],
                "ecriture atomique : aucun .tmp restant")

        acces_web.Acces(7998, True, "x").annonce(False)
        verifie((lit_fiche(dossier, 7998) or {}).get("jeton", "absent"), None, "presence_locale_sans_jeton")
        verifie((lit_fiche(dossier, 7998) or {}).get("local"), True, "presence_locale : local vrai")

        os.environ["OUTILS_WLED_LANCE_PAR"] = "annuaire"
        acces_web.Acces(7997, True, "y").annonce(False)
        verifie((lit_fiche(dossier, 7997) or {}).get("lance_par"), "annuaire", "lance_par depuis l'environnement")
        os.environ.pop("OUTILS_WLED_LANCE_PAR")
        b = acces_web.Acces(7994, True, "w")
        b.presence_en_plus = {"nom": "intrus", "port": 1, "pid": 2, "env": "wled-x"}
        b.annonce(False)
        f = lit_fiche(dossier, 7994) or {}
        verifie((f.get("nom"), f.get("port"), f.get("pid"), f.get("env")), ("w", 7994, os.getpid(), "wled-x"),
                "presence_en_plus : ses cles s'ajoutent sans ecraser nom, port ni pid")

        a.efface_presence()
        verifie(lit_fiche(dossier, 7999), None, "efface_presence : fiche supprimee")
        a.efface_presence()                                   # deja absente : silencieux
        a.annonce(ouvrir=False)
        chemin = os.path.join(dossier, "presence", "7999.json")
        etrangere = dict(lit_fiche(dossier, 7999), pid=1)
        with open(chemin, "w", encoding="utf-8") as fh:
            json.dump(etrangere, fh)
        a.efface_presence()
        verifie((lit_fiche(dossier, 7999) or {}).get("pid"), 1, "efface_presence : fiche au pid etranger gardee")
        # Temoin : la meme fiche au NOTRE pid doit, elle, etre effacee (sinon le cas ci-dessus ne prouve rien).
        with open(chemin, "w", encoding="utf-8") as fh:
            json.dump(dict(etrangere, pid=os.getpid()), fh)
        a.efface_presence()
        verifie(lit_fiche(dossier, 7999), None, "TEMOIN : meme fiche au pid propre -> effacee")

        code = ("from outils_wled.commun import acces_web; acces_web.Acces(7996, True, 'sous-processus').annonce(False)")
        r = subprocess.run([sys.executable, "-c", code], cwd=RACINE, capture_output=True, text=True, timeout=30)
        verifie(r.returncode, 0, "sous-processus : sortie normale" + (f" ({r.stderr.strip()})" if r.returncode else ""))
        verifie(lit_fiche(dossier, 7996), None, "presence_sous_processus : atexit efface la fiche")
        # Temoin : la fiche existait bien pendant la vie du sous-processus.
        code2 = ("from outils_wled.commun import acces_web; import os; acces_web.Acces(7995, True, 'z').annonce(False); "
                 "print(os.path.exists(os.path.join(os.environ['OUTILS_WLED_DOSSIER'], 'presence', '7995.json')))")
        r = subprocess.run([sys.executable, "-c", code2], cwd=RACINE, capture_output=True, text=True, timeout=30)
        verifie(r.stdout.strip().splitlines()[-1:], ["True"], "TEMOIN sous-processus : fiche presente avant la sortie")
    finally:
        os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER_BANC
        os.environ.pop("OUTILS_WLED_LANCE_PAR", None)
        shutil.rmtree(dossier, ignore_errors=True)


def section_isolation_tasmota():
    """WLED et Tasmota peuvent tourner ensemble : variables, dossier, port et chemins propres a WLED."""
    base = tempfile.mkdtemp(prefix="banc_isolation_")
    anciens = {n: os.environ.get(n) for n in ("OUTILS_WLED_DOSSIER", "LOCALAPPDATA")}
    try:
        verifie(acces_web.VAR_JETON, "OUTILS_WLED_JETON", "variable du jeton propre a WLED")
        del os.environ["OUTILS_WLED_DOSSIER"]
        os.environ["LOCALAPPDATA"] = base
        verifie(acces_web.dossier_donnees(), Path(base) / "outils_wled", "dossier de donnees propre a WLED")
        verifie(acces_web.PORT_ANNUAIRE, 7810, "port de l'annuaire WLED")
        verifie("7600" in acces_barre.html("x", False) + acces_repli.service_worker("x"), False, "aucun port Tasmota")
        for module in (acces_web, acces_barre, acces_repli, acces_icone):
            verifie("outils_" + "tasmota" in Path(module.__file__).read_text(encoding="utf-8").lower(), False,
                    f"aucun chemin Tasmota ({module.__name__})")
    finally:
        for nom, valeur in anciens.items():
            if valeur is None:
                os.environ.pop(nom, None)
            else:
                os.environ[nom] = valeur
        shutil.rmtree(base, ignore_errors=True)


def principal():
    cas_presence()
    section_isolation_tasmota()
    cache_icones = tempfile.mkdtemp(prefix="icones_banc_")      # le cache disque des icones ne touche pas le vrai poste
    ancien = os.environ.get("OUTILS_WLED_DOSSIER")
    os.environ["OUTILS_WLED_DOSSIER"] = cache_icones
    acces = acces_web.Acces(0, False, "banc")
    srv = serveur(acces)
    port = acces.port
    ips = acces_web.ips_reseau()

    verifie(acces.hote, "0.0.0.0", "par defaut : ecoute sur tout le reseau")
    verifie(acces_web.Acces(7100, True).hote, "127.0.0.1", "--local : 127.0.0.1 seulement")
    verifie(acces_web.Acces(7100, True).liens_reseau(), [], "--local : aucun lien reseau")
    verifie(acces_web.est_local(("::ffff:127.0.0.1", 1)), True, "IPv4 projetee en IPv6 = ce PC")
    verifie(acces_web.est_local(("192.0.2.3", 1)), False, "IP du reseau = autre appareil")

    # -- ce PC : comme avant
    verifie(requete("127.0.0.1", port)[0], 200, "ce PC : page sans jeton")
    verifie(requete("127.0.0.1", port, "POST", "/x", {"Origin": f"http://127.0.0.1:{port}"})[0], 200,
            "ce PC : POST de meme origine")
    verifie(requete("127.0.0.1", port, "POST", "/x", {"Origin": f"http://evil.example:{port}",
                                                      "Host": f"evil.example:{port}"})[0], 403,
            "ce PC : origine etrangere refusee meme si Host concorde (DNS rebinding)")

    if not ips:
        print("SAUTE  autre appareil : aucune adresse reseau sur ce PC")
    else:
        ip = ips[0]
        verifie(requete(ip, port)[0], 403, f"autre appareil ({ip}) : page sans jeton refusee")
        verifie(requete(ip, port, chemin="/?jeton=faux")[0], 403, "autre appareil : mauvais jeton refuse")
        statut, entetes = requete(ip, port, chemin=f"/?a=1&jeton={acces.jeton}")
        verifie(statut, 303, "autre appareil : bon jeton -> redirection")
        verifie(entetes.get("Location"), "/?a=1", "... vers l'adresse sans jeton, autres parametres gardes")
        cookie = entetes.get("Set-Cookie", "")
        verifie(cookie.startswith(f"{acces.cookie}={acces.jeton};") and "HttpOnly" in cookie
                and "SameSite=Strict" in cookie, True, "... jeton pose en cookie HttpOnly SameSite=Strict")
        avec = {"Cookie": f"autre=1; {acces.cookie}={acces.jeton}"}
        verifie(requete(ip, port, entetes=avec)[0], 200, "autre appareil : page avec le cookie")
        verifie(requete(ip, port, "POST", "/x", dict(avec, Origin=f"http://{ip}:{port}"))[0], 200,
                "autre appareil : POST avec cookie, origine = hote vise")
        verifie(requete(ip, port, "POST", "/x", dict(avec, Origin="http://evil.example"))[0], 403,
                "autre appareil : POST d'une origine etrangere refuse")
        verifie(requete(ip, port, "POST", "/x")[0], 403, "autre appareil : POST sans jeton refuse")
        verifie(requete(ip, port, entetes={"Cookie": "jeton_1=" + acces.jeton})[0], 403,
                "autre appareil : cookie d'un autre outil (autre port) ignore")
        verifie(cas_refus(acces, ip, port), 4, "les 4 cas de refus")
        verifie(keep_alive_apres_refus(ip, port), "fermee", "HTTP/1.1 : POST refuse (corps non lu) -> connexion fermee")

        # Temoin : un controle qui laisse tout passer doit faire tomber les cas de refus.
        acces.controle = lambda handler: True
        verifie(cas_refus(acces, ip, port) < 4, True, "TEMOIN controle inactif : les refus tombent")
    srv.shutdown()

    # Jeton partage (annuaire -> outils) : le cookie d'un outil frere, de meme jeton, ouvre aussi cet outil.
    commun = "JetonCommunDeTest1234"
    os.environ[acces_web.VAR_JETON] = commun
    try:
        frere = acces_web.Acces(0, False, "frere")
        os.environ[acces_web.VAR_JETON] = "court"
        invalide = acces_web.Acces(0, True, "invalide")
    finally:
        os.environ.pop(acces_web.VAR_JETON, None)
    verifie((frere.partage, frere.jeton), (True, commun), "partage : jeton de l'environnement adopte")
    verifie(acces_web.VAR_JETON in os.environ, False, "partage : variable retiree de l'environnement (pas de fuite aux sous-processus)")
    verifie((invalide.partage, invalide.jeton != "court"), (False, True), "partage : jeton trop court ignore")
    verifie(acces_web.Acces(0, False, "seul").partage, False, "partage : sans variable, jeton propre")
    srv_f = serveur(frere)
    if ips:
        ip = ips[0]
        verifie(requete(ip, frere.port, entetes={"Cookie": f"jeton_7980={commun}"})[0], 200,
                "partage : cookie d'un outil frere (meme jeton) accepte")
        verifie(requete(ip, frere.port, entetes={"Cookie": f"jeton_7980=faux; {frere.cookie}={commun}"})[0], 200,
                "partage : un cookie frere invalide ne cache pas le bon")
        verifie(requete(ip, frere.port, entetes={"Cookie": "jeton_7980=faux"})[0], 403,
                "partage : cookie frere au mauvais jeton refuse")
        verifie(requete(ip, frere.port, entetes={"Cookie": f"autre_7980={commun}"})[0], 403,
                "partage : cookie sans le prefixe jeton_ refuse")
        # Temoin : sans partage, le meme cookie frere est refuse (c'est le cas du jeton propre a chaque outil).
        solo = acces_web.Acces(0, False, "solo")
        solo.jeton = commun
        srv_s = serveur(solo)
        verifie(requete(ip, solo.port, entetes={"Cookie": f"jeton_7980={commun}"})[0], 403,
                "TEMOIN sans partage : cookie frere refuse")
        srv_s.shutdown()
    srv_f.shutdown()
    verifie(("!true&&" in frere.habille("<head></head><body></body>"), "!false&&" in acces_web.Acces(0, True, "x").habille(
        "<head></head><body></body>")), (True, True), "habille : la barre sait si le jeton est partage")

    # Routes publiques du manifeste et de l'icone (sans jeton, y compris depuis un autre appareil simule : ici ce PC).
    for taille_p, maskable_p in acces_web.ICONES_PNG.values():     # prechauffe : 1er dessin = plusieurs s, delai des requetes du banc = 5 s
        acces_icone.png(taille_p, maskable_p)
    acces_s = acces_web.Acces(0, True, "Outil test")
    srv2 = serveur(acces_s)
    for chemin, genre in (("/manifest.webmanifest", "application/manifest+json"), ("/icone.svg", "image/svg+xml"),
                          ("/sw.js", "text/javascript; charset=utf-8"), ("/icone-192.png", "image/png"),
                          ("/icone-512.png", "image/png"), ("/icone-maskable.png", "image/png")):
        st, ent = requete("127.0.0.1", acces_s.port, "GET", chemin)
        verifie((st, ent.get("Content-Type")), (200, genre), f"route {chemin}")
    st, _ = requete("127.0.0.1", acces_s.port, "POST", "/icone.svg")
    verifie(st, 200, "POST /icone.svg : pas servi comme statique (passe au gestionnaire)")
    # Temoin : sans _statique, le manifeste n'est plus servi comme tel (le test des routes doit alors tomber).
    acces_s._statique = lambda handler: False
    st, ent = requete("127.0.0.1", acces_s.port, "GET", "/manifest.webmanifest")
    verifie(ent.get("Content-Type") == "application/manifest+json", False, "TEMOIN _statique inactif : plus de manifeste")
    srv2.shutdown()

    # Icones PNG du manifeste : PNG valide (signature, taille, CRC de chaque morceau, donnees), coin transparent sauf maskable.
    import struct
    import zlib
    SIGNATURE_PNG = bytes.fromhex("89504e470d0a1a0a")
    for taille, maskable in ((192, False), (512, True)):
        brut = acces_icone.png(taille, maskable)
        pos, morceaux, idat = 8, {}, b""
        while pos < len(brut):
            n, genre = struct.unpack(">I4s", brut[pos:pos + 8])
            donnees = brut[pos + 8:pos + 8 + n]
            verifie(zlib.crc32(genre + donnees) & 0xFFFFFFFF, struct.unpack(">I", brut[pos + 8 + n:pos + 12 + n])[0],
                    f"png {taille} : CRC de {genre.decode()}")
            morceaux[genre] = donnees
            idat += donnees if genre == b"IDAT" else b""
            pos += 12 + n
        verifie((brut[:8], struct.unpack(">II", morceaux[b"IHDR"][:8])), (SIGNATURE_PNG, (taille, taille)),
                f"png {taille} : signature et dimensions")
        pixels = zlib.decompress(idat)
        verifie(len(pixels), taille * (taille * 4 + 1), f"png {taille} : donnees completes")
        verifie(pixels[1 + 3], 255 if maskable else 0, f"png {taille} : coin " + ("plein (maskable)" if maskable else "transparent"))
    verifie(acces_icone.png(192, False) is acces_icone.png(192, False), True, "png : resultat garde en memoire")
    fichier = acces_icone._fichier(192, False)
    verifie(fichier.is_file() and fichier.read_bytes() == acces_icone.png(192, False), True, "png : ecrit dans le cache disque")
    acces_icone.png.cache_clear()
    acces_icone._dessine.cache_clear()
    verifie(acces_icone.png(192, False) == fichier.read_bytes(), True, "png : relu depuis le disque (sans redessiner)")
    acces_icone.png.cache_clear()
    acces_icone._dessine.cache_clear()
    fichier.write_bytes(fichier.read_bytes()[:50])                      # fichier tronque : redessine et repare
    verifie(acces_icone.png(192, False)[-12:] == acces_icone.FIN_PNG and fichier.stat().st_size > 100, True,
            "png : cache tronque -> redessine et reecrit")
    verifie(len(json.loads(acces_web.Acces(0, True, "m").manifeste())["icons"]), 4, "manifeste : svg + 3 png")

    # Outil survivant a un redemarrage de l'annuaire : garde son jeton, accepte aussi le jeton courant publie par
    # l'annuaire (fichier jeton_commun.json) tant que le PID de l'annuaire vit ; jamais un outil lance a la main.
    ancien_jeton = "AncienJetonDeLOutilSurvivant1"
    nouveau_jeton = "NouveauJetonDeLAnnuaire12345"
    os.environ[acces_web.VAR_JETON] = ancien_jeton
    try:
        survivant = acces_web.Acces(0, False, "survivant")
    finally:
        os.environ.pop(acces_web.VAR_JETON, None)
    manuel = acces_web.Acces(0, False, "manuel")                       # lance a la main : pas de partage
    annuaire = acces_web.Acces(0, True, "annuaire")
    annuaire.jeton = nouveau_jeton
    fichier = annuaire.fichier_jeton_commun()
    srv_v, srv_m = serveur(survivant), serveur(manuel)
    if ips:
        ip = ips[0]
        cookie_n = {"Cookie": f"jeton_7810={nouveau_jeton}"}
        verifie(requete(ip, survivant.port, entetes=cookie_n)[0], 403, "survivant : sans fichier publie, nouveau jeton refuse")
        annuaire.publie_jeton_commun()
        verifie(fichier.is_file(), True, "annuaire : jeton commun publie")
        verifie(requete(ip, survivant.port, entetes=cookie_n)[0], 200, "survivant : jeton courant de l'annuaire accepte")
        verifie(requete(ip, survivant.port, entetes={"Cookie": f"jeton_{survivant.port}={ancien_jeton}"})[0], 200,
                "survivant : son ancien jeton marche toujours")
        verifie(requete(ip, survivant.port, entetes={"Cookie": "jeton_7810=autre-jeton-faux-1234567"})[0], 403,
                "survivant : jeton quelconque refuse")
        verifie(requete(ip, manuel.port, entetes=cookie_n)[0], 403, "TEMOIN outil lance a la main : jeton de l'annuaire refuse")
        statut, entetes = requete(ip, survivant.port, chemin=f"/?jeton={nouveau_jeton}")
        verifie((statut, "HttpOnly" in entetes.get("Set-Cookie", "")), (303, True), "survivant : ?jeton= courant -> cookie")
        fichier.write_text(json.dumps({"jeton": nouveau_jeton, "pid": 99999999}), encoding="utf-8")
        verifie(requete(ip, survivant.port, entetes=cookie_n)[0], 403, "annuaire arrete (PID mort) : jeton refuse")
        fichier.write_text(json.dumps({"jeton": "court", "pid": os.getpid()}), encoding="utf-8")
        verifie(requete(ip, survivant.port, entetes={"Cookie": "jeton_7810=court"})[0], 403, "fichier au jeton trop court ignore")
        fichier.write_text("pas du json", encoding="utf-8")
        verifie(requete(ip, survivant.port, entetes=cookie_n)[0], 403, "fichier illisible ignore")
    # L'annuaire (emetteur) accepte le cookie d'un outil frere portant son jeton : la barre « Annuaire » d'un outil
    # ouvert depuis un autre appareil mene a l'annuaire sans nouveau lien (partage = True pose par annuaire_outils).
    annuaire.partage = True
    annuaire.hote = "0.0.0.0"
    srv_a = serveur(annuaire)
    if ips:
        verifie(requete(ips[0], annuaire.port, entetes={"Cookie": f"jeton_7980={nouveau_jeton}"})[0], 200,
                "annuaire : cookie d'un outil frere (jeton commun) accepte")
        verifie(requete(ips[0], annuaire.port, entetes={"Cookie": "jeton_7980=jeton-inconnu-de-lannuaire"})[0], 403,
                "annuaire : cookie d'un outil au mauvais jeton refuse")
    srv_a.shutdown()
    annuaire._efface_jeton_commun()
    srv_v.shutdown()
    srv_m.shutdown()

    # Barre commune : /_barre.json derriere le controle d'acces ; outils vivants d'apres les fiches de presence.
    # Registre simule (le vrai, outils_wled.annuaire.annuaire_registre, arrive avec le lanceur) : seuls les champs lus.
    presence = acces_web.dossier_presence()
    vrai_registre = sys.modules.get(REGISTRE)
    sys.modules[REGISTRE] = None                          # import impossible : registre absent
    verifie(acces_barre.outils_vivants(), [], "barre : registre absent -> aucun outil, sans planter")

    def casse(nom):
        raise ModuleNotFoundError("No module named 'autre'", name="autre")     # import interne du registre manquant
    vrai_importlib, acces_barre.importlib = acces_barre.importlib, types.SimpleNamespace(import_module=casse)
    try:
        acces_barre.outils_vivants()
        leve = None
    except ModuleNotFoundError as e:
        leve = e.name
    finally:
        acces_barre.importlib = vrai_importlib
    verifie(leve, "autre", "barre : registre present mais casse -> l'erreur remonte (pas de barre vide)")
    nom_tapp, nom_build = "Controle WLED", "Build WLED"
    sys.modules[REGISTRE] = types.SimpleNamespace(OUTILS=[
        types.SimpleNamespace(id="build", nom="Build", nom_acces=nom_build, route_occupe="/occupe"),
        types.SimpleNamespace(id="controle", nom="Controle", nom_acces=nom_tapp, route_occupe=None)])

    class Occupe(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            corps = b'{"en_cours": true}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)
    occupe = ThreadingHTTPServer(("127.0.0.1", 0), Occupe)
    Thread(target=occupe.serve_forever, daemon=True).start()
    (presence / "1.json").write_text(json.dumps({"nom": nom_tapp, "port": 7980, "pid": os.getpid()}), encoding="utf-8")
    (presence / "2.json").write_text(json.dumps({"nom": nom_build, "port": occupe.server_address[1], "pid": os.getpid()}),
                                     encoding="utf-8")
    (presence / "3.json").write_text(json.dumps({"nom": nom_tapp, "port": 7981, "pid": 99999999}), encoding="utf-8")
    (presence / "4.json").write_text(json.dumps({"nom": "Outil inconnu", "port": 7982, "pid": os.getpid()}), encoding="utf-8")
    (presence / "5.json").write_text("illisible", encoding="utf-8")
    vivants = acces_barre.outils_vivants()
    verifie([(v["id"], v["port"], v["occupe"]) for v in vivants],
            [("build", occupe.server_address[1], True), ("controle", 7980, False)],
            "barre : outils vivants dans l'ordre du registre, occupe d'apres route_occupe (PID mort, inconnu, illisible ignores)")
    barre = acces_web.Acces(0, False, "barre")
    srv_b = serveur(barre)
    statut, entetes = requete("127.0.0.1", barre.port, chemin="/_barre.json")
    verifie((statut, entetes.get("Content-Type")), (200, "application/json; charset=utf-8"), "/_barre.json : ce PC")
    if ips:
        verifie(requete(ips[0], barre.port, chemin="/_barre.json")[0], 403, "/_barre.json : autre appareil sans jeton refuse")
        verifie(requete(ips[0], barre.port, chemin="/_barre.json", entetes={"Cookie": f"{barre.cookie}={barre.jeton}"})[0], 200,
                "/_barre.json : autre appareil avec jeton")
    verifie(requete("127.0.0.1", barre.port, "POST", "/_barre.json")[0], 200, "/_barre.json : POST non intercepte (gestionnaire de l'outil)")
    srv_b.shutdown()
    occupe.shutdown()
    for n in range(1, 6):
        (presence / f"{n}.json").unlink(missing_ok=True)
    if vrai_registre is None:
        sys.modules.pop(REGISTRE, None)
    else:
        sys.modules[REGISTRE] = vrai_registre

    # Habillage : manifeste, icone, theme-color, barre de retour ; idempotent ; page sans </head> intacte.
    a = acces_web.Acces(7999, True, "Outil test")
    h = a.habille("<html><head></head><body><p>x</p></body></html>")
    verifie(all(m in h for m in ("manifest.webmanifest", "theme-color", "barre-outils")), True, "habille : ajouts")
    verifie(a.habille(h), h, "habille : idempotent")
    verifie(a.habille("<p>x</p>"), "<p>x</p>", "habille : page sans </head> intacte")
    verifie(json.loads(a.manifeste())["name"], "Outil test", "manifeste : nom")

    if ancien is None:
        os.environ.pop("OUTILS_WLED_DOSSIER", None)
    else:
        os.environ["OUTILS_WLED_DOSSIER"] = ancien
    shutil.rmtree(cache_icones, ignore_errors=True)
    shutil.rmtree(DOSSIER_BANC, ignore_errors=True)
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(principal())
