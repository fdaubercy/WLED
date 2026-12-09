"""Banc du lanceur et de la presence de l'annuaire WLED (annuaire_lanceur, annuaire_presence), porte de Tasmota.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_annuaire_lanceur ; code de sortie 0 = vert.
Le vrai faux module est lance sur un port libre (--local), puis arrete. Chaque processus cree par le banc est suivi
par un HANDLE ouvert des que son PID est connu : Windows ne recycle pas le PID, et le nettoyage (TerminateProcess
par handle, dans un finally) ne peut pas toucher un autre processus du poste.
"""
import ctypes
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DOSSIER = tempfile.mkdtemp(prefix="banc_lanceur_wled_")
os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER           # avant tout import d'acces_web (presence et lanceur l'importent)

from outils_wled.annuaire import annuaire_lanceur as al  # noqa: E402
from outils_wled.annuaire import annuaire_presence as pre  # noqa: E402
from outils_wled.annuaire import annuaire_registre as reg  # noqa: E402
from outils_wled.commun import acces_barre, acces_web  # noqa: E402

ECHECS = []
RACINE = Path(__file__).resolve().parents[2]          # racine du depot : -m ne trouve outils_wled que depuis elle
VIDE = Path(DOSSIER) / "racine_vide"                  # racine de temoin, et des faux outils de l'arbre
FAUX = reg.par_id("faux_module")

FAUX_PARENT = r'''
import os, subprocess, sys, time
fichier = sys.argv[1]
code = ("import os, sys, time; f = sys.argv[1]; open(f + '.tmp', 'w').write(str(os.getpid())); "
        "os.replace(f + '.tmp', f); time.sleep(60)")
enfant = subprocess.Popen([sys.executable, "-c", code, fichier + ".enfant"])
with open(fichier + ".tmp", "w") as f:
    f.write(f"{os.getpid()} {enfant.pid}")
os.replace(fichier + ".tmp", fichier)
time.sleep(60)
'''

# Lance avec cwd = racine (python -c : outils_wled s'importe depuis le repertoire courant).
# argv : mode (job | sans), fichier de sortie, port du faux module dans le job, port du faux module hors job, python.
MINI_ANNUAIRE = r'''
import json, os, sys, time
from outils_wled.annuaire import annuaire_lanceur as al
from outils_wled.annuaire import annuaire_registre as reg
mode, sortie, p_job, p_hors, python = sys.argv[1:6]
ok = al.rattache_au_job() if mode == "job" else None
faux = reg.par_id("faux_module")
hors = reg.Outil("faux_hors", faux.nom_acces, "h", faux.groupe, "i", "a", faux.module, faux.parametres, "http", "j",
                 dans_job=False)
lanceur = al.Lanceur(os.getcwd(), python=python)
pid_job = lanceur.lance(faux, ["--http", p_job, "--local"])
pid_hors = lanceur.lance(hors, ["--http", p_hors, "--local"])
lie = {id: info.get("lie") for id, info in lanceur.lances.items()}
with open(sortie + ".tmp", "w") as f:
    json.dump({"ok": ok, "moi": os.getpid(), "p_job": pid_job, "p_hors": pid_hors, "lie": lie}, f)
os.replace(sortie + ".tmp", sortie)
time.sleep(60)
'''

# --- suivi des processus du banc, par handle --------------------------------------------------------

K32 = ctypes.WinDLL("kernel32", use_last_error=True)
K32.OpenProcess.restype = ctypes.c_void_p
K32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
K32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
K32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
K32.CloseHandle.argtypes = [ctypes.c_void_p]
SUIVIS = {}         # pid -> handle


def garde(pid):
    """Ouvre (une fois) un handle sur un processus du banc ; le PID ne peut plus etre recycle."""
    pid = int(pid)
    if pid not in SUIVIS:
        h = K32.OpenProcess(0x1000 | 0x0001 | 0x00100000, 0, pid)    # query limited | terminate | synchronize
        if not h:
            raise OSError(f"OpenProcess({pid}) : erreur {ctypes.get_last_error()}")
        SUIVIS[pid] = h
    return pid


