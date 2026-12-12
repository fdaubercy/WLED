"""Banc de outils_wled.outils.build.build_metadonnees (version et release lues dans un firmware.bin WLED).

Lancement depuis la racine du depot : python -m outils_wled.tests.test_build_metadonnees
Binaires fabriques par aide_firmware (structure wled_metadata_t de wled00/wled_metadata.h, 111 octets) ; les firmware.bin reellement
compiles dans .pio/build servent de preuve quand ils existent, sinon le cas est affiche « non verifie ».
Code de sortie 0 = vert.
"""
import sys
from pathlib import Path

from outils_wled.outils.build import build_metadonnees
from outils_wled.tests.aide_firmware import BOURRAGE, djb2, structure

RACINE = Path(__file__).resolve().parents[2]
ECHECS = []


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def verifie_firmware(env, release_attendue):
    chemin = RACINE / ".pio" / "build" / env / "firmware.bin"
    if not chemin.is_file():
        print(f"SAUT {chemin.relative_to(RACINE).as_posix()} absent : release {release_attendue!r} non verifie")
        return
    lu = build_metadonnees.lit(chemin.read_bytes())
    verifie(lu["release"] if lu else None, release_attendue, f"firmware reel {env} : release")
    verifie(bool(lu and lu["version"]), True, f"firmware reel {env} : version non vide")


def main():
    verifie(len(structure()), 111, "banc : la structure fabriquee fait 111 octets")
    verifie(djb2(b"ESP32"), 219052402, "banc : djb2 de ESP32 (valeur de reference)")

    # structure au milieu d'un binaire, hash litteral independant du code teste
    binaire = BOURRAGE + structure(release=b"ESP32", hash_=219052402) + BOURRAGE
    verifie(len(BOURRAGE), 300, "banc : bourrage de 300 octets")
    verifie(build_metadonnees.lit(binaire), {"version": "0.16.0", "release": "ESP32"}, "structure a l'offset 300 lue")

    # hash faux ignore, la seconde structure (juste) est rendue
    faux_puis_juste = (BOURRAGE + structure(version=b"9.9.9", release=b"ERREUR", hash_=1) + BOURRAGE
                       + structure(version=b"0.16.1", release=b"ESP32-S3_16MB_opi") + BOURRAGE)
    verifie(build_metadonnees.lit(faux_puis_juste), {"version": "0.16.1", "release": "ESP32-S3_16MB_opi"},
            "hash faux ignore, seconde structure juste trouvee")
    verifie(build_metadonnees.lit(BOURRAGE + structure(release=b"ERREUR", hash_=1) + BOURRAGE), None,
            "seule structure au hash faux : None")

    # absence, bords
    verifie(build_metadonnees.lit(BOURRAGE * 4), None, "binaire sans structure : None")
    verifie(build_metadonnees.lit(b""), None, "binaire vide : None")
    verifie(build_metadonnees.lit(b"ST"), None, "binaire plus court qu'une structure : None")
    verifie(build_metadonnees.lit(BOURRAGE + structure()[:110]), None, "structure tronquee d'un octet en fin : None")
    verifie(build_metadonnees.lit(BOURRAGE + structure()), {"version": "0.16.0", "release": "ESP32"},
            "structure exactement en fin de binaire lue")
    verifie(build_metadonnees.lit(structure() + BOURRAGE), {"version": "0.16.0", "release": "ESP32"}, "structure au tout debut lue")

    # champs de 48 octets (correctif amont 6040)
    nom48 = b"A" * 48
    verifie(djb2(nom48), 3899288629, "banc : djb2 de 48 fois A (valeur de reference)")
    verifie(build_metadonnees.lit(BOURRAGE + structure(version=b"V" * 48, release=nom48, hash_=3899288629)),
            {"version": "V" * 48, "release": "A" * 48},
            "release_name de 48 octets sans nul : hash sur 48 octets, chaines de 48 caracteres")
    verifie(build_metadonnees.lit(BOURRAGE + structure(release=b"ESP32\0junk", hash_=219052402)),
            {"version": "0.16.0", "release": "ESP32"}, "release_name : hash et chaine s'arretent au premier nul")

    # nom normalise
    verifie(build_metadonnees.release_normale("ESP32_V4"), "ESP32", "release_normale : suffixe _V4 retire")
    verifie(build_metadonnees.release_normale("ESP32-S3_16MB_opi"), "ESP32-S3_16MB_opi", "release_normale : sans suffixe, inchange")
    verifie(build_metadonnees.release_normale("ESP32_V4_V4"), "ESP32_V4", "release_normale : un seul suffixe retire")
    verifie(build_metadonnees.release_normale("V4"), "V4", "release_normale : V4 sans underscore inchange")

    # firmware.bin reellement compiles
    verifie_firmware("wled-s3-N16R8", "ESP32-S3_16MB_opi")
    verifie_firmware("wled-esp32-cuisine", "ESP32")
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(main())
