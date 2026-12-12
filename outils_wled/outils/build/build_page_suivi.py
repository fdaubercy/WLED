"""Suivi d'un lancement dans la page de l'outil build : CSS, HTML et JS inseres dans build_page.PAGE a la place des marques
/*CSS_SUIVI*/, <!--VUE_SUIVI--> et /*JS_SUIVI*/.

Un bloc par env (etapes, barre, bilan Flash et RAM, echec, panneau « Sortie »). Les evenements viennent de GET /flux (SSE, formats :
docstring de build_serie.py) ; EventSource reprend seul avec Last-Event-ID, `n` ecarte les evenements deja vus. Le panneau « Sortie »
n'a qu'une source, GET /sortie?env=&octet= lu par increments (un evenement `ligne` ne fait que declencher la lecture) ; quand
`lancement` change, la lecture repart de l'octet 0. Par cable, le pourcentage d'envoi repart de 0 a chaque zone d'esptool : la
page compte les zones quand il redescend. Un refus de release (« release différente : ... ») propose de forcer, avec une
confirmation qui redemande le PIN (celui de la page a ete vide apres le premier usage). Les motifs d'echec et d'arret sont repris
tels quels : la page n'ecrit jamais de conclusion sur la release d'un module apres un arret.
Tout texte venu du serveur passe par textContent (fonction h de build_page).
"""

CSS = r"""
  #suivi h2{margin:0 0 6px}
  .bloc{padding:10px 0;border-top:1px solid var(--bord);display:flex;flex-direction:column;gap:6px}
  .bloc:first-child{border-top:0;padding-top:2px}
  .bloc .tete{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
  .bloc .nom{font:600 13px ui-monospace,Consolas,monospace;overflow-wrap:anywhere}
  .etapes{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:2px;font-size:13px}
  .etapes li{display:flex;gap:8px;overflow-wrap:anywhere}
  .etapes .g{flex:none;width:1.2em;text-align:center}
  .etapes .fait .g{color:var(--vert)}.etapes .cours .g,.etapes .alerte .g{color:var(--orange)}.etapes .echec .g{color:var(--rouge)}
  .etapes .alerte,.etapes .echec{font-weight:600}
  .rang{display:flex;flex-direction:column;gap:3px}
  .rang .libelle{display:flex;justify-content:space-between;gap:8px;font-size:12.5px;color:var(--doux)}
  .barre{height:8px;border-radius:4px;background:var(--piste);overflow:hidden}
  .barre span{display:block;height:100%;width:0;background:var(--vert);border-radius:4px}
  .barre.indet span{width:35%;animation:va 1.3s ease-in-out infinite alternate}
  @keyframes va{from{margin-left:0}to{margin-left:65%}}
  @media (prefers-reduced-motion:reduce){.barre.indet span{animation:none;width:100%;opacity:.45}}
  .boite-echec{background:var(--rouge-fond);border:1px solid var(--rouge);border-radius:6px;padding:8px 10px;display:flex;flex-direction:column;gap:6px;align-items:flex-start}
  .boite-echec strong{color:var(--rouge);overflow-wrap:anywhere}
  pre.extrait{margin:0;max-height:160px;overflow:auto;font:12px/1.4 ui-monospace,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;width:100%}
  details.sortie summary{cursor:pointer;font-size:12.5px;color:var(--bleu);width:max-content}
  .console{margin:4px 0 0;background:var(--console);color:var(--console-texte);font:12px/1.45 Consolas,ui-monospace,monospace;padding:8px 10px;
    border-radius:6px;max-height:300px;min-height:3em;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere}
  #recap .recap{margin-top:8px;padding:8px 10px;border-radius:6px;border:1px solid var(--bord);font-size:13px}
  #recap .ok{border-color:var(--vert)}#recap .alerte{border-color:var(--orange);background:var(--orange-fond)}
  #recap .erreur{border-color:var(--rouge);background:var(--rouge-fond);font-size:13px}
"""

HTML = r"""
    <section id="suivi" class="carte" aria-labelledby="t-suivi">
      <h2 id="t-suivi">Suivi</h2>
      <div id="blocs"></div>
      <div id="recap" role="status"></div>
      <div id="suivi-vide" class="vide">Aucun lancement depuis le démarrage de l'outil. Cochez un ou plusieurs environnements,
        choisissez les actions, puis « Lancer ».</div>
    </section>
"""