def vivant(pid):
    code = ctypes.c_uint32()
    h = SUIVIS.get(int(pid))
    if h is None:
        return acces_web.pid_vivant(pid)
    return bool(K32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259


def nettoie():
    for pid in list(SUIVIS):
        if vivant(pid):
            K32.TerminateProcess(SUIVIS[pid], 1)
    time.sleep(0.5)
    return [pid for pid in SUIVIS if vivant(pid)]


def attend(condition, delai=10.0):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.1)
    return condition()


def lit_pids(chemin, delai=15.0):
    """Entiers ecrits par un faux outil dans son fichier ; None si le fichier n'arrive pas."""
    if not attend(lambda: os.path.exists(chemin), delai):
        return None
    with open(chemin) as f:
        pids = [int(x) for x in f.read().split()]
    for p in pids:
        garde(p)
    return pids


def port_libre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def fiche_de(port, delai=20.0):
    """Fiche de presence du faux module sur ce port, une fois sa page prete ; None sinon."""
    chemin = acces_web.dossier_presence() / f"{port}.json"
    if not attend(lambda: chemin.exists() and pre.port_repond(port), delai):
        return None
    return json.loads(chemin.read_text(encoding="utf-8"))


# --- sections ---------------------------------------------------------------------------------------

def section_commande():
    """Commande, environnement et repertoire : Popen remplace, aucun processus lance."""
    print("== commande ==")
    lanceur = al.Lanceur(RACINE)
    verifie(lanceur.commande(FAUX, [])[2:4], ["-m", "outils_wled.outils.faux_module.faux_module"], "lancement en module")
    verifie(lanceur.commande(FAUX, ["--http", "7820"]),
            [sys.executable, "-u", "-m", FAUX.module, "--http", "7820", "--sans-navigateur"],
            "commande : python -u -m module, args puis --sans-navigateur")
    appels = []

    class FauxProcessus:
        pid = 999999

    def popen_qui(erreur=None):
        def faux(commande, **kw):
            appels.append((commande, kw))
            if erreur is not None and len(appels) == 1:
                raise erreur
            return FauxProcessus()
        return faux

    vrai = al.subprocess.Popen
    try:
        al.subprocess.Popen = popen_qui()
        lanceur.lance(FAUX, ["--http", "7820"])
        commande, kw = appels[0]
        env = kw["env"]
        verifie((kw["cwd"], env.get("PYTHONUTF8"), env.get("OUTILS_WLED_LANCE_PAR")), (str(RACINE), "1", "annuaire"),
                "cwd = racine, PYTHONUTF8=1, OUTILS_WLED_LANCE_PAR=annuaire")
        verifie(acces_web.VAR_JETON in env, False, "sans jeton d'annuaire : OUTILS_WLED_JETON absent")
        verifie(lanceur.lances["faux_module"], {"pid": 999999, "valeurs": {}, "lie": False}, "lances[id] sans valeurs")
        del appels[:]
        lanceur.jeton = "JetonCommunDeTest1234"
        lanceur.lance(FAUX, [], valeurs={"http": "7820"})
        verifie(appels[0][1]["env"].get(acces_web.VAR_JETON), "JetonCommunDeTest1234", "jeton de l'annuaire transmis")
        verifie(lanceur.derniers().get("faux_module"), {"http": "7820"}, "lance(valeurs=...) memorise les derniers choix")

        # Repli : seul OSError winerror 5 (breakaway refuse) relance sans CREATE_BREAKAWAY_FROM_JOB.
        hors = reg.Outil("faux_hors", "h", "h", reg.GROUPES[2], "i", "a", "m", [], "", "j", dans_job=False)
        del appels[:]
        al.subprocess.Popen = popen_qui(OSError(None, "Acces refuse", None, 5))
        lanceur.lance(hors, [])
        verifie([bool(kw["creationflags"] & al.CREATE_BREAKAWAY_FROM_JOB) for _, kw in appels], [True, False],
                "winerror 5 : relance une fois, sans CREATE_BREAKAWAY_FROM_JOB")
        verifie(lanceur.lances["faux_hors"]["lie"], True, "winerror 5 : lie True")
        verifie(lanceur.console("faux_hors")[1].startswith("[annuaire] outil lie a l'annuaire"), True,
                "winerror 5 : la console le dit en tete")
        del appels[:]
        al.subprocess.Popen = popen_qui(FileNotFoundError(2, "python introuvable"))
        try:
            al.Lanceur(RACINE).lance(hors, [])
            leve = None
        except OSError as e:
            leve = type(e).__name__
        verifie((leve, len(appels)), ("FileNotFoundError", 1), "TEMOIN autre OSError : remonte, pas de relance")
    finally:
        al.subprocess.Popen = vrai


