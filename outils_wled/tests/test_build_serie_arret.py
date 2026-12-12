"""Banc de outils_wled.outils.build.build_serie (3/3) : arret doux et immediat, `fin` avant la liberation, flux `depuis`. Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_build_serie_arret
Cible : le faux pio (scenarios a pauses, petit-fils qui survit au faux pio pour verifier que l'arbre est tue) et le faux module ; les
envois reseau qu'il faut bloquer ou compter passent par un faux `ota`. Chaque banc finit par un arret immediat des series et le
kill des petits-fils (aide_serie.Banc) : aucun processus orphelin.
"""
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest import mock

from outils_wled.tests import aide_serie as aide      # d'abord : pose OUTILS_WLED_DOSSIER
from outils_wled.tests.aide_serie import Banc, attend, attend_mort, de_type, fin_env, module, verifie, RELEASE
from outils_wled.outils.build import build_serie
from outils_wled.outils.build.build_serie import Ligne

A, B, C = "wled-a", "wled-b", "wled-c"
PAUSE = {"lignes": ["debut", "@pause 30"]}      # un pio qui ne finit pas tout seul


def reseau(env):
    return Ligne(env, "reseau", hote="127.0.0.1:9")


def fiche(*a):
    return {"nom": "20260101-000000_avant-flash"}


def essai_arret_doux():
    with Banc() as b:
        b.scenario({A: {"build": {"lignes": ["debut", "@pause 1.0", "fin"]}}})
        s = b.serie()
        s.lance([Ligne(A, "cable"), Ligne(B, "cable"), Ligne(C, "cable")], ["compiler"])
        verifie(attend(lambda: len(b.appels()) == 1), True, "arret doux : le premier pio tourne")
        s.arrete(False)
        evenements = b.attend(s)
        fin = de_type(evenements, "fin")[0]
        verifie((fin_env(evenements, A)["resultat"], fin["resultat"], fin["succes"], fin["non_lances"], fin["echecs"], fin["arretes"]),
                ("succes", "arrete", [A], [B, C], [], []), "arret doux : l'env en cours finit, aucun env suivant")
        verifie((b.appels(), [e["env"] for e in de_type(evenements, "debut") if e["env"]]), ([["run", "-e", A]], [A]), "arret doux : un seul pio, aucun debut d'env suivant")
    with Banc() as b:
        vus, debut = [], threading.Event()

        def ota_lent(env, hote, binaire, rapporte, *, arret, **kw):
            debut.set()
            for _ in range(15):
                vus.append(arret())
                time.sleep(0.03)
            return {}
        s = b.serie(sauvegarde=fiche, ota=ota_lent)
        s.lance([reseau(A), reseau(B)], ["upload"])
        verifie(debut.wait(20), True, "arret doux pendant un envoi reseau : l'envoi a commence")
        s.arrete(False)
        evenements = b.attend(s)
        verifie((len(vus), set(vus), fin_env(evenements, A)["resultat"], de_type(evenements, "fin")[0]["non_lances"]), (15, {False}, "succes", [B]),
                "arret doux : arret() reste faux pour l'envoi reseau, qui va au bout ; l'env suivant ne part pas")
    with Banc() as b:
        s = b.serie()
        s.arrete(False)
        s.arrete(True)
        verifie((s.en_cours(), s.evenements), (False, []), "arrete() sans serie en cours : sans effet")


