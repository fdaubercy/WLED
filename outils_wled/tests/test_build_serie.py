"""Banc de outils_wled.outils.build.build_serie (1/3) : controle, commandes de pio, ordre des etapes, echecs, evenements. Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_build_serie
Les autres bancs : test_build_serie_reseau (envoi reseau, PIN, verification par cable) et test_build_serie_arret (arrets, flux).
Cible : le faux pio (tests/faux_pio.py, lance comme le fera la serie) dans un depot d'essai temporaire ; sauvegarde, envoi reseau et
etat du module sont remplaces par des espions (aucun module ici). Journaux, references et sauvegardes vont dans des dossiers
temporaires, jamais dans outils_wled/sauvegardes/. Aucun vrai pio, aucun vrai module, aucun port COM.
"""
import contextlib
import io
import json
import os
import re
import sys
import threading
import types
from unittest import mock

from outils_wled.tests import aide_serie as aide      # d'abord : pose OUTILS_WLED_DOSSIER
from outils_wled.tests.aide_serie import Banc, attend, de_type, fin_env, verifie
from outils_wled.outils.build import build_serie
from outils_wled.outils.build.build_serie import Ligne

os.environ.update(MSYSTEM="MINGW64", PLATFORMIO_UPLOAD_PORT="COM99", PLATFORMIO_EXTRA_SCRIPTS="x.py")     # le fils ne doit pas les voir
A, B, C = "wled-a", "wled-b", "wled-c"
SANS_HOTE = "Sauvegarde : sauvegarde sautée (adresse du module inconnue)"
NON_VERIFIE = "Vérification : non vérifié : adresse du module inconnue"
BILAN = {"flash": [1334963, 1572864], "ram": [85848, 327680]}


def reseau(env, hote="127.0.0.1:9"):
    return Ligne(env, "reseau", hote=hote)


def refus(serie, *args, **kw):
    """Message du RuntimeError de lance ; None si le lancement part ; « Type: message » si lance plante autrement (un bug)."""
    try:
        serie.lance(*args, **kw)
    except RuntimeError as erreur:
        return str(erreur)
    except Exception as erreur:         # noqa: BLE001
        return f"{type(erreur).__name__}: {erreur}"
    return None


def espions(banc):
    """(trace, sauvegarde, ota) : espions qui notent ce que la serie leur passe et le nombre d'appels de pio deja faits."""
    trace = []

    def sauvegarde(dossier, env, hote, origine):
        trace.append(("sauvegarde", env, hote, origine, len(banc.appels())))
        return {"nom": "20260101-000000_avant-flash"}

    def envoie(env, hote, binaire, rapporte, **kw):
        trace.append(("ota", env, hote, binaire, kw, len(banc.appels())))
        for etape, pourcent in (("controle", 0), ("deverrouillage", 10), ("envoi", 50), ("redemarrage", 90), ("termine", 100)):
            rapporte(etape, pourcent, f"detail {etape}")
        return {}
    return trace, sauvegarde, envoie


