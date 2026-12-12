r"""Progression d'un `pio run` de l'outil build : lecture de la sortie de pio, ligne a ligne.

Module PUR : aucune E/S, aucun appel a pio. Il recoit les lignes de la sortie (avec leurs codes ANSI et leurs chemins `\` ou
`/`) et en deduit l'etape, le pourcentage, le resultat et un extrait d'erreur. Les durees ne sont PAS lues dans la sortie :
elles sont mesurees par la serie d'actions. `lit_memoire` lit le bilan RAM et Flash d'une compilation reussie.

Les expressions suivent les formats de PlatformIO, SCons et esptool 5.2.0 (celui de la plateforme WLED), portees de l'outil
Tasmota (esptool 5.4) puis verifiees sur la vraie sortie d'une compilation de wled-esp32-cuisine (309 `Compiling`, `Linking`,
`RAM:` et `Flash:`, `[SUCCESS]`) et d'un vrai envoi par cable (2026-12-12 : quatre zones de 0 a 100 %, `Writing at` sans nom de
zone). Avant la premiere compilation, `npm ci`, `npm run build` et le gestionnaire de bibliotheques
ne produisent aucun evenement : l'etape reste « Pré-build ». WLED ne construit jamais de systeme de fichiers (pas de `buildfs`).
"""

import re
from collections import deque

ETAPE_PREBUILD = "Pré-build"
ETAPE_COMPILATION = "Compilation"
ETAPE_LIENS = "Édition des liens"
ETAPE_ENVOI = "Téléversement"
ETAPE_EFFACEMENT = "Effacement de la flash"

ACTIONS = ("compiler", "upload", "erase_upload")
PLAFOND = 99          # jamais 100 % avant le [SUCCESS] de pio

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")
# "Compiling <chemin>.o" : SCons, chemin avec / ou \ (les .cpp/.c seuls ne sont pas des objets)
_COMPILE = re.compile(r"^\s*Compiling\s+\S.*\.o\s*$")
_REPRIS = re.compile(r"^\s*Retrieved\s+`.*\.o' from cache\s*$")
# tolerance : esptool 5.4 (Tasmota) nomme la zone avant sa progression, "Writing 'chemin\bootloader.bin' at 0x00001000..." ; esptool
# 5.2.0 ne l'ecrit pas, le detail de l'envoi est alors vide
_ZONE = re.compile(r"^\s*Writing\s+'([^']+)'\s+at\s+0x")
_LIENS = re.compile(r"^\s*Linking\s+\S")
# esptool 5.2.0 (WLED) : "Writing at 0x00010000 [█████░░░░░]  42.1% 557056/1325056 bytes... ", puis "Wrote N bytes (M compressed) at
# 0x00010000 in X seconds" ; l'ancien "Writing at 0x... (45 %)" est aussi lu
_ESPTOOL = re.compile(r"Writing at 0x[0-9a-fA-F]+.*?(\d+(?:\.\d+)?)\s*%")
_ENVOI = re.compile(r"^\s*(Uploading\s+\S|Looking for upload port|Auto-detected:|Configuring upload protocol)")
# "Uploading <fichier>" ; PAS "Uploading stub flasher..." qu'esptool ecrit en se connectant pour erase-flash
_TELEVERSE = re.compile(r"^\s*Uploading\s+(?!stub\b)\S")
# erase_upload : libelle "Erasing..." de l'action $ERASECMD de la plateforme, puis esptool v5 "Erasing flash memory (this may
# take a while)..." et "Flash memory erased successfully in X seconds."
_EFFACEMENT = re.compile(r"^\s*(Erasing\.\.\.|Erasing flash\b)")
_EFFACE = re.compile(r"^\s*Flash memory erased successfully")
_RESULTAT = re.compile(r"\[(SUCCESS|FAILED)\]")
# Causes d'echec : gcc "error:", SCons "*** [cible] Error 1", esptool "A fatal error occurred: ...", edition des liens (undefined
# reference, multiple definition, region ... overflowed, will not fit, No such file). Ni la banniere [FAILED], ni le tableau
# recapitulatif des envs, ni les lignes Compiling/Archiving/Linking (un fichier peut s'appeler Error.cpp).
_ERREUR = re.compile(r"error:|fatal error|Error\b|undefined reference|multiple definition|overflowed by|will not fit|No such file")
_SANS_CAUSE = re.compile(r"^\s*(Compiling|Archiving|Linking|Retrieved)\s|\[(SUCCESS|FAILED)\]|^\S+\s+(SUCCESS|FAILED)\s+\d\d:\d\d")
# "RAM:   [===       ]  26.2% (used 85848 bytes from 327680 bytes)", idem "Flash:"
_RAM = re.compile(r"^RAM:\s*\[[^\]]*\]\s*[\d.]+%\s*\(used (\d+) bytes from (\d+) bytes\)", re.M)
_FLASH = re.compile(r"^Flash:\s*\[[^\]]*\]\s*[\d.]+%\s*\(used (\d+) bytes from (\d+) bytes\)", re.M)


