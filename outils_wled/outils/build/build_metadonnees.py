"""Metadonnees de release d'un firmware WLED (firmware.bin) : version et nom de release.

Lit la structure wled_metadata_t (wled00/wled_metadata.h) que le firmware embarque. Meme recherche que
findWledMetadata (wled00/wled_metadata.cpp) : la premiere occurrence de la magie dont le hash est juste.
Correctif amont 6040 (pas encore dans ce fork) : le hash de release_name s'arrete au premier octet nul ou apres
48 octets, jamais au-dela du champ. Utilise par le faux module et le televersement reseau de l'outil build.
"""
import struct

# magie, desc_version, wled_version[48], release_name[48], hash, safe_update_version[3] : 111 octets, petit-boutiste
_STRUCTURE = struct.Struct("<II48s48sI3s")
_MAGIE = struct.pack("<I", 0x57535453)


def _jusqu_au_nul(champ):
    return champ.split(b"\0", 1)[0]


def _djb2(octets):
    # shortcut: octets lus non signes ; un nom non ASCII hacherait autrement sur un char signe, les releases sont ASCII
    h = 5381
    for o in octets:
        h = (h * 33 + o) & 0xFFFFFFFF
    return h


def lit(donnees):
    """{"version", "release"} de la premiere structure au hash juste dans `donnees` (octets d'un firmware.bin), sinon None."""
    derniere = len(donnees) - _STRUCTURE.size
    debut = donnees.find(_MAGIE)
    while 0 <= debut <= derniere:
        _, _, version, release, hash_, _ = _STRUCTURE.unpack_from(donnees, debut)
        release = _jusqu_au_nul(release)
        if hash_ == _djb2(release):
            return {"version": _jusqu_au_nul(version).decode("utf-8", "replace"), "release": release.decode("utf-8", "replace")}
        debut = donnees.find(_MAGIE, debut + 1)
    return None


def release_normale(nom):
    """Nom sans son suffixe _V4 (builds IDF v4 et plus recents interchangeables), comme normalizeReleaseName."""
    return nom[:-3] if nom.endswith("_V4") else nom