def essai_arret_immediat_pio():
    with Banc() as b:
        b.scenario({A: {"build": {**PAUSE, "petit_fils": True}}})
        interroges = []
        s = b.serie(builds=lambda: interroges.append(1) or [])
        s.lance([Ligne(A, "cable"), Ligne(B, "cable")], ["compiler"])
        verifie(attend(lambda: bool(b.petits_fils())), True, "arret immediat : pio et petit-fils tournent")
        verifie((s.controle([Ligne(A, "cable")], ["compiler"]), s.en_cours(), len(interroges)), (["un lancement est déjà en cours"], True, 1),
                "controle pendant une serie : refus, sans interroger builds (ses pio seraient comptes, la requete dure 49 s)")
        try:
            s.lance([Ligne(B, "cable")], ["compiler"])
            erreur = None
        except RuntimeError as e:
            erreur = str(e)
        verifie(erreur, "un lancement est déjà en cours", "lance pendant une serie : refuse")
        s.arrete(False)
        time.sleep(0.3)
        verifie(s.en_cours(), True, "arret doux : ne tue pas le pio en cours")
        pid_pio, pid_fils = b.debuts()[0]["pid"], b.petits_fils()[0]
        debut = time.monotonic()
        s.arrete(True)
        evenements = b.attend(s, 15)
        verifie(time.monotonic() - debut < 10, True, "arret immediat : la serie finit vite")
        verifie((attend_mort(pid_pio), attend_mort(pid_fils)), (True, True), "arret immediat : le pio et son petit-fils sont morts (arbre tue)")
        fin = de_type(evenements, "fin")[0]
        verifie(([(e["action"], e["motif"], e["arret"]) for e in de_type(evenements, "echec")], fin_env(evenements, A)["resultat"], fin_env(evenements, A)["statuts"]),
                ([("compiler", "arrêt immédiat : arbre de processus pio tué", True)], "arrete", {"compiler": "echec"}),
                "arret immediat : env « arrete », motif en clair, echec marque arret (la page n'ecrit pas « Échec : »)")
        verifie((fin["resultat"], fin["arretes"], fin["echecs"], fin["non_lances"]), ("arrete", [A], [], [B]), "arret immediat : fin, l'env suivant n'est pas lance")
        verifie(s.en_cours(), False, "arret immediat : en_cours() faux a la fin")
    with Banc() as b:
        b.scenario({A: {"upload": {"lignes": ["Uploading .pio/build/wled-a/firmware.bin", "@pause 30"]}}})
        s = b.serie()
        s.lance([Ligne(A, "cable", "COM7")], ["compiler", "upload"])
        verifie(attend(lambda: len(b.appels()) == 2), True, "arret immediat par cable : l'envoi tourne")
        s.arrete(True)
        evenements = b.attend(s, 15)
        verifie(([e["motif"] for e in de_type(evenements, "echec")], fin_env(evenements, A)["statuts"]),
                (["arrêt immédiat : arbre de processus pio tué, le module peut être à moitié flashé"], {"compiler": "succes", "upload": "echec"}),
                "arret immediat pendant un envoi par cable : avertissement du module a moitie flashe")
    with Banc() as b:
        trace = []
        ota = lambda *a, **k: trace.append("ota") or {}                       # noqa: E731
        s2 = b.serie(sauvegarde=lambda *a: (s2.arrete(True), fiche())[1], ota=ota)
        evenements = b.lance(s2, [reseau(A)], ["compiler", "upload"])
        verifie((trace, de_type(evenements, "echec"), fin_env(evenements, A)["resultat"], fin_env(evenements, A)["statuts"], b.appels()),
                ([], [], "arrete", {"compiler": "succes", "upload": "annulee"}, [["run", "-e", A]]),
                "arret immediat entre deux etapes : l'envoi ne part pas, le reste est « annulee », aucun echec signale")
        s3 = b.serie(sauvegarde=lambda *a: (s3.arrete(True), fiche())[1], info=lambda h: None)
        evenements = b.lance(s3, [Ligne(B, "cable", "COM7", "127.0.0.1:9")], ["compiler", "upload"])
        verifie((de_type(evenements, "echec"), fin_env(evenements, B)["resultat"], fin_env(evenements, B)["statuts"], b.appels()[-1]),
                ([], "arrete", {"compiler": "succes", "upload": "annulee"}, ["run", "-e", B]),
                "arret immediat avant le pio d'envoi par cable : le fils ne part pas")


def essai_arret_immediat_reseau():
    with Banc() as b:
        debut = threading.Event()

        def ota_bloque(env, hote, binaire, rapporte, *, arret, **kw):
            debut.set()
            while not arret():
                time.sleep(0.02)
            raise InterruptedError("envoi interrompu")
        s = b.serie(sauvegarde=fiche, ota=ota_bloque)
        s.lance([reseau(A), reseau(B)], ["upload"])
        verifie(debut.wait(20), True, "arret immediat reseau : l'envoi a commence")
        s.arrete(True)
        evenements = b.attend(s, 15)
        motif = de_type(evenements, "echec")[0]["motif"]
        verifie((motif.startswith("arrêt immédiat : envoi interrompu, état du module non garanti"), "ancienne" in motif, fin_env(evenements, A)["resultat"]),
                (True, False, "arrete"), "arret immediat reseau : arret() coupe l'envoi, message sans « ancienne release »")
        verifie((de_type(evenements, "fin")[0]["arretes"], de_type(evenements, "fin")[0]["non_lances"]), ([A], [B]), "arret immediat reseau : l'env suivant ne part pas")
    with Banc() as b, module(coupure=None) as (hote, etat):                 # le module prend le firmware puis ne revient jamais
        b.firmware(A)
        s = b.serie(retour=(30.0, 15.0, 0.05))
        s.lance([Ligne(A, "reseau", hote=hote)], ["upload"])
        verifie(attend(lambda: etat["demarre_a"] == float("inf")), True, "arret immediat reseau reel : le module a pris le firmware et reste muet")
        debut = time.monotonic()
        s.arrete(True)
        evenements = b.attend(s, 15)
        motif = de_type(evenements, "echec")[0]["motif"]
        verifie((time.monotonic() - debut < 5, motif.startswith("arrêt immédiat : envoi interrompu"), "ancienne" in motif, etat["release"], fin_env(evenements, A)["resultat"]),
                (True, True, False, RELEASE, "arrete"), "arret immediat reseau reel : attente du retour coupee ; le module a deja la nouvelle release et le message ne dit rien d'autre")


