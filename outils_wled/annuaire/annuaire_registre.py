"""Registre des outils PC de l'annuaire WLED (port 7810) : donnees pures et validation des parametres.

Rien ici ne lance de processus ni n'ouvre de port. L'annuaire (serveur, page) consomme :
    OUTILS, GROUPES, par_id(), valide(), en_json().
Securite : valide() est la seule porte par ou des valeurs venues de la page deviennent des arguments
de ligne de commande. Chaque valeur est contrainte (drapeau on/off ou entier borne), jamais un texte libre.
"""

from dataclasses import dataclass

GROUPES = ["Préparer", "Déployer", "Essais"]
CONSOLE = "%LOCALAPPDATA%\\outils_wled\\consoles\\{}.log"
ARRET = ("Pour l'arrêter : bouton Arrêter de l'annuaire, ou Ctrl+C dans son terminal "
         "s'il a été lancé ailleurs.")


@dataclass
class Parametre:
    cle: str
    libelle: str
    option: str
    defaut: str
    genre: str          # port_http | drapeau (case : "on" -> option seule, "off" -> rien)


@dataclass
class Outil:
    id: str
    nom_acces: str
    nom: str
    groupe: str
    interet: str
    aide: str
    module: str                     # nom pointe, lance par python -m depuis la racine du depot
    parametres: list
    cle_port_page: str
    journaux: str
    dans_job: bool = True
    route_occupe: str = ""
    arret_refuse: str = ""          # pourquoi l'arret est refuse quand route_occupe repond en_cours (aide de la page)

    def port_page(self, valeurs):
        for p in self.parametres:
            if p.cle == self.cle_port_page:
                return int(valeurs.get(p.cle, p.defaut))
        raise KeyError(self.cle_port_page)


def _port(cle, defaut, libelle="Port de la page"):
    return Parametre(cle, libelle, "--" + cle.replace("_", "-"), str(defaut), "port_http")


OUTILS = [
    Outil(
        "faux_module", "faux module WLED", "Faux module WLED", GROUPES[2],
        "Imite l'API JSON d'un contrôleur WLED, pour essayer les outils sans carte.",
        "Petit serveur HTTP qui répond comme un module WLED (/json/info, /json/nodes, /json/state) : la détection et "
        "les outils le voient comme une vraie carte. Paramètres : le port (7819) et « Simuler un flux Hyperion » "
        "(--temps-reel : le module se dit en réception temps réel, mode DDP). " + ARRET,
        "outils_wled.outils.faux_module.faux_module",
        [_port("http", 7819),
         Parametre("temps_reel", "Simuler un flux Hyperion", "--temps-reel", "off", "drapeau")],
        "http",
        "Console capturée : " + CONSOLE.format("faux_module") + "."),
]


def par_id(id):
    for o in OUTILS:
        if o.id == id:
            return o
    raise KeyError(id)


def _entier(valeur, libelle):
    try:
        return int(str(valeur).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{libelle} : nombre entier attendu")


def _valide_une(p, valeur):
    """Renvoie la valeur validee (chaine) d'un parametre, ou leve ValueError."""
    if p.genre == "port_http":
        n = _entier(valeur, p.libelle)
        if not 1024 <= n <= 65535:
            raise ValueError(f"{p.libelle} : port entre 1024 et 65535 attendu")
        return str(n)
    if p.genre == "drapeau":
        v = {"on": "on", "off": "off", "true": "on", "false": "off"}.get(str(valeur).strip().lower())
        if v is None:
            raise ValueError(f"{p.libelle} : on ou off attendu")
        return v
    raise ValueError(f"{p.libelle} : genre inconnu")


def valide(outil, valeurs):
    """Arguments CLI [option, valeur, ...] dans l'ordre des parametres ; ValueError sinon."""
    inconnues = sorted(set(valeurs) - {p.cle for p in outil.parametres})
    if inconnues:
        raise ValueError("paramètre inconnu : " + ", ".join(inconnues))
    args = []
    for p in outil.parametres:
        v = _valide_une(p, valeurs.get(p.cle, p.defaut))
        if p.genre == "drapeau":       # option sans valeur, presente seulement si cochee
            args += [p.option] if v == "on" else []
            continue
        args += [p.option, v]
    return args


def en_json():
    """Registre pour la page (sans le module lance : la page n'en a pas l'usage)."""
    outils = []
    for o in OUTILS:
        outils.append({"id": o.id, "nom_acces": o.nom_acces, "nom": o.nom, "groupe": o.groupe,
                       "interet": o.interet, "aide": o.aide, "parametres": [vars(p).copy() for p in o.parametres],
                       "cle_port_page": o.cle_port_page, "journaux": o.journaux, "dans_job": o.dans_job,
                       "route_occupe": o.route_occupe, "arret_refuse": o.arret_refuse,
                       "port_defaut": o.port_page({})})
    return {"groupes": list(GROUPES), "outils": outils}
