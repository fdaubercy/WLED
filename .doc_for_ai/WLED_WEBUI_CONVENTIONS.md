# WLED : interface web (`wled00/data`), génération des en-têtes, conventions

Vérifié sur le commit 54ad04bd (branche main, WLED 17.0.0-devV5), le 2026-12-06. Les numéros de ligne en dépendent : les revérifier après un pull. Chemins relatifs à la racine du dépôt WLED. Règles amont reprises ici : `AGENTS.md:231-237`, `docs/web.instructions.md`, `.github/copilot-instructions.md`, `.github/agent-build.instructions.md`. Cette fiche ajoute ce que le code montre (pipeline, helpers, flux de données).

## 1. Fichiers et statut

Source : `wled00/data/`. Sortie : `wled00/html_*.h` et `wled00/js_*.h`, générées, ignorées par git, à ne jamais éditer ni commiter (`AGENTS.md:237`, `.gitignore`).

| Source (`wled00/data/`) | Sortie | Variable C |
|---|---|---|
| `index.htm` (avec `index.css`, `rangetouch.js`, `index.js` inlinés ; `iro.js` est chargé au début de `index.js`, note en `index.htm:386`) | `html_ui.h` | `PAGE_index` |
| `pixart/pixart.htm` | `html_pixart.h` | `PAGE_pixart` |
| `pxmagic/pxmagic.htm` | `html_pxmagic.h` | `PAGE_pxmagic` |
| `pixelforge/pixelforge.htm` (CSS non inliné) | `html_pixelforge.h` | `PAGE_pixelforge` |
| `cpal/*` | `html_cpal.h` | `PAGE_cpal` |
| `edit.htm` | `html_edit.h` | `PAGE_edit` |
| `style.css`, `common.js`, `settings*.htm` | `html_settings.h` | `PAGE_settingsCss`, `JS_common`, `PAGE_settings`, `PAGE_settings_wifi`, `_leds`, `_dmx`, `_ui`, `_sync`, `_time`, `_sec`, `_um`, `_2D`, `_pin`, `_pininfo` |
| `usermod.htm`, `msg.htm`, `dmxmap.htm`, `update.htm`, `welcome.htm`, `liveview.htm`, `liveviewws2D.htm`, `404.htm`, `favicon.ico` | `html_other.h` | `PAGE_usermod`, `PAGE_msg`, `PAGE_dmxmap`, `PAGE_update`, `PAGE_welcome`, `PAGE_liveview`, `PAGE_liveviewws2D`, `PAGE_404`, `favicon` |
| `iro.js`, `pixelforge/omggif.js` | `js_iro.h`, `js_omggif.h` | `JS_iro`, `JS_omggif` |

Source des correspondances : `tools/cdata.js:29` (liste des sorties) et `:254-480` (appels). `edit.htm` n'est plus inliné par `writeHtmlGzipped` (ligne commentée en `:258`) mais reste produit par `writeChunks` (`:289-298`). Tous les en-têtes sont inclus par le firmware ; s'ils manquent, `pio run` échoue (« Missing `html_*.h` : `npm ci; npm run build` », `.github/agent-build.instructions.md`).

