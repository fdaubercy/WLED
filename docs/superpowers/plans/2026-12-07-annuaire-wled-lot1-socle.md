# Annuaire WLED, lot 1 (socle, modules, détection) : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** un annuaire d'outils WLED sur le PC (port 7810), lancé par VS Code à l'ouverture du dossier, qui affiche en
tête les modules de `outils_wled/modules.json` fusionnés avec ceux détectés sur le réseau, et qui lance un premier
outil : un faux module WLED, qui servira à valider tous les lots suivants.

**Architecture :** portage du socle de l'annuaire du fork Tasmota (serveur `ThreadingHTTPServer`, registre, lanceur
Job Object, présence, page à tuiles, contrôle d'accès) dans un paquet Python `outils_wled`, sans les parties propres
à Tasmota (lieux, Berry, ports COM, ponts). Détection : requête mDNS écrite à la main, puis `/json/info` de chaque
adresse ; fusion avec la liste par adresse MAC.

**Tech Stack :** Python 3.11 du penv PlatformIO (`%USERPROFILE%\.platformio\penv\Scripts\python.exe`), stdlib
seulement ; HTML/CSS/JS sans dépendance ; Windows.

**Spec :** `docs/superpowers/specs/2026-12-07-annuaire-outils-wled-design.md` (sections 3, 6.1, 6.2, 6.3, 6.9, 6.10,
6.12). Lots 2 à 5 : un plan chacun, écrit à la fin du lot précédent.

