# Format des plans suivis (`tasks/plans/<chantier>.md`)

Copie WLED (2026-12-07) du format du fork Tasmota. Référence lue par Claude, par le mod `suivi-plan`
(source : dépôt Tasmota, `.claude/mods/suivi-plan/`, installé pour tous les projets) et par l'extension
VS Code `fdaubercy.suivi-plan` (source : dépôt Tasmota, `outils_docs/vscode/suivi-plan/`). Les fichiers dont le nom commence
par `_` (comme celui-ci) ne sont pas des plans.

## Squelette

```markdown
---
chantier: voie-modbus          # nom court, = nom du fichier sans .md
titre: Fin des correctifs « voie ModBus »
objectif: Une phrase : le but principal du plan   # (pas de « # » dans le texte)
statut: actif                  # actif | en-pause | clos
cree: 2026-10-18
maj: 2026-10-18
famille: outils                # outils | build | materiel | methode (familles du dépôt WLED)
parent: autre-plan             # plan dont celui-ci découle, même famille (facultatif ; racine de l'arbre sinon)
liens: plan-a, plan-b          # plans voisins, toutes familles (facultatif)
spec: 2026-11-09-xxx-design.md # spec(s) de docs/superpowers/specs/ (facultatif)
source: reprendre-serialized-firefly.md   # plan d'origine dans ~/.claude/plans (facultatif)
reprise: tasks/reprise-chantier-modbus-grenier.md                 # (facultatif)
---
# Fin des correctifs « voie ModBus »

## Contexte
Texte libre : pourquoi ce plan, décisions prises. Non compté.

## A1 — Titre de l'action correctrice
- [x] Sous-étape faite — preuve : banc_test_modbus.py 309/309
- [ ] Sous-étape à faire
  - [ ] Sous-étape imbriquée (compte comme une étape)

## A2 — Autre action
- [ ] …

## Améliorations restantes
- [ ] [conversation] À faire dans cette conversation
- [ ] [projet] À faire plus tard dans le projet (sans étiquette = projet)

## Vérification
Texte libre. Non compté.

## Bilan
Obligatoire à la clôture (voir « Règles d'usage »). Texte libre, non compté.
```

## Règles de calcul

- Une **action** est un titre `## A<n> — titre` (séparateurs acceptés : `—`, `–`, `-`, `.`, `:`). Une action ajoutée
  après coup peut porter une lettre minuscule (`## A1b — titre`) : elle compte comme une action à part entière.
- Une **étape** est une case `- [ ]` ou `- [x]` placée sous une action, imbrication comprise.
- **% d'une action** = étapes cochées / étapes. Une action sans étape vaut 0 % et lève une alerte.
- **% global** = moyenne des % des actions (chaque action pèse autant).
- Les cases des autres sections (Contexte, Améliorations restantes, Vérification) ne comptent pas.
- Tout ce qui est dans un bloc de code est ignoré.

## Règles d'usage

- **Cocher une étape seulement après l'avoir vérifiée**, avec sa preuve après ` — preuve : `
  (commit, `fichier:ligne`, sortie d'un banc). Pas de coche sans preuve (même règle que `/fin-de-session`).
- Mettre à jour `maj:` à chaque modification.
- **Index des plans** : pas d'index ni de script `index_plans.mjs` dans le dépôt WLED (outillage du fork Tasmota
  seulement).
- Ce qui reste hors du plan va dans « Améliorations restantes », avec son étiquette.
- Plan fini (100 %) : `statut: clos`. Plusieurs plans peuvent être `actif` ; la ligne
  d'avancement montre le plus récemment modifié.
- **Bilan à la clôture** : un plan passé en `statut: clos` porte une section `## Bilan` (en dernier, avant ou après
  « Vérification ») avec quatre rubriques : ce qui a marché, ce qui a raté, la règle retenue (à remonter dans
  `tasks/lessons.md` ou dans le document de référence du sujet), et les cases ouvertes, chacune **reportée** (vers
  quel plan, ou « sans plan destinataire ») ou **abandonnée** (pourquoi) ; une case ouverte n'est jamais cochée pour
  fermer le plan.
- **Plan d'une conversation** : une conversation suit le plan qu'elle a validé (ExitPlanMode), édité
  ou ouvert (`/suivi ouvrir`) ; `/suivi suivre <chantier>` la rattache à la main, `/suivi detacher`
  la libère (le plan reste intact). Quand l'onglet actif est une conversation Claude, la vue de droite
  montre SON plan, ou « aucun plan » ; un onglet de fichier ne change rien ; « Choisir le plan » vaut
  jusqu'au prochain passage sur une conversation. Rattachements : `%USERPROFILE%\.claude\suivi-plan\conversations\<session>.json`.
