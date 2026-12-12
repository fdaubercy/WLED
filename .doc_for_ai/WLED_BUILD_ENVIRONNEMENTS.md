# WLED : chaîne de build, environnements PlatformIO, defines de compilation

Vérifié sur le commit 54ad04bd (branche main, WLED 17.0.0-devV5 d'après `package.json`), le 2026-12-06. Les numéros de ligne en dépendent : les revérifier après un pull. Les numéros de `platformio.ini` sont ceux du commit : l'arbre de travail du 2026-12-06 ajoute une ligne en `:54` (non commitée), donc tout ce qui suit est décalé de +1 dans le fichier actuel. Les chemins sont relatifs à la racine du dépôt WLED. `AGENTS.md`, `.github/copilot-instructions.md`, `.github/agent-build.instructions.md` et `docs/*.instructions.md` restent la référence amont (style C++, PR, sécurité) : cette fiche ne les recopie pas, elle note ce qu'ils ne disent pas et les endroits où le code les contredit.

Sources : `platformio.ini`, `platformio_override.sample.ini`, `platformio_override.ini`, `platformio_wled_cenv.ini` et `wled00/my_config.h` (perso, section 5), `pio-scripts/*.py`, `tools/cdata.js`, `package.json`, `wled00/const.h`, `wled00/wled.h`, `wled00/cfg.cpp`, `outils_docs/environnement/VIGILANCES_BUILD.md`.

## 1. Ordre réel d'un build

1. Node 20 ou plus : `.nvmrc` vaut 20.18, `package.json:31-33` exige `>=20.0.0`. PlatformIO : `requirements.in` demande `platformio>=6.1.19`.
2. `npm ci` puis `npm run build` (`package.json:11` : `node tools/cdata.js`). Génère les en-têtes `wled00/html_*.h` et `wled00/js_*.h` (section 2).
3. `pio run -e <env>`. Avant la compilation, PlatformIO exécute les scripts `pre:` de `[scripts_defaults]` (`platformio.ini:116-127`) : `set_metadata.py`, `user_config_copy.py`, `load_usermods.py`, `build_ui.py`. Après l'édition de liens : `output_bins.py`, `strip-floats.py`, `dynarray.py`, `validate_modules.py`.
4. `build_ui.py:11-16` lance lui-même `npm ci` puis `npm run build` à chaque `pio run` (il abandonne si `node` est absent du PATH, lignes 4-9). L'étape manuelle « `npm ci` une fois » de `outils_docs/environnement/VIGILANCES_BUILD.md` n'est donc pas requise quand Node est dans le PATH. `AGENTS.md:70` impose pourtant `npm ci && npm run build` avant `pio run` : utile pour voir les erreurs Node isolément.
5. Binaire final : `build_output/release/WLED_<version>_<WLED_RELEASE_NAME>.bin` (`pio-scripts/output_bins.py:28`). Sans `WLED_RELEASE_NAME`, `build_output/firmware/<env>.bin` (`:35`). La carte de liens va dans `build_output/map/<env>.map` (`:46`). Une copie gzip n'est faite que pour ESP8266 (`:58-63`). `build_output/` est ignoré par git.

Durées indicatives (`.github/agent-build.instructions.md`) : `npm run build` environ 3 s, `npm test` environ 40 s, `pio run` 5 à 10 min par env (le premier build télécharge les toolchains ; les builds hybrides IDF/Arduino sont plus longs). Ne pas interrompre un build en cours.

## 2. Scripts de `pio-scripts/` (rôle de chacun)

| Script | Phase | Rôle |
|---|---|---|
| `set_metadata.py` | pre | Injecte `WLED_VERSION` (lu dans `package.json`, `:85`) et `WLED_REPO` (déduit du remote git) dans la seule compilation de `wled_metadata.cpp` (`:97-116`) |
| `user_config_copy.py` | pre | Copie `wled00/my_config_sample.h` vers `wled00/my_config.h` si ce dernier manque (`:5-9`) : un `my_config.h` personnalisé n'est donc jamais écrasé |
| `load_usermods.py` | pre | Lit `custom_usermods` (`:106`), les transforme en `lib_deps`, vérifie que chaque usermod est lié directement (section 5) |
| `build_ui.py` | pre | `npm ci` puis `npm run build` (voir ci-dessus) |
| `dynarray.py` | post | Patche le script d'édition de liens (`sections.ld`) pour garder la section `.dynarray.*` : c'est ce qui fait fonctionner `REGISTER_USERMOD` |
| `strip-floats.py` | post | Retire `-u _printf_float` et `-u _scanf_float` de `LINKFLAGS` (`:9-10`) |
| `output_bins.py` | post | Copie le `.bin` et la carte de liens dans `build_output/` |
| `validate_modules.py` | post | Lit l'ELF avec `readelf` et échoue (`Exit(1)`) si un usermod demandé n'a aucun symbole dans le binaire : `ERROR: No symbols from [...] found in linked output!` (`validate_modules.py:169-175`) |
| `fastled_cxx_workaround.py`, `obj-dump.py` | inactifs | Commentés dans la liste (`platformio.ini:125`, `:127`) |

## 3. Interface web (`tools/cdata.js`)

- Sorties (`cdata.js:29`) : `html_ui.h`, `html_pixart.h`, `html_cpal.h`, `html_edit.h`, `html_pxmagic.h`, `html_pixelforge.h`, `html_settings.h`, `html_other.h`, `js_iro.h`, `js_omggif.h`. Tous sont ignorés par git (`.gitignore`) et ne se modifient jamais à la main (`AGENTS.md:237`).
- Traitement : inline des ressources, minification, gzip niveau maximal (`cdata.js:150-151`, `:172`), puis tableau C `PROGMEM`.
- Pas de rebuild si rien n'a changé : `isAlreadyBuilt()` (`cdata.js:226-240`) compare les dates des fichiers de `wled00/data`, de `package.json` et de `cdata.js` à la plus ancienne des sorties. Forcer : `npm run build -- -f` (ou `--force`, `cdata.js:249`).
- `npm run dev` : mode surveillance avec nodemon (`package.json:13`).
- `npm test` lance `node --test` (`package.json:12`). Le seul fichier de test est `tools/cdata-test.js` : il vérifie la logique de rebuild de `cdata.js` (fichier manquant, `-f`, fichier modifié). Aucun test C++ : le firmware est validé par compilation (`AGENTS.md:83-84`).
- Détails d'écriture de l'interface : voir `WLED_WEBUI_CONVENTIONS.md`.

## 4. Structure de `platformio.ini`

Héritage, du général au particulier :

```text
[env] (132)                      framework arduino, libs communes (147-154)
 +- [esp8266] (160)              plateforme espressif8266
 +- [esp32_all_variants] (262)   AsyncTCP, AnimatedGIF, GifDecoder, flags GIF/async
     +- [esp32_idf_V4] (294)     branche "ancienne" (IDF 4.4)
     +- [esp32_idf_V5] (324)     branche par défaut (IDF 5.5)
         +- [esp32] (273), [esp32s2] (365), [esp32c3] (385), [esp32s3] (405),
            [esp32c5] (426), [esp32c6] (451), [esp32p4] (478)
             +- [env:...] : une carte ou une variante
```

Points de repère :
- `[platformio]` (`:4-53`) : `default_envs` (liste CI), `src_dir = ./wled00`, `data_dir = ./wled00/data`, `build_cache_dir = ~/.buildcache`, `extra_configs = platformio_override.ini, platformio_release.ini` (au commit 54ad04bd : deux fichiers ignorés par git ; la ligne de `platformio_wled_cenv.ini` s'y ajoute dans l'arbre de travail, section 5).
- `[common]` (`:55-114`) : `build_flags` partagés (`-D WLED_USE_MY_CONFIG` en `:102`, flags IR, MQTT, BearSSL), `default_usermods = audioreactive_v1` (`:112`).
- `[env]` (`:132-137`) : `board_build.flash_mode = dout`, `monitor_speed = 115200`, `upload_speed = 115200` (surchargés par chaque famille).
- `custom_usermods` : `[esp32c5]`, `[esp32c6]` et `[esp32p4]` le posent eux-mêmes (`:431`, `:458`, `:486`) ; pour les autres familles, chaque env l'écrit, en général `${common.default_usermods}`.

### Plateformes et versions épinglées

| Cible | Plateforme | Ligne |
|---|---|---|
| ESP32 / S2 / S3 / C3 / C5 / C6 (défaut V5) | `tasmota/platform-espressif32` release `2026.05.50` (Arduino Core 3.3.8.260506, IDF 5.5.4.260407) | `platformio.ini:325-326` |
| Variante optionnelle V5 | `pioarduino` `55.03.39` (environ 300 Ko de flash en plus, d'après le commentaire) | `:329-331` |
| ESP32 en V4 (`esp32dev_V4`, `esp32_eth_V4`, pour vérifier la compilation) | `tasmota` `2024.06.00` (Core 2.0.18, IDF 4.4.8) | `:299` |
| ESP32-P4 | `pioarduino` `55.03.37` (le commentaire explique que les anciens frameworks gèrent mal le P4) | `:483-484` |
| ESP8266 | `espressif8266@4.2.1` (`arduino_core_3_1_2`) ; variantes `_compat` en `4.2.0` | `:173`, `:180`, `:246` |

Les versions de la plateforme `2026.05.50` ont été relues dans `<core_dir>/platforms/espressif32/platform.json:21,36,42` (installation dans `C:/Users/fdaub/.platformio-wled`, observée le 2026-12-06).

### Familles d'envs (liste des noms exacts dans `platformio.ini`)

| Famille | Envs | Lignes |
|---|---|---|
| ESP8266 | `nodemcuv2`, `esp8266_2m`, `esp01_1m_full` ; suffixes `_compat`, `_160`, `_min` | 641-751 |
| ESP32 classique | `esp32dev`, `esp32dev_debug`, `esp32dev_8M`, `esp32dev_16M`, `esp32_eth`, `esp32_wrover` (PSRAM, `DATA_PINS=25`) | 770-884 |
| ESP32 V4 (vérification seulement) | `esp32dev_V4`, `esp32_eth_V4` | 753-851 |
| S2 | `lolin_s2_mini` | 1048-1070 |
| C3 | `esp32c3dev`, `esp32c3dev_qio` | 886-903 |
| C5 / C6 / P4 | `esp32c5dev*`, `esp32c6dev_*`, `esp32p4_16MB`, `esp32p4_32MB` (expérimentaux) | 515-640 |
| S3 | `esp32s3dev_16MB_opi`, `esp32s3dev_8MB_opi`, `esp32s3dev_8MB_qspi`, `esp32s3dev_8MB_none`, `esp32S3_wroom2`, `esp32S3_wroom2_32MB`, `esp32s3_4M_qspi`, `esp32s3_4M_none` | 905-1045 |
| Tous les usermods | `usermods` (`custom_usermods = *`), `usermods_P4` | 1072-1083 |
| HUB75 | `[hub75]` puis `esp32dev_hub75*`, `esp32s3dev_*_hub75`, `adafruit_matrixportal_esp32s3`, `waveshare_esp32s3_32MB_hub75` | 1090-1194 |

### Cas ESP32-S3

`[esp32s3]` (`:405-424`) pose `ARDUINO_ARCH_ESP32S3`, `CONFIG_IDF_TARGET_ESP32S3=1`, `board_build.partitions` en 8 Mo par défaut et `upload_speed = 921600`. La mémoire se choisit par `board_build.arduino.memory_type` :

| Valeur | Sens (commentaires `platformio.ini`) | Envs |
|---|---|---|
| `qio_opi` | flash quad, PSRAM octale | `esp32s3dev_16MB_opi`, `esp32s3dev_8MB_opi` |
| `qio_qspi` | flash quad, PSRAM quad | `esp32s3dev_8MB_qspi` |
| `opi_opi` | flash et PSRAM octales (carte `esp32s3camlcd`) | `esp32S3_wroom2*` |

`esp32s3dev_16MB_opi` (`:905-926`) : `board = esp32-s3-devkitc-1`, `qio_opi`, `board_build.partitions = ${esp32.extreme_partitions}`, `flash_size = 16MB`, `f_flash = 80000000L`, `flash_mode = qio`, `-D ARDUINO_USB_CDC_ON_BOOT=1` (l'USB natif est la console), `-DBOARD_HAS_PSRAM`, `-D WLED_WATCHDOG_TIMEOUT=0`, `-D WLED_RELEASE_NAME=\"ESP32-S3_16MB_opi\"`, `custom_usermods = ${common.default_usermods}`.

### Partitions (`tools/*.csv`, référencées en `platformio.ini:282-287`)

| Clé `[esp32]` | Fichier | Applications (x2) | FS (spiffs) | Usage |
|---|---|---|---|---|
| `tiny_partitions` | `WLED_ESP32_2MB_noOTA.csv` | 1536K (un seul) | 384K | 2 Mo sans OTA |
| `default_partitions` | `WLED_ESP32_4MB_1MB_FS.csv` | 0x180000 | 0xF0000 | 4 Mo, défaut |
| `extended_partitions` | `WLED_ESP32_4MB_700k_FS.csv` | non relevé | non relevé | `esp32_wrover` |
| `big_partitions` | `WLED_ESP32_4MB_256KB_FS.csv` | 0x1D0000 | 0x40000 | 4 Mo, gros firmware |
| `large_partitions` | `WLED_ESP32_8MB.csv` | 0x200000 | 0x3E0000 | 8 Mo, défaut S3 |
| `extreme_partitions` | `WLED_ESP32_16MB_9MB_FS.csv` | 0x300000 | 0x9E0000 (environ 9,9 Mio) | 16 Mo |

Toutes les tables ont `nvs`, `otadata` et `spiffs`. Un `coredump` de 64K figure dans les tables 8 Mo, 16 Mo, 32 Mo et `4MB_256KB_FS` (commentaire « coredump support », `platformio.ini:285`), pas dans `2MB_noOTA` ni `4MB_1MB_FS`. `WLED_ESP32_32MB.csv` (apps 0x300000, FS 0x19E0000) sert `esp32S3_wroom2_32MB`.

## 5. Configuration personnelle : override, envs du fork, `my_config.h`

Au commit 54ad04bd, deux mécanismes amont : `platformio_override.ini` (lu via `extra_configs`, `platformio.ini:51-53`, ignoré par git dans l'amont ; dans ce fork, suivi depuis le 2026-12-07 par décision de l'utilisateur, sans secret, jamais dans une PR amont d'après `AGENTS.md:336`) et `wled00/my_config.h` (copié depuis `my_config_sample.h` par `user_config_copy.py` si absent, ignoré par git). `platformio_override.sample.ini` donne des modèles à copier. Un env peut hériter : `extends = env:esp32s3dev_16MB_opi` ne redéfinit que les clés listées, tout le reste (flags, `custom_usermods`, partitions) est hérité. `default_envs` de `[platformio]` dans l'override désigne l'env construit par un simple `pio run` (`sample.ini:8`).

Réorganisation du fork en cours, relevée dans l'arbre de travail le 2026-12-06 et non commitée (relire `git status` avant de s'y fier) :

| Fichier | Rôle | État git observé |
|---|---|---|
| `platformio.ini:54` | une ligne ajoutée à `extra_configs` : `platformio_wled_cenv.ini` (décale d'une ligne tout ce qui suit dans cette fiche : voir l'en-tête) | modifié |
| `platformio_wled_cenv.ini` | envs personnels, un par carte : `wled-s3-N16R8` (hérite de `env:esp32s3dev_16MB_opi`, COM11, `monitor_speed` 115200, ajoute `-D WLED_CARTE_S3_N16R8`), `wled-waveshare-s3-rs485` (hérite du même, ajoute `-D WLED_CARTE_WAVESHARE_S3_RS485`), `wled-esp32-cuisine` (hérite de `env:esp32dev`, ajoute `-D WLED_CARTE_ESP32_CUISINE`, module LEDs de Cuisine), `wled-esp32-tv` (hérite de `env:esp32dev`, ajoute `-D WLED_CARTE_ESP32_TV`, module actuel de l'Ambilight TV, avant la carte Waveshare) | suivi (à commiter) |
| `platformio_override.ini` | réglages du poste : `default_envs = wled-s3-N16R8` et `core_dir = C:/Users/fdaub/.platformio-wled` | suivi depuis le 2026-12-07, sans secret (contient un chemin propre au poste, `core_dir`) |
| `wled00/my_config.h` | une section `#if defined(WLED_CARTE_<NOM>)` par carte, avec `DATA_PINS`, `BTNPIN`, `BTNTYPE`, `IRPIN`, `IRTYPE`, `SR_DMTYPE`, `I2S_*` ; inclut `my_config_secrets.h` s'il existe | suivi (à commiter), plus ignoré |
| `.gitignore` | ignore désormais `wled00/my_config_secrets.h` (pour `CLIENT_SSID`, `CLIENT_PASS`, `DEFAULT_OTA_PASS`) et `.claude/settings.local.json` ; `.claude/` devient suivi | modifié |

Mécanique vérifiée dans le code : `-DWLED_USE_MY_CONFIG` est posé par `[common]` (`platformio.ini:102`), `wled.h:127-129` inclut alors `my_config.h`, et ce `#include` précède `#include "const.h"` (`wled.h:198`) : dans `my_config.h`, écrire les types en valeur numérique (`TYPE_*` et `BTN_TYPE_*` n'existent pas encore). Les `#define` de `my_config.h` agissent comme des `-D` : `cfg.cpp:10-24` et `wled.h` testent `#ifndef`. Ils ne valent qu'au premier démarrage (tableau des defines, section 6). Un env hérité garde `WLED_RELEASE_NAME="ESP32-S3_16MB_opi"` (binaire `WLED_17.0.0-devV5_ESP32-S3_16MB_opi.bin`), `audioreactive_v1`, la table 16 Mo et `ARDUINO_USB_CDC_ON_BOOT=1`. `build_flags` redéfini dans un env enfant remplace celui du parent : `wled-waveshare-s3-rs485` ré-inclut `${env:esp32s3dev_16MB_opi.build_flags}` (même motif en `sample.ini:276-279`).

### Forme de `custom_usermods`

- C'est une clé de l'env, pas un flag (`sample.ini:40-43`). Ajouter aux défauts : `custom_usermods = ${env:esp32dev.custom_usermods} Temperature`.
- Un nom nu est résolu dans `usermods/` par trois essais : `<nom>`, `<nom>_v2`, `usermod_v2_<nom>` (`load_usermods.py:13-26`). `*` prend tous les dossiers de `usermods/` qui contiennent `library.json` et pas de fichier `usermods.ignore` (`:129-133`).
- Une URL git, une entrée `owner/Nom @ version` ou `Nom = url` passe telle quelle dans `lib_deps` (`:42-55` pour la détection, `:114-122` pour le passage). Modèle : `sample.ini:541-550`.
- Obligatoire : `"build": {"libArchive": false}` dans le `library.json` du usermod, sinon `ERROR: libArchive=false is missing` et arrêt (`load_usermods.py:191-203`).

## 6. Defines de compilation utiles (vérifiés dans le code)

Syntaxe : `-D NOM=valeur` dans `build_flags`. Une chaîne se protège avec `\"` : `-D WLED_RELEASE_NAME=\"MonNom\"`. Pour redéfinir un define déjà posé par l'env parent, le retirer d'abord par `build_unflags` (modèle `sample.ini:276-279`).

| Define | Effet et source |
|---|---|
| `WLED_RELEASE_NAME` | Nom de version ; défaut `"Custom"` avec `#warning` (`wled_metadata.cpp:13-16`) ; au plus 48 octets (`:26`) ; nomme le `.bin` |
| `DATA_PINS`, `LED_TYPES`, `PIXEL_COUNTS`, `DEFAULT_LED_COLOR_ORDER` | Défauts de la sortie LED au premier démarrage (`cfg.cpp:10-24`, `:304-306`). Ignorés dès que `cfg.json` contient `hw.led.ins` (`cfg.cpp:228`, `:298`) : changer le flag après un premier boot ne change rien tant que la config n'est pas réinitialisée |
| `LEDPIN` | Aucun fichier de `wled00/` ni `usermods/` ne le lit (recherche `grep -w`). Il traîne dans des envs (`platformio.ini:988`, `:1007`, `:1191`) : utiliser `DATA_PINS` |
| `BTNPIN`, `BTNTYPE`, `RLYPIN`, `RLYMDE`, `RLYODRAIN`, `IRPIN`, `IRTYPE` | Défauts bouton, relais, IR (`wled.h:299-328`). `BTNPIN` vaut 0 par défaut, `RLYPIN` -1, `IRPIN` -1 |
| `I2CSDAPIN`, `I2CSCLPIN`, `SPIMOSIPIN`, `SPISCLKPIN`, `SPIMISOPIN` | Initialisent les bus globaux (`wled.h:815-830`) ; `HW_PIN_SCL/SDA/CLOCKSPI/DATASPI/MISOSPI` ne font qu'informer l'interface et les usermods (`const.h:762-815`, `sample.ini:192-200`) |
| `STATUSLED` | Active la LED d'état (`wled.h:776`) |
| `ABL_MILLIAMPS_DEFAULT`, `LED_MILLIAMPS_DEFAULT` | Limite de courant par défaut 850 mA, courant par LED 55 mA (`const.h:652-663`) ; 0 désactive la limite ; moins de 250 est relevé à 250 |
| `MAX_LEDS`, `MAX_LED_MEMORY`, `MAX_LEDS_PER_BUS` | Plafonds ; S3 : 16384 LED, 192 Kio, 2048 par bus (`const.h:598-633`) |
| `WLED_MAX_DIGITAL_CHANNELS` | Seul plafond de bus encore pris en compte en `-D` sur ESP32, avec un `#warning` (`const.h:142-146`) |
| `WLED_MAX_BUSSES` | Sans effet : `const.h:150-154` fait `#undef` puis redéfinit en `constexpr` (RMT + parallèle + bit-bang + canaux analogiques, au plus 32). Le modèle `sample.ini:78-81` est périmé sur ce point |
| `WLED_MAX_ANALOG_CHANNELS` | Idem sur ESP32 : `#undef` puis `constexpr` (`const.h:79-82`). Sur ESP8266 les lignes 66 et 70 définissent sans garde : non tracé |
| `WLED_MAX_BUTTONS` | Défaut 32 (ESP32) ou 10 (ESP8266), minimum 2 (`const.h:167-178`) |
| `WLED_MAX_USERMODS` | Défini en `const.h:57-63` mais plus consommé (l'enregistrement passe par `dynarray`, `fcn_declare.h:430`) : il ne limite rien |
| `WLED_DISABLE_*` / `WLED_ENABLE_*` | Noms exacts imposés (une faute est ignorée en silence) : `.github/copilot-instructions.md:116-117` |
| `WLED_DEBUG`, `WLED_DEBUG_HOST`, `WLED_DEBUG_PORT`, `WLED_DEBUG_BUS` | Sortie diagnostic sur `Serial`, ou réseau si `WLED_DEBUG_HOST` (`bus_manager.h:36-47`, `wled.h:857-863`). `esp32dev_debug` (`platformio.ini:784-802`) est le modèle : ajoute `-g3 -ggdb -fno-lto` et retire `-flto` |
| `WLED_WATCHDOG_TIMEOUT` | Défaut 0 (désactivé) (`wled.h:63-67`) ; les envs S3 le posent aussi à 0 |
| `WLED_DISABLE_BROWNOUT_DET` | Désactive la détection de sous-tension ESP32 (`wled.cpp:17`, `:390`, `:655`) |
| `WLED_USE_ETHERNET`, `WLED_ETH_DEFAULT` | Ethernet ESP32 (`wled.h:372-374`) ; avec Ethernet `DEFAULT_LED_PIN` passe à 4 (`const.h:747-749`) |
| `WLED_ENABLE_DMX` | Sortie DMX (`wled.h:43` commenté par défaut) ; fait passer `DEFAULT_LED_PIN` à 1 sur ESP8266/C3/C5/C6/P4 et réserve GPIO2 pour l'interface (`const.h:740-742`, `xml.cpp:124-128`) |
| `WLED_ENABLE_DMX_INPUT` | Posé par `[esp32_idf_V5]` (`:345`) ; retiré pour C5, C6, P4 par `build_unflags` |
| `WLED_PIXELBUS_16PARALLEL` | Passe les canaux parallèles de 8 à 16 sur ESP32, S2, S3 (`const.h:90`, `:104`, `:113`) |
| `WLED_USE_SHARED_RMT` | Posé par `[esp32_idf_V5]` (`:341`) |
| `WLED_USE_MY_CONFIG` | Posé par `[common]` (`:102`) : `wled.h:127-129` inclut alors `wled00/my_config.h` (modèle : `my_config_sample.h:19-26` avec `CLIENT_SSID`, `CLIENT_PASS`, `MAX_LEDS`, `MDNS_NAME`) ; usage par carte dans ce fork : section 5 |

Variantes S3 déjà posées par les envs : `ARDUINO_USB_CDC_ON_BOOT` (1 pour les envs `opi`, 0 pour `esp32S3_wroom2`), `BOARD_HAS_PSRAM`, `LOLIN_WIFI_FIX` (`esp32s3_4M_*`).

## 7. Vigilances (constats déjà faits)

### Compiler depuis PowerShell, pas depuis Git Bash

Constat de `outils_docs/environnement/VIGILANCES_BUILD.md` (diagnostic du 2026-12-06) : la plateforme installe le toolchain par `idf_tools.py` (`platform.py:467` définit `_run_idf_tools_install`, appelée en `:566`) et ce script refuse de tourner sous MSYS/MinGW (`packages/tool-esp_install/tools/idf_tools.py:3978`, message `MSys/Mingw is not supported`). Sous Git Bash le paquet `packages/toolchain-xtensa-esp-elf` reste une coquille sans `bin/`, d'où `'xtensa-esp32s3-elf-g++' n'est pas reconnu`. Lancer `pio run` depuis PowerShell ou le terminal PowerShell de VS Code. Les commandes de réparation sont dans le fichier de vigilances. L'outil `Bash` d'un agent tourne sous Git Bash : y lancer `pio run` est donc à éviter, utiliser l'outil PowerShell.

### Conflit de versions de toolchain avec le dépôt Tasmota

Détail : `outils_docs/environnement/VIGILANCES_BUILD.md`. Le conflit de versions est réel mais n'était pas la cause bloquante ci-dessus. Mécanisme vérifié :
- La plateforme lit le dossier d'outils dans le `core_dir` du projet : `platform.py:120-123` (`IDF_TOOLS_PATH = PROJECT_CORE_DIR`).
- Sans `core_dir`, WLED et Tasmota partagent `~/.platformio`. `platform.json:44-48` de la plateforme WLED attend `toolchain-xtensa-esp-elf` en `15.2.0+20251204`, alors que `~/.platformio/tools/toolchain-xtensa-esp-elf/package.json:3` indique `15.3.0+20261030` (relevé le 2026-12-06).
- Correction retenue : `core_dir = C:/Users/fdaub/.platformio-wled` dans `platformio_override.ini`. Le premier build y retélécharge plateforme, framework, toolchains et bibliothèques (long).
- Ne pas réinstaller la 15.2.0 dans `~/.platformio/tools` : chaque build Tasmota puis WLED réinstallerait l'autre version.
- Effet de bord à surveiller côté Tasmota : le build raté avait réécrit `~/.platformio/packages/toolchain-xtensa-esp-elf` (coquille sans `bin/`). Remède proposé et non essayé : supprimer ce dossier puis relancer le build Tasmota.
- Le succès d'un build complet avec le `core_dir` séparé n'est pas établi dans cette fiche.

### Lire le résultat d'un build

Juger sur la ligne `[SUCCESS]` ou `[FAILED]` de PlatformIO. Un `pio run ... | tail` renvoie le code de sortie de `tail`, donc 0 même après un échec. Les messages d'erreur utiles : `'xtensa-esp32s3-elf-g++' n'est pas reconnu` (toolchain absent du `core_dir`), `libArchive=false is missing` (usermod mal déclaré), `No symbols from [...] found in linked output` (usermod demandé mais absent du binaire).

### Passer de Tasmota à WLED sur une S3 N16R8

- Le premier flash USB remplace la table de partitions Tasmota (3,8 Mo d'application, 11,3 Mo de FS) par celle de WLED (`extreme_partitions`, FS d'environ 9,9 Mio) : le système de fichiers Tasmota est perdu. Les valeurs Tasmota viennent de `outils_docs/materiel/CONTROLEURS_LED_WLED.md` (section « Environnement de compilation », vigilances).
- Pas de passage Tasmota vers WLED par OTA : la table de partitions ne change pas (même source).
- `upload_port` et `monitor_port` (COM11) sont ceux des S3 actuelles : une carte neuve aura probablement un autre port.

### Autres pièges relevés dans le code

- `platformio.ini` est sous approbation d'un mainteneur pour une PR amont (`AGENTS.md:335`) : mettre les envs perso dans `platformio_wled_cenv.ini` (fork) ou `platformio_override.ini`.
- `sample.ini:151` écrit `-D DMTYPE=1` pour audioreactive, mais le usermod lit `SR_DMTYPE` (voir `WLED_LED_GPIO_USERMODS.md`).
- `platformio.ini:34` et `:41` listent deux fois `esp32s3_4M_qspi` dans `default_envs` (sans conséquence relevée).
- Règles de contribution amont (`AGENTS.md:24-52`, `:144`) : notice d'accord utilisateur avant d'éditer le dépôt wled/WLED, trailer `Co-authored-by:` sur les commits, marqueurs `// AI: below section was generated by an AI` / `// AI: end` autour du code généré, anglais pour le code et les commits du dépôt amont. Elles visent les contributions à wled/WLED : ce fork est personnel, mais elles décrivent ce qu'attendrait une PR.
