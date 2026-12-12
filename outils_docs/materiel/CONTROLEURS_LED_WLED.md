# Contrôleurs ESP32 / ESP32-S3 pour WLED et rubans LED 5 V ou 12 V

Recherche du 2026-12-06. Rien n'a été acheté ni essayé sur carte : ce document rassemble des fiches constructeur et
des pages de revendeurs. Aucun prix daté de 2026 trouvé, à vérifier chez le vendeur.

Question posée : quelle carte ESP32 ou ESP32-S3 porte déjà la connectique pour brancher simplement une alimentation
et un ruban WS2812 5 V ou 12 V (bornier, conversion du signal de données en 5 V, fusible).

## 1. À savoir avant de choisir le ruban

- **WS2812 / WS2812B = 5 V uniquement.** En 12 V, prendre des WS2815 (ligne de données de secours : une LED morte ne
  coupe pas la suite) ou des WS2811 12 V (pilotage par groupe de 3 LED).
- Sur les cartes ci-dessous, la tension envoyée au ruban est celle de l'alimentation (5-24 V). On choisit donc
  l'alimentation selon le ruban, jamais l'inverse.
- Consommation à pleine puissance en blanc : ~60 mA par LED, soit ~3,6 A/m pour un ruban 5 V à 60 LED/m.
- Un ESP32 sort ses données en 3,3 V : un convertisseur de niveau vers 5 V (74AHCT125 ou équivalent) fiabilise la
  liaison. Une carte « nue » (DevKit) demande d'ajouter soi-même ce convertisseur, un fusible et un condensateur
  de ~1000 µF aux bornes de l'alimentation, côté ruban.

## 2. Carte retenue : Waveshare ESP32-S3-RS485-WLED (SKU 35580)

Même module que les S3 du dépôt Tasmota (`tasmota32s3-base-N16R8`) : l'environnement WLED `wled-s3-N16R8`
(`platformio_wled_cenv.ini`, section 7) est prévu pour elle, sans essai sur la carte elle-même.

| Élément | Valeur |
|---|---|
| Module | ESP32-S3-WROOM-1-N16R8 : 16 Mo flash, 8 Mo PSRAM octale |
| Alimentation | bornier VIN+ / GND, 5-24 V |
| Sortie ruban | bornier VOUT+ / VOUT-, même tension que l'entrée |
| Données LED | 2 sorties, GPIO2 et GPIO16, converties en 5 V (bornes GPIO2' et GPIO16') |
| Protection | fusible à lame sur la sortie ruban (calibre non indiqué) |
| Courant max | 8 A au total pour les rubans |
| USB | USB-C natif (GPIO19/20) : flash, console, alimentation 5 V |
| En plus | RS485 isolé (TX GPIO17, RX GPIO18, terminaison 120 Ω par cavalier), codec audio ES8389, 2 micros (effets sonores WLED), prise jack 3,5 mm, sortie haut-parleur, GPIO3/GPIO4 en 3,3 V sur bornier |

Réglage dans WLED (page LED Preferences) : sortie 1 sur GPIO2, sortie 2 sur GPIO16. Ne pas confondre avec les bornes
GPIO3/GPIO4, qui restent en 3,3 V.

Limite : 8 A, soit ~2 m de WS2812 5 V à 60 LED/m en blanc à pleine puissance. Au-delà : injection d'alimentation
directe sur le ruban, limite de courant réglée dans WLED, ou ruban 12 V (WS2815).

## 3. Autres cartes (ESP32 classique, pas S3)

Elles ne passent pas par `wled-s3-N16R8` : il faut un environnement ESP32 classique (`esp32dev`…) ou le firmware
fourni par le fabricant.

