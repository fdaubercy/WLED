"""Aides des bancs de la serie d'actions (test_build_serie*.py) : depot d'essai, faux pio, faux module, attente de fin.

Pas de test_ en tete du nom : test_tout ne lance pas ce fichier. Importe AVANT tout autre module du paquet : il pose
OUTILS_WLED_DOSSIER sur un dossier temporaire (le faux module charge acces_web). Aucun vrai pio, aucun vrai module, aucun port COM.
"""
import atexit
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

DONNEES = tempfile.mkdtemp(prefix="banc_serie_donnees_")
os.environ["OUTILS_WLED_DOSSIER"] = DONNEES
atexit.register(shutil.rmtree, DONNEES, ignore_errors=True)

from outils_wled.commun import acces_web  # noqa: E402
from outils_wled.outils.build import build_http, build_serie  # noqa: E402
from outils_wled.outils.faux_module import faux_module, faux_module_routes  # noqa: E402
from outils_wled.tests import faux_pio  # noqa: E402
from outils_wled.tests.aide_firmware import binaire  # noqa: E402

build_http.ATTENTE_PIN = 0.05       # le faux module n'impose pas le delai de 3 s entre deux saisies du PIN
FAUX_PIO = str(Path(faux_pio.__file__).resolve())
RELEASE = "ESP32-S3_16MB_opi"
RETOUR = (3.0, 0.8, 0.05)           # delai total, attente minimale, intervalle de l'attente du retour (s)
ECHECS = []
INI = "[platformio]\nextra_configs = platformio_wled_cenv.ini\n\n[env]\nboard = esp32dev\n"
CENV = "".join(f"[env:{nom}]\nbuild_flags = {flags}\n\n" for nom, flags in (
    ("wled-a", '-D WLED_RELEASE_NAME=\\"ESP32-S3_16MB_opi\\"'), ("wled-b", '-D WLED_RELEASE_NAME=\\"ESP32-S3_16MB_opi\\"'),
    ("wled-c", '-D WLED_RELEASE_NAME=\\"ESP32-S3_16MB_opi\\"'), ("wled-sans-ota", "-D WLED_DISABLE_OTA")))


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def termine(ecrit=print):
    ecrit()
    ecrit("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s) : {ECHECS}")
    return 0 if not ECHECS else 1


def lance_bancs(*essais):
    for essai in essais:
        try:
            essai()
        except Exception as erreur:        # un essai qui plante est un echec, les suivants tournent
            verifie(f"{type(erreur).__name__}: {erreur}", "", f"{essai.__name__} : exception")
    return termine()


def de_type(evenements, type_, env=None):
    return [e for e in evenements if e["type"] == type_ and (env is None or e["env"] == env)]


def fin_env(evenements, env):
    """Le dernier fin_env de l'env (une serie relancee garde les evenements des lancements precedents)."""
    return de_type(evenements, "fin_env", env)[-1]


def vivant(pid):
    sortie = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
    return str(pid) in sortie.split()


def attend_mort(pid, limite_s=5.0):
    fin = time.monotonic() + limite_s
    while vivant(pid) and time.monotonic() < fin:
        time.sleep(0.1)
    return not vivant(pid)


def attend(condition, limite_s=20.0):
    """Vrai des que `condition()` l'est (sondage toutes les 20 ms), faux a la limite."""
    fin = time.monotonic() + limite_s
    while not condition():
        if time.monotonic() > fin:
            return False
        time.sleep(0.02)
    return True


