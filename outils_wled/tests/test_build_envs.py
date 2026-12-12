"""Banc de outils_wled.outils.build.build_envs (envs du cenv, ports COM, builds en cours). Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_build_envs
Depots d'essai temporaires (platformio.ini, un override, un cenv, modules.json) ; le vrai depot sert de preuve pour les trois
envs du fork. pyserial est remplace par de faux modules dans sys.modules (le vrai port n'est jamais ouvert). Les lignes de
commande des processus viennent du banc : la vraie requete CIM (environ 49 s mesurees) n'est jamais lancee ici.
Adresses : plage de documentation 192.0.2.x seulement.
"""
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

from outils_wled.outils.build import build_envs
from outils_wled.outils.build.build_envs import Env

RACINE = Path(__file__).resolve().parents[2]
ECHECS = []
ABSENT = object()

PLATFORMIO_INI = r"""[platformio]
default_envs = parent_a
extra_configs =
  platformio_override.ini
  platformio_absent.ini  ;; fichier qui n'existe pas : ignore
  platformio_wled_cenv.ini

[common]
build_flags = -D BASE_COMMUN=1  # commentaire

[base_s3]
build_flags = -D BASE_S3=1
upload_port = COM4

[env]
monitor_speed = 115200

[env:parent_a]
build_flags = ${common.build_flags} -D WLED_RELEASE_NAME=\"PARENT_A\" #-D WLED_DISABLE_OTA
upload_port = COM3

[env:parent_off]
build_flags = ${common.build_flags} -D WLED_RELEASE_NAME=\"PARENT_OFF\"
  -D WLED_DISABLE_OTA
  -DAUTRE=1
"""
OVERRIDE_INI = """[platformio]
default_envs = cenv-a

[env:cenv-a]
upload_port = COM9

[env:solo-override]
board = esp32dev
"""
CENV_INI = r"""; commentaire de tete
[env:cenv-a]
extends = env:parent_a
upload_port = COM7  ; port par cable
build_flags = ${env:parent_a.build_flags}
  -D WLED_CARTE_A

[env:cenv-b]
extends = env:parent_off
build_flags = ${env:parent_off.build_flags} -D WLED_CARTE_B

[env:cenv-c]
extends = base_s3, env:parent_a
build_flags = -D WLED_CARTE_C

[env:cenv-d]
extends = env:parent_a
upload_port = /dev/ttyUSB0
build_flags = ${env:parent_a.build_flags} -DWLED_RELEASE_NAME=\"DERNIER\"
"""
MODULES = [
    {"nom": "Module A", "env": "cenv-a", "mdns": "", "ip": "192.0.2.11", "mac": "", "projet": ""},
    {"nom": "Module B", "env": "cenv-b", "mdns": "", "ip": "", "mac": "", "projet": ""},
    {"nom": "Module libre", "env": "", "mdns": "", "ip": "192.0.2.12", "mac": "", "projet": ""},
]
LIMITES_INI = r"""[platformio]
extra_configs = platformio_wled_cenv.ini
  extra/*.ini

[env]
upload_port = COM2

[env:base]
build_flags = ${env:base.build_flags}

[env:b1]
extends = env:b2

[env:b2]
extends = env:b1
"""
LIMITES_CENV = r"""[env:x]
extends = env:b1

[env:y]
extends = env:base
upload_port = COM5
build_flags = ${env:y.build_flags} -D WLED_RELEASE_NAME=\"BOUCLE\"
"""


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def ecrit(racine, nom, texte, encodage="utf-8"):
    chemin = Path(racine) / nom
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(texte.encode(encodage))      # en octets : pas de CRLF ajoute par Windows
    return chemin


@contextlib.contextmanager
def modules_remplaces(remplacements):
    """sys.modules[nom] = module, ou None pour masquer (l'import leve alors ImportError) ; restaure en sortie."""
    avant = {nom: sys.modules.get(nom, ABSENT) for nom in remplacements}
    sys.modules.update(remplacements)
    try:
        yield
    finally:
        for nom, ancien in avant.items():
            if ancien is ABSENT:
                sys.modules.pop(nom, None)
            else:
                sys.modules[nom] = ancien


NOMS_SERIAL = ("serial", "serial.tools", "serial.tools.list_ports")


def sans_pyserial():
    return modules_remplaces({nom: None for nom in NOMS_SERIAL})


