"""Onglet « Sauvegarde configuration » de la page de l'outil build : CSS, HTML et JS inseres dans build_page.PAGE a la place des marques
/*CSS_SAUVEGARDE*/, <!--VUE_SAUVEGARDE--> et /*JS_SAUVEGARDE*/. Contient aussi la fenetre de confirmation commune (<dialog>, PIN
facultatif) que la page utilise pour restaurer et pour forcer une release.

Une sauvegarde = cfg.json et presets.json d'un module, rangees par env sur ce PC. Cases a cocher : une seule coche pour comparer ou
restaurer, une ou plusieurs pour supprimer. Routes (build_web.py) : GET /sauvegardes?env=, POST /sauvegarde/prendre, /comparer,
/restaurer (PIN dans le corps), /supprimer ; `hote` n'est envoye que s'il est saisi (sinon le serveur prend le module detecte).
Une restauration montre d'abord les ecarts avec le module en ligne dans la fenetre, puis rend les ecarts restants et la note du
serveur (mots de passe et PIN non retablis). Un 409 (lancement ou autre operation en cours) s'affiche tel quel.
Tout texte venu du serveur passe par textContent (fonction h de build_page).
"""

CSS = r"""
  .s-haut{display:flex;gap:12px;align-items:flex-end;flex-wrap:wrap;margin-bottom:10px}
  .s-haut label,.s-actions label{display:flex;flex-direction:column;gap:3px;font-size:12.5px;color:var(--doux)}
  .s-haut select,.s-haut input{min-width:14em}
  .s-corps{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.3fr);gap:12px;align-items:start}
  .s-hist{width:100%;border-collapse:collapse;font-size:13px;margin:6px 0}
  .s-hist th{text-align:left;font-weight:600;color:var(--doux);padding:5px 6px}
  .s-hist td{padding:6px;border-top:1px solid var(--bord)}
  .s-hist tr.choisie{background:var(--bleu-fond)}
  .s-hist input{width:16px;height:16px;margin:0}
  .s-actions{display:flex;gap:8px;align-items:flex-end;flex-wrap:wrap;margin-top:8px}
  .s-messages{margin-bottom:8px}
  .s-messages div{padding:7px 10px;border-radius:6px;font-size:13px;border:1px solid var(--bord)}
  .s-messages .r{background:var(--rouge-fond);border-color:var(--rouge);color:var(--rouge)}
  .s-messages .v{background:var(--bleu-fond);border-color:var(--bleu);color:var(--texte)}
  .s-ecarts,.s-d-table{overflow:auto;max-height:55vh;border:1px solid var(--bord);border-radius:6px}
  .s-ecarts table,.s-d-table table{width:100%;border-collapse:collapse;font-size:12px}
  .s-ecarts th,.s-d-table th{position:sticky;top:0;background:var(--carte);text-align:left;padding:5px 7px;color:var(--doux)}
  .s-ecarts td,.s-d-table td{padding:4px 7px;border-top:1px solid var(--bord);vertical-align:top;overflow-wrap:anywhere;font-family:ui-monospace,Consolas,monospace}
  #dialogue{width:min(760px,94vw);border:1px solid var(--bord);border-radius:8px;background:var(--carte);color:var(--texte);padding:14px 16px}
  #dialogue::backdrop{background:rgba(0,0,0,.5)}
  #dialogue h2{margin:0 0 8px}
  #dialogue label{display:flex;flex-direction:column;gap:3px;margin-top:10px;font-size:13px}
  .d-boutons{display:flex;gap:8px;justify-content:flex-end;margin-top:12px}
  @media (max-width:860px){.s-corps{grid-template-columns:1fr}}
"""

