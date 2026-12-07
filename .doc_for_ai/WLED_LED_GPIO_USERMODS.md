# WLED : sorties LED, bus, GPIO réservés, PinManager, usermods, cfg.json et presets

Vérifié sur le commit 54ad04bd (branche main, WLED 17.0.0-devV5), le 2026-12-06. Les numéros de ligne en dépendent : les revérifier après un pull. Chemins relatifs à la racine du dépôt WLED. Pour la compilation et les defines : `WLED_BUILD_ENVIRONNEMENTS.md`. Pour l'interface : `WLED_WEBUI_CONVENTIONS.md`.

Les broches des cartes (Waveshare, SMLIGHT) viennent de `outils_docs/materiel/CONTROLEURS_LED_WLED.md`, qui cite des sources constructeur hors dépôt : elles ne sont pas vérifiables ici et ne sont rappelées qu'à titre d'exemple.

## 1. Du JSON aux pixels

```text
cfg.json (hw.led.ins[])  --deserializeConfig-->  BusConfig (busConfigs)
   --WS2812FX::finalizeInit-->  BusManager::allocateHardware (pilote RMT / parallèle / bit-bang)
   --BusManager::add-->  Bus* (BusDigital, BusPwm, BusOnOff, BusNetwork, BusHub75Matrix, BusPlaceholder)
   --> PixelBusAllocator::create --> pilote WLEDpixelBus (wled00/src/WLEDpixelBus/)
```

- `cfg.cpp:228-297` lit chaque élément de `hw.led.ins` dans un `BusConfig` (`bus_config.h:72`), puis lève `doInitBusses`.
- `FX_fcn.cpp:1332-1404` (`WS2812FX::finalizeInit`) assigne d'abord le pilote de tous les bus numériques (`BusManager::allocateHardware`), puis construit les bus (`BusManager::add`, `bus_manager.cpp:1513`). Un bus qui échoue est remplacé par un `BusPlaceholder` pour conserver sa configuration au redémarrage suivant (`bus_manager.cpp:1553-1558`).
- Classes (`bus_manager.h`) : `Bus` (106), `BusDigital` (235), `BusPwm` (288), `BusOnOff` (317), `BusNetwork` (337), `BusPlaceholder` (370), `BusHub75Matrix` (407), espace de noms `BusManager` (452).
- Le moteur d'impulsions est `wled00/src/WLEDpixelBus/` (RMT, I2S, PARLIO, SPI parallèle, bit-bang, SPI).

## 2. Types de LED (`wled00/const.h:366-422`)

Valeur numérique de `hw.led.ins[].type` (et de `LED_TYPES`) ; nom affiché dans l'interface d'après `bus_manager.cpp:455-476`.

