"""Client HTTP minimal d'un module WLED : /json/info et /json/nodes, sans dependance. Utilise par la detection.

`hote` est une adresse IPv4 (ou un nom) qui peut porter `:port`. Aucune fonction ne leve : une erreur reseau, un delai
depasse, un statut autre que 200 ou un corps inattendu donnent `None` (info) ou `[]` (noeuds).
"""
import http.client
import json
import urllib.request

TAILLE_MAX = 1 << 20     # un module repond quelques ko : au-dela, ce n'est pas un module WLED
# Pas de proxy : l'adresse est sur le reseau local et un proxy systeme (variables d'environnement, Windows) la fausserait.
_OUVRE = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


def _json(hote, chemin, delai):
    """Objet JSON rendu par GET http://<hote><chemin>, ou None. `delai` borne chaque operation reseau.

    shortcut: le delai vaut par operation (connexion, lecture), pas pour la duree totale ; un module qui distille
    sa reponse octet par octet la prolongerait. A reprendre avec une echeance globale si le cas se presente.
    """
    try:
        with _OUVRE(f"http://{hote}{chemin}", timeout=delai) as reponse:
            if reponse.status != 200:
                return None
            return json.loads(reponse.read(TAILLE_MAX))
    except (OSError, http.client.HTTPException, ValueError, RecursionError):   # URLError, delai, 404, JSON ou URL invalide
        return None


def info(hote, delai=1.5):
    """Reponse de /json/info (dict avec une `mac` texte), ou None si le module ne repond pas comme un module WLED."""
    donnees = _json(hote, "/json/info", delai)
    return donnees if isinstance(donnees, dict) and isinstance(donnees.get("mac"), str) and donnees["mac"] else None


def noeuds(hote, delai=1.5):
    """Adresses (`ip`, telles que rendues) des voisins annonces par /json/nodes ; [] sur erreur."""
    donnees = _json(hote, "/json/nodes", delai)
    liste = donnees.get("nodes") if isinstance(donnees, dict) else None
    if not isinstance(liste, list):
        return []
    return [n["ip"] for n in liste if isinstance(n, dict) and isinstance(n.get("ip"), str) and n["ip"]]