def section_lance_et_console():
    print("== lance_et_console ==")
    lanceur = al.Lanceur(RACINE)
    port = port_libre()
    pid = garde(lanceur.lance(FAUX, ["--http", str(port), "--local"], valeurs={"http": str(port)}))
    fiche = fiche_de(port)
    if not verifie(fiche is not None, True, "lance_et_console : le vrai faux module repond sur son port libre"):
        print("\n".join(lanceur.console("faux_module")))
        return
    reel = garde(fiche["pid"])
    verifie((fiche["nom"], fiche["lance_par"]), ("faux module WLED", "annuaire"), "fiche : nom d'acces, lance_par annuaire")
    verifie(lanceur.lances.get("faux_module"), {"pid": pid, "valeurs": {"http": str(port)}, "lie": False},
            "lances[id] = pid + valeurs, lie False")
    lignes = lanceur.console("faux_module")
    verifie(lignes[0].startswith("[annuaire] lance "), True, "console : premiere ligne [annuaire] lance <date>")
    verifie(any(f"faux module WLED -> http://127.0.0.1:{port}/" in l for l in lignes), True, "console : annonce du module")

    e = next(x for x in pre.etat_outils(lanceur.lances, {}, None) if x["id"] == "faux_module")
    verifie((e["etat"], e["port"], e["lien"], e["peut_arreter"], e["lance_ailleurs"], e["console"]),
            ("marche", port, f"http://127.0.0.1:{port}/", True, False, True), "presence : marche, lance d'ici")
    verifie(acces_barre.outils_vivants(), [{"id": "faux_module", "nom": FAUX.nom, "port": port, "occupe": False}],
            "barre avec le vrai registre : le faux module WLED en cours")

    verifie(lanceur.arrete(FAUX, pid), True, "arrete d'un outil vivant -> True")
    verifie(attend(lambda: not vivant(pid) and not vivant(reel), 5), True, "arrete : lanceur et python reel morts")
    verifie(pre.port_repond(port), False, "arrete : port ferme")
    verifie("faux_module" in lanceur.lances, False, "arrete : lances[id] retire")
    e = next(x for x in pre.etat_outils(lanceur.lances, {"faux_module": {"http": port}}, None) if x["id"] == "faux_module")
    verifie(e["etat"], "arrete", "presence : arrete apres arret")

    port2 = port_libre()
    pid2 = garde(lanceur.lance(FAUX, ["--http", str(port2), "--local"]))
    fiche2 = fiche_de(port2)
    if fiche2:
        garde(fiche2["pid"])
    texte = (Path(DOSSIER) / "consoles" / "faux_module.log").read_text(encoding="utf-8")
    verifie((texte.count("[annuaire] lance "), f"127.0.0.1:{port}/" in texte), (1, False), "relance : console tronquee")
    verifie(lanceur.arrete(FAUX, pid2), True, "relance : arrete -> True")
    verifie(lanceur.arrete(FAUX, pid2), True, "arrete d'un PID deja mort : True, sans exception")

    temoin = al.Lanceur(VIDE)
    pid3 = garde(temoin.lance(FAUX, ["--http", str(port_libre()), "--local"]))
    verifie(attend(lambda: not vivant(pid3), 15), True, "TEMOIN racine sans outils_wled : le processus sort")
    verifie(any("No module named" in l for l in temoin.console("faux_module")), True,
            "TEMOIN racine sans outils_wled : -m ne trouve pas le module (cwd = racine compte)")


