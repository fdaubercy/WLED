---
chantier: annuaire-wled-lot1
titre: Annuaire WLED, lot 1 (socle, modules, détection)
objectif: Annuaire d'outils WLED sur le port 7810, lancé par VS Code, avec les modules listés et détectés, et un faux module pour les essais
statut: clos
cree: 2026-12-07
maj: 2026-12-09
famille: outils
spec: 2026-12-07-annuaire-outils-wled-design.md
source: docs/superpowers/plans/2026-12-07-annuaire-wled-lot1-socle.md
---
# Annuaire WLED, lot 1 (socle, modules, détection)

## Contexte
Plan détaillé (interfaces, tests, valeurs) : `docs/superpowers/plans/2026-12-07-annuaire-wled-lot1-socle.md`.
Une action ici = une tâche là-bas. Document de conception approuvé le 2026-12-07. Ports 7810 à 7813 et 7819 (7700 est
pris par l'outil de build Tasmota). Lots 2 à 5 : un plan suivi chacun, créé à la fin du lot précédent.

Intégration (2026-12-09) : la branche `annuaire-wled-lot1` est fusionnée dans `main` en un seul commit squash,
`b049d5e8` (pour retirer de l'historique une adresse réelle recopiée des tests Tasmota), puis supprimée. Les hash
cités dans les preuves ci-dessous sont ceux de la branche : leur contenu est entièrement dans `b049d5e8`. Corrections
de la relecture finale : `2948c0fa` (faux module visible dans le bloc Modules) et `ae76370d` (test_detection stable,
adresses de documentation, finitions), eux aussi dans `b049d5e8`. Rapports `task-N-*` : supprimés avec l'espace de
travail `.superpowers/` après la relecture finale.

## A1 — Paquet et contrôle d'accès commun
- [x] Test `test_acces_web` porté, section isolation de Tasmota ajoutée — preuve : commit 564e4e78, outils_wled/tests/test_acces_web.py
- [x] `acces_web`, `acces_barre`, `acces_repli`, `acces_icone` portés (noms `OUTILS_WLED_*`, port 7810) — preuve : commit 564e4e78 ; relecture : diff identique à TAS hors renommages
- [x] Test vert — preuve : test_acces_web VERT, 107 vérifications (task-1-report.md)
- [x] Commit — preuve : 564e4e78 sur la branche annuaire-wled-lot1

## A2 — Faux module WLED
- [x] Test `test_faux_module` écrit — preuve : commit 0759dc7d, outils_wled/tests/test_faux_module.py (14 contrôles)
- [x] `faux_module.py` (`/json/info`, `/json/nodes`, `/json/state`, CORS) — preuve : commit 0759dc7d ; relecture approuvée
- [x] Test vert — preuve : test_faux_module VERT (task-2-report.md)
- [x] Commit — preuve : 0759dc7d sur annuaire-wled-lot1

## A3 — Requête mDNS
- [x] Test `test_mdns` (paquets construits, tronqué, boucle de pointeurs, faux socket) — preuve : commit 99a57b1d, test_mdns.py (32 vérifications)
- [x] `mdns.py` (requête unicast, analyse PTR/SRV/A/TXT, envoi par interface) — preuve : commit 99a57b1d ; relecture : paquet monté à la main + fuzz 200 000 cas
- [x] Test vert, essai réel sans erreur — preuve : test_mdns VERT ; cherche() réel a trouvé un WLED (task-3-report.md)
- [x] Commit — preuve : 99a57b1d sur annuaire-wled-lot1

## A4 — Client WLED, liste des modules et fusion
- [x] Tests `test_modules` et `test_detection` — preuve : commit 9707d95f, test_modules.py + test_detection.py
- [x] `client_wled.py`, `modules.py`, `detection.py`, `modules.json` (3 modules) — preuve : commit 9707d95f ; relecture approuvée
- [x] Tests verts — preuve : 5 bancs VERT (task-4-report.md, task-4-green.txt)
- [x] Commit — preuve : 9707d95f sur annuaire-wled-lot1

## A5 — Registre, présence et lanceur
- [x] Tests `test_annuaire_registre` et `test_annuaire_lanceur` portés — preuve : commit 114b46fa
- [x] Trois modules portés, sans lieux, COM ni ponts ; lancement par `-m` — preuve : commit 114b46fa ; relecture : diff TAS limité aux éditions déclarées
- [x] Tests verts — preuve : 7 bancs VERT (task-5-green.txt)
- [x] Commit — preuve : 114b46fa sur annuaire-wled-lot1

## A6 — Serveur de l'annuaire et routes des modules
- [x] Test `test_annuaire_serveur` (routes `/modules`, aperçu, écriture, 409, sécurité) — preuve : commits 4a10657d + 189c5b88 (test_annuaire_robustesse.py)
- [x] `annuaire_outils.py` porté, trois routes ajoutées — preuve : commit 4a10657d ; manche de correction 189c5b88 (OSError, Content-Length) relue CORRIGÉ
- [x] Test vert — preuve : 8 bancs + robustesse VERT (task-6-green.txt)
- [x] Commit — preuve : 4a10657d, 189c5b88 sur annuaire-wled-lot1

## A7 — Page de l'annuaire et bloc Modules
- [x] Test `test_annuaire_page` — preuve : outils_wled/tests/test_annuaire_page.py, rouge à l'import puis VERT (task-7-red/green.txt)
- [x] `annuaire_page.py` porté, `annuaire_page_modules.py` écrit — preuve : e9b83869 (475 et 178 lignes), correctif 320af067
- [x] Test vert, capture comparée à `apercu-annuaire.png` — preuve : test_annuaire_page VERT ; captures Chrome hors dépôt (.superpowers/sdd/.../task-7-capture*.png), écarts notés au rapport
- [x] Commit — preuve : e9b83869 + 320af067, relecture opus puis relecture ciblée : CORRIGÉ

## A8 — Lancement par VS Code et finitions
- [x] Tâche VS Code `runOn: folderOpen` — preuve : 7e045a6a, tâche identique au JSON du brief (relecture : JSON valide, autres tâches intactes)
- [x] `.gitignore` (sauvegardes, wasm, cfg.json, wsec.json) — preuve : 7e045a6a, 4 motifs avec commentaire fork fdaubercy
- [x] `test_tout` vert — preuve : test_tout VERT 10/10 code 0 (task-8-green.txt) ; un passage ROUGE intermittent (test_detection, test_annuaire_lanceur sous charge) porté à la relecture finale
- [x] Recette : ouverture du dossier, seconde fenêtre, annuaire Tasmota en parallèle — preuve : 2026-12-09 19:56 : redémarrage de VS Code, annuaire lancé par Code.exe (python -u -m outils_wled.annuaire.annuaire_outils), page ouverte seule (utilisateur), une seule instance et une seule fiche 7810.json, annuaire Tasmota 7600 en même temps (les deux répondent 200) ; seconde instance testée en tâche 8 (rend la main sans prendre le port)
- [x] Section « Annuaire des outils » dans `VIGILANCES_BUILD.md` — preuve : 7e045a6a, outils_docs/environnement/VIGILANCES_BUILD.md, relu contre le code
- [x] Commit — preuve : 7e045a6a feat(outils): lancement de l'annuaire WLED a l'ouverture du dossier

## Améliorations restantes
- [ ] [projet] Plans suivis des lots 2 à 5 (build, partitions, contrôle, moteur WASM et configurateur)

## Bilan
- Ce qui a marché : exécution par un agent par tâche avec relecture après chacune ; les relectures ont attrapé deux
  défauts réels (relecture des modules perdue après écriture, `Content-Length` négatif) et la relecture finale un
  troisième (faux module jamais visible dans le bloc Modules). Recette VS Code réussie du premier coup.
- Ce qui a raté : une adresse réelle du réseau recopiée des tests Tasmota s'est retrouvée dans deux commits de la
  branche (rattrapé par la fusion squash) ; un jugement « critère atteint par un essai hors dépôt » s'est révélé faux ;
  la liste des remarques mineures a été supprimée avec l'espace de travail `.superpowers/` (reprise de mémoire dans le
  lot 2) ; `test_detection` était instable sous charge.
- Règle retenue : en portant des tests d'un autre dépôt, remplacer toute adresse IP ou MAC par une plage de
  documentation (192.0.2.x) avant le premier commit ; recopier les remarques reportées dans le plan suivi avant de
  supprimer un espace de travail.
- Cases ouvertes : « Plans suivis des lots 2 à 5 » reportée : le lot 2 a son plan (`annuaire-wled-lot2`), les lots 3
  à 5 seront créés à la fin du lot précédent.
