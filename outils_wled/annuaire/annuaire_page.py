"""Page de l'annuaire des outils WLED (GET /) : onglets Outils et Aide, HTML/CSS/JS sans dependance.

Porte de la page de l'annuaire du fork Tasmota, sans la rangee des lieux ni les champs de port serie.
PAGE est une chaine servie telle quelle par annuaire_outils.py. Elle interroge /registre (une fois),
/etat (toutes les 3 s, arrete quand l'onglet est cache), /console (tant que le panneau est ouvert), /modules (toutes
les 30 s, bloc Modules : annuaire_page_modules.py) et poste /lance, /arrete, /modules/apercu et /modules/ecrit avec
l'en-tete X-Annuaire: 1. Chaque appel est abandonne au bout de DELAI_APPEL (10 s ; un POST /arrete peut prendre ~5 s) :
la page affiche un message et l'interrogation periodique reprend.
Tout texte venu du serveur, des outils ou du reseau est insere par textContent, jamais par innerHTML (seul l'est
le trace des icones SVG, constant).
"""

PAGE = r"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Annuaire WLED</title>
<script>
  // Theme applique AVANT le rendu (pas d'eclair blanc) : choix memorise, sinon celui du systeme.
  (function () {
    var t = null;
    try { t = localStorage.getItem("annuaire-theme"); } catch (e) {}
    if (t !== "clair" && t !== "sombre")
      t = (window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches) ? "sombre" : "clair";
    document.documentElement.setAttribute("data-theme", t);
  })();
