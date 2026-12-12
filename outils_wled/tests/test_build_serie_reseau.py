"""Banc de outils_wled.outils.build.build_serie (2/3) : envoi par le reseau, PIN, release, verification apres un envoi par cable.
Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_build_serie_reseau
Cible : le faux module (fil, 127.0.0.1:0, vieux de 100 s) avec le vrai build_ota et les vraies sauvegardes, dans des dossiers
temporaires ; le faux pio tient lieu de pio. Le vrai module redemarre apres un envoi par cable (esptool) : le banc fait redemarrer
le faux module des que le faux pio recoit la cible d'envoi (aide_serie.au_flash). Aucun reseau reel, aucun port COM.
"""
import json
import socket
import sys
import time

from outils_wled.tests import aide_serie as aide      # d'abord : pose OUTILS_WLED_DOSSIER
from outils_wled.tests.aide_serie import Banc, au_flash, de_type, fin_env, module, redemarre, verifie, RELEASE
from outils_wled.commun import client_wled
from outils_wled.outils.build import build_sauvegarde
from outils_wled.outils.build.build_serie import Ligne

A, B, PIN = "wled-a", "wled-b", "x7Q9"       # un PIN en lettres : jamais confondu avec un chiffre d'un message ou d'un nom
CABLE = Ligne(A, "cable", "COM7")
VERIF_ECHEC = "le module n'a pas redémarré après le téléversement (uptime pas redescendu)"


def posts(etat, chemin="/update"):
    return len([r for r in etat["requetes"] if r == ("POST", chemin)])


def fuites(banc, evenements, secret):
    """Ou le secret apparait : evenements, fichiers des dossiers de donnees, de sauvegardes et du depot (journaux compris)."""
    trouve = ["evenements"] if secret in json.dumps(evenements, ensure_ascii=False) else []
    for dossier in (banc.donnees, banc.sauvegardes, banc.depot):
        trouve += [str(f.relative_to(banc.tmp)) for f in dossier.rglob("*") if f.is_file() and secret.encode() in f.read_bytes()]
    return trouve


def etapes_vues(evenements, env):
    vues = [e["etape"] for e in de_type(evenements, "etape", env)]
    return [e for i, e in enumerate(vues) if not i or e != vues[i - 1]]


def essai_reseau():
    with Banc() as b, module() as (hote, etat):
        b.firmware(B)
        evenements = b.lance(b.serie(), [Ligne(B, "reseau", hote=hote)], ["compiler", "upload"])
        verifie((fin_env(evenements, B)["resultat"], fin_env(evenements, B)["statuts"], fin_env(evenements, B)["avertissements"]),
                ("succes", {"compiler": "succes", "upload": "succes"}, []), "reseau : compilation, sauvegarde, envoi et verification reussis")
        verifie((etat["release"], posts(etat)), (RELEASE, 1), "reseau : un seul POST /update, firmware en place")
        requetes = etat["requetes"]
        verifie(requetes.index(("GET", "/cfg.json")) < requetes.index(("POST", "/update")), True, "reseau : la configuration est lue avant l'envoi")
        sauvegardes = sorted(p.name.split("_", 1)[1] for p in (b.sauvegardes / B).glob("*"))
        verifie(sauvegardes, ["avant-flash_cfg.json", "avant-flash_presets.json"], "reseau : sauvegarde avant-flash rangee par env")
        verifie(etapes_vues(evenements, B), ["Pré-build", "Compilation", "Édition des liens", "Sauvegarde", "Contrôle du module", "Téléversement",
                                             "Redémarrage", "Vérification"], "reseau : etapes dans l'ordre compiler, sauvegarder, televerser, verifier")
        verifie(len(de_type(evenements, "memoire", B)), 1, "reseau : bilan memoire de la compilation")
    with Banc() as b, module(release="AUTRE") as (hote, etat):
        b.firmware(B)
        ligne = Ligne(B, "reseau", hote=hote)
        evenements = b.lance(b.serie(), [ligne], ["upload"])
        verifie(([e["motif"] for e in de_type(evenements, "echec")], posts(etat), etat["release"]),
                ([f"release différente : module AUTRE, firmware {RELEASE}"], 0, "AUTRE"), "autre release : refus annonce avant l'envoi, rien n'est envoye")
        verifie((fin_env(evenements, B)["resultat"], fin_env(evenements, B)["statuts"]), ("echec", {"upload": "echec"}), "autre release : l'env echoue")
        evenements = b.lance(b.serie(), [ligne], ["upload"], forcer={B})
        verifie((fin_env(evenements, B)["resultat"], posts(etat), etat["release"]), ("succes", 1, RELEASE), "autre release : avec « forcer » le firmware part (skipValidation)")
        etat["demarre_a"] = time.monotonic() - 100             # le module revenu est jeune : un uptime de quelques secondes ne prouverait rien
        evenements = b.lance(b.serie(), [Ligne(B, "reseau", hote=hote)], ["upload"], forcer={"wled-c"})
        verifie(fin_env(evenements, B)["resultat"], "succes", "forcer d'un autre env : sans effet ici, le module a deja la bonne release")
    with Banc() as b, module(ota_lock=True) as (hote, etat):
        b.firmware(B)
        evenements = b.lance(b.serie(), [Ligne(B, "reseau", hote=hote)], ["upload"])
        verifie(([e["motif"] for e in de_type(evenements, "echec")], posts(etat)), (["OTA verrouillée dans les réglages de sécurité du module"], 0),
                "OTA verrouillee : motif du module, rien d'envoye")
    with Banc() as b:
        b.firmware(B)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            injoignable = f"127.0.0.1:{s.getsockname()[1]}"
        evenements = b.lance(b.serie(), [Ligne(B, "reseau", hote=injoignable)], ["compiler", "upload"])
        motif = de_type(evenements, "echec")[0]["motif"]
        verifie((motif.startswith("sauvegarde avant-flash impossible, rien n'a été envoyé : "), fin_env(evenements, B)["statuts"], len(b.appels())),
                (True, {"compiler": "succes", "upload": "echec"}, 1), "reseau, module injoignable : l'env echoue apres la compilation, avant tout envoi")
        verifie(list((b.sauvegardes).glob("**/*")), [], "reseau, module injoignable : aucune sauvegarde ecrite")