def faux_pyserial(ports, erreur_ouverture=None):
    """Faux pyserial. ports = [(device, description, vid)] ; `erreur_ouverture` : texte d'une SerialException a l'ouverture.

    Rend (contexte, trace) ; trace consigne l'etat de dtr/rts AU MOMENT de l'ouverture (un reset de l'ESP32 vient de la)."""
    trace = {"a_l_ouverture": None, "ouvertures": 0, "fermetures": 0}

    class SerialException(Exception):
        pass

    class Serial:
        def __init__(self):
            self.port, self.dtr, self.rts = None, True, True

        def open(self):
            trace["ouvertures"] += 1
            trace["a_l_ouverture"] = (self.port, self.dtr, self.rts)
            if erreur_ouverture:
                raise SerialException(erreur_ouverture)

        def close(self):
            trace["fermetures"] += 1

    serial = types.ModuleType("serial")
    outils = types.ModuleType("serial.tools")
    liste = types.ModuleType("serial.tools.list_ports")
    serial.Serial, serial.SerialException, serial.tools = Serial, SerialException, outils
    outils.list_ports = liste
    liste.comports = lambda: [types.SimpleNamespace(device=d, description=desc, vid=vid) for d, desc, vid in ports]
    return modules_remplaces(dict(zip(NOMS_SERIAL, (serial, outils, liste)))), trace


def teste_envs_du_depot_d_essai(depot):
    ecrit(depot, "platformio.ini", PLATFORMIO_INI)
    ecrit(depot, "platformio_override.ini", OVERRIDE_INI.replace("\n", "\r\n"), "utf-8-sig")     # CRLF et BOM tolerés
    ecrit(depot, "platformio_wled_cenv.ini", CENV_INI)
    modules = ecrit(depot, "outils_wled/modules.json", json.dumps(MODULES))
    par_nom = {e.nom: e for e in build_envs.liste_envs(depot)}

    verifie(sorted(par_nom), ["cenv-a", "cenv-b", "cenv-c", "cenv-d"],
            "liste_envs : seulement les envs du cenv (ni parents, ni override)")
    verifie(par_nom.get("cenv-a"), Env("cenv-a", "PARENT_A", True, "COM7", "Module A", "192.0.2.11"),
            "cenv-a : release du parent par ${env:...}, commentaire # ignore, port du cenv (plus tard que l'override), module et IP")
    verifie(par_nom.get("cenv-b"), Env("cenv-b", "PARENT_OFF", False, "", "Module B", ""),
            "cenv-b : WLED_DISABLE_OTA sur ligne de continuation, pas de port, module sans IP")
    verifie(par_nom.get("cenv-c"), Env("cenv-c", "Custom", True, "COM3", "", ""),
            "cenv-c : sans release, « Custom » ; extends multiple, le dernier cite (parent_a) l'emporte sur base_s3 ; sans module")
    verifie(par_nom.get("cenv-d"), Env("cenv-d", "DERNIER", True, "", "", ""),
            "cenv-d : derniere release (-DWLED_RELEASE_NAME colle) ; upload_port qui n'est pas un COMn : vide")

    verifie(build_envs.liste_envs(depot, modules), build_envs.liste_envs(depot),
            "modules_json absent : outils_wled/modules.json du depot")
    autre = ecrit(depot, "autre.json", json.dumps([{**MODULES[1], "nom": "Autre", "env": "cenv-c"}]))
    ailleurs = {e.nom: (e.module, e.ip_liste) for e in build_envs.liste_envs(depot, autre)}
    verifie([ailleurs.get("cenv-b"), ailleurs.get("cenv-c")], [("", ""), ("Autre", "")], "modules_json fourni : lu a la place du defaut")
    ecrit(depot, "casse.json", "pas du json")
    casse = build_envs.liste_envs(depot, depot / "casse.json")
    verifie([(e.nom, e.module) for e in casse], [("cenv-a", ""), ("cenv-b", ""), ("cenv-c", ""), ("cenv-d", "")],
            "modules.json illisible : les envs restent listes, sans module")
    verifie({e.module for e in build_envs.liste_envs(depot, depot / "absent.json")}, {""}, "modules.json absent : sans module")

    verifie(build_envs.noms_envs(depot),
            {"parent_a", "parent_off", "cenv-a", "cenv-b", "cenv-c", "cenv-d", "solo-override"},
            "noms_envs : tous les envs des .ini charges, sans prefixe env: ni sections [common] [env] [base_s3]")
    verifie(modules.read_bytes(), json.dumps(MODULES).encode("utf-8"), "modules.json du depot d'essai non modifie")


