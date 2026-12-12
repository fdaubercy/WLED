"""Onglet « Aide » de la page de l'outil build : texte fixe, CSS et HTML inseres dans build_page.PAGE a la place des marques
/*CSS_AIDE*/ et <!--VUE_AIDE-->. Le changement d'onglet est dans build_page.py (montreOnglet).

Chaque rubrique dit ce que fait l'outil et ce que l'utilisateur risque : ports, adresse du module, PIN, release, effacement de la
flash, premier flash par cable, arrets, suivi, sauvegardes. Les faits viennent de build_serie, build_ota et build_sauvegarde.
"""

CSS = r"""
  #vue-aide{max-width:860px}
  #vue-aide h2{margin:0 0 6px;font-size:15px}
  #vue-aide section{padding:12px 14px;margin-bottom:10px}
  #vue-aide p,#vue-aide ul{margin:4px 0 6px;font-size:13.5px;line-height:1.5;max-width:75ch}
  #vue-aide ul{padding-left:20px}
"""

HTML = r"""
  <div id="vue-aide" role="tabpanel" aria-labelledby="onglet-aide" hidden>
    <section class="carte" aria-labelledby="a-ports">
      <h2 id="a-ports">Ports COM</h2>
      <p>Les ports sont proposés par pyserial, lus au chargement de la page : après avoir branché un module, « Relire les ports
      et les modules ». Le dernier port utilisé pour chaque environnement est mémorisé par l'outil, dans ses propres données ;
      aucun fichier du dépôt n'est modifié.</p>
      <p>Un port absent ou tenu par un autre programme (moniteur série, autre outil) refuse le lancement. Deux environnements
      ne peuvent pas viser le même port dans un même lancement. Windows peut donner un autre numéro au même module selon la
      prise USB utilisée.</p>
    </section>
    <section class="carte" aria-labelledby="a-adresse">
      <h2 id="a-adresse">Adresse du module</h2>
      <p>Proposée d'après la détection de l'annuaire (module vu sur le réseau), sinon d'après la liste des modules. Elle peut
      porter un port (<code>192.0.2.10:8080</code>). Un envoi par le réseau en a besoin. Par câble, elle sert à la sauvegarde
      d'avant flash et à la vérification : sans elle, la sauvegarde est sautée et la version n'est pas vérifiée.</p>
    </section>
    <section class="carte" aria-labelledby="a-pin">
      <h2 id="a-pin">PIN du module</h2>
      <p>C'est le PIN des réglages de sécurité du module. Il n'est utile que si le module est verrouillé : l'envoi par le
      réseau et la restauration d'une sauvegarde en ont besoin, la lecture des sauvegardes non.</p>
      <ul>
        <li>L'outil ne l'enregistre nulle part : ni fichier, ni journal, ni mémoire du navigateur, ni adresse. Il voyage dans la
        requête qui l'utilise, puis le champ est vidé.</li>
        <li>Un seul champ sert à tous les environnements envoyés par le réseau dans un lancement. Deux modules avec deux PIN
        différents : les lancer séparément.</li>
        <li>Le module se reverrouille à chaque redémarrage : le PIN est redemandé au lancement suivant.</li>
      </ul>
    </section>
    <section class="carte" aria-labelledby="a-release">
      <h2 id="a-release">Release et « Forcer malgré la release »</h2>
      <p>Avant un envoi par le réseau, l'outil compare la release du firmware à celle du module et refuse une autre release.
      L'échec propose « Forcer malgré la release » : après confirmation, le firmware part sans cette vérification
      (<code>skipValidation</code>). Un firmware qui ne convient pas à la carte peut la rendre inutilisable jusqu'à un flash par
      câble.</p>
    </section>
    <section class="carte" aria-labelledby="a-effacer">
      <h2 id="a-effacer">Effacer puis téléverser</h2>
      <p>Efface TOUTE la flash du module puis flashe le firmware, par câble seulement. Le module perd ses réglages, ses presets
      et son Wi-Fi, SAUF si les identifiants Wi-Fi sont compilés dans le firmware (fichier <code>wled00/my_config_secrets.h</code>,
      ignoré par git) : il se reconnecte alors tout seul. Sans cela, il ouvre son propre point d'accès (<code>WLED-AP</code>)
      pour être reconfiguré.</p>
      <p>Une sauvegarde est prise avant si le module répond. Ensuite la version n'est pas vérifiée (« non vérifié : flash effacée,
      réglages du module perdus »).</p>
    </section>
    <section class="carte" aria-labelledby="a-premier">
      <h2 id="a-premier">Premier flash par câble</h2>
      <p>Un module neuf ou vierge ne sait pas encore recevoir une mise à jour par le réseau : le premier firmware se téléverse
      par câble USB. Branchez le module, choisissez son port COM, méthode « Câble », cochez « Téléverser le firmware ». Si le
      port n'apparaît pas ou si la connexion échoue, mettez le module en mode téléchargement : maintenez le bouton BOOT (GPIO0)
      en le branchant ou en le réinitialisant.</p>
      <p>Les mises à jour suivantes peuvent passer par le réseau, si le firmware n'a pas <code>WLED_DISABLE_OTA</code> et si l'OTA
      n'est pas verrouillée dans les réglages de sécurité du module.</p>
    </section>
    <section class="carte" aria-labelledby="a-arrets">
      <h2 id="a-arrets">Arrêts</h2>
      <ul>
        <li><b>Arrêter après cet env :</b> l'environnement en cours va à son terme, aucun suivant ne part.</li>
        <li><b>Arrêt immédiat :</b> le pio en cours est tué. Par câble, un module en plein téléversement peut rester à moitié
        flashé. Un envoi par le réseau est coupé aussi : l'état du module n'est alors pas garanti, il a pu appliquer le
        nouveau firmware. Contrôlez sa release : l'outil ne conclut rien à sa place.</li>
        <li>Un lancement, une prise de sauvegarde ou une restauration en cours refusent les autres (message d'occupation). L'annuaire
        refuse d'arrêter l'outil pendant un lancement.</li>
      </ul>
    </section>
    <section class="carte" aria-labelledby="a-suivi">
      <h2 id="a-suivi">Suivi et sortie</h2>
      <p>Par câble, la barre d'envoi repart de 0 à chaque zone écrite dans la flash (amorçage, partitions, application, environ
      quatre zones) : la page indique la zone. Par le réseau, la sortie de pio ne contient que la compilation ; l'envoi se lit sur
      la barre. Tant qu'un premier build n'a pas réussi, la compilation n'a pas de pourcentage (le nombre de fichiers à compiler
      n'est pas encore connu).</p>
    </section>
    <section class="carte" aria-labelledby="a-sauvegardes">
      <h2 id="a-sauvegardes">Sauvegardes</h2>
      <p>Une sauvegarde est le <code>cfg.json</code> et le <code>presets.json</code> du module, rangés par environnement dans
      <code>outils_wled/sauvegardes/</code> (dossier ignoré par git). Origines : manuelle, avant flash (prise avant chaque
      envoi), avant restauration. Les sauvegardes automatiques de plus de 90 jours, au-delà des 5 plus récentes de chaque
      origine, sont purgées ; jamais une manuelle.</p>
      <p>Le <code>cfg.json</code> ne contient ni mot de passe Wi-Fi, MQTT ou OTA ni PIN : ils ne sont pas rétablis par une
      restauration (le Wi-Fi du module peut donc ne pas revenir). Elle envoie les presets puis la configuration, attend le
      redémarrage du module et relit les écarts restants.</p>
    </section>
  </div>
"""
