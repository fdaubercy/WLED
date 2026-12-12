"""Client HTTP de l'outil de build vers un module WLED en marche : requete simple, envoi multipart par morceaux, deverrouillage
par PIN, etat de la mise a jour OTA, uptime et attente du retour d'un module qui redemarre. Utilise par les sauvegardes et le
televersement par le reseau.

`hote` est une adresse IPv4 (ou un nom) qui peut porter `:port`. http.client direct : aucun proxy (adresse du reseau local).
Le statut HTTP decide, jamais le texte (WLED repond par des pages HTML) : un statut d'erreur est rendu, pas leve.
Erreurs : une panne reseau, un delai depasse, une reponse HTTP invalide ou une adresse ou un chemin inutilisable (hote
invalide pour IDNA, chemin non ASCII) levent OSError ; une reponse bien formee mais inattendue (statut ou JSON) leve
RuntimeError. `arret` (poste_multipart, deverrouille, attend_retour) leve InterruptedError, qui est une OSError : un appelant qui
rattrape OSError doit rattraper InterruptedError avant. Le PIN ne voyage que dans le corps d'un POST : il n'est ni
journalise ni repris dans un message d'erreur.
"""
import contextlib
import json
import select
import time
import uuid
from http.client import HTTPConnection, HTTPException, IncompleteRead

from outils_wled.commun import client_wled

CORPS_MAX = 2 * 1024 * 1024    # octets lus dans une reponse : un module repond quelques ko
MORCEAU = 8192                 # octets par envoi : la progression et l'arret se jouent a ce grain
ATTENTE_PIN = 3.2              # s avant de ressaisir le PIN : le module ignore une saisie faite moins de 3 s apres un echec
DELAI_INFO = 2.0               # s par lecture de /json/info (uptime, attente du retour)
MARGE_UPTIME = 2               # s : troncature des deux uptime entiers et latences des deux lectures, dans la preuve de redemarrage


@contextlib.contextmanager
def _erreurs_http():
    """Une reponse HTTP invalide (BadStatusLine, IncompleteRead, adresse mal formee) ou une adresse ou un chemin que les codecs
    refusent (UnicodeError : hote a..b, chemin non ASCII) devient une OSError, comme une panne reseau."""
    try:
        yield
    except OSError:
        raise
    except HTTPException as erreur:
        raise OSError(f"reponse HTTP invalide ({type(erreur).__name__})") from erreur
    except UnicodeError as erreur:
        raise OSError(f"adresse ou chemin invalide ({type(erreur).__name__})") from erreur


def coupe(arret, message):
    """InterruptedError si `arret` est donne et vrai."""
    if arret is not None and arret():
        raise InterruptedError(message)


def _dort(duree, arret, message):
    """Dort `duree` s par tranches de 0,1 s ; `arret()` vrai -> InterruptedError."""
    fin = time.monotonic() + duree
    while (reste := fin - time.monotonic()) > 0:
        coupe(arret, message)
        time.sleep(min(0.1, reste))


def _attend_reponse(connexion, delai, arret):
    """Attend que la reponse commence (socket lisible), par tranches de 0,2 s au plus : `arret()` vrai -> InterruptedError,
    `delai` total depasse -> TimeoutError. Le module peut flasher avant de repondre : le delai y est large."""
    fin = time.monotonic() + delai
    while True:
        coupe(arret, "attente de la reponse interrompue")
        reste = fin - time.monotonic()
        if reste <= 0:
            raise TimeoutError("pas de reponse du module")
        if select.select([connexion.sock], [], [], min(0.2, reste))[0]:
            return


def _connexion(hote, delai):
    if not hote:
        raise OSError("adresse du module vide")       # HTTPConnection("") se connecterait a ce PC
    return HTTPConnection(hote, timeout=delai)


def _reponse(connexion):
    reponse = connexion.getresponse()
    corps = reponse.read(CORPS_MAX)
    if reponse.length and len(corps) < CORPS_MAX:     # read(amt) rend en silence ce qui est arrive d'un corps coupe
        raise IncompleteRead(corps, reponse.length)
    return reponse.status, corps


def requete(hote, methode, chemin, corps=None, entetes=None, delai=5.0):
    """(statut, corps) de la reponse a `methode chemin` ; le corps est lu jusqu'a 2 Mio. `delai` borne chaque operation
    reseau (connexion, envoi, lecture), pas la duree totale."""
    connexion = None
    try:
        with _erreurs_http():
            connexion = _connexion(hote, delai)
            connexion.request(methode, chemin, corps, entetes or {})
            return _reponse(connexion)
    finally:
        if connexion is not None:
            connexion.close()