| Valeur | Constante | Nom dans l'UI | Broches |
|---|---|---|---|
| 22 | `TYPE_WS2812_RGB` | WS281x RGB | 1 |
| 24 | `TYPE_WS2811_400KHZ` | 400kHz RGB | 1 |
| 25 | `TYPE_TM1829` | TM1829 RGB | 1 |
| 26 | `TYPE_UCS8903` | UCS8903 RGB (16 bits) | 1 |
| 27 | `TYPE_APA106` | APA106/PL9823 RGB | 1 |
| 33 | `TYPE_TM1914` | TM1914 RGB | 1 |
| 30 | `TYPE_SK6812_RGBW` | SK6812/WS2814 RGBW | 1 |
| 29 | `TYPE_UCS8904` | UCS8904 RGBW | 1 |
| 36 | `TYPE_UCS7604` | UCS7604 RGBW | 1 |
| 31, 35 | `TYPE_TM1814`, `TYPE_TM1815` | TM1814 / TM1815 RGBW | 1 |
| 28 | `TYPE_FW1906` | FW1906/WS2811 RGBCCT | 1 |
| 32 | `TYPE_WS2805` | WS2805 RGBCCT | 1 |
| 34 | `TYPE_SM16825` | SM16825 RGBCCT | 1 |
| 19 | `TYPE_WS2812_1CH_X3` | WS2811 White | 1 |
| 21 | `TYPE_WS2812_WWA` | WS281x WWA | 1 |
| 50, 51, 52, 53, 54 | `TYPE_WS2801`, `TYPE_APA102`, `TYPE_LPD8806`, `TYPE_P9813`, `TYPE_LPD6803` | WS2801 / APA102 / LPD8806 / P9813 / LPD6803 (2 fils, donnée et horloge) | 2 |
| 40 | `TYPE_ONOFF` | relais, sortie tout ou rien | 1 |
| 41 à 45 | `TYPE_ANALOG_1CH` à `5CH` | PWM blanc, CCT, RGB, RGBW, RGBCCT | n = type moins 40 |
| 65, 66 | `TYPE_HUB75MATRIX_HS`, `_QS` | panneaux HUB75 (compilés seulement avec `WLED_ENABLE_HUB75MATRIX`) | 5 emplacements de paramètres |
| 80, 81, 82, 88, 89 | `TYPE_NET_DDP_RGB`, `_E131_RGB`, `_ARTNET_RGB`, `_DDP_RGBW`, `_ARTNET_RGBW` (81, 82 et 89 marqués « unused » en `const.h:418-421`) | bus réseau virtuels | 4 emplacements (adresse IP, `bus_manager.cpp:910`) |

Le nombre de broches vient de `busTypeGetNumberOfPins()` (`bus_config.h:37-39`). Les bornes de plage sont `TYPE_DIGITAL_MIN` 16 à `TYPE_DIGITAL_MAX` 39, `TYPE_2PIN_MIN` 48 à `TYPE_2PIN_MAX` 63, `TYPE_ANALOG_MIN` 41 à `TYPE_ANALOG_MAX` 47. Les WS2812B, WS2815 et assimilés se règlent en `WS281x RGB` (22) : le dépôt ne définit pas de type distinct pour eux.

Ordre des couleurs (`const.h:425-431`) : `COL_ORDER_GRB` 0 (défaut), `RGB` 1, `BRG` 2, `RBG` 3, `BGR` 4, `GBR` 5. Dans `BusConfig`, l'octet `colorOrder` porte la permutation RGB dans le quartet bas et l'échange du blanc dans le quartet haut (`bus_config.h:79`). Clé JSON : `order`. Des plages d'ordre différent se déclarent dans `hw.com` (`start`, `len`, `order`) ; limite `WLED_MAX_COLOR_ORDER_MAPPINGS`, 10 sur ESP32 (`const.h:184-188`).

Courant : `maxpwr` (limite de la sortie, 850 mA par défaut) et `ledma` (courant par LED, 55 mA par défaut) (`const.h:652-663`, `cfg.cpp:251-258`). Les bus PWM, relais et virtuels forcent ces valeurs à 0 (pas de limiteur). La valeur `ledma` 255 sélectionne un modèle de consommation propre aux WS2815 (option « 12mA (WS2815) » de `data/settings_leds.htm:654`, traitée en `:494` ; calcul en `bus_manager.cpp:292-293` et `:392`).

## 3. Pilotes et canaux (`wled00/const.h:65-155`, `bus_wrapper.h:260-370`)

Pilote demandé par bus, clé `drv` (`bus_config.h:48-52`) : 0 RMT (défaut), 1 parallèle matériel (selon la puce : I2S, LCD, SPI parallèle, PARLIO), 2 bit-bang.

Ordre de repli de `PixelBusAllocator::allocateHardware()` (`bus_wrapper.h:317-348`) : pilote demandé, puis parallèle, puis bit-bang. Les bus parallèles partagent le type de LED du premier d'entre eux (`checkParallelType`, `:275-281`) ; idem pour le bit-bang (`:342-343`). Le premier bus à 2 fils reçoit le drapeau `isHSPI` (SPI matériel), les suivants le construisent sans (`:377-387`).

