"""Environnements PlatformIO de l'outil build : envs du fork, ports COM, builds en cours.

Les envs viennent de platformio.ini et de ses extra_configs (configparser SANS l'interpolation de PlatformIO) : `extends` et
les `${section.option}` sont resolus a la main, dans l'ordre de PlatformIO (project/config.py, walk_options). Lecture seule,
aucun appel a pio ; seuls `builds_wled` et `builds_bloquants` lancent une requete PowerShell (injectable). Utilise par la page de l'outil build.
shortcut: les extra_configs d'un extra_config ne sont pas suivis (PlatformIO le fait) ; aucun n'en declare, a ajouter si besoin.
shortcut: `${sysenv.X}` et `${this.__env__}` se resolvent en vide (`${this.option}` est resolu) ; aucun .ini du depot n'en
utilise, a ajouter si besoin.
"""
import configparser
import glob
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from outils_wled.commun import modules

FICHIER_CENV = "platformio_wled_cenv.ini"       # les envs du fork : les seuls proposes par l'outil
RACINE_DEPOT = Path(__file__).resolve().parents[3]      # outils_wled/outils/build/ -> racine du depot
PORT_VALIDE = re.compile(r"COM\d{1,3}")
RELEASE = re.compile(r'-D\s*WLED_RELEASE_NAME=\\?"([^"\\]*)')
SANS_OTA = re.compile(r"-D\s*WLED_DISABLE_OTA\b")
REFERENCE = re.compile(r"\$\{([^.}]+)\.([^}]+)\}")
PROFONDEUR_REFS = 100       # niveaux de ${} suivis avant de renoncer : bien en deca de la limite de recursion de Python
# Un `pio run` et ses options : memes motifs que le hook garde_build (-e X, -eX, --environment X, --environment=X), sauf `-e=X`
# que click lit comme la valeur `=X`. Meme regle pour -d / --project-dir ; un chemin entre guillemets peut porter des espaces.
PIO_RUN = re.compile(r'\b(?:platformio|pio)(?:\.exe)?"?(?:\s+-c\s+\S+)?\s+run\b', re.I)
ENV_PIO = re.compile(r'\s(?:-e(?:\s+"?|"?(?=[^\s=-]))|--environment[\s=]+"?)([^\s"]+)')
DOSSIER_PIO = re.compile(r'\s(?:-d(?:\s+|(?=[^\s=-]))|--project-dir[\s=]+)(?:"([^"]*)"|([^\s"]+))')
PROCESSUS = re.compile(r"(\d+) (\d+) (.*)")             # une ligne de REQUETE_CIM : pid, ppid, ligne de commande
REQUETE_CIM = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-CimInstance Win32_Process -Filter "
               "\"Name='pio.exe' OR Name='platformio.exe' OR Name='python.exe'\" | ForEach-Object "
               "{ '{0} {1} {2}' -f $_.ProcessId, $_.ParentProcessId, $_.CommandLine }")


@dataclass
class Env:
    nom: str
    release: str         # WLED_RELEASE_NAME des build_flags resolus, "Custom" si absent
    ota: bool            # faux avec -D WLED_DISABLE_OTA
    upload_port: str     # COMn resolu par extends, "" si absent ou autre chose qu'un COMn
    module: str          # nom de la fiche de modules.json qui porte cet env, "" si aucune
    ip_liste: str        # ip de cette fiche, "" si aucune ou non renseignee


def _lit_ini(chemin):
    cp = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",),
                                   inline_comment_prefixes=("#", ";"), allow_no_value=True)
    cp.optionxform = str
    try:
        cp.read_string(chemin.read_text(encoding="utf-8-sig", errors="ignore"))
    except (OSError, configparser.Error) as e:
        raise ValueError(f"{chemin.name} illisible : {str(e).splitlines()[0]}") from None
    return cp


def _multi(valeur):
    return [v.strip() for v in re.split(r"[\n,]", valeur or "") if v.strip()]


def _fichiers(racine):
    """[(chemin, ConfigParser)] : platformio.ini puis ses extra_configs dans l'ordre (motifs glob permis, absents ignores)."""
    principal = racine / "platformio.ini"
    if not principal.is_file():
        return []
    lus = [(principal, _lit_ini(principal))]
    for motif in _multi(lus[0][1].get("platformio", "extra_configs", fallback="")):
        for nom in sorted(glob.glob(motif, root_dir=racine, recursive=True)):
            if (racine / nom).is_file():
                lus.append((racine / nom, _lit_ini(racine / nom)))
    return lus