**Source du portage :** `C:\Users\fdaub\Documents\Github\Tasmota\outils_docs\scripts_python\outils_pc\` (noté
`TAS/` ci-dessous). Lire chaque fichier source en entier avant de le porter.

## Global Constraints

- Python stdlib seulement, lancé avec le Python du penv ; aucun `pip install`.
- Paquet : `outils_wled/__init__.py` et un `__init__.py` dans chaque sous-dossier de code ; lancement par
  `python -m outils_wled.<dossier>.<module>` depuis la racine du dépôt ; imports absolus
  (`from outils_wled.commun import acces_web`) ; jamais de manipulation de `sys.path`.
- Ports : annuaire 7810, configurateur 7811, contrôle 7812, build 7813, faux module 7819.
- Données hors dépôt : `%LOCALAPPDATA%\outils_wled` ; variables `OUTILS_WLED_DOSSIER`, `OUTILS_WLED_JETON`,
  `OUTILS_WLED_LANCE_PAR`. Aucun nom `outils_tasmota` ni `OUTILS_TASMOTA_*` dans `outils_wled/`.
- Fichiers sous 500 lignes ; code, commentaires, pages et messages en français.
- Aucune écriture d'un fichier suivi (`modules.json`) sans diff montré dans la page et accord.
- Écoute (décision utilisateur du 2026-12-08, comme Tasmota) : 0.0.0.0 par défaut, tout client distant passe par jeton et cookie (`acces_web`) ; `--local` restreint à 127.0.0.1.
- Tests : `outils_wled/tests/test_*.py`, convention Tasmota (`verifie(obtenu, attendu, libelle)`, `ECHECS`,
  dernière ligne `VERT` ou `ROUGE : n echec(s)`, code de sortie 0 si vert). Lancement, depuis PowerShell à la racine :
  `& "$env:USERPROFILE\.platformio\penv\Scripts\python.exe" -m outils_wled.tests.<test>`.
- Chaque test qui touche au dossier de données pose `OUTILS_WLED_DOSSIER` sur un `tempfile.mkdtemp()` AVANT
  d'importer `acces_web`.
- Commits : `/commite` (graphify avant, `git add` fichier par fichier, message en français sans accents, pas de
  trailer). `.vscode/tasks.json` et `outils_wled/` sont propres au fork : jamais dans une PR vers wled/WLED.

## Review Focus

1. `modules.json` mal édité à la main (JSON invalide, champ manquant, deux fois le même nom) : la page de l'annuaire
   doit s'afficher quand même, avec le message d'erreur dans le bloc Modules et les modules détectés. (Tâche 6.)
2. Un appareil qui n'est pas un WLED répond sur une adresse détectée ou listée (page HTML, 404, port fermé, réponse
   lente) : le module est « hors ligne », la détection ne lève rien et ne dépasse pas son délai. (Tâche 4.)
3. `modules.json` modifié entre l'aperçu du diff et l'écriture (autre fenêtre, édition à la main) : refus 409, fichier
   intact, la page redemande un aperçu. (Tâche 6.)
4. Paquet mDNS tronqué, boucle de compression de noms, ou réponse d'un autre service : ignoré, les autres réponses
   restent lues. (Tâche 3.)
5. Annuaire Tasmota lancé en même temps : aucun fichier de `%LOCALAPPDATA%\outils_tasmota` lu ou écrit, jeton commun
   distinct. (Tâche 1.)

---

### Task 1 : paquet et contrôle d'accès commun

**Files :**
- Create : `outils_wled/__init__.py`, `outils_wled/commun/__init__.py`, `outils_wled/tests/__init__.py` (vides)
- Create : `outils_wled/commun/acces_web.py` (porté de `TAS/acces_web.py`)
- Create : `outils_wled/commun/acces_barre.py`, `acces_repli.py`, `acces_icone.py` (portés de `TAS/` homonymes)
- Test : `outils_wled/tests/test_acces_web.py` (porté de `TAS/test_acces_web.py`)

**Interfaces :**
- Produces : `acces_web.PORT_ANNUAIRE = 7810` (seule source du port, lue par `acces_barre` et `acces_repli` à la place
  de leurs `7600` en dur) ; `acces_web.ajoute_options(parser)`, `ips_reseau() -> list[str]`, `est_local(adresse) -> bool`,
  `dossier_donnees() -> Path`, `pid_vivant(pid) -> bool`, `dossier_presence() -> Path` ;
  `class Acces(port, local=False, nom="outil")` avec `annonce`, `efface_presence`, `publie_jeton_commun`, `habille`,
  `controle(h) -> bool`, `origine_autorisee(h) -> bool`, attributs `hote`, `jeton`, `cookie`, `partage`.
  Signatures et comportement identiques à Tasmota (rapport de relevé : client local sans jeton, `?jeton=` puis 303
  et cookie `HttpOnly; SameSite=Strict`, `hmac.compare_digest`, contrôle d'Origin).

- [ ] **Step 1 : porter le test.** Copier `TAS/test_acces_web.py`, retirer l'appel `suivi_sondes`, remplacer
  `OUTILS_TASMOTA_DOSSIER` par `OUTILS_WLED_DOSSIER` et les imports par `from outils_wled.commun import acces_web`.
  Ajouter une section `section_isolation_tasmota` :
  ```python
  verifie(acces_web.VAR_JETON, "OUTILS_WLED_JETON", "variable du jeton propre a WLED")
  del os.environ["OUTILS_WLED_DOSSIER"]; os.environ["LOCALAPPDATA"] = BASE
  verifie(acces_web.dossier_donnees(), Path(BASE) / "outils_wled", "dossier de donnees propre a WLED")
  verifie(acces_web.PORT_ANNUAIRE, 7810, "port de l'annuaire WLED")
  verifie("7600" in acces_barre.html("x", False) + acces_repli.service_worker("x"), False, "aucun port Tasmota")
  ```
  (`BASE` : un `mkdtemp()` ; restaurer `OUTILS_WLED_DOSSIER` après la section.)
- [ ] **Step 2 : lancer** `-m outils_wled.tests.test_acces_web` ; attendu : échec d'import (`outils_wled.commun.acces_web` absent).
- [ ] **Step 3 : porter les quatre modules.** Renommer `OUTILS_TASMOTA_*` en `OUTILS_WLED_*` et `outils_tasmota` en
  `outils_wled` ; `PORT_ANNUAIRE = 7810` dans `acces_web`, importé par `acces_barre` (JS L91/L93 Tasmota) et
  `acces_repli` (L22/L27) ; nom de la tâche VS Code cité par `acces_repli` : « Outil : annuaire WLED
  (http://127.0.0.1:7810) ». Imports internes en absolu. `acces_barre` lit le registre par import différé de
  `outils_wled.annuaire.annuaire_registre` (créé en tâche 2) : garder l'import différé et ne rien afficher s'il échoue.
- [ ] **Step 4 : relancer le test** ; attendu : dernière ligne `VERT`, code 0.
- [ ] **Step 5 : commit** `feat(outils): socle d'acces commun de l'annuaire WLED (porte de Tasmota)`.

### Task 2 : faux module WLED

**Files :**
- Create : `outils_wled/outils/__init__.py`, `outils_wled/outils/faux_module/__init__.py`
- Create : `outils_wled/outils/faux_module/faux_module.py`
- Test : `outils_wled/tests/test_faux_module.py`

**Interfaces :**
- Consumes : `acces_web.ajoute_options`, `Acces` (tâche 1).
- Produces : `fabrique_gestionnaire(etat: dict, acces) -> type` (classe `BaseHTTPRequestHandler`) et
  `principal(argv=None) -> int` ; options `--http` (défaut 7819), `--nom` (défaut « Faux WLED »), `--mac` (défaut
  `"0a0b0c0d0e0f"`), `--temps-reel` (drapeau), `--noeud` (répétable, valeur reprise telle quelle dans `ip`),
  plus `--local` et `--sans-navigateur` d'`ajoute_options`. `etat` = `{"nom", "mac", "temps_reel": bool, "noeuds": list[str]}`.
  Lots suivants : ajoutent `/json/cfg`, `/update`, `/upload`, le PIN et le refus de release (spec 6.12).

- [ ] **Step 1 : écrire le test** : démarrer le serveur sur le port 0 dans un thread (méthode du rapport : `Acces(0,
  True, "faux module WLED")`, `ThreadingHTTPServer(("127.0.0.1", 0), ...)`), puis vérifier :
  ```python
  info = get("/json/info")
  verifie((info["name"], info["mac"], info["ver"]), ("Faux WLED", "0a0b0c0d0e0f", "17.0.0-faux"), "info de base")
  verifie((info["live"], info["lm"]), (False, ""), "pas de temps reel par defaut")
  verifie(get("/json/nodes"), {"nodes": [{"name": "Faux WLED 2", "type": 32, "ip": "127.0.0.1:7820", "age": 0, "vid": 0}]}, "noeuds")
  verifie(entete("/json/info", "Access-Control-Allow-Origin"), "*", "CORS ouvert comme WLED")
  verifie(statut("/inconnu"), 404, "route inconnue")
  ```
  avec `etat["noeuds"] = ["127.0.0.1:7820"]`, et un second serveur `temps_reel=True` :
  `(live, lm) == (True, "DDP")`.
- [ ] **Step 2 : lancer** ; attendu : échec d'import.
- [ ] **Step 3 : implémenter.** Routes GET `/json/info` (champs `ver`, `name`, `mac`, `live`, `lm`, `lip` = `""`,
  `arch` = `"esp32"`, `leds` = `{"count": 30, "pwr": 0, "maxpwr": 0}`), `/json/nodes` (nom du nœud n : `nom + " " +
  str(n+2)`), `/json/state` (`{"on": true, "bri": 128, "seg": []}`) ; JSON en UTF-8 ; `acces.controle(self)` en tête
  de `do_GET` ; `acces.annonce(not args.sans_navigateur)` au démarrage pour la fiche de présence.
- [ ] **Step 4 : relancer** ; attendu : `VERT`.
- [ ] **Step 5 : commit** `feat(outils): faux module WLED pour les essais sans carte`.

### Task 3 : requête mDNS

**Files :**
- Create : `outils_wled/commun/mdns.py`
- Test : `outils_wled/tests/test_mdns.py`

**Interfaces :**
- Consumes : `acces_web.ips_reseau()` (tâche 1).
- Produces : `mdns.requete(service: str = "_wled._tcp.local") -> bytes` ; `mdns.analyse(paquet: bytes) -> list[dict]`
  (une entrée par instance PTR du service : `{"instance", "hote", "ip", "port", "mac"}`, `""` / 80 par défaut) ;
  `mdns.cherche(delai: float = 2.0, service: str = "_wled._tcp.local", ouvre=socket.socket) -> list[str]` (adresses
  IPv4 distinctes, dans l'ordre d'arrivée).

Format : requête DNS id 0, un question PTR (type 12), classe `0x8001` (IN + réponse unicast demandée). `cherche`
ouvre un socket UDP sur un port éphémère (requête « legacy unicast », RFC 6762 §6.7 : la réponse revient en unicast,
pas besoin du port 5353 souvent tenu par Bonjour sous Windows), règle `IP_MULTICAST_TTL` à 255, envoie vers
`224.0.0.251:5353` une fois par adresse de `ips_reseau()` (`IP_MULTICAST_IF`), lit jusqu'à `delai`, analyse chaque
paquet ; un paquet qui lève ValueError est ignoré. `analyse` lit réponses et enregistrements additionnels : PTR
(12) → instance, SRV (33) → cible et port, A (1) → IPv4 de la cible, TXT (16) → `mac=` ; IP du paquet absente du
A : laissée vide (la tâche 4 n'utilise que `ip`).

Décompression des noms : algorithme non déterminé par les tests, à écrire ainsi : lire les étiquettes ; un octet
`>= 0xC0` est un pointeur 14 bits vers un décalage antérieur ; au plus 32 sauts, sinon ValueError ; toute lecture
hors du paquet lève ValueError.

- [ ] **Step 1 : écrire le test** avec un constructeur de paquets dans le test (`paquet(reponses, additionnels)`,
  noms compressés par pointeur) :
  ```python
  verifie(mdns.requete()[-4:], b"\x00\x0c\x80\x01", "question PTR, reponse unicast")
  r = mdns.analyse(paquet_wled("wled-cuisine", "192.168.1.20", "0a0b0c0d0e0f"))
  verifie(r, [{"instance": "wled-cuisine._wled._tcp.local", "hote": "wled-cuisine.local", "ip": "192.168.1.20",
               "port": 80, "mac": "0a0b0c0d0e0f"}], "reponse WLED complete")
  verifie(mdns.analyse(paquet_http_seul()), [], "autre service ignore")
  ```
  et : paquet tronqué → ValueError ; pointeur qui boucle sur lui-même → ValueError ; `cherche` avec un faux socket
  (`ouvre=`) qui rend un paquet valide, un paquet tronqué puis `socket.timeout` → `["192.168.1.20"]`, et (avec
  `acces_web.ips_reseau` remplacé par une liste de deux adresses) une requête
  envoyée par adresse de `ips_reseau()`.
- [ ] **Step 2 : lancer** ; attendu : échec d'import.
- [ ] **Step 3 : implémenter** `mdns.py` (`struct`, `socket`, `time.monotonic` pour le délai).
- [ ] **Step 4 : relancer** ; attendu : `VERT`.
- [ ] **Step 5 : essai réel facultatif** : `-c "from outils_wled.commun import mdns; print(mdns.cherche())"` ;
  attendu : `[]` sans erreur tant qu'aucun WLED n'est branché.
- [ ] **Step 6 : commit** `feat(outils): detection mDNS des modules WLED sans dependance`.

### Task 4 : client WLED, liste des modules et fusion

**Files :**
- Create : `outils_wled/commun/client_wled.py`, `outils_wled/commun/modules.py`, `outils_wled/commun/detection.py`
- Create : `outils_wled/modules.json`
- Test : `outils_wled/tests/test_modules.py`, `outils_wled/tests/test_detection.py`

**Interfaces :**
- Consumes : faux module (tâche 2) pour les tests, `mdns.cherche` (tâche 3).
- Produces :
  - `client_wled.info(hote: str, delai: float = 1.5) -> dict | None` : GET `http://<hote>/json/info` (`hote` peut
    porter `:port`) ; `None` sur erreur réseau, délai dépassé, statut ≠ 200, corps non JSON ou sans `mac`.
  - `client_wled.noeuds(hote: str, delai: float = 1.5) -> list[str]` : les `ip` de `/json/nodes`, `[]` sur erreur.
  - `modules.CHAMPS = ("nom", "env", "mdns", "ip", "mac", "projet")` ; `modules.chemin_defaut() -> Path`
    (`outils_wled/modules.json` à côté du paquet) ; `lit(chemin) -> list[dict]` (ValueError avec message lisible) ;
    `empreinte(chemin) -> str` (sha256 hex des octets, `""` si absent) ; `ajoute(liste, nouveau) -> list[dict]`
    (nouvelle liste, ValueError) ; `texte(liste) -> str` (`json.dumps(indent=2, ensure_ascii=False) + "\n"`) ;
    `diff(avant: str, apres: str) -> str` (`difflib.unified_diff`, noms `a/modules.json`, `b/modules.json`) ;
    `ecrit(chemin, liste, empreinte_attendue) -> None` (ValueError « modifié entre-temps » si l'empreinte a changé ;
    écriture dans un `.tmp` puis `os.replace`).
  - `detection.fusionne(liste: list[dict], vus: list[dict]) -> list[dict]` ; `detection.detecte(liste, delai=2.0,
    cherche=mdns.cherche, info=client_wled.info, noeuds=client_wled.noeuds) -> list[dict]`.
    Un « vu » = la réponse de `info()` plus `"hote"` (adresse interrogée). Une entrée fusionnée = `{"nom", "env",
    "projet", "mac", "hote", "ip_liste", "en_ligne": bool, "ver", "nom_module", "temps_reel": str, "connu": bool,
    "ip_changee": bool}`, `temps_reel` = `lm` si `live` vrai, sinon `""`.

