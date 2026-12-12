# Annuaire des outils WLED : conception

Date : 2026-12-07. Statut : maquettes validées ; relecture « constructeur » faite, ses questions tranchées
(choix du constructeur signalés dans le texte, presets décidés par l'utilisateur). Approuvé le 2026-12-07.
Plan du lot 1 : `docs/superpowers/plans/2026-12-07-annuaire-wled-lot1-socle.md`.
Maquettes : `outils_docs/annuaire_wled/maquettes_annuaire_wled.html` et `outils_docs/annuaire_wled/apercu-*.png`.

## 1. Intention

Le fork WLED (`fdaubercy/WLED`) doit avoir, comme le fork Tasmota de l'utilisateur, un annuaire d'outils sur le PC qui
réunit tout ce qu'il faut pour préparer, régler et déployer des rubans de LED. Trois modules sont prévus :

| Module | Usage | Carte prévue (env) |
|---|---|---|
| LEDs de Cuisine | éclairage, effets WLED | ESP32 classique en service (`wled-esp32-cuisine`, ex-`wled-slwf03`) |
| Ambilight TV | couleurs venues de l'image de la TV par Hyperion | ESP32 classique en service (`wled-esp32-tv`, relevé le 2026-12-12), à remplacer par la Waveshare ESP32-S3-RS485-WLED (`wled-waveshare-s3-rs485`) |
| Ambilight Meuble TV | idem, bande sous l'écran | ESP32-S3 N16R8 (`wled-s3-N16R8`) |

Le prochain ruban est un WS2812 (5 V), mais l'outil doit accepter tous les types de ruban que WLED pilote.

Le configurateur sert à deux moments : **avant l'achat** (dimensionner ruban et alimentation, voir les effets sans
aucun module) et **une fois le module branché** (le régler, puis l'envoyer).

## 2. Objectifs, non-objectifs, anti-objectifs

Objectifs :
- un annuaire lancé depuis VS Code, et automatiquement à l'ouverture du dossier ;
- quatre outils : configurateur et simulateur ; contrôle des LED ; compilation et téléversement (série et réseau) ;
  mémoire et partitions (onglet de l'outil de compilation) ;
- une liste des modules dans le dépôt, complétée par une détection automatique sur le réseau ;
- une simulation qui montre les vrais effets WLED de ce fork, sans module.

Non-objectifs (première version) :
- matrices 2D et dispositions libres (guirlande sur un toit) : ligne, cadre TV et bande seulement ;
- réglage d'Hyperion : l'outil donne la disposition à recopier, il ne pilote pas Hyperion ;
- fonctionnement hors Windows (le lanceur Tasmota repose sur les Job Objects Windows).

Anti-objectifs (ce qui rendrait l'outil raté même s'il marche) :
- écraser la configuration d'un module sans sauvegarde préalable de `cfg.json` et `presets.json` ;
- une simulation qui montre d'autres effets que ceux du firmware (liste ou rendu qui divergent) ;
- réécrire un fichier du dépôt (liste des modules, table de partitions, `platformio_wled_cenv.ini`) sans diff montré
  et accord dans la page ;
- une page joignable depuis le réseau sans la protection d'accès de l'annuaire Tasmota (jeton, contrôle d'origine).

## 3. Contraintes

- **Socle repris du fork Tasmota**, sans dépendance Python hors stdlib, avec le Python du penv PlatformIO
  (`%USERPROFILE%\.platformio\penv\Scripts\python.exe`). Fichiers sources Tasmota (dépôt voisin
  `C:\Users\fdaub\Documents\Github\Tasmota`, dossier `outils_docs/scripts_python/outils_pc/`) :
  `annuaire_outils.py` (serveur `ThreadingHTTPServer`), `annuaire_registre.py` (dataclasses `Outil`/`Parametre`,
  `valide()`), `annuaire_lanceur.py` (Job Object, consoles), `annuaire_presence.py`, `annuaire_page.py` (thème,
  tuiles), `acces_web.py` / `acces_barre.py` / `acces_repli.py` / `acces_icone.py` (sécurité, barre, PWA).
  Ce qui touche Berry, persist, cenv Tasmota, lieux, safeboot, `/u2`, `/ufsu`, FTP n'est pas repris.
- **Compilation depuis PowerShell, jamais Git Bash** : `idf_tools.py` refuse MSYS
  (`outils_docs/environnement/VIGILANCES_BUILD.md`). `core_dir = C:/Users/fdaub/.platformio-wled`
  (`platformio_override.ini`).
- **Environnements et configuration des cartes** : `platformio_wled_cenv.ini` (un env par carte,
  `-D WLED_CARTE_<NOM>`) et `wled00/my_config.h` (une section par carte). Les `-D` de broches ne valent qu'au premier
  démarrage (`wled00/cfg.cpp:296-330`) : ensuite, seul `cfg.json` compte, d'où l'envoi par `/json/cfg`.
- **API WLED côté module** : `/json/state`, `/json/info` (`pwr`, `maxpwr` : `wled00/json.cpp:725-727`), `/json/cfg`,
  `/json/live` (`json.cpp:1438`), `/json/nodes`, `POST /update` (`wled00/wled_server.cpp:518`), `/upload`, `/edit`.
  WLED répond avec `Access-Control-Allow-Origin: *` (`wled_server.cpp:352`).
- **Fichiers sous 500 lignes**, docs et code en français (règles de l'utilisateur), tests à chaque logique non triviale.
- **Langue des pages** : français.

## 4. Approches envisagées

### 4.1 Architecture d'ensemble (choix de l'utilisateur : A)

| | Approche | Pour | Contre |
|---|---|---|---|
| **A, retenue** | Serveur Python stdlib repris de l'annuaire Tasmota, pages HTML/JS pures, moteur d'effets WASM dans la page | même outillage que Tasmota, déjà installé et connu ; socle sécurité/thème/lanceur réutilisé | deux annuaires Python à faire évoluer séparément |
| B | Application Node/TypeScript sur le modèle de Roofline | plus de code d'interface réutilisable | second outillage, rien du socle Tasmota |
| C | Pages intégrées au firmware WLED | rien à installer | inutilisable avant l'achat, pas de compilation ni de série, place limitée en flash |

### 4.2 Simulation des effets (choix de l'utilisateur : A)

| | Approche | Pour | Contre |
|---|---|---|---|
| **A, retenue** | Compiler le moteur d'effets de ce dépôt en WebAssembly (méthode Roofline) | les ~160 effets réels, avec leurs paramètres ; suit le fork | Docker requis pour compiler ; la couche de remplacement peut casser après une synchro amont |
| B | Réécrire une douzaine d'effets en JavaScript | rapide | rendu approximatif, liste différente du module |
| C | Aperçu en direct d'un module seulement | exact, rien à faire | inutilisable avant l'achat |

L'aperçu en direct (C) est ajouté quand un module est branché (outil de contrôle).

### 4.3 Recherche des modules (choix de l'utilisateur)

Liste dans le dépôt **et** détection automatique. Adresses en DHCP pour l'instant ; une IP fixe sera ajoutée plus tard
dans la liste, champ laissé vide.

## 5. Ce que l'utilisateur a décidé

- Lancement par une tâche VS Code, et automatique à l'ouverture du dossier (`runOn: folderOpen`), comme la tâche
  « Outil : annuaire des outils » du fork Tasmota (`.vscode/tasks.json`).
- Tous les types de ruban pris en charge.
- Sorties du configurateur : **les trois** : envoyer au module, enregistrer le projet dans le dépôt, créer les presets.
- Ambilight : couleurs venues de l'image de la TV **par Hyperion**.
- Compilation et téléversement inspirés de l'interface de l'outil « Build et téléversement » de Tasmota.
- Outil de partitions sur le modèle de l'onglet « Mémoire et partitions » de Tasmota.
- Maquettes validées telles quelles (« tout est OK »).
- `presets.json` : **fusionner** avec les presets du module, ne jamais remplacer le fichier entier (6.11).

## 6. Conception

### 6.1 Arborescence (proposition)

```
outils_wled/                       outillage PC du fork (suivi par git)
  annuaire/                        serveur, registre, lanceur, page (repris de Tasmota)
  outils/configurateur/            serveur de l'outil + pages + catalogue des rubans
  outils/controle/
  outils/build/                    compilation, téléversement, partitions, sauvegardes
  fx_wasm/                         build.sh, shim/, glue.cpp, dist/ (wasm généré, ignoré par git)
  commun/                          accès, thème, client WLED (HTTP JSON), détection mDNS
  modules.json                     liste des modules (suivie)
  projets/<nom>.json               projets du configurateur (suivis)
  sauvegardes/                     cfg.json / presets.json horodatés (ignorés par git)
  tests/                           test_*.py autonomes (convention Tasmota : verifie(), sortie 0 si vert)
tools/partitions_perso/<env>.csv   tables écrites par l'outil de partitions (suivies)
.vscode/tasks.json                 tâche « Outil : annuaire WLED (http://127.0.0.1:7810) », runOn folderOpen
```

Ports : annuaire 7810, configurateur 7811, contrôle 7812, build 7813, faux module 7819. Corrigé le 2026-12-07 :
la plage 7700 prévue d'abord est prise par l'outil de build Tasmota ; 7801 à 7830 est libre dans le registre Tasmota
(seul 7800 est pris), et les deux annuaires tournent ensemble.

Code Python en paquet : `outils_wled/` et ses sous-dossiers ont un `__init__.py`, les outils se lancent par
`python -m outils_wled.<dossier>.<module>` depuis la racine du dépôt (pas de bricolage de `sys.path`). Dossier de
données et variables propres à WLED (`%LOCALAPPDATA%\outils_wled`, `OUTILS_WLED_DOSSIER`, `OUTILS_WLED_JETON`,
`OUTILS_WLED_LANCE_PAR`) : avec les noms Tasmota, l'annuaire WLED écraserait le jeton commun de Tasmota.

### 6.2 Annuaire

- Repris de Tasmota : serveur, registre (`Outil`, `valide()`), lanceur (console par outil dans
  `%LOCALAPPDATA%\outils_wled\consoles\`), présence, page à tuiles groupées, thème clair/sombre, barre de retour.
- **Bloc « Modules »** en tête (maquette `apercu-annuaire.png`) : liste lue dans `outils_wled/modules.json`,
  fusionnée avec la détection ; état en ligne/hors ligne, version (`/json/info`), « Hyperion actif » quand le module
  reçoit un flux temps réel ; bouton « Ajouter à la liste » pour un module détecté inconnu (écriture après accord).
- Format de `modules.json` (proposition) :
  `[{"nom":"Ambilight TV","env":"wled-waveshare-s3-rs485","mdns":"","ip":"","mac":"","projet":"ambilight-tv"}]`.
  Le champ `mac` (12 chiffres hexadécimaux, forme de `/json/info`) est la clé de fusion avec la détection (6.3) ;
  vide tant que le module n'a pas été vu, rempli par « Ajouter à la liste ».

### 6.3 Détection des modules

- mDNS : WLED s'annonce en `_wled._tcp` (avec la MAC en TXT) et `_http._tcp` (`wled00/wled.cpp:952-954`).
  Implémentation stdlib : requête mDNS multicast UDP 5353 écrite à la main (pas de dépendance `zeroconf`).
- `/json/nodes` d'un module connu : liste des autres WLED vus par ce module (repli si mDNS ne répond pas).
- Fusion : clé = adresse MAC (`/json/info` champ `mac`) ; un module de la liste dont l'IP détectée change est mis à
  jour à l'écran, pas dans le fichier sans accord.

### 6.4 Configurateur et simulateur (maquette `apercu-config.png`)

Entrées : projet, module cible (ou « aucun »), carte, type de ruban, densité, sortie/GPIO, disposition (ligne, cadre
TV avec LED par côté + départ + sens, bande), segments, alimentation (tension, puissance).

**Catalogue des rubans** (`outils_wled/outils/configurateur/rubans.json`, modifiable) : pour chaque type, le code
`TYPE_*` de `wled00/const.h`, la tension, le nombre de canaux (RGB/RGBW/CCT), le nombre de broches (1 ou 2 avec
horloge), le courant par LED à pleine puissance (valeur typique, éditable), un indicateur « groupe de 3 » (WS2811
12 V). Au moins : WS2812B, WS2811 12 V, WS2815, SK6812 RGBW, APA102/SK9822, analogique RGB et CCT.

**Catalogue des cartes** (`outils_wled/outils/configurateur/cartes.json`, tenu à la main, choix du constructeur) :
env, sorties LED et GPIO, courant maximal de la carte, taille de flash, chacun avec sa source
(`outils_docs/materiel/CONTROLEURS_LED_WLED.md`). Valeur inconnue (fusible du SLWF-03, courant du N16R8 générique,
flash du SLWF-03) : l'outil **avertit** et n'en tire aucune limite, il ne bloque pas.

**Calculs** :
- courant max = nombre de LED (ou groupes) × courant par LED ; puissance = courant × tension ;
- alimentation conseillée = puissance × 1,2 (marge de 20 %, valeur réglable) ; alerte si la marge est sous ce seuil ;
- limite ABL proposée = min(alimentation × 0,9, limite de la carte) en mA. Dans ce fork l'ABL est **par sortie**
  (`ledma` et `maxpwr` par bus, `wled00/cfg.cpp:252-253`, `maxpwr` global en repli) : la limite totale est répartie
  entre les sorties au prorata de leur nombre de LED (choix du constructeur), et le corps `/json/cfg` porte le
  `maxpwr` de chaque bus ;
- chute de tension : avertissement et point d'injection conseillé au-delà d'une longueur seuil par tension
  (valeurs de départ dans le catalogue, réglables) ;
- courant simulé = moyenne sur quelques secondes de la somme des canaux rendus par le moteur WASM, ramenée au
  courant par LED (même principe que l'estimation de WLED, `BusManager::currentMilliamps`).

**Simulation** : moteur d'effets compilé en WebAssembly (6.5), une image par trame dessinée dans un `<canvas>` selon
la disposition. Mode « Effets WLED » (effet, palette, vitesse, intensité par segment) et mode « Image TV » (imitation
d'Hyperion : couleurs moyennes des bords d'une image de test, envoyées aux LED du cadre). RGBW : le blanc est rendu à
part (halo blanc superposé).

**Hyperion** : la carte affiche la disposition à recopier (LED par côté, départ, sens) et règle côté WLED la
réception temps réel (DDP, délai de reprise des effets).

**Sorties** :
1. *Envoyer au module* : sauvegarde de `cfg.json` et `presets.json` (6.7), puis `POST /json/cfg` (bus LED : type,
   broches, nombre, ordre des couleurs ; ABL ; temps réel) et `POST /json/state` (segments, effets). Diff montré
   avant envoi.
2. *Enregistrer* : `outils_wled/projets/<nom>.json` (toutes les entrées ci-dessus + segments + effets, et la liste
   des **ambiances** : une ambiance = un nom + l'état des segments réglé dans le simulateur, bouton « Garder comme
   ambiance » ; choix du constructeur).
3. *Créer les presets* : `presets.json` généré (un preset « Hyperion » pour les Ambilight, un par ambiance),
   téléchargé ou envoyé par `/upload`. Politique d'écriture : fusion, voir 6.11.

### 6.5 Moteur d'effets WebAssembly

- Méthode reprise de Roofline (`rschuetzler/roofline`, `packages/fx-wasm/build.sh`, licence EUPL-1.2 comme WLED,
  dernier push vu le 2026-12-05) : compiler `wled00/FX.cpp`, `FX_fcn.cpp`, `FX_2Dfcn.cpp`, `FXparticleSystem.cpp`,
  `colors.cpp`, `palettes.cpp`, `wled_math.cpp`, `util.cpp`, `fontmanager.cpp`,
  `wled00/src/dependencies/fastled_slim/fastled_slim.cpp`, `wled00/src/dependencies/time/Time.cpp` et
  `DateStrings.cpp` de **ce dépôt** (17.0.0-dev, pas un sous-module), avec une couche `shim/` qui remplace les
  en-têtes Arduino/ESP et une `glue.cpp` qui expose `init`, `segments`, `tick`, `mode_data`, `mode_count`, etc.
- **Le moteur commence par un essai** (choix du constructeur) : récupérer le `shim/` et la `glue.cpp` de Roofline au
  commit le plus récent, les compiler contre ce fork. Critère d'abandon : si après une journée de travail la
  compilation ou le rendu d'un effet simple (Solid, Rainbow) ne marche pas, s'arrêter et revenir vers
  l'utilisateur avec le bilan ; aucun repli n'est décidé à l'avance (B et C ont été écartés). Le reste du projet
  (lots 1 à 4) ne dépend pas du moteur.
- **Un seul moteur générique** (choix du constructeur) : les trois envs ne posent ni `WLED_DISABLE_2D` ni
  `WLED_DISABLE_PARTICLESYSTEM*` (vérifié dans `platformio.ini` et `platformio_wled_cenv.ini`), donc un même jeu
  d'effets. Si un env venait à en poser, le moteur serait recompilé avec les mêmes defines (lus par
  `pio project config`).
- **Effets 2D** : masqués dans le configurateur (matrices hors périmètre), listés à part pour mémoire.
- **Effets sonores** (usermod audioreactive absent du moteur) : affichés et simulés avec un signal sonore synthétique
  (battement réglable), signalés « son simulé » (choix du constructeur).
- Compilation par `em++` dans l'image Docker `emscripten/emsdk` épinglée par empreinte ; Docker est installé sur le
  poste. Sortie `fx_wasm/dist/wled-fx.mjs` + `.wasm`, ignorée par git, reconstruite par une commande unique
  (script PowerShell) et par l'outil build (case « Reconstruire le simulateur »).
- Liste des effets, noms et paramètres lus depuis le moteur (`mode_data`), jamais recopiés à la main.
- Reprise du shim et de la glue Roofline : à adapter à la version de ce fork ; respecter l'EUPL-1.2 (mention et
  licence dans `fx_wasm/`).

### 6.6 Contrôle des LED (maquette `apercu-controle.png`)

Choix du module ; marche/arrêt, luminosité générale ; par segment : on/off, effet, palette, vitesse, intensité,
couleur (`/json/state`) ; aperçu en direct (`/json/live`, rafraîchi) ; consommation mesurée (`pwr`, `maxpwr`) ;
bandeau quand Hyperion envoie un flux (`/json/info` : temps réel actif) avec « Couper le temps réel » ; presets du
module ; lien vers l'interface WLED du module ; redémarrage. Les appels partent de la page vers le module (CORS
ouvert).

### 6.7 Compilation, téléversement et sauvegardes (maquette `apercu-build.png`)

- Liste des envs de `platformio_wled_cenv.ini`, avec module associé (`modules.json`) et cible : réseau (IP détectée)
  ou port COM (liste pyserial, ou `serial.tools.list_ports` du penv).
- Actions dans l'ordre, par env : compiler → sauvegarder `cfg.json` + `presets.json` (si module joignable) →
  téléverser → vérifier. Un échec arrête l'env, les suivants continuent.
- Vérification (corrigée après relevé du firmware) : `ver` vient de `package.json` et ne change pas d'un build à
  l'autre, il ne prouve rien. La preuve est un module vu muet puis revenu avec un `uptime` plus petit qu'avant l'envoi
  (augmenté du temps écoulé), et un `release` égal à celui du binaire. Après un effacement, rien n'est vérifié.
- Compiler / téléverser par câble : `pio run -e <env>` si « compiler » est coché, puis `pio run -e <env> -t
  upload|erase_upload --upload-port COMx` (sans `nobuild`, qui fait perdre à write-flash ses adresses et ses images
  annexes avec la plateforme tasmota 2026.05.50). Sans « compiler », l'envoi reconstruit lui-même ce qui est périmé :
  un `pio run` de moins (coût fixe de 160 à 210 s mesuré le 2026-12-12), pas de bilan RAM/flash. Par le réseau, la
  compilation précède toujours l'envoi. Lancé avec `subprocess` sans passer par Git Bash (environnement sans
  `MSYSTEM`) ; suivi en direct, RAM/flash lus dans la sortie.
- Téléverser par le réseau : `POST /update` multipart (`firmware.bin`), envoi par morceaux (`http.client`, comme
  `build_ota_http.py::_poste` côté Tasmota), attente du retour, vérification de la version.
- Le module refuse un firmware dont le nom de release diffère du sien (`wled00/wled_metadata.cpp:157-162`,
  « Firmware release name mismatch »). Les envs du fork héritent de `WLED_RELEASE_NAME` (`ESP32`,
  `ESP32-S3_16MB_opi`) ; le firmware d'usine d'une carte achetée peut en porter un autre. Règle (choix du
  constructeur) : **premier flash d'une carte neuve par câble** ; si le réseau renvoie ce refus, l'outil l'affiche
  tel quel et propose de forcer (`skipValidation=1`, `wled00/ota_update.cpp:248`) seulement après confirmation.
- Modules protégés (corrigé après relevé du firmware) : `settingsPIN` conditionne `POST /json[/cfg]`,
  `POST /upload`, `/edit` et `POST /update` ; `GET /cfg.json`, `GET /presets.json` et `GET /json/cfg` restent
  lisibles sans PIN (la sauvegarde n'en a pas besoin). Le PIN est global au module et se reverrouille au démarrage.
  `otaLock` et `otaSameSubnet` peuvent refuser la mise à jour. La page porte un champ PIN (`type=password`) envoyé
  avec le lancement ou la restauration, vidé ensuite, jamais écrit dans un fichier, un journal ni le navigateur ;
  l'outil affiche le motif d'un refus d'OTA.
- « Effacer puis téléverser » : câble seulement (`-t erase_upload`).
- Arrêt après l'env en cours, arrêt immédiat (avertissement : module à moitié flashé).
- Sauvegardes (corrigé : rangées par env, unique par module dans `modules.json`, et non par nom de module) :
  `outils_wled/sauvegardes/<env>/<AAAAMMJJ-HHMMSS>_<origine>_cfg.json` et `_presets.json`, origine `manuelle`,
  `avant-flash` ou `avant-restauration`, lues par `/cfg.json` et `/presets.json` du module ; onglet « Sauvegarde
  configuration » pour les lister, comparer et restaurer (`/upload`). `cfg.json` ne contient ni les mots de passe
  (Wi-Fi, MQTT, OTA, dans `wsec.json` que le module ne sert pas) ni le PIN : une restauration ne les rétablit pas.

### 6.8 Mémoire et partitions (maquette `apercu-partitions.png`)

- Env choisi → table actuelle (`board_build.partitions` résolu par `pio project config`) ; point de départ possible :
  une des tables `tools/*.csv` de WLED ; import/export CSV.
- Barre d'occupation, table modifiable (taille de app0/app1, FS, coredump) ; « Analyser le dernier build » (taille
  du `firmware.bin`) ; « Lire sur le module » (`/json/info` : FS utilisé/total).
- Contrôles : alignement 64 Ko des partitions app ; app0 = app1 (sinon plus de mise à jour réseau) ; firmware <
  partition app ; fin de table ≤ taille de flash de l'env.
- Écriture après diff : `tools/partitions_perso/<env>.csv` + ligne `board_build.partitions` de l'env dans
  `platformio_wled_cenv.ini`. Avertissement : nouvelle table = téléversement par câble et FS effacé ; l'outil
  sauvegarde puis restaure `cfg.json` / `presets.json`.

### 6.9 Sécurité

Reprise de `acces_web.py` : comme Tasmota, ouvert au réseau par défaut (0.0.0.0) avec jeton et cookie pour tout
client distant, `--local` pour n'écouter que sur 127.0.0.1 (décision du 2026-12-08) ; contrôle
d'origine et d'en-tête Host ; aucun secret dans les fichiers suivis (le mot de passe OTA éventuel de WLED reste dans
`wled00/my_config_secrets.h` ou est demandé dans la page sans être enregistré).

### 6.10 Tests

Convention Tasmota : `outils_wled/tests/test_*.py` autonomes, `verifie()`, sortie 0 si vert, lancés avec le Python
du penv. À couvrir au minimum : `valide()` du registre ; calculs d'alimentation ; génération `presets.json` et du
corps `/json/cfg` ; parseur/contrôles de table de partitions ; fusion liste + détection ; multipart `/update` contre
un faux module (serveur local qui imite `/json/info`, `/update`, `/upload`). Moteur WASM : test Node qui charge le
module, rend N trames d'un effet et vérifie que les LED changent.

### 6.11 Écriture de presets.json : fusion (décision de l'utilisateur)

`/upload` remplace tout `presets.json` du module. L'outil **fusionne** :
1. lire `/presets.json` du module (et le sauvegarder, 6.7) ;
2. garder tels quels les presets que l'outil n'a pas créés ;
3. remplacer ou ajouter les siens, reconnus par leur nom : « Hyperion » et les noms des ambiances du projet ;
   un preset nouveau prend le premier numéro libre (1 à 250), un preset existant garde son numéro ;
4. montrer le diff (ajoutés, modifiés, conservés), puis envoyer le fichier fusionné par `/upload` après accord.

Un preset créé à la main sur le module avec un nom réservé (« Hyperion » ou celui d'une ambiance) serait remplacé :
le diff le signale.

### 6.12 Validation sans module

Aucun module WLED n'est encore installé. Tout se valide d'abord contre un **faux module** local (serveur Python qui
imite `/json/info`, `/json/state`, `/json/cfg`, `/json/live`, `/update`, `/upload`, `/presets.json`, `/cfg.json`,
le PIN et le refus de release). Les essais sur un vrai module sont une étape de recette à part, à la livraison des
cartes.

## 7. Ordre de réalisation

1. Socle de l'annuaire + tâche VS Code + `modules.json` + détection.
2. Compilation et téléversement + sauvegardes.
3. Mémoire et partitions.
4. Contrôle des LED.
5. Moteur WASM, puis configurateur et simulateur.

## 8. Laissé au constructeur

Découpage exact des fichiers ; noms des fonctions ; détails de mise en page au-delà des maquettes ; format exact des
projets ; valeurs par défaut du catalogue (à documenter avec leur source) ; mécanisme d'imitation d'Hyperion.