| Puce | RMT | Parallèle | Bit-bang | Source |
|---|---|---|---|---|
| ESP32 | 8 | 8 (16 avec `WLED_PIXELBUS_16PARALLEL`) | 0 | `const.h:88-96` |
| ESP32-S2 | 4 | 8 | 8 | `:102-110` |
| ESP32-S3 | 4 | 8 (LCD ; 16 avec `WLED_PIXELBUS_16PARALLEL`) | 0 | `:111-119` |
| ESP32-C3 | 1 | 4 (SPI parallèle) | 8 | `:97-101` |
| C5, C6 | 1 | 8 (PARLIO) | 8 | `:120-129` |
| ESP32-P4 | 0 | 8 (PARLIO) | 8 | `:135-139` |
| ESP8266 | 0 | 0 | 4 (en plus : UART sur GPIO1 et 2, DMA sur GPIO3) | `:65-71`, `bus_wrapper.h:354-366` |

Total de bus : `WLED_MAX_BUSSES = WLED_MAX_DIGITAL_CHANNELS + WLED_MAX_ANALOG_CHANNELS`, plafond dur 32 (`const.h:154-155`). Sur ESP32 le nombre de canaux analogiques est `LEDC_CHANNEL_MAX * LEDC_SPEED_MODE_MAX` (`const.h:82`). Pour l'ESP32-S3 : 4 + 8 + 0 = 12 canaux numériques, et 8 canaux LEDC (le S3 n'a que le mode basse vitesse : `LEDC_SPEED_MODE_MAX` vaut 1 et `LEDC_CHANNEL_MAX` 8 dans `hal/ledc_types.h` de la plateforme 2026.05.50). D'où 20 bus au plus sur S3, valeur calculée à partir de ces sources et non lue sur une carte.

Plafonds LED sur S3 (`const.h:598-633`) : `MAX_LEDS` 16384, `MAX_LED_MEMORY` 192 Kio, `MAX_LEDS_PER_BUS` 2048. `BusConfig::adjustBounds()` (`bus_config.h:106`) borne `start` et `count` à ces limites. L'interface reçoit ces limites par `bLimits(...)` (`xml.cpp:344-357`).

Les `-D` de plafond qui fonctionnent ou non sont listés dans `WLED_BUILD_ENVIRONNEMENTS.md`, section 6 (`WLED_MAX_BUSSES` en `-D` est ignoré).

## 4. PinManager (`wled00/pin_manager.h`, `pin_manager.cpp`)

