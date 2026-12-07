# Leçons (dépôt WLED)

Format : `[AAAA-MM-JJ] | ce qui s'est mal passé | règle à suivre la prochaine fois`

[2026-12-06] | Demande « créer des environnements tasmota pour les 2 modules » lue au pied de la lettre : exploration du dépôt Tasmota et question sur le lieu/IP d'un env Tasmota, alors que l'utilisateur voulait des envs dans le dépôt WLED | Dans le dépôt WLED, un « environnement » pour une carte est un env PlatformIO WLED (platformio_override.ini) ; le dépôt Tasmota ne sert que de modèle (cartes, conventions). Ne rien prévoir côté Tasmota sans demande explicite.
[2026-12-06] | Compilateur xtensa introuvable attribué au seul conflit de version avec Tasmota ; 30 min de build perdues, la vraie cause était `idf_tools.py` qui refuse MSYS (build lancé depuis Git Bash) | Lancer pio run depuis PowerShell ; sur « idf_tools.py installation failed » sans détail, relancer idf_tools.py à la main pour lire l'erreur avant de conclure.