Règles de validation de `lit` / `ajoute` : la racine est une liste ; chaque entrée a exactement `CHAMPS`, tous des
chaînes ; `nom` non vide et unique ; `mac` vide ou 12 chiffres hexadécimaux minuscules, unique s'il n'est pas vide ;
`ip` vide ou IPv4 (`ipaddress.IPv4Address`) ; `env` et `projet` vides ou `[A-Za-z0-9_-]+`.

Règles de fusion : un module de la liste est apparié à un vu par `mac` (si `mac` non vide), sinon par `ip` (si non
vide) ; apparié : `en_ligne` vrai, `ip_changee` vrai si `ip` non vide et différente de l'hôte vu ; non apparié :
`en_ligne` faux. Un vu sans module apparié donne une entrée `connu` faux, `nom` = `nom_module`. Ordre : la liste dans
son ordre, puis les inconnus par nom.

`detecte` : hôtes = adresses rendues par `cherche(delai)` ∪ `ip` non vides de la liste ; `info` sur chacun en
parallèle (`ThreadPoolExecutor`, 8 au plus) ; si `cherche` n'a rien rendu, ajouter une fois les `noeuds()` des
modules joignables et les interroger ; puis `fusionne`. Durée totale bornée par `delai` + 2 délais d'`info`.

