"""Bloc « Modules » de l'annuaire WLED : CSS, HTML et JS inseres dans annuaire_page.PAGE (memes points d'accroche
que la rangee des lieux de l'annuaire Tasmota).

Le bloc lit GET /modules (modules.json fusionne avec la detection, relu toutes les 30 s) et en fait un tableau : nom,
carte (env), adresse, version, etat (en ligne, hors ligne, detecte hors liste, « Hyperion actif », « IP changée »).
Un module detecte absent de la liste porte « Ajouter à la liste » : une fenetre prerempli nom et env (modifiables),
appelle POST /modules/apercu, montre le diff dans un <pre>, et « Écrire » appelle POST /modules/ecrit avec l'empreinte
de l'apercu (409 : modules.json a change, apercu relance). Rien n'est ecrit sans ce clic.
Tout texte venu du reseau (nom, version, erreur, diff) est insere par textContent, jamais par innerHTML.
Utilise $, h et appel definis par la page ; demarreModules() est appelee par la page avant charge().
"""

CSS = r"""
  .modules{background:var(--reseau-fond);border:1px solid var(--reseau-bord);border-radius:8px;padding:8px 12px;margin-bottom:10px;font-size:12px}
  .modules .discret{color:var(--discret)}
  .modules .alerte{color:var(--orange)}
  .modules .defile{overflow-x:auto}
  .modules table{border-collapse:collapse;width:100%;margin-top:6px}
  .modules th,.modules td{border-bottom:1px solid var(--bord);padding:4px 6px;text-align:left;white-space:nowrap}
  .modules th{color:var(--discret);font-weight:600}
  .modules tr:last-child td{border-bottom:0}
  #modules-erreur{border:1px solid var(--rouge);border-radius:6px;padding:4px 8px;margin-top:6px}
  #modules-erreur:empty{display:none}
  #ajout-resume{font-size:12px;color:var(--doux)}
  #ajout-diff{min-height:3em}
"""

HTML = r"""<section id="modules" class="modules" aria-label="Modules WLED">
      <div><strong>Modules</strong> <span class="discret">(liste : <code>outils_wled/modules.json</code>, détection mDNS et <code>/json/nodes</code>)</span></div>
      <div id="modules-erreur" class="erreur" role="alert"></div>
      <div class="defile"><table>
        <thead><tr><th>Module</th><th>Carte / env</th><th>Adresse</th><th>Version</th><th>État</th><th></th></tr></thead>
        <tbody id="modules-corps"></tbody>
      </table></div>
      <div id="modules-etat" class="discret">Détection en cours…</div>
    </section>
    <div id="ajout-voile" class="voile">
      <form id="ajout-form" class="modale" role="dialog" aria-modal="true" aria-labelledby="ajout-titre">
        <h2 id="ajout-titre">Ajouter à la liste</h2>
        <label class="champ"><span>Nom du module</span><input id="ajout-nom" type="text" autocomplete="off" required></label>
        <label class="champ"><span>Env PlatformIO (carte, facultatif)</span><input id="ajout-env" type="text" autocomplete="off" placeholder="par exemple wled-esp32-cuisine"></label>
        <div id="ajout-resume"></div>
        <div class="groupe">Aperçu des changements de modules.json</div>
        <pre id="ajout-diff" class="console"></pre>
        <div id="ajout-erreur" class="erreur"></div>
        <div class="actions">
          <button id="ajout-annule" class="btn" type="button">Annuler</button>
          <button id="ajout-ecrit" class="btn p" type="submit" disabled>Écrire</button>
        </div>
      </form>
    </div>"""