HTML = r"""
  <div id="vue-sauvegarde" role="tabpanel" aria-labelledby="onglet-sauvegarde" hidden>
    <div class="carte s-haut">
      <label>Environnement <select id="s-env" class="champ"></select></label>
      <label>Adresse du module <input id="s-hote" class="champ" type="text" autocomplete="off" spellcheck="false" placeholder="adresse ou nom"></label>
      <button id="s-prendre" class="btn p" type="button">Sauvegarder maintenant</button>
    </div>
    <div id="s-messages" class="s-messages" role="status" aria-live="polite"></div>
    <div class="s-corps">
      <section class="carte" aria-labelledby="s-titre-liste">
        <h2 id="s-titre-liste">Sauvegardes de cet environnement</h2>
        <p class="discret">Chaque sauvegarde est le cfg.json et le presets.json du module, rangés sur ce PC. Les mots de passe
          Wi-Fi, MQTT et OTA et le PIN n'y sont pas : une restauration ne les rétablit pas.</p>
        <table class="s-hist"><thead><tr><th><span class="sr">Choisir</span></th><th scope="col">Date</th><th scope="col">Origine</th>
          <th scope="col">Presets</th></tr></thead><tbody id="s-liste"></tbody></table>
        <div class="s-actions">
          <label>Comparer avec <select id="s-autre" class="champ"></select></label>
          <button id="s-comparer" class="btn" type="button">Comparer</button>
          <button id="s-restaurer" class="btn o" type="button">Restaurer…</button>
          <button id="s-supprimer" class="btn danger" type="button">Supprimer la sélection</button>
        </div>
      </section>
      <section class="carte" aria-labelledby="s-titre-ecarts">
        <h2 id="s-titre-ecarts">Écarts</h2>
        <div id="s-ecarts" aria-live="polite"></div>
      </section>
    </div>
  </div>
  <dialog id="dialogue" aria-labelledby="d-titre">
    <form method="dialog">
      <h2 id="d-titre"></h2>
      <p id="d-texte"></p>
      <div id="d-ecarts" class="s-d-table" hidden></div>
      <label>PIN du module (s'il en demande un)
        <input id="pin-dialogue" class="champ" type="password" autocomplete="off" spellcheck="false"></label>
      <div class="d-boutons">
        <button id="d-non" class="btn" type="button">Annuler</button>
        <button id="d-oui" class="btn o" type="submit" value="oui">OK</button>
      </div>
    </form>
  </dialog>
"""