- [ ] **Step 1 : écrire `test_modules.py`** : liste valide (les 3 modules de `modules.json`) relue à l'identique ;
  ValueError pour JSON invalide, champ manquant, nom en double, `mac` `"AA:BB"` ; `ajoute` d'un module de `mac`
  existante → ValueError ; `diff` contient `+    "nom": "Faux WLED"` ; `ecrit` avec une empreinte périmée → ValueError
  et fichier intact ; `ecrit` correct → `lit` rend la nouvelle liste.
- [ ] **Step 2 : écrire `test_detection.py`** :
  ```python
  liste = [m("Cuisine", mac="0a0b0c0d0e0f", ip="192.168.1.20"), m("Ambilight TV")]
  vus = [vu("0a0b0c0d0e0f", "192.168.1.21"), vu("aabbccddeeff", "192.168.1.30", nom="WLED-Salon", live=True, lm="DDP")]
  r = detection.fusionne(liste, vus)
  verifie([(e["nom"], e["en_ligne"], e["connu"]) for e in r],
          [("Cuisine", True, True), ("Ambilight TV", False, True), ("WLED-Salon", True, False)], "fusion par MAC")
  verifie((r[0]["ip_changee"], r[2]["temps_reel"]), (True, "DDP"), "IP changee et temps reel")
  ```
  plus : `client_wled.info` contre le faux module → `mac` ; contre un serveur local qui rend du HTML → `None` ; contre
  un port fermé → `None` en moins de 2 s ; `detecte` avec `cherche=lambda d: []` et le faux module en `--noeud` vers
  un second faux module → les deux trouvés par repli `/json/nodes`.
