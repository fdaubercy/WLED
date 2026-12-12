"""Banc de outils_wled.outils.build.build_web (2/2) : routes des sauvegardes de configuration. Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_build_web_sauvegarde
Serveur reel (127.0.0.1:0, dans un fil) devant le faux module (aide_serie, avec ou sans PIN) ; la detection est factice et rend
l'adresse du faux module pour l'env wled-a. Sauvegardes dans un dossier temporaire : le banc verifie qu'il n'ecrit jamais dans
outils_wled/sauvegardes/, qui contient de vraies sauvegardes.
"""
import json
import re
import socket
import sys
import threading
from unittest import mock

from outils_wled.tests.aide_web import PIN, VU, FauxDetecte, Site, fuites  # d'abord : pose OUTILS_WLED_DOSSIER
from outils_wled.tests.aide_serie import Banc, attend, lance_bancs, module, verifie
from outils_wled.outils.build import build_sauvegarde

A, B = "wled-a", "wled-b"
FICHE = {"nom": "Cuisine", "env": A, "mdns": "", "ip": "", "mac": "0a0b0c0d0e0f", "projet": ""}    # la MAC du faux module le rattache a wled-a
SANS_ADRESSE = {"nom": "Salon", "env": B, "mdns": "", "ip": "", "mac": "", "projet": ""}
COM = {"env": A, "methode": "cable", "port": "COM7", "hote": ""}


def reel():
    """Contenu du dossier de sauvegardes de ce poste, qui n'est pas celui du banc."""
    dossier = build_sauvegarde.DOSSIER_DEFAUT
    return sorted(str(p.relative_to(dossier)) for p in dossier.rglob("*")) if dossier.exists() else []


def adresse_fermee():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return f"127.0.0.1:{sock.getsockname()[1]}"


def essai_prendre_et_adresse():
    avant = reel()
    with Banc() as b, module(pin=PIN) as (hote, etat), Site(b, fiches=[FICHE, SANS_ADRESSE], detecte=FauxDetecte(vus=[{**VU, "hote": hote}])) as s:
        verifie(s.get(f"/sauvegardes?env={A}"), (200, {"sauvegardes": []}), "GET /sauvegardes : aucune au depart")
        statut, j = s.post("/sauvegarde/prendre", {"env": A})
        fiche = j["sauvegarde"]
        verifie((statut, fiche["origine"], fiche["presets"], bool(re.fullmatch(r"\d\d/\d\d/\d{4} \d\d:\d\d:\d\d", fiche["date"]))),
                (200, "manuelle", True, True), "prendre : 200, sauvegarde manuelle avec ses presets, date lisible")
        verifie(s.get(f"/sauvegardes?env={A}"), (200, {"sauvegardes": [fiche]}), "GET /sauvegardes : la sauvegarde prise est listee")
        dossier = b.sauvegardes / A
        verifie((sorted(p.name.split("_", 1)[1] for p in dossier.glob("*")), (dossier / (fiche["nom"] + "_cfg.json")).read_bytes() == etat["fichiers"]["/cfg.json"]),
                (["manuelle_cfg.json", "manuelle_presets.json"], True), "prendre : cfg.json et presets.json rangés sous l'env, contenu du module")
        for libelle, corps in (("env absent", {}), ("env qui n'est pas du texte", {"env": 5}), ("env avec ..", {"env": ".."}),
                               ("adresse qui n'est pas du texte", {"env": A, "hote": 5})):
            verifie(s.post("/sauvegarde/prendre", corps)[0], 400, f"prendre, {libelle} -> 400")
        verifie(s.get("/sauvegardes?env=..")[0], 400, "GET /sauvegardes : env invalide -> 400")
        verifie(s.get("/sauvegardes")[0], 400, "GET /sauvegardes : env absent -> 400")
        statut, message = s.post("/sauvegarde/prendre", {"env": B})
        verifie((statut, "adresse du module inconnue" in message), (409, True), "prendre : module ni detecte ni dans modules.json -> 409")
        verifie(s.post("/sauvegarde/prendre", {"env": B, "hote": hote})[0], 200, "prendre : adresse saisie dans la requete")
        verifie(len(s.get(f"/sauvegardes?env={B}")[1]["sauvegardes"]), 1, "prendre : rangee sous l'env demande")
        injoignable = adresse_fermee()
        statut, message = s.post("/sauvegarde/prendre", {"env": B, "hote": injoignable})
        verifie((statut, bool(message)), (502, True), "prendre : module injoignable -> 502 avec le motif")
        with build_sauvegarde._VERROU:          # une operation en cours dans un autre fil : le verrou n'est pas reentrant d'un fil a l'autre
            statut, message = s.post("/sauvegarde/prendre", {"env": A})
            verifie((statut, s.get(f"/sauvegardes?env={A}")[0]), (409, 200), "prendre pendant une autre operation de sauvegarde -> 409, lecture libre")
        verifie(s.erreurs, [], "sauvegardes : aucune exception hors du gestionnaire")
    with socket.socket() as sonde:
        port80_pris = sonde.connect_ex(("127.0.0.1", 80)) == 0         # l'ip de modules.json n'a pas de port : le module serait lu sur le port 80
    if port80_pris:
        print("SAUTE  prendre par l'ip de modules.json : quelque chose ecoute sur 127.0.0.1:80")
    else:
        with Banc() as b, Site(b, fiches=[{**SANS_ADRESSE, "ip": "127.0.0.1"}]) as s:
            verifie(s.post("/sauvegarde/prendre", {"env": B})[0], 502, "prendre : l'ip de modules.json sert d'adresse (le module n'y repond pas : 502, pas 409)")
    verifie(reel(), avant, "outils_wled/sauvegardes/ du poste : rien d'ecrit")