def essai_controle():
    with Banc() as b:
        s, cable, port = b.serie(), Ligne(A, "cable", "COM7"), []
        cas = [("cable valide", [cable], ["compiler", "upload"], []),
               ("erase_upload par cable", [cable], ["erase_upload"], []),
               ("reseau valide", [reseau(B)], ["upload"], []),
               ("compiler seul : ni port ni hote", [Ligne(A, "cable"), Ligne(B, "reseau")], ["compiler"], []),
               ("action inconnue", [cable], ["buildfs"], ["action inconnue : 'buildfs'"]),
               ("aucune action", [cable], [], ["aucune action cochée"]),
               ("upload et erase_upload", [cable], ["upload", "erase_upload"], ["upload et erase_upload : l'un ou l'autre, pas les deux"]),
               ("aucun env", [], ["compiler"], ["aucun environnement coché"]),
               ("env inconnu", [Ligne("wled-z", "cable", "COM7")], ["compiler"], ["wled-z : environnement inconnu"]),
               ("env avec chemin", [Ligne("..\\x", "cable", "COM7")], ["compiler"], ["..\\x : environnement inconnu"]),
               ("env deux fois", [cable, Ligne(A, "cable", "COM8")], ["upload"], ["wled-a : coché deux fois"]),
               ("erase_upload par le reseau", [reseau(B)], ["erase_upload"], ["wled-b : erase_upload se fait par câble seulement"]),
               ("hote absent par le reseau", [reseau(B, "")], ["upload"], ["wled-b : adresse du module à saisir"]),
               ("env sans OTA", [reseau("wled-sans-ota")], ["upload"], ["wled-sans-ota : pas d'OTA dans ce firmware (WLED_DISABLE_OTA)"]),
               ("methode inconnue", [Ligne(A, "wifi", "COM7")], ["upload"], ["wled-a : méthode invalide 'wifi'"]),
               ("deux lignes sur un port", [cable, Ligne(B, "cable", "COM7")], ["upload"],
                ["COM7 : port demandé par plusieurs envs (wled-a, wled-b)"])]
        for libelle, lignes, actions, attendu in cas:
            verifie(s.controle(lignes, actions), attendu, f"controle : {libelle}")
        for invalide in ("", "COM", "com7", "COM1234", "COM7 ", "/dev/ttyUSB0"):
            verifie(s.controle([Ligne(A, "cable", invalide)], ["upload"]), [f"wled-a : port COM invalide {invalide!r} (COMn attendu)"],
                    f"controle : port {invalide!r} invalide")
        verifie([s.controle([Ligne(A, "cable", p)], ["upload"]) for p in ("COM1", "COM123")], [[], []], "controle : COM1 et COM123 valides")
        for etat, attendu in (("tenu", ["COM7 : port tenu par un autre programme"]), ("absent", ["COM7 : port absent"]),
                              ("inconnu", []), ("libre", [])):
            verifie(b.serie(port_libre=lambda p, e=etat: port.append(p) or e).controle([cable], ["upload"]), attendu, f"controle : port {etat}")
        verifie(port, ["COM7"] * 4, "controle : port_libre interroge une fois par port, avec le nom du port")
        port.clear()
        b.serie(port_libre=lambda p: port.append(p) or "libre").controle([cable, Ligne(B, "reseau", hote="h")], ["compiler"])
        verifie(port, [], "controle : sans envoi, aucun port n'est ouvert")
        appels = []
        verifie(b.serie(builds=lambda: appels.append(1) or []).controle([cable], ["compiler"]), [], "controle : aucun build en cours")
        verifie(appels, [1], "controle : builds interroge une seule fois")
        b.serie(builds=lambda: appels.append(2) or []).controle([], ["compiler"])
        verifie(appels, [1], "controle : builds (49 s) pas interroge quand autre chose refuse deja")
        verifie(b.serie(builds=lambda: [A, C]).controle([cable], ["compiler"]), ["un build est déjà en cours (wled-a, wled-c)"],
                "controle : build en cours")
        verifie(b.serie(builds=lambda: None).controle([cable], ["compiler"]), ["builds en cours : vérification impossible"],
                "controle : detection des builds impossible (None) = refus")
        s3 = b.serie()
        try:
            s3.lance([Ligne("wled-z", "cable", "COM7")], ["upload", "erase_upload"])
            erreur = None
        except RuntimeError as e:
            erreur = str(e)
        verifie(erreur, "upload et erase_upload : l'un ou l'autre, pas les deux ; wled-z : environnement inconnu",
                "lance refuse : RuntimeError, motifs joints par « ; »")
        verifie((s3.en_cours(), s3.evenements, b.appels()), (False, [], []), "lance refuse : aucun evenement, aucun pio")
        for libelle, ligne, attendu in (
                ("port entier", Ligne(A, "cable", 7), "wled-a : port et adresse du module : du texte attendu"),
                ("adresse entiere", Ligne(B, "reseau", hote=5), "wled-b : port et adresse du module : du texte attendu"),
                ("nom en liste (non hachable)", Ligne(["x"], "cable", "COM7"), "['x'] : environnement inconnu"),
                ("nom entier", Ligne(5, "cable", "COM7"), "5 : environnement inconnu"),
                ("pas une Ligne", {"env": A}, "ligne invalide : une Ligne est attendue")):
            verifie(refus(b.serie(), [ligne], ["upload"]), attendu, f"controle : {libelle} = un motif de refus, jamais une exception")
    with Banc() as b:
        (b.depot / "platformio.ini").write_text("pas une section\n", encoding="utf-8")
        motifs = b.serie().controle([Ligne(A, "cable")], ["compiler"])
        verifie((len(motifs), motifs[0].startswith("environnements illisibles : platformio.ini illisible"), motifs[1]),
                (2, True, "wled-a : environnement inconnu"), "controle : platformio.ini illisible dit en clair")


