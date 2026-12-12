"""Page de build_web.py (GET /, port 7813) : envs, actions, lancement et suivi en direct, sauvegardes, aide.

PAGE est une chaine servie telle quelle (HTML + CSS + JS, aucune ressource externe : la page marche hors ligne), construite comme
l'annuaire : le gabarit BASE recoit les modules build_page_suivi (suivi, flux, sortie), build_page_sauvegarde (onglet et fenetre de
confirmation) et build_page_aide a la place de ses marques. Style de l'annuaire (annuaire_page.py) : memes variables de couleur, theme
clair ou sombre memorise, barre de retour ajoutee par acces.habille. Mise en page : tableau des envs a gauche, actions et lancement a
droite, suivi dessous ; les colonnes s'empilent sur un petit ecran, les lignes du tableau deviennent des blocs.

Routes appelees (formats : docstring de build_web.py ; evenements du flux : docstring de build_serie.py) :
    GET /envs (au chargement et a « Relire »), GET /execution (etat au chargement et a la reconnexion du flux), GET /flux (EventSource),
    GET /sortie?env=&octet=, GET /sauvegardes?env= ; POST /lancer, /arreter, /sauvegarde/prendre, /comparer, /restaurer, /supprimer,
    tous avec l'en-tete X-Build: 1.
Lignes d'un lancement : {env, methode: "cable" | "reseau", port, hote}. `hote` part aussi pour une ligne par cable (sauvegarde d'avant
flash et verification). Les etapes « sauvegarde » et « verification » ne sont pas des actions du serveur : elles accompagnent tout
envoi, la page les montre verrouillees. /lancer peut mettre 50 s a repondre (requete des builds en cours) : delai de 120 s, bouton
desactive des le clic, etat « vérification en cours », un second /lancer recevrait 409.
PIN : champ type=password sans autocompletion, jamais ecrit dans le navigateur ni dans une adresse, vide des que le serveur a accepte
le lancement ; un seul champ pour tous les envs envoyes par le reseau. La fenetre de confirmation (restauration, release forcee) a le sien.
Statuts 400, 403, 404, 409, 413 : message du serveur affiche tel quel ; 502 : « opération impossible : <message> ».
Tout texte venu du serveur est insere par textContent, jamais par innerHTML.
"""
from outils_wled.outils.build import build_page_aide, build_page_sauvegarde, build_page_suivi

BASE = r"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Build et téléversement WLED</title>
<script>
  // Theme applique AVANT le rendu (pas d'eclair blanc) : choix memorise, sinon celui du systeme.
  (function () {
    var t = null;
    try { t = localStorage.getItem("build-theme"); } catch (e) {}
    if (t !== "clair" && t !== "sombre")
      t = (window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches) ? "sombre" : "clair";
    document.documentElement.setAttribute("data-theme", t);
  })();