| Carte | Points forts | Pour qui |
|---|---|---|
| QuinLED Dig-Uno / Dig-Quad v4 | 1 ou 4 sorties, 5-24 V, jusqu'à 30 A, un fusible par sortie, conversion 5 V, protection ESD | Référence de la communauté WLED, grandes installations |
| Gledopto ESP32 (Mini, Elite 4 canaux) | 5-24 V, bornier, conversion 5 V, fusible 20 A sur l'Elite | En boîtier, WLED déjà installé, pose simple |
| SMLIGHT A1-SLWF-03 (voir section 4) | 5-24 V, 2 sorties à vis, micro I2S, récepteur IR, USB-C et jack 5,5×2,1 | Petit, sonore, WLED déjà installé |
| « 2-Port ESP32 ETH0 WLED Controller » (CNX 2025) | WROOM-32E-N4 (4 Mo), 5-24 V, 2 sorties, conversion 5 V, fusible réarmable 6 A par sortie, Ethernet | Liaison filaire |

Athom : la documentation WLED signale une procédure en cours contre le fabricant pour contrefaçon de marque. À
vérifier avant tout achat chez eux ou leurs revendeurs.

## 4. Modèles retenus et rubans « WS » 5 V / 12 V (vérification du 2026-12-06)

Retenus : la Waveshare ESP32-S3-RS485-WLED et l'annonce AliExpress 1005005914044885, qui est le **SMLIGHT
SLWF-03** (même numéro d'article sur nl.aliexpress.com, titre « SMLIGHT WLED ESP32 Mic … WS2812B WS2811 WS2813 WS2815
… DC5-24V »).

| | Waveshare ESP32-S3-RS485-WLED | SMLIGHT SLWF-03 |
|---|---|---|
| Puce | ESP32-S3, N16R8 (16 Mo / 8 Mo PSRAM) | ESP32 classique (ESP32-D0WD-V3) |
| Flash | 16 Mo | 16 Mbit = 2 Mo selon CNX 2023, non confirmé par SMLIGHT |
| Alimentation | 5-24 V, bornier | 5-24 V : bornier, jack 5,5×2,1 ou USB-C |
| Sorties LED | 2 (GPIO2, GPIO16) | 2 à vis (+ broches libres en DIY) |
| Niveau des données | converti en 5 V | « même tension que le ruban » selon le manuel SMLIGHT |
| Protection | fusible à lame (calibre inconnu), 8 A max | aucune valeur de courant ni de fusible trouvée |
| WS2812B (5 V) | oui, alimentation 5 V | oui, alimentation 5 V |
| WS2815 / WS2811 (12 V) | oui, alimentation 12 V | oui d'après SMLIGHT, voir réserve |
| Environnement de compilation | `wled-s3-N16R8` | ESP32 classique, ou le WLED livré |

