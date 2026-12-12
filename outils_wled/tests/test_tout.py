"""Banc de tous les bancs : lance chaque test_*.py de ce dossier en sous-processus, VERT si tous sortent a 0.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_tout [test_modules ...] ; code de sortie 0 = vert.
Sans argument, tous les bancs sauf celui-ci, par ordre alphabetique ; avec des noms, ceux-la seulement.
Une ligne par banc (VERT ou ROUGE, duree) ; sous un banc rouge ou expire, toutes ses lignes KO et Traceback, puis
la fin de sa sortie.
Pas de parallelisme : plusieurs bancs demarrent des serveurs et le poste est charge.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent
RACINE = DOSSIER.parents[1]          # racine du depot : -m ne trouve outils_wled que depuis elle
DELAI = 600                          # secondes par banc


def lance(nom):
    """Execute un banc ; rend (code de sortie, duree en s, sortie). Code None si le delai est depasse."""
    debut = time.monotonic()
    banc = subprocess.Popen([sys.executable, "-m", f"outils_wled.tests.{nom}"], cwd=RACINE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                            env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    try:
        sortie, _ = banc.communicate(timeout=DELAI)
        code = banc.returncode
    except subprocess.TimeoutExpired:
        # Tout l'arbre : les serveurs du banc gardent les tuyaux ouverts, tuer le seul banc laisserait communicate() attendre.
        # shortcut: taskkill est propre a Windows (poste unique du fork) ; passer a killpg si les bancs tournent ailleurs.
        subprocess.run(["taskkill", "/PID", str(banc.pid), "/T", "/F"], capture_output=True)
        try:
            sortie, _ = banc.communicate(timeout=10)
        except subprocess.TimeoutExpired:     # un orphelin hors de l'arbre tient encore le tuyau : on n'attend plus
            sortie = ""
        code, sortie = None, f"{sortie}\ndelai de {DELAI} s depasse"
    return code, time.monotonic() - debut, sortie


def main():
    noms = sys.argv[1:] or sorted(p.stem for p in DOSSIER.glob("test_*.py") if p.stem != Path(__file__).stem)
    echecs = []
    for nom in noms:
        code, duree, sortie = lance(nom)
        print(f"{'VERT ' if code == 0 else 'ROUGE'} {nom} ({duree:.0f} s)", flush=True)
        if code != 0:
            echecs.append(nom)
            lignes = sortie.splitlines()
            ko = [ligne for ligne in lignes if ligne.startswith("KO") or "Traceback" in ligne]
            print("\n".join("    " + ligne for ligne in ko + (["..."] if ko else []) + lignes[-30:]), flush=True)
    print()
    print("VERT" if not echecs else f"ROUGE : {len(echecs)} echec(s)")
    return 0 if not echecs else 1


if __name__ == "__main__":
    sys.exit(main())