def essai_commandes():
    with Banc() as b:
        def commandes(lignes, actions, **kw):
            avant = len(b.appels())
            b.lance(b.serie(**kw), lignes, actions)
            return b.appels()[avant:]
        compile_ = ["run", "-e", A]
        envoi = lambda cible: ["run", "-e", A, "-t", cible, "--upload-port", "COM7"]
        cable = Ligne(A, "cable", "COM7")
        verifie(commandes([cable], ["compiler"]), [compile_], "commande : compiler seul = run -e <env>, sans port")
        verifie(commandes([cable], ["upload"]), [envoi("upload")], "commande : upload par cable sans compiler = un seul pio, upload + --upload-port (sans nobuild)")
        verifie(commandes([cable], ["compiler", "upload"]), [compile_, envoi("upload")], "commande : compiler + upload par cable = compilation puis upload")
        verifie(commandes([cable], ["erase_upload"]), [envoi("erase_upload")], "commande : erase_upload par cable sans compiler = un seul pio")
        verifie(commandes([Ligne(A, "cable", "COM12"), Ligne(B, "cable", "COM3")], ["compiler", "upload"]),
                [compile_, envoi("upload")[:-1] + ["COM12"], ["run", "-e", B], ["run", "-e", B, "-t", "upload", "--upload-port", "COM3"]],
                "commande : un env apres l'autre, chacun avec son port")
        _, sauvegarde, ota = espions(b)
        verifie(commandes([reseau(B)], ["upload"], sauvegarde=sauvegarde, ota=ota), [["run", "-e", B]], "commande : upload par le reseau = une compilation, pas de port")
        verifie(commandes([reseau(B)], ["compiler", "upload"], sauvegarde=sauvegarde, ota=ota), [["run", "-e", B]], "commande : compiler + upload par le reseau = une seule compilation")
        commandes([cable], ["compiler"])
        debut = b.debuts()[-1]
        verifie((debut["msystem"], debut["platformio_upload_port"], debut["platformio_extra_scripts"]), (None, None, None),
                "environnement du fils : ni MSYSTEM, ni PLATFORMIO_UPLOAD_PORT, ni PLATFORMIO_EXTRA_SCRIPTS (poses dans le banc)")
        verifie((debut["pythonioencoding"], debut["pythonutf8"], debut["force_ansi"]), ("utf-8", "1", "true"), "environnement du fils : utf-8 et couleurs ANSI")
        verifie(os.path.normcase(os.path.realpath(debut["cwd"])), os.path.normcase(os.path.realpath(b.depot)), "le fils tourne dans la racine du depot")
        verifie(os.environ.get("MSYSTEM"), "MINGW64", "l'environnement de l'outil lui-meme n'est pas modifie")
        os.environ["OUTILS_WLED_PIO"] = aide.FAUX_PIO
        try:
            verifie(commandes([cable], ["compiler"], pio=None), [compile_], "pio absent : OUTILS_WLED_PIO designe le pio")
            verifie(build_serie.commande_pio(), [sys.executable, "-S", "-u", aide.FAUX_PIO], "commande_pio : un .py part avec le Python courant, sans site ni tampon")
        finally:
            del os.environ["OUTILS_WLED_PIO"]
        verifie(build_serie.commande_pio("C:/x/pio.exe"), ["C:/x/pio.exe"], "commande_pio : un executable part tel quel")
        verifie(build_serie.commande_pio(), [str(build_serie.PIO_PENV)], "commande_pio : par defaut le pio du penv")
        for action, etape in (("upload", "Téléversement"), ("erase_upload", "Effacement de la flash")):
            evenements = b.lance(b.serie(), [cable], ["compiler", action])
            verifie([e["etape"] for e in de_type(evenements, "etape", A) if "commande" in e], ["Pré-build", etape],
                    f"depart des fils pio ({action}) : la compilation part en « Pré-build », l'envoi ne s'annonce pas comme un pre-build")
            evenements = b.lance(b.serie(), [cable], [action])
            verifie([e["etape"] for e in de_type(evenements, "etape", A) if "commande" in e], [etape],
                    f"depart des fils pio ({action} sans compiler) : un seul fils pio, celui de l'envoi")
        verifie([d["erreur"] for d in b.debuts()], [None] * len(b.debuts()), "commandes : le faux pio (liste blanche des cibles) n'a refuse aucun appel")


