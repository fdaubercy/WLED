"""Aides des bancs : binaires firmware d'essai (structure WSTS) et corps multipart/form-data fabriques a la main.

Pas de test_ en tete du nom : test_tout ne lance pas ce fichier. Independant du code de production (ni build_metadonnees,
ni faux_module_routes), pour que les bancs ne se jugent pas avec ce qu'ils testent. Voir wled00/wled_metadata.h.
"""
import struct

BOURRAGE = b"\x00\xff" * 150                      # 300 octets, sans l'octet de magie (0x53)


def djb2(octets):
    h = 5381
    for o in octets:
        h = (h * 33 + o) & 0xFFFFFFFF
    return h


def structure(version=b"0.16.0", release=b"ESP32", hash_=None, desc_version=2):
    """wled_metadata_t : magie, desc_version, wled_version[48], release_name[48], hash, safe_update_version[3] (111 octets).

    Le hash par defaut est celui du firmware (djb2 jusqu'au premier octet nul, au plus 48 octets)."""
    champ = release.ljust(48, b"\0")
    if hash_ is None:
        hash_ = djb2(champ.split(b"\0", 1)[0])
    return struct.pack("<II48s48sI3s", 0x57535453, desc_version, version, champ, hash_, bytes((0, 15, 2)))


def binaire(release):
    """firmware.bin d'essai : bourrage, structure valide, bourrage (release None : aucune structure)."""
    if release is None:
        return BOURRAGE * 4
    return BOURRAGE + structure(release=release.encode()) + BOURRAGE


def corps_multipart(parties, frontiere="frontiereDEssai"):
    """Corps multipart/form-data de parties (nom, nom de fichier ou None, donnees) : (corps, type de contenu)."""
    corps = b""
    for nom, fichier, donnees in parties:
        nom_fichier = f'; filename="{fichier}"' if fichier is not None else ""
        corps += f'--{frontiere}\r\nContent-Disposition: form-data; name="{nom}"{nom_fichier}\r\n\r\n'.encode() + donnees + b"\r\n"
    return corps + f"--{frontiere}--\r\n".encode(), f"multipart/form-data; boundary={frontiere}"
