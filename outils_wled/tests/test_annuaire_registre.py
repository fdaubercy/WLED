"""Banc du registre de l'annuaire WLED (outils_wled.annuaire.annuaire_registre), porte de Tasmota. Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_annuaire_registre
Donnees pures : aucun processus lance, aucun port ouvert.
"""
import importlib.util
import re
import sys
from pathlib import Path
from unittest import mock

from outils_wled.annuaire import annuaire_registre as reg
from outils_wled.commun import serveur

ECHECS = []


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def refuse(outil, valeurs):
    try:
        reg.valide(outil, valeurs)
    except ValueError:
        return True
    return False


def source(outil):
    """Texte du module de l'outil, trouve par find_spec (None s'il ne s'importe pas)."""
    spec = importlib.util.find_spec(outil.module)
    return Path(spec.origin).read_text(encoding="utf-8") if spec and spec.origin else None


def section_registre():
    print("== registre ==")
    verifie([o.id for o in reg.OUTILS], ["faux_module", "build"], "ids et ordre")
    verifie(reg.GROUPES, ["Préparer", "Déployer", "Essais"], "groupes")
    verifie(all(o.groupe in reg.GROUPES for o in reg.OUTILS), True, "groupes connus")
    # Lot 2 : le faux module (Essais) et l'outil de build (Déployer). Les lots suivants remplissent Préparer et mettent ce cas a jour.
    verifie([g for g in reg.GROUPES if not any(o.groupe == g for o in reg.OUTILS)], ["Préparer"], "groupe vide au lot 2 : Préparer seulement")
    verifie(max(sum(1 for o in reg.OUTILS if o.groupe == g) for g in reg.GROUPES) <= 6, True, "6 tuiles au plus par groupe")
    verifie(all(o.interet and o.aide and o.journaux and o.nom and o.nom_acces for o in reg.OUTILS), True, "textes renseignes")
    verifie(reg.CONSOLE, "%LOCALAPPDATA%\\outils_wled\\consoles\\{}.log", "CONSOLE")

    fm = reg.par_id("faux_module")
    verifie((fm.nom_acces, fm.groupe, fm.module, fm.dans_job), ("faux module WLED", "Essais",
            "outils_wled.outils.faux_module.faux_module", True), "faux_module : nom d'acces, groupe, module, dans le job")
    verifie([(p.cle, p.option, p.defaut, p.genre) for p in fm.parametres],
            [("http", "--http", "7819", "port_http"), ("temps_reel", "--temps-reel", "off", "drapeau")],
            "faux_module : parametres")
    verifie(fm.parametres[1].libelle, "Simuler un flux Hyperion", "faux_module : libelle du drapeau")
    verifie(all(p.genre in ("port_http", "drapeau") for o in reg.OUTILS for p in o.parametres), True,
            "genres : port_http et drapeau seulement")
    bd = reg.par_id("build")
    verifie((bd.nom_acces, bd.nom, bd.groupe, bd.module, bd.dans_job, bd.route_occupe, bd.cle_port_page),
            ("Build et téléversement WLED", "Build et téléversement", "Déployer", "outils_wled.outils.build.build_web", False, "/execution", "http"),
            "build : nom d'acces, groupe, module, hors du job, route occupee")
    verifie([(p.cle, p.option, p.defaut, p.genre) for p in bd.parametres], [("http", "--http", "7813", "port_http")], "build : parametres")
    verifie(bd.arret_refuse, "Un build ou un téléversement est en cours (ou l'outil ne répond pas) : arrêtez-le depuis l'outil.", "build : motif du refus d'arret")
    verifie((fm.route_occupe, fm.arret_refuse, fm.dans_job), ("", "", True), "faux_module : ni route occupee ni motif de refus")

    for o in reg.OUTILS:
        src = source(o)
        verifie(src is not None, True, f"module importable (find_spec) : {o.id}")
        src = src or ""
        verifie(bool([l for l in src.splitlines() if "Acces(" in l and f'"{o.nom_acces}"' in l]), True,
                f"Acces( avec le nom d'acces reel : {o.id}")
        manquantes = [p.option for p in o.parametres
                      if not re.search(r'add_argument\(\s*"' + re.escape(p.option) + r'"', src)]
        verifie(manquantes, [], f"options reelles (add_argument) : {o.id}")
        verifie(o.port_page({}) in range(1024, 65536), True, f"port de page par defaut : {o.id}")

    verifie(reg.valide(fm, {}), ["--http", "7819"], "valide : defauts, drapeau off absent")
    verifie(reg.valide(bd, {}), ["--http", "7813"], "valide : build, port par defaut")
    verifie(refuse(bd, {"http": "80"}) and refuse(bd, {"temps_reel": "on"}), True, "valide : build, port bas et parametre inconnu refuses")
    verifie(reg.valide(fm, {"http": 7820, "temps_reel": "on"}), ["--http", "7820", "--temps-reel"],
            "valide : port int accepte, drapeau on -> option seule")
    verifie(reg.valide(fm, {"temps_reel": True})[-1], "--temps-reel", "drapeau : booleen JSON true accepte")
    verifie(fm.port_page({"http": "7830"}), 7830, "port_page depuis valeurs")
    for valeurs in ({"http": "80"}, {"http": "1023"}, {"http": "65536"}, {"http": "abc"}, {"http": "7819 --x"},
                    {"inconnue": "1"}, {"temps_reel": "oui --x"}, {"temps_reel": ""}, {"temps_reel": "--temps-reel"}):
        verifie(refuse(fm, valeurs), True, f"valeur piegee refusee {valeurs}")
    verifie(refuse(fm, {"http": "1024", "temps_reel": "off"}), False, "TEMOIN valeurs saines (1024, off) acceptees")
    verifie(refuse(fm, {"http": "65535"}), False, "TEMOIN port 65535 accepte")
    with mock.patch.object(serveur, "PORT_MIN", 2000), mock.patch.object(serveur, "PORT_MAX", 3000):
        verifie((refuse(fm, {"http": "1500"}), refuse(fm, {"http": "3001"}), refuse(fm, {"http": "2500"})), (True, True, False),
                "valide : plage de ports de serveur.PORT_MIN et PORT_MAX (la meme que --http)")
    options = ["--pin", "--release", "--ota-lock", "--env", "--mac", "--nom", "--coupure"]
    verifie([o for o in options if o not in fm.aide], [], "faux_module : l'aide cite les options en ligne de commande (second faux module)")
    verifie([m for m in ("PIN", "release", "OTA", "sauvegarde", "mise à jour") if m not in fm.aide], [],
            "faux_module : l'aide decrit le module du lot 2 (PIN, release, OTA, sauvegarde, mise a jour)")

    try:
        reg.par_id("zzz")
        trouve = True
    except KeyError:
        trouve = False
    verifie(trouve, False, "par_id inconnu -> KeyError")

    j = reg.en_json()
    verifie(sorted(j), ["groupes", "outils"], "en_json : cles (sans lieux)")
    o = j["outils"][0]
    verifie(("module" in o, "script" in o, "lieu" in o), (False, False, False), "en_json : sans module, script ni lieu")
    verifie((o["id"], o["port_defaut"], o["route_occupe"]), ("faux_module", 7819, ""), "en_json : derives")
    o = j["outils"][1]
    verifie((o["id"], o["port_defaut"], o["route_occupe"], o["dans_job"], o["arret_refuse"] != ""), ("build", 7813, "/execution", False, True),
            "en_json : build, port, route occupee, hors du job, motif de refus")
    verifie(isinstance(o["parametres"][0], dict), True, "en_json : parametres en dicts")


def principal():
    section_registre()
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(principal())
