# Annuaire WLED, lot 2 (compilation, téléversement, sauvegardes) : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** un outil « Build et téléversement » (port 7813), lancé depuis l'annuaire, qui compile les envs du fork,
les téléverse par câble ou par le réseau après une sauvegarde de `cfg.json` et `presets.json`, vérifie le
redémarrage du module, et offre un onglet pour lister, comparer et restaurer les sauvegardes ; le tout validé contre
le faux module, sans carte. Le lot commence par les corrections reportées du lot 1.

**Architecture :** portage allégé de l'outil de build du fork Tasmota (série d'actions par env, `pio` en processus
fils, flux SSE vers la page, sauvegardes), avec un transport réseau réécrit pour WLED (`POST /update` multipart,
PIN global du module, réponses HTML dont seul le statut compte). Tout ce qui touche le réseau, `pio` ou la machine
est injectable, ce qui rend les bancs possibles avec un faux `pio` et le faux module étendu.

**Tech Stack :** Python 3.11 du penv PlatformIO, stdlib seulement (pyserial du penv en option, repli sans) ;
HTML/CSS/JS sans dépendance ; Windows.

**Spec :** `docs/superpowers/specs/2026-12-07-annuaire-outils-wled-design.md` (sections 3, 6.1, 6.7, 6.9, 6.10,
6.12). La tâche 12 corrige trois points de la spec que le relevé du firmware a démentis (voir « Écarts tranchés »).