def _sections(racine):
    """({section: {option: valeur}}, noms des envs definis dans le cenv). Une option d'un fichier plus tard l'emporte."""
    toutes, cenv = {}, []
    for chemin, cp in _fichiers(racine):
        for section in cp.sections():
            toutes.setdefault(section, {}).update(cp.items(section))
            if chemin.name == FICHIER_CENV and section.startswith("env:") and section[4:] not in cenv:
                cenv.append(section[4:])
    return toutes, cenv


def _chaine(toutes, section):
    """Sections consultees pour une option, par priorite : la section, ses `extends` (le dernier cite d'abord),
    puis [env] pour un env. Meme ordre que walk_options de PlatformIO ; une boucle d'extends s'arrete d'elle-meme."""
    file, vues = (["env", section] if section.startswith("env:") else [section]), []
    while file:
        nom = file.pop()
        if nom not in vues:
            vues.append(nom)
            file.extend(_multi(toutes.get(nom, {}).get("extends")))
    return [nom for nom in vues if nom in toutes]


def _valeur(toutes, section, option, vus=()):
    """Option resolue comme PlatformIO : premiere section de la chaine qui la definit, puis `${section.option}`
    substitues de meme (`${this.option}` : la section en cours de resolution, extends compris). "" si absente, inconnue
    ou en boucle ; ValueError si plus de PROFONDEUR_REFS references s'enchainent."""
    if (section, option) in vus:
        return ""
    if len(vus) >= PROFONDEUR_REFS:
        raise ValueError(f"[{section}] {option} : plus de {PROFONDEUR_REFS} references ${{}} imbriquees")
    brut = next((toutes[nom][option] for nom in _chaine(toutes, section) if option in toutes[nom]), None)
    return REFERENCE.sub(lambda m: _valeur(toutes, section if m.group(1) == "this" else m.group(1), m.group(2),
                                           vus + ((section, option),)), brut or "")


def _fiches(chemin):
    """{env: fiche} des modules de `chemin` ; vide si le fichier manque ou est invalide (les envs restent listes).
    Un env porte par deux fiches : la premiere."""
    try:
        liste = modules.lit(chemin)
    except ValueError:
        return {}
    fiches = {}
    for fiche in liste:
        if fiche["env"]:
            fiches.setdefault(fiche["env"], fiche)
    return fiches


def liste_envs(racine, modules_json=None):
    """Les envs de platformio_wled_cenv.ini, dans l'ordre du fichier. `modules_json` : outils_wled/modules.json de `racine`
    par defaut. ValueError (message lisible) si un .ini est illisible ou si des ${} s'enchainent sur trop de niveaux."""
    racine = Path(racine)
    toutes, cenv = _sections(racine)
    fiches = _fiches(racine / "outils_wled" / "modules.json" if modules_json is None else modules_json)
    envs = []
    for nom in cenv:
        section = f"env:{nom}"
        flags = _valeur(toutes, section, "build_flags")
        releases = RELEASE.findall(flags)
        port = _valeur(toutes, section, "upload_port").strip()
        fiche = fiches.get(nom, {})
        envs.append(Env(nom, releases[-1] if releases else "Custom", not SANS_OTA.search(flags),
                        port if PORT_VALIDE.fullmatch(port) else "", fiche.get("nom", ""), fiche.get("ip", "")))
    return envs


def _noms(toutes):
    return {section[4:] for section in toutes if section.startswith("env:")}


def noms_envs(racine):
    """Tous les envs des .ini charges par platformio.ini (ceux d'un autre projet ne sont pas dedans)."""
    return _noms(_sections(Path(racine))[0])


def liste_ports():
    """Ports serie presents : [{"port", "description"}], USB d'abord puis par numero ; [] si pyserial manque."""
    try:
        from serial.tools import list_ports
        ports = list_ports.comports()
    except (ImportError, OSError):
        return []
    ports = sorted(ports, key=lambda p: (p.vid is None, int(re.sub(r"\D", "", p.device) or 0), p.device))
    return [{"port": p.device, "description": p.description} for p in ports]


def port_libre(port):
    """"libre", "tenu" (ouvert par un autre programme), "absent", ou "inconnu" (pyserial absent ou liste des ports illisible)."""
    try:
        import serial
        from serial.tools import list_ports
        presents = {p.device.upper() for p in list_ports.comports()}
    except (ImportError, OSError):
        return "inconnu"
    if port.upper() not in presents:
        return "absent"
    liaison = serial.Serial()
    liaison.port, liaison.dtr, liaison.rts = port, False, False       # ni dtr ni rts : pas de reset de l'ESP32
    try:
        liaison.open()
    except serial.SerialException as erreur:
        return "absent" if "FileNotFoundError" in str(erreur) else "tenu"
    liaison.close()
    return "libre"