</script>
<style>
  :root{color-scheme:light;--fond:#f6f7f9;--carte:#fff;--bord:#d5d8de;--texte:#222;--doux:#555;--discret:#666;--bleu:#2563eb;--accent:#2563eb;--vert:#1e7a38;--gris:#8a8f98;
    --orange:#9a5700;--rouge:#c0392b;--btn:#fff;--btn-bord:#7a7f87;--piste:#dfe1e5;--survol:#eef1f6;--rouge-fond:#fdecea;--orange-fond:#fff4e0;
    --bleu-fond:#eef3ff;--console:#15181c;--console-texte:#d6dae0}
  :root[data-theme="sombre"]{color-scheme:dark;--fond:#121417;--carte:#1d2025;--bord:#33373e;--texte:#e6e6e6;--doux:#b4b9c1;--discret:#9aa0a9;--bleu:#7aa7ff;
    --accent:#3d6fe0;--vert:#4cc46f;--gris:#6b7078;--orange:#f0a020;--rouge:#ff7a6b;--btn:#262a30;--btn-bord:#5b616b;--piste:#39393d;--survol:#23272d;
    --rouge-fond:#3a1d1b;--orange-fond:#3a2c12;--bleu-fond:#18233a;--console:#0f1114;--console-texte:#d6dae0}
  *{box-sizing:border-box}
  [hidden]{display:none!important}
  body{margin:0;font:14px system-ui,sans-serif;color:var(--texte);background:var(--fond)}
  main{max-width:1180px;margin:0 auto;padding:12px 16px 40px}
  :focus-visible{outline:2px solid var(--bleu);outline-offset:2px}
  .sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
  .entete{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
  .entete .gauche{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
  h1{font-size:20px;margin:6px 0 10px}
  h2{font-size:15px;margin:0 0 8px}
  code{font-size:.92em}
  .puce{padding:2px 9px;border-radius:12px;border:1px solid var(--bord);white-space:nowrap;font-size:12px;color:var(--doux)}
  .puce.encours{color:var(--bleu);border-color:var(--bleu)}.puce.ok{color:var(--vert);border-color:var(--vert)}
  .puce.erreur{color:var(--rouge);border-color:var(--rouge)}.puce.alerte{color:var(--orange);border-color:var(--orange)}
  .theme{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--doux);cursor:pointer;user-select:none}
  .theme input{position:absolute;opacity:0;width:1px;height:1px;margin:0}
  .interrupteur{position:relative;flex:none;width:2.6em;height:1.5em;border-radius:.75em;background:var(--piste);transition:background .2s}
  .interrupteur::after{content:"";position:absolute;top:.15em;left:.15em;width:1.2em;height:1.2em;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.3);transition:transform .2s}
  .theme input:checked + .interrupteur{background:#34c759}
  .theme input:checked + .interrupteur::after{transform:translateX(1.1em)}
  .theme input:focus-visible + .interrupteur{outline:2px solid var(--bleu);outline-offset:2px}
  .onglets{display:flex;gap:4px;border-bottom:1px solid var(--bord);margin:6px 0 12px;flex-wrap:wrap}
  .onglets button{padding:6px 16px;border:1px solid var(--bord);border-bottom:none;border-radius:6px 6px 0 0;background:var(--piste);color:var(--texte);font:inherit;cursor:pointer}
  .onglets button[aria-selected="true"]{background:var(--carte);font-weight:600}
  .carte{background:var(--carte);border:1px solid var(--bord);border-radius:8px;padding:10px 12px}
  .disposition{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:12px;align-items:start;margin-bottom:12px}
  .commandes{display:flex;flex-direction:column;gap:10px}
  .erreur{color:var(--rouge);font-size:12.5px}
  .doux{color:var(--doux)}.discret{color:var(--discret);font-size:12px}
  .vide{color:var(--discret);font-size:13px;padding:6px 0}
  .carte-tete{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
  .lien{background:none;border:none;color:var(--bleu);cursor:pointer;font:inherit;font-size:12.5px;padding:0;text-decoration:underline}
  .defile{overflow-x:auto}
  .envs{width:100%;border-collapse:collapse}
  .envs th{text-align:left;font-weight:600;color:var(--doux);font-size:12.5px;padding:6px 8px;border-bottom:1px solid var(--bord)}
  .envs td{padding:8px;border-top:1px solid var(--bord);vertical-align:top}
  .envs tr.coche{background:var(--bleu-fond)}
  .envs input[type=checkbox],.action input{width:16px;height:16px;margin:2px 0 0}
  .envs .nom{font:600 13px ui-monospace,Consolas,monospace;overflow-wrap:anywhere;cursor:pointer}
  .envs td:nth-child(3){white-space:nowrap;font-size:12.5px}
  .envs td:nth-child(4) .champ{min-width:6.5em}.envs td:nth-child(5) .champ{min-width:5.5em}.envs td:nth-child(6) .champ{min-width:11em}
  .notes{display:flex;flex-direction:column;gap:1px;margin-top:3px;font-size:12px}
  .notes:empty{display:none}
  .champ{font:inherit;font-size:13px;padding:4px 6px;background:var(--btn);color:var(--texte);border:1px solid var(--btn-bord);border-radius:4px;width:100%;min-width:0}
  .champ[aria-invalid="true"]{border-color:var(--rouge);background:var(--rouge-fond)}
  .champ:disabled{opacity:.55}
  .action{display:flex;align-items:flex-start;gap:8px;padding:4px 0;font-size:13.5px;cursor:pointer}
  .action.fixe{color:var(--discret);cursor:default}
  .action small{display:block;color:var(--discret);font-size:11.5px}
  .btn{display:inline-block;padding:6px 12px;border-radius:6px;border:1px solid var(--btn-bord);background:var(--btn);color:var(--texte);font:inherit;font-size:13px;cursor:pointer;text-align:center}
  .btn:not(:disabled):hover{border-color:var(--bleu)}
  .btn.p{background:var(--accent);color:#fff;border-color:var(--accent);font-weight:600}
  .btn.danger{color:var(--rouge);border-color:var(--rouge)}
  .btn.o{color:var(--orange);border-color:var(--orange)}
  .btn:disabled{opacity:.5;cursor:not-allowed}
  .pile{display:flex;flex-direction:column;gap:8px}
  .rangee{display:flex;gap:8px;flex-wrap:wrap}
  .rangee .btn{flex:1 1 auto}
  .avert{font-size:12px;color:var(--orange);margin:0}
  .champ-pin{display:flex;flex-direction:column;gap:3px;margin-top:8px;font-size:13px}
/*CSS_SUIVI*/
/*CSS_SAUVEGARDE*/
/*CSS_AIDE*/
  @media (max-width:860px){.disposition{grid-template-columns:1fr}}
  @media (max-width:700px){
    main{padding:8px 12px 30px}
    .envs thead{position:absolute;left:-9999px}
    .envs,.envs tbody,.envs tr,.envs td{display:block}
    .envs tr{padding:6px 0;border-top:1px solid var(--bord)}
    .envs td{border:0;padding:3px 8px}
    .envs td[data-th]::before{content:attr(data-th);display:block;font-size:12px;color:var(--doux)}
  }
  @media (prefers-reduced-motion:reduce){.interrupteur,.interrupteur::after{transition:none}}
</style>
</head>
<body>
<main>
  <div class="entete">
    <div class="gauche"><h1>Build et téléversement</h1><span id="etat" class="puce" role="status">au repos</span></div>
    <label class="theme" for="theme">
      <span>Mode sombre</span>
      <input id="theme" type="checkbox" role="switch">
      <span class="interrupteur" aria-hidden="true"></span>
    </label>
  </div>
  <div id="message" class="erreur" role="alert"></div>
  <div class="onglets" role="tablist" aria-label="Onglets de l'outil">
    <button id="onglet-build" type="button" role="tab" aria-selected="true" aria-controls="vue-build">Build</button>
    <button id="onglet-sauvegarde" type="button" role="tab" aria-selected="false" aria-controls="vue-sauvegarde" tabindex="-1">Sauvegarde configuration</button>
    <button id="onglet-aide" type="button" role="tab" aria-selected="false" aria-controls="vue-aide" tabindex="-1">Aide</button>
  </div>
  <div id="vue-build" role="tabpanel" aria-labelledby="onglet-build">
    <div class="disposition">
      <section class="carte" aria-labelledby="t-envs">
        <div class="carte-tete"><h2 id="t-envs">Environnements</h2><button id="relire" class="lien" type="button">Relire les ports et les modules</button></div>
        <div class="defile">
          <table class="envs">
            <thead><tr><th><span class="sr">Choisir</span></th><th scope="col">Environnement</th><th scope="col">Release</th><th scope="col">Méthode</th>
              <th scope="col">Port COM</th><th scope="col">Adresse du module</th></tr></thead>
            <tbody id="liste"><tr><td colspan="6" class="vide">Lecture des environnements…</td></tr></tbody>
          </table>
        </div>
        <datalist id="ports-com"></datalist>
      </section>
      <aside class="commandes">
        <div class="carte">
          <h2>Actions</h2>
          <label class="action"><input type="checkbox" name="action" value="compiler"> <span>Compiler le firmware</span></label>
          <label class="action fixe"><input type="checkbox" checked disabled> <span>Sauvegarder cfg.json et presets.json<small>avant tout envoi, si le module répond</small></span></label>
          <label class="action"><input type="checkbox" name="action" value="upload"> <span>Téléverser le firmware<small>compile d'abord ce qui a changé</small></span></label>
          <label class="action"><input type="checkbox" name="action" value="erase_upload"> <span>Effacer puis téléverser<small>câble seulement</small></span></label>
          <label class="action fixe"><input type="checkbox" checked disabled> <span>Vérifier la version (/json/info)<small>après tout envoi, sauf après un effacement</small></span></label>
          <p class="discret">Ordre dans un env : compiler, sauvegarder, téléverser, vérifier. Un échec arrête cet env, les suivants continuent.</p>
          <label class="champ-pin">PIN du module (s'il en demande un)
            <input id="pin" class="champ" type="password" autocomplete="off" spellcheck="false"></label>
        </div>
        <div class="carte pile">
          <div class="rangee">
            <button id="lancer" class="btn p" type="button" disabled>Lancer (0 env)</button>
            <button id="arreter" class="btn" type="button" disabled>Arrêter après cet env</button>
          </div>
          <div id="refus" class="erreur" role="alert"></div>
          <button id="arret-immediat" class="btn danger" type="button" disabled>Arrêt immédiat</button>
          <p class="avert">Arrêt immédiat : le pio en cours est tué. Par câble, un module en plein téléversement peut rester à moitié flashé ;
            un envoi par le réseau est coupé aussi, l'état du module n'est alors pas garanti.</p>
          <div id="info" class="discret" role="status"></div>
        </div>
      </aside>
    </div>
<!--VUE_SUIVI-->
  </div>
<!--VUE_SAUVEGARDE-->
<!--VUE_AIDE-->
</main>

<script>
"use strict";
var $ = function (id) { return document.getElementById(id); };
var DELAI_APPEL = 15000;        // ms : lectures courtes
var DELAI_LANCER = 120000;      // ms : /lancer interroge les builds en cours, jusqu'a ~50 s cote serveur
var ACTIONS = ["compiler", "upload", "erase_upload"];
var PORT = /^COM\d{1,3}$/i;
var envs = [], parNom = {}, choix = {}, ui = {}, ports = [], enCours = false, attente = false;

// Cree un element : h("div", {class:"x", onclick:f}, enfants...) ; les textes passent par textContent.
function h(balise, attrs) {
  var e = document.createElement(balise);
  for (var k in (attrs || {})) {
    if (k.slice(0, 2) === "on") e[k] = attrs[k];
    else if (k === "texte") e.textContent = attrs[k];
    else e.setAttribute(k, attrs[k]);
  }
  for (var i = 2; i < arguments.length; i++) {
    var c = arguments[i];
    if (c === null || c === undefined || c === false) continue;
    e.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
  }
  return e;
}

// Appel HTTP qui ne leve jamais : {ok, statut, donnees, texte}. Les POST portent X-Build: 1.
async function appel(url, corps, delai) {
  var ctrl = new AbortController(), duree = delai || DELAI_APPEL;
  var minuteur = setTimeout(function () { ctrl.abort(); }, duree);
  var opts = {cache: "no-store", signal: ctrl.signal};
  if (corps !== undefined) {
    opts.method = "POST";
    opts.headers = {"X-Build": "1", "Content-Type": "application/json"};
    opts.body = JSON.stringify(corps);
  }
  try {
    var r = await fetch(url, opts), texte = await r.text(), donnees = null;
    try { donnees = JSON.parse(texte); } catch (e) { donnees = null; }
    return {ok: r.ok, statut: r.status, donnees: donnees, texte: texte};
  } catch (e) {
    return {ok: false, statut: 0, donnees: null, texte: ctrl.signal.aborted
      ? "pas de réponse en " + Math.round(duree / 1000) + " s (l'opération a peut-être abouti : voir le suivi)" : "outil injoignable"};
  } finally {
    clearTimeout(minuteur);
  }
}
// Message d'une reponse en echec : celui du serveur tel quel ; un 502 (module injoignable, disque) en libelle neutre.
function msg(r) { return r.statut === 502 ? "opération impossible : " + r.texte : r.texte || "HTTP " + r.statut; }

// ---------- theme et onglets ----------
$("theme").checked = document.documentElement.getAttribute("data-theme") === "sombre";
$("theme").onchange = function () {
  var t = this.checked ? "sombre" : "clair";
  document.documentElement.setAttribute("data-theme", t);
  try { localStorage.setItem("build-theme", t); } catch (e) {}
};
var ONGLETS = ["build", "sauvegarde", "aide"];
function montreOnglet(nom) {
  ONGLETS.forEach(function (o) {
    $("onglet-" + o).setAttribute("aria-selected", String(o === nom));
    $("onglet-" + o).tabIndex = o === nom ? 0 : -1;
    $("vue-" + o).hidden = o !== nom;
  });
  if (nom === "sauvegarde") sOuvre();
}
ONGLETS.forEach(function (o, i) {
  $("onglet-" + o).onclick = function () { montreOnglet(o); };
  $("onglet-" + o).onkeydown = function (ev) {       // fleches : onglet voisin ; Origine et Fin : premier et dernier
    var d = ev.key === "ArrowRight" ? 1 : ev.key === "ArrowLeft" ? -1 : 0;
    var n = ev.key === "Home" ? ONGLETS[0] : ev.key === "End" ? ONGLETS[ONGLETS.length - 1] : d ? ONGLETS[(i + d + ONGLETS.length) % ONGLETS.length] : "";
    if (!n) return;
    ev.preventDefault();
    montreOnglet(n);
    $("onglet-" + n).focus();
  };
});

// ---------- environnements ----------
function caseAction(a) { return document.querySelector('input[name=action][value="' + a + '"]'); }
function actionsCochees() { return ACTIONS.filter(function (a) { return caseAction(a).checked; }); }
function aUnEnvoi(actions) { return actions.indexOf("upload") >= 0 || actions.indexOf("erase_upload") >= 0; }
function envsCoches() { return envs.filter(function (e) { return choix[e.nom].coche; }); }

function valeurInitiale(e, d) {
  var methode = d ? d.methode : e.hote ? "reseau" : "cable";
  if (!e.ota) methode = "cable";
  var seul = ports.length === 1 ? ports[0].port : "";
  return {coche: !!d, methode: methode, port: e.port_memorise || (d && d.port) || seul || e.upload_port,
          hote: e.hote || (d && d.hote) || e.ip_liste,
          source: e.hote ? "module détecté" : d && d.hote ? "dernier lancement" : e.ip_liste ? "liste des modules" : ""};
}

function remplitPorts() {
  var l = $("ports-com");
  l.textContent = "";
  ports.forEach(function (p) { l.appendChild(h("option", {value: p.port, label: p.description})); });
}

function construitListe(donnees) {
  envs = donnees.envs;
  parNom = {};
  envs.forEach(function (e) { parNom[e.nom] = e; });
  var derniers = {}, d = donnees.derniers || {};
  (d.lignes || []).forEach(function (l) { derniers[l.env] = l; });
  envs.forEach(function (e) { choix[e.nom] = valeurInitiale(e, derniers[e.nom]); });
  (d.actions || []).forEach(function (a) { if (caseAction(a) && a !== "erase_upload") caseAction(a).checked = true; });
  var corps = $("liste");
  corps.textContent = "";
  ui = {};
  if (!envs.length) corps.appendChild(h("tr", {}, h("td", {colspan: "6", "class": "vide",
    texte: "Aucun environnement dans platformio_wled_cenv.ini : l'outil ne propose que les envs du fork."})));
  envs.forEach(function (e) { corps.appendChild(ligneEnv(e)); });
  majTout();
  sEnvs();
}

function ligneEnv(e) {
  var c = choix[e.nom], id = "env-" + e.nom;
  var coche = h("input", {type: "checkbox", id: id});
  var meth = h("select", {"class": "champ", "aria-label": "Méthode d'envoi de " + e.nom}, h("option", {value: "cable", texte: "Câble"}),
               h("option", {value: "reseau", texte: "Réseau"}));
  var port = h("input", {"class": "champ", type: "text", list: "ports-com", autocomplete: "off", spellcheck: "false", placeholder: "COMn",
                         "aria-label": "Port COM de " + e.nom});
  var hote = h("input", {"class": "champ", type: "text", autocomplete: "off", spellcheck: "false", placeholder: "adresse ou nom",
                         "aria-label": "Adresse du module de " + e.nom});
  var source = h("div", {"class": "discret"}), notes = h("div", {"class": "notes"});
  coche.onchange = function () { c.coche = coche.checked; majTout(); };
  meth.onchange = function () { c.methode = meth.value; majTout(); };
  port.oninput = function () { c.port = port.value; majTout(); };
  hote.oninput = function () { c.hote = hote.value; c.source = "saisie"; majTout(); };
  var tr = h("tr", {"data-env": e.nom}, h("td", {}, coche),
    h("td", {}, h("label", {"for": id, "class": "nom", texte: e.nom}),
      e.module ? h("div", {"class": "discret", texte: e.module}) : null, notes),
    h("td", {"data-th": "Release", texte: e.release}), h("td", {"data-th": "Méthode"}, meth), h("td", {"data-th": "Port COM"}, port),
    h("td", {"data-th": "Adresse du module"}, hote, source));
  ui[e.nom] = {tr: tr, coche: coche, meth: meth, port: port, hote: hote, source: source, notes: notes};
  return tr;
}

// Texte du probleme d'une ligne cochee pour les actions choisies, "" si aucun (le serveur revalide tout au lancement).
function probleme(e) {
  var c = choix[e.nom], acts = actionsCochees();
  if (!aUnEnvoi(acts)) return "";
  if (c.methode === "cable" && !PORT.test(c.port.trim())) return "port COM à choisir (COMn)";
  if (c.methode === "reseau" && !c.hote.trim()) return "adresse du module à saisir";
  if (c.methode === "reseau" && acts.indexOf("erase_upload") >= 0) return "« Effacer puis téléverser » se fait par câble seulement : passer cette ligne en câble";
  return "";
}

function majLigne(nom) {
  var e = parNom[nom], c = choix[nom], u = ui[nom], cable = c.methode === "cable", pb = c.coche ? probleme(e) : "";
  if (!u) return;
  u.tr.classList.toggle("coche", c.coche);
  u.coche.checked = c.coche;
  u.meth.value = c.methode;
  u.meth.options[1].disabled = !e.ota;
  u.port.disabled = !cable;
  if (document.activeElement !== u.port) u.port.value = c.port;
  if (document.activeElement !== u.hote) u.hote.value = c.hote;
  u.port.setAttribute("aria-invalid", String(!!pb && cable));
  u.hote.setAttribute("aria-invalid", String(!!pb && !cable));
  u.source.textContent = c.hote.trim() ? c.source : "";
  var notes = [];
  if (!e.ota) notes.push(["discret", "OTA absente de ce firmware : téléversement par câble seulement"]);
  if (pb) notes.push(["erreur", pb]);
  if (c.coche && cable && aUnEnvoi(actionsCochees()) && !c.hote.trim())
    notes.push(["discret", "sans adresse du module : sauvegarde d'avant flash sautée, version non vérifiée"]);
  u.notes.textContent = "";
  notes.forEach(function (n) { u.notes.appendChild(h("div", {"class": n[0], texte: n[1]})); });
}

function majBouton() {
  var n = envsCoches().length, b = $("lancer");
  b.textContent = "Lancer (" + n + " env)";
  b.disabled = enCours || attente || !n || !actionsCochees().length;
  $("arreter").disabled = !enCours;
  $("arret-immediat").disabled = !enCours;
  var ce = caseAction("erase_upload"), enReseau = envsCoches().some(function (e) { return choix[e.nom].methode === "reseau"; });
  ce.disabled = !ce.checked && enReseau;                     // jamais grisee une fois cochee : on ne pourrait plus la decocher
  ce.parentNode.title = ce.disabled ? "Par câble seulement : une ligne cochée est en méthode réseau" : "";
  if (L) L.ordre.forEach(function (env) { if (L.blocs[env].forcer) L.blocs[env].forcer.disabled = enCours || attente; });
}
function majTout() {
  Object.keys(ui).forEach(majLigne);
  majBouton();
}
function majEtat() {
  var t = "au repos", k = "";
  if (fluxCoupe) { t = "flux interrompu : reconnexion…"; k = "alerte"; }
  else if (attente) { t = "vérification en cours…"; k = "encours"; }
  else if (enCours) {
    var courant = L ? L.ordre.filter(function (env) { return L.blocs[env].statut === "encours"; })[0] : "";
    t = "en cours" + (courant ? " : " + courant : ""); k = "encours";
  } else if (L && L.fin) {
    t = L.fin.resultat === "arrete" ? "arrêté" : L.fin.echecs.length ? "terminé avec échec" : "terminé";
    k = L.fin.echecs.length ? "erreur" : L.fin.resultat === "arrete" ? "alerte" : "ok";
  }
  $("etat").textContent = t;
  $("etat").className = "puce " + k;
}

async function chargeEnvs(relecture) {
  var r = await appel("/envs");
  if (!r.ok || !r.donnees || !Array.isArray(r.donnees.envs)) {
    $("message").textContent = "Liste des environnements indisponible : " + msg(r) + (relecture ? "" : " (nouvel essai dans 4 s)");
    if (!relecture) setTimeout(chargeEnvs, 4000);
    return;
  }
  $("message").textContent = "";
  ports = r.donnees.ports || [];
  remplitPorts();
  if (!relecture) { construitListe(r.donnees); return; }
  r.donnees.envs.forEach(function (e) {                        // garde cases et saisies ; met a jour les modules vus
    var c = choix[e.nom];
    parNom[e.nom] = e;
    if (c && e.hote && c.source !== "saisie") { c.hote = e.hote; c.source = "module détecté"; }
  });
  majTout();
}
$("relire").onclick = function () { chargeEnvs(true); };
document.querySelectorAll("input[name=action]").forEach(function (i) {
  i.onchange = function () {
    var autre = {upload: "erase_upload", erase_upload: "upload"}[i.value];     // l'un OU l'autre : les enchainer flasherait deux fois
    if (autre && i.checked) caseAction(autre).checked = false;
    majTout();
  };
});

// ---------- lancement et arret ----------
// Lancement (ou relance forcee) : une seule requete a la fois. Rend vrai si le serveur l'a accepte.
async function lance(lignes, actions, pins, forcer) {
  $("lancer").disabled = true;
  attente = true;
  majBouton(); majEtat();
  $("refus").textContent = "";
  $("info").textContent = "Vérification en cours : l'outil cherche un build déjà lancé sur ce poste (jusqu'à une minute)…";
  var r = await appel("/lancer", {lignes: lignes, actions: actions, pins: pins, forcer: forcer}, DELAI_LANCER);
  if (r.ok) await reprise();                   // l'etat vient du serveur : une serie qui echoue tout de suite est deja finie
  attente = false;
  $("info").textContent = "";
  if (r.ok) {
    $("pin").value = "";
    $("info").textContent = "Lancement accepté.";
    $("suivi").scrollIntoView({block: "start", behavior: "smooth"});
  } else {
    var ul = h("ul", {});
    msg(r).split(" ; ").forEach(function (m) { ul.appendChild(h("li", {texte: m})); });
    $("refus").appendChild(h("div", {texte: r.statut ? "Lancement refusé :" : "Lancement :"}));
    $("refus").appendChild(ul);
    $("refus").scrollIntoView({block: "nearest"});             // une relance forcee part du suivi : le refus doit se voir
  }
  majBouton(); majEtat();
  return r.ok;
}

$("lancer").onclick = async function () {
  var acts = actionsCochees(), coches = envsCoches();
  var lignes = coches.map(function (e) {
    var c = choix[e.nom];
    return {env: e.nom, methode: c.methode, port: c.methode === "cable" ? c.port.trim().toUpperCase() : "", hote: c.hote.trim()};
  });
  if (coches.some(probleme)) { $("refus").textContent = "Lancement impossible : compléter les champs signalés en rouge."; majTout(); return; }
  if (acts.indexOf("erase_upload") >= 0 && !confirm("Effacer puis téléverser : TOUTE la flash va être effacée sur " + lignes.map(function (l) {
        return l.env + " (" + l.port + ")"; }).join(", ") + ".\n\nLe module perd ses réglages, ses presets et son Wi-Fi, sauf les identifiants Wi-Fi "
      + "compilés dans le firmware (my_config_secrets.h). Une sauvegarde est prise avant si le module répond ; la version n'est pas vérifiée après.\n\nContinuer ?")) return;
  var pin = $("pin").value, pins = {};
  if (pin) lignes.forEach(function (l) { if (l.methode === "reseau") pins[l.env] = pin; });
  await lance(lignes, acts, pins, []);
};

$("arreter").onclick = async function () {
  var r = await appel("/arreter", {immediat: false});
  $("info").textContent = r.ok ? "Arrêt demandé : l'env en cours ira à son terme, aucun suivant ne partira." : "Arrêt refusé : " + msg(r);
};
$("arret-immediat").onclick = async function () {
  if (!confirm("Arrêt immédiat : le pio en cours est tué.\n\nPar câble, un module en plein téléversement peut rester à moitié flashé : il faudra "
      + "le reflasher. Un envoi par le réseau est coupé aussi : l'état du module n'est alors pas garanti (il a pu appliquer le nouveau firmware).\n\nContinuer ?")) return;
  var r = await appel("/arreter", {immediat: true});
  $("info").textContent = r.ok ? "Arrêt immédiat demandé." : "Arrêt refusé : " + msg(r);
};

// Etat au chargement et a la reconnexion du flux : un outil redemarre n'a plus de serie en cours.
async function reprise() {
  var r = await appel("/execution");
  if (!r.ok || !r.donnees) return;
  enCours = !!r.donnees.en_cours;
  if (typeof r.donnees.numero === "number" && r.donnees.numero < dernierN) interrompt();   // outil redemarre : numerotation repartie
  majBouton(); majEtat();
}
/*JS_SUIVI*/
/*JS_SAUVEGARDE*/
chargeEnvs();
reprise();
ouvreFlux();
</script>
</body>
</html>
"""

PAGE = (BASE.replace("/*CSS_SUIVI*/", build_page_suivi.CSS).replace("/*CSS_SAUVEGARDE*/", build_page_sauvegarde.CSS)
        .replace("/*CSS_AIDE*/", build_page_aide.CSS).replace("<!--VUE_SUIVI-->", build_page_suivi.HTML)
        .replace("<!--VUE_SAUVEGARDE-->", build_page_sauvegarde.HTML).replace("<!--VUE_AIDE-->", build_page_aide.HTML)
        .replace("/*JS_SUIVI*/", build_page_suivi.JS).replace("/*JS_SAUVEGARDE*/", build_page_sauvegarde.JS))