JS = r"""
// ---------- fenetre de confirmation commune (restauration, release forcee) ----------
function valeur(v) {
  var t = typeof v === "string" ? v : JSON.stringify(v);
  return t === undefined ? "(absent)" : t.length > 160 ? t.slice(0, 160) + "…" : t;
}
// Tableau des ecarts {cle, avant, apres} ; au plus 300 lignes, le reste est annonce.
function tableEcarts(ecarts, colAvant, colApres) {
  var corps = h("tbody", {});
  ecarts.slice(0, 300).forEach(function (x) {
    corps.appendChild(h("tr", {}, h("td", {texte: x.cle}), h("td", {texte: valeur(x.avant)}), h("td", {texte: valeur(x.apres)})));
  });
  var t = h("table", {}, h("thead", {}, h("tr", {}, h("th", {scope: "col", texte: "Réglage"}), h("th", {scope: "col", texte: colAvant}),
                                          h("th", {scope: "col", texte: colApres}))), corps);
  if (ecarts.length > 300) corps.appendChild(h("tr", {}, h("td", {colspan: "3", texte: "… et " + (ecarts.length - 300) + " autres écarts"})));
  return t;
}
// Fenetre native : Echap ou Annuler = refus. Rend {ok, pin} ; le champ PIN est vide des la fermeture.
function confirmeDialogue(o) {
  var d = $("dialogue"), pin = $("pin-dialogue"), z = $("d-ecarts");
  $("d-titre").textContent = o.titre;
  $("d-texte").textContent = o.texte;
  $("d-oui").textContent = o.ok;
  z.textContent = "";
  z.hidden = !o.ecarts || !o.ecarts.length;
  if (!z.hidden) z.appendChild(tableEcarts(o.ecarts, "Sauvegarde", "Module en ligne"));
  pin.value = "";
  return new Promise(function (fin) {
    d.onclose = function () {
      var ok = d.returnValue === "oui", saisi = pin.value;
      pin.value = "";
      d.onclose = null;
      fin({ok: ok, pin: ok ? saisi : ""});
    };
    $("d-non").onclick = function () { d.close("non"); };
    d.returnValue = "";
    d.showModal();
  });
}

// ---------- onglet « Sauvegarde configuration » ----------
var S = {env: "", liste: [], coches: {}, occupe: false};
function pluriel(n, mot) { return n + " " + mot + (n > 1 ? "s" : ""); }
function sMessage(classe, texte) {
  var z = $("s-messages");
  z.textContent = "";
  if (texte) z.appendChild(h("div", {"class": classe, texte: texte}));
}
function sCorps(extra) {
  var c = {env: S.env}, hote = $("s-hote").value.trim();
  if (hote) c.hote = hote;
  for (var k in extra) c[k] = extra[k];
  return c;
}
function choisies() { return S.liste.filter(function (f) { return S.coches[f.nom]; }); }
function etiquette(f) { return f.date + " · " + f.origine.replace(/-/g, " "); }

function sMaj() {
  var n = choisies().length;
  $("s-prendre").disabled = S.occupe || !S.env;
  $("s-comparer").disabled = S.occupe || n !== 1;
  $("s-restaurer").disabled = S.occupe || n !== 1;
  $("s-supprimer").disabled = S.occupe || n < 1;
  $("s-supprimer").textContent = n > 1 ? "Supprimer la sélection (" + n + ")" : "Supprimer la sélection";
  $("s-autre").disabled = S.occupe || n !== 1;
  $("s-env").disabled = $("s-hote").disabled = S.occupe;     // ni env ni adresse changes pendant une operation
}
function sOccupe(oui) { S.occupe = oui; sMaj(); }

function sListe() {
  var corps = $("s-liste"), autre = $("s-autre"), unique = choisies().length === 1 ? choisies()[0].nom : "";
  corps.textContent = "";
  autre.textContent = "";
  autre.appendChild(h("option", {value: "", texte: "le module en ligne"}));
  if (!S.liste.length) corps.appendChild(h("tr", {}, h("td", {colspan: "4", "class": "vide",
    texte: "Aucune sauvegarde pour cet environnement. « Sauvegarder maintenant » lit cfg.json et presets.json du module."})));
  S.liste.forEach(function (f) {
    var c = h("input", {type: "checkbox", "aria-label": "Choisir la sauvegarde " + etiquette(f)});
    c.checked = !!S.coches[f.nom];
    c.onchange = function () { S.coches[f.nom] = c.checked; sListe(); };
    corps.appendChild(h("tr", {"class": c.checked ? "choisie" : ""}, h("td", {}, c), h("td", {texte: f.date}),
                        h("td", {texte: f.origine.replace(/-/g, " ")}), h("td", {texte: f.presets ? "oui" : "non"})));
    if (f.nom !== unique) autre.appendChild(h("option", {value: f.nom, texte: etiquette(f)}));
  });
  sMaj();
}

// `relecture` : la liste est relue apres une opération, le panneau des écarts garde son résultat.
async function sCharge(env, relecture) {
  S.env = env;
  S.coches = {};
  if (!relecture) {
    $("s-ecarts").textContent = "";
    $("s-ecarts").appendChild(h("div", {"class": "vide", texte: "Cochez une sauvegarde, puis « Comparer »."}));
  }
  var r = await appel("/sauvegardes?env=" + encodeURIComponent(env));
  if (env !== S.env) return;
  S.liste = r.ok && r.donnees ? r.donnees.sauvegardes : [];
  if (!r.ok) sMessage("r", "Lecture des sauvegardes impossible : " + msg(r));
  sListe();
}

function sEnvs() {
  var sel = $("s-env");
  if (!envs.length || sel.options.length) return;
  envs.forEach(function (e) { sel.appendChild(h("option", {value: e.nom, texte: e.nom + (e.module ? " · " + e.module : "")})); });
  var premier = envsCoches()[0] || envs.filter(function (e) { return choix[e.nom].hote; })[0] || envs[0];
  sel.value = premier.nom;
  sOuvre();
}
// A chaque affichage de l'onglet : l'adresse de l'env vient de la ligne de l'onglet Build (modifiee ou non depuis).
function sOuvre() {
  var env = $("s-env").value;
  if (!env) { sMaj(); return; }
  $("s-hote").value = choix[env].hote;
  sCharge(env, env === S.env);                         // relue a chaque affichage : un lancement a pu prendre une sauvegarde
}
$("s-env").onchange = function () { sMessage("", ""); sOuvre(); };
$("s-hote").oninput = function () { var c = choix[S.env]; if (c) { c.hote = this.value; c.source = "saisie"; majLigne(S.env); } };

$("s-prendre").onclick = async function () {
  sOccupe(true);
  sMessage("v", "Lecture de cfg.json et presets.json du module…");
  var r = await appel("/sauvegarde/prendre", sCorps({}), 90000);
  sOccupe(false);
  if (!r.ok) { sMessage("r", "Non sauvegardé : " + msg(r)); return; }
  sMessage("v", "Sauvegarde rangée : " + etiquette(r.donnees.sauvegarde) + ".");
  sCharge(S.env, true);
};

function sEcarts(ecarts, titre, colAvant, colApres) {
  var z = $("s-ecarts");
  z.textContent = "";
  z.appendChild(h("p", {"class": "discret", texte: titre + " : " + (ecarts.length ? pluriel(ecarts.length, "écart") : "aucun écart") + "."}));
  if (ecarts.length) z.appendChild(h("div", {"class": "s-ecarts"}, tableEcarts(ecarts, colAvant, colApres)));
}

$("s-comparer").onclick = async function () {
  var f = choisies()[0], autre = $("s-autre").value;
  sOccupe(true);
  sMessage("v", "Comparaison en cours…");
  var r = await appel("/sauvegarde/comparer", sCorps({nom: f.nom, autre: autre}), 120000);
  sOccupe(false);
  if (!r.ok) { sMessage("r", "Comparaison impossible : " + msg(r)); return; }
  sMessage("", "");
  sEcarts(r.donnees.ecarts, etiquette(f) + " contre " + (autre ? "l'autre sauvegarde" : "le module en ligne"), "Sauvegarde choisie",
          autre ? "Autre sauvegarde" : "Module en ligne");
};

$("s-restaurer").onclick = async function () {
  var f = choisies()[0], corps = sCorps({nom: f.nom}), env = corps.env;     // env et adresse figes avant le premier await
  sOccupe(true);
  sMessage("v", "Lecture du module pour afficher les écarts…");
  var c = await appel("/sauvegarde/comparer", Object.assign({autre: ""}, corps), 120000);
  if (!c.ok) { sOccupe(false); sMessage("r", "Écarts illisibles, rien n'est restauré : " + msg(c)); return; }
  sMessage("", "");
  var n = c.donnees.ecarts.length;
  var rep = await confirmeDialogue({titre: "Restaurer cette sauvegarde ?", ok: "Restaurer", ecarts: c.donnees.ecarts,
    texte: "Sauvegarde du " + etiquette(f) + " vers l'environnement " + env + ". Une sauvegarde « avant restauration » du module est prise "
      + "d'abord, puis le module redémarre. " + (n ? pluriel(n, "écart") + " entre le module et la sauvegarde :" : "Aucun écart : le module porte déjà cette configuration.")});
  if (!rep.ok) { sOccupe(false); return; }
  sMessage("v", "Restauration en cours : sauvegarde d'avant, envoi, redémarrage du module, relecture (jusqu'à quelques minutes).");
  var r = await appel("/sauvegarde/restaurer", Object.assign({pin: rep.pin}, corps), 300000);
  sOccupe(false);
  if (!r.ok) { sMessage("r", "Restauration échouée : " + msg(r)); sCharge(env, true); return; }
  sMessage("v", "Restauration terminée. " + r.donnees.note);
  sEcarts(r.donnees.ecarts, "Écarts restants après le redémarrage", "Sauvegarde restaurée", "Module en ligne");
  sCharge(env, true);
};

sMaj();                                                 // aucun env choisi : boutons grises jusqu'a la liste des envs
$("s-supprimer").onclick = async function () {
  var c = choisies();
  if (!confirm("Supprimer définitivement " + pluriel(c.length, "sauvegarde") + " de " + S.env + " ?\n\n"
      + c.map(function (f) { return "- " + etiquette(f); }).join("\n"))) return;
  sOccupe(true);
  var r = await appel("/sauvegarde/supprimer", {env: S.env, noms: c.map(function (f) { return f.nom; })});
  sOccupe(false);
  if (!r.ok) { sMessage("r", "Rien n'est supprimé : " + msg(r)); return; }
  sMessage("v", pluriel(r.donnees.supprimees.length, "sauvegarde") + " supprimée" + (r.donnees.supprimees.length > 1 ? "s" : "") + ".");
  sCharge(S.env, true);
};
"""