def essai_ordre():
    with Banc() as b:
        trace, sauvegarde, ota = espions(b)
        evenements = b.lance(b.serie(sauvegarde=sauvegarde, ota=ota), [reseau(B), reseau(C, "127.0.0.1:8")], ["compiler", "upload"],
                             pins={B: "abcd"}, forcer={C})
        verifie([(t[0], t[1], t[-1]) for t in trace], [("sauvegarde", B, 1), ("ota", B, 1), ("sauvegarde", C, 2), ("ota", C, 2)],
                "ordre : compilation, sauvegarde, envoi pour chaque env (appels de pio deja faits : 1 puis 2)")
        kw, binaire = trace[1][4], trace[1][3]
        verifie((trace[0][2:4], trace[1][2], binaire), (("127.0.0.1:9", "avant-flash"), "127.0.0.1:9", b.depot / ".pio" / "build" / B / "firmware.bin"),
                "ordre : sauvegarde « avant-flash » du bon module, firmware.bin de l'env")
        verifie((kw["pin"], kw["forcer"], trace[3][4]["pin"], trace[3][4]["forcer"], callable(kw["arret"]), kw["retour"]),
                ("abcd", False, "", True, True, aide.RETOUR), "envoi : PIN de l'env, forcer par env, arret() et delais passes a build_ota")
        etapes = [(e["etape"], e["pourcent"]) for e in de_type(evenements, "etape", B) if "commande" not in e and e["etape"] != "Sauvegarde"
                  and e["etape"] not in ("Compilation", "Édition des liens", "Pré-build")]
        verifie(etapes, [("Contrôle du module", 0), ("Déverrouillage", 10), ("Téléversement", 50), ("Redémarrage", 90), ("Vérification", 100)],
                "evenements d'envoi : les etapes de build_ota portent les noms de la page")
        sauvegardes = [e for e in de_type(evenements, "etape", B) if e["etape"] == "Sauvegarde"]
        verifie([(e["action"], e["detail"]) for e in sauvegardes], [("upload", "sauvegarde 20260101-000000_avant-flash")], "evenement de sauvegarde")
        verifie((fin_env(evenements, B)["statuts"], fin_env(evenements, B)["resultat"], de_type(evenements, "fin")[0]["succes"]),
                ({"compiler": "succes", "upload": "succes"}, "succes", [B, C]), "fin_env et fin : tout est reussi")
        types_ = [e["type"] for e in evenements]
        verifie((types_[0], types_[-1], [e["n"] for e in evenements] == list(range(1, len(evenements) + 1))), ("debut", "fin", True),
                "evenements : debut en premier, fin en dernier, numeros 1, 2, 3...")
        verifie((evenements[0]["env"], evenements[0]["actions"], evenements[0]["lignes"][0]),
                (None, ["compiler", "upload"], {"env": B, "methode": "reseau", "port": "", "hote": "127.0.0.1:9"}), "debut de la serie : lignes et actions")
        verifie(de_type(evenements, "debut", B)[0], {"n": de_type(evenements, "debut", B)[0]["n"], "type": "debut", "env": B,
                "actions": ["compiler", "upload"], "methode": "reseau", "port": "", "hote": "127.0.0.1:9"}, "debut d'un env")


