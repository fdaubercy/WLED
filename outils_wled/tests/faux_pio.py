"""Faux pio des bancs de l'outil build : rejoue un scenario, ne compile rien.

Pas de test_ en tete du nom : test_tout ne lance pas ce fichier. Appele a la place de pio.exe par OUTILS_WLED_PIO (la serie
lance un `.py` par [sys.executable, "-S", "-u", chemin]) ; il n'importe rien du paquet. Forme acceptee :

    faux_pio.py run -e <env> [-t nobuild] [-t <cible>] [--upload-port COMn]

Cibles permises : nobuild, upload, erase_upload (jamais buildfs ni uploadfs : WLED ne construit pas de systeme de fichiers).
Combinaisons permises, dans l'ordre voulu : aucune cible, upload, erase_upload, nobuild + upload, nobuild + erase_upload (la
liste blanche de la serie : nobuild seul, upload + erase_upload ou une cible repetee sont refuses, ValueError, et journalises).
Avec -t nobuild (firmware deja compile), la sortie nominale ne rejoue ni compilation ni bilan memoire, comme le vrai pio.
Une option sans valeur ou inconnue est refusee (ValueError).

Le scenario est un fichier JSON dont le chemin est dans OUTILS_WLED_FAUX_PIO_SCENARIO :

    {"<env>": {"<cible>": {...}}, "*": {"<cible>": {...}}}

ou <cible> vaut "build" (pas de -t), "upload" ou "erase_upload", et chaque cas porte :
  - "lignes"    : lignes ecrites sur la sortie ("{env}" remplace ; "@pause S" attend S secondes) ;
  - "delai"     : attente entre deux lignes (0.01 s par defaut) ;
  - "code"      : code de sortie (0 par defaut) ;
  - "o"         : nombre de fichiers .o a creer dans .pio/build/<env>/src/ (cwd = racine du depot) ;
  - "petit_fils": lance un processus petit-fils qui dort 60 s (pour verifier que l'arbre est tue) ;
  - "essais"    : liste de cas, un par appel successif pour cet env et cette cible (rang = nombre de lignes "debut" du journal,
                  OUTILS_WLED_FAUX_PIO_JOURNAL obligatoire ; le dernier cas sert aux appels suivants) ;
  - "cr"        : sortie nominale seulement, progression d'esptool comme en terminal « smart » (selon TERM) : toutes les mises a
                  jour d'une zone sur une seule ligne, separees par des retours chariot et des codes ANSI.
Sans cas pour l'env ni pour "*", la sortie nominale d'une compilation WLED est rejouee (pre-build npm, Compiling ...o, Linking,
lignes RAM: et Flash:, puis l'envoi ou l'effacement de la cible, puis [SUCCESS] ou, si "code" est non nul, [FAILED]). L'envoi
suit esptool 5.2.0, celui de la plateforme WLED : « Writing at 0x... [barre]  42.1% n/m bytes... » puis « Wrote N bytes (M
compressed) at 0x... », sans nom de fichier (le « Writing 'fichier' at 0x... » est de la version 5.4 de Tasmota).

Si OUTILS_WLED_FAUX_PIO_JOURNAL est pose, chaque appel y ajoute des lignes JSON : "debut" (arguments, cible, cibles, port,
MSYSTEM, PLATFORMIO_UPLOAD_PORT, PLATFORMIO_EXTRA_SCRIPTS, PYTHONIOENCODING, PLATFORMIO_FORCE_ANSI, PYTHONUTF8, cwd, heure ;
ecrite avant la lecture du scenario, et meme si l'appel est refuse : env, cible, cibles et port valent alors null et "erreur"
dit pourquoi ; "erreur" vaut null sinon),
"petit_fils" (pid) et "fin" (code, heure). Un appel tue en plein vol n'a pas de ligne "fin".
"""

import json
import os
import sys
import time
from pathlib import Path

VAR_SCENARIO = "OUTILS_WLED_FAUX_PIO_SCENARIO"
VAR_JOURNAL = "OUTILS_WLED_FAUX_PIO_JOURNAL"