def teste_limites(depot):
    verifie((build_envs.liste_envs(depot), build_envs.noms_envs(depot)), ([], set()), "depot sans platformio.ini : rien, sans erreur")
    ecrit(depot, "platformio.ini", "ligne sans section\n[platformio]\n")
    try:
        build_envs.liste_envs(depot)
        message = None
    except ValueError as erreur:
        message = str(erreur)
    verifie(message and message.startswith("platformio.ini illisible"), True, "ini sans en-tete de section : ValueError au message lisible")
    ecrit(depot, "platformio.ini", LIMITES_INI)
    ecrit(depot, "platformio_wled_cenv.ini", LIMITES_CENV)
    ecrit(depot, "extra/globbe.ini", "[env:globbe]\nboard = esp32dev\n")
    verifie(build_envs.liste_envs(depot), [Env("x", "Custom", True, "COM2", "", ""), Env("y", "BOUCLE", True, "COM5", "", "")],
            "boucles d'extends et auto-reference sans blocage ; [env] fournit upload_port ; release posee apres ${env:y...}")
    verifie(build_envs.noms_envs(depot), {"base", "b1", "b2", "x", "y", "globbe"}, "extra_configs : motif glob suivi")


def teste_vrai_depot():
    par_nom = {e.nom: e for e in build_envs.liste_envs(RACINE)}
    connus = {"wled-esp32-cuisine": "ESP32", "wled-s3-N16R8": "ESP32-S3_16MB_opi", "wled-waveshare-s3-rs485": "ESP32-S3_16MB_opi"}
    # inclusion : un env ajoute au fork par une autre session (wled-esp32-tv) ne casse pas ce banc
    verifie(sorted(set(connus) - set(par_nom)), [], "vrai depot : les envs connus du fork sont listes")
    verifie({n: par_nom[n].release for n in connus if n in par_nom}, connus, "vrai depot : releases")
    verifie({e.ota for e in par_nom.values()}, {True}, "vrai depot : OTA possible partout")
    fiches = json.loads((RACINE / "outils_wled" / "modules.json").read_text(encoding="utf-8"))      # le nom de la fiche est celui de l'utilisateur
    fiche = next((f for f in fiches if f["env"] == "wled-esp32-cuisine"), None)
    verifie((fiche is not None, getattr(par_nom.get("wled-esp32-cuisine"), "module", None) == (fiche or {}).get("nom")), (True, True),
            "vrai depot : une fiche porte l'env de la cuisine et l'Env en reprend le nom")
    noms = build_envs.noms_envs(RACINE)
    verifie(noms >= set(par_nom) | {"esp32dev", "esp32s3dev_16MB_opi", "esp01_1m_full"} and "tasmota32" not in noms, True,
            "vrai depot : noms_envs reprend platformio.ini et le cenv")