Autres dossiers de `wled00/data/` : `icons-ui/` (icônes de l'interface), `cpal/`, `pixart/`, `pixelforge/`, `pxmagic/` (outils annexes).

## 2. Génération (`tools/cdata.js`)

- Commandes : `npm run build` (génère), `npm run build -- -f` ou `--force` (force), `npm run dev` (surveillance, `package.json:13`), `npm test` (`node --test`, test unique `tools/cdata-test.js`).
- Chaîne pour les pages complètes (`writeHtmlGzipped`, `cdata.js:137-160`) : inline des CSS et scripts (`web-resource-inliner`), remplacement de `##VERSION##` par la version de `package.json` et des URL de dépôt par celle de `package.json` (`adoptVersionAndRepo`, `:94-107` ; exemple d'usage `data/settings_sec.htm:83`, `:88`), minification (`html-minifier-terser`, `clean-css`), gzip niveau maximal, tableau C `PROGMEM`.
- Chaîne pour les fichiers de `writeChunks` (`:162-203`) : même minification, puis `gzip` (tableau d'octets), `plaintext` (chaîne brute, utilisé par `msg.htm`) ou `binary` (favicon). Certains fichiers passent par une fonction `mangle` : `style.css` (`%%` devient `%`, `:322-325`), `usermod.htm` (retire l'hôte d'un `fetch` de développement, `:416-417`), `msg.htm` et `dmxmap.htm` (gabarits `%MSG%`, `%DMXVARS%`).
- Pas de rebuild inutile : `isAlreadyBuilt()` (`:226-240`) compare les dates de `wled00/data`, `package.json` et `cdata.js` à la plus ancienne des sorties ; une sortie manquante force le rebuild. `NODE_ENV=test` neutralise le script (`:244-246`) pour les tests.
- Chaque page gzippée est stockée avec `const uint16_t <nom>_length` (`cdata.js:155`, `:175`, `:186`) : une page ne peut pas dépasser 65535 octets après gzip. Une page `plaintext` n'a pas cette longueur. Mesures locales du 2026-12-06 sur les en-têtes générés (non versionnés, réécrits à chaque build) : page principale 39940 octets, `settings_leds` 12816, `settings_um` 3151, `common.js` 3671, `style.css` 951.
- `WEB_BUILD_TIME` (horodatage Unix de la génération) est écrit en tête de chaque en-tête simple (`cdata.js:54-55`) : sert à invalider le cache du navigateur.
- Le build PlatformIO relance `npm ci` et `npm run build` à chaque `pio run` (`pio-scripts/build_ui.py:11-16`).

## 3. Conventions de code (`AGENTS.md:231-237`, `docs/web.instructions.md`)

- Indentation par tabulations pour HTML, JavaScript et CSS. camelCase pour fonctions et variables. En C++ (hors sujet ici) : 2 espaces.
- Réutiliser les helpers de `wled00/data/common.js` (386 lignes) au lieu de dupliquer. Abréviations en usage : `d` pour `document`, `gId()` pour `getElementById()`.
- Fichiers clés : `index.htm` (interface principale), `index.js` (3624 lignes, logique et mises à jour), `settings*.htm`, `*.css` (inlinés au build), `common.js`.
- Deux vues, « normale » et « simplifiée » : une modification d'une vue ne doit pas casser l'autre. La vue simplifiée est un réglage de l'appareil : `cfg.json` `id.sui` (`cfg.cpp:63`, `:914`), exposé par `/json/info` sous `simplifiedui` (`json.cpp:771`), lu par `index.js:16`, `:655`.
- Couleurs utilisables en mode sombre (défaut) et clair (option « I hate dark mode », `settings_ui.htm:252`). Le thème de l'interface est stocké côté navigateur : `localStorage` clé `wledUiCfg` (`index.js:112`, `:252`), `cfg.theme.base` valant `light` ou `dark` (`:101`, `:124`).
- Accessibilité : viser les navigateurs de bureau (pointeur) et tactiles ; le clavier complet n'est pas exigé (`docs/web.instructions.md`).
- `common.js` affiche un bandeau « DEVELOPMENT BUILD ... NOT FOR PRODUCTION USE » sur toute page qui le charge, hors iframe, sauf si la page pose `window.__noDevBanner = true` avant le chargement (`common.js:3-29`).

### Helpers de `common.js` (lignes)

| Helper | Ligne | Rôle |
|---|---|---|
| `gId`, `cE`, `gEBCN`, `gN` | 33-36 | raccourcis DOM |
| `isE`, `isO`, `isN`, `isF`, `isI` | 37-42 | tests de type |
| `toggle`, `tooltip` | 43-44 | classe `hide`, infobulles |
| `loadResources`, `loadJS` | 82, 114 | chargement séquentiel de CSS et JS (nouvel essai après 100 ms) |
| `getLoc`, `getURL` | 133, 155 | base d'URL en mode fichier (`file:`) ou derrière un proxy |
| `esc`, `safeUrl` | 157, 159 | échappement HTML, filtre d'URL (à utiliser sur tout texte distant inséré en `innerHTML`) |
| `showToast`, `uploadFile` | 162, 171 | messages, envoi de fichier |
| `connectWs`, `sendDDP` | 193, 216 | WebSocket et trames DDP |
| `fetchPinInfo`, `makePinSelect`, `unmakePinSelect`, `getOwnerName`, `getCaps` | 281, 306, 359, 254, 266 | sélecteurs de pins et propriétaires |
| `addOption` | 374 | ajoute une option à un `select` |

## 4. Flux de données firmware et interface

- Routes principales : `/settings` (GET `wled_server.cpp:382`, POST `:413`), `/json` et ses sous-adresses (`:417`), `/edit` (`:243`), `/update`, `/upload`, `/liveview` et `/liveview2D` (`:358`, `:363`), WebSocket `/ws` (`wled.h:784-785`).
- Sous-pages de réglages : `SUBPAGE_*` (`const.h:575-592` : menu 0, wifi 1, leds 2, ui 3, sync 4, time 5, sec 6, dmx 7, um 8, update 9, 2D 10, pins 11). `serveSettings()` (`wled_server.cpp:746`) choisit la sous-page d'après l'URL.
- Valeurs des formulaires : chaque page charge `/settings/s.js?p=<N>` (ex. `data/settings_leds.htm:109`, `settings_um.htm:44`). `serveSettingsJS()` (`wled_server.cpp:719`) génère une fonction `GetV()` qui remplit le formulaire (`:739`), à partir de `getSettingsJS()` (`xml.cpp:203`). Un formulaire envoyé en POST arrive dans `handleSettingsSet()` (`set.cpp:14`, appelé en `wled_server.cpp:791`).
- Page des LED (`xml.cpp:330-358`) : le firmware envoie `appendGPIOinfo()` (`d.um_p`, `d.rsvd`, `d.ro_gpio`, `d.max_gpio`, `d.touch`, `d.adc`, voir `WLED_LED_GPIO_USERMODS.md`), les types de LED (`d.ledTypes`, `BusManager::printLEDTypesJSON`) et `bLimits(...)` avec 12 paramètres dans cet ordre : identifiant de plateforme, `MAX_LEDS_PER_BUS`, `MAX_LED_MEMORY`, `MAX_LEDS`, `WLED_MAX_COLOR_ORDER_MAPPINGS`, `WLED_MAX_DIGITAL_CHANNELS`, `WLED_MAX_RMT_CHANNELS`, `WLED_MAX_PARHW_CHANNELS`, `WLED_MAX_BB_CHANNELS`, `WLED_MAX_ANALOG_CHANNELS`, `WLED_MAX_BUTTONS`, taille de tampon DMA. Ajouter une limite côté firmware suppose donc de toucher `xml.cpp` et la page.
- Page des usermods (`settings_um.htm`) : `fetch('/json/cfg')` (`:25`) puis `/settings/s.js?p=8` (`:44`). Côté firmware, `UsermodManager::appendConfigData()` ajoute les appels d'aide (`addDropdown`, `addOption`, `addInfo`) pour décorer les champs (`xml.cpp:746-762`).
- Pins : `fetchPinInfo()` (`common.js:281`) lit `/settings/s.js?p=11` puis `/json/pins` (`json.cpp:1112` et suivantes) et met en cache dans `d.pinsData`.
- API JSON : `json_target` (`json.cpp:1354` et suivantes) distingue `state`, `info`, `si`, `nodes`, `eff`, `palx`, `fxda`, `net`, `cfg`, `pins`, `live` (ce dernier avec `WLED_ENABLE_JSONLIVE`). `AGENTS.md:90-93` : diagnostiquer avec un build de debug ; les réponses JSON peuvent induire en erreur.
- Presets côté interface : `index.js:505` envoie un fichier vers `/presets.json`, `:513` le récupère.
- Page utilisateur optionnelle : `WLED_ENABLE_USERMOD_PAGE` sert `usermod.htm` (`wled_server.cpp:491-493`).
- Stockage navigateur observé dans `index.js` : `wledUiCfg` (thème et options), `locIp` (adresse du WLED en mode fichier, `:234-237`), `pcm`, `wledPmt`, `wledP` (cache de presets).

## 5. Tester une modification

Procédure amont (`.github/agent-build.instructions.md`) :

```text
npm run build
cd wled00/data && python3 -m http.server 8080
ouvrir http://localhost:8080/index.htm
```

Contrôles demandés après toute modification : page chargée sans erreur JavaScript (console), navigation entre l'interface et les réglages, sélecteur de couleur et luminosité, choix d'un effet et de ses paramètres, validation d'un formulaire de réglages. Puis `npm test`.

Limites relevées dans le code : ce serveur ne fournit que des fichiers statiques. Hors mode `file:`, `getLoc()` (`common.js:133-153`) ne redirige pas vers un appareil : les appels `/json` visent alors le serveur local. Pour dialoguer avec un vrai WLED, ouvrir le fichier en `file:` (la page demande l'adresse IP et la garde dans `locIp`), le firmware envoyant des en-têtes CORS permissifs (`wled_server.cpp:352-354`). Une modification de `settings*.htm` dépend en plus du `s.js?p=N` généré par le firmware : sans appareil, ces pages ne se remplissent pas.

## 6. Pièges

- Éditer un `html_*.h` est inutile : la prochaine génération l'écrase.
- Un build qui semble ignorer une modification : vérifier les dates (`isAlreadyBuilt`), ou forcer avec `-f`.
- Les pages de réglages passent par `GetV()` généré en C++ : un nouveau champ demande la page, `xml.cpp` (valeur à afficher) et `set.cpp` (lecture à l'enregistrement), ainsi qu'une entrée dans `cfg.cpp` s'il est persistant.
- Une page gzippée au-delà de 65535 octets ne tient pas dans `uint16_t` : surveiller la longueur affichée par `npm run build`.
- La compatibilité entre vues (normale, simplifiée), thèmes (sombre, clair) et ESP8266 (peu de mémoire) fait partie des critères de relecture amont.