def essai_pin():
    with Banc() as b, module(pin=PIN) as (hote, etat):
        b.firmware(B)
        ligne, s = Ligne(B, "reseau", hote=hote), b.serie()
        evenements = b.lance(s, [ligne], ["upload"], pins={B: PIN})
        verifie((fin_env(evenements, B)["resultat"], etat["release"], posts(etat)), ("succes", RELEASE, 1), "PIN : module protege, le PIN de l'env deverrouille l'envoi")
        verifie((fuites(b, evenements, PIN), PIN in repr(vars(s))), ([], False), "PIN : absent des evenements, des journaux, des sauvegardes et de la serie une fois finie")
        try:
            s.lance([Ligne("wled-z", "reseau", hote=hote)], ["upload"], pins={"wled-z": PIN})
            refus = ""
        except RuntimeError as erreur:
            refus = str(erreur)
        verifie((refus, PIN in refus), ("wled-z : environnement inconnu", False), "PIN : absent du message d'un lancement refuse")
        for libelle, pins in (("faux PIN", {B: "zzzz"}), ("PIN d'un autre env", {"wled-c": PIN}), ("aucun PIN", None)):
            avant = posts(etat)
            etat["pin_ok"] = False
            evenements = b.lance(b.serie(), [ligne], ["upload"], pins=pins)
            verifie(([e["motif"] for e in de_type(evenements, "echec")], posts(etat) - avant), (["PIN requis ou refusé"], 0),
                    f"PIN : {libelle} = « PIN requis ou refusé », firmware pas envoye")
            verifie(fuites(b, evenements, next(iter((pins or {}).values()), "aucun-pin")), [], f"PIN : {libelle} : le PIN saisi n'est ecrit nulle part")