**Source du portage (`TAS/`) :** `C:\Users\fdaub\Documents\Github\Tasmota\outils_docs\scripts_python\outils_pc\`,
fichiers `build_web.py`, `build_serie.py`, `build_progression.py`, `build_envs.py`, `build_sauvegarde.py`,
`build_faux_pio.py`, `build_ota_carte_simulee.py`, `build_page.py`, `build_page_sauvegarde.py`. Lire chaque fichier
porté en entier. Ce qui touche Berry, persist, safeboot, `/u2`, `/ufsu`, lieux, drvset, MQTT, réparations, partitions,
FTP, `buildfs`, `uploadfs` n'est pas repris.

**Firmware WLED de référence :** `wled00/wled_server.cpp:206-236` (`/upload`), `:438-475` (`POST /json`, `pin`),
`:501-568` (`/update`), `:243-286` (`/edit?func=list`), `wled00/ota_update.cpp:224-419`, `wled00/wled_metadata.cpp`
et `.h` (structure `WSTS`), `wled00/json.cpp:709-712, 890` (`ver`, `release`, `uptime`), `wled00/util.cpp:517-523`
(PIN), `wled00/file.cpp:479-501` (lecture des fichiers).

## Global Constraints

- Toutes les contraintes globales du lot 1 restent en vigueur
  (`docs/superpowers/plans/2026-12-07-annuaire-wled-lot1-socle.md`, section « Global Constraints ») : stdlib, paquet
  lancé par `-m`, ports 7810 à 7813 et 7819, données dans `%LOCALAPPDATA%\outils_wled`, fichiers sous 500 lignes,
  français, convention de tests, `OUTILS_WLED_DOSSIER` posé avant l'import d'`acces_web`, écoute 0.0.0.0 avec jeton et
  cookie, `--local`.
- Outil build : module `outils_wled.outils.build.build_web`, port 7813, `dans_job=False`, `route_occupe="/execution"`,
  en-tête anti-CSRF des POST `X-Build: 1`, données de l'outil dans `dossier_donnees() / "build"`.
- `pio` : `%USERPROFILE%\.platformio\penv\Scripts\pio.exe`, remplaçable par la variable `OUTILS_WLED_PIO` (bancs ; un
  `.py` part avec `[sys.executable, "-S", "-u", chemin]`) ; `cwd` = racine du dépôt ; environnement du fils =
  `os.environ` plus `PYTHONIOENCODING=utf-8`, `PYTHONUTF8=1`, `PYTHONUNBUFFERED=1`, `PLATFORMIO_FORCE_ANSI=true`,
  moins `MSYSTEM`, `PLATFORMIO_UPLOAD_PORT`, `PLATFORMIO_EXTRA_SCRIPTS`. Le port COM passe par `--upload-port`,
  jamais par une variable. Cibles permises : aucune (compiler), `upload`, `erase_upload`, `nobuild upload` ; jamais
  `buildfs` ni `uploadfs` (le `data_dir` de WLED est `wled00/data`, les sources de l'interface).
- Réseau : `firmware.bin` seulement (pas de `.gz` sur ESP32) ; le **statut HTTP** décide du résultat, jamais le texte
  (WLED répond par des pages HTML).
- PIN du module : jamais écrit dans un fichier, un journal, un événement ni `derniers.json` ; il vit dans la page et
  voyage dans le corps des POST de l'outil.
- Sauvegardes : `outils_wled/sauvegardes/<env>/<AAAAMMJJ-HHMMSS>_<origine>_cfg.json` et `..._presets.json` (dossier
  déjà ignoré par git) ; origines `manuelle`, `avant-flash`, `avant-restauration`.
- Aucune écriture d'un fichier suivi dans ce lot (le port COM choisi est gardé dans `derniers.json` de l'outil,
  `platformio_wled_cenv.ini` n'est jamais réécrit).
- Décisions de l'utilisateur du 2026-12-09 : l'arrêt immédiat coupe aussi un envoi réseau en cours ; seuls les
  `pio` qui compilent un env de ce dépôt bloquent l'outil (un build Tasmota en parallèle est permis) ; ports COM
  proposés par pyserial, choix mémorisé par l'outil.

## Écarts tranchés (spec contre firmware)

1. Vérification après flash : `ver` vient de `package.json` et ne change pas d'un build à l'autre ; la preuve est un
   module vu muet puis revenu avec un `uptime` plus petit qu'avant l'envoi, et un `release` égal à celui du binaire.
2. PIN : seuls `POST /json[/cfg]`, `POST /upload`, `/edit` et `POST /update` sont protégés ; `GET /cfg.json`,
   `GET /presets.json` et `GET /json/cfg` ne le sont pas (la sauvegarde n'a donc pas besoin du PIN).
3. Sauvegardes rangées par env (unique par module dans `modules.json`), pas par nom de module (espaces, majuscules).

## Review Focus

1. Module injoignable au moment de la sauvegarde « avant-flash » : par câble, la sauvegarde est sautée avec un
   avertissement et le flash continue ; par le réseau, l'env échoue avant tout envoi. (Tâche 9.)
2. PIN absent ou faux : l'env échoue avec « PIN requis ou refusé », sans envoyer le firmware entier, et le PIN
   n'apparaît dans aucun journal ni événement. (Tâches 4, 8, 9.)
3. Firmware d'une autre release que le module : refus annoncé avant l'envoi (métadonnées du binaire), proposition de
   forcer ; avec « forcer », `skipValidation=1` part avant la partie fichier. (Tâches 2, 8.)
4. Module qui ne revient pas après l'envoi, ou revient sans avoir redémarré : échec « n'a pas répondu » ou
   « pas redémarré » au lieu d'un faux succès. (Tâche 8.)
5. Fermeture de l'annuaire ou demande d'arrêt de l'outil pendant un flash : l'annuaire refuse (409) tant que
   `/execution` dit `en_cours`. (Tâche 10.)

---

### Task 1 : reports du lot 1

**Files :**
- Create : `outils_wled/commun/serveur.py`, `outils_wled/tests/test_serveur_commun.py`
- Modify : `outils_wled/annuaire/annuaire_outils.py`, `outils_wled/outils/faux_module/faux_module.py`,
  `outils_wled/commun/detection.py`, `outils_wled/annuaire/annuaire_presence.py`, `outils_wled/tests/test_tout.py`,
  `outils_wled/tests/test_detection.py`, `outils_wled/tests/test_annuaire_robustesse.py`,
  `outils_wled/tests/test_annuaire_serveur.py` (découpé : sections déplacées dans un nouveau
  `outils_wled/tests/test_annuaire_routes.py`, chacun sous 450 lignes)

**Interfaces :**
- Produces : `serveur.cree(hote: str, port: int, gestionnaire) -> ThreadingHTTPServer` (adresse exclusive sous
  Windows : `SO_EXCLUSIVEADDRUSE`, `allow_reuse_address = False`, `daemon_threads = True`) ;
  `serveur.port_valide(texte: str) -> int` (type `argparse`, 1024 à 65535, sinon `argparse.ArgumentTypeError`) ;
  `serveur.DELAI_SOCKET = 30` (attribut `timeout` à poser sur les classes de gestionnaire).

- [ ] **Step 1 : tests.** `test_serveur_commun` : deux `cree()` sur le même port, le second lève `OSError` ;
  `port_valide("70000")` et `port_valide("80")` lèvent `ArgumentTypeError`, `port_valide("7813") == 7813`.
  `test_annuaire_robustesse` : une fiche de présence `{"port": 1e999}` (Infinity) ou un dossier de présence
  impossible à créer ne fait pas tomber `GET /modules` (200, liste des modules) ; une fiche dont le PID est mort
  n'ajoute aucun hôte ; la section du faux module pose `detection.DELAI_INFO = 5` dans un `finally`.
  `test_detection` : une réponse `info()` qui arrive à 0,95 × `DELAI_INFO` est gardée ;
  `faux_module` : `GET /` renvoie 302 vers `/json/info`.
- [ ] **Step 2 :** les lancer, constater ROUGE.
- [ ] **Step 3 : corriger.** `annuaire_outils`, `faux_module` (et plus tard l'outil build) créent leur serveur par
  `serveur.cree`, leurs gestionnaires portent `timeout = serveur.DELAI_SOCKET`, `--http` prend `type=port_valide`.
  `detection.py` : chaque tour est relevé à `debut + DELAI_INFO + MARGE` avec `MARGE = 0.3` (docstring et bornes des
  tests de délai mises à jour). `annuaire_presence.lit_fiches` attrape aussi `OverflowError` ; dans
  `etat_modules`, la lecture des fiches est dans le `try`. `test_tout` n'imprime « ... » que s'il a imprimé des lignes
  KO. Découper `test_annuaire_serveur.py`.
- [ ] **Step 4 :** bancs touchés puis `test_tout` : VERT.
- [ ] **Step 5 : commit** `fix(outils): reports de la relecture du lot 1 de l'annuaire WLED`.

