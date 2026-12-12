---
chantier: annuaire-wled-lot2
titre: Annuaire WLED, lot 2 (compilation, téléversement, sauvegardes)
objectif: Outil de build WLED sur le port 7813 qui compile, téléverse par câble ou par le réseau après sauvegarde, vérifie le redémarrage et restaure les sauvegardes, validé sur le faux module
statut: clos
cree: 2026-12-09
maj: 2026-12-12
famille: outils
parent: annuaire-wled-lot1
spec: 2026-12-07-annuaire-outils-wled-design.md
source: docs/superpowers/plans/2026-12-09-annuaire-wled-lot2-build.md
---
# Annuaire WLED, lot 2 (compilation, téléversement, sauvegardes)

## Contexte
Plan détaillé (interfaces, tests, valeurs) : `docs/superpowers/plans/2026-12-09-annuaire-wled-lot2-build.md`.
Une action ici = une tâche là-bas. Décisions de l'utilisateur du 2026-12-09 : l'arrêt immédiat coupe aussi un envoi
réseau ; seuls les builds d'envs de ce dépôt bloquent l'outil ; port COM proposé par pyserial et gardé par l'outil,
sans réécrire `platformio_wled_cenv.ini`. Écarts de la spec démentis par le firmware (version, PIN, dossier des
sauvegardes) corrigés en A12.

## A1 — Reports du lot 1
- [x] Tests (serveur exclusif, port validé, fiche corrompue, fiche morte, marge de détection, route / du faux module) — preuve : commit 464bf064, outils_wled/tests/test_serveur_commun.py, ROUGE puis VERT (task-1-report.md)
- [x] `commun/serveur.py` et corrections ; `test_annuaire_serveur` découpé — preuve : 464bf064 (test_annuaire_routes.py créé), 8b3e9413 (lit_fiches rattrape OSError, relecture : corrigé)
- [x] `test_tout` vert — preuve : 12 bancs VERT (task-1-report.md), test_modules VERT après le renommage d'env
- [x] Commit — preuve : 464bf064 et 8b3e9413

## A2 — Métadonnées du firmware
- [x] Test `test_build_metadonnees` — preuve : f13267ca, outils_wled/tests/test_build_metadonnees.py, ROUGE puis VERT (task-2-report.md)
- [x] `build_metadonnees.py` (structure WSTS, release normalisée) — preuve : f13267ca ; firmware réel wled-esp32-cuisine lu : release ESP32 (relecture : approuvée)
- [x] Test vert — preuve : test_tout 13 bancs VERT (task-2-report.md)
- [x] Commit — preuve : f13267ca

## A3 — Faux module étendu
- [x] Tests (OTA, PIN, upload, redémarrage, skipValidation avant le fichier) — preuve : 00351dea et 063652b7, test_faux_module 102 OK, ROUGE puis VERT (task-3-report.md)
- [x] `faux_module_routes.py` et options du faux module — preuve : 00351dea, corrigé en 063652b7 (envoi tronqué ignoré, type JSON exigé), re-relecture : approuvée
- [x] Test vert — preuve : test_tout 13 bancs VERT (task-3-report.md, rapport de correction)
- [x] Commit — preuve : 00351dea, 063652b7

## A4 — Client HTTP vers un module
- [x] Test `test_build_http` — preuve : d83c492d, 55 contrôles OK, ROUGE (ImportError) plus 6 mutations (task-4-report.md)
- [x] `build_http.py` (requête, multipart, refus précoce, PIN, état OTA) — preuve : d83c492d, relecture : approuvée
- [x] Test vert — preuve : test_tout 14 bancs VERT (task-4-report.md)
- [x] Commit — preuve : d83c492d

## A5 — Envs, ports COM, builds en cours
- [x] Test `test_build_envs` — preuve : 6306c4d2, 43 contrôles, ROUGE sur squelette (31 KO) puis VERT, 9 mutations (task-5-report.md)
- [x] `build_envs.py` — preuve : 6306c4d2 ; vrai dépôt : cuisine ESP32, deux S3 ESP32-S3_16MB_opi ; relecture : approuvée
- [x] Test vert — preuve : test_tout 15 bancs VERT (task-5-report.md)
- [x] Commit — preuve : 6306c4d2

## A6 — Suivi de la sortie de pio et faux pio
- [x] Test `test_build_progression` — preuve : 7fc858ab puis 2762bb46, 109 contrôles, ROUGE avant chaque correction, 12 mutations tuées (task-6-report.md)
- [x] `build_progression.py` et `tests/faux_pio.py` — preuve : 7fc858ab et 2762bb46 ; journal réel cuisine : 309 fichiers, Flash 1334963/1572864 ; sortie esptool 5.2.0 comparée au vrai progress_bar ; relecture et re-relecture approuvées
- [x] Test vert — preuve : test_tout 16 bancs VERT (task-6-report.md, correction tour 1)
- [x] Commit — preuve : 7fc858ab, correction 2762bb46