def teste_ports():
    ports = [("COM10", "Port serie 10", None), ("COM3", "Port serie Bluetooth", None), ("COM11", "USB-SERIAL CH340", 0x1A86),
             ("COM4", "CP210x", 0x10C4)]
    contexte, _ = faux_pyserial(ports)
    with contexte:
        verifie(build_envs.liste_ports(),
                [{"port": "COM4", "description": "CP210x"}, {"port": "COM11", "description": "USB-SERIAL CH340"},
                 {"port": "COM3", "description": "Port serie Bluetooth"}, {"port": "COM10", "description": "Port serie 10"}],
                "liste_ports : USB d'abord, puis les autres, chacun par numero (COM4 avant COM11, COM3 avant COM10)")
    with sans_pyserial():
        verifie(build_envs.liste_ports(), [], "liste_ports sans pyserial : []")
        verifie(build_envs.port_libre("COM3"), "inconnu", "port_libre sans pyserial : inconnu")
    contexte, trace = faux_pyserial(ports)
    with contexte:
        verifie(build_envs.port_libre("COM3"), "libre", "port_libre : port ouvrable = libre")
        verifie((trace["a_l_ouverture"], trace["ouvertures"], trace["fermetures"]), (("COM3", False, False), 1, 1),
                "port_libre : ouvert avec dtr=False et rts=False (pas de reset de l'ESP32), puis ferme")
        verifie(build_envs.port_libre("com11"), "libre", "port_libre : casse du nom sans effet")
        trace["ouvertures"] = 0
        verifie((build_envs.port_libre("COM9"), trace["ouvertures"]), ("absent", 0), "port_libre : port non liste = absent, sans ouverture")
    contexte, trace = faux_pyserial(ports, "could not open port 'COM3': PermissionError(13, 'Acces refuse.', None, 5)")
    with contexte:
        verifie((build_envs.port_libre("COM3"), trace["fermetures"]), ("tenu", 0), "port_libre : acces refuse = tenu")
    contexte, _ = faux_pyserial(ports, "could not open port 'COM3': FileNotFoundError(2, 'introuvable', None, 2)")
    with contexte:
        verifie(build_envs.port_libre("COM3"), "absent", "port_libre : port disparu entre la liste et l'ouverture = absent")
    verifie(all(set(p) == {"port", "description"} for p in build_envs.liste_ports()), True, "vrai pyserial (ou absent) : forme de liste_ports")
    verifie(build_envs.port_libre("COM999") in ("absent", "inconnu"), True, "vrai pyserial (ou absent) : COM999 n'existe pas")
    contexte, trace = faux_pyserial(ports)
    with contexte:
        sys.modules["serial.tools.list_ports"].comports = leve(OSError("pilote en panne"))
        verifie((build_envs.port_libre("COM3"), build_envs.liste_ports(), trace["ouvertures"]), ("inconnu", [], 0),
                "comports() en OSError : port_libre inconnu (comme liste_ports : []), sans ouverture")


def fabrique_processus(*lignes):
    """Faux `processus` : une ligne seule devient (pid, ppid, ligne) sans parente avec ce processus ; un tuple passe tel quel."""
    return lambda: [(1000 + i, 1, ligne) if isinstance(ligne, str) else ligne for i, ligne in enumerate(lignes)]


def erreur_de(appel):
    try:
        appel()
    except Exception as erreur:
        return erreur
    return None


def faux_lance(code=0, sortie="", erreur=None):
    """Faux subprocess.run de _processus_cim : rend (code, sortie) ou leve `erreur` ; .appels garde (commande, options)."""
    def lance(commande, **options):
        lance.appels.append((commande, options))
        if erreur:
            raise erreur
        return types.SimpleNamespace(returncode=code, stdout=sortie)
    lance.appels = []
    return lance


def leve(erreur):
    def processus():
        raise erreur
    return processus


PIO = r'"C:\Users\essai\.platformio\penv\Scripts\pio.exe"'
NOMS = {"wled-esp32-cuisine", "wled-s3-N16R8", "esp32dev"}


def builds(*lignes):
    return build_envs.builds_wled(NOMS, fabrique_processus(*lignes))


def teste_builds():
    pio, noms = PIO, NOMS
    autre = r'C:\Users\essai\AppData\Local\Programs\Python\python.exe -m outils_wled.tests.test_build_envs'
    verifie(builds(f"{pio} run -e wled-esp32-cuisine"), ["wled-esp32-cuisine"], "builds_wled : pio run -e <env du depot> compte")
    verifie(builds(f"{pio} run -e tasmota32"), [], "builds_wled : un build Tasmota en parallele est ignore")
    verifie(builds(f"{pio} run -e tasmota32", f"{pio} run -e wled-s3-N16R8 -t upload"), ["wled-s3-N16R8"],
            "builds_wled : Tasmota ignore, WLED (avec -t upload) compte")
    verifie(builds(r"C:\Python\python.exe -m platformio run --environment=esp32dev"), ["esp32dev"],
            "builds_wled : python -m platformio et --environment=<env>")
    verifie(builds(f"{pio} run -e wled-esp32-cuisine -e wled-s3-N16R8 --target upload"), ["wled-esp32-cuisine", "wled-s3-N16R8"],
            "builds_wled : deux -e, dans l'ordre de la ligne")
    verifie(builds(f"{pio} run -e wled-s3-N16R8", f"{pio} run -e wled-s3-N16R8 -t upload"), ["wled-s3-N16R8"],
            "builds_wled : le meme env vu par deux processus n'est rendu qu'une fois")
    verifie(builds(f"{pio} run -e wled-esp32-cuisine-bis", f"{pio} run -e wled-s3"), [], "builds_wled : le nom d'env doit etre exact")
    verifie(builds(f"{pio} device monitor -e wled-s3-N16R8", f"{autre} -e wled-s3-N16R8", f"{pio} home"), [],
            "builds_wled : ni monitor, ni un autre programme qui porte -e <env>, ni pio home")
    verifie(builds(r'C:\Users\essai\.platformio\penv\Scripts\python.exe -c "import x" -e wled-s3-N16R8'), [],
            "builds_wled : le dossier .platformio n'est pas un pio")
    verifie(builds(), [], "builds_wled : aucun processus, aucun build")
    verifie(build_envs.builds_wled(noms, leve(OSError("powershell introuvable"))), None, "builds_wled : requete en echec (OSError) = None")
    verifie(build_envs.builds_wled(noms, leve(subprocess.TimeoutExpired("powershell", 60))), None, "builds_wled : delai depasse = None")

    verifie(builds(f"{pio} run -e=wled-s3-N16R8", f"{pio} run -ewled-esp32-cuisine"), ["wled-esp32-cuisine"],
            "builds_wled : -e=<env> n'est pas un nom d'env (click lit =<env>) ; -e<env> colle en est un")
    verifie(build_envs.builds_wled(processus=fabrique_processus(f"{pio} run -e wled-esp32-cuisine", f"{pio} run -e tasmota32")),
            ["wled-esp32-cuisine"], "builds_wled : sans noms (comme le fait la serie), les envs du vrai depot")