JS = r"""
var DELAI_MODULES = 30000;       // ms entre deux relectures de /modules
var enCoursModules = false, relireModules = false;   // relireModules : relecture demandee pendant une relecture en vol
var ajout = null;               // module en cours d'ajout : {mac, ip, mdns, pour, empreinte} ; null = fenetre fermee
var ajoutSeq = 0, ajoutMinuterie = null;   // numero du dernier apercu demande : une reponse plus ancienne est ignoree

function etatModule(m) {
  var texte = !m.en_ligne ? "hors ligne" : (m.connu ? "en ligne" : "détecté, pas dans la liste");
  if (m.temps_reel) texte += ", Hyperion actif (" + m.temps_reel + ")";
  return h("td", {}, h("span", {"class": "pastille " + (!m.en_ligne ? "" : (m.connu ? "marche" : "bloque"))}), texte);
}

function adresseModule(m) {
  var c = h("td", {});
  if (m.en_ligne) {
    c.appendChild(document.createTextNode(m.hote + " "));
    if (m.ip_changee) c.appendChild(h("span", {"class": "alerte", texte: "IP changée (liste : " + m.ip_liste + ")"}));
    else if (m.connu && !m.ip_liste) c.appendChild(h("span", {"class": "discret", texte: "(détectée)"}));
  } else {
    c.appendChild(h("span", {"class": "discret", texte: m.ip_liste ? m.ip_liste + " (liste)" : "non trouvée"}));
  }
  return c;
}

function ligneModule(m) {
  var nom = m.connu ? m.nom : h("em", {texte: m.nom || "(sans nom)"});
  var bouton = m.connu ? null : h("button", {"class": "btn", type: "button", texte: "Ajouter à la liste",
                                              onclick: function () { ouvreAjout(m); }});
  return h("tr", {}, h("td", {}, nom), h("td", {"class": m.env ? "" : "discret"}, m.env || (m.connu ? "-" : "inconnu")),
           adresseModule(m), h("td", {texte: m.ver || "-"}), etatModule(m), h("td", {}, bouton));
}

async function chargeModules() {
  // Une relecture en vol a pu partir avant une ecriture : sa reponse est perimee, on en relance une des qu'elle finit.
  if (enCoursModules) {
    relireModules = true;
    return;
  }
  enCoursModules = true;
  try {
    var r = await appel("/modules");
    if (r.ok && r.donnees && Array.isArray(r.donnees.modules)) {
      var corps = $("modules-corps");
      corps.textContent = "";
      r.donnees.modules.forEach(function (m) { corps.appendChild(ligneModule(m)); });
      $("modules-erreur").textContent = r.donnees.erreur || "";
      $("modules-etat").textContent = r.donnees.modules.length ? "" : "Aucun module : modules.json est vide et la détection n'a rien trouvé.";
    } else {
      $("modules-erreur").textContent = "Modules indisponibles : " + r.erreur;
    }
  } finally {
    enCoursModules = false;
    if (relireModules) {
      relireModules = false;
      chargeModules();
    }
  }
}

function demarreModules() {
  chargeModules();
  setInterval(function () { if (!document.hidden) chargeModules(); }, DELAI_MODULES);
}

// ---------- ajout d'un module detecte ----------
function valeursAjout() {
  return {nom: $("ajout-nom").value.trim(), env: $("ajout-env").value.trim(), mdns: ajout.mdns, ip: ajout.ip,
          mac: ajout.mac, projet: ""};
}

function ouvreAjout(m) {
  // L'hote detecte est une IPv4 (champ ip), un nom (champ mdns) ou une adresse avec port (aucun des deux : la MAC suffit).
  var hote = m.hote || "", ipv4 = /^\d{1,3}(\.\d{1,3}){3}$/.test(hote), nom = /^[A-Za-z][A-Za-z0-9.-]*$/.test(hote);
  ajout = {mac: (m.mac || "").toLowerCase(), ip: ipv4 ? hote : "", mdns: nom ? hote : "", pour: "", empreinte: ""};
  $("ajout-nom").value = m.nom || "";
  $("ajout-env").value = "";
  $("ajout-resume").textContent = "Module reconnu par sa MAC (" + (ajout.mac || "inconnue") + ") et son adresse (" +
                                  (m.hote || "inconnue") + "). Rien n'est écrit avant « Écrire ».";
  $("ajout-voile").style.display = "flex";
  $("ajout-nom").focus();
  apercuAjout("");
}

function fermeAjout() {
  ajout = null;
  ajoutSeq++;                    // un apercu encore en vol sera ignore
  clearTimeout(ajoutMinuterie);
  $("ajout-voile").style.display = "none";
}

// Demande le diff de l'ajout tel que saisi ; « Écrire » n'est actif que pour l'ajout dont le diff est affiche.
async function apercuAjout(message) {
  var envoi = valeursAjout(), seq = ++ajoutSeq;
  ajout.pour = "";
  $("ajout-ecrit").disabled = true;
  $("ajout-erreur").textContent = "";
  $("ajout-diff").textContent = "Aperçu en cours…";
  var r = await appel("/modules/apercu", {ajout: envoi});
  if (!ajout || seq !== ajoutSeq) return;
  if (!r.ok) {
    $("ajout-diff").textContent = "";
    $("ajout-erreur").textContent = r.erreur;
    return;
  }
  ajout.pour = JSON.stringify(envoi);
  ajout.empreinte = r.donnees.empreinte;
  $("ajout-diff").textContent = r.donnees.diff || "(aucun changement)";
  $("ajout-erreur").textContent = message;
  $("ajout-ecrit").disabled = false;
}

["ajout-nom", "ajout-env"].forEach(function (id) {
  $(id).oninput = function () {
    $("ajout-ecrit").disabled = true;
    clearTimeout(ajoutMinuterie);
    ajoutMinuterie = setTimeout(function () { if (ajout) apercuAjout(""); }, 400);
  };
});
$("ajout-annule").onclick = fermeAjout;

$("ajout-form").onsubmit = async function (ev) {
  ev.preventDefault();
  if (!ajout) return;
  var envoi = valeursAjout();
  if (JSON.stringify(envoi) !== ajout.pour) { apercuAjout(""); return; }   // champ modifie : ce diff n'est plus celui a ecrire
  $("ajout-ecrit").disabled = true;
  var r = await appel("/modules/ecrit", {ajout: envoi, empreinte: ajout.empreinte});
  if (r.ok) { fermeAjout(); chargeModules(); return; }
  if (!ajout) return;
  if (r.statut === 409) { apercuAjout("modules.json a changé, aperçu relancé"); return; }
  $("ajout-erreur").textContent = r.erreur;
  $("ajout-ecrit").disabled = false;
};
"""
