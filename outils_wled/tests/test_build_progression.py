"""Banc de outils_wled.outils.build.build_progression (lecture de la sortie de pio) et du faux pio (tests/faux_pio.py).

Lancement depuis la racine du depot : python -m outils_wled.tests.test_build_progression ; code de sortie 0 = vert.
Les lignes d'essai suivent PlatformIO, SCons et esptool 5.2.0, celui de la plateforme WLED (« Writing at 0x... [barre]  42.1% n/m
bytes... » puis « Wrote N bytes (...) at 0x... », sans nom de zone), pas esptool 5.4 de Tasmota. Le journal d'une vraie compilation
de wled-esp32-cuisine (.superpowers/sdd/.../ref, hors du code livre, non permanent) sert de preuve s'il existe, sinon le cas est
affiche « SAUTE ... non verifie ». test_envoi_cable_reel rejoue un extrait (colle dans le banc) du journal d'un vrai envoi par cable du
2026-12-12 (esptool v5.2.0, plateforme 2026.05.50 ; port COM5 remplace par COM7). Le faux pio est lance comme le fera la serie, par [sys.executable, "-S", "-u", chemin] ; aucun vrai pio, reseau ou adresse."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from outils_wled.outils.build import build_progression as bp
from outils_wled.tests import faux_pio

RACINE = Path(__file__).resolve().parents[2]
FAUX_PIO = Path(faux_pio.__file__).resolve()
JOURNAL_REEL = RACINE / ".superpowers/sdd/2026-12-09-annuaire-wled-lot2-build/ref/pio-run-wled-esp32-cuisine.log"
HERITEES = ("MSYSTEM", "PLATFORMIO_UPLOAD_PORT", "PLATFORMIO_EXTRA_SCRIPTS", "PYTHONIOENCODING", "PLATFORMIO_FORCE_ANSI",
            "PYTHONUTF8")
BILAN = {"flash": (1334963, 1572864), "ram": (85848, 327680)}     # lignes RAM: et Flash: du vrai journal et du faux pio
ECHECS = []
ESC = "\x1b"


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def alimente(suivi, lignes):
    """Envoie les lignes ; renvoie le dernier evenement non None."""
    dernier = None
    for texte in lignes:
        ev = suivi.ligne(texte)
        if ev is not None:
            dernier = ev
    return dernier


def etapes_vues(suivi, lignes):
    """Suite des etapes des evenements, sans repetition consecutive."""
    etapes = []
    for ev in filter(None, (suivi.ligne(t) for t in lignes)):
        if not etapes or etapes[-1] != ev["etape"]:
            etapes.append(ev["etape"])
    return etapes


def maj(pourcent, envoyes):
    """Mise a jour de progression d'esptool 5.2.0 (barre de 30 caracteres, pourcentage sur 5 colonnes)."""
    plein = int(30 * pourcent // 100)
    return f"Writing at 0x00010000 [{'█' * plein}{'░' * (30 - plein)}] {pourcent:5.1f}% {envoyes}/1325056 bytes... "


def lignes_de(sortie):
    """Lignes d'une sortie, coupees sur le saut de ligne seul (str.splitlines couperait aussi sur les retours chariot d'esptool)."""
    return sortie.split("\n")


def compile_n(n):
    return [f"Compiling .pio\\build\\e\\src\\x{i}.cpp.o" for i in range(n)]


def repris_n(n):
    return [f"Retrieved `.pio\\build\\e\\lib\\y{i}.cpp.o' from cache" for i in range(n)]


def test_ansi_et_chemins():
    verifie(bp.retire_ansi(f"{ESC}[32mCompiling{ESC}[0m x.o{ESC}[K"), "Compiling x.o", "ansi : retire_ansi")
    s = bp.Suivi("compiler", 10)
    ev = alimente(s, [f"{ESC}[1;32mCompiling{ESC}[0m .pio/build/e/src/a.o", f"{ESC}[36mCompiling{ESC}[0m .pio\\build\\e\\b.o"])
    verifie((s.nb_o, ev["pourcent"]), (2, 20), "ansi : lignes colorees comptees")
    s = bp.Suivi("compiler", 4)
    alimente(s, ["Compiling .pio/build/e/src/a.o", "Compiling .pio\\build\\e\\src\\b.o",
                 "Compiling C:\\Users\\x\\.platformio\\packages\\lib\\c.c.o", "Compiling /home/x/d.o"])
    verifie(s.nb_o, 4, "chemins : / et \\, .c.o et .cpp.o")
    s = bp.Suivi("compiler", 4)
    alimente(s, ["Compiling .pio\\build\\e\\src\\a.cpp", "Generating LD script x.ld", "Archiving .pio\\build\\e\\libx.a"])
    verifie(s.nb_o, 0, "chemins : ce qui n'est pas un .o n'est pas compte")


def test_compilation():
    s = bp.Suivi("compiler", 1680)
    verifie((s.etape, s.pourcent, s.ligne("ligne neutre")), ("Pré-build", None, None), "depart : Pre-build, ligne neutre sans evenement")
    ev = alimente(s, compile_n(840))
    verifie((ev["etape"], ev["pourcent"], ev["detail"], s.nb_o), ("Compilation", 50, "840/1680 fichiers", 840),
            "compilation : 840/1680 = 50 %")
    ev = alimente(bp.Suivi("compiler"), compile_n(840))
    verifie((ev["pourcent"], ev["detail"]), (None, "840 fichiers"), "compilation sans reference : compte seul")
    ev = alimente(bp.Suivi("compiler", 0), compile_n(2))
    verifie(ev["pourcent"], None, "compilation : une reference nulle vaut aucune")
    ev = alimente(bp.Suivi("compiler", 100), compile_n(500))
    verifie(ev["pourcent"], 99, "plafond : compilation au-dela de la reference")
    verifie(bp.PLAFOND, 99, "plafond : constante")


def test_cache():
    s = bp.Suivi("compiler", 1682)
    ev = alimente(s, repris_n(841))
    verifie((ev["etape"], ev["pourcent"], ev["detail"]), ("Compilation", 50, "841/1682 fichiers"),
            "cache : un objet repris compte comme un objet compile")
    alimente(s, ["Retrieved `.pio\\build\\e\\libff5\\libWire.a' from cache"])
    verifie(s.nb_o, 841, "cache : une bibliotheque .a reprise ne compte pas")
    ev = alimente(bp.Suivi("compiler"), repris_n(2) + compile_n(1))
    verifie((ev["pourcent"], ev["detail"]), (None, "3 fichiers"), "cache sans reference : compte seul")


def test_liens():
    s = bp.Suivi("compiler", 10)
    alimente(s, compile_n(5))
    ev = s.ligne("Linking .pio\\build\\e\\firmware.elf")
    verifie((ev["etape"], s.etape), ("Édition des liens", "Édition des liens"), "liens : etape evenement et etape retenue")
    verifie(s.ligne("Checking size .pio\\build\\e\\firmware.elf"), None, "liens : le bilan memoire n'est pas une etape")


def test_envoi():
    s = bp.Suivi("upload")
    verifie(s.ligne(maj(42.1, 557056)), {"etape": "Téléversement", "pourcent": 42, "detail": ""}, "esptool 5.2.0 : % de la zone, sans nom")
    verifie(s.ligne(maj(100, 1325056))["pourcent"], 99, "esptool 5.2.0 : 100 % plafonne a 99 avant [SUCCESS]")
    verifie(s.ligne("Wrote 1325056 bytes (800000 compressed) at 0x00010000 in 20.0 seconds (530.0 kbit/s)."), None,
            "esptool 5.2.0 : la ligne Wrote ne change rien")
    verifie(s.ligne(maj(0, 0))["pourcent"], 0, "esptool 5.2.0 : la zone suivante repart de 0")
    ev = bp.Suivi("upload").ligne("Writing at 0x00010000... (45 %)")
    verifie((ev["etape"], ev["pourcent"]), ("Téléversement", 45), "esptool ancien format : Writing at ... (45 %)")
    verifie(bp.Suivi("upload").ligne(f"{ESC}[0mUploading: [========        ] 52%"), None, "espota : motif retire, WLED n'a pas d'OTA par pio")
    verifie([bp.Suivi("upload").ligne(x)["etape"] for x in ("Uploading .pio\\build\\e\\firmware.bin", "Looking for upload port...")],
            ["Téléversement"] * 2, "envoi : Uploading <fichier> et recherche du port")
    # tolerance : esptool 5.4 (Tasmota) nomme la zone avant sa progression
    s = bp.Suivi("upload")
    alimente(s, ["Writing 'C:\\x\\.pio\\build\\e\\bootloader.bin' at 0x00001000..."])
    ev = alimente(s, ["Writing at 0x00003630 [=====] 100.0% 9.45kB/9.45kB [0s] "])
    verifie((ev["pourcent"], ev["detail"]), (99, "bootloader.bin"), "tolerance esptool 5.4 : nom de la zone en detail")
    alimente(s, ["Writing '/x/.pio/build/e/firmware.bin' at 0x00010000..."])
    ev = alimente(s, ["Writing at 0x00020000 [==   ] 12.0% 50kB/440kB [2s] "])
    verifie((ev["pourcent"], ev["detail"]), (12, "firmware.bin"), "tolerance esptool 5.4 : chemin / et nouvelle zone")


def test_retours_chariot():
    """esptool en terminal « smart » (TERM) : toutes les mises a jour d'une zone sur une ligne, separees par un retour chariot."""
    ligne = "".join(f"\r{ESC}[K{maj(p, p * 13250)}{ESC}[F" for p in (5, 20)) + f"\r{ESC}[K{maj(42.1, 557056)}"
    verifie(bp.Suivi("upload").ligne(ligne), {"etape": "Téléversement", "pourcent": 42, "detail": ""}, "retours chariot : la derniere mise a jour compte")
    s = bp.Suivi("compiler", 4)
    verifie((s.ligne("Compiling a.o\rCompiling b.o\r\n")["detail"], s.nb_o), ("2/4 fichiers", 2), "retours chariot : chaque morceau est lu")


def progres(adresse, pleins, pourcent, fait, total):
    """Ligne de progression d'esptool 5.2.0 telle que le journal d'un vrai envoi la porte (code ANSI de pio en tete, barre de 30)."""
    return f"{ESC}[0mWriting at 0x{adresse:08x} [{'█' * pleins}{'░' * (30 - pleins)}] {pourcent:>5}% {fait}/{total} bytes... "


def zones_de_la_page(evenements):
    """Pourcentages par zone, comptes comme build_page_suivi.etape : une zone de plus quand le pourcentage recule (par cable)."""
    zones, dernier = [], None
    for ev in evenements:
        if ev["etape"] != "Téléversement" or ev["pourcent"] is None:
            continue
        if dernier is None or ev["pourcent"] < dernier:
            zones.append([])
        dernier = ev["pourcent"]
        zones[-1].append(ev["pourcent"])
    return zones


# Extrait du journal d'un vrai envoi par cable de wled-esp32-cuisine (2026-12-12, esptool v5.2.0), quelques mises a jour par zone ;
# le port reel est remplace par COM7, ni MAC ni adresse. Les lignes vides et les « ESC[0m » sont ceux du journal de pio.
SORTIE_ENVOI_CABLE = [
    "Configuring upload protocol...", f"{ESC}[0mLooking for upload port...",
    f"{ESC}[0mUploading .pio\\build\\wled-esp32-cuisine\\firmware.bin", f"{ESC}[0mesptool v5.2.0", f"{ESC}[0mSerial port COM7:",
    "Connecting......", "Connected to ESP32 on COM7:", f"{ESC}[0mUploading stub flasher...", f"{ESC}[0mStub flasher running.",
    "Flash will be erased from 0x00001000 to 0x00005fff...", "Compressed 16688 bytes to 11494...", f"{ESC}[0m",
    progres(0x1000, 0, "0.0", 0, 11494), "", progres(0x5130, 30, "100.0", 11494, 11494),
    "Wrote 16688 bytes (11494 compressed) at 0x00001000 in 1.4 seconds (96.2 kbit/s).", "Verifying written data...",
    f"{ESC}[0mHash of data verified.",
    "Flash will be erased from 0x00008000 to 0x00008fff...", "Compressed 3072 bytes to 128...", f"{ESC}[0m",
    progres(0x8000, 0, "0.0", 0, 128), "", progres(0x8c00, 30, "100.0", 128, 128),
    "Wrote 3072 bytes (128 compressed) at 0x00008000 in 0.1 seconds (293.0 kbit/s).", "Verifying written data...",
    f"{ESC}[0mHash of data verified.",
    "Flash will be erased from 0x0000e000 to 0x0000ffff...", "Compressed 8192 bytes to 47...", f"{ESC}[0m",
    progres(0xe000, 0, "0.0", 0, 47), "", progres(0x10000, 30, "100.0", 47, 47),
    "Wrote 8192 bytes (47 compressed) at 0x0000e000 in 0.1 seconds (460.5 kbit/s).", "Verifying written data...",
    f"{ESC}[0mHash of data verified.",
    "Flash will be erased from 0x00010000 to 0x00156fff...", "Compressed 1335792 bytes to 964558...", f"{ESC}[0m",
    progres(0x10000, 0, "0.0", 0, 964558), "", progres(0x16f04, 0, "1.7", 16384, 964558), "",
    progres(0xcdbda, 17, "57.8", 557056, 964558), "", progres(0x1509f8, 29, "98.5", 950272, 964558), "",
    progres(0x1561f0, 30, "100.0", 964558, 964558),
    "Wrote 1335792 bytes (964558 compressed) at 0x00010000 in 89.7 seconds (119.2 kbit/s).", "Verifying written data...",
    f"{ESC}[0mHash of data verified.", f"{ESC}[0m", f"{ESC}[0mHard resetting via RTS pin...",
    f"{ESC}[0m======================== [{ESC}[32m{ESC}[1mSUCCESS{ESC}[0m] Took 250.41 seconds ========================{ESC}[0m",
]


def test_envoi_cable_reel():
    """Non-regression sur un vrai envoi par cable : quatre zones comptees, 100 % seulement au [SUCCESS], aucune zone fantome."""
    s = bp.Suivi("upload")
    evenements = [ev for ev in (s.ligne(t + "\n") for t in SORTIE_ENVOI_CABLE) if ev]
    verifie({ev["etape"] for ev in evenements}, {"Téléversement"}, "envoi reel : une seule etape, Televersement")
    verifie(zones_de_la_page(evenements), [[0, 99], [0, 99], [0, 99], [0, 1, 57, 98, 99, 100]],
            "envoi reel : quatre zones (0 a 99 chacune), la derniere finit par le 100 % du [SUCCESS]")
    verifie([ev["pourcent"] for ev in evenements if ev["detail"] != "terminé"][-1], 99, "envoi reel : 100.0 % d'esptool plafonne a 99")
    verifie([ev["detail"] for ev in evenements if ev["pourcent"] == 100], ["terminé"], "envoi reel : 100 % seulement avec le [SUCCESS]")
    verifie(evenements[-1], {"etape": "Téléversement", "pourcent": 100, "detail": "terminé"}, "envoi reel : dernier evenement")
    verifie((s.resultat, s.pourcent, s.extrait_erreur, s.zone), ("succes", 100, [], ""), "envoi reel : succes, aucune fausse erreur, zone sans nom")
    # un envoi sans le dernier [SUCCESS] (pio coupe) reste a 99 : pas de zone ni de 100 % inventes
    s = bp.Suivi("upload")
    evenements = [ev for ev in (s.ligne(t + "\n") for t in SORTIE_ENVOI_CABLE[:-1]) if ev]
    verifie((len(zones_de_la_page(evenements)), evenements[-1]["pourcent"], s.resultat), (4, 99, None), "envoi reel : sans [SUCCESS], 4 zones et 99 %")


def test_succes_et_echec():
    s = bp.Suivi("compiler", 10)
    alimente(s, compile_n(3))
    ev = s.ligne("========================= [SUCCESS] Took 251.3 seconds =========================")
    verifie((s.resultat, ev["pourcent"], s.pourcent, s.extrait_erreur), ("succes", 100, 100, []), "succes : 100 % et aucun extrait")
    s = bp.Suivi("compiler", 10)
    alimente(s, ["Compiling x.o", "src/a.cpp:12:5: error: 'foo' was not declared in this scope",
                 "*** [.pio\\build\\e\\src\\a.o] Error 1", "ligne anodine", "======== [FAILED] Took 12.3 seconds ========",
                 "Environment  Status  Duration", "wled-e       FAILED  00:00:12.300", "====== 1 failed, 0 succeeded in 00:00:12.300 ======"])
    verifie((s.resultat, s.extrait_erreur), ("echec", ["src/a.cpp:12:5: error: 'foo' was not declared in this scope",
                                                        "*** [.pio\\build\\e\\src\\a.o] Error 1"]),
            "echec : les causes seules, ni la banniere [FAILED] ni le tableau recapitulatif")
    causes = ["x.cpp:(.text+0x10): undefined reference to `foo(int)'", "libb.a(y.o): multiple definition of `bar'; a.o: first defined here",
              "section `.iram0.text' will not fit in region `iram0_0_seg'", "region `dram0_0_seg' overflowed by 1234 bytes",
              "ld: cannot open linker script file memory.ld: No such file or directory", "collect2: error: ld returned 1 exit status"]
    s = bp.Suivi("compiler", 10)
    alimente(s, ["Linking .pio\\build\\e\\firmware.elf", *causes, "Compiling .pio\\build\\e\\src\\Error.cpp.o", "[FAILED] Took 3.0 seconds"])
    verifie(s.extrait_erreur, causes, "echec : causes d'edition de liens gardees, ligne Compiling d'un fichier Error.cpp ecartee")
    s = bp.Suivi("compiler", 10)
    alimente(s, [f"erreur-{i} error: x" for i in range(25)])
    verifie((len(s.extrait_erreur), s.extrait_erreur[-1:]), (10, ["erreur-24 error: x"]), "echec : les 10 dernieres lignes")
    s = bp.Suivi("compiler", 10)
    alimente(s, ["wled00/x.cpp:4:1: warning: declaration of 'err' shadows a previous local [-Wshadow]",
                 "wled00/dmx_input.cpp:4:17: note: '#pragma message: DMX physical input driver enabled'"])
    verifie(s.extrait_erreur, [], "echec : un avertissement ou une note de gcc n'est pas une erreur")
    s = bp.Suivi("upload", 10)
    alimente(s, compile_n(3))
    verifie(s.ligne("[FAILED] Took 3.1 seconds"), {"etape": "Compilation", "pourcent": 30, "detail": "échec"},
            "echec : evenement sur l'etape en cours, sans 100 %")


def test_actions():
    for action in ("compiler", "upload", "erase_upload"):
        verifie(bp.Suivi(action).action, action, f"action permise : {action}")
    for action in ("buildfs", "uploadfs", "", "flasher"):
        try:
            bp.Suivi(action)
            erreur = None
        except ValueError as e:
            erreur = str(e)
        verifie(erreur is not None and repr(action) in erreur, True, f"action refusee : {action!r}")


# erase_upload : textes de la cible de la plateforme (« Erasing... ») et d'esptool v5 (« Flash memory erased successfully »)
SORTIE_EFFACEMENT = ["Compiling .pio\\build\\e\\src\\a.cpp.o", "Linking .pio\\build\\e\\firmware.elf",
                     "Configuring upload protocol...", "Looking for upload port...", "Auto-detected: COM7", "Erasing...",
                     "esptool v5.2.0", "Connecting....", "Uploading stub flasher...", "Running stub flasher...",
                     "Erasing flash memory (this may take a while)...", "Flash memory erased successfully in 12.3 seconds.",
                     "Hard resetting via RTS pin...", "Uploading .pio\\build\\e\\firmware.bin", "esptool v5.2.0",
                     maj(50, 662528), "Wrote 13872 bytes (9674 compressed) at 0x00010000 in 0.4 seconds.", "[SUCCESS] Took 80.1 seconds"]


def test_effacement():
    s = bp.Suivi("erase_upload", 4)
    etapes, details = [], []
    for ev in filter(None, (s.ligne(t) for t in SORTIE_EFFACEMENT)):
        if not etapes or etapes[-1] != ev["etape"]:
            etapes.append(ev["etape"])
        details.append((ev["etape"], ev["detail"]))
    verifie(etapes, ["Compilation", "Édition des liens", "Effacement de la flash", "Téléversement"],
            "effacement : port cherche puis flash effacee dans l'etape Effacement, puis Televersement (pas avant)")
    verifie(("Effacement de la flash", "flash effacée") in details, True, "effacement : fin de l'effacement signalee")
    verifie((s.resultat, s.pourcent), ("succes", 100), "effacement : succes a 100 %")
    verifie(alimente(bp.Suivi("upload", 4), SORTIE_EFFACEMENT[:5])["etape"], "Téléversement",
            "effacement : temoin, un upload ne connait pas l'etape d'effacement")
    s = bp.Suivi("erase_upload", 4)
    alimente(s, SORTIE_EFFACEMENT[:6] + ["A fatal error occurred: Could not open COM7, the port is busy or doesn't exist.",
                                         "*** [erase_upload] Error 2", "[FAILED] Took 3.1 seconds"])
    verifie((s.etape, s.resultat, any("fatal error" in x for x in s.extrait_erreur)), ("Effacement de la flash", "echec", True),
            "effacement : echec d'esptool dans l'etape Effacement, son message dans l'extrait")


def test_memoire():
    bilan = ["RAM:   [===       ]  26.2% (used 85848 bytes from 327680 bytes)",
             "Flash: [========  ]  84.9% (used 1334963 bytes from 1572864 bytes)"]
    succes = "\n".join(["Linking x", *bilan, "======= [SUCCESS] Took 1.00 seconds ======="])
    verifie(bp.lit_memoire(succes), BILAN, "memoire : bilan d'une compilation reussie")
    verifie(bp.lit_memoire(succes.replace("\n", "\r\n")), BILAN, "memoire : fins de ligne \\r\\n")
    verifie(bp.lit_memoire("\n".join(f"{ESC}[32m{ligne}{ESC}[0m" for ligne in [*bilan, "[SUCCESS]"])), BILAN, "memoire : lignes colorees")
    verifie(bp.lit_memoire(succes.replace("[SUCCESS]", "[FAILED]")), None, "memoire : sortie [FAILED] sans bilan retenu")
    verifie(bp.lit_memoire("\n".join(["Linking x", "[SUCCESS]"])), None, "memoire : succes sans bilan (nobuild) : None")
    verifie(bp.lit_memoire("\n".join([*bilan[:1], "[SUCCESS]"])), None, "memoire : bilan incomplet (sans Flash) : None")
    verifie(bp.lit_memoire("\n".join(["x " + bilan[0], bilan[1], "[SUCCESS]"])), None, "memoire : seule une ligne qui commence par RAM:")


def test_journal_reel():
    if not JOURNAL_REEL.is_file():
        print(f"SAUTE {JOURNAL_REEL.relative_to(RACINE).as_posix()} absent : sortie reelle de pio non verifiee")
        return
    texte = JOURNAL_REEL.read_text(encoding="utf-8", errors="replace")
    s = bp.Suivi("compiler", 309)
    evenements = [ev for ev in (s.ligne(t) for t in texte.splitlines()) if ev]
    etapes = [ev["etape"] for i, ev in enumerate(evenements) if not i or evenements[i - 1]["etape"] != ev["etape"]]
    verifie(etapes, ["Compilation", "Édition des liens"], "journal reel : etapes vues (npm et bibliotheques : Pre-build sans evenement)")
    verifie((s.nb_o, s.resultat, s.pourcent, s.extrait_erreur), (309, "succes", 100, []),
            "journal reel : 309 objets, succes a 100 %, aucune fausse erreur")
    avant_succes = [ev["pourcent"] for ev in evenements[:-1] if ev["pourcent"] is not None]
    verifie((max(avant_succes), avant_succes == sorted(avant_succes)), (99, True), "journal reel : plafond 99, jamais de recul")
    verifie(bp.lit_memoire(texte), BILAN, "journal reel : bilan RAM et Flash")
    verifie(bp.lit_memoire(texte.replace("[SUCCESS]", "[FAILED]")), None, "journal reel : sans [SUCCESS], pas de bilan")


def lance_faux(args, *, scenario=None, journal=False, env_ajout=None, cwd=None, limite_s=60):
    """Lance le faux pio comme la serie ; rend (code, sortie, lignes du journal). Sortie lue en octets : un retour chariot seul est conserve."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        env = {k: v for k, v in os.environ.items() if k not in HERITEES + (faux_pio.VAR_SCENARIO, faux_pio.VAR_JOURNAL)}
        env.update(env_ajout or {})
        if scenario is not None:
            (Path(tmp) / "scenario.json").write_text(json.dumps(scenario), encoding="utf-8")
            env[faux_pio.VAR_SCENARIO] = str(Path(tmp) / "scenario.json")
        if journal:
            env[faux_pio.VAR_JOURNAL] = str(Path(tmp) / "journal.jsonl")
        fini = subprocess.run([sys.executable, "-S", "-u", str(FAUX_PIO), *args], cwd=cwd or tmp, env=env, capture_output=True,
                              timeout=limite_s)
        chemin = Path(tmp) / "journal.jsonl"
        lignes = [json.loads(x) for x in chemin.read_text(encoding="utf-8").splitlines()] if chemin.is_file() else []
    return fini.returncode, fini.stdout.decode("utf-8").replace("\r\n", "\n"), lignes


def test_faux_pio_arguments():
    verifie(faux_pio.analyse(["run", "-e", "wled-x"]), ("wled-x", "build", "", []), "analyse : compiler")
    for cible in ("upload", "erase_upload"):       # liste blanche : nobuild + envoi, que la serie utilise (builder/main.py : target_firm commun)
        verifie(faux_pio.analyse(["run", "-e", "wled-x", "-t", "nobuild", "-t", cible, "--upload-port", "COM7"]),
                ("wled-x", cible, "COM7", ["nobuild", cible]), f"analyse : nobuild {cible}")
    verifie(faux_pio.analyse(["run", "-e", "wled-x", "-t", "upload", "-t", "nobuild"])[1], "upload",
            "analyse : la derniere cible autre que nobuild choisit le cas, dans l'ordre que l'on veut")
    verifie(faux_pio.analyse(["run", "--environment", "wled-x", "--target", "erase_upload"])[:2], ("wled-x", "erase_upload"),
            "analyse : formes longues")
    refus = ([], ["upload", "-e", "x"], ["run"], ["run", "-e", "x", "--verbose"], ["run", "-e", "x", "-t"], ["run", "-e"],
             ["run", "-e", "x", "--upload-port"], ["run", "-e", "-x"], *(["run", "-e", "x", *(a for c in cibles for a in ("-t", c))] for cibles in
             (("buildfs",), ("uploadfs",), ("clean",), ("nobuild",), ("upload", "erase_upload"), ("nobuild", "upload", "erase_upload"), ("upload", "upload"))))
    for argv in refus:
        try:
            faux_pio.analyse(argv)
            erreur = False
        except ValueError:
            erreur = True
        verifie(erreur, True, f"analyse : refuse {argv!r}")
    code, sortie, _ = lance_faux(["upload", "-e", "x"])
    verifie((code, sortie), (1, ""), "faux pio : commande inconnue, code 1 et rien sur la sortie")


def test_faux_pio_nominal():
    code, sortie, _ = lance_faux(["run", "-e", "wled-essai"])
    lignes = sortie.splitlines()
    verifie(code, 0, "nominal compiler : code 0")
    verifie(any(t.startswith("Compiling ") and t.endswith(".o") for t in lignes) and "npm ci" in lignes, True,
            "nominal compiler : pre-build npm puis Compiling ...o")
    verifie(bp.lit_memoire(sortie), BILAN, "nominal compiler : lit_memoire lit les lignes RAM: et Flash:")
    verifie(("wled-essai" in sortie, "{env}" in sortie, any(t.startswith("Uploading") for t in lignes)), (True, False, False),
            "nominal compiler : le nom de l'env remplace {env}, aucun envoi")
    s = bp.Suivi("compiler", 2)
    verifie(etapes_vues(s, lignes), ["Compilation", "Édition des liens"], "nominal compiler : etapes lues par Suivi")
    verifie((s.nb_o, s.resultat, s.pourcent, s.extrait_erreur), (2, "succes", 100, []), "nominal compiler : Suivi, succes a 100 %")
    code, sortie, _ = lance_faux(["run", "-e", "wled-essai", "-t", "upload", "--upload-port", "COM7"])
    s, lignes = bp.Suivi("upload", 2), lignes_de(sortie)
    verifie(etapes_vues(s, lignes), ["Compilation", "Édition des liens", "Téléversement"], "nominal upload : etapes")
    verifie((code, s.resultat, s.pourcent, bp.lit_memoire(sortie)), (0, "succes", 100, BILAN), "nominal upload : succes et bilan")
    verifie((sum(t.startswith("Wrote ") and "compressed) at 0x" in t for t in lignes), "Writing '" in sortie, "Hash of data verified." in lignes),
            (2, False, True), "nominal upload : forme esptool 5.2.0 (deux Wrote, pas de Writing 'fichier' at 0x qui est la forme 5.4)")
    envoi = lignes[lignes.index("Uploading .pio/build/wled-essai/firmware.bin"):]
    pourcents = [ev["pourcent"] for ev in filter(None, map(bp.Suivi("upload", 2).ligne, envoi))]
    verifie(pourcents[:6], [None, 0, 50, 99, 0, 50], "nominal upload : chaque zone va de 0 a 99, la suivante repart de 0")
    code, sortie, _ = lance_faux(["run", "-e", "wled-essai", "-t", "upload"], scenario={"*": {"upload": {"cr": True}}})
    s, lignes = bp.Suivi("upload", 2), lignes_de(sortie)
    progres = [t for t in lignes if "Writing at" in t]
    verifie((len(progres), all(t.count("\r") >= 3 for t in progres), bp.lit_memoire(sortie)), (2, True, BILAN),
            "nominal upload en mode cr : une ligne par zone, mises a jour separees par \\r")
    verifie((etapes_vues(s, lignes), s.pourcent, s.resultat), (["Compilation", "Édition des liens", "Téléversement"], 100, "succes"),
            "nominal upload en mode cr : etapes et succes lus malgre les \\r")
    code, sortie, _ = lance_faux(["run", "-e", "wled-essai", "-t", "erase_upload", "--upload-port", "COM7"])
    s = bp.Suivi("erase_upload", 2)
    verifie(etapes_vues(s, lignes_de(sortie)), ["Compilation", "Édition des liens", "Effacement de la flash", "Téléversement"],
            "nominal erase_upload : l'effacement vient avant l'envoi")
    verifie((code, s.resultat), (0, "succes"), "nominal erase_upload : succes")
    code, sortie, _ = lance_faux(["run", "-e", "wled-essai", "-t", "nobuild", "-t", "upload"])
    s = bp.Suivi("upload", 2)
    verifie(etapes_vues(s, lignes_de(sortie)), ["Téléversement"], "nominal nobuild upload : ni compilation ni liens")
    verifie((code, s.nb_o, s.resultat, bp.lit_memoire(sortie)), (0, 0, "succes", None), "nominal nobuild upload : succes, pas de bilan")
    code, sortie, _ = lance_faux(["run", "-e", "wled-essai"], scenario={"wled-essai": {"build": {"code": 1}}})
    verifie((code, sortie.rstrip().endswith("seconds"), "[FAILED]" in sortie, bp.lit_memoire(sortie)), (1, True, True, None),
            "nominal en echec (code 1) : [FAILED] a la fin, pas de bilan retenu")


def test_faux_pio_scenario():
    scenario = {"*": {"build": {"lignes": ["general {env}"], "code": 5}},
                "wled-a": {"build": {"lignes": ["debut {env}", "@pause 0.4", "fin {env}"], "delai": 0}},
                "wled-b": {"upload": {"lignes": ["envoi seul"]}}}
    debut = time.monotonic()
    code, sortie, _ = lance_faux(["run", "-e", "wled-a"], scenario=scenario)
    verifie((code, sortie.splitlines()), (0, ["debut wled-a", "fin wled-a"]), "scenario : lignes de l'env, {env} remplace, code 0")
    verifie(time.monotonic() - debut >= 0.4, True, "scenario : @pause S attend S secondes")
    verifie(lance_faux(["run", "-e", "wled-z"], scenario=scenario)[:2], (5, "general wled-z\n"), "scenario : \"*\" et code de sortie 5")
    code, sortie, _ = lance_faux(["run", "-e", "wled-b", "-t", "upload"], scenario=scenario)
    verifie((code, sortie.splitlines()), (0, ["envoi seul"]), "scenario : cible upload de l'env")
    code, sortie, _ = lance_faux(["run", "-e", "wled-b"], scenario=scenario)
    verifie((code, "general wled-b" in sortie), (5, True), "scenario : l'env sans cas pour cette cible retombe sur \"*\"")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        code, _, _ = lance_faux(["run", "-e", "wled-o"], scenario={"*": {"build": {"lignes": [], "o": 4}}}, cwd=tmp)
        objets = sorted(p.name for p in (Path(tmp) / ".pio/build/wled-o/src").glob("*.o"))
        verifie((code, objets), (0, [f"f{i}.cpp.o" for i in range(4)]), "scenario : o = fichiers .o dans .pio/build/<env>/src du cwd")


def test_faux_pio_sans_tampon():
    """La premiere ligne arrive avant la fin du processus : sortie sans tampon, comme le veut la lecture ligne a ligne.

    Lance SANS -u (la serie le passe) : seuls les flush=True du faux pio sont alors juges."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        scenario = Path(tmp) / "s.json"
        scenario.write_text(json.dumps({"*": {"build": {"lignes": ["premiere", "@pause 20", "derniere"]}}}), encoding="utf-8")
        fils = subprocess.Popen([sys.executable, "-S", str(FAUX_PIO), "run", "-e", "x"], cwd=tmp, stdout=subprocess.PIPE,
                                text=True, env={**os.environ, faux_pio.VAR_SCENARIO: str(scenario)})
        try:
            debut = time.monotonic()
            verifie((fils.stdout.readline().strip(), time.monotonic() - debut < 10), ("premiere", True),
                    "sans tampon : premiere ligne lue pendant la pause")
        finally:
            fils.kill()
            fils.communicate()


def test_faux_pio_journal():
    env = {"MSYSTEM": "MINGW64", "PLATFORMIO_UPLOAD_PORT": "COM99", "PLATFORMIO_EXTRA_SCRIPTS": "x.py", "PYTHONIOENCODING": "utf-8",
           "PLATFORMIO_FORCE_ANSI": "true", "PYTHONUTF8": "1"}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        code, _, lignes = lance_faux(["run", "-e", "wled-j", "-t", "upload", "--upload-port", "COM7"], journal=True, env_ajout=env, cwd=tmp)
        debut, fin = lignes[0], lignes[-1]
        verifie([x["type"] for x in lignes], ["debut", "fin"], "journal : une ligne debut et une ligne fin")
        verifie((debut["argv"], debut["env"], debut["cible"], debut["cibles"], debut["port"]),
                (["run", "-e", "wled-j", "-t", "upload", "--upload-port", "COM7"], "wled-j", "upload", ["upload"], "COM7"),
                "journal : arguments, env, cible et port")
        verifie(Path(debut["cwd"]).resolve(), Path(tmp).resolve(), "journal : cwd")
        verifie((debut["msystem"], debut["platformio_upload_port"], debut["platformio_extra_scripts"], debut["pythonioencoding"],
                 debut["force_ansi"], debut["pythonutf8"]),
                ("MINGW64", "COM99", "x.py", "utf-8", "true", "1"), "journal : variables heritees")
        verifie((fin["code"], fin["pid"] == debut["pid"]), (0, True), "journal : fin avec le code de sortie")
    _, _, lignes = lance_faux(["run", "-e", "wled-j"], journal=True)
    verifie([lignes[0][k] for k in ("msystem", "platformio_upload_port", "platformio_extra_scripts", "force_ansi")], [None] * 4,
            "journal : variables absentes de l'environnement = None")
    code, _, lignes = lance_faux(["run", "-e", "wled-j"], journal=True, scenario={"*": {"build": {"lignes": [], "code": 7}}})
    verifie((code, lignes[-1]["code"]), (7, 7), "journal : code du scenario")
    verifie(lance_faux(["run", "-e", "wled-j"])[2], [], "journal : sans variable, aucun journal")
    for argv, ajout in ((["run", "-e", "wled-j"], {faux_pio.VAR_SCENARIO: "absent.json"}), (["run", "-e", "wled-j", "-t", "buildfs"], {})):
        code, _, lignes = lance_faux(argv, journal=True, env_ajout=ajout)     # scenario illisible ou appel refuse : le debut est deja ecrit
        verifie((code != 0, [x["type"] for x in lignes], lignes[0]["argv"] if lignes else None), (True, ["debut"], argv),
                f"journal : debut ecrit en premier, sans fin si le faux pio plante ou refuse l'appel ({argv[-1]})")
    verifie("buildfs" in lignes[0]["erreur"], True, "journal : un appel refuse garde sa raison dans le champ erreur")


def vivant(pid):
    sortie = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
    return str(pid) in sortie.split()


def attend_mort(pid, limite_s=3.0):
    """Vrai si le processus a disparu dans la limite (sondage toutes les 0,1 s, pas de delai fixe)."""
    fin = time.monotonic() + limite_s
    while vivant(pid) and time.monotonic() < fin:
        time.sleep(0.1)
    return not vivant(pid)


def test_faux_pio_petit_fils():
    """petit_fils : un sous-processus qui survit au faux pio, pour verifier l'arret de l'arbre (taskkill /T /F)."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        scenario, journal = Path(tmp) / "s.json", Path(tmp) / "j.jsonl"
        scenario.write_text(json.dumps({"*": {"build": {"lignes": ["fin"], "petit_fils": True}}}), encoding="utf-8")
        env = {**os.environ, faux_pio.VAR_SCENARIO: str(scenario), faux_pio.VAR_JOURNAL: str(journal)}
        # sortie vers un fichier : le petit-fils herite du tuyau, une lecture jusqu'a la fin d'un tuyau l'attendrait 60 s
        with open(Path(tmp) / "sortie.txt", "w", encoding="utf-8") as sortie:
            code = subprocess.run([sys.executable, "-S", "-u", str(FAUX_PIO), "run", "-e", "x"], cwd=tmp, env=env, stdout=sortie,
                                  timeout=60).returncode
        pids = [json.loads(x)["pid"] for x in journal.read_text(encoding="utf-8").splitlines() if '"petit_fils"' in x]
        try:
            verifie((code, len(pids), vivant(pids[0]) if pids else None), (0, 1, True), "petit_fils : pid journalise, vivant apres la fin du faux pio")
        finally:
            for pid in pids:
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        verifie(attend_mort(pids[0]) if pids else None, True, "petit_fils : tue par taskkill (attente jusqu'a 3 s)")


def main():
    for t in (test_ansi_et_chemins, test_compilation, test_cache, test_liens, test_envoi, test_retours_chariot, test_envoi_cable_reel, test_succes_et_echec, test_actions,
              test_effacement, test_memoire, test_journal_reel, test_faux_pio_arguments, test_faux_pio_nominal,
              test_faux_pio_scenario, test_faux_pio_sans_tampon, test_faux_pio_journal, test_faux_pio_petit_fils):
        try:
            t()
        except Exception as e:      # un test qui plante est un echec, les suivants tournent
            verifie(f"{type(e).__name__}: {e}", "", f"{t.__name__} : exception")
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s) : {ECHECS}")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(main())
