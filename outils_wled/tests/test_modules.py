"""Banc de outils_wled.commun.modules (liste des modules WLED : lecture validee, ajout, diff, ecriture atomique).

Lancement depuis la racine du depot : python -m outils_wled.tests.test_modules
Seule la lecture touche outils_wled/modules.json ; toute ecriture se fait dans un dossier temporaire. Code de sortie 0 = vert.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

from outils_wled.commun import modules

ECHECS = []
MODULE = {"nom": "Faux WLED", "env": "wled-faux", "mdns": "", "ip": "192.168.1.50", "mac": "0a0b0c0d0e0f", "projet": "faux"}


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def refuse(fonction, *args):
    """Message du ValueError leve par fonction(*args), None si rien n'est leve."""
    try:
        fonction(*args)
    except ValueError as e:
        return str(e)
    return None


def avec(**champs):
    return {**MODULE, **champs}


def main():
    dossier = Path(tempfile.mkdtemp(prefix="banc_modules_"))
    try:
        reel = modules.chemin_defaut()
        verifie((reel.name, reel.parent.name), ("modules.json", "outils_wled"), "chemin_defaut : outils_wled/modules.json")
        liste = modules.lit(reel)
        verifie([(m["nom"], m["env"], m["projet"]) for m in liste],
                [("LEDs de Cuisine", "wled-esp32-cuisine", "leds-cuisine"),
                 ("Ambilight TV", "wled-esp32-tv", "ambilight-tv"),
                 ("Ambilight Meuble TV", "wled-s3-N16R8", "ambilight-meuble-tv")], "modules.json : les trois modules, dans l'ordre")
        # adresses des modules en service non recopiees ici : seule leur presence est verifiee
        verifie([(m["mdns"], bool(m["ip"]), bool(m["mac"])) for m in liste],
                [("wled-cuisine", True, True), ("wled-tv", True, True), ("", False, False)],
                "modules.json : cuisine et Ambilight TV relevés sur les modules, Meuble TV vide")
        # octet pour octet : outils_wled/.gitattributes garde ce fichier en LF meme avec core.autocrlf
        verifie(modules.texte(liste).encode("utf-8"), reel.read_bytes(), "lit puis texte rend le fichier octet pour octet")
        verifie(modules.texte(liste).endswith("]\n"), True, "texte : saut de ligne final")

        # lecture : validation
        def ecrit_brut(contenu):
            p = dossier / "brut.json"
            p.write_text(contenu, encoding="utf-8")
            return p
        verifie(modules.lit(ecrit_brut("[]")), [], "liste vide acceptee")
        verifie("introuvable" in (refuse(modules.lit, dossier / "absent.json") or ""), True, "fichier absent : ValueError lisible")
        for libelle, contenu, mot in [
            ("JSON invalide", "[{", "JSON"),
            ("racine pas une liste", "{}", "liste"),
            ("entree pas un objet", '["x"]', "objet"),
            ("champ manquant", json.dumps([{k: v for k, v in MODULE.items() if k != "projet"}]), "projet"),
            ("champ en trop", json.dumps([avec(extra="x")]), "extra"),
            ("valeur pas une chaine", json.dumps([avec(env=3)]), "env"),
            ("nom vide", json.dumps([avec(nom="  ")]), "nom"),
            ("nom en double", json.dumps([avec(), avec(mac="")]), "nom"),
            ("mac AA:BB", json.dumps([avec(mac="AA:BB")]), "mac"),
            ("mac en majuscules", json.dumps([avec(mac="0A0B0C0D0E0F")]), "mac"),
            ("mac trop courte", json.dumps([avec(mac="0a0b0c")]), "mac"),
            ("mac en double", json.dumps([avec(), avec(nom="Autre")]), "mac"),
            ("ip invalide", json.dumps([avec(ip="999.1.1.1")]), "ip"),
            ("ip IPv6", json.dumps([avec(ip="::1")]), "ip"),
            ("ip avec port", json.dumps([avec(ip="192.168.1.50:80")]), "ip"),
            ("env avec espace", json.dumps([avec(env="wled faux")]), "env"),
            ("projet avec saut de ligne", json.dumps([avec(projet="a\nb")]), "projet"),
        ]:
            message = refuse(modules.lit, ecrit_brut(contenu))
            verifie(message is not None and mot in message, True, f"lit refuse : {libelle} ({message})")
        verifie(len(modules.lit(ecrit_brut(json.dumps([avec(mac=""), avec(nom="B", mac="")])))), 2,
                "plusieurs mac vides acceptees")
        verifie(len(modules.lit(ecrit_brut(json.dumps([avec(env="", projet="", ip="")])))), 1, "env, projet, ip vides acceptes")

        # ajout
        base = [avec()]
        nouvelle = modules.ajoute(base, avec(nom="Autre", mac="0a0b0c0d0e10", ip=""))
        verifie((len(nouvelle), len(base), nouvelle[1]["nom"]), (2, 1, "Autre"), "ajoute : nouvelle liste, l'ancienne intacte")
        verifie(refuse(modules.ajoute, base, avec(nom="Autre")) is not None, True, "ajoute : mac existante refusee")
        verifie(refuse(modules.ajoute, base, avec(mac="", nom="Faux WLED")) is not None, True, "ajoute : nom existant refuse")
        verifie(refuse(modules.ajoute, base, {"nom": "Seul"}) is not None, True, "ajoute : champs manquants refuses")

        # diff
        avant, apres = modules.texte(base), modules.texte(modules.ajoute(base, avec(nom="Autre", mac="")))
        d = modules.diff(avant, apres)
        verifie(('+    "nom": "Autre"' in d, "--- a/modules.json" in d, "+++ b/modules.json" in d), (True, True, True),
                "diff : lignes ajoutees et noms a/ b/")
        verifie(modules.diff(avant, avant), "", "diff : rien quand le texte est identique")
        verifie('+    "nom": "Faux WLED"' in modules.diff("[]\n", modules.texte(base)), True, "diff : ajout du module Faux WLED")

        # ecriture atomique avec empreinte
        cible = dossier / "modules.json"
        verifie(modules.empreinte(cible), "", "empreinte d'un fichier absent")
        modules.ecrit(cible, base, "")
        verifie(modules.lit(cible), base, "ecrit dans un fichier absent (empreinte vide)")
        e1 = modules.empreinte(cible)
        verifie((len(e1), e1 == modules.empreinte(cible)), (64, True), "empreinte : sha256 hex stable")
        octets = cible.read_bytes()
        message = refuse(modules.ecrit, cible, nouvelle, "0" * 64)
        verifie((message is not None and "entre-temps" in message, cible.read_bytes()), (True, octets),
                f"ecrit avec empreinte perimee : ValueError, fichier intact ({message})")
        verifie(refuse(modules.ecrit, cible, nouvelle, "") is not None, True, "ecrit sur un fichier existant avec empreinte vide : refuse")
        verifie(refuse(modules.ecrit, cible, [avec(mac="AA")], e1) is not None, True, "ecrit refuse une liste invalide")
        verifie(cible.read_bytes(), octets, "liste invalide : fichier intact")
        modules.ecrit(cible, nouvelle, e1)
        verifie(modules.lit(cible), nouvelle, "ecrit correct : lit rend la nouvelle liste")
        verifie(cible.read_bytes(), modules.texte(nouvelle).encode("utf-8"), "ecrit : contenu = texte(liste), LF et UTF-8")
        verifie(modules.empreinte(cible) != e1, True, "l'empreinte suit le contenu")
        verifie(sorted(p.name for p in dossier.iterdir() if p.name.endswith(".tmp")), [], "aucun .tmp laisse")
        accent = modules.ajoute(nouvelle, avec(nom="Salon été", mac="0a0b0c0d0e11", ip=""))
        modules.ecrit(cible, accent, modules.empreinte(cible))
        verifie(modules.lit(cible)[-1]["nom"], "Salon été", "nom non ASCII : aller-retour UTF-8")
    finally:
        shutil.rmtree(dossier, ignore_errors=True)
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(main())