def poste_multipart(hote, chemin, champs, fichier, delai, progression=None, arret=None):
    """POST multipart/form-data -> (statut, corps). `champs` : [(nom, valeur)] texte, envoyes avant `fichier` (le module lit
    skipValidation au premier morceau du fichier) ; `fichier` : (nom du champ, nom du fichier, donnees).

    Envoi par morceaux de MORCEAU ; `progression(envoyes, total)` compte les octets du corps, total compris. `arret()` vrai,
    verifie avant chaque morceau et pendant l'attente de la reponse (tranches de 0,2 s), coupe l'envoi par InterruptedError
    (shortcut: un morceau bloque ne s'interrompt qu'au `delai`). Si l'envoi echoue sur OSError (refus precoce du module,
    qui coupe ou n'attend plus le corps), la reponse deja arrivee est lue quand elle existe et son statut est rendu ; sinon
    l'OSError de l'envoi est levee. `delai` borne chaque operation et l'attente de la reponse apres l'envoi (le module peut
    flasher avant de repondre : TimeoutError, une OSError, au-dela).
    """
    nom, nom_fichier, donnees = fichier
    if any(c in texte for texte in [n for n, _ in champs] + [nom, nom_fichier] for c in '"\r\n'):
        raise ValueError("nom de champ ou de fichier invalide")
    frontiere = "wledbuild" + uuid.uuid4().hex
    corps = "".join(f'--{frontiere}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n' for n, v in champs)
    corps = (corps + f'--{frontiere}\r\nContent-Disposition: form-data; name="{nom}"; filename="{nom_fichier}"\r\n'
             "Content-Type: application/octet-stream\r\n\r\n").encode("utf-8") + donnees + f"\r\n--{frontiere}--\r\n".encode("ascii")
    connexion = None
    try:
        with _erreurs_http():
            connexion = _connexion(hote, delai)
            connexion.connect()                       # un refus de connexion n'est pas un refus precoce : pas de reponse a lire
            try:
                connexion.putrequest("POST", chemin)
                connexion.putheader("Content-Type", f"multipart/form-data; boundary={frontiere}")
                connexion.putheader("Content-Length", str(len(corps)))
                connexion.endheaders()
                for debut in range(0, len(corps), MORCEAU):
                    coupe(arret, "envoi interrompu")
                    connexion.send(corps[debut:debut + MORCEAU])
                    if progression is not None:
                        progression(min(debut + MORCEAU, len(corps)), len(corps))
            except InterruptedError:
                raise
            except OSError as erreur:                 # le module a pu repondre avant de couper : sa reponse attend dans le tampon
                try:
                    return _reponse(connexion)
                except (OSError, HTTPException):
                    raise erreur from None
            _attend_reponse(connexion, delai, arret)
            return _reponse(connexion)
    finally:
        if connexion is not None:
            connexion.close()


def deverrouille(hote, pin, arret=None):
    """True si le PIN des reglages du module est accepte (ou s'il n'y en a pas), False sinon.

    POST /json {"pin"} (200 attendu, autre statut = RuntimeError) puis sonde GET /edit?func=list : 200 = ouvert, 401 =
    verrouille, autre statut = RuntimeError. Apres un 401, attend ATTENTE_PIN et recommence une fois : le module ignore une
    saisie faite moins de 3 s apres un echec, y compris celle d'un autre client, et la sonde ne distingue pas ce cas d'un
    mauvais PIN. `arret()` vrai, verifie avant chaque saisie et pendant l'attente (tranches de 0,1 s), leve InterruptedError.
    Le PIN n'est jamais dans l'adresse (les journaux des modules et des serveurs la gardent) : seulement dans le corps du POST.
    """
    corps = json.dumps({"pin": pin}).encode("utf-8")
    for essai in range(2):
        if essai:
            _dort(ATTENTE_PIN, arret, "attente du PIN interrompue")
        coupe(arret, "saisie du PIN interrompue")
        statut = requete(hote, "POST", "/json", corps, {"Content-Type": "application/json"})[0]   # sans ce type, le firmware repond 404
        if statut != 200:
            raise RuntimeError(f"POST /json : statut {statut} inattendu")
        statut = requete(hote, "GET", "/edit?func=list")[0]
        if statut == 200:
            return True
        if statut != 401:
            raise RuntimeError(f"sonde du PIN (/edit?func=list) : statut {statut} inattendu")
    return False