def section_console():
    print("== console ==")
    lanceur = al.Lanceur(RACINE)
    (Path(DOSSIER) / "consoles" / "faux.log").write_text("".join(f"ligne {i}\n" for i in range(250)), encoding="utf-8")
    lignes = lanceur.console("faux")
    verifie((len(lignes), lignes[-1]), (200, "ligne 249"), "console : 200 dernieres lignes par defaut")
    verifie(lanceur.console("faux", lignes=5), [f"ligne {i}" for i in range(245, 250)], "console(id, lignes=5)")
    verifie(lanceur.console("inconnu"), [], "TEMOIN console : outil jamais lance -> []")
    verifie(lanceur.console("../derniers"), [], "console : id hors motif refuse")


def section_arrete_arbre():
    print("== arrete_arbre ==")
    (VIDE / "banc_parent.py").write_text(FAUX_PARENT, encoding="utf-8")
    lanceur = al.Lanceur(VIDE)
    parent = reg.Outil("banc_parent", "p", "p", reg.GROUPES[2], "i", "a", "banc_parent", [], "", "j")

    # Temoin : tuer le seul python du parent laisse l'enfant vivre.
    garde(lanceur.lance(parent, [str(VIDE / "temoin.pid")]))
    pids = lit_pids(str(VIDE / "temoin.pid"))
    enfant = lit_pids(str(VIDE / "temoin.pid.enfant"))
    K32.TerminateProcess(SUIVIS[pids[0]], 1)
    attend(lambda: not vivant(pids[0]), 3)
    time.sleep(1.5)
    verifie((vivant(pids[0]), vivant(enfant[0])), (False, True), "TEMOIN arrete_arbre : tuer le seul parent laisse l'enfant")
    nettoie()

    pid = garde(lanceur.lance(parent, [str(VIDE / "arbre.pid")]))
    pids = lit_pids(str(VIDE / "arbre.pid"))              # python reel du parent, processus de l'enfant
    enfant = lit_pids(str(VIDE / "arbre.pid.enfant"))     # python reel de l'enfant
    tous = [pid] + pids + enfant
    verifie(all(vivant(p) for p in tous), True, "arrete_arbre : parent et enfant vivants")
    verifie(lanceur.arrete(parent, pid), True, "arrete_arbre : arrete -> True")
    verifie(attend(lambda: not any(vivant(p) for p in tous), 5), True, "arrete_arbre : tout l'arbre mort")


def mini_annuaire(mode, via_lanceur):
    """Mini-annuaire lancant deux faux modules (dans le job, hors job) ; rend (pid lance, info ou None).

    via_lanceur : par le python.exe du penv (lanceur + python reel), sinon par le python de base. info["reels"] :
    PID des python reels des deux faux modules (fiches de presence), suivis comme les autres.
    """
    sortie = str(Path(DOSSIER) / f"mini_{mode}_{int(via_lanceur)}.json")
    ports = [port_libre(), port_libre()]
    python = sys.executable if via_lanceur else getattr(sys, "_base_executable", sys.executable)
    p = subprocess.Popen([python, "-c", MINI_ANNUAIRE, mode, sortie, *map(str, ports), sys.executable],
                         cwd=str(RACINE), creationflags=al.CREATE_NO_WINDOW)
    garde(p.pid)
    if not attend(lambda: os.path.exists(sortie), 20):
        return p.pid, None
    with open(sortie) as f:
        info = json.load(f)
    for cle in ("moi", "p_job", "p_hors"):
        garde(info[cle])
    fiches = [fiche_de(port) for port in ports]
    if None in fiches:
        return p.pid, None
    info["reels"] = [garde(f["pid"]) for f in fiches]
    return p.pid, info