def essai_echecs():
    with Banc() as b:
        b.scenario({A: {"build": {"lignes": ["Compiling x.o", "src/a.cpp:1: error: boom", "[FAILED] Took 1 seconds"], "code": 1}}})
        trace, sauvegarde, ota = espions(b)
        evenements = b.lance(b.serie(sauvegarde=sauvegarde, ota=ota), [reseau(A), reseau(B)], ["compiler", "upload"])
        verifie([(e["action"], e["motif"], e["extrait"], e["arret"]) for e in de_type(evenements, "echec")],
                [("compiler", "pio a échoué (code de sortie 1)", ["src/a.cpp:1: error: boom"], False)],
                "echec de compilation : motif et extrait d'erreur de pio, pas un arret")
        verifie((fin_env(evenements, A)["resultat"], fin_env(evenements, A)["statuts"]), ("echec", {"compiler": "echec", "upload": "annulee"}),
                "echec de compilation : l'env echoue, l'envoi est annule")
        verifie([(t[0], t[1]) for t in trace], [("sauvegarde", B), ("ota", B)], "echec de compilation : ni sauvegarde ni envoi pour cet env, l'env suivant continue")
        fin = de_type(evenements, "fin")[0]
        verifie((fin["succes"], fin["echecs"], fin["arretes"], fin["non_lances"], fin["resultat"]), ([B], [A], [], [], "termine"), "fin : succes, echecs, rien d'arrete")
        verifie(de_type(evenements, "memoire", A), [], "pas de bilan memoire apres une compilation ratee")
    with Banc() as b:
        b.scenario({A: {"upload": {"code": 2}}})
        evenements = b.lance(b.serie(), [Ligne(A, "cable", "COM7")], ["compiler", "upload"])
        verifie(([(e["action"], e["motif"]) for e in de_type(evenements, "echec")], fin_env(evenements, A)["statuts"]),
                ([("upload", "pio a échoué (code de sortie 2)")], {"compiler": "succes", "upload": "echec"}), "echec d'envoi par cable : motif, compilation gardee")
        verifie(([e for e in de_type(evenements, "etape") if e["etape"] == "Vérification"], fin_env(evenements, A)["avertissements"]),
                ([], [SANS_HOTE]), "echec d'envoi par cable : pas de verification, la sauvegarde sautee reste dite")
    with Banc() as b:
        evenements = b.lance(b.serie(), [Ligne(A, "cable", "COM7")], ["upload"])
        verifie((fin_env(evenements, A)["resultat"], fin_env(evenements, A)["statuts"], fin_env(evenements, A)["avertissements"]),
                ("succes", {"upload": "succes"}, [SANS_HOTE, NON_VERIFIE]), "cable sans hote : sauvegarde sautee et « non vérifié » sont des avertissements, pas des echecs")
        details = [e["detail"] for e in de_type(evenements, "etape", A) if e["detail"].startswith("avertissement")]
        verifie(details, ["avertissement : sauvegarde sautée (adresse du module inconnue)", "avertissement : non vérifié : adresse du module inconnue"],
                "cable sans hote : les avertissements sont aussi des evenements")
        evenements = b.lance(b.serie(info=lambda h: 1 / 0), [Ligne(B, "cable", "COM7", "")], ["erase_upload"])
        verifie((fin_env(evenements, B)["resultat"], fin_env(evenements, B)["statuts"]), ("succes", {"erase_upload": "succes"}), "erase_upload par cable : reussi, rien a verifier")
        verifie(b.appels()[-1], ["run", "-e", B, "-t", "erase_upload", "--upload-port", "COM7"], "erase_upload par cable : la derniere commande")
        etat = []
        evenements = b.lance(b.serie(port_libre=lambda p: etat.append(p) or "inconnu"), [Ligne(A, "cable", "COM7")], ["upload"])
        verifie(fin_env(evenements, A)["avertissements"][0], "Port : COM7 : état inconnu (pyserial absent ou illisible), envoi tenté", "port inconnu : avertissement, l'envoi est tenté")
        verifie(fin_env(evenements, A)["resultat"], "succes", "port inconnu : l'env reussit")
    with Banc() as b:
        for libelle, panne in (("module injoignable (OSError)", OSError("injoignable")), ("autre sauvegarde en cours", RuntimeError("une autre opération de sauvegarde est en cours"))):
            def sauvegarde(*a, panne=panne):
                raise panne
            trace, _, ota = espions(b)
            evenements = b.lance(b.serie(sauvegarde=sauvegarde, ota=ota), [reseau(B)], ["compiler", "upload"])
            verifie(([(e["action"], e["motif"]) for e in de_type(evenements, "echec")], fin_env(evenements, B)["statuts"], trace),
                    ([("upload", f"sauvegarde avant-flash impossible, rien n'a été envoyé : {panne}")], {"compiler": "succes", "upload": "echec"}, []),
                    f"sauvegarde ratee par le reseau ({libelle}) : l'env echoue avant tout envoi")
        for libelle, panne, motif in (("RuntimeError de build_ota", RuntimeError("PIN requis ou refusé"), "PIN requis ou refusé"),
                                      ("ValueError de build_ota", ValueError("adresse du module invalide"), "adresse du module invalide"),
                                      ("exception imprevue", KeyError("x"), "erreur inattendue : KeyError('x')")):
            def ota_en_panne(*a, panne=panne, **k):
                raise panne
            sauvegarde = espions(b)[1]
            with contextlib.redirect_stderr(io.StringIO()):          # le garde-fou ecrit la trace de l'exception sur stderr
                evenements = b.lance(b.serie(sauvegarde=sauvegarde, ota=ota_en_panne), [reseau(B), reseau(C)], ["upload"])
            fin = de_type(evenements, "fin")[0]
            verifie(([e["motif"] for e in de_type(evenements, "echec")], fin["echecs"], fin["non_lances"], fin["resultat"]),
                    ([motif, motif], [B, C], [], "termine"), f"envoi en panne ({libelle}) : motif tel quel, l'env suivant essaie aussi, fin emis")
        evenements = b.lance(b.serie(pio="C:/introuvable/pio.exe"), [Ligne(A, "cable")], ["compiler"])
        verifie(de_type(evenements, "echec")[0]["motif"].startswith("pio introuvable ou non lançable : "), True, "pio introuvable : echec en clair")
        verifie(any(j.read_text(encoding="utf-8").splitlines()[-1].startswith("--- non lancé : pio introuvable") for j in (b.donnees / "journaux").glob("*.log")),
                True, "pio introuvable : le journal dit « non lancé »")