def _processus_cim(lance=subprocess.run):
    """[(pid, ppid, ligne de commande)] des pio et python de la machine (CIM : environ 49 s mesurees sur ce poste, 60 s au plus).
    `lance` : subprocess.run, remplacable (le banc ne lance jamais la vraie requete)."""
    ps = lance(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", REQUETE_CIM],
               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if ps.returncode != 0:
        raise OSError(f"requete CIM en echec (code {ps.returncode})")
    return [(int(m[1]), int(m[2]), m[3]) for m in map(PROCESSUS.fullmatch, ps.stdout.splitlines()) if m]


def _descend(pid, parents, ancetre):
    """Vrai si `pid` descend de `ancetre` d'apres `parents` ({pid: ppid}). Un PID reutilise peut faire une boucle : `vus`."""
    vus = set()
    while pid in parents and pid not in vus:
        vus.add(pid)
        pid = parents[pid]
        if pid == ancetre:
            return True
    return False


def _dossier_projet(ligne):
    """Dossier de `-d` / `--project-dir` s'il est absolu, sinon None (un chemin relatif se lit depuis le dossier courant du processus, inconnu)."""
    m = DOSSIER_PIO.search(ligne)
    dossier = (m[1] or m[2] or "") if m else ""
    return dossier if os.path.isabs(dossier) else None


def _meme_dossier(dossier, racine):
    return os.path.normcase(Path(dossier).resolve()) == os.path.normcase(Path(racine).resolve())


def builds_wled(noms=None, processus=None, racine=None):
    """Envs de `noms` en cours de compilation par un `pio run` de la machine, dans l'ordre vu ; [] si aucun, None si la
    detection est impossible. `noms` : par defaut les envs de platformio.ini et de ses extra_configs sous `racine` (racine du
    depot par defaut) ; un .ini illisible donne None. `processus` : fonction sans argument qui rend [(pid, ppid, ligne de
    commande)] (defaut : requete CIM) ; elle leve OSError ou subprocess.SubprocessError en cas d'echec.

    Ne comptent pas : un `pio run -e` d'un env hors `noms` (Tasmota) ; un `pio` descendant de ce processus (la serie de l'outil
    ne se bloque pas sur sa propre compilation : le lanceur pio.exe et son python fils en sont, un intermediaire absent de la
    requete, cmd.exe par exemple, romprait l'arbre) ; un `pio` dont `-d` ou `--project-dir` (absolu) vise un autre dossier
    que `racine`. `pio run -d <racine>` sans `-e` compte les default_envs de [platformio] (sans default_envs, pio compile tous
    les envs : non compte) ; sans `-d`, il est ignore (cas d'un build Tasmota lance dans son dossier).
    shortcut: sans `-d` ou avec un `-d` relatif, le dossier courant du processus est inconnu (Win32_Process ne le donne pas) :
    un `pio run -e <env de ce depot>` est compte quand meme, par prudence ; un autre projet qui compile un env de meme nom
    sans -d bloque donc a tort. A lever en lisant le dossier courant du processus si cela arrive.
    """
    vus = _pio_en_cours(noms, processus, racine)
    return None if vus is None else vus[0]


def builds_bloquants(noms=None, processus=None, racine=None):
    """`builds_wled`, suivi des `pio run` des autres projets (Tasmota...), « <env> (autre projet) » ou « pio run (autre projet) » :
    ils partagent les paquets de ~/.platformio, qu'un build peut installer ou mettre a jour pendant que l'autre les lit.
    Utilise par la serie avant un lancement (une seule requete CIM)."""
    vus = _pio_en_cours(noms, processus, racine)
    return None if vus is None else vus[0] + [f"{env} (autre projet)" for env in vus[1]]


def _pio_en_cours(noms, processus, racine):
    """(envs de `noms` en cours, autres `pio run` hors de ce processus) ou None : voir builds_wled."""
    racine = Path(racine) if racine else RACINE_DEPOT
    try:
        toutes = _sections(racine)[0]
        defauts = _multi(_valeur(toutes, "platformio", "default_envs"))
        lignes = (processus or _processus_cim)()
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    noms = _noms(toutes) if noms is None else noms
    parents = {pid: ppid for pid, ppid, _ in lignes}
    en_cours, autres = {}, {}
    for pid, _, ligne in lignes:
        if not PIO_RUN.search(ligne) or _descend(pid, parents, os.getpid()):
            continue
        dossier = _dossier_projet(ligne)
        ici = not dossier or _meme_dossier(dossier, racine)
        envs = ENV_PIO.findall(ligne) or (defauts if dossier and ici else [])
        en_cours.update(dict.fromkeys(env for env in envs if ici and env in noms))
        autres.update(dict.fromkeys([env for env in envs if not ici or env not in noms] or ([] if envs else ["pio run"])))
    return list(en_cours), list(autres)