def retire_ansi(texte):
    """Texte sans les codes de couleur / de curseur ANSI."""
    return _ANSI.sub("", texte)


def lit_memoire(texte):
    """{"flash": (utilise, total), "ram": (utilise, total)} en octets, lu dans la sortie d'une compilation REUSSIE.

    None si la sortie n'a pas de [SUCCESS], ou si l'une des deux lignes manque (envoi sans compilation, `nobuild`)."""
    texte = retire_ansi(texte)
    flash, ram = _FLASH.search(texte), _RAM.search(texte)
    if "[SUCCESS]" not in texte or not flash or not ram:
        return None
    return {"flash": (int(flash[1]), int(flash[2])), "ram": (int(ram[1]), int(ram[2]))}


class Suivi:
    """Etat d'un `pio run` en cours. `ligne()` renvoie un evenement {etape, pourcent, detail} quand l'etat change, sinon None.

    `reference_o` : nombre total d'objets de l'env (build complet) ; sans lui, la compilation n'a pas de pourcentage. Un
    objet repris du cache (`Retrieved ... .o' from cache`) compte comme un objet compile. L'envoi par cable ecrit plusieurs
    zones (bootloader, partitions, boot_app0, firmware), chacune de 0 a 100 % : le pourcentage est celui de la zone en
    cours. Avec esptool 5.2.0 (WLED) la zone n'a pas de nom et le detail de l'envoi est vide ; si la sortie nomme la zone
    ("Writing 'fichier' at 0x...", esptool 5.4), le detail porte ce nom. Jamais 100 % avant le [SUCCESS] (PLAFOND).

    Une ligne peut porter plusieurs mises a jour separees par des retours chariot (esptool en terminal « smart », selon TERM) :
    chaque morceau est lu, l'evenement rendu est le dernier.
    """

    def __init__(self, action, reference_o=None):
        if action not in ACTIONS:
            raise ValueError(f"action inconnue : {action!r}")
        self.action = action
        self.reference_o = reference_o if reference_o and reference_o > 0 else None
        self.nb_o = 0
        self.zone = ""
        self.resultat = None
        self.extrait_erreur = []
        self.efface = False               # erase_upload : effacement termine
        self.etape = ETAPE_PREBUILD
        self.pourcent = None
        self.detail = ""
        self._erreurs = deque(maxlen=10)

    def _evenement(self, etape, pourcent, detail):
        if pourcent is not None:
            pourcent = max(0, min(PLAFOND, int(pourcent)))
        if (etape, pourcent, detail) == (self.etape, self.pourcent, self.detail):
            return None
        self.etape, self.pourcent, self.detail = etape, pourcent, detail
        return {"etape": etape, "pourcent": pourcent, "detail": detail}

    def ligne(self, texte):
        """Evenement {etape, pourcent, detail} si la ligne change l'etat, sinon None (le dernier, si elle porte plusieurs morceaux)."""
        dernier = None
        for morceau in retire_ansi(texte).rstrip("\r\n").split("\r"):
            dernier = self._morceau(morceau) or dernier
        return dernier

    def _morceau(self, t):
        if _ERREUR.search(t) and not _SANS_CAUSE.search(t):
            self._erreurs.append(t.strip())
            self.extrait_erreur = list(self._erreurs)
        m = _RESULTAT.search(t)
        if m:
            self.resultat = "succes" if m.group(1) == "SUCCESS" else "echec"
            if self.resultat == "succes":
                self.pourcent, self.detail = 100, "terminé"     # seul cas ou 100 % est permis
                return {"etape": self.etape, "pourcent": 100, "detail": "terminé"}
            return self._evenement(self.etape, self.pourcent, "échec")
        if _REPRIS.match(t) or _COMPILE.match(t):
            self.nb_o += 1
            if self.reference_o:
                return self._evenement(ETAPE_COMPILATION, self.nb_o * 100 // self.reference_o,
                                       f"{self.nb_o}/{self.reference_o} fichiers")
            return self._evenement(ETAPE_COMPILATION, None, f"{self.nb_o} fichiers")
        if self.action == "erase_upload" and not self.efface:
            # Recherche du port et effacement : une seule etape, jusqu'a "Uploading <firmware>"
            if _EFFACE.match(t):
                self.efface = True
                return self._evenement(ETAPE_EFFACEMENT, None, "flash effacée")
            if _EFFACEMENT.match(t) or (_ENVOI.match(t) and not _TELEVERSE.match(t)):
                return self._evenement(ETAPE_EFFACEMENT, None, "")
        m = _ZONE.match(t)
        if m:
            self.zone = re.split(r"[\\/]", m.group(1))[-1]
            return self._evenement(ETAPE_ENVOI, None, self.zone)
        if _LIENS.match(t):
            return self._evenement(ETAPE_LIENS, None, "")
        m = _ESPTOOL.search(t)
        if m:
            return self._evenement(ETAPE_ENVOI, float(m.group(1)), self.zone)
        if _ENVOI.match(t):
            return self._evenement(ETAPE_ENVOI, None, self.zone)
        return None