def essai_cable():
    reel = build_sauvegarde.prend
    with Banc() as b, module(coupure=0.5) as (hote, etat):
        b.firmware(A)
        trace = []

        def sauvegarde(*a):
            trace.append(("sauvegarde", len(b.appels())))
            return reel(*a)

        def info(h):
            r = client_wled.info(h)
            trace.append(("info", len(b.appels()), r["uptime"] >= 100))
            return r
        with au_flash(b, redemarre(etat)):
            evenements = b.lance(b.serie(sauvegarde=sauvegarde, info=info), [Ligne(A, "cable", "COM7", hote)], ["compiler", "upload"])
        verifie((fin_env(evenements, A)["resultat"], fin_env(evenements, A)["statuts"], fin_env(evenements, A)["avertissements"]),
                ("succes", {"compiler": "succes", "upload": "succes"}, []), "cable : compilation, sauvegarde, envoi et verification reussis")
        verifie(trace, [("sauvegarde", 1), ("info", 1, True)], "cable : sauvegarde puis uptime d'avant, apres la compilation et avant l'envoi")
        marques = [e.get("commande") or e["etape"] for e in de_type(evenements, "etape", A)
                   if "commande" in e or e["etape"] in ("Sauvegarde", "Vérification")]
        verifie(marques, ["pio run -e wled-a", "Sauvegarde", "pio run -e wled-a -t upload --upload-port COM7", "Vérification", "Vérification"],
                "cable : ordre compiler, sauvegarder, televerser, verifier")
        verifie((len(list((b.sauvegardes / A).glob("*_avant-flash_cfg.json"))), ("GET", "/cfg.json") in etat["requetes"]), (1, True), "cable : sauvegarde avant-flash creee")
        derniere = de_type(evenements, "etape", A)[-1]
        verifie((derniere["etape"], derniere["pourcent"], derniere["detail"].startswith(f"release {RELEASE}, uptime ")), ("Vérification", 100, True), "cable : release relue sur le module revenu")
    cas = [("autre release apres l'envoi", {"coupure": 0.3}, redemarre, "AUTRE", f"release inattendue après le téléversement : AUTRE au lieu de {RELEASE}", "echec"),
           ("module qui ne revient pas", {"coupure": None}, redemarre, RELEASE, "le module n'a pas répondu 1 s après le téléversement", "echec"),
           ("module qui ne redemarre pas", {}, None, RELEASE, VERIF_ECHEC, "echec")]
    for libelle, etat0, fabrique, release, motif, resultat in cas:
        with Banc() as b, module(**etat0) as (hote, etat):
            b.firmware(A)
            serie = b.serie(retour=(1.0, 0.5, 0.05))
            if fabrique:
                with au_flash(b, fabrique(etat, release)):
                    evenements = b.lance(serie, [Ligne(A, "cable", "COM7", hote)], ["upload"])
            else:
                evenements = b.lance(serie, [Ligne(A, "cable", "COM7", hote)], ["upload"])
            verifie(([e["motif"] for e in de_type(evenements, "echec")], fin_env(evenements, A)["resultat"], fin_env(evenements, A)["statuts"]),
                    ([motif], resultat, {"upload": "echec"}), f"cable, {libelle} : echec de verification en clair")
    fenetre = {"muet": False}
    with Banc() as b, module(controle=lambda h: not fenetre["muet"]) as (hote, etat):
        b.firmware(A)

        def coupe():                                    # muet un instant, sans redemarrer : l'uptime reste plus grand
            fenetre["muet"] = True
            time.sleep(0.4)
            fenetre["muet"] = False
        with au_flash(b, coupe):
            evenements = b.lance(b.serie(), [Ligne(A, "cable", "COM7", hote)], ["upload"])
        verifie(([e["motif"] for e in de_type(evenements, "echec")], fin_env(evenements, A)["resultat"]), ([VERIF_ECHEC], "echec"),
                "cable, module muet puis revenu avec un uptime plus grand (coupure Wi-Fi) : pas redemarre")
    with Banc() as b, module() as (hote, etat):
        b.firmware(A)
        sans_uptime = b.serie(info=lambda h: None)           # module muet avant l'envoi : la release seule prouve
        with au_flash(b, redemarre(etat, "AUTRE")):
            evenements = b.lance(sans_uptime, [Ligne(A, "cable", "COM7", hote)], ["upload"])
        verifie([e["motif"] for e in de_type(evenements, "echec")], [f"release inattendue après le téléversement : AUTRE au lieu de {RELEASE}"],
                "cable, uptime d'avant inconnu : la release est controlee")
        etat["release"] = RELEASE
        evenements = b.lance(sans_uptime, [Ligne(A, "cable", "COM7", hote)], ["upload"])
        verifie(fin_env(evenements, A)["resultat"], "succes", "cable, uptime d'avant inconnu : sans redemarrage, la release egale suffit (limite connue)")
    with Banc() as b, module(coupure=None) as (hote, etat):
        b.firmware(A)
        with au_flash(b, redemarre(etat)):
            evenements = b.lance(b.serie(), [Ligne(A, "cable", "COM7", hote)], ["erase_upload"])
        verifie((fin_env(evenements, A)["resultat"], fin_env(evenements, A)["statuts"], fin_env(evenements, A)["avertissements"]),
                ("succes", {"erase_upload": "succes"}, ["Vérification : non vérifié : flash effacée, réglages du module perdus"]),
                "erase_upload par cable : sauvegarde faite, pas d'attente d'un module qui repart sans reglage reseau")
        verifie(len(list((b.sauvegardes / A).glob("*_avant-flash_cfg.json"))), 1, "erase_upload par cable : la sauvegarde avant-flash est prise")
    with Banc() as b, module() as (hote, etat):
        b.firmware(A)

        def injoignable(*a):
            raise OSError("injoignable")
        with au_flash(b, redemarre(etat)):
            evenements = b.lance(b.serie(sauvegarde=injoignable), [Ligne(A, "cable", "COM7", hote)], ["upload"])
        verifie((fin_env(evenements, A)["resultat"], fin_env(evenements, A)["avertissements"], b.appels()[-1][-3:]),
                ("succes", ["Sauvegarde : sauvegarde sautée (injoignable)"], ["upload", "--upload-port", "COM7"]),
                "cable, module injoignable a la sauvegarde : avertissement, l'envoi continue")
    for libelle, release in (("sans metadonnees", None), ("absent", "absent")):
        with Banc() as b, module() as (hote, etat):
            if release != "absent":
                b.firmware(A, release)
            with au_flash(b, redemarre(etat)):
                evenements = b.lance(b.serie(), [Ligne(A, "cable", "COM7", hote)], ["upload"])
            verifie((fin_env(evenements, A)["resultat"], fin_env(evenements, A)["avertissements"]),
                    ("succes", ["Vérification : release non comparée (firmware illisible ou sans métadonnées)"]), f"cable, firmware.bin {libelle} : release non comparee, dit en avertissement")


if __name__ == "__main__":
    sys.exit(aide.lance_bancs(essai_reseau, essai_pin, essai_cable))
