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
