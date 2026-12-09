"""Banc de la page de l'annuaire WLED (annuaire_page.PAGE) et de son bloc Modules (annuaire_page_modules).

Lancement depuis la racine du depot : python -m outils_wled.tests.test_annuaire_page ; code de sortie 0 = vert.
Contenu seulement (chaines) : ni navigateur ni port ouvert. Le rendu se verifie a l'oeil (capture headless de la tache 7).
"""
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

DOSSIER = tempfile.mkdtemp(prefix="banc_page_wled_")
os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER          # avant tout import d'acces_web (via annuaire_outils)

from outils_wled.annuaire import annuaire_outils, annuaire_page, annuaire_page_modules as bloc  # noqa: E402

ECHECS = []
DOSSIER_CODE = Path(__file__).resolve().parents[1] / "annuaire"
PAGE = annuaire_page.PAGE


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def section_page():
    print("== Page ==")
    for attendu in ('id="modules"', "/modules/apercu", "/modules/ecrit", "X-Annuaire", "<title>Annuaire WLED</title>",
                    "<h1>Annuaire WLED</h1>", "7810-7819", "Ajouter à la liste", "IP changée", "Hyperion actif",
                    "modules.json a changé, aperçu relancé", "Écrire"):
        verifie(attendu in PAGE, True, f"PAGE contient {attendu!r}")
    bas = PAGE.lower()
    for interdit in ("lieu", "pont", "tasmota", "a_port_com", "a_part", "/ports", "debits"):
        verifie(interdit in bas, False, f"PAGE sans {interdit!r} (sous-chaine, casse ignoree)")
    verifie(("\u2014" in PAGE, "\u2013" in PAGE), (False, False), "PAGE sans tiret cadratin ni demi-cadratin")
    verifie(("/*MODULES_" in PAGE, "<!--MODULES_" in PAGE, "LIEUX" in PAGE), (False, False, False), "points d'accroche remplaces")
    # Texte venu du reseau (nom, version, erreur, diff) : textContent seulement. Le seul innerHTML de la page est
    # celui des icones SVG statiques ; le bloc Modules n'en a aucun.
    verifie(("innerHTML" in bloc.JS, "innerHTML" in bloc.HTML), (False, False), "bloc Modules sans innerHTML")
    verifie(PAGE.count("innerHTML"), 1, "PAGE : un seul innerHTML (icones SVG statiques)")
    # Relecture demandee pendant une relecture en vol (ex. apres « Ecrire ») : retenue par un drapeau, reprise dans le finally.
    verifie(bool(re.search(r"if \(enCoursModules\) \{\s*relireModules = true;\s*return;\s*\}", bloc.JS)), True,
            "chargeModules : un appel pendant une relecture pose relireModules")
    verifie(bool(re.search(r"finally \{\s*enCoursModules = false;\s*if \(relireModules\) \{\s*relireModules = false;\s*chargeModules\(\);\s*\}",
                           bloc.JS)), True, "chargeModules : la relecture retenue repart dans le finally")
    for nom in ("CSS", "HTML", "JS"):
        verifie(isinstance(getattr(bloc, nom), str) and bool(getattr(bloc, nom)), True, f"annuaire_page_modules.{nom} : chaine non vide")


def section_serveur():
    print("== Serveur ==")
    verifie(annuaire_outils.PAGE is PAGE, True, "annuaire_outils sert annuaire_page.PAGE")
    source = (DOSSIER_CODE / "annuaire_outils.py").read_text(encoding="utf-8")
    verifie(("pas encore disponible" in source, "ModuleNotFoundError" in source), (False, False), "page de repli retiree du serveur")


def section_taille():
    print("== Taille ==")
    for nom in ("annuaire_page.py", "annuaire_page_modules.py"):
        n = len((DOSSIER_CODE / nom).read_text(encoding="utf-8").splitlines())
        verifie(n < 500, True, f"{nom} : {n} lignes (< 500)")


def principal():
    try:
        section_page()
        section_serveur()
        section_taille()
    finally:
        shutil.rmtree(DOSSIER, ignore_errors=True)
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(principal())