_PREBUILD = ["Processing {env} (board: esp32dev; framework: arduino)",
             "--------------------------------------------------------------------------------",
             "Installing node packages", "npm ci", "added 66 packages, and audited 67 packages in 2m",
             "npm run build", "> node tools/cdata.js", "Web UI is already built"]
_COMPILE = ["Compiling .pio\\build\\{env}\\src\\a.cpp.o",
            "Compiling .pio/build/{env}/src/b.cpp.o",
            "Archiving .pio\\build\\{env}\\libFrameworkArduino.a",
            "Linking .pio/build/{env}/firmware.elf",
            "Checking size .pio/build/{env}/firmware.elf",
            "RAM:   [===       ]  26.2% (used 85848 bytes from 327680 bytes)",
            "Flash: [========  ]  84.9% (used 1334963 bytes from 1572864 bytes)",
            "Building .pio/build/{env}/firmware.bin"]
_PORT = ["Configuring upload protocol...", "Looking for upload port..."]
# textes de la cible erase_upload de la plateforme et d'esptool v5 (voir build_progression, _EFFACEMENT)
_EFFACEMENT = ["Erasing...", "esptool v5.2.0", "Connecting...", "Uploading stub flasher...",
               "Erasing flash memory (this may take a while)...", "Flash memory erased successfully in 0.10 seconds."]
CIBLES = ("nobuild", "upload", "erase_upload")
COMBINAISONS = {frozenset(), frozenset({"upload"}), frozenset({"erase_upload"}), frozenset({"nobuild", "upload"}),
                frozenset({"nobuild", "erase_upload"})}


def _ecriture(adresse, octets, comprimes, cr):
    """Une zone ecrite par esptool 5.2.0 : trois mises a jour de la barre (0, 50, 100 %), « Wrote », verification."""
    maj = []
    for pourcent in (0, 50, 100):
        plein = 30 * pourcent // 100
        maj.append(f"Writing at {adresse + octets * pourcent // 100:#010x} [{'█' * plein}{'░' * (30 - plein)}] {pourcent:5.1f}% "
                   f"{comprimes * pourcent // 100}/{comprimes} bytes... ")
    if cr:       # terminal « smart » : retour chariot, effacement de ligne, mise a jour, remontee d'une ligne ; le tout sur une ligne
        progression = ["".join(f"\r\x1b[K{m}\x1b[F" for m in maj[:-1]) + f"\r\x1b[K{maj[-1]}"]
    else:        # hors terminal : une ligne par mise a jour, precedee d'un retour chariot
        progression = [f"\r{m}" for m in maj]
    return [f"Flash will be erased from {adresse:#010x} to {adresse + octets - 1:#010x}...", *progression,
            f"Wrote {octets} bytes ({comprimes} compressed) at {adresse:#010x} in 1.0 seconds (530.0 kbit/s).",
            "Hash of data verified."]


def _envoi(cr):
    return ["Uploading .pio/build/{env}/firmware.bin", "esptool v5.2.0", "Connecting...", *_ecriture(0x1000, 13872, 9674, cr),
            *_ecriture(0x10000, 1325056, 800000, cr), "Hard resetting via RTS pin..."]


def analyse(argv):
    """(env, cible, port, cibles) d'un appel `run -e X [-t T]... [--upload-port P]` ; ValueError sinon (voir COMBINAISONS)."""
    if not argv or argv[0] != "run":
        raise ValueError(f"faux pio : seule la commande run est simulee ({argv!r})")
    env, port, cibles, i = "", "", [], 1
    while i < len(argv):
        option = argv[i]
        if option not in ("-e", "--environment", "-t", "--target", "--upload-port"):
            raise ValueError(f"faux pio : option inattendue {option!r}")
        if i + 1 >= len(argv) or argv[i + 1].startswith("-"):
            raise ValueError(f"faux pio : valeur manquante apres {option!r}")
        valeur = argv[i + 1]
        if option in ("-e", "--environment"):
            env = valeur
        elif option == "--upload-port":
            port = valeur
        elif valeur in CIBLES:
            cibles.append(valeur)
        else:
            raise ValueError(f"faux pio : cible refusee {valeur!r} (permises : {', '.join(CIBLES)})")
        i += 2
    if not env:
        raise ValueError("faux pio : -e manquant")
    if len(set(cibles)) != len(cibles) or frozenset(cibles) not in COMBINAISONS:
        raise ValueError(f"faux pio : combinaison de cibles refusee {cibles!r}")
    return env, next((c for c in reversed(cibles) if c != "nobuild"), "build"), port, cibles


