"""Decouverte mDNS des modules WLED (service _wled._tcp.local), ecrite a la main : stdlib seulement.

Requete « legacy unicast » (RFC 6762 §6.7) : socket UDP sur un port ephemere, question PTR avec le bit « reponse
unicast » ; les reponses reviennent directement a ce socket, sans lire le port 5353 (souvent tenu par Bonjour sous
Windows). Utilise par la detection de l'annuaire WLED.
"""
import socket
import struct
import time

from outils_wled.commun import acces_web

SERVICE = "_wled._tcp.local"
GROUPE = ("224.0.0.251", 5353)
MAX_SAUTS = 32                   # pointeurs de compression suivis au plus pour lire un nom
PTR, SRV, A, TXT = 12, 33, 1, 16


def requete(service=SERVICE):
    """Requete mDNS : id 0, une question PTR en classe IN avec reponse unicast demandee."""
    nom = b"".join(bytes([len(e)]) + e.encode() for e in service.split(".")) + b"\x00"
    return struct.pack(">HHHHHH", 0, 0, 1, 0, 0, 0) + nom + struct.pack(">HH", PTR, 0x8001)


def _nom(p, pos):
    """Nom DNS lu en `pos` : (texte, position suivante dans le flux). ValueError si le paquet est invalide."""
    etiquettes, suite, sauts = [], None, 0
    while True:
        n = p[pos]
        if n == 0:
            return ".".join(etiquettes), (pos + 1 if suite is None else suite)
        if n >= 0xC0:
            cible = ((n & 0x3F) << 8) | p[pos + 1]
            if sauts == MAX_SAUTS or cible >= pos:       # un pointeur ne vise qu'un octet anterieur
                raise ValueError("pointeur de nom invalide")
            sauts += 1
            if suite is None:
                suite = pos + 2
            pos = cible
        elif n > 0x3F or pos + 1 + n > len(p):
            raise ValueError("etiquette invalide")
        else:
            etiquettes.append(p[pos + 1:pos + 1 + n].decode("utf-8", "replace"))
            pos += 1 + n


def analyse(paquet, service=SERVICE):
    """Instances du service dans un paquet mDNS : [{"instance", "hote", "ip", "port", "mac"}].

    PTR (instance), SRV (cible et port), A (IPv4 de la cible), TXT (mac=) sont lus dans toutes les sections ;
    l'IP source du paquet n'est pas utilisee : sans A, "ip" reste vide. ValueError si le paquet est invalide.
    """
    ptr, srv, a, mac = [], {}, {}, {}
    try:
        _, _, questions, *comptes = struct.unpack_from(">HHHHHH", paquet, 0)
        pos = 12
        for _ in range(questions):
            pos = _nom(paquet, pos)[1] + 4
        for _ in range(sum(comptes)):
            proprietaire, pos = _nom(paquet, pos)
            type_, _, _, longueur = struct.unpack_from(">HHIH", paquet, pos)
            pos += 10
            fin = pos + longueur
            if fin > len(paquet):
                raise ValueError("enregistrement tronque")
            cle, donnees = proprietaire.lower(), paquet[pos:fin]
            if type_ == PTR:
                ptr.append((cle, _nom(paquet, pos)[0]))
            elif type_ == SRV:
                srv.setdefault(cle, (struct.unpack_from(">H", donnees, 4)[0], _nom(paquet, pos + 6)[0]))
            elif type_ == A and longueur == 4:
                a.setdefault(cle, socket.inet_ntoa(donnees))
            elif type_ == TXT:
                i = 0
                while i < longueur:
                    chaine = donnees[i + 1:i + 1 + donnees[i]]
                    i += 1 + donnees[i]
                    if chaine.lower().startswith(b"mac="):
                        mac.setdefault(cle, chaine[4:].decode("ascii", "replace"))
            pos = fin
    except (struct.error, IndexError) as e:
        raise ValueError("paquet mDNS tronque") from e
    resultat = []
    for proprietaire, instance in ptr:
        if proprietaire == service.lower():
            port, hote = srv.get(instance.lower(), (80, ""))
            resultat.append({"instance": instance, "hote": hote, "ip": a.get(hote.lower(), ""), "port": port,
                             "mac": mac.get(instance.lower(), "")})
    return resultat


def cherche(delai=2.0, service=SERVICE, ouvre=socket.socket):
    """Adresses IPv4 distinctes des modules qui repondent pendant `delai` secondes, dans l'ordre d'arrivee.

    La requete part une fois par adresse reseau de ce PC (ou une fois sur l'interface par defaut s'il n'y en a aucune) ;
    une interface en erreur n'empeche pas les autres. Un paquet invalide est ignore, la lecture continue.
    """
    adresses = []
    s = ouvre(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(("", 0))
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        for ip in acces_web.ips_reseau() or [None]:
            try:
                if ip:
                    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
                s.sendto(requete(service), GROUPE)
            except OSError:
                pass
        fin = time.monotonic() + delai
        while (reste := fin - time.monotonic()) > 0:
            s.settimeout(reste)
            try:
                donnees, _ = s.recvfrom(9000)
            except socket.timeout:
                break
            except OSError:           # ex. ConnectionResetError de Windows apres un ICMP : on relit jusqu'au delai
                continue
            try:
                trouves = analyse(donnees, service)
            except ValueError:
                continue
            for r in trouves:
                if r["ip"] and r["ip"] not in adresses:
                    adresses.append(r["ip"])
    finally:
        s.close()
    return adresses
