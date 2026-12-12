"""Routes du faux module WLED pour les essais d'OTA, de sauvegarde et de PIN (statuts et textes de wled00/wled_server.cpp
et wled00/ota_update.cpp). Chaque route rend (statut, type de contenu, corps en octets), ou None si elle ne la connait pas.

Etat d'essai : le dict du faux module, partage avec le banc ; `complete` y ajoute les cles absentes.
    release    nom de release du firmware en place (defaut ESP32-S3_16MB_opi)
    demarre_a  time.monotonic() du demarrage (d'ou `uptime`) ; dans le futur : le module redemarre et ne repond plus
    pin        PIN des reglages, "" = aucun ; pin_ok : PIN saisi (le firmware le reverrouille a chaque redemarrage)
    ota_lock   mises a jour OTA verrouillees dans les reglages de securite
    fichiers   {"/cfg.json": octets, "/presets.json": octets}, ce que `/upload` ecrit
    coupure    secondes de mutisme apres un redemarrage ; None : ne revient jamais (essais seulement, pas en option)
    requetes   [(methode, adresse avec sa requete, ex. "/edit?func=list")] des requetes traitees (muet : aucune)
Ecarts assumes avec le firmware : pas de delai de 3 s entre deux saisies du PIN (util.cpp), pas de controle de
sous-reseau ni de safe_update_version, pas de /json/cfg en POST.
"""
import html
import json
import re
import time

from outils_wled.outils.build import build_metadonnees

JSON = "application/json; charset=utf-8"
TEXTE = "text/plain; charset=utf-8"
HTML = "text/html; charset=utf-8"
RELEASE_DEFAUT = "ESP32-S3_16MB_opi"
COUPURE_DEFAUT = 3.0
VERROU_PIN = "Please unlock settings using PIN code!"
VERROU_OTA = "Please unlock OTA in security settings!"


def complete(etat):
    """Ajoute a `etat` les cles d'essai absentes (sans lire les autres) ; rend `etat`."""
    etat.setdefault("release", RELEASE_DEFAUT)
    etat.setdefault("demarre_a", time.monotonic())
    etat.setdefault("pin", "")
    etat.setdefault("pin_ok", not etat["pin"])
    etat.setdefault("ota_lock", False)
    etat.setdefault("fichiers", {"/cfg.json": json.dumps({"id": {"name": etat.get("nom", "Faux WLED")}}).encode("utf-8"),
                                 "/presets.json": b'{"0":{}}'})
    etat.setdefault("coupure", COUPURE_DEFAUT)
    etat.setdefault("requetes", [])
    return etat


def muet(etat):
    return time.monotonic() < etat["demarre_a"]


def pin_valide(etat):
    return not etat["pin"] or etat["pin_ok"]


def redemarre(etat, release=None):
    """Redemarrage : mutisme de `coupure` s (uptime remis a zero au retour), release du nouveau firmware, PIN reverrouille."""
    # demarre_a d'abord : le module est muet avant que le reste change, aucune requete n'en voit un etat a moitie neuf
    etat["demarre_a"] = float("inf") if etat["coupure"] is None else time.monotonic() + etat["coupure"]
    if release is not None:
        etat["release"] = release
    etat["pin_ok"] = not etat["pin"]