def essai_comparer_restaurer_supprimer():
    with Banc() as b, module(pin=PIN) as (hote, etat), Site(b, fiches=[FICHE], detecte=FauxDetecte(vus=[{**VU, "hote": hote}])) as s:
        premier = etat["fichiers"]["/cfg.json"]
        nom1 = s.post("/sauvegarde/prendre", {"env": A})[1]["sauvegarde"]["nom"]
        etat["fichiers"]["/cfg.json"] = json.dumps({"id": {"name": "Autre"}}).encode("utf-8")
        nom2 = s.post("/sauvegarde/prendre", {"env": A})[1]["sauvegarde"]["nom"]
        ecart = {"ecarts": [{"cle": "id.name", "avant": "Faux WLED", "apres": "Autre"}]}
        verifie(s.post("/sauvegarde/comparer", {"env": A, "nom": nom1, "autre": nom2}), (200, ecart), "comparer : deux sauvegardes")
        verifie(s.post("/sauvegarde/comparer", {"env": A, "nom": nom1}), (200, ecart), "comparer : sans autre sauvegarde, avec le module en ligne")
        verifie(s.post("/sauvegarde/comparer", {"env": A, "nom": nom1, "autre": nom1}), (200, {"ecarts": []}), "comparer : une sauvegarde avec elle-meme, aucun ecart")
        verifie(s.post("/sauvegarde/comparer", {"env": A, "nom": "20200101-000000_manuelle"})[0], 404, "comparer : sauvegarde absente -> 404")
        for libelle, corps in (("nom invalide", {"env": A, "nom": "../x"}), ("nom absent", {"env": A}), ("autre qui n'est pas du texte", {"env": A, "nom": nom1, "autre": 3})):
            verifie(s.post("/sauvegarde/comparer", corps)[0], 400, f"comparer, {libelle} -> 400")
        sans_pin = s.post("/sauvegarde/restaurer", {"env": A, "nom": nom1})
        verifie((sans_pin[0], etat["fichiers"]["/cfg.json"] == premier), (403, False), "restaurer sans PIN sur un module protege -> 403, module inchange")
        statut, message = s.post("/sauvegarde/restaurer", {"env": A, "nom": nom1, "pin": "zzzz"})
        verifie((statut, "zzzz" in message, nom2 in message or "sauvegarde d'avant" in message), (403, False, True),
                "restaurer avec un faux PIN -> 403, le message cite la sauvegarde d'avant et pas le PIN")
        verifie(s.post("/sauvegarde/restaurer", {"env": A, "nom": nom1, "pin": 1234})[0], 400, "restaurer, PIN qui n'est pas du texte -> 400")
        b.scenario({A: {"build": {"lignes": ["debut", "@pause 30"]}}})
        s.post("/lancer", {"lignes": [COM], "actions": ["compiler"]})
        attend(lambda: len(b.appels()) == 1)
        verifie(s.post("/sauvegarde/restaurer", {"env": A, "nom": nom1, "pin": PIN})[0], 409, "restaurer pendant une serie -> 409")
        verifie(s.post("/sauvegarde/comparer", {"env": A, "nom": nom1, "autre": nom2})[0], 409,
                "comparer pendant une serie -> 409 (son verrou ferait echouer la sauvegarde d'avant flash)")
        s.post("/arreter", {"immediat": True})
        attend(lambda: not s.serie.en_cours())
        statut, j = s.post("/sauvegarde/restaurer", {"env": A, "nom": nom1, "pin": PIN})
        verifie((statut, j["ecarts"], etat["fichiers"]["/cfg.json"] == premier), (200, [], True), "restaurer : configuration remise sur le module, aucun ecart restant")
        verifie("mots de passe" in j["note"] and "PIN" in j["note"], True, "restaurer : la reponse rappelle que mots de passe et PIN ne sont pas retablis")
        origines = sorted(f["origine"] for f in s.get(f"/sauvegardes?env={A}")[1]["sauvegardes"])
        verifie(origines, ["avant-restauration"] * 3 + ["manuelle"] * 2, "restaurer : une sauvegarde « avant-restauration » par tentative qui a atteint le module")
        verifie(fuites(b, PIN, json.dumps(j), message), [], "PIN : absent des reponses, des sauvegardes, des journaux et de derniers.json")
        verifie(s.post("/sauvegarde/supprimer", {"env": A, "noms": [nom1, "20200101-000000_manuelle"]})[0], 404, "supprimer : un nom absent -> 404")
        verifie(len(s.get(f"/sauvegardes?env={A}")[1]["sauvegardes"]), 5, "supprimer : un nom absent, rien n'est efface")
        for libelle, corps in (("aucun nom", {"env": A, "noms": []}), ("noms : un texte seul", {"env": A, "noms": nom1}),
                               ("noms : element invalide", {"env": A, "noms": [nom1, 7]}), ("noms : element non hachable", {"env": A, "noms": [[nom1]]})):
            verifie(s.post("/sauvegarde/supprimer", corps)[0], 400, f"supprimer, {libelle} -> 400")
        with build_sauvegarde._VERROU:
            verifie(s.post("/sauvegarde/supprimer", {"env": A, "noms": [nom1]})[0], 409, "supprimer pendant une autre operation de sauvegarde -> 409")
        verifie(s.post("/sauvegarde/supprimer", {"env": A, "noms": [nom1, nom2]}), (200, {"supprimees": [nom1, nom2]}), "supprimer : les noms effaces")
        verifie([f["origine"] for f in s.get(f"/sauvegardes?env={A}")[1]["sauvegardes"]], ["avant-restauration"] * 3, "supprimer : les trois « avant-restauration » restent")
        verifie(s.erreurs, [], "sauvegardes : aucune exception hors du gestionnaire")