def taskkill_f(pid):
    subprocess.run(["taskkill", "/F", "/PID", str(pid)], creationflags=al.CREATE_NO_WINDOW,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def un_cas(mode, via_lanceur, libelle):
    """Mini-annuaire tue par taskkill /F ; rend (outil dans_job mort sous 3 s, outil hors job encore vivant)."""
    top, info = mini_annuaire(mode, via_lanceur)
    if not verifie(info is not None, True, f"{libelle} : mini-annuaire et ses deux faux modules demarres"):
        nettoie()
        return None, None
    job, hors = [info["p_job"], info["reels"][0]], [info["p_hors"], info["reels"][1]]
    verifie(all(vivant(p) for p in job + hors + [info["moi"]]), True, f"{libelle} : tout vit avant le kill")
    if mode == "job":
        verifie((info["ok"], info["lie"]), (True, {"faux_module": False, "faux_hors": False}),
                f"{libelle} : rattache_au_job() -> True, breakaway accepte (lie False)")
    # Mini via le lanceur : on tue ce que voit VS Code (le lanceur, sans /T) ; sinon le python qui tient le job.
    taskkill_f(top if via_lanceur else info["moi"])
    job_mort = attend(lambda: not any(vivant(p) for p in job), 3)
    time.sleep(0.5)
    hors_vit = all(vivant(p) for p in hors)
    nettoie()
    return job_mort, hors_vit


def section_taskkill_annuaire():
    print("== taskkill_annuaire ==")
    job_mort, hors_vit = un_cas("job", False, "taskkill_annuaire")
    verifie(job_mort, True, "taskkill_annuaire : outil dans_job mort sous 3 s")
    verifie(hors_vit, True, "taskkill_annuaire : outil hors job (dans_job=False) encore vivant")
    job_mort, _ = un_cas("sans", False, "TEMOIN sans job")
    verifie(job_mort, False, "TEMOIN sans rattache_au_job() : l'outil dans_job survit")
    job_mort, hors_vit = un_cas("job", True, "via lanceur penv")
    verifie((job_mort, hors_vit), (True, True), "via lanceur penv (kill du lanceur seul) : dans_job mort, hors vit")


def section_derniers():
    print("== derniers_memorises ==")
    al.Lanceur(RACINE).memorise("faux_module", {"http": "7820"})
    al.Lanceur(RACINE).memorise("autre", {"http": "7821"})
    d = al.Lanceur(RACINE).derniers()
    verifie((d["faux_module"]["http"], d["autre"]["http"]), ("7820", "7821"), "memorise : les autres ids gardes")
    (Path(DOSSIER) / "derniers.json").write_text("{pas du json", encoding="utf-8")
    verifie(al.Lanceur(RACINE).derniers(), {}, "derniers.json illisible -> {}")


def principal():
    VIDE.mkdir(parents=True, exist_ok=True)
    try:
        for section in (section_commande, section_lance_et_console, section_console, section_arrete_arbre,
                        section_taskkill_annuaire, section_derniers):
            try:
                section()
            except Exception as e:          # une section cassee ne doit pas empecher le nettoyage
                verifie(repr(e), "", f"{section.__name__} : exception")
            print()
    finally:
        restants = nettoie()
        verifie(restants, [], f"nettoyage : aucun processus de test restant ({len(SUIVIS)} suivis)")
        for h in SUIVIS.values():
            K32.CloseHandle(h)
        shutil.rmtree(DOSSIER, ignore_errors=True)
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(principal())