def teste_builds_bloquants():
    """Avant un lancement, la serie refuse aussi les pio run des autres projets (paquets de ~/.platformio partages)."""
    def bloquants(*lignes):
        return build_envs.builds_bloquants(NOMS, fabrique_processus(*lignes))

    verifie(bloquants(f"{PIO} run -e tasmota32", f"{PIO} run -e wled-s3-N16R8 -t upload"), ["wled-s3-N16R8", "tasmota32 (autre projet)"],
            "builds_bloquants : les envs du depot d'abord, puis les autres projets")
    verifie(bloquants(f"{PIO} run", rf"{PIO} run -d C:\autre -e wled-esp32-cuisine", f"{PIO} run -e tasmota32", f"{PIO} run -e tasmota32"),
            ["pio run (autre projet)", "wled-esp32-cuisine (autre projet)", "tasmota32 (autre projet)"],
            "builds_bloquants : pio run sans -e ni -d, -d vers un autre dossier ; chaque nom une fois")
    verifie(bloquants((500, os.getpid(), f"{PIO} run -e tasmota32"), (501, 1, f"{PIO} device monitor"), (502, 1, f"{PIO} home")), [],
            "builds_bloquants : ni un pio de ce processus, ni monitor, ni pio home")
    verifie(build_envs.builds_bloquants(NOMS, leve(OSError("powershell introuvable"))), None, "builds_bloquants : requete en echec = None")


def teste_builds_arbre():
    """Les pio lances par l'outil lui-meme (descendants de ce processus) ne comptent pas."""
    verifie(builds((500, os.getpid(), f"{PIO} run -e wled-esp32-cuisine"), (501, 500, r"C:\Python\python.exe -m platformio run -e wled-esp32-cuisine"),
                   (600, 1, f"{PIO} run -e wled-s3-N16R8"), (700, 701, f"{PIO} run -e esp32dev"), (701, 700, f"{PIO} run -e esp32dev")),
            ["wled-s3-N16R8", "esp32dev"],
            "builds_wled : pio enfant et petit-enfant de ce processus ignores, un autre compte ; PID en cycle sans blocage")


def teste_builds_dossiers():
    """Un pio qui vise un autre projet PlatformIO (-d) ne compte pas ; sans -d ou en relatif, il compte (dossier courant inconnu)."""
    verifie(builds(rf"{PIO} run -d C:\autre -e wled-esp32-cuisine", f"{PIO} run -d relatif -e wled-s3-N16R8"), ["wled-s3-N16R8"],
            "builds_wled : -d vers un autre dossier ignore ; -d relatif (dossier courant inconnu) compte par prudence")
    verifie(builds(f'{PIO} run -d "{RACINE}" -e wled-esp32-cuisine', f"{PIO} run --project-dir={RACINE} -e wled-s3-N16R8",
                   f'{PIO} run -d "{str(RACINE).upper()}" -e esp32dev'), ["wled-esp32-cuisine", "wled-s3-N16R8", "esp32dev"],
            "builds_wled : -d et --project-dir vers la racine du depot comptent (casse sans effet)")