def posts_upload(etat):
    return len([r for r in etat["requetes"] if r == ("POST", "/upload")])


def essai_exclusion():
    """Un lancement et une operation de sauvegarde (prendre, comparer, restaurer, supprimer) ne se marchent pas dessus, dans les deux sens."""
    entre, libere = threading.Event(), threading.Event()

    def builds():                           # la requete CIM de `lance` (49 s mesurees) : pendant ce temps la serie n'est pas encore « en cours »
        entre.set()
        libere.wait(30)
        return []
    lancer = {"lignes": [COM], "actions": ["compiler"]}
    with Banc() as b, module() as (hote, etat), Site(b, serie=b.serie(builds=builds), fiches=[FICHE], detecte=FauxDetecte(vus=[{**VU, "hote": hote}])) as s:
        nom = s.post("/sauvegarde/prendre", {"env": A})[1]["sauvegarde"]["nom"]
        reponses, requetes = [], len(etat["requetes"])
        fil = threading.Thread(target=lambda: reponses.append(s.post("/lancer", lancer)))
        fil.start()
        verifie(entre.wait(10), True, "exclusion : /lancer attend la requete des builds en cours")
        for chemin, corps in (("/sauvegarde/restaurer", {"env": A, "nom": nom, "pin": ""}), ("/sauvegarde/prendre", {"env": A}),
                              ("/sauvegarde/supprimer", {"env": A, "noms": [nom]}), ("/sauvegarde/comparer", {"env": A, "nom": nom})):
            statut, message = s.post(chemin, corps)
            verifie((statut, "lancement" in message), (409, True), f"exclusion : {chemin} pendant l'attente de /lancer -> 409 (la serie n'est pas encore en cours)")
        verifie((len(etat["requetes"]), [f["nom"] for f in s.get(f"/sauvegardes?env={A}")[1]["sauvegardes"]]), (requetes, [nom]),
                "exclusion : ces quatre refus n'ont touche ni le module ni les sauvegardes")
        verifie(s.post("/lancer", lancer)[0], 409, "exclusion : un second /lancer pendant l'attente -> 409 (la requete des builds n'est pas faite deux fois)")
        libere.set()
        fil.join(30)
        verifie(reponses, [(200, {"ok": True})], "exclusion : /lancer finit par partir")
        b.attend(s.serie)
        verifie(s.post("/sauvegarde/prendre", {"env": A})[0], 200, "exclusion : la serie finie, prendre repasse")
    with Banc() as b, module(coupure=3.0) as (hote, etat), Site(b, fiches=[FICHE], detecte=FauxDetecte(vus=[{**VU, "hote": hote}])) as s:
        nom = s.post("/sauvegarde/prendre", {"env": A})[1]["sauvegarde"]["nom"]
        resultat = []
        fil = threading.Thread(target=lambda: resultat.append(s.post("/sauvegarde/restaurer", {"env": A, "nom": nom, "pin": ""})))
        fil.start()
        verifie(attend(lambda: posts_upload(etat) == 2), True, "exclusion : restauration en cours (presets.json et cfg.json envoyes, le module redemarre)")
        statut, message = s.post("/lancer", {"lignes": [COM], "actions": ["compiler"]})
        verifie((statut, "sauvegarde" in message, b.appels(), s.serie.en_cours()), (409, True, [], False), "exclusion : /lancer pendant une restauration -> 409, aucun pio lance")
        fil.join(60)
        verifie(resultat[0][0], 200, "exclusion : la restauration finit normalement")
        entre, libere = threading.Event(), threading.Event()

        def compare_lente(*_):              # une comparaison avec le module en ligne lit le reseau jusqu'a ~40 s
            entre.set()
            libere.wait(30)
            return []
        with mock.patch.object(build_sauvegarde, "compare", compare_lente):
            fil = threading.Thread(target=lambda: resultat.append(s.post("/sauvegarde/comparer", {"env": A, "nom": nom})))
            fil.start()
            verifie(entre.wait(10), True, "exclusion : comparaison en cours")
            statut, message = s.post("/lancer", {"lignes": [COM], "actions": ["compiler"]})
            verifie((statut, "sauvegarde" in message, b.appels(), s.serie.en_cours()), (409, True, [], False), "exclusion : /lancer pendant une comparaison -> 409, aucun pio lance")
            libere.set()
            fil.join(30)
        verifie(resultat[-1], (200, {"ecarts": []}), "exclusion : la comparaison finit normalement")
        verifie(s.lance([COM], ["compiler"])[0], 200, "exclusion : la restauration finie, /lancer repasse")
        verifie(s.erreurs, [], "exclusion : aucune exception hors du gestionnaire")


if __name__ == "__main__":
    sys.exit(lance_bancs(essai_prendre_et_adresse, essai_comparer_restaurer_supprimer, essai_exclusion))