def etat_ota(hote):
    """{"ota": mise a jour OTA presente dans ce firmware (GET /update = 501 : non), "verrou": OTA verrouillee dans les
    reglages de securite (ota.lock de GET /json/cfg), "pin_requis": PIN a saisir (GET /update = 401 sans verrou)}.
    RuntimeError si GET /update rend un statut autre que 200, 401 ou 501, ou si GET /json/cfg ne rend pas un JSON avec ota.lock."""
    statut = requete(hote, "GET", "/update")[0]
    if statut == 501:
        return {"ota": False, "verrou": False, "pin_requis": False}
    if statut not in (200, 401):
        raise RuntimeError(f"GET /update : statut {statut} inattendu")
    statut_cfg, corps = requete(hote, "GET", "/json/cfg")
    verrou = None
    if statut_cfg == 200:
        with contextlib.suppress(ValueError, KeyError, TypeError, RecursionError):
            verrou = bool(json.loads(corps)["ota"]["lock"])
    if verrou is None:
        raise RuntimeError(f"GET /json/cfg : statut {statut_cfg} sans ota.lock lisible")
    return {"ota": True, "verrou": verrou, "pin_requis": statut == 401 and not verrou}


def info_module(hote):
    """Reponse de GET /json/info (dict). RuntimeError si le module ne repond pas comme un module WLED ou ne donne pas un uptime entier."""
    etat = client_wled.info(hote, DELAI_INFO)
    if etat is None or not isinstance(etat.get("uptime"), int):
        raise RuntimeError("le module ne répond pas ou ne donne pas son uptime (/json/info)")
    return etat


def attend_retour(hote, uptime_avant, delai, intervalle, attente_min=None, arret=None):
    """Attend qu'un module qui redemarre revienne -> (vu_muet, etat), sans lever de RuntimeError : l'appelant choisit ses messages.

    Lit /json/info toutes les `intervalle` s. Le module est revenu quand il repond de nouveau apres un silence, ou avec un uptime
    plus petit que `uptime_avant` : `etat` est alors sa reponse. Sinon `etat` vaut None : `vu_muet` vrai = il ne s'est pas remis
    a repondre en `delai` s ; faux = il n'a jamais cesse de repondre, sans redemarrer, en `attente_min` s (defaut `delai`, au plus
    `delai`). Un module revenu apres un silence peut avoir un uptime pas plus petit : le verifier si la preuve l'exige.
    `arret()` vrai, verifie avant chaque lecture et pendant l'attente (tranches de 0,1 s), leve InterruptedError.
    shortcut: un module qui ne cesse jamais de repondre et dont l'uptime avant l'envoi etait de quelques secondes ne prouve pas
    son redemarrage ; a revoir si cela arrive.
    """
    debut = time.monotonic()
    fin_muet = debut + delai
    fin_repond = debut + (delai if attente_min is None else min(attente_min, delai))
    muet = False
    while True:
        coupe(arret, "attente du retour interrompue")
        etat = client_wled.info(hote, DELAI_INFO)
        if etat is None:
            muet = True
        elif muet or (isinstance(etat.get("uptime"), int) and etat["uptime"] < uptime_avant):
            return muet, etat
        if time.monotonic() >= (fin_muet if muet else fin_repond):
            return muet, None
        _dort(intervalle, arret, "attente du retour interrompue")


def preuve_redemarrage(apres, uptime_avant, lu_a):
    """Vrai si le module revenu (`apres`, sa reponse /json/info) a redemarre : un module reste allume (coupure Wi-Fi) a au moins
    l'uptime d'avant (`uptime_avant`, lu a l'instant `lu_a` de time.monotonic) plus le temps ecoule ; un module revenu a deja quelques
    secondes d'uptime, d'ou la comparaison a cette somme, moins MARGE_UPTIME, et pas au seul uptime d'avant. Uptime entier exige :
    `type(x) is int` ecarte un booleen, qu'isinstance laisserait passer."""
    uptime = apres.get("uptime")
    return type(uptime) is int and uptime < uptime_avant + time.monotonic() - lu_a - MARGE_UPTIME