def essai_lance():
    with Banc() as b:
        cable = Ligne(A, "cable", "COM7")
        for libelle, kw, debut in (("pins entier", {"pins": 5}, "pins :"), ("pins : PIN entier", {"pins": {A: 5}}, "pins :"),
                                   ("pins : env entier", {"pins": {5: "x"}}, "pins :"), ("forcer = un texte", {"forcer": A}, "forcer :"),
                                   ("forcer : env entier", {"forcer": [5]}, "forcer :"), ("forcer entier", {"forcer": 5}, "forcer :")):
            s = b.serie()
            motif = refus(s, [cable], ["compiler"], **kw)
            verifie((motif is not None and motif.startswith(debut), s.en_cours(), s.evenements, b.appels()), (True, False, [], []),
                    f"lance : {libelle} refuse avant tout demarrage, la serie reste libre")
        trace, sauvegarde, ota = espions(b)
        for forcer in ([B], (B,), {B}):
            b.lance(b.serie(sauvegarde=sauvegarde, ota=ota), [reseau(B)], ["upload"], pins={B: "abcd"}, forcer=forcer)
        verifie([t[4]["forcer"] for t in trace if t[0] == "ota"], [True] * 3, "lance : forcer accepte en liste, en tuple et en ensemble")
        s = b.serie()
        with mock.patch.object(build_serie.threading.Thread, "start", side_effect=RuntimeError("can't start new thread")):
            motif = refus(s, [cable], ["compiler"], pins={A: "9876"})
        verifie((motif, s.en_cours(), "9876" in repr(vars(s)), s.evenements), ("can't start new thread", False, False, []),
                "lance : le fil ne demarre pas : l'erreur remonte, la serie est libre, le PIN est oublie")
        verifie(fin_env(b.lance(s, [cable], ["compiler"]), A)["resultat"], "succes", "lance : une serie qui n'a pas demarre peut etre relancee")


def essai_controle_concurrent():
    """Un controle lance pendant que lance attend `builds` (49 s en vrai) ne doit pas effacer les ports « inconnus » de lance."""
    with Banc() as b:
        porte, appels = threading.Event(), []

        def builds():
            appels.append(1)
            if len(appels) == 1:
                porte.wait(10)               # le controle de lance attend ici, son port COM7 deja note « inconnu »
            return []
        s = b.serie(builds=builds, port_libre={"COM7": "inconnu", "COM8": "libre"}.get)
        fil = threading.Thread(target=lambda: s.lance([Ligne(A, "cable", "COM7")], ["upload"]), daemon=True)
        fil.start()
        verifie(attend(lambda: appels), True, "controle concurrent : lance attend builds")
        motifs = s.controle([Ligne(B, "cable", "COM8")], ["upload"])
        porte.set()
        fil.join(10)
        evenements = b.attend(s)
        verifie((motifs, fin_env(evenements, A)["avertissements"][:1]), ([], ["Port : COM7 : état inconnu (pyserial absent ou illisible), envoi tenté"]),
                "controle concurrent : l'etat de la serie qui demarre n'est pas ecrase")


