#pragma once

/*
 * Configuration personnelle du fork (suivie par git ; l'amont ignore ce fichier et le génère depuis my_config_sample.h).
 * Même rôle que user_config_override.h dans le fork Tasmota.
 *
 * - Inclus dans tous les builds : -DWLED_USE_MY_CONFIG (platformio.ini, [common] build_flags) et wled.h:127.
 *   Inclus AVANT const.h : écrire les types en valeur numérique (BTN_TYPE_*, TYPE_* n'existent pas encore ici).
 * - Une section par carte, choisie par le -D WLED_CARTE_<NOM> de son env dans platformio_wled_cenv.ini.
 * - Les broches (DATA_PINS, BTNPIN, IRPIN, I2S_*) ne servent qu'au PREMIER démarrage, tant que cfg.json
 *   n'existe pas (wled00/cfg.cpp:296-330). Ensuite cfg.json fait foi (interface web, ou Backup/Restore).
 * - Aucun secret ici : CLIENT_SSID / CLIENT_PASS / WLED_OTA_PASS vont dans my_config_secrets.h (ignoré par git).
 * - Brochages et sources : outils_docs/materiel/CONTROLEURS_LED_WLED.md §5.
 */

#if __has_include("my_config_secrets.h")
  #include "my_config_secrets.h"
#endif

#if defined(WLED_CARTE_S3_N16R8)
  // ESP32-S3 N16R8 générique (Ambilight Meuble TV) : ruban sur la broche par défaut de WLED, pas de micro.
  #define SR_DMTYPE 254   // SR_DMTYPE_NETWORK_ONLY : son reçu d'un autre WLED (Audio Sync)
  // Défauts 32/15/14 de l'usermod visent l'ESP32 classique ; sur S3, GPIO32 = flash/PSRAM.
  #define I2S_SDPIN -1
  #define I2S_WSPIN -1
  #define I2S_CKPIN -1

#elif defined(WLED_CARTE_WAVESHARE_S3_RS485)
  // Waveshare ESP32-S3-RS485-WLED : rubans GPIO2 et GPIO16 (sorties converties en 5 V), bouton BOOT GPIO0.
  // RS485 (TX 17, RX 18, DE 21) : utilisable en entrée DMX, à régler dans l'interface.
  #define DATA_PINS 2,16
  #define BTNPIN 0
  // Micro : codecs ES7210/ES8389 non gérés par l'usermod audioreactive (seulement ES7243 et ES8388).
  // Micro local désactivé ; le son vient d'un autre WLED par le réseau (Audio Sync).
  #define SR_DMTYPE 254   // SR_DMTYPE_NETWORK_ONLY (usermods/audioreactive_v1/audio_reactive.cpp)
  // Les défauts 32/15/14 de l'usermod visent l'ESP32 classique ; sur S3, GPIO32 = flash/PSRAM.
  #define I2S_SDPIN -1
  #define I2S_WSPIN -1
  #define I2S_CKPIN -1

#elif defined(WLED_CARTE_ESP32_CUISINE)
  // LEDs de Cuisine (ESP32 classique) : valeurs relevées dans le cfg.json du module en service le 2026-12-09.
  // Bouton GPIO0 poussoir (type 2) et pas d'IR : ce sont les défauts de WLED, rien à poser.
  #define DATA_PINS 2        // le défaut ESP32 est 16
  #define PIXEL_COUNTS 42    // WS2812 RGB (type 22, défaut de LED_TYPES)
  #define RLYPIN 12          // relais actif à l'état haut (RLYMDE 1, défaut)
  #define WLED_AP_SSID "WLED-CUISINE-AP"  // mot de passe AP : défaut wled1234 (pskl 8)
  #define SERVERNAME "WLED-CUISINE-FOND"
  #define MDNS_NAME "wled-cuisine"
  // MQTT relevé le 2026-12-12 (cfg.json) ; broker, utilisateur et mot de passe : my_config_secrets.h. Bouton (court 0,
  // long preset 2, double preset 8, publié en MQTT) : cfg.json et presets.json, gardés par l'envoi par câble (même table).
  #define WLED_MQTT_ENABLED true
  #define WLED_MQTT_TOPIC "wled/cuisine/fond"
  #define WLED_MQTT_CLIENTID "WLED-CUISINE-FOND"
  // Dernier preset appliqué = preset de démarrage (presets.cpp, ajout du fork ; une écriture de cfg.json par changement).
  // Appui court : preset 11 « Preset suivant » ({"ps":"1~10~"}), réglé le 2026-12-12 dans cfg.json et presets.json.
  #define WLED_RETIENT_PRESET

#elif defined(WLED_CARTE_ESP32_TV)
  // Ambilight TV, module actuel (ESP32 classique, avant la carte Waveshare) : valeurs relevées dans le cfg.json du module en service le 2026-12-12.
  // Pas d'IR ni de relais : défauts de WLED. MQTT, Hue, E1.31 et Alexa n'ont pas de macro : restaurer cfg.json.
  #define DATA_PINS 2              // le défaut ESP32 est 16
  #define PIXEL_COUNTS 204         // WS2812 RGB (type 22, défaut de LED_TYPES), ordre GRB (défaut)
  #define BTNPIN -1                // aucun bouton (le défaut est GPIO0)
  #define SERVERNAME "WLED-TV"
  #define MDNS_NAME "wled-tv"

#endif