</script>
<style>
  :root{color-scheme:light;--fond:#f6f7f9;--carte:#fff;--bord:#ddd;--texte:#222;--doux:#666;--discret:#777;--bleu:#2563eb;--vert:#2a9d4a;--gris:#aaa;--orange:#c27400;--rouge:#c0392b;
    --onglet:#e8e8e8;--onglet-bord:#ccc;--btn:#fff;--btn-bord:#888;--reseau-fond:#eef3ff;--reseau-bord:#c9d8ff;--piste:#e9e9ea}
  :root[data-theme="sombre"]{color-scheme:dark;--fond:#121417;--carte:#1d2025;--bord:#33373e;--texte:#e6e6e6;--doux:#a8adb5;--discret:#8b9099;--bleu:#5b93ff;--vert:#3fbf63;--gris:#6b7078;--orange:#f0a020;--rouge:#ff6b5b;
    --onglet:#262a30;--onglet-bord:#3a3f47;--btn:#262a30;--btn-bord:#555b64;--reseau-fond:#18233a;--reseau-bord:#2c3f66;--piste:#39393d}
  *{box-sizing:border-box}
  body{margin:0;font:14px system-ui,sans-serif;color:var(--texte);background:var(--fond)}
  main{max-width:1100px;margin:0 auto;padding:12px 16px 40px}
  .entete{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
  h1{font-size:20px;margin:6px 0 10px}
  .theme{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--doux);cursor:pointer;user-select:none}
  .theme input{position:absolute;opacity:0;width:1px;height:1px;margin:0}
  /* Taille en em : l'interrupteur suit la taille du texte de son libelle (13 px -> ~34 x 20 px). */
  .interrupteur{position:relative;flex:none;width:2.6em;height:1.5em;border-radius:.75em;background:var(--piste);transition:background .2s}
  .interrupteur::after{content:"";position:absolute;top:.15em;left:.15em;width:1.2em;height:1.2em;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.3);transition:transform .2s}
  .theme input:checked + .interrupteur{background:#34c759}
  .theme input:checked + .interrupteur::after{transform:translateX(1.1em)}
  .theme input:focus-visible + .interrupteur{outline:2px solid var(--bleu);outline-offset:2px}
  .onglets{display:flex;gap:4px;border-bottom:1px solid var(--onglet-bord);margin-bottom:12px}
  .onglets button{padding:6px 16px;border:1px solid var(--onglet-bord);border-bottom:none;border-radius:6px 6px 0 0;background:var(--onglet);color:var(--texte);font:inherit;cursor:pointer}
  .onglets button.on{background:var(--carte);font-weight:600}
  .groupe{font-size:11px;text-transform:uppercase;color:var(--discret);margin:14px 0 6px;letter-spacing:.04em}
  .tuiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:10px}
  .tuile{background:var(--carte);border:1px solid var(--bord);border-radius:8px;padding:10px 12px;display:flex;flex-direction:column;gap:6px}
  .tuile h3{margin:0;font-size:15px}
  .tuile p{margin:0;color:var(--doux);font-size:12px}
  .pastille{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;background:var(--gris)}
  .pastille.marche{background:var(--vert)}.pastille.bloque{background:var(--orange)}
  .meta{font-size:11px;color:var(--discret)}
  .raison{font-size:12px;color:var(--orange)}
  .erreur{font-size:12px;color:var(--rouge)}
  .actions{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:auto}
  .btn{display:inline-block;padding:4px 12px;border-radius:5px;border:1px solid var(--btn-bord);background:var(--btn);color:var(--texte);font:inherit;font-size:13px;cursor:pointer;text-decoration:none}
  .btn.p{background:var(--bleu);color:#fff;border-color:var(--bleu)}
  .btn:disabled{opacity:.5;cursor:default}
  .btn svg{width:1em;height:1em;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round;vertical-align:-.14em}
  .btn:not(.p):hover{border-color:var(--bleu);color:var(--bleu)}
  .ligne-sw{display:flex;align-items:center;gap:8px;margin-top:auto;min-height:32px}.ligne-sw .actions{margin:0}.ligne-sw .et{font-size:12px;color:var(--doux);flex:1;text-align:right}
  .sw{position:relative;width:46px;height:28px;border-radius:14px;border:0;background:var(--gris);padding:0;flex:none;cursor:pointer;transition:background .2s}
  .sw::after{content:"";position:absolute;top:2px;left:2px;width:24px;height:24px;border-radius:50%;background:#fff;box-shadow:0 1px 3px #0005;transition:transform .2s}
  .sw[aria-checked=true]{background:var(--vert)}.sw[aria-checked=true]::after{transform:translateX(18px)}
  .sw:disabled{opacity:.5;cursor:default}
  .lien{background:none;border:none;color:var(--bleu);cursor:pointer;font:inherit;font-size:12px;padding:0;text-decoration:underline}
  .reseau{background:var(--reseau-fond);border:1px solid var(--reseau-bord);border-radius:8px;padding:8px 12px;margin-bottom:10px;font-size:12px}
  .reseau code{word-break:break-all}
  .reseau div{margin-top:4px}
  .console{background:#1e1e1e;color:#cfc;font:11px/1.35 Consolas,monospace;padding:8px;border-radius:6px;max-height:300px;overflow:auto;white-space:pre-wrap;word-break:break-all;margin:6px 0 0}
  #panneau{margin-top:16px;display:none}
  #panneau header{display:flex;justify-content:space-between;align-items:center}
  .voile{position:fixed;inset:0;background:rgba(0,0,0,.45);display:none;align-items:center;justify-content:center;padding:12px;z-index:5}
  .modale{background:var(--carte);color:var(--texte);border-radius:10px;padding:16px;width:100%;max-width:440px;max-height:92vh;overflow:auto}
  .modale h2{margin:0 0 10px;font-size:17px}
  .champ{display:flex;flex-direction:column;gap:3px;margin:8px 0;font-size:13px}
  .champ input{font:inherit;padding:5px 6px;width:100%;background:var(--btn);color:var(--texte);border:1px solid var(--btn-bord);border-radius:4px}
  .champ input[type=checkbox]{width:auto;align-self:flex-start;padding:0}
  .modale .actions{justify-content:flex-end;margin-top:14px}
  .aide section{background:var(--carte);border:1px solid var(--bord);border-radius:8px;padding:10px 14px;margin:10px 0}
  .aide h2{margin:0 0 4px;font-size:16px}
  .aide h3{margin:8px 0 2px;font-size:12px;text-transform:uppercase;color:var(--discret)}
  .aide p,.aide ul{margin:2px 0;font-size:13px}
  .intro{background:var(--carte);border:1px solid var(--bord);border-radius:8px;padding:10px 14px;font-size:13px}
  @media (max-width:600px){.tuiles{grid-template-columns:1fr}main{padding:8px 16px 30px}}
/*MODULES_CSS*/
</style>
</head>
<body>
<main>
  <div class="entete">
    <h1>Annuaire WLED</h1>
    <label class="theme" for="theme">
      <span>Mode sombre</span>
      <input id="theme" type="checkbox" role="switch">
      <span class="interrupteur" aria-hidden="true"></span>
    </label>
  </div>
  <div class="onglets" role="tablist">
    <button id="onglet-outils" class="on" type="button">Outils</button>
    <button id="onglet-aide" type="button">Aide</button>
  </div>
  <div id="vue-outils">
    <!--MODULES_HTML-->
    <div id="message" class="erreur"></div>
    <div id="reseau"></div>
    <div id="grille"></div>
    <div id="panneau">
      <header><strong id="panneau-titre"></strong><button id="panneau-ferme" class="lien" type="button">fermer</button></header>
      <pre id="panneau-texte" class="console"></pre>
    </div>
  </div>
  <div id="vue-aide" class="aide" style="display:none"></div>
</main>

<div id="voile" class="voile">
  <form id="modale" class="modale">
    <h2 id="modale-titre"></h2>
    <div id="modale-champs"></div>
    <div id="modale-erreur" class="erreur"></div>
    <div class="actions">
      <button id="modale-annule" class="btn" type="button">Annuler</button>
      <button id="modale-ok" class="btn p" type="submit">Lancer</button>
    </div>
  </form>
</div>

<script>
"use strict";
var $ = function (id) { return document.getElementById(id); };
var registre = null, etats = {}, derniers = {}, liensReseau = [], occupe = {}, erreurs = {}, consoleId = null;
var modaleId = null, enCours = false;
/*MODULES_JS*/
// Etat garde pour le retour depuis un outil (barre « Annuaire ») : onglet et console ouverte.
function memo(cle, v) { try { if (v) localStorage.setItem(cle, v); else localStorage.removeItem(cle); } catch (e) {} }
function relu(cle) { try { return localStorage.getItem(cle) || ""; } catch (e) { return ""; } }
var DELAI_APPEL = 10000;     // ms : au-dela, l'appel est abandonne (AbortController)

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

// Appel HTTP qui ne leve jamais : {ok, statut, donnees, erreur}. Abandonne au bout de DELAI_APPEL.
async function appel(url, corps) {
  var ctrl = new AbortController();
  var minuterie = setTimeout(function () { ctrl.abort(); }, DELAI_APPEL);
  var opts = {cache: "no-store", signal: ctrl.signal};
  if (corps !== undefined) {
    opts.method = "POST";
    opts.headers = {"X-Annuaire": "1", "Content-Type": "application/json"};
    opts.body = JSON.stringify(corps);
  }
  var texte = "", statut = 0;
  try {
    var r = await fetch(url, opts);
    statut = r.status;
    texte = await r.text();
  } catch (e) {
    var abandon = ctrl.signal.aborted;
    clearTimeout(minuterie);
    return {ok: false, statut: 0, donnees: null,
            erreur: abandon ? "Pas de réponse de l'annuaire en " + (DELAI_APPEL / 1000) + " s" : "Annuaire injoignable"};
  }
  clearTimeout(minuterie);
  var donnees = null;
  try { donnees = JSON.parse(texte); } catch (e) { donnees = null; }
  if (statut >= 200 && statut < 300 && donnees !== null) return {ok: true, statut: statut, donnees: donnees, erreur: ""};
  var msg = donnees && donnees.erreur ? donnees.erreur : "Réponse inattendue (" + statut + ")";
  return {ok: false, statut: statut, donnees: donnees, erreur: msg};
}

function heure(debut) { return debut && debut.length >= 16 ? debut.slice(11, 16) : ""; }
function parId(id) { return registre.outils.filter(function (o) { return o.id === id; })[0]; }

// ---------- tuiles ----------
var ICO_ECRAN = '<rect width="20" height="14" x="2" y="3" rx="2"/><path d="M8 21h8"/><path d="M12 17v4"/>';
function icone(trace) {
  var s = h("span");
  s.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true">' + trace + '</svg>';
  return s.firstChild;
}
function tuile(o) {
  var e = etats[o.id] || {etat: "arrete", port: o.port_defaut};
  var attente = occupe[o.id];
  var meta = ":" + (e.port || o.port_defaut) + (e.etat === "marche" && e.debut ? " · depuis " + heure(e.debut) : "");
  var actions = h("div", {"class": "actions"});
  var marche = e.etat === "marche";
  var interrupteur = h("button", {"class": "sw", type: "button", role: "switch", "aria-checked": marche ? "true" : "false",
    "aria-label": (marche ? "Arrêter " : "Lancer ") + o.nom, title: marche ? "Arrêter" : "Lancer"});
  interrupteur.disabled = !!attente || (marche && !e.peut_arreter);
  interrupteur.onclick = function () { if (marche) arrete(o); else ouvreLancement(o); };
  var texte = attente || (marche ? (e.peut_arreter ? "En cours" : "En cours (non arrêtable ici)") : "Arrêté");
  if (!attente) {
    if (marche && e.lien)
      actions.appendChild(h("a", {"class": "btn", href: e.lien, title: "Ouvrir", "aria-label": "Ouvrir " + o.nom}, icone(ICO_ECRAN), " Ouvrir"));
    if (e.console)
      actions.appendChild(h("button", {"class": "lien", type: "button", texte: "console", onclick: function () { ouvreConsole(o); }}));
  }
  return h("div", {"class": "tuile", "data-id": o.id},
    h("h3", {}, h("span", {"class": "pastille " + (e.etat || "arrete")}), o.nom),
    h("p", {texte: o.interet}),
    h("div", {"class": "meta", texte: meta}),
    e.etat === "marche" && e.lance_ailleurs ? h("div", {"class": "meta", texte: "lancé ailleurs"}) : null,
    e.raison ? h("div", {"class": "raison", texte: e.raison}) : null,
    e.lie ? h("div", {"class": "erreur lie", texte: "liée à l'annuaire : s'arrêtera avec VS Code"}) : null,
    erreurs[o.id] ? h("div", {"class": "erreur", texte: erreurs[o.id]}) : null,
    h("div", {"class": "ligne-sw"}, actions, h("span", {"class": "et", texte: texte}), interrupteur));
}

function dessine() {
  var grille = $("grille");
  grille.textContent = "";
  if (!registre) return;
  registre.groupes.forEach(function (g) {
    var outils = registre.outils.filter(function (o) { return o.groupe === g; });
    if (!outils.length) return;
    grille.appendChild(h("div", {"class": "groupe", texte: g}));
    var bloc = h("div", {"class": "tuiles"});
    outils.forEach(function (o) { bloc.appendChild(tuile(o)); });
    grille.appendChild(bloc);
  });
  var r = $("reseau");
  r.textContent = "";
  if (liensReseau.length) {
    var boite = h("div", {"class": "reseau"}, h("strong", {texte: "Depuis un autre appareil du réseau"}));
    liensReseau.forEach(function (l) {
      boite.appendChild(h("div", {}, h("code", {texte: l}), " ",
        h("button", {"class": "lien", type: "button", texte: "copier", onclick: function () { copie(l); }})));
    });
    r.appendChild(boite);
  }
}

function copie(texte) {
  try {
    if (navigator.clipboard) { navigator.clipboard.writeText(texte).catch(function () {}); return; }
  } catch (e) {}
  var t = h("textarea", {}); t.value = texte; document.body.appendChild(t); t.select();
  try { document.execCommand("copy"); } catch (e) {}
  document.body.removeChild(t);
}

// ---------- interrogation periodique ----------
async function rafraichit() {
  if (enCours || !registre) return;
  enCours = true;
  try {
    var r = await appel("/etat");
    if (r.ok && r.donnees && Array.isArray(r.donnees.outils)) {
      etats = {};
      r.donnees.outils.forEach(function (e) { etats[e.id] = e; });
      liensReseau = r.donnees.liens_reseau || [];
      derniers = r.donnees.derniers || {};
      $("message").textContent = "";
    } else {
      $("message").textContent = "État indisponible : " + r.erreur;
    }
  } finally {
    enCours = false;           // meme apres un abandon : l'interrogation suivante repart
  }
  dessine();
  if (consoleId) majConsole();
}

async function charge() {
  var r = await appel("/registre");
  if (!r.ok || !r.donnees || !Array.isArray(r.donnees.outils)) {
    $("message").textContent = "Registre indisponible : " + r.erreur;
    setTimeout(charge, 3000);
    return;
  }
  registre = r.donnees;
  construitAide();
  if (relu("annuaire-onglet") === "aide") montre(true);
  var c = parId(relu("annuaire-console"));
  if (c) ouvreConsole(c);
  rafraichit();
}

setInterval(function () { if (!document.hidden) rafraichit(); }, 3000);
document.addEventListener("visibilitychange", function () { if (!document.hidden) rafraichit(); });

// ---------- arret et console ----------
async function arrete(o) {
  occupe[o.id] = "arrêt en cours…";
  erreurs[o.id] = "";
  dessine();
  var r = await appel("/arrete", {id: o.id});
  delete occupe[o.id];
  if (!r.ok) erreurs[o.id] = r.erreur;
  await rafraichit();
}

function ouvreConsole(o) {
  consoleId = o.id; memo("annuaire-console", o.id);
  $("panneau-titre").textContent = "Console de " + o.nom + " (200 dernières lignes)";
  $("panneau").style.display = "block";
  $("panneau-texte").textContent = "…";
  majConsole();
}

async function majConsole() {
  var id = consoleId;
  if (!id) return;
  var r = await appel("/console?id=" + encodeURIComponent(id));
  if (id !== consoleId) return;
  var zone = $("panneau-texte");
  var bas = zone.scrollTop + zone.clientHeight >= zone.scrollHeight - 20;
  if (r.ok && Array.isArray(r.donnees.lignes)) zone.textContent = r.donnees.lignes.join("\n") || "(console vide)";
  else zone.textContent = "Console indisponible : " + r.erreur;
  if (bas) zone.scrollTop = zone.scrollHeight;
}

$("panneau-ferme").onclick = function () { consoleId = null; memo("annuaire-console", ""); $("panneau").style.display = "none"; };

// ---------- fenetre de lancement ----------
function champ(libelle, controle) { return h("label", {"class": "champ"}, h("span", {texte: libelle}), controle); }

// Valeur memorisee au dernier lancement si elle est encore proposee (liste "valides"), sinon le defaut.
function initiale(o, p, valides) {
  var d = derniers[o.id], v = d && d[p.cle] !== undefined && d[p.cle] !== null ? String(d[p.cle]) : null;
  if (v === null) return p.defaut;
  if (valides && valides.indexOf(v) < 0) return p.defaut;
  return v;
}

// Outil sans parametre : lance tout de suite ; sinon la fenetre propose ses parametres (port, drapeaux).
function ouvreLancement(o) {
  erreurs[o.id] = "";
  if (!o.parametres.length) { lance(o, {}); return; }
  modaleId = o.id;
  $("modale-titre").textContent = "Lancer " + o.nom;
  $("modale-erreur").textContent = "";
  var champs = $("modale-champs");
  champs.textContent = "";
  o.parametres.forEach(function (p) {
    var ctl;
    if (p.genre === "drapeau") {
      ctl = h("input", {type: "checkbox"});
      ctl.checked = initiale(o, p, ["on", "off"]) === "on";
    } else {
      ctl = h("input", {type: "number", min: "1024", max: "65535", value: initiale(o, p, null)});
    }
    ctl.setAttribute("data-cle", p.cle);
    champs.appendChild(champ(p.libelle, ctl));
  });
  $("modale-ok").disabled = false;
  $("voile").style.display = "flex";
}

function ferme() { modaleId = null; $("voile").style.display = "none"; }
$("modale-annule").onclick = ferme;

$("modale").onsubmit = async function (ev) {
  ev.preventDefault();
  var o = modaleId && parId(modaleId);
  if (!o) return;
  var valeurs = {};
  var controles = $("modale-champs").querySelectorAll("[data-cle]");
  for (var i = 0; i < controles.length; i++) {
    var c = controles[i];
    valeurs[c.getAttribute("data-cle")] = c.type === "checkbox" ? (c.checked ? "on" : "off") : c.value;
  }
  $("modale-ok").disabled = true;
  $("modale-erreur").textContent = "";
  var r = await lance(o, valeurs);
  if (r.ok) ferme();
  else $("modale-erreur").textContent = r.erreur;
  $("modale-ok").disabled = false;
};

async function lance(o, valeurs) {
  occupe[o.id] = "lancement…";
  dessine();
  var r = await appel("/lance", {id: o.id, valeurs: valeurs});
  delete occupe[o.id];
  if (!r.ok && modaleId !== o.id) erreurs[o.id] = r.erreur;
  await rafraichit();
  return r;
}

// ---------- onglets et aide ----------
function montre(aide) {
  $("vue-outils").style.display = aide ? "none" : "block";
  $("vue-aide").style.display = aide ? "block" : "none";
  $("onglet-outils").className = aide ? "" : "on";
  $("onglet-aide").className = aide ? "on" : "";
  memo("annuaire-onglet", aide ? "aide" : "");
}
$("onglet-outils").onclick = function () { montre(false); };
$("onglet-aide").onclick = function () { montre(true); };

// Interrupteur clair / sombre : le theme est deja pose par le script du <head> ; ici, on le reflete
// et on memorise le choix (localStorage peut etre indisponible : le choix vaut alors pour la page).
$("theme").checked = document.documentElement.getAttribute("data-theme") === "sombre";
$("theme").onchange = function () {
  var t = this.checked ? "sombre" : "clair";
  document.documentElement.setAttribute("data-theme", t);
  try { localStorage.setItem("annuaire-theme", t); } catch (e) {}
};

// Texte "Arreter" genere depuis les champs du registre (dans_job, route_occupe, arret_refuse : motif propre a
// l'outil ; a defaut, celui de la synchro du fork).
function texteArret(o) {
  var t = "Interrupteur de la tuile, seulement si l'outil a été lancé depuis cette page. S'il a été lancé ailleurs " +
          "(terminal, tâche VS Code), la tuile affiche « lancé ailleurs » sans bouton : Ctrl+C dans son terminal ou " +
          "fermeture de sa tâche.";
  if (o.route_occupe)
    t += " " + (o.arret_refuse || "L'arrêt est refusé tant qu'une opération est en cours (l'outil le signale par " +
                o.route_occupe + "), pour ne pas laisser un dépôt à moitié modifié.");
  t += o.dans_job ? " Lancé d'ici, il s'arrête aussi quand l'annuaire se ferme."
                  : " Lancé d'ici, il continue de tourner quand l'annuaire (ou VS Code) se ferme : l'arrêter avec son interrupteur. " +
                    "Exception : si la tuile affiche « liée à l'annuaire », Windows a refusé de la détacher et elle s'arrêtera avec VS Code.";
  return t;
}

function construitAide() {
  var v = $("vue-aide");
  v.textContent = "";
  v.appendChild(h("div", {"class": "intro", texte:
    "Cette page montre les modules WLED et liste les outils PC du dépôt. Le bloc « Modules » lit outils_wled/modules.json et le " +
    "fusionne avec la détection du réseau (mDNS, puis /json/nodes), toutes les 30 secondes : pastille verte pour un module en " +
    "ligne, grise hors ligne, orange pour un module détecté qui n'est pas dans la liste. Son bouton « Ajouter à la liste » " +
    "affiche l'aperçu du diff de modules.json : rien n'est écrit avant le clic sur « Écrire ». « Hyperion actif » signale un " +
    "module qui reçoit un flux temps réel, « IP changée » un module dont l'adresse diffère de celle de la liste. Chaque tuile " +
    "montre l'état d'un outil (vert : en marche, gris : arrêté, orange : bloqué). « Ouvrir » affiche la page de l'outil, " +
    "l'interrupteur le lance ou l'arrête (s'il a été lancé d'ici), « console » montre ses 200 dernières lignes ; l'état est " +
    "relu toutes les 3 secondes tant que l'onglet est visible. Le faux module imite un contrôleur WLED pour essayer les outils " +
    "sans carte. Ports : annuaire 7810, configurateur 7811, contrôle 7812, build 7813, faux module 7819 (plage 7810-7819)."}));
  registre.outils.forEach(function (o) {
    var params = h("ul", {});
    o.parametres.forEach(function (p) {
      params.appendChild(h("li", {texte: p.libelle + " : option " + p.option + ", défaut " + (p.defaut === "" ? "(aucun)" : p.defaut)}));
    });
    v.appendChild(h("section", {"data-aide": o.id},
      h("h2", {texte: o.nom}),
      h("h3", {texte: "Intérêt"}), h("p", {texte: o.aide}),
      h("h3", {texte: "Lancer"}),
      h("p", {texte: "Interrupteur de la tuile" + (o.parametres.length ? " : une fenêtre propose les paramètres ci-dessous, préremplis avec le dernier lancement." :
        " : l'outil démarre avec ses valeurs par défaut.") +
        " Page par défaut : port " + o.port_defaut + "."}),
      h("h3", {texte: "Arrêter"}), h("p", {texte: texteArret(o)}),
      h("h3", {texte: "Paramètres"}), params,
      h("h3", {texte: "Journaux"}), h("p", {texte: o.journaux})));
  });
}

demarreModules();
charge();
</script>
</body>
</html>
"""

# Bloc « Modules » : code dans annuaire_page_modules.py (memes points d'accroche que les lieux de l'annuaire Tasmota).
from outils_wled.annuaire import annuaire_page_modules as _modules
PAGE = (PAGE.replace("/*MODULES_CSS*/", _modules.CSS, 1).replace("<!--MODULES_HTML-->", _modules.HTML, 1)
        .replace("/*MODULES_JS*/", _modules.JS, 1))
