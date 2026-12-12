"""Banc de la page de l'outil build (build_page.PAGE et ses modules build_page_*.py).

Lancement depuis la racine du depot : python -m outils_wled.tests.test_build_page ; code de sortie 0 = vert.
Contenu seulement (chaines) : ni navigateur ni port ouvert. Le comportement se verifie par la capture Chrome headless de la tache 11
(serveur reel, faux pio, faux module), hors depot. La syntaxe du JavaScript est controlee par `node --check` quand node est installe.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DOSSIER = tempfile.mkdtemp(prefix="banc_page_build_")
os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER          # avant tout import d'acces_web

from outils_wled.commun import acces_web  # noqa: E402
from outils_wled.outils.build import build_page, build_page_suivi  # noqa: E402

ECHECS = []
DOSSIER_CODE = Path(__file__).resolve().parents[1] / "outils" / "build"
PAGE = build_page.PAGE
IDS = ("etat", "message", "theme", "onglet-build", "onglet-sauvegarde", "onglet-aide", "vue-build", "vue-sauvegarde", "vue-aide",
       "liste", "ports-com", "relire", "lancer", "arreter", "arret-immediat", "pin", "refus", "info", "suivi", "blocs", "recap",
       "suivi-vide", "dialogue", "pin-dialogue", "d-oui", "d-non", "s-env", "s-hote", "s-prendre", "s-liste", "s-autre",
       "s-comparer", "s-restaurer", "s-supprimer", "s-messages", "s-ecarts")
ROUTES = ("/envs", "/execution", "/flux", "/sortie?env=", "/lancer", "/arreter", "/sauvegardes?env=", "/sauvegarde/prendre",
          "/sauvegarde/comparer", "/sauvegarde/restaurer", "/sauvegarde/supprimer")
CLES_STOCKAGE = ("build-theme",)            # les seules cles que la page a le droit de poser dans le navigateur


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def balises(texte):
    """Les balises ouvrantes du HTML de la page (hors scripts), pour chercher un id ou un attribut."""
    return re.findall(r"<([a-z0-9]+)\b([^>]*)>", re.sub(r"<script>.*?</script>", "", texte, flags=re.S), re.I)


def balise_de(identifiant):
    """Attributs de la balise portant cet id, ou None."""
    return next((a for _, a in balises(PAGE) if re.search(rf'\bid="{re.escape(identifiant)}"', a)), None)


def section_structure():
    print("== Structure ==")
    verifie((PAGE.startswith("<!doctype html>"), '<html lang="fr">' in PAGE, "<title>Build et téléversement WLED</title>" in PAGE),
            (True, True, True), "document HTML complet, en francais, titre de l'outil")
    for identifiant in IDS:
        verifie(balise_de(identifiant) is not None, True, f"element id={identifiant!r}")
    ids = re.findall(r'\bid="([^"]+)"', re.sub(r"<script>.*?</script>", "", PAGE, flags=re.S))
    verifie(sorted({i for i in ids if ids.count(i) > 1}), [], "aucun id en double")
    actions = re.findall(r'name="action" value="([a-z_]+)"', PAGE)
    verifie(actions, ["compiler", "upload", "erase_upload"], "cases d'actions : celles du serveur, dans l'ordre")
    verifie(("buildfs" in PAGE, "uploadfs" in PAGE), (False, False), "jamais buildfs ni uploadfs (WLED ne construit pas de systeme de fichiers)")
    verifie([r for r in ('role="tablist"', 'role="tab"', 'role="tabpanel"') if r not in PAGE], [], "onglets : roles ARIA tablist, tab, tabpanel")
    verifie([t for t in ('"ArrowRight"', '"ArrowLeft"', '"Home"', '"End"', "ev.preventDefault()") if t not in PAGE], [],
            "onglets au clavier : fleches, Origine et Fin (premier et dernier onglet)")
    for colonne in ("Environnement", "Release", "Méthode", "Port COM", "Adresse du module"):
        verifie(f"<th>{colonne}</th>" in PAGE or f'scope="col">{colonne}</th>' in PAGE, True, f"tableau des envs : colonne {colonne!r}")
    for texte in ("Compiler le firmware", "Téléverser le firmware", "Effacer puis téléverser", "Arrêter après cet env", "Arrêt immédiat",
                  "Sauvegarde configuration", "Sauvegarder maintenant", "Comparer", "Restaurer", "Supprimer la sélection", "Suivi",
                  "Sortie", "Forcer malgré la release", "Vérification en cours"):
        verifie(texte in PAGE, True, f"libelle {texte!r}")
    verifie(("moitié flashé" in PAGE, 'pastille("Flash"' in PAGE, 'pastille("RAM"' in PAGE), (True, True, True),
            "avertissement de l'arret immediat, pastilles Flash et RAM")
    # les deux etapes automatiques de la maquette ne sont pas des actions du serveur : des cases verrouillees, pas des actions
    verifie(len(re.findall(r'<input type="checkbox" checked disabled', PAGE)), 2, "sauvegarde et verification : cases verrouillees")


def section_routes():
    print("== Routes et en-tete ==")
    for route in ROUTES:
        verifie(route in PAGE, True, f"appelle {route}")
    verifie(('"X-Build": "1"' in PAGE, "new EventSource(" in PAGE), (True, True), "POST avec X-Build: 1, flux par EventSource")
    corps = {"/lancer": ("lignes", "actions", "pins", "forcer"), "/sauvegarde/restaurer": ("nom", "pin"),
             "/sauvegarde/supprimer": ("noms",), "/sauvegarde/comparer": ("nom", "autre")}
    for route, cles in corps.items():
        for cle in cles:
            verifie(bool(re.search(rf"\b{cle}\b", PAGE)), True, f"corps de {route} : {cle}")
    verifie(("methode: c.methode" in PAGE, '"cable"' in PAGE, '"reseau"' in PAGE, '"ota"' in PAGE or '"com"' in PAGE), (True, True, True, False),
            "methodes envoyees : cable et reseau (pas com ni ota)")
    verifie(bool(re.search(r"\bPORT = /\^COM\\d\{1,3\}\$/i", PAGE)), True, "port COM valide comme le serveur (COMn, 1 a 3 chiffres)")
    delai = re.search(r"DELAI_LANCER = (\d+)", PAGE)
    verifie(bool(delai) and int(delai[1]) >= 90000, True, "delai de /lancer : 90 s au moins (le serveur peut mettre 50 s)")
    verifie(bool(re.search(r'appel\("/lancer", .*DELAI_LANCER\)', PAGE)), True, "/lancer appele avec ce delai")
    verifie(bool(re.search(r'attente = true', PAGE)) and bool(re.search(r'\$\("lancer"\)\.disabled = true', PAGE)), True,
            "bouton Lancer desactive des le clic, etat d'attente")
    delais = [int(n) for n in re.findall(r'appel\("/sauvegarde/restaurer", .*?, (\d+)\)', PAGE)]
    verifie(bool(delais) and min(delais) >= 180000, True, "delai de /sauvegarde/restaurer : 180 s au moins (retour du module attendu 90 s)")
    verifie("e.n <= dernierN" in PAGE, True, "reprise du flux : une ligne deja vue (numero n) n'est pas rejouee")
    reprise = re.search(r"async function reprise\(\) \{(.*?)\n\}", PAGE, re.S)
    verifie(bool(reprise) and bool(re.search(r"r\.donnees\.numero < dernierN\) interrompt\(\)", reprise[1])), True,
            "reprise : /execution donne un numero plus petit que le dernier vu (outil redemarre) -> blocs interrompus")
    interrompt = re.search(r"function interrompt\(\) \{(.*?)\n\}", PAGE, re.S)
    corps = interrompt[1] if interrompt else ""
    verifie(("dernierN = 0" in corps, 'b.statut === "encours"' in corps, 'b.statut = "interrompu"' in corps, "a redémarré" in corps,
             'interrompu: ["interrompu"' in PAGE), (True, True, True, True, True),
            "interrompt : dernierN remis a 0, blocs « en cours » passes « interrompu » avec un motif clair, statut connu de ETATS")
    verifie(bool(re.search(r"d\.lancement\b", PAGE)) and "b.octet = 0" in PAGE, True, "/sortie : retour a l'octet 0 quand `lancement` change")
    verifie([t for t in ("ligne", "fin_env", "memoire", "echec", "etape", "debut", "fin") if f'e.type === "{t}"' not in PAGE], [],
            "evenements du flux traites : debut, etape, ligne, echec, memoire, fin_env, fin")
    verifie("avertissement : " in PAGE and "AVERTISSEMENT" not in PAGE, True, "avertissements lus en minuscules, comme les emet la serie")
    verifie(bool(re.search(r"opération impossible : ", PAGE)), True, "502 : libelle neutre « opération impossible : … »")
    verifie(("b.zone++" in build_page_suivi.JS, '" · zone " + ' in build_page_suivi.JS, "e.pourcent < b.dernier" in build_page_suivi.JS), (True, True, True),
            "envoi par cable : le suivi ouvre la zone suivante quand le pourcentage redescend, et l'affiche")
    verifie(("b.arret = e.arret === true" in build_page_suivi.JS, '(b.arret || b.statut === "arrete"' in build_page_suivi.JS), (True, True),
            "arret : l'echec marque arret s'affiche sans « Échec : » des son arrivee, avant fin_env")
    verifie(bool(re.search(r"release différente", PAGE)), True, "refus de release reconnu pour proposer de forcer")
    verifie(("forcer: forcer" in PAGE, "[l.env])" in PAGE), (True, True), "forcer : l'env est envoye dans la liste `forcer`")


def section_pin():
    print("== PIN ==")
    for identifiant in ("pin", "pin-dialogue"):
        attrs = balise_de(identifiant) or ""
        verifie(('type="password"' in attrs, 'autocomplete="off"' in attrs), (True, True), f"#{identifiant} : type=password, autocomplete=off")
    verifie("sessionStorage" in PAGE, False, "aucun sessionStorage")
    cles = re.findall(r"localStorage\.(?:setItem|getItem|removeItem)\(([^,)]*)", PAGE)
    verifie(sorted(set(cles)), sorted({f'"{c}"' for c in CLES_STOCKAGE}), "localStorage : seulement la cle du theme")
    verifie(bool(re.search(r'\$\("pin"\)\.value = ""', PAGE)), True, "PIN de la page vide apres usage")
    verifie(bool(re.search(r'pin\.value = ""', PAGE)), True, "PIN de la fenetre vide apres usage")
    verifie(bool(re.search(r"[?&]pin=|location\.(search|hash)[^;]*pin", PAGE, re.I)), False, "PIN jamais dans une adresse")
    verifie(bool(re.search(r"console\.\w+\([^)]*pin", PAGE, re.I)), False, "PIN jamais ecrit dans la console")
    verifie(("pins: pins" in PAGE, bool(re.search(r'appel\("/sauvegarde/restaurer", Object\.assign\(\{pin: rep\.pin\}', PAGE))), (True, True),
            "PIN envoye dans le corps de /lancer (pins) et de /sauvegarde/restaurer (pin, celui de la fenetre)")
    verifie(PAGE.count("PIN du module") >= 3, True, "champ, fenetre et aide parlent du « PIN du module »")


def section_interdits():
    print("== Mots et motifs interdits ==")
    bas = PAGE.lower()
    for interdit in ("tasmota", "lieu", "berry", "ancienne release"):
        verifie(interdit in bas, False, f"PAGE sans {interdit!r} (sous-chaine, casse ignoree)")
    verifie(("\u2014" in PAGE, "\u2013" in PAGE), (False, False), "PAGE sans tiret cadratin ni demi-cadratin")
    verifie([m for m in ("/*CSS_", "/*JS_", "<!--VUE_", "<!--HTML_") if m in PAGE], [], "points d'accroche remplaces")
    # Texte venu du reseau (motif, sortie de pio, ecarts, noms) : textContent seulement
    verifie(PAGE.count("innerHTML"), 0, "PAGE : aucun innerHTML")
    verifie([m for m in ("outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function") if m in PAGE], [], "aucun autre moyen d'injecter du HTML")
    verifie(bool(re.search(r"https?://[a-z]", PAGE.replace("http://www.w3.org", ""))), False, "aucune ressource externe (la page marche hors ligne)")
    verifie(bool(re.search(r"\b192\.168\.|\b10\.\d+\.\d+\.\d+", PAGE)), False, "aucune adresse du reseau de la maison dans la page")


def section_sauvegarde():
    print("== Sauvegarde ==")
    restaurer = re.search(r'\$\("s-restaurer"\)\.onclick = async function \(\) \{(.*?)\n\};', PAGE, re.S)
    corps = restaurer[1] if restaurer else ""
    avant = corps.split("await", 1)[0]
    verifie(("sCorps(" in avant, corps.count("sCorps("), "S.env" in corps), (True, 1, False),
            "restaurer : env et adresse lus une fois, avant le premier await (un changement pendant la lecture ne vise pas un autre module)")
    verifie(bool(re.search(r'\$\("s-env"\)\.disabled = \$\("s-hote"\)\.disabled = S\.occupe', PAGE)), True,
            "#s-env et #s-hote grises pendant une operation")


def section_aide():
    print("== Aide ==")
    aide = re.search(r'<div id="vue-aide".*?(?=<script>)', PAGE, re.S)
    texte = " ".join(aide[0].split()) if aide else ""         # retours a la ligne du source ecartes
    for attendu in ("Ports COM", "PIN du module", "my_config_secrets.h", "Premier flash par câble", "Effacer puis téléverser",
                    "Wi-Fi", "non vérifié", "Forcer malgré la release", "moitié flashé", "pyserial", "WLED-AP"):
        verifie(attendu in texte, True, f"Aide contient {attendu!r}")
    verifie(bool(re.search(r"supprime aussi le Wi-Fi|perd[^.]*Wi-Fi", texte)), True, "Aide : l'effacement fait perdre le Wi-Fi")
    verifie("SAUF" in texte or "sauf si" in texte, True, "Aide : ... sauf identifiants compiles")
    verifie("pas rétablis" in texte or "ne sont pas rétablis" in texte, True, "Aide : mots de passe et PIN non retablis par une restauration")


def section_forme():
    print("== Forme ==")
    fichiers = sorted(DOSSIER_CODE.glob("build_page*.py"))
    verifie([f.name for f in fichiers][:3], ["build_page.py", "build_page_aide.py", "build_page_sauvegarde.py"], "fichiers de la page : build_page, aide, sauvegarde en tete")
    for f in fichiers + [Path(__file__)]:
        n = len(f.read_text(encoding="utf-8").splitlines())
        limite = 450 if f == Path(__file__) else 500
        verifie(n < limite, True, f"{f.name} : {n} lignes (< {limite})")
    acces = acces_web.Acces(0, True, "Build et téléversement WLED")
    habillee = acces.habille(PAGE)
    verifie(("id='barre-outils'" in habillee, "manifest" in habillee), (True, True), "acces.habille : barre de l'annuaire et manifeste ajoutes")
    verifie(PAGE.count("<script>") >= 2 and PAGE.count("<script>") == PAGE.count("</script>"), True, "scripts ouverts et fermes")


def section_syntaxe():
    print("== Syntaxe JavaScript ==")
    node = shutil.which("node")
    if not node:
        print("SAUTE node absent : la syntaxe du JavaScript n'est pas controlee (la capture Chrome la couvre)")
        return
    for i, code in enumerate(re.findall(r"<script>(.*?)</script>", PAGE, re.S)):
        chemin = Path(DOSSIER) / f"page_{i}.js"
        chemin.write_text(code, encoding="utf-8")
        r = subprocess.run([node, "--check", str(chemin)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        verifie((r.returncode, r.stderr.strip().splitlines()[:3]), (0, []), f"script {i} : node --check")


def principal():
    try:
        section_structure()
        section_routes()
        section_pin()
        section_interdits()
        section_sauvegarde()
        section_aide()
        section_forme()
        section_syntaxe()
    finally:
        shutil.rmtree(DOSSIER, ignore_errors=True)
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(principal())