API (`pin_manager.h:79-115`), espace de noms `PinManager` (et non `pinManager` comme l'écrit `AGENTS.md:277`) :
- `allocatePin(gpio, output, PinOwner tag)` et `allocateMultiplePins(...)` (tout ou rien) ; `deallocatePin`, `deallocateMultiplePins` ; `isPinOk(gpio, output)` (faux pour un GPIO inutilisable sur cette puce) ; `isPinAllocated` (vrai pour un GPIO réservé) ; `getPinOwner`, `getPinOwnerName` ; `allocateLedc(n)` / `deallocateLedc` (canaux PWM).
- 255 (soit -1) est un GPIO « non configuré » : l'allocation et la libération sont des no-op (`pin_manager.cpp:30`, `:98-102`).
- Une libération exige le même tag que l'allocation (`:33-37`). Les pins de bus I2C et SPI matériels ne passent que par `allocateMultiplePins` (`:152-153`) et sont comptés (`i2cAllocCount`, `spiAllocCount`, `:23-24`, `:67-78`).
- `allocateLedc(2)` aligne le premier canal sur un indice pair, pour que les deux canaux CCT partagent leur timer (`:337-339`).
- Propriétaires (`PinOwner`, `pin_manager.h:36-71`) : valeurs hautes `0x81` à `0x8E` pour le système (Ethernet, BusDigital 0x82, BusOnOff, BusPwm, Button, IR, Relay, SPI_RAM, DebugOut, DMX, HW_I2C, HW_SPI, DMX_INPUT, HUB75) ; valeurs basses = `USERMOD_ID_*` de `const.h` (ex. `UM_Audioreactive`, ID 32, `const.h:256`) ; `UM_Unspecified` (1) pour un usermod sans ID.
- Les bus numériques allouent leurs pins dans le constructeur de `BusDigital` (`bus_manager.cpp:156`, `:160`), les bus PWM par `allocateMultiplePins` (`:543`), les relais en `:848`.

### Pins refusés par `isPinOk()` (`pin_manager.cpp:206-310`)

ESP32-S3 (`:217-229`) :

| GPIO | Refusé si | Ligne |
|---|---|---|
| 19, 20 | `ARDUINO_USB_CDC_ON_BOOT == 1` ou `ARDUINO_USB_DFU_ON_BOOT == 1` (USB-JTAG) | 219-221 |
| 22 à 32 | toujours (non connectés ou flash SPI) | 222 |
| 33 à 37 | flash octale (`CONFIG_ESPTOOLPY_FLASHMODE_OPI`), ou PSRAM octale (`CONFIG_SPIRAM_MODE_OCT`) avec `psramFound()` vrai ; libres en PSRAM quad | 223-228 |
| 0, 3, 45, 46 | jamais refusés : simples avertissements de broches de démarrage | 218, 229 |

Pour `esp32s3dev_16MB_opi` (donc `wled-s3-N16R8`) : `ARDUINO_USB_CDC_ON_BOOT=1` (`platformio.ini:918`) bloque 19 et 20. Le flag posé par `[esp32s3]` pour le DFU s'appelle `ARDUINO_DFU_ON_BOOT` (`platformio.ini:415`), un nom différent de celui testé en `pin_manager.cpp:219`. Le sdkconfig `qio_opi_80m` de la plateforme installée définit `CONFIG_SPIRAM_MODE_OCT` (ligne 794 de son `sdkconfig.h`) : les GPIO 33 à 37 sont refusés quand la PSRAM est détectée.

Autres puces (extraits) : ESP32 classique, GPIO 6 à 11 (flash SPI) refusés, GPIO 16 et 17 refusés si PSRAM détectée, exceptions pour les modules PICO (`:280-299`) ; C3 : 12 à 17 refusés, 18 et 19 avec USB CDC (`:211-216`) ; S2 : 22 à 32 (`:232`) ; C5 : 16 à 22 (`:238`) ; C6 : 24 à 30 (`:245`) ; P4 : liste dédiée (`:262-271`) ; ESP8266 : GPIO 6 à 11 refusés (`:305-308`). Pour les pins qui passent ces filtres, une sortie demandée exige `digitalPinCanOutput(gpio)` (`:301-302`), et `digitalPinIsValid(gpio)` (`:210`) écarte les pins absents du variant de carte Arduino.

La page de réglages reçoit la liste des pins réservés (`d.rsvd`), en lecture seule (`d.ro_gpio`), tactiles (`d.touch`), ADC (`d.adc`) et utilisés par les usermods (`d.um_p`) par `appendGPIOinfo()` (`xml.cpp:95-196`). GPIO2 s'y ajoute comme réservé seulement si `WLED_ENABLE_DMX` est défini (`xml.cpp:124-128`).

### Défauts de broches par cible

- LED, premier démarrage seulement (`const.h:738-753`) : `DEFAULT_LED_PIN` vaut 2 sur ESP8266, C3, C5, C6, C61 et P4 (1 si `WLED_ENABLE_DMX`), 16 sinon (4 avec `WLED_USE_ETHERNET`). `DEFAULT_LED_TYPE` 22, `DEFAULT_LED_COUNT` 30. Pour l'ESP32-S3 le défaut est donc GPIO16.
- Si un défaut est invalide ou déjà pris, `cfg.cpp:327-368` repart de GPIO1 et incrémente jusqu'à un GPIO libre (le commentaire de `const.h:751` renvoie à `finalizeInit` : le code est en réalité dans `cfg.cpp`).
- Bouton `BTNPIN` 0 de type `BTN_TYPE_PUSH` (2) ; relais `RLYPIN` -1 ; IR `IRPIN` -1 ; I2C et SPI globaux à -1 tant que `I2CSDAPIN`, `SPIMOSIPIN`... ne sont pas définis (`wled.h:299-328`, `:815-830`). Types de bouton : `const.h:439-448` (3 = actif haut, 6 = tactile, 7 = analogique).
- Surcharges dans `platformio.ini` : `esp32_eth_V4` et `esp32_eth` `DATA_PINS=4` (`:845`, `:863`, Ethernet) ; `esp32_wrover` `DATA_PINS=25` (`:883`) ; `lolin_s2_mini` `DATA_PINS=16` plus `HW_PIN_*` (`:1062-1067`) ; `esp32S3_wroom2` `DATA_PINS=38`, `BTNPIN=0`, `RLYPIN=16`, `IRPIN=17`, `AUDIOPIN=-1`, `SR_DMTYPE=1`, `I2S_SDPIN=13`, `I2S_CKPIN=14`, `I2S_WSPIN=15`, `MCLK_PIN=4` (`:988-991`) ; envs HUB75 : `platformio.ini:1191`.
- Règle des defaults : `DATA_PINS`, `LED_TYPES` et `PIXEL_COUNTS` sont des listes. Un type de moins que de broches répète le dernier type ; `validatePinsAndTypes` (`cfg.cpp:26-38`) refuse à la compilation une liste de broches qui ne correspond pas aux types (`static_assert`, `:311`). Avec `DATA_PINS=2,16` et un seul type à 1 broche, le premier démarrage crée deux bus de 30 LED (GPIO2 puis GPIO16).

Exemple pour les cartes du dossier `outils_docs` : la Waveshare ESP32-S3-RS485-WLED annonce ses deux sorties sur GPIO2 et GPIO16 (source constructeur). GPIO2 et 16 ne sont pas filtrés par `isPinOk` sur S3, 17 et 18 (RS485) non plus, mais 19 et 20 (USB natif) le sont avec CDC au boot.

## 5. Configuration persistante

Fichiers (système de fichiers interne, `WLED_FS`, `wled.h:256-261`) :
- `/cfg.json` : configuration (`cfg.cpp:823`). Écriture par `serializeConfigToFS()` (`:871-889`) qui sauvegarde d'abord l'ancien fichier (`backupConfig`, `:824-826`). Après `resetConfig()` le fichier devient `/rst.cfg.json` (`:844-849`) et la carte redémarre.
- `/wsec.json` : mots de passe et jetons, non servi par le serveur web (`cfg.cpp:1347-1349`).
- `/presets.json` (`presets.cpp:19`) : les presets ; `/tmp.json` pour les emplacements 251 et plus, non persistants (`presets.cpp:20` ; test `persist = presetToSave < 251` en `:30`).
- Édition directe : page `/edit` (`wled.h:55`, `wled_server.cpp:243`), désactivée avec le verrou OTA. Sauvegarde et restauration de `cfg.json` : liens « Backup configuration » et « Restore configuration » de la page `settings_sec.htm` (lignes 78-79).

Racines de `cfg.json` utiles : `hw.led` (LED), `hw.com` (ordres de couleur par plage), `hw.btn` (boutons), `hw.if.i2c-pin` (SDA, SCL) et `hw.if.spi-pin` (MOSI, SCLK, MISO) (`cfg.cpp:529-545`, `:1133-1143`), `um` (usermods), `vid` (version de la config, `cfg.cpp:55`). La structure n'est pas une API officielle (`cfg.cpp:5-8`).

Clés de `hw.led.ins[]` (écriture : `cfg.cpp:1035-1076`, lecture : `:228-293`) : `start`, `len`, `pin` (tableau), `order`, `rev`, `skip`, `type`, `ref` (rafraîchir à l'arrêt), `rgbwm`, `freq` (kHz pour APA102 et assimilés, Hz pour le PWM), `maxpwr`, `ledma`, `drv`, `text` (hôte d'un bus réseau), `bsf` (facteur de vitesse, 100 = nominal). Si une carte utilise une puce hors catalogue : `cch`, `cmap`, `cinv`, `c16`, `cio`, `ct0h`, `ct0l`, `ct1h`, `ct1l`, `crst` (carte de canaux et timings personnalisés, `:276-293`). Niveau `hw.led` : `total`, `maxpwr`, `cct`, `cr`, `ic`, `cb`, `fps`, `rgbwm`, `matrix`.

Exemple construit à partir de ces clés (non relevé sur une carte), un bus WS281x de 30 LED sur GPIO16 :

```json
{"hw":{"led":{"ins":[{"start":0,"len":30,"pin":[16],"order":0,"rev":false,"skip":0,"type":22}]}}}
```

Les `-D DATA_PINS`, `LED_TYPES` et `PIXEL_COUNTS` (ou leur `#define` dans `my_config.h`) ne servent que si `hw.led.ins` est absent de `cfg.json` et que le fichier est lu au démarrage (`cfg.cpp:298`) : voir `WLED_BUILD_ENVIRONNEMENTS.md`. Sur l'interface, la page `LED Preferences` écrit les mêmes données (`data/settings_leds.htm`).

Presets : `presets.cpp:38-50` sérialise l'état courant avec `serializeState(...)` (effet, segments, couleurs, luminosité selon les options), plus `n` (nom), `ql` (étiquette de rappel rapide) et `ledmap`. Une playlist passe par `serializePlaylist`. La configuration matérielle des bus appartient à `serializeConfig` (`cfg.cpp:901`), pas aux presets.

## 6. Usermods

Emplacement et métadonnées :
- Un dossier `usermods/<nom>/` avec un ou plusieurs `.cpp`/`.h`, `library.json` et `readme.md` (`AGENTS.md:241-243`). Partir de `usermods/EXAMPLE/` (copie, jamais l'original).
- `library.json` : `"name"` et `"build": {"libArchive": false}` obligatoire (`load_usermods.py:191-203`). Dépendances externes dans `"dependencies"` (ex. `audioreactive_v1` : `arduinoFFT` 2.0.1 pour `espressif32`, script `override_sqrt.py`).
- Activation : ajouter le nom à `custom_usermods` (voir `WLED_BUILD_ENVIRONNEMENTS.md`, section 5). Les effets personnels vont dans `usermods/user_fx`.

Classe et enregistrement :
- `class MyMod : public Usermod`, `setup()` et `loop()` sont virtuelles pures (`fcn_declare.h:361-392`). Autres crochets : `connected()`, `addToJsonInfo`, `addToJsonState`, `readFromJsonState`, `addToConfig`, `readFromConfig`, `appendConfigData`, `handleButton`, `handleOverlayDraw`, `onMqttConnect`, `onMqttMessage`, `onUdpPacket`, `onEspNowMessage`, `onStateChange`, `onUpdateBegin`, `getUMData`, `getId`.
- Fin de fichier : `static MyMod instance; REGISTER_USERMOD(instance);` La macro (`fcn_declare.h:430`) range un pointeur dans une section de l'éditeur de liens triée (`wled00/dynarray.h`, patch `pio-scripts/dynarray.py`) : il n'y a plus de `usermods_list.cpp`. L'en-tête de `usermods/EXAMPLE/usermod_v2_example.cpp:14-18` décrit encore l'ancienne méthode ; l'enregistrement réel est en ligne 407.
- `readFromConfig()` est appelé avant `setup()` (`usermod_v2_example.cpp:243`, `cfg.cpp:811-813`). `loop()` ne doit ni bloquer ni appeler `delay()` (`AGENTS.md:303-310`).
- ID dans `const.h` seulement pour une communication entre usermods, pour une allocation de pins avec un `PinOwner` dédié, ou pour l'identification dans `/json/info` (`const.h:223-226`, `AGENTS.md:293-301`). Sinon `USERMOD_ID_UNSPECIFIED` et `PinOwner::UM_Unspecified`.
- `WLED_MAX_USERMODS` (`const.h:57-63`) n'est plus consommé : il ne limite rien.

Configuration d'un usermod (`usermods/EXAMPLE/usermod_v2_example.cpp:187-282`, `audio_reactive.cpp:1991-2023`) :
- `addToConfig(JsonObject& root)` crée `root[nom]` et y écrit les valeurs ; `readFromConfig` les relit avec `getJsonValue(...)` (`fcn_declare.h:53`, `:63` pour la forme à valeur par défaut) et renvoie `false` si une clé manque : WLED réécrit alors la config (`cfg.cpp:811-813`, `needsSave`).
- Les pins se rangent sous la clé `"pin"` (entier ou tableau), ou sous une clé finissant par `pin` : la page de réglages signale alors les conflits (rouge) et les pins à risque (jaune), et `fillUMPins` les ajoute à `d.um_p` (`xml.cpp:61-93`, un niveau de profondeur). Stocker les pins en `int8_t` pour garder -1.
- `appendConfigData()` ajoute des listes déroulantes et des infobulles à la page (`xml.cpp:746-762`) ; exemple : `audio_reactive.cpp:2160-2200`.
- I2C et SPI globaux : réglés dans « Global I2C & SPI » de la page Usermod Settings (`xml.cpp:746-761`). Ne pas appeler `Wire.begin()` et ne pas allouer les pins I2C (déjà `PinOwner::HW_I2C`) ; test conseillé : `if (i2c_scl<0 || i2c_sda<0) {enabled=false; return;}` (`AGENTS.md:285-291`).

Schéma d'allocation de pins (`usermods/audioreactive_v1/audio_source.h:258-285`, `:491-505`) :
1. Lire les pins dans `readFromConfig`.
2. Dans `setup()`, `PinManager::allocatePin(pin, output, PinOwner::UM_xxx)` pour chacun ; si un refus survient, annuler l'initialisation sans toucher au matériel.
3. À chaque reconfiguration ou arrêt, `PinManager::deallocatePin(pin, le même tag)`.

### Exemple : audioreactive (micro I2S)

Fichiers : `usermods/audioreactive_v1/audio_reactive.cpp` (2333 lignes), `audio_source.h` (1129 lignes). ID `USERMOD_ID_AUDIOREACTIVE` 32 (`const.h:256`, renvoyé par `getId`, `audio_reactive.cpp:2224-2226`).

Macros de premier démarrage (`audio_reactive.cpp:766-797`) et valeurs en leur absence :

| Macro | Rôle | Défaut dans le code |
|---|---|---|
| `AUDIOPIN` | entrée du micro analogique | -1 |
| `SR_DMTYPE` | type de micro | 1 (I2S générique) |
| `I2S_SDPIN` | SD / DOUT, données | 32 |
| `I2S_WSPIN` | WS / LRCL, horloge de mots | 15 |
| `I2S_CKPIN` | SCK / BCLK, horloge de bits | 14 |
| `MCLK_PIN` | horloge maître | -1 (`I2S_PIN_NO_CHANGE`, `audio_source.h:27-29` ; sur ESP32 classique seules les broches 0, 1 et 3 sont admises, commentaire en `audio_reactive.cpp:795`) |

Le nom du macro de type est `SR_DMTYPE` : le modèle `platformio_override.sample.ini:151` écrit `-D DMTYPE=1`, ce que le usermod ne lit pas (recherche sans résultat pour un autre alias). Valeurs de type (`audio_reactive.cpp:1400-1475`, `:2160-2166`) : 0 micro analogique, 1 I2S générique, 2 ES7243, 3 SPH0645, 4 I2S avec horloge maître, 5 PDM (S3 et ESP32 classique), 6 ES8388, 254 réception réseau seule (`SR_DMTYPE_NETWORK_ONLY`, `:766`), 255 aucun. Le modèle d'override ne cite pas 6 ni 254. Seules les classes `ES7243`, `ES8388Source`, `I2SSource`, `SPH0654` et les deux sources analogiques existent dans `audio_source.h` : aucune référence à un ES8389 ou un ES7210 dans le dépôt (recherche textuelle).

Clés JSON (`audio_reactive.cpp:2025-2062`, `:2080-2118`) : `um.AudioReactive.enabled`, `.digitalmic.type`, `.digitalmic.pin` = [SD, WS, SCK, MCLK] dans cet ordre, `.analogmic.pin`, `.config.{squelch,gain,AGC}`, `.frequency.scale`, `.dynamics.{limiter,rise,fall}`, `.sync.{port,mode}`. Les macros ne servent donc, comme pour les LED, que tant que la clé est absente de `cfg.json`.

Allocation : `I2SSource::initialize` alloue WS (sortie), SD (entrée), SCK et MCLK s'ils sont renseignés, et sort sans initialiser au premier refus (`audio_source.h:260-282`). Un échec laisse `audioSource` sans initialisation : message `AR: Failed to initialize sound input driver. Please check input PIN settings.` et `disableSoundProcessing = true` ; l'usermod reste activé pour une éventuelle réception réseau (`audio_reactive.cpp:1494-1501`).

Point d'attention pour l'ESP32-S3 : le défaut SD = 32 tombe dans la plage 22 à 32 refusée par `isPinOk` (`pin_manager.cpp:222`). `esp32s3dev_16MB_opi`, donc `wled-s3-N16R8`, embarque `audioreactive_v1` (`platformio.ini:112`, `:913`) sans fixer les pins I2S, contrairement à `esp32S3_wroom2` (`:991`). Sur ces envs les pins I2S par défaut sont donc invalides sur S3 : il faut les renseigner (page Usermod Settings, ou `-D I2S_*`). Ce que fait exactement la carte au démarrage n'a pas été observé.

Pour la Waveshare, la section `WLED_CARTE_WAVESHARE_S3_RS485` de `wled00/my_config.h` (arbre de travail du 2026-12-06, non commité, voir `WLED_BUILD_ENVIRONNEMENTS.md` section 5) fixe `SR_DMTYPE 254` et `I2S_SDPIN/WSPIN/CKPIN -1` (réception du son d'un autre WLED par Audio Sync) : le dépôt ne contient aucun code pour les codecs ES8389 et ES7210 de cette carte. Compatibilité du micro local : non vérifiée.

## 7. Aide-mémoire pour une ESP32-S3 N16R8 (octal PSRAM)

- Pins non filtrés par WLED sur cet env : GPIO 0 à 18 (0 et 3 : broches de démarrage), 21, 38 à 48 (45 et 46 : broches de démarrage). Refusés : 19 et 20 (USB CDC au boot), 22 à 32, 33 à 37 (PSRAM octale). `digitalPinIsValid` peut en retirer d'autres selon le variant de carte (`pin_manager.cpp:210`).
- Les LED numériques utilisent RMT pour les 4 premiers bus, puis le mode parallèle LCD (même type de LED que le premier bus parallèle), jamais le bit-bang sur S3 (`WLED_MAX_BB_CHANNELS` 0). Cela suppose `drv` à 0 : un bus qui demande 1 passe directement au parallèle.
- Après un premier démarrage, toute modification de broches passe par l'interface (`LED Preferences`, `Usermod Settings`) ou par `cfg.json`, pas par un `-D`.
- `BTNPIN` vaut 0 par défaut (`wled.h:299-301`) : GPIO0 est une broche de démarrage (`pin_manager.cpp:218`). La doc constructeur de la Waveshare y place le bouton BOOT.
