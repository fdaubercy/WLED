"""Detection des modules WLED du reseau et fusion avec la liste suivie (modules.json). Utilise par l'annuaire WLED.

Un « vu » est la reponse de client_wled.info() plus "hote" (l'adresse interrogee). `detecte` cherche par mDNS, interroge
aussi les `ip` de la liste et, si mDNS ne rend rien, les voisins annonces par /json/nodes ; `fusionne` apparie le tout.
"""
from concurrent.futures import ThreadPoolExecutor, wait
import time

from outils_wled.commun import client_wled, mdns

DELAI_INFO = 1.5        # delai passe a info() et noeuds()
MARGE = 0.3             # s : ecart tolere a chaque tour (fil lance en retard, poste charge) avant de relever les reponses
PARALLELE = 8


def _entree(module, vu):
    """Entree fusionnee : `module` de la liste (ou None) et `vu` (ou None)."""
    module = module or {}
    vu = vu or {}
    return {
        "nom": module.get("nom") or str(vu.get("name", "")),
        "env": module.get("env", ""),
        "projet": module.get("projet", ""),
        "mac": module.get("mac") or str(vu.get("mac", "")),
        "hote": vu.get("hote", ""),
        "ip_liste": module.get("ip", ""),
        "en_ligne": bool(vu),
        "ver": str(vu.get("ver", "")),
        "nom_module": str(vu.get("name", "")),
        "temps_reel": str(vu.get("lm") or "") if vu.get("live") else "",
        "connu": bool(module),
        "ip_changee": bool(vu) and bool(module.get("ip")) and module["ip"] != vu["hote"],
    }


def fusionne(liste, vus):
    """Liste (dans son ordre) appariee aux vus, par `mac` d'abord puis par `ip` ; puis les vus inconnus, par nom."""
    libres = {}
    for v in vus:                       # un meme module vu par deux adresses ne compte qu'une fois
        libres.setdefault(v["mac"], v)
    pris = [None] * len(liste)
    for i, m in enumerate(liste):
        if m["mac"]:
            pris[i] = libres.pop(m["mac"], None)
    for i, m in enumerate(liste):
        if not m["mac"] and m["ip"]:
            mac = next((k for k, v in libres.items() if v["hote"] == m["ip"]), None)
            pris[i] = libres.pop(mac) if mac is not None else None
    connus = [_entree(m, v) for m, v in zip(liste, pris)]
    return connus + sorted((_entree(None, v) for v in libres.values()), key=lambda e: e["nom"])


def _lance(pool, fonction, hotes):
    """Appels fonction(hote, DELAI_INFO) en parallele : {tache: hote}."""
    return {pool.submit(fonction, h, DELAI_INFO): h for h in hotes}


def _recolte(taches, echeance):
    """{hote: resultat} des taches finies avant `echeance` (time.monotonic)."""
    finies, _ = wait(taches, timeout=max(0.0, echeance - time.monotonic()))
    return {taches[f]: f.result() for f in finies}


def rattache(trouves, faux):
    """Pose l'env de chaque faux module ({hote, env}, fiche de presence) sur l'entree vue a son adresse, si elle n'en a pas
    (modules.json prime). Modifie et rend `trouves`."""
    envs = {f["hote"]: f["env"] for f in faux if f.get("env")}
    for entree in trouves:
        if not entree["env"] and entree["hote"] in envs:
            entree["env"] = envs[entree["hote"]]
    return trouves


def detecte(liste, delai=2.0, cherche=mdns.cherche, info=client_wled.info, noeuds=client_wled.noeuds, hotes_en_plus=()):
    """Modules de `liste` fusionnes avec ceux trouves sur le reseau ; duree bornee par `delai` + 2 (DELAI_INFO + MARGE).

    hotes_en_plus : adresses interrogees en plus (avec :port, comme le faux module de ce PC, absent de mDNS).

    shortcut: un appel encore en cours a l'echeance est abandonne (module affiche hors ligne) ; son thread finit seul
    sur le delai de client_wled. A revoir si des modules lents sont vus hors ligne a tort.
    """
    try:
        trouves = list(cherche(delai))
    except OSError:                     # reseau indisponible (bind, TTL) : on continue sans mDNS
        trouves = []
    hotes = list(dict.fromkeys(trouves + [m["ip"] for m in liste if m["ip"]] + list(hotes_en_plus)))
    debut = time.monotonic()
    pool = ThreadPoolExecutor(PARALLELE)
    try:
        # repli si mDNS n'a rien rendu : noeuds() part en meme temps qu'info() pour tenir dans 2 (DELAI_INFO + MARGE)
        taches_info = _lance(pool, info, hotes)
        taches_noeuds = _lance(pool, noeuds, hotes) if not trouves else {}
        reponses = _recolte(taches_info, debut + DELAI_INFO + MARGE)
        voisins = _recolte(taches_noeuds, debut + DELAI_INFO + MARGE)
        nouveaux = [n for h in hotes if reponses.get(h) for n in voisins.get(h, []) if n not in hotes]
        reponses.update(_recolte(_lance(pool, info, list(dict.fromkeys(nouveaux))), debut + 2 * (DELAI_INFO + MARGE)))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return fusionne(liste, [{**r, "hote": h} for h, r in reponses.items() if r])
