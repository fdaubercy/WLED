# Vigilances de build (WLED)

Constats du 2026-12-06, en créant l'environnement `wled-s3-N16R8` (`platformio_override.ini`, suivi par git depuis le 2026-12-07). Fiche
matériel associée : `outils_docs/materiel/CONTROLEURS_LED_WLED.md`.

## Compiler depuis PowerShell, jamais depuis Git Bash (MSYS)

Cause réelle du compilateur introuvable (diagnostic du 2026-12-06, après deux échecs) : la plateforme installe le
toolchain par `idf_tools.py` (`platform.py::_run_idf_tools_install`), qui refuse de tourner sous MSYS/MinGW :

```text
idf_tools.py installation failed (rc=1). Tail:          <- seule trace dans le journal pio
ERROR: MSys/Mingw is not supported. Please follow the getting started guide ...   <- relancé à la main
```

Le paquet `packages/toolchain-xtensa-esp-elf` reste alors une coquille (`package.json`, `tools.json`, sans `bin/`).
- Lancer `pio run` depuis PowerShell ou le terminal de VS Code (PowerShell), pas depuis Git Bash.
- Réparation d'une coquille, depuis PowerShell :
  `$env:IDF_TOOLS_PATH="C:/Users/fdaub/.platformio-wled"; & <core_dir>\penv\Scripts\python.exe <core_dir>\packages\tool-esp_install\tools\idf_tools.py --non-interactive --tools-json <core_dir>\packages\toolchain-xtensa-esp-elf\tools.json install`
  (fait le 2026-12-06 : `rc=0`, toolchain dans `<core_dir>\tools\toolchain-xtensa-esp-elf`).

## Conflit de toolchain avec le dépôt Tasmota

Premier diagnostic, incomplet à lui seul (la cause bloquante était MSYS, ci-dessus), mais le conflit de versions
reste réel : le `core_dir` séparé est gardé.

Symptôme (premier `pio run -e wled-s3-N16R8`, 15 min, après `npm ci`) :

```text
'xtensa-esp32s3-elf-g++' n'est pas reconnu en tant que commande interne ou externe
*** [.pio\build\wled-s3-N16R8\...\audio_reactive.cpp.o] Error 1
========== [FAILED] ==========
```

Cause :
- Les plateformes espressif32 de Tasmota (fork pioarduino) installent les toolchains par `idf_tools.py` dans
  `<core_dir>/tools/` ; par défaut `core_dir` = `~/.platformio`, partagé par WLED et Tasmota.
- WLED épingle la plateforme `2026.05.50` (`[esp32_idf_V5]` de `platformio.ini`), qui attend
  `toolchain-xtensa-esp-elf` **15.2.0+20251204**. Le dépôt Tasmota avait installé la **15.3.0+20261030** dans
  `~/.platformio/tools/toolchain-xtensa-esp-elf`.
- Résultat : `~/.platformio/packages/toolchain-xtensa-esp-elf` n'est resté qu'une coquille (`package.json`,
  `tools.json`, `.piopm` en 15.2.0, pas de `bin/`) et le compilateur n'est pas trouvé.
- La plateforme lit `IDF_TOOLS_PATH` dans le `core_dir` du projet (`platform.py`, ligne ~121 :
  `ProjectConfig.get_instance().get("platformio", "core_dir")`).

Parade : un `core_dir` propre à WLED, dans `platformio_override.ini` :

```ini
[platformio]
core_dir = C:/Users/fdaub/.platformio-wled
```

- Premier build long : plateforme, framework, toolchains et bibliothèques sont retéléchargés dans ce dossier.
- `pio` reste celui de `~/.platformio/penv/Scripts/pio.exe`.
- Ne pas résoudre le conflit en réinstallant la 15.2.0 dans `~/.platformio/tools` : chaque build Tasmota puis WLED
  réinstallerait l'autre version (aller-retour).

Effet de bord sur Tasmota : le build raté a réécrit `~/.platformio/packages/toolchain-xtensa-esp-elf` (coquille
15.2.0, datée du 2026-12-06 22:15). Le prochain build Tasmota peut réinstaller le toolchain, ou échouer avec la même
erreur. Remède probable, non essayé : supprimer ce dossier `packages/toolchain-xtensa-esp-elf` et relancer le build Tasmota.

## Lire le résultat d'un build

- Juger sur la ligne `[SUCCESS]` / `[FAILED]` de PlatformIO, pas sur le code de sortie d'une commande suivie de
  `| tail` (qui renvoie 0 même après un échec).
- `npm ci` est nécessaire une fois avant le premier build (interface web générée par `pio-scripts`).

## Annuaire des outils (paquet `outils_wled/`)

Les outils PC du fork sont en Python, bibliothèque standard seule. L'annuaire en est la page d'entrée : il lance et
arrête les autres outils et liste les modules WLED du réseau.

Lancement à la main, depuis PowerShell, à la racine du dépôt (`-m` ne trouve le paquet que de là) :

```powershell
& "$env:USERPROFILE\.platformio\penv\Scripts\python.exe" -u -m outils_wled.annuaire.annuaire_outils
```

Options : `--http <port>` change le port, `--local` n'écoute que sur 127.0.0.1, `--sans-navigateur` n'ouvre pas la page.

À l'ouverture du dossier dans VS Code, la tâche « Outil : annuaire WLED (http://127.0.0.1:7810) » (`.vscode/tasks.json`)
démarre l'annuaire et ouvre la page. VS Code ne lance une tâche automatique qu'après autorisation : la première fois,
« Tasks: Manage Automatic Tasks » puis Allow. Dans une seconde fenêtre, la tâche trouve l'annuaire déjà actif et
ouvre seulement sa page.

Ports : annuaire 7810, configurateur 7811, contrôle 7812, build 7813, faux module 7819 (module WLED simulé, utilisé
par les tests). Seuls l'annuaire et le faux module existent après le lot 1. L'annuaire Tasmota occupe le 7600 : les
deux annuaires tournent en même temps, chacun avec ses données et son jeton.

Données : `%LOCALAPPDATA%\outils_wled`, hors du dépôt. On y trouve les fiches de présence (`presence/`), les icônes
(`icones/`), la console de chaque outil lancé par l'annuaire (`consoles/<id>.log`), les derniers paramètres choisis
(`derniers.json`) et le jeton que l'annuaire partage avec ses outils (`jeton_commun.json`, effacé à sa sortie). La
variable `OUTILS_WLED_DOSSIER` déplace ce dossier : les tests qui écrivent des données la posent sur un dossier
temporaire.

Écoute sur 0.0.0.0 par défaut. Depuis ce PC, aucun jeton. Depuis un autre appareil, le jeton est obligatoire : il figure
dans le lien « réseau » que la console affiche, puis le serveur le pose en cookie. `--local` coupe l'accès réseau. Ce
jeton ouvre tous les outils lancés par l'annuaire, lancement et arrêt de processus compris : à réserver au réseau
privé de la maison.

Tests, depuis la racine : `-m outils_wled.tests.test_tout` lance chaque `test_*.py` du dossier l'un après l'autre
(plusieurs minutes) et finit par `VERT` ou `ROUGE : n echec(s)`. Un seul banc : `-m outils_wled.tests.<nom>`.