Conclusion : **les deux cartes acceptent les rubans WS en 5 V comme en 12 V**, à condition d'alimenter la carte à la
tension du ruban (la sortie suit l'entrée).

- Waveshare : 8 A au total, soit ~40 W en 5 V et ~96 W en 12 V. En 12 V, une carte pilote bien plus de LED.
- SMLIGHT, réserve sur le 12 V : si la ligne de données sort vraiment à 12 V, vérifier la tension maximale admise sur
  l'entrée DIN dans la fiche technique du WS2815 / WS2811 avant de brancher. Non vérifié ici.
- SMLIGHT, flash : faire `esptool.py flash_id` avant de flasher une compilation maison. Les environnements ESP32
  classiques de WLED supposent 4 Mo. Avec 2 Mo, rester sur le firmware livré et ses mises à jour officielles.

## 5. Brochage GPIO des modèles retenus (relevé du 2026-12-06)

Relevé sur les sources constructeur, rien de mesuré sur carte. À contrôler au multimètre ou par un essai avant
de figer un template Tasmota.

### Waveshare ESP32-S3-RS485-WLED

Sources : doc Waveshare (table « GPIO Allocation ») et exemples Arduino du dépôt `waveshareteam/ESP32-S3-RS485-WLED`
(`Example/Arduino-3.2.0/example/…`).

| Fonction | GPIO | Source |
|---|---|---|
| Ruban LED 1 (sortie convertie en 5 V : borne GPIO2') | 2 | doc ; `01_Led_example/WS2812/WS2812.ino` (`DATA_PIN 2`) |
| Ruban LED 2 (sortie convertie en 5 V : borne GPIO16') | 16 | doc |
| RS485 TX / RX | 17 / 18 | doc ; `03_RS485/RS485.h` |
| RS485 sens d'émission (DE) | 21 | `03_RS485/RS485.h` (`RS485_TXDEN 21`, mode `UART_MODE_RS485_HALF_DUPLEX`) |
| Bouton BOOT | 0 | doc ; `02_Speaker_microphone/WS_Button.cpp` |
| I2C des codecs ES8389 / ES7210 : SDA / SCL | 15 / 14 | `02_Speaker_microphone/src/i2c/i2c.h` (400 kHz) |
| I2S MCLK / BCLK / LRCK | 7 / 9 / 45 | `…/speaker_microphone/speaker_microphone.h` (port I2S 1) |
| I2S DOUT (vers haut-parleur) / DIN (micros) | 8 / 10 | idem ; ampli NS4150B sans broche d'activation (`POWER_AMP_IO -1`) |
| Bornier d'extension, logique 3,3 V | 3, 4 | doc |
| USB natif D- / D+ | 19 / 20 | doc |
| Broche 6 | 6 | mise en sortie dans `WS2812.ino` (`GPIO6_CTRL_PIN`) et `gpio.h` (`LED_GPIO_PIN`) ; rôle non documenté |
| Broche 47 | 47 | `04_Main_wifi_ap/WS_GPIO.h` (`GPIO_PIN_CH1`) ; rôle non documenté |
| Réservées PSRAM octale | 33 à 37 | module N16R8 |

Points ouverts :
- RS485 : la doc annonce un sens d'émission automatique, mais l'exemple pilote GPIO21. Le déclarer ne gêne pas si le
  sens est réellement automatique.
- GPIO6 et GPIO47 : utilisés par les exemples sans explication (peut-être reprise d'une autre carte Waveshare). Ne pas
  s'en servir avant d'avoir le schéma.
- GPIO45 (LRCK) et GPIO3 (extension) sont des broches de démarrage (strapping) de l'ESP32-S3 : ne rien y brancher qui
  force un niveau au démarrage.

### SMLIGHT SLWF-03

Source retenue : FAQ du fabricant (`smlight.tech/manual/slwf-03/faq-and-lifehacks`, « Peripheral GPIOs used »),
confirmée pour le micro par une configuration ESPHome communautaire (`andrewjswan/esphome-config`,
`packages/neopixel_light_music_leds.yaml`) et pour la sortie LED par le projet `MarvStein/wordclock`
(`LED_DATA_PIN 16`).

| Fonction | GPIO |
|---|---|
| Données ruban (connecteur LED) | 16 |
| Horloge ruban (APA102, WS2801…) ou 2e ruban WS | 17 |
| Micro I2S ICS-43432/43434 : WS (LRCLK) / SCK (BCLK) / SD (DIN) | 15 / 14 / 32 |
| Récepteur IR TSOP38238 (38 kHz) | 4 |
| Bouton tactile TTP223 | 26 |
| LED bleue (LED-1) / LED verte (LED-2), près du jack | 22 / 23 |

Écartée : la page produit `smlight.tech/products/slwf-03` (« REV 2.1 », marquée « en développement ») donne un autre
brochage (micro 25 / 26 / 22, sorties DIY 2, 4, 5, 12, 13, 14) qui contredit la FAQ et la config ESPHome. Si une
carte reçue porte « Rev 2.1 », vérifier les broches sérigraphiées sur le boîtier avant tout réglage.

Points ouverts :
- 2e ruban WS sur GPIO17 : déduit de « clocked: selectable » (2 sorties) et du rôle « Clock », non confirmé par
  SMLIGHT.
- Taille de flash inconnue (2 Mo ou 16 Mo selon les sources) : `esptool.py flash_id` avant tout firmware maison.
- GPIO15 (WS du micro) est une broche de démarrage (strapping) de l'ESP32 classique (comme 0, 2, 5 et 12) : déjà
  câblée par le fabricant, ne rien y ajouter. GPIO14 et GPIO32 sont des entrées-sorties ordinaires.

## 6. Choix

- Rester sur S3 et réutiliser l'environnement N16R8 : **Waveshare ESP32-S3-RS485-WLED**.
- Petite installation sonore, prix bas (~23 € sur AliExpress, décembre 2026) : **SMLIGHT SLWF-03**.
- Plus de 8 A ou plusieurs rubans longs : **QuinLED Dig-Quad v4**.

## 7. Environnement de compilation

Organisation (sur le modèle du fork Tasmota, mise en place le 2026-12-06) :

| Fichier | Rôle | Équivalent Tasmota | Suivi git |
|---|---|---|---|
| `platformio_wled_cenv.ini` | un env par carte, `-D WLED_CARTE_<NOM>` | `platformio_tasmota_cenv.ini` | oui |
| `wled00/my_config.h` | une section `#elif defined(WLED_CARTE_<NOM>)` par carte (broches, bouton, IR, micro) | `user_config_override.h` | oui (l'amont l'ignore) |
| `wled00/my_config_secrets.h` | mots de passe (`CLIENT_PASS`…), inclus s'il existe | `user_config_secrets.h` | non |
| `platformio_override.ini` | `default_envs`, `core_dir` (propres au poste) | `platformio_override.ini` | oui, sans secret (à ne jamais embarquer dans une PR amont, `AGENTS.md:336`) |

`platformio_wled_cenv.ini` est chargé par une ligne ajoutée aux `extra_configs` de `platformio.ini` (seule
modification de ce fichier de l'amont). Flash : `npm ci` une fois, puis `pio run -e <env> -t upload` depuis PowerShell.

| Env | Base | Section de `my_config.h` |
|---|---|---|
| `wled-s3-N16R8` | `esp32s3dev_16MB_opi`, COM11 | `WLED_CARTE_S3_N16R8` : micro désactivé, son par le réseau |
| `wled-waveshare-s3-rs485` | `esp32s3dev_16MB_opi` | `DATA_PINS 2,16`, `BTNPIN 0`, `SR_DMTYPE 254` (son reçu par le réseau), `I2S_SDPIN/WSPIN/CKPIN -1` |
| `wled-esp32-cuisine` | `esp32dev` (4 Mo) | `WLED_CARTE_ESP32_CUISINE`, relevé le 2026-12-09 sur le module en service (WLED 0.13.0-b6, 192.168.0.11, mDNS `wled-cuisine`) : `DATA_PINS 2`, `PIXEL_COUNTS 42`, `RLYPIN 12`, `-D ABL_MILLIAMPS_DEFAULT=0` (build_flags), `WLED_AP_SSID`, bouton GPIO0 et pas d'IR (défauts), `SERVERNAME`, `MDNS_NAME`. Passage depuis la 0.13 par câble (bootloader remplacé, FS conservé) |
| `wled-esp32-tv` | `esp32dev` (4 Mo) | `WLED_CARTE_ESP32_TV`, module actuel de l'Ambilight TV (avant la carte Waveshare), relevé le 2026-12-12 sur le module en service (WLED 0.13.0-b6, 192.168.0.7, mDNS `wled-tv`) : `DATA_PINS 2`, `PIXEL_COUNTS 204`, `BTNPIN -1`, `-D ABL_MILLIAMPS_DEFAULT=0` (build_flags), `SERVERNAME`, `MDNS_NAME`. Table de partitions Arduino par défaut sur le module (app 1,25 Mo) : premier flash par câble |

Renommage du 2026-12-09 : l'env `wled-slwf03` est devenu `wled-esp32-cuisine` ; le module de la cuisine est un ESP32 classique, pas une SLWF-03. Brochage de la SLWF-03, si une carte est achetée : section 4 (FAQ SMLIGHT : LED 16, bouton 26 actif haut, IR 4).

Équivalent WLED de l'`autoexec.bat` de Tasmota : il n'y en a pas d'exact.
- Les `-D` de broches (`DATA_PINS`, `BTNPIN`, `IRPIN`, `I2S_*`…) ne servent qu'au premier démarrage, tant que
  `cfg.json` n'existe pas (`wled00/cfg.cpp:296-330`, `wled00/wled.h:298-327`). Ensuite `cfg.json` fait foi.
- Pour reposer une configuration complète sur une carte déjà en service : Config > Security & Updates > Backup /
  Restore de `cfg.json` (et `presets.json`).
- Micro SLWF-03 : les broches par défaut de l'usermod audioreactive sont déjà WS 15 / SCK 14 / SD 32
  (`usermods/audioreactive_v1/audio_reactive.cpp:778-792`), soit le câblage de la carte : rien à poser.
- Micro Waveshare : l'usermod n'initialise que les codecs ES7243 et ES8388 (`audio_source.h:642-800`). Les ES7210 /
  ES8389 de la carte ne sont pas gérés : micro local désactivé, la carte reçoit le son d'un autre WLED (Audio Sync),
  par exemple la SLWF-03.

Vigilances :
- Le premier flash USB remplace la table de partitions Tasmota (3,8 Mo d'application / 11,3 Mo de FS) par celle de
  WLED (16 Mo dont 9 Mo de FS) : le système de fichiers Tasmota est perdu. Sauvegarder avant.
- Pas de passage Tasmota → WLED par OTA : la table de partitions ne changerait pas.
- PSRAM octale : GPIO 33 à 37 réservés, ne pas y brancher de LED.
- COM11 est le port des S3 actuelles : une carte neuve (Waveshare) aura probablement un autre port.
- État du build : deux échecs le 2026-12-06 (build lancé depuis Git Bash, voir
  `outils_docs/environnement/VIGILANCES_BUILD.md`), puis **les trois envs compilent** le 2026-12-07 depuis PowerShell
  (2 h 28 au total, premier passage avec installation du `core_dir`). Rien n'a encore été flashé ni essayé sur carte.

  | Env | RAM | Flash (partition app) | firmware.bin |
  |---|---|---|---|
  | `wled-s3-N16R8` | 15,0 % | 1 276 591 o / 3 Mo (40,6 %) | 1 277 136 o |
  | `wled-waveshare-s3-rs485` | 15,0 % | 1 276 631 o / 3 Mo (40,6 %) | 1 277 168 o |
  | `wled-slwf03` (devenu `wled-esp32-cuisine`) | 26,2 % | 1 334 963 o / 1,5 Mo (84,9 %) | 1 335 504 o |

## Sources

- https://docs.waveshare.com/ESP32-S3-RS485-WLED
- https://www.waveshare.com/esp32-s3-rs485-wled.htm
- https://core-electronics.com.au/waveshare-esp32-s3-wled-led-strip-controller.html
- https://quinled.info/quinled-dig-quad/
- https://quinled.info/quinled-dig-uno/
- https://mm.kno.wled.ge/basics/compatible-controllers/
- https://www.cnx-software.com/2025/10/11/esp32-based-dual-port-wled-controller-features-ethernet-port-24v-dc-input/ (carte « 2-Port ETH0 », pas le SLWF-03)
- https://www.cnx-software.com/2023/08/04/home-assistant-compatible-5-24v-led-strip-controller-sound-reactive-wled-firmware/ (SLWF-03)
- https://smlight.tech/product/slwf-03
- https://smlight.tech/manual/slwf-03/introduction
- https://fr.aliexpress.com/item/1005005914044885.html
- https://github.com/waveshareteam/ESP32-S3-RS485-WLED (exemples Arduino, broches)
- https://smlight.tech/manual/slwf-03/faq-and-lifehacks/ (brochage SLWF-03)
- https://github.com/andrewjswan/esphome-config (config ESPHome SLWF-03, micro)
- https://github.com/MarvStein/wordclock (SLWF-03, sortie LED GPIO16)
- https://esp32tutorials.com/best-esp32-wled-controllers-and-addressable-led-strips-12-controllers-ws2812b-ws2815-sk6812-power-supplies-and-accessories-compared-buying-guide/
