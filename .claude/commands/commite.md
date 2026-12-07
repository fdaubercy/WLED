---
description: Commite le travail en cours selon les règles du dépôt WLED (et pousse sur origin avec l'argument « pousse », après preparateur-push)
argument-hint: "[pousse] [précision sur le périmètre ou le message]"
---

Commite le travail demandé dans ce dépôt (fork personnel de wled/WLED, branche `main`), selon ses règles.
Arguments : `$ARGUMENTS` (`pousse` = pousser sur `origin` après le commit ; tout autre texte précise le périmètre ou le message).

Règles sources, à ne pas contredire : `AGENTS.md` et `CONTRIBUTING.md` du dépôt, les règles globales de l'utilisateur,
et `tasks/lessons.md` s'il existe (chercher « commit », « push » par mot-clé).

## 0. Accord préalable

`AGENTS.md` (section « Required User Agreement ») exige, avant de modifier des fichiers, de commiter, de pousser ou d'ouvrir
une PR, l'accord explicite de l'humain dans la conversation en cours. Si cet accord n'a pas déjà été donné ici, afficher
l'avis de `AGENTS.md` et attendre un oui clair avant d'aller plus loin (donné pour la première fois le 2026-12-07 ;
`AGENTS.md` le demande à chaque conversation). Depuis `/commite`, ne jamais poster de réponse à un
reviewer ni créer d'issue : seulement des commits locaux (et le push demandé).

## 1. État des lieux (lecture seule)

1. `git status --porcelain` et `git diff --stat HEAD` ; lire le diff des fichiers du périmètre.
2. Classer chaque fichier modifié ou nouveau :
   - **Travail de cette session** (ou désigné dans les arguments) : à commiter.
   - **JAMAIS ajoutés** : `wled00/html_*.h` et `wled00/js_*.h` (générés par `npm run build`, `AGENTS.md` : « NEVER edit or commit »),
     `wled00/my_config_secrets.h`, `AGENTS.local.md`, `.claude/settings.local.json`,
     `.claude/agent-memory-local/`, `build_output/`, `node_modules/`, `.pio/`, `logs/`, tout `cfg.json` ou `wsec.json` exporté
     (tous ignorés par git : jamais de `git add -f`).
   - **`outils_docs/`, `.doc_for_ai/`, `graphify-out/`, `tasks/`** (docs perso du fork, carte graphify, fichiers de
     session) : ne les ajouter que si l'utilisateur le demande ; les lister et demander.
   - **`package-lock.json`, `platformio.ini`, tout fichier qu'on n'a pas touché dans cette session** : ne pas les ajouter
     sans accord ; les lister et demander.
3. Si un nouveau dossier est ajouté : `git check-ignore -v <dossier>/x` (un nom générique comme `build` ou `logs` peut être
   ignoré par l'amont).
4. Build : `AGENTS.md` demande un build firmware réussi (`pio run -e <env>`) et `npm test` verts avant de conclure sur un changement
   de code. Ne lance AUCUN build ici (une compilation peut tourner en arrière-plan) : vérifier qu'une preuve existe dans la
   conversation (`[SUCCESS]` de PlatformIO) ; sinon le dire à l'utilisateur et demander s'il faut builder avant de commiter.

## 2. Contrôle de secrets : une porte, pas un log

Dans un appel **SEUL**, jamais enchaîné au commit, sur les fichiers qui seront ajoutés :

```
M='s/^(\+?[[:space:]]*"[^"]*"[[:space:]]*:).*/\1 ***/; t; s/^([^"]*)".*/\1***/; t; s/^([^=:]*)[=:].*/\1***/; t; s/^.*$/[mot-cle] ***/'
git diff HEAD -- <fichiers> | grep '^+' | grep -i -E 'pass(word)?|psk|pwd|secret|token|api[_-]?key|Authorization|Bearer|CLIENT_PASS' | sed -E "$M"
```

Lire le résultat. Une valeur nouvelle qui ressemble à un secret : s'arrêter et demander. Le dépôt est PUBLIC : aucun mot de
passe Wi-Fi, OTA ou MQTT dans un fichier suivi. `wled00/my_config.h` et `platformio_wled_cenv.ini` sont SUIVIS (sections par
carte) : les secrets vivent dans `wled00/my_config_secrets.h` (ignoré), inclus par `my_config.h`.

Puis lancer en PLUS, avant de commiter (lecture seule, leur rapport se lit avant le commit ; un « bloquant » arrête) :
- l'agent `controleur-secrets` sur les fichiers retenus, toujours ;
- l'agent `relecteur-docs` si un `.md` de `AGENTS.md`, `docs/`, `.github/`, `outils_docs/` ou `.claude/` est dans le lot, au jugement.
Plusieurs sessions peuvent travailler dans les mêmes fichiers : ne commiter que SES passages. Pour un fichier partagé, indexer
par hunks (`git diff -U0` filtré puis `git apply --cached --unidiff-zero --recount`), pas par fichier entier, et le dire dans
le compte rendu.

## 3. Commit

- **Avant le `git add`** : exécuter `/graphify --update` (règle globale de l'utilisateur : jamais de commit sans lui ; il crée la
  carte `graphify-out/` si elle n'existe pas encore). Ordre : `/graphify --update`, puis `git add`, puis `git commit`.
- `git add` des fichiers retenus, **nommés un par un** : jamais `git add -A` ni `git add .`.
- Message **en français, sans accents** (précédent d'encodage cassé sous Windows), titre avec préfixe conventionnel (`feat:`,
  `fix:`, `docs:`, `chore:`, `refactor:`, `test:`, portée optionnelle `fix(usermod):`), corps qui dit le pourquoi.
- **Pas de trailer `Co-Authored-By`** par défaut (règle de l'utilisateur, sauf `attribution.commit` défini dans
  `.claude/settings.json` : alors le harnais l'ajoute, ne pas le doubler).
- **Exception : contribution destinée à wled/WLED** (décision de l'utilisateur du 2026-12-07). Pour un lot qui part en PR
  vers l'amont, appliquer `AGENTS.md` à la place des deux règles ci-dessus : message en anglais, trailer
  `Co-authored-by: MODEL NAME/VERSION (AGENT PLATFORM) <EMAIL>`, PR sans préfixe `feat:`/`fix:` dans le titre, déclaration
  de l'aide de l'IA, gabarit `.github/PULL_REQUEST_TEMPLATE.md`. Ne pas y embarquer les fichiers propres au fork
  (`platformio_wled_cenv.ini`, `platformio_override.ini` (`AGENTS.md:336`), `wled00/my_config.h`, la ligne `extra_configs` de `platformio.ini`, `outils_docs/`,
  `outils_wled/`, `.claude/`, `.doc_for_ai/`, `tasks/`). Dans le doute sur la destination d'un lot, demander.
- Un seul commit par appel d'outil. Plusieurs commits thématiques : plusieurs appels, en vérifiant le résultat de chacun ;
  ne jamais les chaîner par `&&`.
- Passer le message par un heredoc **bash** (`git commit -F - <<'EOF' ... EOF`) dans l'outil Bash, ou par une here-string
  `@'...'@` dans l'outil PowerShell : jamais l'une dans l'autre.

## 4. Push : seulement avec l'argument `pousse`

- Sans l'argument, ne pas pousser ; le rappeler en une ligne.
- Avec `pousse` : lancer d'abord l'agent `preparateur-push` (plage complète, secrets, branche, retard d'origin, fichiers
  générés). Verdict « STOP » : ne pas pousser, dire pourquoi. Verdict « on peut pousser » : pousser avec la commande qu'il
  donne (`git push origin <sha>:main`, sha relu). Jamais `--force`, jamais vers `upstream`. Hors `/commite`, même règle :
  `preparateur-push` avant tout push demandé.

## 5. Compte rendu

Hash et titre du ou des commits, fichiers inclus, fichiers laissés de côté et pourquoi (dont les fichiers générés ou
ignorés), résultat de `/graphify --update`, état du build (preuve ou absence de preuve), état du push.
