"""Televersement d'un firmware.bin par le reseau vers un module WLED en marche (POST /update).

Deroule d'`envoie_firmware`, dans cet ordre (le premier refus arrete tout, rien n'est envoye avant l'etape 5) :
  1  controle de `hote` (ValueError), de `arret`, lecture du binaire (RuntimeError s'il est illisible)
  2  /json/info du module : release et uptime d'avant
  3  etat OTA : absente (501), verrouillee dans les reglages de securite, PIN requis (GET /update = 401 sans verrou)
  4  release du binaire (build_metadonnees.lit) comparee a celle du module, `_V4` mis de cote ; refus avant l'envoi, sauf `forcer`
  5  PIN saisi si le module le demande (aucune saisie sans PIN : elle compterait comme un echec et bloquerait la suivante 3 s)
  6  POST /update (`skipValidation=1` avant le fichier avec `forcer`) ; seul le statut 200 passe, 401 ici = refus de sous-reseau
  7  attente du retour (build_http.attend_retour), puis preuves : uptime reparti de zero (plus petit que l'uptime d'avant plus le temps
     ecoule depuis sa lecture : un module revenu a deja quelques secondes d'uptime), release du module = celle du binaire
Le firmware lit skipValidation au premier morceau du fichier : le champ part avant lui (build_http.poste_multipart). Le statut
HTTP decide, jamais le texte de la page. Le PIN ne voyage que dans le corps du POST /json de build_http : il n'est dans aucun
message, aucun evenement ni aucune adresse. Il se reverrouille au redemarrage du module.

Erreurs : RuntimeError (message pour la page ; une panne reseau devient « échange avec le module impossible »), ValueError
(`hote` invalide), InterruptedError (`arret()` vrai). Un arret n'empeche l'application que s'il tombe avant le dernier morceau :
le firmware applique la mise a jour a la fin de la requete si le corps est complet (wled00/ota_update.cpp:203, Update.end), donc un
arret pendant l'attente de la reponse ou du retour peut laisser le module sur la nouvelle release.
Banc : outils_wled/tests/test_build_ota.py. La sauvegarde automatique avant l'envoi n'est pas ici : elle est dans la serie d'actions.
"""
import re
import time
from pathlib import Path

from outils_wled.outils.build import build_http, build_metadonnees

HOTE = re.compile(r"[^\s/\\@?#]+")      # adresse ou nom, avec :port ; ni chemin, ni identifiants, ni requete
DELAI_ENVOI = 120.0                     # s par operation reseau du POST /update : ~1,3 Mio en Wi-Fi, puis ecriture en flash avant la reponse
ENVOI_DE, ENVOI_A = 15, 85              # part de la barre (en %) donnee a l'envoi du fichier


def _release(info):
    release = info.get("release")
    if not isinstance(release, str):
        raise RuntimeError("le module ne donne pas sa release (/json/info)")
    return release


def _controle_release(forcer, release_module, meta):
    """Refus avant l'envoi d'un firmware d'une autre release (sans `forcer`) ou sans metadonnees : le module le refuserait de toute facon."""
    if forcer:
        return
    if meta is None:
        raise RuntimeError(f"release différente : module {release_module}, firmware sans métadonnées")
    if build_metadonnees.release_normale(meta["release"]) != build_metadonnees.release_normale(release_module):
        raise RuntimeError(f"release différente : module {release_module}, firmware {meta['release']}")