def journalise(**enregistrement):
    chemin = os.environ.get(VAR_JOURNAL)
    if chemin:
        with open(chemin, "a", encoding="utf-8") as f:
            f.write(json.dumps(enregistrement, ensure_ascii=False) + "\n")


def cas(env, cible, cibles=()):
    chemin = os.environ.get(VAR_SCENARIO)
    scenario = json.loads(Path(chemin).read_text(encoding="utf-8")) if chemin else {}
    resultat = dict((scenario.get(env) or {}).get(cible) or (scenario.get("*") or {}).get(cible) or {})
    if "essais" in resultat:           # un cas par appel successif pour cet env et cette cible (compte des "debut" du journal)
        vus = [json.loads(l) for l in Path(os.environ[VAR_JOURNAL]).read_text(encoding="utf-8").splitlines() if l.strip()]
        rang = sum(1 for e in vus if e.get("type") == "debut" and e.get("env") == env and e.get("cible") == cible) - 1
        resultat = dict(resultat["essais"][min(rang, len(resultat["essais"]) - 1)])
    if "lignes" not in resultat:
        envoi = {"upload": _PORT + _envoi(resultat.get("cr")), "erase_upload": _PORT + _EFFACEMENT + _envoi(resultat.get("cr"))}.get(cible, [])
        compilation = [] if "nobuild" in cibles else _COMPILE       # firmware deja compile : ni compilation ni bilan
        fin = "[FAILED] Took 0.10 seconds" if resultat.get("code") else "[SUCCESS] Took 0.10 seconds"
        resultat["lignes"] = _PREBUILD + compilation + envoi + [fin]
    return resultat


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")          # la barre d'esptool est faite de █ et ░, quel que soit l'environnement
    try:
        env, cible, port, cibles = analyse(argv)
        refus = None
    except ValueError as erreur:       # un appel refuse est journalise aussi : c'est la preuve qu'aucun buildfs n'a ete demande
        env = cible = port = cibles = None
        refus = erreur
    journalise(type="debut", pid=os.getpid(), argv=argv, env=env, cible=cible, cibles=cibles, port=port, erreur=refus and str(refus),
               msystem=os.environ.get("MSYSTEM"), platformio_upload_port=os.environ.get("PLATFORMIO_UPLOAD_PORT"),
               platformio_extra_scripts=os.environ.get("PLATFORMIO_EXTRA_SCRIPTS"),
               pythonioencoding=os.environ.get("PYTHONIOENCODING"), force_ansi=os.environ.get("PLATFORMIO_FORCE_ANSI"),
               pythonutf8=os.environ.get("PYTHONUTF8"), cwd=os.getcwd(), t=time.time())
    if refus:
        raise refus
    c = cas(env, cible, cibles)
    if c.get("petit_fils"):
        import subprocess
        fils = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        journalise(type="petit_fils", pid=fils.pid)
        print("petit-fils lance", flush=True)
    delai = float(c.get("delai", 0.01))
    for ligne in c["lignes"]:
        if ligne.startswith("@pause "):
            time.sleep(float(ligne.split()[1]))
            continue
        print(ligne.replace("{env}", env), flush=True)
        time.sleep(delai)
    nb_o = int(c.get("o", 0))
    if nb_o:
        dossier = Path(".pio") / "build" / env / "src"
        dossier.mkdir(parents=True, exist_ok=True)
        for i in range(nb_o):
            (dossier / f"f{i}.cpp.o").write_bytes(b"")
    code = int(c.get("code", 0))
    journalise(type="fin", pid=os.getpid(), code=code, t=time.time())
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
