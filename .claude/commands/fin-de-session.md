---
description: Prépare la passation vers une nouvelle conversation (état du chantier, leçons, mémoire, mini-export lu par /reprise-session)
argument-hint: "[sujet court de la session]"
---

Prépare la passation de cette conversation vers une nouvelle. Sujet : `$ARGUMENTS` (sinon, le déduire).
But : que la conversation suivante reparte **à froid** avec le minimum de contexte, sans rien perdre.
Ne rien commiter (proposer `/commite` à la fin). Rester bref : ce qui est écrit sera relu en entier.

## 1. Inventaire (lecture seule)

- Lister les demandes de l'utilisateur dans cette conversation, dans l'ordre.
- Pour chacune : statut ✅ finalisée / 🔶 partielle / ❌ à faire, avec une **preuve vérifiable**
  (hash de commit, fichier:ligne, sortie de test ou ligne `[SUCCESS]` de PlatformIO). Pas de ✅ sans preuve.
- Repérer toute action interrompue en cours d'exécution (build `pio run` ou `npm run build` lancé, flash en cours, édition non
  relue, script lancé). Pour un build de fond : env, commande, chemin du journal, et s'il tourne encore (`tasklist`).
- `git status --short` : fichiers modifiés non commités, et qui les a modifiés (cette session ou l'utilisateur).

## 2. État du chantier

Si un chantier se poursuit (usermod, effet, interface web, réglage d'env perso), noter dans le mini-export : l'env
PlatformIO visé, le port COM, la dernière commande de build et son résultat, les fichiers en cours d'édition, les décisions
tranchées dans cette session. Remplacer ce qui est périmé au lieu d'empiler.

## 3. Leçons et mémoire

- `tasks/lessons.md` (le créer avec un en-tête vide s'il n'existe pas) : ajouter, en append uniquement, chaque correction de
  l'utilisateur pas encore notée, au format `[AAAA-MM-JJ] | ce qui s'est mal passé | règle à suivre`.
- Mémoire du projet : créer ou mettre à jour un fichier seulement pour un fait durable et non dérivable du dépôt (décision,
  préférence, piège d'environnement), et son pointeur dans `MEMORY.md`.

## 4. Mini-export de passation

Écrire `tasks/export-session-AAAA-MM-JJ-<sujet>.md` (c'est là que `/reprise-session` le cherche),
**60 lignes au plus** :

```
# Passation : <sujet> (<date heure>)
Branche : <branche> · Dernier commit : <hash titre> · Non commités : <liste courte>

| # | Demande | Statut | Preuve | Reste à faire |
|---|---------|--------|--------|---------------|

## Actions interrompues
## Prochaine action (une seule, précise)
## À lire en premier (fichiers, dans l'ordre)
## Pièges rencontrés dans cette session
```

## 5. Compte rendu à l'utilisateur

- Fichiers mis à jour (leçons, mémoire, export).
- Ce qui n'est pas commité : proposer `/commite`.
- La ligne à coller dans la nouvelle conversation : `/reprise-session C:\Users\fdaub\Documents\Github\WLED`
