"""Banc de outils_wled.commun.mdns (requete et lecture mDNS du service _wled._tcp). Code de sortie 0 = vert.

Lancement depuis la racine du depot : python -m outils_wled.tests.test_mdns
Aucun reseau reel : les paquets sont construits ici (noms compresses par pointeur) et la lecture passe par un faux socket.
"""
import os
import shutil
import socket
import struct
import sys
import tempfile

DOSSIER_BANC = tempfile.mkdtemp(prefix="banc_mdns_")      # pose AVANT l'import : le vrai poste n'est jamais touche
os.environ["OUTILS_WLED_DOSSIER"] = DOSSIER_BANC

from outils_wled.commun import acces_web, mdns  # noqa: E402

ECHECS = []
TTL, IF_MULTICAST = socket.IP_MULTICAST_TTL, socket.IP_MULTICAST_IF


def verifie(obtenu, attendu, libelle):
    ok = obtenu == attendu
    print(("OK   " if ok else "KO   ") + libelle + ("" if ok else f"  (obtenu {obtenu!r}, attendu {attendu!r})"))
    if not ok:
        ECHECS.append(libelle)
    return ok


def paquet(reponses, additionnels):
    """Reponse mDNS. Enregistrement = (nom, type, parties) ; une partie est un nom (str, compresse par pointeur) ou des octets."""
    buf = bytearray(struct.pack(">HHHHHH", 0, 0x8400, 0, len(reponses), 0, len(additionnels)))
    vus = {}

    def nom(texte):
        etiquettes = texte.split(".")
        for i, e in enumerate(etiquettes):
            suite = ".".join(etiquettes[i:])
            if suite in vus:
                buf.extend(struct.pack(">H", 0xC000 | vus[suite]))
                return
            vus[suite] = len(buf)
            buf.extend(bytes([len(e)]) + e.encode())
        buf.append(0)

    for proprietaire, type_, parties in reponses + additionnels:
        nom(proprietaire)
        buf.extend(struct.pack(">HHIH", type_, 1, 120, 0))
        debut = len(buf)
        for p in parties:
            if isinstance(p, str):
                nom(p)
            else:
                buf.extend(p)
        struct.pack_into(">H", buf, debut - 2, len(buf) - debut)
    return bytes(buf)


def txt(*chaines):
    return b"".join(bytes([len(c)]) + c.encode() for c in chaines)


def ip4(ip):
    return socket.inet_aton(ip)


def paquet_wled(nom, ip, mac, port=80, service="_wled._tcp.local"):
    instance, hote = f"{nom}.{service}", f"{nom}.local"
    return paquet([(service, 12, [instance])],
                  [(instance, 33, [struct.pack(">HHH", 0, 0, port), hote]),
                   (instance, 16, [txt("ver=0.15.0", "mac=" + mac)]),
                   (hote, 1, [ip4(ip)])])


def paquet_http_seul():
    return paquet_wled("imprimante", "192.168.1.30", "aabbccddeeff", service="_http._tcp.local")


def paquet_chaine(sauts):
    """Un nom dont la lecture suit `sauts` pointeurs (chacun vers un octet anterieur), cache dans un enregistrement inconnu."""
    n = sauts - 1                                   # pointeurs de la chaine, plus celui du nom final
    debut = 12 + 3 + 10                             # offset de la chaine : proprietaire "x" (3 octets) + en-tete d'enregistrement
    chaine = struct.pack(">H", 0xC000 | 12) + b"".join(struct.pack(">H", 0xC000 | (debut + 2 * (k - 1))) for k in range(1, n))
    final = struct.pack(">H", 0xC000 | (debut + 2 * (n - 1)))
    en_tete = struct.pack(">HHIH", 99, 1, 0, len(chaine))
    return (struct.pack(">HHHHHH", 0, 0x8400, 0, 2, 0, 0) + b"\x01x\x00" + en_tete + chaine
            + final + struct.pack(">HHIH", 99, 1, 0, 0))