- [ ] **Step 3 : lancer les deux tests** ; attendu : échec d'import.
- [ ] **Step 4 : implémenter** les trois modules (`urllib.request` avec `timeout`, `json`, `ipaddress`, `difflib`,
  `hashlib`) et `modules.json` avec les trois modules de la spec (« LEDs de Cuisine » / `wled-slwf03` /
  `leds-cuisine`, « Ambilight TV » / `wled-waveshare-s3-rs485` / `ambilight-tv`, « Ambilight Meuble TV » /
  `wled-s3-N16R8` / `ambilight-meuble-tv`), `mdns`, `ip` et `mac` vides.
- [ ] **Step 5 : relancer** ; attendu : `VERT` pour les deux.
- [ ] **Step 6 : commit** `feat(outils): liste des modules WLED et fusion avec la detection`.

### Task 5 : registre, présence et lanceur

**Files :**
- Create : `outils_wled/annuaire/__init__.py`
- Create : `outils_wled/annuaire/annuaire_registre.py`, `annuaire_presence.py`, `annuaire_lanceur.py` (portés de `TAS/`)
- Test : `outils_wled/tests/test_annuaire_registre.py`, `outils_wled/tests/test_annuaire_lanceur.py`

**Interfaces :**
- Consumes : `acces_web` (tâche 1), `faux_module` (tâche 2).
- Produces :
  - `Parametre(cle, libelle, option, defaut, genre)` avec `genre` ∈ `{"port_http", "drapeau"}` seulement (com,
    com_ou_pont, debit retirés : aucun outil de ce lot ne prend de port série).
  - `Outil(id, nom_acces, nom, groupe, interet, aide, module, parametres, cle_port_page, journaux, dans_job=True,
    route_occupe="", arret_refuse="")` : le champ `script` de Tasmota devient `module` (nom pointé), `lieu` est
    retiré ; `port_page(valeurs) -> int` inchangé.
  - `GROUPES = ["Préparer", "Déployer", "Essais"]` ; `CONSOLE = "%LOCALAPPDATA%\\outils_wled\\consoles\\{}.log"` ;
    `OUTILS = [faux_module]` : id `faux_module`, `nom_acces` « faux module WLED », groupe « Essais », module
    `outils_wled.outils.faux_module.faux_module`, paramètres `_port("http", 7819)` et
    `Parametre("temps_reel", "Simuler un flux Hyperion", "--temps-reel", "off", "drapeau")`.
  - `par_id(id) -> Outil`, `valide(outil, valeurs) -> list[str]` (signature réduite : plus de `ports_detectes` ni
    `ponts`), `en_json() -> dict` (sans clé `lieux`).
  - `Lanceur(racine, python=sys.executable)` : `lance(outil, args, valeurs=None) -> int` construit
    `[python, "-u", "-m", outil.module, *args, "--sans-navigateur"]`, `cwd=racine`, environnement `PYTHONUTF8=1`,
    `OUTILS_WLED_LANCE_PAR=annuaire`, `OUTILS_WLED_JETON=<jeton>` ; reste de l'API inchangé.
  - `annuaire_presence` : `pid_vivant` importé d'`acces_web` (doublon supprimé), `_com_tenu` retiré.