def reponse_json(objet, statut=200):
    return statut, JSON, json.dumps(objet, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def message(statut, titre, texte=""):
    """Page de message du firmware (serveMessage)."""
    page = f"<!DOCTYPE html><html><body><h2>{html.escape(titre, quote=False)}</h2>{html.escape(texte, quote=False)}</body></html>"
    return statut, HTML, page.encode("utf-8")


def multipart(corps, type_contenu):
    """Parties d'un corps multipart/form-data : [(nom, nom de fichier ou None, donnees)] dans l'ordre ; [] si ce n'en est pas un."""
    m = re.search(r'boundary=(?:"([^"]+)"|([^;\s]+))', type_contenu, re.I)
    if not m:
        return []
    parties = []
    # le CRLF fait partie du delimiteur : les donnees gardent leurs propres fins de ligne et un « --B » en milieu de ligne
    for bloc in (b"\r\n" + corps).split(b"\r\n--" + (m.group(1) or m.group(2)).encode("latin-1"))[1:]:
        if bloc.startswith(b"--"):                         # delimiteur de fin
            break
        entetes, separateur, donnees = bloc.partition(b"\r\n\r\n")
        if not separateur:
            continue
        champs = {}
        for ligne in entetes.decode("utf-8", "replace").split("\r\n"):
            if ligne.lower().startswith("content-disposition"):
                for cle, entre_guillemets, nu in re.findall(r';\s*(\w+)=(?:"([^"]*)"|([^;\s]*))', ligne):
                    champs[cle.lower()] = entre_guillemets or nu
        parties.append((champs.get("name", ""), champs.get("filename"), donnees))
    return parties


def reponse_get(etat, chemin, requete):
    """GET des fichiers de configuration, de /json/cfg, /edit et /update. `requete` : parametres de l'adresse (dict)."""
    if chemin in ("/cfg.json", "/presets.json"):
        donnees = etat["fichiers"].get(chemin)
        return None if donnees is None else (200, JSON, donnees)
    if chemin == "/json/cfg":
        return reponse_json({"ota": {"lock": etat["ota_lock"], "same-subnet": True}})
    if chemin == "/edit":
        if not pin_valide(etat):
            return message(401, "Access Denied", VERROU_PIN)
        if requete.get("func") == "list":
            return reponse_json([{"name": nom.lstrip("/"), "type": "file", "size": len(donnees)}
                                 for nom, donnees in etat["fichiers"].items()])
        return None
    if chemin == "/update":                                # ici le verrou OTA passe avant le PIN, comme dans le firmware
        if etat["ota_lock"]:
            return message(401, "Access Denied", VERROU_OTA)
        if not pin_valide(etat):
            return message(401, "Access Denied", VERROU_PIN)
        return message(200, "WLED Software Update")
    return None


def refus_poste(etat, chemin):
    """Refus de POST /update decide avant la lecture du corps (le firmware refuse au premier morceau) : le PIN passe
    avant le verrou OTA. None : permis."""
    if chemin != "/update":
        return None
    if not pin_valide(etat):
        return message(401, "Access Denied", VERROU_PIN)
    if etat["ota_lock"]:
        return message(401, "Access Denied", VERROU_OTA)
    return None


def reponse_poste(etat, chemin, corps, type_contenu):
    if chemin == "/json":                                  # le firmware (AsyncJson.h) ne sert /json en POST qu'en application/json, sinon 404
        return _poste_json(etat, corps) if type_contenu.partition(";")[0].strip().lower() == "application/json" else None
    if chemin == "/upload":
        return _poste_upload(etat, corps, type_contenu)
    if chemin == "/update":
        return _poste_update(etat, corps, type_contenu)
    return None


def _poste_json(etat, corps):
    try:
        racine = json.loads(corps)
    except ValueError:
        racine = None
    if not isinstance(racine, dict):
        return reponse_json({"error": 9}, 400)             # ERR_JSON
    pin = racine.get("pin")
    if isinstance(pin, str):                               # checkSettingsPIN : strncmp sur 4 caracteres, un mauvais PIN reverrouille
        etat["pin_ok"] = not etat["pin"] or pin[:4] == etat["pin"][:4]
    return 200, JSON, b'{"success":true}'


def _poste_upload(etat, corps, type_contenu):
    if not pin_valide(etat):                               # le firmware repond 401 a la fin du corps, rien n'est ecrit
        return 401, TEXTE, VERROU_PIN.encode("utf-8")
    recus = [(nom, donnees) for _, nom, donnees in multipart(corps, type_contenu) if nom]
    if not recus:
        return 400, TEXTE, b"No file"
    for nom, donnees in recus:
        etat["fichiers"][nom if nom.startswith("/") else "/" + nom] = donnees
    if any("cfg.json" in nom for nom, _ in recus):
        redemarre(etat)
        return 200, TEXTE, b"Config restore ok.\nRebooting..."
    return 200, TEXTE, b"File Uploaded!"


def _poste_update(etat, corps, type_contenu):
    parties = multipart(corps, type_contenu)
    rang = next((i for i, (_, nom, _) in enumerate(parties) if nom), None)
    if rang is None:
        return message(500, "Update failed!", "Internal server fault")
    # le firmware lit skipValidation au premier morceau du fichier : un champ place apres lui n'existe pas encore
    passe = any(nom == "skipValidation" and fichier is None and donnees == b"1" for nom, fichier, donnees in parties[:rang])
    meta = build_metadonnees.lit(parties[rang][2])
    if not passe:
        erreur = ""
        if meta is None:
            erreur = "This firmware file is missing compatibility metadata."
        elif build_metadonnees.release_normale(meta["release"]) != build_metadonnees.release_normale(etat["release"]):
            erreur = f"Firmware release name mismatch: current='{etat['release']}', uploaded='{meta['release']}'."
        if erreur:
            return message(500, "Update failed!", erreur + " Enable 'Ignore firmware validation' to proceed anyway.")
    redemarre(etat, meta["release"] if meta else None)
    return message(200, "Update successful!", "Rebooting now...")