### Task 2 : métadonnées du firmware

**Files :**
- Create : `outils_wled/outils/build/build_metadonnees.py`, `outils_wled/tests/test_build_metadonnees.py`

**Interfaces :**
- Produces : `lit(donnees: bytes) -> dict|None` = `{"version": str, "release": str}` ; `release_normale(nom: str) -> str`
  (retire un suffixe `_V4`, comme `normalizeReleaseName`).
- Structure (`wled00/wled_metadata.h:19-31`, petit-boutiste, empaquetée, 111 octets) : `magic` u32 = `0x57535453`,
  `desc_version` u32, `wled_version` char[48], `release_name` char[48], `hash` u32 = djb2 de `release_name` (5381,
  `h*33 + c` modulo 2^32), `safe_update_version` u8[3]. Première structure dont le hash est juste, comme
  `findWledMetadata`.

- [ ] **Step 1 : tests** : binaire fabriqué (octets de bourrage, structure à l'offset 300) lu ; hash faux ignoré puis
  seconde structure juste trouvée ; binaire sans structure : `None` ; `release_normale("ESP32_V4") == "ESP32"` ; si
  `.pio/build/wled-s3-N16R8/firmware.bin` existe, `lit` rend `release == "ESP32-S3_16MB_opi"` (sinon cas sauté avec
  la mention « non vérifié »).
- [ ] **Step 2 :** ROUGE. **Step 3 :** implémenter. **Step 4 :** VERT.
- [ ] **Step 5 : commit** `feat(outils): lecture des metadonnees de release d'un firmware WLED`.

### Task 3 : faux module étendu (OTA, sauvegardes, PIN)

**Files :**
- Create : `outils_wled/outils/faux_module/faux_module_routes.py` (routes POST, multipart, états d'essai)
- Modify : `outils_wled/outils/faux_module/faux_module.py`, `outils_wled/tests/test_faux_module.py`

**Interfaces :**
- Produces : état du faux module (dict) enrichi de `release` (défaut `"ESP32-S3_16MB_opi"`), `demarre_a`
  (`time.monotonic()`, d'où `uptime`), `pin` (`""` = aucun), `pin_ok` (bool), `ota_lock` (bool), `fichiers`
  (`{"/cfg.json": bytes, "/presets.json": bytes}`), `coupure` (secondes de mutisme après un redémarrage ; `None` = ne
  revient jamais), `requetes` (liste `(methode, chemin)`). `multipart(corps: bytes, type_contenu: str) ->
  list[tuple[str, str|None, bytes]]` (nom, nom de fichier, données), dans `faux_module_routes.py`.
- Comportements imités (statuts et textes du firmware, références de l'en-tête) : `GET /json/info` ajoute `release`,
  `uptime` ; `GET /cfg.json`, `GET /presets.json` (404 si absent), `GET /json/cfg` (`{"ota": {"lock": ...,
  "same-subnet": true}}`), `GET /edit?func=list` (401 sans PIN valide), `GET /update` (401 si `ota_lock` ou PIN
  requis) ; `POST /json` avec `{"pin": ...}` (répond toujours `{"success":true}`, déverrouille si bon) ;
  `POST /upload` (fichier écrit sous son nom de fichier, 401 sans PIN, `cfg.json` dans le nom : redémarrage) ;
  `POST /update` (401 immédiat si `ota_lock` ou PIN, 500 `Update failed!` si la release du binaire diffère et que
  `skipValidation` n'a pas précédé le fichier, 200 `Update successful!` puis redémarrage : muet `coupure` s, `uptime`
  remis à zéro, `release` = celle du binaire).

- [ ] **Step 1 : tests** dans `test_faux_module` : chaque comportement ci-dessus, dont « `skipValidation` placé APRÈS
  le fichier est ignoré » et « redémarrage : `/json/info` muet pendant `coupure` puis `uptime` < 5 ». Le test
  existant qui exige 404 sur `/json/cfg` est remplacé.
- [ ] **Step 2 :** ROUGE. **Step 3 :** implémenter (options `--release`, `--pin`, `--ota-lock`, `--coupure` en plus
  des actuelles ; release du binaire lue par `build_metadonnees.lit` de la tâche 2 ; binaires d'essai fabriqués
  avec une structure `WSTS` valide).
- [ ] **Step 4 :** `test_faux_module` VERT. **Step 5 : commit** `feat(outils): faux module WLED pour les essais d'OTA et de sauvegarde`.

### Task 4 : client HTTP de l'outil vers un module

**Files :**
- Create : `outils_wled/outils/build/__init__.py`, `outils_wled/outils/build/build_http.py`,
  `outils_wled/tests/test_build_http.py`

**Interfaces :**
- Produces :
  - `requete(hote: str, methode: str, chemin: str, corps: bytes|None=None, entetes: dict|None=None, delai: float=5.0) -> tuple[int, bytes]` ; `hote` peut porter `:port` ; lève `OSError` (réseau) ; sans proxy ; corps lu jusqu'à 2 Mio.
  - `poste_multipart(hote, chemin, champs: list[tuple[str, str]], fichier: tuple[str, str, bytes], delai: float, progression=None, arret=None) -> tuple[int, bytes]` : les champs texte d'abord, puis le fichier ; envoi par morceaux de `MORCEAU = 8192` ; `progression(envoyes, total)` ; `arret()` vrai coupe l'envoi (`InterruptedError`) ; si l'envoi échoue sur `OSError` (refus précoce du module), tente encore `getresponse()` et rend ce statut s'il arrive.
  - `deverrouille(hote, pin: str) -> bool` : `POST /json {"pin": pin}` puis sonde `GET /edit?func=list` (200 = vrai, 401 = faux) ; attend 3,2 s avant de réessayer après un échec (règle du firmware, 3 s).
  - `etat_ota(hote) -> dict` : `{"ota": bool (501 = faux), "verrou": bool (ota.lock), "pin_requis": bool (GET /update = 401 sans verrou)}`.

- [ ] **Step 1 : tests contre le faux module** (lancé dans un fil sur 127.0.0.1:0) : statut et corps rendus ;
  multipart lu par le faux module avec `skipValidation` avant le fichier ; refus 401 précoce rendu comme statut 401,
  pas comme exception ; `arret` coupe l'envoi ; `deverrouille` vrai avec le bon PIN, faux avec un mauvais ;
  `etat_ota` sur `ota_lock` et sur PIN requis.
- [ ] **Step 2 :** ROUGE. **Step 3 :** implémenter avec `http.client`. **Step 4 :** VERT.
- [ ] **Step 5 : commit** `feat(outils): client HTTP de l'outil de build WLED`.

### Task 5 : envs, ports COM et builds en cours

**Files :**
- Create : `outils_wled/outils/build/build_envs.py`, `outils_wled/tests/test_build_envs.py`

**Interfaces :**
- Produces :
  - `@dataclass Env(nom: str, release: str, ota: bool, upload_port: str, module: str, ip_liste: str)` ;
    `liste_envs(racine: Path, modules_json: Path|None=None) -> list[Env]` : seulement les envs de
    `platformio_wled_cenv.ini`, résolus à travers `extends` et les `${env:X.option}` de `platformio.ini` et de ses
    `extra_configs` (fichiers absents ignorés) ; `release` tiré de `-D WLED_RELEASE_NAME=\"...\"` des `build_flags`
    résolus (`"Custom"` si absent) ; `ota` faux si `-D WLED_DISABLE_OTA` ; `module`, `ip_liste` depuis le module
    de `modules.json` qui porte cet env.
  - `noms_envs(racine) -> set[str]` : tous les envs de tous les `.ini` du projet.
  - `liste_ports() -> list[dict]` (`{"port", "description"}`, USB d'abord ; `[]` si pyserial manque) ;
    `port_libre(port: str) -> str` (`"libre" | "tenu" | "absent" | "inconnu"`, ouverture `dtr=False, rts=False`).
  - `builds_wled(noms: set[str], processus=None) -> list[str]|None` : envs en cours de compilation par un `pio` de la
    machine dont la ligne de commande porte `-e <env>` avec `env` dans `noms` (requête CIM PowerShell
    `Win32_Process` par défaut, injectable) ; `None` si la détection échoue.

- [ ] **Step 1 : tests** sur un dépôt d'essai temporaire (`platformio.ini` avec deux envs parents dont un
  `WLED_DISABLE_OTA`, un cenv avec trois envs dont un `upload_port`, un `modules.json`) : noms, releases, `ota`,
  port, module ; `extra_configs` vers un fichier absent ignoré ; vrai dépôt : `wled-esp32-cuisine` a la release `ESP32`,
  les deux autres `ESP32-S3_16MB_opi` ; `builds_wled` avec des lignes de commande factices (un `pio run -e wled-esp32-cuisine`
  compté, un `pio run -e tasmota32` ignoré, échec de la requête : `None`) ; `liste_ports` sans pyserial : `[]`.
- [ ] **Step 2 :** ROUGE. **Step 3 :** implémenter (`configparser` sans interpolation, `delimiters=("=",)`,
  `inline_comment_prefixes=("#", ";")`, sur le modèle de `TAS/build_envs.py:44-150`). **Step 4 :** VERT.
- [ ] **Step 5 : commit** `feat(outils): envs, ports COM et builds en cours pour l'outil de build WLED`.

### Task 6 : suivi de la sortie de pio et faux pio

**Files :**
- Create : `outils_wled/outils/build/build_progression.py`, `outils_wled/tests/faux_pio.py`,
  `outils_wled/tests/test_build_progression.py`

**Interfaces :**
- Produces : `retire_ansi(texte) -> str` ; `Suivi(action: str, reference_o: int|None=None)` avec
  `ligne(texte) -> dict|None` (`{etape, pourcent, detail}`), attributs `etape`, `resultat`, `extrait_erreur`, `nb_o`,
  constantes d'étape `ETAPE_PREBUILD`, `ETAPE_COMPILATION`, `ETAPE_LIENS`, `ETAPE_ENVOI`, `ETAPE_EFFACEMENT`,
  `PLAFOND = 99` (regex de `TAS/build_progression.py:27-46` sans `_FS`, `_FS_AUSSI`, `_LIB_IGNORE`) ;
  `lit_memoire(texte) -> dict|None` (`{"flash": (utilise, total), "ram": (utilise, total)}`, regex `_FLASH`, `_RAM`
  de `TAS/build_memoire.py:28-33`, seulement sur une sortie qui contient `[SUCCESS]`).
- `faux_pio.py` (modèle `TAS/build_faux_pio.py`) : `python -S -u faux_pio.py run -e <env> [-t <cible>]... [--upload-port COMn]` ;
  scénario JSON par `OUTILS_WLED_FAUX_PIO_SCENARIO`, journal des appels (arguments, variables héritées, cwd) par
  `OUTILS_WLED_FAUX_PIO_JOURNAL` ; `"@pause S"`, `code`, `petit_fils`, `o` ; sortie nominale d'une compilation WLED
  (pré-build `npm`, `Compiling ...o`, `Linking`, lignes `RAM:` et `Flash:`, `[SUCCESS]`).

- [ ] **Step 1 : tests** : étapes et pourcentages sur des lignes d'essai (compilation, cache `Retrieved`, liens,
  esptool, OTA, effacement, succès, échec, plafond 99 avant `[SUCCESS]`) ; `lit_memoire` sur la sortie nominale du
  faux pio et `None` sur une sortie `[FAILED]`.
- [ ] **Step 2 :** ROUGE. **Step 3 :** implémenter. **Step 4 :** VERT.
- [ ] **Step 5 : commit** `feat(outils): suivi de la sortie de pio pour l'outil de build WLED`.

### Task 7 : sauvegardes de configuration

**Files :**
- Create : `outils_wled/outils/build/build_sauvegarde.py`, `outils_wled/tests/test_build_sauvegarde.py`

**Interfaces :**
- Consumes : `build_http.requete`, `build_http.poste_multipart`, `build_http.deverrouille`.
- Produces : `DOSSIER_DEFAUT = racine / "outils_wled" / "sauvegardes"` ; `prend(dossier: Path, env: str, hote: str, origine: str) -> dict`
  (lit `/cfg.json` puis `/presets.json`, 404 = `presets` absent ; écrit `<horodatage>_<origine>_cfg.json` et, s'il
  existe, `..._presets.json` ; rend `{"nom", "origine", "date", "presets": bool}`) ; `liste(dossier, env) -> list[dict]`
  (plus récente d'abord) ; `compare(dossier, env, nom, autre: str="", hote: str="") -> list[dict]` (écarts
  `{"cle": "a.b[2].c", "avant", "apres"}` sur le JSON aplati, contre une autre sauvegarde ou contre le module en
  ligne, jamais enregistré) ; `restaure(dossier, env, nom, hote, pin, attente=(90.0, 2.0)) -> list[dict]` (sauvegarde
  « avant-restauration », déverrouille, envoie `presets.json` sous le nom `/presets.json` puis `cfg.json` sous
  `/cfg.json` par `POST /upload`, attend le retour, rend les écarts restants) ; `supprime(dossier, env, noms)` ;
  `purge(dossier, env, maintenant=None)` (automatiques au-delà des 5 plus récentes de chaque origine et de plus de
  90 jours ; jamais une manuelle). `ENV = [A-Za-z0-9_][A-Za-z0-9_.-]*`, nom de sauvegarde contrôlé par regex
  (pas de chemin). Une opération à la fois (verrou non bloquant, sinon `RuntimeError`).

- [ ] **Step 1 : tests contre le faux module** : prise avec et sans `presets.json` ; liste triée ; comparaison
  entre deux sauvegardes et contre le module ; restauration : sauvegarde « avant-restauration » créée, fichiers du
  faux module remplacés, redémarrage attendu ; sans PIN : `PermissionError` et rien d'envoyé ; nom `..\x` refusé ;
  purge (5 et 90 jours, manuelles gardées).
- [ ] **Step 2 :** ROUGE. **Step 3 :** implémenter (modèle `TAS/build_sauvegarde.py`, sans `.dmp` ni décodage).
  **Step 4 :** VERT. **Step 5 : commit** `feat(outils): sauvegardes de configuration des modules WLED`.

### Task 8 : téléversement par le réseau

**Files :**
- Create : `outils_wled/outils/build/build_ota.py`, `outils_wled/tests/test_build_ota.py`

**Interfaces :**
- Consumes : tâches 2 (`build_metadonnees`) et 4 (`build_http`).
- Produces : `envoie_firmware(env: str, hote: str, binaire: Path, rapporte, *, pin: str="", forcer: bool=False, arret=None, retour=(90.0, 15.0, 2.0)) -> dict`
  (`rapporte(etape: str, pourcent: int|None, detail: str)` ; rend `{"release", "uptime_avant", "uptime_apres"}`) ;
  lève `RuntimeError` avec un message pour la page : « OTA absente de ce firmware » (501), « OTA verrouillée dans les
  réglages de sécurité du module » (verrou), « PIN requis ou refusé », « refusé : client hors du sous-réseau autorisé (réglage OTA same-subnet du
  module) » (401 au POST alors que le PIN est accepté et l'OTA non verrouillée), « release différente : module X, firmware Y »
  (avant l'envoi, sauf `forcer`), « refusé par le module : <statut> », « n'a pas répondu <n> s après l'envoi »,
  « pas redémarré » (uptime pas redescendu), « release inattendue après l'envoi » ; `InterruptedError` si `arret()`.
- Déroulé : `/json/info` avant (`release`, `uptime`) ; `etat_ota` ; release du binaire (`build_metadonnees.lit`)
  comparée après `release_normale` ; `deverrouille` si PIN requis ; `poste_multipart(hote, "/update", [("skipValidation", "1")] si forcer, ("update", "firmware.bin", donnees), ...)` ;
  statut 200 exigé ; attente du retour (module vu muet, ou `attente_min` écoulé) puis vérifications.

- [ ] **Step 1 : tests contre le faux module** : succès (événements `rapporte` croissants, uptime redescendu) ;
  chacun des messages d'échec ci-dessus ; `forcer` envoie `skipValidation` avant le fichier et passe ; le PIN
  n'apparaît dans aucun appel à `rapporte` ; `arret` pendant l'envoi lève `InterruptedError` et le faux module garde
  son ancienne release.
- [ ] **Step 2 :** ROUGE. **Step 3 :** implémenter. **Step 4 :** VERT.
- [ ] **Step 5 : commit** `feat(outils): televersement par le reseau vers un module WLED`.

### Task 9 : série d'actions par env

**Files :**
- Create : `outils_wled/outils/build/build_serie.py`, `outils_wled/tests/test_build_serie.py`
  (découpé en deux bancs si plus de 450 lignes)

**Interfaces :**
- Consumes : tâches 5 à 8.
- Produces : `@dataclass Ligne(env: str, methode: str ("cable"|"reseau"), port: str, hote: str)` ;
  `ACTIONS = ("compiler", "upload", "erase_upload")` ; `Serie(racine, dossier, *, pio=None, builds=build_envs.builds_wled, port_libre=build_envs.port_libre, ota=build_ota.envoie_firmware, sauvegarde=build_sauvegarde.prend, info=client_wled.info, dossier_sauvegardes=None)` avec
  `controle(lignes, actions) -> list[str]`, `lance(lignes, actions, pins: dict[str, str]|None=None, forcer: set[str]|None=None)`
  (`RuntimeError` des motifs joints par « ; »), `arrete(immediat: bool)`, `en_cours() -> bool`,
  `depuis(n: int, attente: float=15.0) -> list[dict]`. Événements `{n, type, env, ...}` : `debut`, `etape`, `ligne`,
  `echec`, `memoire`, `fin_env`, `fin` (types de `TAS/build_serie.py:39-57` moins ceux des parties non reprises).
- Ordre par env (spec 6.7) : compiler → sauvegarder (`avant-flash`, si une action d'envoi est cochée) → téléverser
  → vérifier. Sauvegarde : par câble, module injoignable = avertissement et on continue ; par le réseau, échec de l'env.
  Vérification par câble : si l'env a un hôte connu, attente du retour et lecture de `release` ; sinon « non
  vérifié » (pas un échec). Un échec arrête l'env, les suivants continuent. Arrêt doux : aucun env suivant. Arrêt
  immédiat : `taskkill /T /F` du `pio` et `arret()` vrai pour l'envoi réseau en cours (décision du 2026-12-09).
- `controle` refuse : action inconnue, aucun env, env inconnu ou deux fois, `upload` et `erase_upload` ensemble,
  `erase_upload` par le réseau, port COM invalide (`COM\d{1,3}`), tenu ou absent, deux lignes sur le même port, hôte
  absent pour le réseau, env sans OTA par le réseau, build WLED en cours (`builds()` non vide ou `None`).

- [ ] **Step 1 : tests avec le faux pio et le faux module** : commandes exactes passées à `pio` (cibles, `--upload-port`,
  environnement sans `MSYSTEM` ni `PLATFORMIO_UPLOAD_PORT`, `cwd`) ; chaque motif de refus ; ordre des étapes ;
  poursuite après un échec ; sauvegarde avant-flash créée ; module injoignable par câble (avertissement) et par le
  réseau (échec) ; arrêt doux ; arrêt immédiat (petit-fils tué, envoi réseau coupé) ; événement `fin` émis avant
  `en_cours()` faux ; PIN absent de tous les événements et journaux ; `memoire` émis après une compilation réussie.
- [ ] **Step 2 :** ROUGE. **Step 3 :** implémenter (modèle `TAS/build_serie.py`, sans pause « rebranchez »,
  réparations, drvset, FS, maître, solidification ; journaux `<dossier>/journaux/<AAAAMMJJ>-<HHMMSS>-<env>-<action>.log`).
  **Step 4 :** VERT. **Step 5 : commit** `feat(outils): serie d'actions de compilation et de televersement WLED`.

### Task 10 : serveur de l'outil et inscription à l'annuaire

**Files :**
- Create : `outils_wled/outils/build/build_web.py`, `outils_wled/tests/test_build_web.py`
- Modify : `outils_wled/annuaire/annuaire_registre.py`, `outils_wled/tests/test_annuaire_registre.py`,
  `outils_wled/tests/test_annuaire_routes.py` ou `test_annuaire_serveur.py` (liste des ids du registre)

**Interfaces :**
- Consumes : tâches 1, 5, 7, 9 ; `acces_web.Acces`, `detection.detecte`, `modules.lit`.
- Produces : `principal(argv=None)` ; `fabrique_gestionnaire(serie, acces, racine, dossier)`.
  Routes GET : `/` (page, tâche 11), `/envs` (`{envs: [Env + hote détecté + port mémorisé], ports, derniers}`,
  détection mise en cache 10 s), `/execution` (`{en_cours, numero}`), `/flux` (SSE, `Last-Event-ID` ou `?depuis=n`,
  `: veille` toutes les 15 s), `/sortie?env=&octet=`, `/sauvegardes?env=`. Routes POST (en-tête `X-Build: 1`,
  origine autorisée, corps ≤ 64 Ko, `Content-Length` négatif ou invalide refusé) : `/lancer {lignes, actions, pins, forcer}`,
  `/arreter {immediat}`, `/sauvegarde/prendre {env}`, `/sauvegarde/comparer {env, nom, autre}`,
  `/sauvegarde/restaurer {env, nom, pin}`, `/sauvegarde/supprimer {env, noms}`. Exceptions : `PermissionError` 403,
  `LookupError` 404, `ValueError`/`TypeError` 400, `RuntimeError` 409.
  Registre : `Outil("build", "Build et téléversement WLED", "Build et téléversement", GROUPES[1], ..., "outils_wled.outils.build.build_web", [_port("http", 7813)], "http", ..., dans_job=False, route_occupe="/execution", arret_refuse="Un build ou un téléversement est en cours : arrêtez-le depuis l'outil.")`.

- [ ] **Step 1 : tests** (serveur réel dans un fil, faux pio, faux module) : chaque route ; POST sans `X-Build`
  refusé ; client distant sans jeton refusé ; corps borné ; `/execution` vrai pendant une série ; flux rejoué depuis
  un numéro ; PIN absent du flux ; port choisi mémorisé dans `derniers.json` et `platformio_wled_cenv.ini` inchangé
  (empreinte avant et après) ; bancs du registre et de l'annuaire mis à jour pour l'outil `build`.
- [ ] **Step 2 :** ROUGE. **Step 3 :** implémenter (modèle `TAS/build_web.py`, serveur par `serveur.cree`).
  **Step 4 :** bancs touchés puis `test_tout` VERT. **Step 5 : commit** `feat(outils): serveur de l'outil de build WLED et tuile de l'annuaire`.

### Task 11 : page de l'outil

**Files :**
- Create : `outils_wled/outils/build/build_page.py`, `build_page_sauvegarde.py`, `build_page_aide.py`
  (dans `outils_wled/outils/build/`), `outils_wled/tests/test_build_page.py`

**Interfaces :**
- Consumes : routes de la tâche 10.
- Produces : `PAGE` (chaîne HTML complète), construite comme `TAS/build_page.py:1230-1256`.
- Contenu (maquette `outils_docs/annuaire_wled/apercu-build.png`) : tableau des envs (module, release, méthode câble
  ou réseau, port COM proposé par `/envs`, hôte détecté), cases d'actions, champ PIN (`type=password`, jamais
  enregistré, envoyé dans `/lancer` et `/sauvegarde/restaurer`), « Forcer malgré la release » demandé par une
  confirmation quand le refus est annoncé, boutons Lancer, Arrêter après l'env, Arrêt immédiat (avec
  l'avertissement « module à moitié flashé » pour le câble), panneau Sortie, pastille Flash et RAM ; onglet
  « Sauvegarde configuration » (liste, comparer, restaurer après confirmation, supprimer) ; onglet Aide (ports,
  PIN, effacement qui supprime aussi le Wi-Fi du module sauf identifiants compilés, premier flash par câble).
  Texte réseau inséré par `textContent`. Aucun « Tasmota », « lieu », « Berry ».

- [ ] **Step 1 : test** `test_build_page` : présence des éléments et des routes appelées, `X-Build`, champ PIN sans
  `localStorage`/`sessionStorage`, un seul `innerHTML` au plus (SVG constant), aucun mot interdit, fichiers sous
  500 lignes.
- [ ] **Step 2 :** ROUGE. **Step 3 :** implémenter. **Step 4 :** VERT, puis capture Chrome headless (hors dépôt,
  faux pio et faux module, aucune donnée réelle) comparée à `apercu-build.png`, scénario : lancer compiler + upload
  réseau sur le faux module, sortie en direct, fin, sauvegarde listée, comparaison, restauration.
- [ ] **Step 5 : commit** `feat(outils): page de l'outil de build WLED`.

### Task 12 : documentation, spec et recette

**Files :**
- Modify : `docs/superpowers/specs/2026-12-07-annuaire-outils-wled-design.md` (6.7 : les trois « Écarts tranchés »),
  `outils_docs/environnement/VIGILANCES_BUILD.md` (section de l'outil de build)

- [ ] **Step 1 :** corriger la spec (6.7) et ajouter la section (lancement, port 7813, PIN jamais enregistré,
  effacement et Wi-Fi, premier flash par câble, sauvegardes, faux module).
- [ ] **Step 2 :** `test_tout` VERT deux fois de suite.
- [ ] **Step 3 : recette avec l'utilisateur** : depuis l'annuaire, lancer l'outil ; compiler `wled-s3-N16R8` pour
  de vrai (premier journal WLED réel : vérifier les étapes et la pastille Flash/RAM) ; téléversement réseau vers le
  faux module.
- [ ] **Step 4 : commit** `docs(outils): outil de build WLED, spec corrigee et vigilances`.