def essai_fin_avant_liberation():
    with Banc() as b:
        s = b.serie()
        reel = s._ajoute

        def lent(type_, env, **champs):
            if type_ == "fin":
                time.sleep(0.3)               # fenetre ou une serie libre sans son `fin` se verrait
            return reel(type_, env, **champs)
        s._ajoute = lent
        s.lance([Ligne(A, "cable")], ["compiler"])
        etats = []
        while True:
            libre = not s.en_cours()
            etats.append((libre, any(e["type"] == "fin" for e in s.depuis(0, 0))))
            if libre:
                break
            time.sleep(0.002)
        verifie(((True, False) in etats, etats[-1]), (False, (True, True)), "fin : jamais une serie libre sans son evenement fin")
        b.attend(s)
    with Banc() as b:
        s = b.serie()
        s.lance([Ligne(A, "cable")], ["compiler"])
        while s.en_cours():
            pass
        verifie(s.depuis(0, 0)[-1]["type"], "fin", "fin : des que en_cours() est faux, depuis(n, 0) contient fin (boucle serree)")


def essai_tue_arbre():
    """tue_arbre : jamais de taskkill sur un processus fini, delai a taskkill, kill() de secours quand taskkill ne tue pas (Windows)."""
    cas = [("taskkill reussi", dict(retour=0), 1, False), ("taskkill : code non nul", dict(retour=128), 1, True),
           ("taskkill introuvable (OSError)", dict(panne=OSError("introuvable")), 1, True),
           ("taskkill trop long (TimeoutExpired)", dict(panne=subprocess.TimeoutExpired("taskkill", 15)), 1, True),
           ("processus deja fini", dict(retour=0, fini=True), 0, False)]
    for libelle, kw, taskkill_attendus, kill_attendu in cas:
        appels, tues = [], []

        def taskkill(commande, **options):
            appels.append((commande, options))
            if "panne" in kw:
                raise kw["panne"]
            return SimpleNamespace(returncode=kw["retour"])
        proc = SimpleNamespace(pid=4242, poll=lambda: 0 if kw.get("fini") else None, kill=lambda: tues.append(1))
        with mock.patch.object(build_serie.subprocess, "run", taskkill):
            build_serie.tue_arbre(proc)
        verifie((len(appels), len(tues) == 1), (taskkill_attendus, kill_attendu), f"tue_arbre : {libelle}")
        if appels:
            verifie((appels[0][0], appels[0][1].get("timeout") is not None), (["taskkill", "/T", "/F", "/PID", "4242"], True),
                    f"tue_arbre : taskkill de l'arbre du pid, avec un delai ({libelle})")


def essai_depuis():
    with Banc() as b:
        s = b.serie()
        evenements = b.lance(s, [Ligne(A, "cable")], ["compiler"])
        n = len(evenements)
        verifie(([e["n"] for e in evenements] == list(range(1, n + 1)), [e["n"] for e in s.depuis(3, 0)] == list(range(4, n + 1)), s.depuis(n, 0)),
                (True, True, []), "depuis : numeros 1..n, rejeu depuis un numero, rien apres le dernier")
        debut = time.monotonic()
        verifie(s.depuis(n, 0.4), [], "depuis : sans nouvel evenement, rend [] apres l'attente")
        verifie(0.35 <= time.monotonic() - debut < 2.0, True, "depuis : attend `attente` secondes")
        cpu = time.process_time()
        s.depuis(n, 1.0)
        verifie(time.process_time() - cpu < 0.3, True, "depuis : attente sans attente active (temps CPU)")
        threading.Timer(0.3, lambda: s._ajoute("etape", None, x=1)).start()
        debut = time.monotonic()
        vus = s.depuis(n, 10.0)
        verifie(([e["n"] for e in vus], 0.25 <= time.monotonic() - debut < 3.0), ([n + 1], True), "depuis : un nouvel evenement reveille l'attente tout de suite")
        reel, build_serie.MAX_EVENEMENTS = build_serie.MAX_EVENEMENTS, 6
        try:
            b.lance(s, [Ligne(A, "cable")], ["compiler"])
        finally:
            build_serie.MAX_EVENEMENTS = reel
        garde = s.depuis(0, 0)
        verifie((len(garde), garde[-1]["n"] == s.numero, garde[-1]["type"], garde[0]["n"] == s.numero - 5), (6, True, "fin", True),
                "evenements : bornes a MAX_EVENEMENTS, les plus recents gardes, numerotation continue")
        verifie([e["n"] for e in s.depuis(s.numero - 2, 0)], [s.numero - 1, s.numero], "depuis : rejeu par rang dans une liste bornee (premier numero > 1)")


if __name__ == "__main__":
    sys.exit(aide.lance_bancs(essai_arret_doux, essai_arret_immediat_pio, essai_arret_immediat_reseau, essai_fin_avant_liberation, essai_depuis,
                               essai_tue_arbre))