- [ ] **Step 1 : porter les tests.** De `TAS/test_annuaire.py`, garder les sections registre (ids, groupes non vides,
  au plus 6 tuiles par groupe, `valide()` : port hors 1024-65535 → ValueError, drapeau `"on"` → option seule, clé
  inconnue → ValueError), la vérification que chaque `module` s'importe (`importlib.util.find_spec`), contient
  `Acces(` et déclare chaque option dans un `add_argument`. De `TAS/test_annuaire_lanceur.py`, garder
  `lance_et_console`, `arrete_arbre` et `derniers`, en lançant le vrai faux module sur un port libre. Ajouter :
  `verifie(lanceur.commande(outil, [])[2:4], ["-m", "outils_wled.outils.faux_module.faux_module"], "lancement en module")`
  (extraire la construction de la commande dans `Lanceur.commande(outil, args) -> list[str]`).
- [ ] **Step 2 : lancer** ; attendu : échec d'import.
- [ ] **Step 3 : porter les trois modules** en retirant ce que liste le rapport de relevé (lieux L44, L378-381,
  L448-499 du registre ; `LIGNE_LIEE`, texte « synchro » du lanceur ; `_com_tenu` de la présence).
- [ ] **Step 4 : relancer** ; attendu : `VERT` pour les deux.
- [ ] **Step 5 : commit** `feat(outils): registre, presence et lanceur de l'annuaire WLED`.