def envoie_firmware(env, hote, binaire, rapporte, *, pin="", forcer=False, arret=None, retour=(90.0, 15.0, 2.0)):
    """Envoie le firmware `binaire` (Path d'un firmware.bin) au module `hote` de l'env `env` -> {"release", "uptime_avant",
    "uptime_apres"} (release et uptime relus sur le module revenu).

    `rapporte(etape, pourcent, detail)` : evenements de 0 a 100 % (controle, deverrouillage, envoi, redemarrage, termine), jamais le
    PIN. `pin` : PIN des reglages du module, utile s'il le demande. `forcer` : accepte une autre release ou un binaire sans
    metadonnees (skipValidation). `retour` : (delai total en s pour revoir le module apres l'envoi, attente minimale avant de
    juger qu'un module qui n'a jamais cesse de repondre n'a pas redemarre, intervalle entre deux lectures).

    `arret()` vrai avant le dernier morceau du fichier : rien n'est applique (le firmware n'applique pas un envoi incomplet). Vrai
    ensuite, pendant l'attente de la reponse ou du retour : le corps est complet, le firmware applique la mise a jour a la fin de la
    requete (ota_update.cpp:203) et le module peut revenir sur la nouvelle release malgre l'InterruptedError.
    """
    if not isinstance(hote, str) or not HOTE.fullmatch(hote):
        raise ValueError("adresse du module invalide")
    delai, attente_min, intervalle = retour
    build_http.coupe(arret, "téléversement interrompu")
    try:
        donnees = Path(binaire).read_bytes()
    except OSError as erreur:
        raise RuntimeError(f"firmware illisible : {erreur}") from None
    meta = build_metadonnees.lit(donnees)
    try:
        rapporte("controle", 0, f"{env} : lecture de l'état du module")
        avant = build_http.info_module(hote)
        lu_a = time.monotonic()                         # uptime d'avant lu a cet instant
        release_module = _release(avant)
        ota = build_http.etat_ota(hote)
        if not ota["ota"]:
            raise RuntimeError("OTA absente de ce firmware")
        if ota["verrou"]:
            raise RuntimeError("OTA verrouillée dans les réglages de sécurité du module")
        _controle_release(forcer, release_module, meta)
        rapporte("controle", 5, f"release du module : {release_module}")
        if ota["pin_requis"]:
            rapporte("deverrouillage", 10, "saisie du PIN du module")
            if not pin or not build_http.deverrouille(hote, pin, arret):
                raise RuntimeError("PIN requis ou refusé")
        rapporte("envoi", ENVOI_DE, f"{len(donnees) // 1024} Kio vers {hote}")
        dernier = [ENVOI_DE]

        def suivi(envoyes, total):
            pourcent = ENVOI_DE + (ENVOI_A - ENVOI_DE) * envoyes // total
            if pourcent > dernier[0]:                   # un evenement par pourcent gagne, pas un par morceau de 8 Kio
                dernier[0] = pourcent
                rapporte("envoi", pourcent, f"{envoyes // 1024} / {total // 1024} Kio")

        champs = [("skipValidation", "1")] if forcer else []
        statut = build_http.poste_multipart(hote, "/update", champs, ("update", "firmware.bin", donnees), DELAI_ENVOI, suivi, arret)[0]
        if statut == 401:                               # PIN accepte et OTA non verrouillee : reglage OTA same-subnet, ou PIN reverrouille depuis
            raise RuntimeError("refusé : client hors du sous-réseau autorisé (réglage OTA same-subnet du module) ou PIN reverrouillé entre-temps")
        if statut != 200:
            raise RuntimeError(f"refusé par le module : {statut}")
        rapporte("redemarrage", 90, "firmware accepté, attente du retour du module")
        muet, apres = build_http.attend_retour(hote, avant["uptime"], delai, intervalle, attente_min, arret)
        if apres is None:
            raise RuntimeError(f"le module n'a pas répondu {delai:g} s après l'envoi" if muet
                               else "le module n'a pas redémarré après l'envoi (uptime pas redescendu)")
        uptime = apres.get("uptime")
        if not build_http.preuve_redemarrage(apres, avant["uptime"], lu_a):
            raise RuntimeError("le module n'a pas redémarré après l'envoi (uptime pas redescendu)")
        if meta is not None and build_metadonnees.release_normale(str(apres.get("release"))) != build_metadonnees.release_normale(meta["release"]):
            raise RuntimeError(f"release inattendue après l'envoi : {apres.get('release')} au lieu de {meta['release']}")
        rapporte("termine", 100, f"release {apres.get('release')}, uptime {avant['uptime']} s puis {uptime} s")
        return {"release": apres.get("release"), "uptime_avant": avant["uptime"], "uptime_apres": uptime}
    except InterruptedError:                            # une OSError : a rattraper avant elle
        raise
    except OSError as erreur:
        raise RuntimeError(f"échange avec le module impossible : {erreur}") from None