class FauxSocket:
    """Socket UDP factice : rend `lectures` dans l'ordre (octets = paquet, exception = levee), puis socket.timeout."""

    def __init__(self, lectures=(), echec=None):
        self.lectures = list(lectures)
        self.echec = echec                  # (adresse d'interface, "interface" ou "sendto") : OSError a cet endroit
        self.options, self.envois, self.delais, self.interface, self.ferme = [], [], [], None, False

    def setsockopt(self, niveau, nom, valeur):
        if nom == IF_MULTICAST:
            self.interface = socket.inet_ntoa(valeur)
            if self.echec == (self.interface, "interface"):
                raise OSError("interface disparue")
        self.options.append((nom, valeur))

    def bind(self, adresse):
        self.adresse = adresse

    def settimeout(self, delai):
        self.delais.append(delai)

    def sendto(self, donnees, adresse):
        if self.echec == (self.interface, "sendto"):
            raise OSError("adresse disparue")
        self.envois.append((donnees, adresse, self.interface))

    def recvfrom(self, taille):
        if not self.lectures:
            raise socket.timeout()
        suivant = self.lectures.pop(0)
        if isinstance(suivant, Exception):
            raise suivant
        return suivant, ("192.168.1.20", 5353)

    def close(self):
        self.ferme = True


def leve(f, *args):
    try:
        f(*args)
    except Exception as e:      # noqa: BLE001 : le banc compare le type
        return type(e)
    return None


def cherche(faux, ips, **kw):
    """mdns.cherche avec ips_reseau remplace et le faux socket ; rend les adresses."""
    origine = acces_web.ips_reseau
    acces_web.ips_reseau = lambda: ips
    try:
        return mdns.cherche(ouvre=lambda *a: faux, **kw)
    finally:
        acces_web.ips_reseau = origine