### Task 6 : serveur de l'annuaire et routes des modules

**Files :**
- Create : `outils_wled/annuaire/annuaire_outils.py` (porté de `TAS/annuaire_outils.py`)
- Test : `outils_wled/tests/test_annuaire_serveur.py` (sections serveur de `TAS/test_annuaire.py` et
  `TAS/test_annuaire_securite.py`)

**Interfaces :**
- Consumes : tâches 1 à 5.
- Produces : `Serveur`, `fabrique_gestionnaire(lanceur, acces, git=None, detecte=detection.detecte,
  fichier_modules=None) -> type`, `annuaire_deja_actif(port) -> bool`, `principal() -> int` ; `PORT_DEFAUT =
  acces_web.PORT_ANNUAIRE` ; `NOM_ACCES = "Annuaire WLED"`. Routes gardées : `/`, `/registre`, `/etat`, `/console`,
  `POST /lance`, `POST /arrete` ; retirées : `/ports` et `liste_ports`. Routes ajoutées :
  - `GET /modules` → `{"modules": list, "empreinte": str, "erreur": str}` ; détection relancée si le dernier
    résultat a plus de 10 s, sous verrou (un seul `detecte` à la fois) ; `modules.json` illisible → `erreur` = le
    message de `lit`, détection faite avec une liste vide, statut 200.
  - `POST /modules/apercu` `{"ajout": {CHAMPS}}` → `{"diff": str, "empreinte": str}` ; 400 + `{"erreur"}` si
    `ajoute` refuse.
  - `POST /modules/ecrit` `{"ajout": {...}, "empreinte": str}` → `{"ok": true}` ; 409 si l'empreinte ne correspond
    plus ; 400 si invalide.
  Les deux POST : en-tête `X-Annuaire: 1`, `origine_autorisee`, corps ≤ 64 Ko, comme `/lance`.
  `MSG_SYNCHRO` et `MSG_OCCUPE` : textes WLED, sans les ids Tasmota (`build`, `ftp_cartes`).

- [ ] **Step 1 : porter et écrire le test** (méthode du rapport : faux `lancer.lance`/`arrete`, `Acces(0, True,
  "Annuaire WLED")`, serveur sur le port 0, Host forcé), avec `detecte=lambda liste, delai=2.0: [...]` factice et
  `fichier_modules` dans un dossier temporaire :
  - `/modules` avec un `modules.json` valide → 3 modules, `erreur` vide ;
  - `/modules` avec `{` dans le fichier → statut 200, `erreur` non vide, modules détectés présents ;
  - `apercu` puis `ecrit` → fichier contenant le nouveau module ;
  - `apercu`, modification du fichier, `ecrit` → 409 et fichier inchangé ;
  - `POST /modules/ecrit` sans `X-Annuaire` → 403 ; avec `Origin: http://evil.example` → 403 ;
  - deux `GET /modules` rapprochés → `detecte` appelé une fois (compteur dans le faux).
  Garder les cas de sécurité portés (Host étranger → 403, client distant sans jeton → 403).
- [ ] **Step 2 : lancer** ; attendu : échec d'import.
- [ ] **Step 3 : porter `annuaire_outils.py`** et ajouter les trois routes.
- [ ] **Step 4 : relancer** ; attendu : `VERT`.
- [ ] **Step 5 : commit** `feat(outils): serveur de l'annuaire WLED et routes des modules`.

### Task 7 : page de l'annuaire et bloc Modules

**Files :**
- Create : `outils_wled/annuaire/annuaire_page.py` (porté de `TAS/annuaire_page.py`)
- Create : `outils_wled/annuaire/annuaire_page_modules.py` (CSS, HTML, JS du bloc, branchés aux points d'accroche où
  Tasmota branchait `annuaire_page_lieux`)
- Test : `outils_wled/tests/test_annuaire_page.py`

**Interfaces :**
- Consumes : routes de la tâche 6.
- Produces : `annuaire_page.PAGE: str` ; `annuaire_page_modules.CSS`, `HTML`, `JS` (chaînes).