## A7 — Sauvegardes de configuration
- [x] Test `test_build_sauvegarde` — preuve : c761d294 puis 8a072ba5 et 80ab65c1, 99 contrôles, ROUGE avant chaque correction, 21/22 puis 10/10 mutations tuées (task-7-report.md)
- [x] `build_sauvegarde.py` — preuve : c761d294, corrections 8a072ba5 (purge pendant restauration, PinRefuse) et 80ab65c1 (purge manquée) ; relecture, re-relecture puis vérification du diff du tour 2 par le contrôleur
- [x] Test vert — preuve : test_tout 17 bancs VERT ; banc relancé par le contrôleur sur 80ab65c1 : VERT
- [x] Commit — preuve : c761d294, corrections 8a072ba5 et 80ab65c1

## A8 — Téléversement par le réseau
- [x] Test `test_build_ota` — preuve : 194a9fc3 puis 9c8dda0b, 56 contrôles, ROUGE avant, 29 puis 6 mutations tuées (task-8-report.md)
- [x] `build_ota.py` — preuve : 194a9fc3 (attente du retour partagée dans build_http), correction 9c8dda0b (preuve d'uptime avec temps écoulé, arrêt tardif documenté) ; relecture approuvée, diff de correction vérifié par le contrôleur
- [x] Test vert — preuve : test_tout 18 bancs VERT (task-8-report.md, correction tour 1)
- [x] Commit — preuve : 194a9fc3, correction 9c8dda0b

## A9 — Série d'actions par env
- [x] Test `test_build_serie` — preuve : 6d03053c puis 16140b3f, 3 bancs (serie 123, reseau 38, arret 41 contrôles), ROUGE avant, 31 + 3 mutations tuées (task-9-report.md)
- [x] `build_serie.py` — preuve : 6d03053c, correction 16140b3f (pins/forcer validés avant le verrou, liste blanche des cibles du faux pio, journal avant Popen, tue_arbre avec repli) ; nobuild erase_upload ratifié, à mesurer en recette ; diff de correction vérifié par le contrôleur
- [x] Test vert — preuve : test_tout 21 bancs VERT ; bancs serie, reseau, arret et progression relancés VERT par le contrôleur le 2026-12-12
- [x] Commit — preuve : 6d03053c, correction 16140b3f

## A10 — Serveur de l'outil et tuile de l'annuaire
- [x] Test `test_build_web`, bancs du registre mis à jour — preuve : 0eb64931 puis b04d8d80 (test_build_web, test_build_web_sauvegarde, test_serveur_commun +23, bancs de l'annuaire), ROUGE avant (task-10-report.md)
- [x] `build_web.py` et entrée du registre — preuve : 0eb64931, 7d14a6d7 (arret_refuse), correction b04d8d80 (aides longueur_corps/jette communes, exclusion lancement/sauvegarde), c747ca7a (refus 403/404 de l'annuaire sans RST) ; diffs de correction vérifiés par le contrôleur
- [x] `test_tout` vert — preuve : 23 bancs VERT sur poste calme le 2026-12-12 (contrôleur) ; après c747ca7a, test_annuaire_routes 10/10 et robustesse 4/4 VERT
- [x] Commit — preuve : 0eb64931, 7d14a6d7, b04d8d80, c747ca7a

## A11 — Page de l'outil
- [x] Test `test_build_page` — preuve : cabf3e3a ; ROUGE initial non conservé (implémenteur coupé), banc prouvé par 2 mutations tuées (innerHTML, mot interdit) par le contrôleur (task-11-report.md)
- [x] `build_page.py`, `build_page_sauvegarde.py`, `build_page_aide.py` — preuve : cabf3e3a (plus build_page_suivi.py), 482/264/99/268 lignes
- [x] Test vert, capture comparée à `apercu-build.png` — preuve : test_build_page et test_build_web VERT, test_tout 22/23 puis test_build_http VERT seul ; capture pilotée au clic (lancement réseau avec PIN, suivi, fin, sauvegardes, comparaison, restauration), écarts listés dans task-11-report.md
- [x] Commit — preuve : cabf3e3a

## A12 — Documentation, spec et recette
- [x] Spec 6.7 corrigée, section dans `VIGILANCES_BUILD.md` — preuve : spec 6.7 (vérification par uptime et release, routes protégées par le PIN, sauvegardes par env), VIGILANCES_BUILD.md section « Outil Build et téléversement (port 7813) » (contrôleur, 2026-12-12)
- [x] `test_tout` vert deux fois de suite — preuve : passes 1 et 2 VERT le 2026-12-12 après cabf3e3a (contrôleur)
- [x] Recette avec l'utilisateur (vrai build de `wled-s3-N16R8`, envoi au faux module) — preuve : recette du 2026-12-12 ; journaux `%LOCALAPPDATA%/outils_wled/build/journaux/20261212-092807-…-compiler.log` (vrai build réussi en 19 min, étapes et pastilles Flash/RAM vues par l'utilisateur), `20261212-095541-…` (arrêt immédiat de l'utilisateur sur un vrai pio : arbre tué, aucun pio WLED restant), `20261212-095720-…-upload.log` puis envoi réseau au faux module (release identique, uptime reparti de zéro, « réussi »), sauvegarde `outils_wled/sauvegardes/wled-s3-N16R8/20261212-100531_avant-flash_*` listée dans l'onglet
- [x] Commit — preuve : cdba2d02 (docs), plus 6a614f42 (option --env du faux module, demandée à la recette : annuaire et outil de build le rattachent à un env) ; rattachement vérifié par l'utilisateur sur son poste le 2026-12-12

## Améliorations restantes
- [x] [projet] Marge de récolte de la détection appliquée, à revoir sur un vrai module à la livraison des cartes — preuve : mesure en lecture seule du 2026-12-12 sur les modules cuisine et TV, poste chargé par une compilation : GET /json/info médiane 41 à 49 ms, maximum 143 ms ; /json/nodes maximum 179 ms ; réponses mDNS toutes arrivées avant 0,5 s ; `detecte` 2,2 à 2,6 s. L'échéance DELAI_INFO + MARGE (1,8 s, detection.py:11-12) a dix fois la marge utile : MARGE inchangée. Vu à part : deux requêtes mDNS sur quatorze sans réponse de la cuisine (un `cherche(2.0)`, un `detecte` sans liste d'ip) ; sans effet pour les modules de modules.json, interrogés à leur `ip`. Reste : cartes S3 et Waveshare à leur livraison (latence de /json/info juste après le démarrage et pendant un effet lourd, réponse mDNS)
- [x] [projet] Chaque envoi recompile d'abord : même sans changement, 4 à 6 min mesurées en recette (290 s et 379 s) ; envisager une option « envoyer sans compiler » quand le firmware est à jour (vu en recette le 2026-12-12). Diagnostic du 2026-12-12 (journaux de %LOCALAPPDATA%\outils_wled\build\journaux) : l'envoi ne recompile rien (aucun « Compiling » dans les cinq journaux d'envoi), une compilation sans changement non plus (TV 17:52, 17:57, 18:06 : 210, 189, 159 s sans un seul objet). Le temps est le coût fixe de chaque `pio run`, payé deux fois par envoi : configuration des paquets de la plateforme tasmota, `npm ci` sans condition de pio-scripts/build_ui.py (19 s à 1 min), `npm run build`, LDF. Envoi cuisine de 19:52 : 250 s dont 90 s d'écriture flash à 115200 bauds (`upload_speed` de `[env]`, non surchargé par l'env). Les 1187 s de la série cuisine : 926 s de recompilation complète, due à `wled00/my_config_secrets.h` modifié à 19:36:59 (puis `my_config.h` à 20:16:45 pour celle de 20:17), et non à l'outil. Choix de l'utilisateur en attente : A (outil) par câble sans « compiler » coché, sauter le pio de compilation, le pio d'envoi refait ce qui est périmé (gain 160 à 210 s, contredit la spec 6.7, pas de bilan mémoire, impossible par le réseau) ; B (env) `upload_speed` 460800 ou 921600 pour cuisine et TV (environ 70 s de gain, à valider sur l'adaptateur USB) ; C (script du fork) `npm ci` seulement si `node_modules` n'est pas à jour (écart avec l'amont). Recommandation : B puis A Piste B appliquée le 2026-12-12 : upload_speed = 460800 pour wled-esp32-cuisine et wled-esp32-tv (platformio_wled_cenv.ini), à valider au prochain envoi par câble ; piste A appliquée le 2026-12-12 sur décision de l'utilisateur : par câble sans « compiler », un seul pio (celui de l'envoi), spec 6.7 mise à jour — preuve : build_serie._etapes ; test_build_serie (commandes et départ des fils pio)
- [x] [projet] Plateforme tasmota 2026.05.50, échec intermittent d'un `pio run` (vu le 2026-12-12 sur une compilation seule de wled-esp32-cuisine, poste chargé) : penv_setup.py vérifie esptool par un import limité à 5 s, l'import a pris 4,7 à 8 s (encore 4,6 à 6 s poste au repos), d'où une réinstallation par uv limitée à 60 s, qui a expiré ; platform.py avale l'erreur (« Error in package configuration: TimeoutExpired ») et builder/main.py:52 plante (« cannot unpack non-iterable NoneType »). Une réinstallation réussie coûte aussi du temps à chaque lancement (« Installed esptool from tl-install path », journal TV de 17:52). Non corrigé : plateforme tierce ; relancer suffit, poste au repos Cause mesurée le 2026-12-12 : poste saturé (i3-4010U 2 cœurs, CPU à 100 %) ; `import esptool` prend 1,3 à 3 s au repos mais 3,2 à 4,8 s sous charge (4 essais sur 10 au-delà des 5 s de penv_setup.py:787) ; la réinstallation --force-reinstall touche 17 paquets et dépasse 60 s ; la TimeoutExpired n'est pas interceptée (penv_setup.py:804), d'où le plantage de builder/main.py:52 (plateforme dans .platformio-wled, core_dir de platformio_override.ini). .pyc tous présents (compileall inutile). Aucun correctif ni ticket amont (2026.12.60 identique). Remèdes proposés : alléger la charge pendant les builds ; relance unique d'un pio par build_serie._pio sur la signature de l'incident ; exclusion Defender de .platformio-wled (décision de l'utilisateur, gain non mesuré). Remède appliqué le 2026-12-12 sur décision de l'utilisateur : relance unique d'un pio dont la sortie porte la signature de l'incident (build_serie.SIGNATURES_PENV, _pio essai=2), un journal par essai — preuve : test_build_serie essai_relance_penv (incident puis succès, incident deux fois, erreur ordinaire sans relance). Restent au choix de l'utilisateur : alléger la charge pendant les builds, exclusion Defender de .platformio-wled.
- [x] [projet] L'outil de build ne détecte que les `pio` des envs WLED : un build Tasmota en parallèle (paquets PlatformIO partagés) n'est pas refusé ; envisager de refuser tant qu'un `pio run` tourne sur le poste (vu en recette le 2026-12-12) — preuve : build_envs.builds_bloquants, branché dans build_serie ; test_build_envs teste_builds_bloquants (2026-12-12)
- [ ] [projet] Premier flash d'une vraie carte : vérifier les réponses de `/update` et le retour après redémarrage
- [x] [projet] Envoi par câble : le comptage des zones d'esptool (pourcentage qui redescend) est écrit pour esptool 5.2.0, le poste a la 5.6.0 ; à mesurer sur un vrai envoi par câble (relecture finale du 2026-12-12) — preuve : rejeu des journaux réels du 2026-12-12 (wled-esp32-cuisine 19:52, wled-esp32-tv 18:09) : esptool réellement utilisé = v5.2.0 (imposé par la plateforme 2026.05.50, la 5.6.0 du poste ne sert pas aux envs WLED), 4 zones comptées de 0 à 99, 100 % seulement au [SUCCESS], aucune zone fantôme ; essai test_envoi_cable_reel dans test_build_progression.py (vert, 121 OK)
- [x] [projet] Arrêt d'une série : le motif s'affiche environ 150 ms précédé de « Échec : » avant l'événement d'arrêt ; sans gravité, à reprendre avec la page (relecture finale du 2026-12-12) — preuve : événement echec marqué `arret`, build_page_suivi sans « Échec : » ; test_build_serie_arret, test_build_page (2026-12-12)
- [x] [projet] Envoi par câble cassé (recette réelle du 2026-12-12, session « Module wled de TV ») : avec `-t nobuild` (build_serie.py:370), la plateforme tasmota 2026.05.50 n'ajoute ni l'adresse 0x10000 ni bootloader, partitions et boot_app0 ; esptool répond « Must be pairs of an address and the binary filename », et erase_upload efface la flash avant l'échec. Correctif en cours par la session TV (retrait de `nobuild`) ; accord du 2026-12-12 : le commiter sur la branche avant la fusion squash, sinon le reporter sur main. Vérifié sur le module TV : write-flash écrit 0x1000, 0x8000, 0xe000 et 0x10000 — preuve : commit 3820f2a7 (fusionné dans main dcf1d971) ; test_build_web a8131e9c
- [x] [projet] Restauration sur un module fraîchement effacé (recette réelle du 2026-12-12) : la prise « avant-restauration » fait GET /cfg.json et reçoit 404 tant que le module n'a rien écrit, et /sauvegarde/restaurer échoue. Contournement manuel : POST /json/cfg {} sur le module — preuve : build_sauvegarde.ModuleVierge (compare le voit vide, restaure sans sauvegarde d'avant) ; test_build_sauvegarde essai_module_vierge (2026-12-12)
- [x] [projet] Restauration qui change l'IP (DHCP vers IP fixe, recette réelle du 2026-12-12) : l'attente du retour se fait sur l'ancienne adresse et finit par « le module n'est pas revenu en 90 s » alors que la restauration a réussi — preuve : build_sauvegarde.hote_apres, attente et relecture à l'IP fixe de la sauvegarde ; test_build_sauvegarde essai_restaure_ip_fixe (2026-12-12). Reste : sauvegarde en DHCP sur un module à IP fixe, nouvelle adresse inconnue
- [x] [projet] Chantier suivant, plan séparé après ce lot (décisions de l'utilisateur du 2026-12-09) : un profil de
  réglages par env, rangé dans un dossier par env (fichiers de type `cfg.json` et `presets.json`), retrouvé par un
  pré ou post-script PlatformIO à partir du nom d'env, comme dans Tasmota ; nomenclature choisie le 2026-12-09 :
  `wled-<puce>-<zone>-<piece>-<fonction>`, séparateur `-`, puce en un seul mot (`esp32`, `esp32s3`, `esp32c3`,
  `esp32s2`, `esp32c6`, `esp8266`), zones de Tasmota (`rdc`, `etage2`, `cave`, `jardin`, `garage`, `bureau`), cartes
  génériques en `wled-<puce>-base-<variante>` ; dossier du profil sans la puce (`outils_wled/profils/<zone>/<piece>/<fonction>/`),
  pour qu'un changement de carte garde le profil ; modules WLED classés par zone et par pièce. Le profil sert aux deux usages :
  génération de la section de `my_config.h` pour le premier flash, et envoi au module (`POST /json/cfg`, fusion de
  `presets.json`, diff et sauvegarde avant). Édition dans un onglet « Réglages du module » de l'outil Build (7813).
  Périmètre : bouton et actions ; identité et réseau (nom, mDNS, Alexa, MQTT, fuseau) ; LED et alimentation
  (broches, nombre, type, ordre des couleurs, relais, limite de courant) ; presets, minuteries, veilleuse, preset au
  démarrage. Point de départ : les deux fichiers relevés sur le module de la cuisine
  (`outils_wled/sauvegardes/wled-esp32-cuisine/20261209-211542_manuelle_*.json`). Le nom `wled-esp32-cuisine`
  pourra changer avec la nomenclature. — preuve : chantier engagé dans la conversation « Profil utilisateur,
  chantier suivant » (2026-12-12), qui tient son propre plan

## Bilan
- Ce qui a marché : faux module et faux pio ont permis de valider toute la série (compiler, sauvegarder, envoyer,
  vérifier, restaurer) avant tout matériel ; les recettes réelles sur les modules cuisine et TV ont trouvé trois
  défauts que les bancs ne voyaient pas (envoi par câble cassé par `-t nobuild`, restauration sur un module sans
  `cfg.json`, attente du retour à l'ancienne IP) ; les diagnostics confiés à des sous-agents (marge de détection,
  recompilation, comptage esptool, échec de la plateforme) ont rendu des mesures, pas des hypothèses.
- Ce qui a raté : le faux pio imitait une sortie d'envoi que la vraie plateforme ne produit pas avec `nobuild`, et
  erase_upload a effacé la flash du module TV avant l'échec ; quatre messages rédigés en anglais à la reprise après
  compaction ; la vérification avant commit refusait les changements de documents tant que le graphe n'était pas
  réextrait (procédure sémantique complète à chaque fois) ; un `pio run` sur deux échoue parfois quand le poste est
  saturé (plateforme tierce, relance automatique ajoutée).
- Règle retenue : une fonction qui écrit sur un module (envoi, restauration) n'est cochée qu'après un essai sur une
  vraie carte, le faux module ne suffit pas ; consignée avec les leçons de langue dans `tasks/lessons.md`.
- Cases ouvertes : « Premier flash d'une vraie carte : vérifier les réponses de `/update` et le retour après
  redémarrage » reportée vers le plan du chantier suivant (profils par env, conversation « Profil utilisateur,
  chantier suivant ») : à faire au premier flash d'une carte S3 ou Waveshare à sa livraison, avec la validation des
  460800 bauds au prochain envoi par câble.