class Banc:
    """Depot d'essai (platformio.ini, envs wled-a, wled-b, wled-c, wled-sans-ota), dossiers de donnees et de sauvegardes
    temporaires, faux pio ; en sortant : arret immediat des series, petits-fils du faux pio tues, dossiers effaces."""

    def __enter__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="banc_serie_"))
        self.depot, self.donnees, self.sauvegardes = (self.tmp / nom for nom in ("depot", "donnees", "sauvegardes"))
        self.depot.mkdir()
        (self.depot / "platformio.ini").write_text(INI, encoding="utf-8")
        (self.depot / "platformio_wled_cenv.ini").write_text(CENV, encoding="utf-8")
        self.journal, self.chemin_scenario, self.series = self.tmp / "journal.jsonl", self.tmp / "scenario.json", []
        os.environ[faux_pio.VAR_JOURNAL], os.environ[faux_pio.VAR_SCENARIO] = str(self.journal), str(self.chemin_scenario)
        self.scenario({})
        return self

    def __exit__(self, *_):
        for serie in self.series:
            serie.arrete(True)
            attend(lambda: not serie.en_cours(), 10.0)
        for pid in self.petits_fils():
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        for variable in (faux_pio.VAR_JOURNAL, faux_pio.VAR_SCENARIO):
            os.environ.pop(variable, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def scenario(self, scenario):
        self.chemin_scenario.write_text(json.dumps(scenario), encoding="utf-8")

    def _lignes_journal(self):
        return [json.loads(x) for x in self.journal.read_text(encoding="utf-8").splitlines()] if self.journal.is_file() else []

    def debuts(self):
        """Enregistrement « debut » de chaque appel du faux pio (arguments, variables heritees, cwd), dans l'ordre."""
        return [x for x in self._lignes_journal() if x["type"] == "debut"]

    def appels(self):
        return [x["argv"] for x in self.debuts()]

    def petits_fils(self):
        return [x["pid"] for x in self._lignes_journal() if x["type"] == "petit_fils"]

    def serie(self, **kw):
        kw = {"pio": FAUX_PIO, "builds": lambda: [], "port_libre": lambda port: "libre", "retour": RETOUR,
              "dossier_sauvegardes": self.sauvegardes, **kw}
        serie = build_serie.Serie(self.depot, self.donnees, **kw)
        self.series.append(serie)
        return serie

    def firmware(self, env, release=RELEASE):
        """firmware.bin d'essai de .pio/build/<env>/ (release None : sans metadonnees)."""
        dossier = self.depot / ".pio" / "build" / env
        dossier.mkdir(parents=True, exist_ok=True)
        (dossier / "firmware.bin").write_bytes(binaire(release))

    def lance(self, serie, lignes, actions, limite_s=60.0, **kw):
        """Lance la serie, attend sa fin, rend tous ses evenements."""
        serie.lance(lignes, actions, **kw)
        return self.attend(serie, limite_s)

    def attend(self, serie, limite_s=60.0):
        if not attend(lambda: not serie.en_cours(), limite_s):
            serie.arrete(True)
            raise TimeoutError("la serie ne finit pas")
        return serie.depuis(0, 0)


@contextlib.contextmanager
def module(controle=None, **etat):
    """Faux module sur 127.0.0.1:0 dans un fil, demarre il y a 100 s ; rend ("127.0.0.1:port", etat)."""
    complet = {"nom": "Faux WLED", "mac": "0a0b0c0d0e0f", "temps_reel": False, "noeuds": [], "coupure": 0.3, "release": RELEASE,
               "demarre_a": time.monotonic() - 100}
    complet.update(etat)
    acces = acces_web.Acces(0, True, "faux module WLED")
    if controle:
        acces.controle = controle
    srv = ThreadingHTTPServer(("127.0.0.1", 0), faux_module.fabrique_gestionnaire(complet, acces))
    threading.Thread(target=srv.serve_forever, args=(0.05,), daemon=True).start()
    try:
        yield f"127.0.0.1:{srv.server_address[1]}", complet
    finally:
        srv.shutdown()
        srv.server_close()


@contextlib.contextmanager
def au_flash(banc, rappel):
    """Appelle `rappel()` (un fil) des que le faux pio recoit une cible d'envoi : le vrai module redemarre apres esptool."""
    arret = threading.Event()

    def surveille():
        while not arret.wait(0.02):
            if any(cible in argv for argv in banc.appels() for cible in ("upload", "erase_upload")):
                rappel()
                return

    fil = threading.Thread(target=surveille, daemon=True)
    fil.start()
    try:
        yield
    finally:
        arret.set()
        fil.join(5)


def redemarre(etat, release=RELEASE):
    return lambda: faux_module_routes.redemarre(etat, release)
