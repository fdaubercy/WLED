"""Liste des modules WLED suivie dans le depot (outils_wled/modules.json) : lecture validee, ajout, diff, ecriture.

Aucune ecriture sans diff montre et accord : l'appelant lit `empreinte`, montre `diff(texte(avant), texte(apres))`,
puis `ecrit` avec cette empreinte (refus si le fichier a change entre-temps). Toute erreur de contenu est un ValueError
au message lisible (affiche tel quel dans la page). Utilise par l'annuaire WLED.
"""
import difflib
import hashlib
import ipaddress
import json
import os
import re
from pathlib import Path

CHAMPS = ("nom", "env", "mdns", "ip", "mac", "projet")
_MAC = re.compile(r"[0-9a-f]{12}")
_IDENTIFIANT = re.compile(r"[A-Za-z0-9_-]+")


def chemin_defaut():
    """outils_wled/modules.json, a cote du paquet."""
    return Path(__file__).resolve().parent.parent / "modules.json"


def _valide(liste):
    """Rend `liste` si elle respecte les regles de modules.json, sinon ValueError « module n : raison »."""
    if not isinstance(liste, list):
        raise ValueError("la racine doit être une liste de modules")
    noms, macs = set(), set()
    for n, m in enumerate(liste, 1):
        if not isinstance(m, dict):
            raise ValueError(f"module {n} : un objet est attendu")
        if set(m) != set(CHAMPS):
            ecart = ", ".join(sorted(set(CHAMPS) ^ set(m)))
            raise ValueError(f"module {n} : champs attendus {', '.join(CHAMPS)} ; en trop ou manquants : {ecart}")
        for champ in CHAMPS:
            if not isinstance(m[champ], str):
                raise ValueError(f"module {n} : le champ {champ} doit être du texte")
        if not m["nom"].strip():
            raise ValueError(f"module {n} : le nom est vide")
        if m["nom"] in noms:
            raise ValueError(f"module {n} : le nom « {m['nom']} » existe déjà")
        noms.add(m["nom"])
        if m["mac"]:
            if not _MAC.fullmatch(m["mac"]):
                raise ValueError(f"module {n} : mac « {m['mac']} » invalide (12 chiffres hexadécimaux minuscules, sans séparateur)")
            if m["mac"] in macs:
                raise ValueError(f"module {n} : la mac {m['mac']} existe déjà")
            macs.add(m["mac"])
        if m["ip"]:
            try:
                ipaddress.IPv4Address(m["ip"])
            except ValueError:
                raise ValueError(f"module {n} : ip « {m['ip']} » invalide (adresse IPv4 attendue)") from None
        for champ in ("env", "projet"):
            if m[champ] and not _IDENTIFIANT.fullmatch(m[champ]):
                raise ValueError(f"module {n} : {champ} « {m[champ]} » invalide (lettres, chiffres, _ et - seulement)")
    return liste


def lit(chemin):
    """Liste des modules du fichier `chemin`, validee ; ValueError (message lisible) si illisible ou invalide."""
    try:
        brut = Path(chemin).read_bytes()
    except FileNotFoundError:
        raise ValueError(f"fichier introuvable : {chemin}") from None
    except OSError as e:
        raise ValueError(f"fichier illisible : {chemin} ({e})") from None
    try:
        donnees = json.loads(brut.decode("utf-8"))
    except ValueError as e:      # JSONDecodeError et UnicodeDecodeError sont des ValueError
        raise ValueError(f"JSON invalide dans {chemin} : {e}") from None
    return _valide(donnees)


def empreinte(chemin):
    """sha256 hexadecimal des octets du fichier, "" s'il n'existe pas."""
    try:
        return hashlib.sha256(Path(chemin).read_bytes()).hexdigest()
    except FileNotFoundError:
        return ""


def ajoute(liste, nouveau):
    """Nouvelle liste = `liste` + `nouveau`, validee en entier (ValueError) ; `liste` n'est pas modifiee."""
    return _valide([*liste, nouveau])


def texte(liste):
    """Contenu exact du fichier pour `liste`."""
    return json.dumps(liste, indent=2, ensure_ascii=False) + "\n"


def diff(avant, apres):
    """Diff unifie (texte) entre deux contenus de modules.json ; vide s'ils sont identiques."""
    return "".join(difflib.unified_diff(avant.splitlines(keepends=True), apres.splitlines(keepends=True),
                                        "a/modules.json", "b/modules.json"))


def ecrit(chemin, liste, empreinte_attendue):
    """Ecrit `liste` dans `chemin` si le fichier a encore l'empreinte lue ; ValueError sinon ou si la liste est invalide.

    Ecriture dans un .tmp voisin puis os.replace : le fichier reste complet meme si l'ecriture est interrompue.
    shortcut: la verification de l'empreinte et le remplacement ne sont pas atomiques ensemble ; outil mono-utilisateur,
    a verrouiller si plusieurs ecrivains deviennent possibles.
    """
    chemin = Path(chemin)
    _valide(liste)
    if empreinte(chemin) != empreinte_attendue:
        raise ValueError(f"{chemin.name} a été modifié entre-temps : relire la liste avant d'écrire")
    tmp = chemin.with_name(chemin.name + ".tmp")
    try:
        tmp.write_bytes(texte(liste).encode("utf-8"))      # en octets : Windows n'ajoute pas de CRLF
        os.replace(tmp, chemin)
    finally:
        tmp.unlink(missing_ok=True)