def essai_garde_fou():
    with Banc() as b:
        def ota_en_panne(*a, **k):
            raise KeyError("x")
        sortie = io.StringIO()
        with contextlib.redirect_stderr(sortie):
            evenements = b.lance(b.serie(sauvegarde=espions(b)[1], ota=ota_en_panne), [reseau(B)], ["compiler", "upload"])
        echec = de_type(evenements, "echec")[0]
        verifie((echec["action"], echec["motif"], fin_env(evenements, B)["statuts"]),
                ("upload", "erreur inattendue : KeyError('x')", {"compiler": "succes", "upload": "echec"}),
                "garde-fou : l'echec porte l'action en cours, dont le statut passe a echec")
        verifie(("Traceback" in sortie.getvalue(), "KeyError" in sortie.getvalue()), (True, True), "garde-fou : la trace de l'exception va sur stderr")
    with Banc() as b:
        b.donnees.mkdir(parents=True)
        (b.donnees / "journaux").write_text("pas un dossier", encoding="utf-8")
        evenements = b.lance(b.serie(), [Ligne(A, "cable")], ["compiler"])
        verifie((b.appels(), de_type(evenements, "echec")[0]["motif"].startswith("journal impossible à ouvrir, pio non lancé : "), fin_env(evenements, A)["statuts"]),
                ([], True, {"compiler": "echec"}), "journal impossible a ouvrir : ouvert avant le pio, qui n'est pas lance ; l'env echoue en clair")


def essai_memoire_et_journaux():
    with Banc() as b:
        s = b.serie()
        evenements = b.lance(s, [Ligne(A, "cable", "COM7")], ["compiler", "upload"])
        memoire = de_type(evenements, "memoire")
        verifie([(e["env"], e["flash"], e["ram"]) for e in memoire], [(A, BILAN["flash"], BILAN["ram"])], "memoire : un seul bilan (la compilation, pas l'envoi)")
        suivant = evenements[evenements.index(memoire[0]) + 1]
        verifie((suivant["type"], suivant.get("etape")), ("etape", "Sauvegarde"), "memoire : emis des la fin de la compilation, avant la sauvegarde")
        journaux = sorted((b.donnees / "journaux").glob("*.log"))
        verifie([re.fullmatch(r"\d{8}-\d{6}-wled-a-(compiler|upload)\.log", j.name) is not None for j in journaux], [True, True], "journaux : <AAAAMMJJ>-<HHMMSS>-<env>-<action>.log")
        textes = {j.name.rsplit("-", 1)[1]: j.read_text(encoding="utf-8").splitlines() for j in journaux}
        verifie((textes["compiler.log"][0], textes["compiler.log"][-1], textes["upload.log"][0]),
                ("--- pio run -e wled-a", "--- code de sortie 0", "--- pio run -e wled-a -t upload --upload-port COM7"), "journal : commande en tete, code de sortie a la fin")
        verifie(any("[SUCCESS]" in x for x in textes["compiler.log"]), True, "journal : la sortie de pio y est")
        faux_temps = types.SimpleNamespace(strftime=lambda f: "20260101-000000", monotonic=build_serie.time.monotonic)
        reel, build_serie.time = build_serie.time, faux_temps
        try:
            for _ in range(2):
                s._journal("wled-a", "compiler", "x").close()
        finally:
            build_serie.time = reel
        verifie(sorted(p.name for p in (b.donnees / "journaux").glob("20260101*")), ["20260101-000000-wled-a-compiler-2.log", "20260101-000000-wled-a-compiler.log"],
                "journal : deux fichiers dans la meme seconde, le second prend le suffixe -2")
    with Banc() as b:
        ram, flash = "RAM:   [===       ]  26.2% (used 85848 bytes from 327680 bytes)", "Flash: [========  ]  84.9% (used 1334963 bytes from 1572864 bytes)"
        bruit, succes = [f"bruit {i}" for i in range(1500)], ["[SUCCESS] Took 1 seconds"]
        for libelle, lignes, attendu in (("bilan dans la fin de la sortie", bruit + [ram, flash] + succes, [BILAN]),
                                         ("bilan noye sous 1500 lignes", [ram, flash] + bruit + succes, [])):
            b.scenario({"*": {"build": {"lignes": lignes, "delai": 0}}})
            evenements = b.lance(b.serie(), [Ligne(A, "cable")], ["compiler"])
            verifie([{"flash": e["flash"], "ram": e["ram"]} for e in de_type(evenements, "memoire")], attendu,
                    f"memoire : {libelle} (seule la fin de la sortie est gardee en memoire, 400 lignes)")
    with Banc() as b:
        b.scenario({"*": {"build": {"o": 4}}})
        s = b.serie()
        evenements = b.lance(s, [Ligne(A, "cable")], ["compiler"])
        verifie([e["pourcent"] for e in de_type(evenements, "etape") if e.get("etape") == "Compilation"], [None, None], "pourcentage : sans reference, la compilation n'en a pas")
        verifie(json.loads((b.donnees / "references.json").read_text(encoding="utf-8")), {A: 4}, "references.json : nombre de .o du build reussi")
        n = len(s.evenements)
        b.lance(s, [Ligne(A, "cable")], ["compiler"])
        verifie([(e["pourcent"], e["detail"]) for e in s.depuis(n) if e.get("etape") == "Compilation"], [(25, "1/4 fichiers"), (50, "2/4 fichiers")], "pourcentage : calcule sur la reference memorisee")
        b.scenario({A: {"build": {"code": 1, "o": 9}}})
        b.lance(s, [Ligne(A, "cable")], ["compiler"])
        verifie(json.loads((b.donnees / "references.json").read_text(encoding="utf-8")), {A: 4}, "references.json : une compilation ratee ne la change pas")
        for abime in ("pas du json", "[1, 2]", json.dumps({A: "x"}), json.dumps({A: -3}), json.dumps({A: True})):
            (b.donnees / "references.json").write_text(abime, encoding="utf-8")
            b.scenario({})
            evenements = b.lance(s, [Ligne(A, "cable")], ["compiler"])
            verifie(fin_env(evenements, A)["resultat"], "succes", f"references.json abime ({abime!r}) : ignore, la serie continue")
    with Banc() as b:
        b.scenario({"*": {"upload": {"cr": True}}})
        evenements = b.lance(b.serie(), [Ligne(A, "cable", "COM7")], ["upload"])
        envoi = [e["pourcent"] for e in de_type(evenements, "etape", A) if e.get("etape") == "Téléversement" and "commande" not in e]
        lignes = [e["texte"] for e in de_type(evenements, "ligne", A) if "Writing at" in e["texte"]]
        verifie((len(lignes), envoi), (2, [None, 99, 99, 100]),
                "sortie lue en octets, coupee sur \\n seul : une ligne par zone d'esptool (pas une par \\r), 99 % par zone puis 100 % au [SUCCESS]")
        verifie(([("\r" in t or "\x1b" in t) for t in lignes], ["100.0%" in t for t in lignes]), ([False, False], [True, True]),
                "evenement ligne : sans ANSI ni \\r, la derniere mise a jour de la ligne")
        brut = next(p.read_bytes() for p in (b.donnees / "journaux").glob("*-upload*.log") if b"--upload-port" in p.read_bytes())
        verifie((b"\x1b[K" in brut, b"\r" in brut), (True, True), "journal : la sortie brute, avec ses couleurs ANSI et ses \\r")