def teste_requete_cim():
    sortie = '4242 100 "C:\\x\\pio.exe" run -e a\r\n17 1 \r\n\r\nligne sans pid\r\n9 8 python.exe -c "x"\r\n'
    lance = faux_lance(0, sortie)
    verifie(build_envs._processus_cim(lance), [(4242, 100, '"C:\\x\\pio.exe" run -e a'), (17, 1, ""), (9, 8, 'python.exe -c "x"')],
            "_processus_cim : sortie decoupee en (pid, ppid, ligne), lignes sans PID ignorees")
    verifie((all(x in lance.appels[0][0][-1] for x in ("$_.ProcessId", "$_.ParentProcessId", "$_.CommandLine")), lance.appels[0][1]["timeout"]),
            (True, 60), "_processus_cim : la requete demande les deux PID, delai de 60 s")
    for libelle, faux in (("code non nul", faux_lance(1)), ("delai depasse", faux_lance(erreur=subprocess.TimeoutExpired("powershell", 60)))):
        verifie(build_envs.builds_wled(NOMS, lambda: build_envs._processus_cim(faux)), None, f"builds_wled : requete CIM, {libelle} = None")


def teste_builds_depot(depot):
    """Depot d'essai : racine, default_envs et .ini illisible de builds_wled."""
    pio = PIO
    for nom, texte in (("platformio.ini", PLATFORMIO_INI), ("platformio_override.ini", OVERRIDE_INI), ("platformio_wled_cenv.ini", CENV_INI)):
        ecrit(depot, nom, texte)

    def builds_depot(*lignes):
        return build_envs.builds_wled(None, fabrique_processus(*lignes), depot)

    d = f'-d "{depot}"'
    verifie(builds_depot(f"{pio} run {d}", f"{pio} run {d} -t upload"), ["cenv-a"],
            "builds_wled : pio run -d <depot> sans -e compile les default_envs (le dernier .ini l'emporte)")
    verifie(builds_depot(f"{pio} run", f"{pio} run {d} -e cenv-b", f"{pio} run -d C:\\autre"), ["cenv-b"],
            "builds_wled : pio run sans -e ni -d, ou -d ailleurs : ignore ; -d <depot> -e <env> compte")
    ecrit(depot, "platformio_override.ini", OVERRIDE_INI.replace("default_envs = cenv-a", "default_envs = cenv-b, inconnu"))
    verifie(builds_depot(f"{pio} run {d}"), ["cenv-b"], "builds_wled : default_envs a plusieurs noms, seuls ceux de noms comptent")
    ecrit(depot, "platformio.ini", "ligne sans section\n[platformio]\n")
    appels = []
    verifie((build_envs.builds_wled(None, lambda: appels.append(1) or [], depot), appels), (None, []),
            "builds_wled : .ini illisible = None (detection impossible), sans lancer la requete")


def teste_references(depot):
    ecrit(depot, "platformio.ini", "[platformio]\nextra_configs = platformio_wled_cenv.ini\n")
    ecrit(depot, "platformio_wled_cenv.ini", '[env:p]\nextra = -D WLED_RELEASE_NAME=\\"DEPUIS_P\\"\n\n[env:q]\nextends = env:p\nbuild_flags = ${this.extra}\n')
    verifie([(e.nom, e.release) for e in build_envs.liste_envs(depot)], [("p", "Custom"), ("q", "DEPUIS_P")],
            "${this.option} : option de la meme section, extends compris")
    chaine = "".join(f"[env:r{i}]\nbuild_flags = ${{env:r{i + 1}.build_flags}}\n" for i in range(400))
    ecrit(depot, "platformio_wled_cenv.ini", chaine + "[env:r400]\nbuild_flags = -D X\n")
    verifie(type(erreur_de(lambda: build_envs.liste_envs(depot))), ValueError, "chaine de 400 ${} : ValueError, pas RecursionError")


def main():
    for essai in (teste_envs_du_depot_d_essai, teste_limites, teste_builds_depot, teste_references):
        depot = Path(tempfile.mkdtemp(prefix="banc_build_envs_"))
        try:
            essai(depot)
        finally:
            shutil.rmtree(depot, ignore_errors=True)
    teste_vrai_depot()
    teste_ports()
    for essai in (teste_builds, teste_builds_bloquants, teste_builds_arbre, teste_builds_dossiers, teste_requete_cim):
        essai()
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(main())