Rendu attendu : maquette `outils_docs/annuaire_wled/apercu-annuaire.png`. Bloc « Modules » au-dessus des tuiles,
une ligne par module : nom, env, hôte, version, pastille en ligne / hors ligne, « Hyperion actif » (ou le mode
`temps_reel`) quand il n'est pas vide, mention « IP changée » ; un module inconnu porte le bouton « Ajouter à la
liste », qui ouvre une fenêtre avec nom et env modifiables, appelle `/modules/apercu`, montre le diff dans un
`<pre>`, puis « Écrire » appelle `/modules/ecrit` (409 : message « modules.json a changé, aperçu relancé » et nouvel
aperçu). `erreur` non vide : bandeau d'erreur dans le bloc. Rafraîchissement toutes les 30 s. Retirer de la page
Tasmota : rangée des lieux, `A_PART`, champs COM / pont / débit de la fenêtre de lancement ; titre « Annuaire
WLED » ; texte d'aide réécrit pour WLED (modules, faux module, ports 7810-7819).

- [ ] **Step 1 : écrire le test** : `PAGE` contient `id="modules"`, `/modules/apercu`, `/modules/ecrit`,
  `X-Annuaire`, aucune occurrence de `lieu`, `pont`, `Tasmota` ; les deux fichiers font moins de 500 lignes.
- [ ] **Step 2 : lancer** ; attendu : échec d'import.
- [ ] **Step 3 : porter la page et écrire le bloc.**
- [ ] **Step 4 : relancer** ; attendu : `VERT`.
- [ ] **Step 5 : vérifier à l'œil** : lancer l'annuaire et le faux module, faire une capture headless
  (`Start-Process chrome --headless --screenshot=...` avec `WaitForExit` borné, comme pour les maquettes) ; attendu :
  le faux module apparaît en « inconnu » avec « Ajouter à la liste », les trois modules de la liste « hors ligne ».
  Comparer à `apercu-annuaire.png`.
- [ ] **Step 6 : commit** `feat(outils): page de l'annuaire WLED avec le bloc Modules`.

### Task 8 : lancement par VS Code et finitions

**Files :**
- Modify : `.vscode/tasks.json` (ajouter une tâche à la fin de `tasks`)
- Modify : `.gitignore`
- Modify : `outils_docs/environnement/VIGILANCES_BUILD.md` (une section « Annuaire des outils »)
- Test : `outils_wled/tests/test_tout.py` (lance chaque `test_*.py` du dossier en sous-processus, `VERT` si tous à 0)

- [ ] **Step 1 : ajouter la tâche VS Code**, sur le modèle de la tâche Tasmota :
  ```json
  {
      "label": "Outil : annuaire WLED (http://127.0.0.1:7810)",
      "type": "process",
      "command": "${env:USERPROFILE}\\.platformio\\penv\\Scripts\\python.exe",
      "args": ["-u", "-m", "outils_wled.annuaire.annuaire_outils"],
      "options": { "cwd": "${workspaceFolder}" },
      "isBackground": true,
      "runOptions": { "runOn": "folderOpen" },
      "presentation": { "reveal": "never", "panel": "dedicated" },
      "problemMatcher": []
  }
  ```
- [ ] **Step 2 : `.gitignore`** : ajouter `/outils_wled/sauvegardes/`, `/outils_wled/fx_wasm/dist/`, `cfg.json`,
  `wsec.json`, `__pycache__/` (si absent), chacun avec une ligne de commentaire « fork fdaubercy ».
- [ ] **Step 3 : écrire `test_tout.py`** et le lancer ; attendu : chaque test `VERT`, dernière ligne `VERT`.
- [ ] **Step 4 : recette manuelle** : fermer et rouvrir le dossier dans VS Code ; attendu : la page
  `http://127.0.0.1:7810` s'ouvre seule (première fois : « Tasks: Manage Automatic Tasks » > Allow) ; une seconde
  fenêtre VS Code n'ouvre que la page ; l'annuaire Tasmota (7600) tourne en même temps sans conflit.
- [ ] **Step 5 : section VIGILANCES_BUILD.md** : commande de lancement à la main, ports, dossier de données, autorisation
  des tâches automatiques, tests par `test_tout`.
- [ ] **Step 6 : commit** `feat(outils): lancement de l'annuaire WLED a l'ouverture du dossier`.