def essai_relance_penv():
    """Incident de la plateforme (verification d'esptool expiree, builder/main.py:52) : un seul pio relance, une seule fois."""
    incident = {"lignes": ["Error in package configuration: TimeoutExpired", "TypeError: cannot unpack non-iterable NoneType object"],
                "code": 1}
    cable = Ligne(A, "cable", "COM7")
    for libelle, cas, debuts, resultat in (("incident puis succes", {"essais": [incident, {}]}, 2, "succes"),
                                           ("incident deux fois", {"essais": [incident, incident]}, 2, "echec"),
                                           ("erreur de compilation ordinaire", {"lignes": ["src/a.cpp:1: error: boom"], "code": 1}, 1, "echec")):
        with Banc() as b:
            b.scenario({A: {"build": cas}})
            evenements = b.lance(b.serie(), [cable], ["compiler"])
            relances = [e for e in de_type(evenements, "etape", A) if "relancé une fois" in e["detail"]]
            verifie((len(b.appels()), fin_env(evenements, A)["resultat"], len(relances)), (debuts, resultat, debuts - 1),
                    f"relance penv : {libelle} -> {debuts} pio, env {resultat}, {debuts - 1} relance annoncee")
            verifie(len(list((b.donnees / "journaux").glob(f"*-{A}-compiler*.log"))), debuts, f"relance penv : {libelle}, un journal par essai")


if __name__ == "__main__":
    sys.exit(aide.lance_bancs(essai_controle, essai_commandes, essai_ordre, essai_echecs, essai_lance, essai_controle_concurrent,
                               essai_garde_fou, essai_memoire_et_journaux, essai_relance_penv))
