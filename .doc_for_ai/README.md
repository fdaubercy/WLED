# .doc_for_ai : références WLED pour une IA qui travaille sur ce dépôt

Fiches techniques denses, tirées du code de ce fork (fork personnel de wled/WLED), avec chemins de fichiers et numéros de ligne. Elles complètent `AGENTS.md`, `.github/*.md` et `docs/*.instructions.md` (référence prioritaire pour le style C++, les PR et la sécurité) sans les recopier. Elles notent surtout les endroits où le code contredit les exemples ou la doc.

Ancrage : commit 54ad04bd (branche main, WLED 17.0.0-devV5), relevé le 2026-12-06. Un numéro de ligne se revérifie après un pull. Les envs et la config perso du fork (`platformio_wled_cenv.ini`, `wled00/my_config.h`) étaient en cours de réorganisation, non commités, à cette date : voir la section 5 de la première fiche.

| Fiche | À lire pour |
|---|---|
| `WLED_BUILD_ENVIRONNEMENTS.md` | compiler : ordre `npm`/`pio`, scripts de `pio-scripts/`, plateformes et versions épinglées, familles d'envs (ESP32, S3, C3, ESP8266), partitions, override et `custom_usermods`, defines de compilation vérifiés, vigilances (PowerShell et non Git Bash, `core_dir` séparé de Tasmota, lire `[SUCCESS]`/`[FAILED]`) |
| `WLED_LED_GPIO_USERMODS.md` | brancher et configurer : types de LED et bus, pilotes RMT/parallèle, `PinManager`, GPIO réservés (PSRAM octale et USB de l'ESP32-S3), défauts de broches, `cfg.json` et presets, écriture d'un usermod, exemple audioreactive (micro I2S) |
| `WLED_WEBUI_CONVENTIONS.md` | toucher à l'interface : `wled00/data`, génération des `html_*.h` par `tools/cdata.js`, limite de 64 Kio par page, helpers de `common.js`, flux de données firmware et interface (`s.js?p=N`, `/json/cfg`, `/json/pins`), test local |

Ordre conseillé : la fiche build d'abord (rien ne se teste sans compiler), puis celle qui touche à la tâche.

Règles amont à connaître (détail dans `AGENTS.md`) : notice d'accord de l'utilisateur avant d'éditer le dépôt wled/WLED (`AGENTS.md:24`), trailer `Co-authored-by:` sur les commits (`:49`), marqueurs `// AI:` autour du code généré (`:144`), `platformio.ini` sous approbation d'un mainteneur pour une PR amont (`:335`), langue du dépôt amont : l'anglais (`:329`). Ces fiches sont en français, comme `outils_docs/` ; elles ne sont pas destinées à une PR amont. Ne jamais éditer ni commiter les `wled00/html_*.h` et `wled00/js_*.h` générés.

Hors de ce dossier : `outils_docs/` rassemble les notes personnelles (matériel, vigilances de build), écrites pour l'humain ; leurs broches de cartes viennent de sources constructeur non vérifiées ici.

Convention de lecture des fiches : `fichier:ligne` ou `fichier:ligne-ligne` pointent vers le commit d'ancrage, sauf mention contraire. Ce qui n'a pas pu être vérifié est dit en toutes lettres (« non vérifié », « non tracé », « non observé »).