JS = r"""
// ---------- suivi : evenements du flux (build_serie.py) ----------
var L = null, dernierN = 0, fluxCoupe = false;
var ETATS = {attente: ["en attente", ""], encours: ["en cours", "encours"], succes: ["réussi", "ok"], echec: ["échec", "erreur"], arrete: ["arrêté", "alerte"],
              nonlance: ["non lancé", ""], interrompu: ["interrompu", "alerte"]};
var ETIQ = {echec: "échec", alerte: "avertissement", cours: "en cours", fait: "fait"}, GLYPHES = {echec: "✗", alerte: "⚠", cours: "●", fait: "✓"};
var AVERT = /^avertissement : /;

function octets(n) { return n >= 1048576 ? String(Math.round(n / 10485.76) / 100).replace(".", ",") + " Mo" : Math.round(n / 1024) + " Ko"; }
function duree(s) {
  if (s < 10) return s.toFixed(1).replace(".", ",") + " s";
  var t = Math.round(s), m = Math.floor(t / 60), r = t % 60, heures = Math.floor(m / 60);
  if (t < 60) return t + " s";
  return (heures ? heures + " h " : "") + (m % 60) + " min " + (r < 10 ? "0" : "") + r + " s";
}
function pastille(nom, m) {
  var pc = Math.round(m[0] * 100 / m[1]);
  return h("span", {"class": "puce" + (pc >= 90 ? " alerte" : ""), title: octets(m[0]) + " utilisés sur " + octets(m[1]),
                    texte: nom + " " + octets(m[0]) + " / " + octets(m[1]) + " · " + pc + " %"});
}

function creeBloc(ligne) {
  var b = {ligne: ligne, statut: "attente", phases: [], memoire: null, secondes: null, motif: "", extrait: [], forcable: false, forcer: null,
           zone: 0, dernier: null, octet: 0, lancement: null, lit: false, relire: false, attend: false, attendSortie: false};
  b.tete = h("div", {"class": "tete"});
  b.etapes = h("ul", {"class": "etapes"});
  b.rang = h("div", {"class": "rang", hidden: ""});
  b.echec = h("div", {"class": "boite-echec", role: "alert", hidden: ""});
  b.console = h("pre", {"class": "console", tabindex: "0", "aria-label": "Sortie de pio pour " + ligne.env});
  b.erreurSortie = h("div", {"class": "erreur", role: "status"});
  b.sortie = h("details", {"class": "sortie"}, h("summary", {texte: "Sortie"}), b.console, b.erreurSortie);
  b.sortie.ontoggle = function () { if (b.sortie.open) lisSortie(b); };
  b.el = h("div", {"class": "bloc"}, b.tete, b.etapes, b.rang, b.echec, b.sortie);
  dessine(b);
  return b;
}
function assureL() { if (!L) L = {blocs: {}, ordre: [], fin: null}; }
function bloc(env, ligne) {
  assureL();
  if (!L.blocs[env]) {
    L.blocs[env] = creeBloc(ligne || {env: env, methode: "", port: "", hote: ""});
    L.ordre.push(env);
    $("blocs").appendChild(L.blocs[env].el);
    $("suivi-vide").hidden = true;
  }
  return L.blocs[env];
}
function planifie(b) {
  if (b.attend) return;
  b.attend = true;
  setTimeout(function () { b.attend = false; dessine(b); }, 150);
}

function dessine(b) {
  var et = ETATS[b.statut], enc = b.statut === "encours", p = b.phases[b.phases.length - 1], l = b.ligne;
  b.tete.textContent = "";
  b.tete.appendChild(h("strong", {"class": "nom", texte: l.env}));
  b.tete.appendChild(h("span", {"class": "puce " + et[1], texte: et[0]}));
  if (l.methode) b.tete.appendChild(h("span", {"class": "discret", texte: l.methode === "cable" ? "par câble, " + l.port : "par le réseau, " + l.hote}));
  if (b.memoire) { b.tete.appendChild(pastille("Flash", b.memoire.flash)); b.tete.appendChild(pastille("RAM", b.memoire.ram)); }
  if (b.secondes !== null) b.tete.appendChild(h("span", {"class": "discret", texte: duree(b.secondes)}));
  b.etapes.textContent = "";
  b.phases.forEach(function (x, i) {
    var cl = x.echec ? "echec" : x.alerte ? "alerte" : i === b.phases.length - 1 && enc ? "cours" : "fait";
    var texte = x.nom + (x.zone ? " · zone " + x.zone : "") + (x.detail ? " : " + x.detail : "")
      + (cl === "cours" && x.pourcent !== null ? " · " + x.pourcent + " %" : "") + (x.alerte ? " (" + x.alerte + ")" : "");
    b.etapes.appendChild(h("li", {"class": cl}, h("span", {"class": "g", "aria-hidden": "true", texte: GLYPHES[cl]}),
                           h("span", {}, h("span", {"class": "sr", texte: ETIQ[cl] + " : "}), texte)));
  });
  b.rang.hidden = !enc;
  b.rang.textContent = "";
  if (enc) {
    var pc = p ? p.pourcent : null, barre = h("div", {"class": "barre" + (pc === null ? " indet" : ""), role: "progressbar",
                                                       "aria-label": "Progression de " + l.env}, h("span", {}));
    if (pc !== null) { barre.setAttribute("aria-valuenow", String(pc)); barre.setAttribute("aria-valuemin", "0"); barre.setAttribute("aria-valuemax", "100");
                       barre.firstChild.style.width = pc + "%"; }
    b.rang.appendChild(h("div", {"class": "libelle"}, h("span", {texte: p ? p.nom + (p.zone ? " · zone " + p.zone : "") : "démarrage"}),
                         h("span", {texte: pc === null ? "…" : pc + " %"})));
    b.rang.appendChild(barre);
  }
  b.echec.hidden = !b.motif;
  b.echec.textContent = "";
  b.forcer = null;
  if (b.motif) {
    b.echec.appendChild(h("strong", {texte: (b.arret || b.statut === "arrete" || b.statut === "interrompu" ? "" : "Échec : ") + b.motif}));      // motif d'un arret ou d'une interruption : tel quel
    if (b.extrait.length) b.echec.appendChild(h("pre", {"class": "extrait", texte: b.extrait.join("\n")}));
    if (b.forcable) {
      b.forcer = h("button", {"class": "btn o", type: "button", texte: "Forcer malgré la release…", onclick: function () { force(b); }});
      b.forcer.disabled = enCours || attente;
      b.echec.appendChild(b.forcer);
    }
  }
}

function etape(b, e) {
  var p = b.phases[b.phases.length - 1];
  if (!p || p.nom !== e.etape) {
    p = {nom: e.etape, pourcent: null, detail: "", alerte: "", zone: 0, echec: false};
    b.phases.push(p);
    b.dernier = null;
  }
  if (AVERT.test(e.detail || "")) { p.alerte = e.detail.replace(AVERT, ""); return; }
  p.detail = e.detail || "";
  p.pourcent = typeof e.pourcent === "number" ? e.pourcent : null;
  // par cable, esptool repart de 0 pour chaque zone ecrite : une baisse du pourcentage ouvre la zone suivante
  if (e.etape === "Téléversement" && b.ligne.methode === "cable" && p.pourcent !== null) {
    if (b.dernier === null) b.zone = 1; else if (e.pourcent < b.dernier) b.zone++;
    b.dernier = e.pourcent;
    p.zone = b.zone;
  }
}

function recap(e) {
  var parts = [["réussi", e.succes], ["échec", e.echecs], ["arrêté", e.arretes], ["non lancé", e.non_lances]].filter(function (x) { return x[1].length; })
    .map(function (x) { return pluriel(x[1].length, x[0]) + " (" + x[1].join(", ") + ")"; });
  $("recap").textContent = "";
  $("recap").appendChild(h("div", {"class": "recap " + (e.echecs.length ? "erreur" : e.resultat === "arrete" || e.arretes.length ? "alerte" : "ok"),
    texte: (e.resultat === "arrete" ? "Série arrêtée" : "Série terminée") + (parts.length ? " : " + parts.join(" · ") : "") + "."}));
}

// Outil redemarre en pleine serie (reprise : /execution donne un numero plus petit que le dernier vu) : rien ne finira les blocs ouverts.
function interrompt() {
  dernierN = 0;
  if (!L) return;
  L.ordre.forEach(function (env) {
    var b = L.blocs[env];
    if (b.statut === "encours") {
      b.statut = "interrompu";
      b.motif = "Interrompu : l'outil a redémarré pendant cet environnement. L'état du module n'est pas garanti (un téléversement a pu être coupé) : relancer si besoin.";
      if (b.phases.length) b.phases[b.phases.length - 1].echec = true;
    } else if (b.statut === "attente") b.statut = "nonlance";
    dessine(b);
  });
}

function traite(e) {
  if (typeof e.n !== "number") return;
  if (e.n === 1 && dernierN > 1) {            // outil redemarre : la numerotation repart de 1
    dernierN = 0; L = null; enCours = false;
    $("blocs").textContent = ""; $("recap").textContent = ""; $("suivi-vide").hidden = false;
  }
  if (e.n <= dernierN) return;                // deja vu (reprise du flux)
  dernierN = e.n;
  if (e.type === "debut" && !e.env) {
    L = null; $("blocs").textContent = ""; $("recap").textContent = ""; $("info").textContent = "";
    e.lignes.forEach(function (l) { bloc(l.env, l); });
    enCours = true;
  } else if (e.type === "fin") {
    assureL();
    enCours = false; L.fin = e; recap(e); $("info").textContent = "";
    if (!$("vue-sauvegarde").hidden) sCharge(S.env, true);     // l'envoi a pu prendre une sauvegarde d'avant flash
    e.non_lances.forEach(function (env) { if (L.blocs[env]) { L.blocs[env].statut = "nonlance"; planifie(L.blocs[env]); } });
  } else if (e.env) {
    var b = bloc(e.env);
    if (e.type === "debut") { b.statut = "encours"; b.ligne = {env: e.env, methode: e.methode, port: e.port, hote: e.hote}; b.sortie.open = true; }
    else if (e.type === "etape") etape(b, e);
    else if (e.type === "ligne") { planifieSortie(b); return; }
    else if (e.type === "echec") {
      b.motif = e.motif; b.extrait = e.extrait || []; b.arret = e.arret === true; b.forcable = /^release différente/.test(e.motif);
      if (b.phases.length) b.phases[b.phases.length - 1].echec = true;
    } else if (e.type === "memoire") b.memoire = e;
    else if (e.type === "fin_env") {
      b.statut = e.resultat; b.secondes = e.secondes;
      lisSortie(b);                                           // derniere lecture ; la sortie d'un env reussi se replie, celle d'un echec ou d'un arret reste ouverte
      if (e.resultat === "succes") b.sortie.open = false;
    }
    (e.type === "fin_env" ? dessine : planifie)(b);              // le bilan d'un env s'affiche sans attendre
  }
  if (e.type === "debut" || e.type === "fin" || e.type === "fin_env") { majBouton(); majEtat(); }
}

function ouvreFlux() {
  var src = new EventSource("/flux");           // reprise automatique avec Last-Event-ID apres une coupure
  src.onopen = function () { fluxCoupe = false; majEtat(); reprise(); };
  src.onmessage = function (m) { var e = null; try { e = JSON.parse(m.data); } catch (x) { return; } traite(e); };
  src.onerror = function () { fluxCoupe = true; majEtat(); };
}

// ---------- panneau « Sortie » : GET /sortie par increments ----------
function planifieSortie(b) {
  if (!b.sortie.open || b.attendSortie) return;
  b.attendSortie = true;
  setTimeout(function () { b.attendSortie = false; lisSortie(b); }, 300);
}
function ajouteSortie(b, texte) {
  var pre = b.console, bas = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 8;
  var lignes = texte.split("\n");
  if (lignes[lignes.length - 1] === "") lignes.pop();
  if (!lignes.length) return;
  // esptool met a jour sa barre par retours chariot : seule la derniere mise a jour de la ligne est gardee
  pre.appendChild(document.createTextNode(lignes.map(function (x) { return x.split("\r").filter(Boolean).pop() || ""; }).join("\n") + "\n"));
  while (pre.childNodes.length > 300) pre.removeChild(pre.firstChild);
  if (bas) pre.scrollTop = pre.scrollHeight;
}
async function lisSortie(b) {
  if (b.lit) { b.relire = true; return; }
  b.lit = true;
  try {
    do {
      b.relire = false;
      var r = await appel("/sortie?env=" + encodeURIComponent(b.ligne.env) + "&octet=" + b.octet);
      if (!r.ok || !r.donnees) { b.erreurSortie.textContent = "Sortie indisponible : " + msg(r); return; }
      b.erreurSortie.textContent = "";
      var d = r.donnees;
      if (b.lancement !== null && d.lancement !== b.lancement) {     // un autre lancement : ces octets ne sont plus les bons
        b.lancement = d.lancement; b.octet = 0; b.console.textContent = ""; b.relire = true;
        continue;
      }
      b.lancement = d.lancement;
      ajouteSortie(b, d.texte);
      b.octet = d.octet;
      if (d.reste) b.relire = true;
    } while (b.relire);
  } finally {
    b.lit = false;
  }
}

// ---------- refus de release : forcer ----------
async function force(b) {
  var l = b.ligne;
  var rep = await confirmeDialogue({titre: "Forcer malgré la release ?", ok: "Forcer l'envoi", ecarts: [],
    texte: l.env + " : " + b.motif + ". Forcer envoie le firmware sans la vérification de release du module (skipValidation). Un firmware qui "
      + "ne convient pas à la carte peut la rendre inutilisable jusqu'à un flash par câble. Le PIN saisi pour le lancement précédent a été effacé : "
      + "saisissez-le de nouveau si le module est verrouillé."});
  if (!rep.ok) return;
  var pins = {};
  if (rep.pin) pins[l.env] = rep.pin;
  await lance([{env: l.env, methode: "reseau", port: "", hote: l.hote}], ["upload"], pins, [l.env]);
}
"""