def main():
    verifie(mdns.requete()[-4:], b"\x00\x0c\x80\x01", "question PTR, reponse unicast")
    verifie(mdns.requete(), bytes(4) + b"\x00\x01" + bytes(6) + b"\x05_wled\x04_tcp\x05local\x00\x00\x0c\x80\x01",
            "requete complete : id 0, une question")

    wled = paquet_wled("wled-cuisine", "192.168.1.20", "0a0b0c0d0e0f")
    verifie(mdns.analyse(wled), [{"instance": "wled-cuisine._wled._tcp.local", "hote": "wled-cuisine.local",
                                  "ip": "192.168.1.20", "port": 80, "mac": "0a0b0c0d0e0f"}], "reponse WLED complete")
    verifie(mdns.analyse(paquet_wled("sortie", "192.168.1.21", "112233445566", port=8080))[0]["port"], 8080, "port du SRV")
    verifie(mdns.analyse(paquet_http_seul()), [], "autre service ignore")
    verifie(mdns.analyse(paquet([("_wled._tcp.local", 12, ["seul._wled._tcp.local"])], [])),
            [{"instance": "seul._wled._tcp.local", "hote": "", "ip": "", "port": 80, "mac": ""}],
            "PTR seul : valeurs par defaut")
    verifie(mdns.analyse(paquet([], [("x.local", 1, [ip4("192.168.1.9")])])), [], "A seul : aucune instance")
    verifie(mdns.analyse(wled, "_http._tcp.local"), [], "service demande different : rien")
    verifie([r["ip"] for r in mdns.analyse(paquet(
        [("_wled._tcp.local", 12, ["a._wled._tcp.local"]), ("_wled._tcp.local", 12, ["b._wled._tcp.local"])],
        [("b._wled._tcp.local", 33, [struct.pack(">HHH", 0, 0, 80), "b.local"]), ("b.local", 1, [ip4("192.168.1.22")])]))],
        ["", "192.168.1.22"], "plusieurs instances, ip propre a chacune")
    verifie([r["ip"] for r in mdns.analyse(paquet(
        [("_wled._tcp.local", 12, ["a._wled._tcp.local"])],
        [("A.LOCAL", 1, [ip4("192.168.1.23")]), ("a._wled._tcp.local", 33, [struct.pack(">HHH", 0, 0, 80), "a.local"])]))],
        ["192.168.1.23"], "A avant SRV, casse des noms ignoree")

    verifie({leve(mdns.analyse, wled[:n]) for n in range(len(wled))}, {ValueError}, "paquet tronque a toute longueur : ValueError")
    verifie(leve(mdns.analyse, struct.pack(">HHHHHH", 0, 0x8400, 0, 1, 0, 0) + b"\xc0\x0c" + bytes(10)), ValueError,
            "pointeur qui boucle sur lui-meme")
    verifie(leve(mdns.analyse, struct.pack(">HHHHHH", 0, 0x8400, 0, 1, 0, 0) + b"\xc0\x20" + bytes(30)), ValueError,
            "pointeur vers l'avant")
    verifie(leve(mdns.analyse, struct.pack(">HHHHHH", 0, 0x8400, 0, 1, 0, 0) + b"\x40ab" + bytes(30)), ValueError,
            "etiquette de type reserve")
    verifie(mdns.analyse(paquet_chaine(32)), [], "32 sauts de pointeur permis")
    verifie(leve(mdns.analyse, paquet_chaine(33)), ValueError, "33 sauts de pointeur : ValueError")

    # cherche : envoi par adresse, paquet tronque et doublon ignores, ordre d'arrivee
    faux = FauxSocket([wled, wled[:30], paquet_wled("sortie", "192.168.1.21", "112233445566"), wled, paquet_http_seul()])
    verifie(cherche(faux, ["192.168.1.10", "192.168.1.11"]), ["192.168.1.20", "192.168.1.21"],
            "adresses distinctes dans l'ordre d'arrivee, tronque et autre service ignores")
    verifie(faux.envois, [(mdns.requete(), ("224.0.0.251", 5353), "192.168.1.10"),
                          (mdns.requete(), ("224.0.0.251", 5353), "192.168.1.11")], "une requete par adresse reseau")
    verifie((TTL, 255) in faux.options, True, "TTL multicast a 255")
    verifie((faux.ferme, faux.lectures), (True, []), "socket ferme, toutes les lectures consommees")
    verifie(all(0 < d <= 2.0 for d in faux.delais) and bool(faux.delais), True, "delai de lecture borne par le delai total")

    faux = FauxSocket([wled])
    verifie(cherche(faux, [], delai=1.0), ["192.168.1.20"], "sans adresse reseau : lecture quand meme")
    verifie(([e[2] for e in faux.envois], any(o[0] == IF_MULTICAST for o in faux.options)), ([None], False),
            "sans adresse reseau : un envoi, interface par defaut")

    for ou in ("sendto", "interface"):
        faux = FauxSocket([wled], echec=("192.168.1.10", ou))
        verifie(cherche(faux, ["192.168.1.10", "192.168.1.11"]), ["192.168.1.20"], f"echec {ou} : lecture quand meme")
        verifie([e[2] for e in faux.envois], ["192.168.1.11"], f"echec {ou} : l'autre interface est servie")
        verifie(faux.ferme, True, f"echec {ou} : socket ferme")

    faux = FauxSocket([wled])
    verifie(cherche(faux, ["192.168.1.10"], delai=0), [], "delai nul : aucune lecture")
    verifie((len(faux.envois), len(faux.lectures), faux.ferme), (1, 1, True), "delai nul : envoi fait, socket ferme")

    faux = FauxSocket([ConnectionResetError(), wled])
    verifie(cherche(faux, ["192.168.1.10"]), ["192.168.1.20"], "erreur de lecture OSError passagere ignoree")

    shutil.rmtree(DOSSIER_BANC, ignore_errors=True)
    print()
    print("VERT" if not ECHECS else f"ROUGE : {len(ECHECS)} echec(s)")
    return 0 if not ECHECS else 1


if __name__ == "__main__":
    sys.exit(main())
