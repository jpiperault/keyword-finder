"use strict";

const $ = (s, el = document) => el.querySelector(s);
const view = $("#view");
const MODES = { debut: t("Début de mot"), mot: t("Mot entier"), contient: t("N'importe où") };
const fmt = (n) => Number(n || 0).toLocaleString(LOCALE);
const pct = (a, b) => (b ? ((100 * a) / b).toLocaleString(LOCALE, { maximumFractionDigits: 1 }) + " %" : "–");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("on");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("on"), 2600);
}

// Espace (client) en cours : envoyé avec chaque appel. Les pages d'une analyse prennent son espace.
const SPACE = { id: null, list: [] };
try { SPACE.id = Number(localStorage.getItem("espace")) || null; } catch { /* stockage indisponible */ }
const spaceQS = () => (SPACE.id ? `espace=${SPACE.id}` : "");

async function api(path, opts = {}) {
  const headers = { "X-Requested-With": "kf", ...(opts.headers || {}) };
  if (SPACE.id) headers["X-Espace"] = String(SPACE.id);
  const res = await fetch(path, { ...opts, headers });
  let body = null;
  try { body = await res.json(); } catch { /* vide */ }
  if (res.status === 401 && !path.startsWith("/api/auth/")) showLogin();   // session expirée
  if (!res.ok) {
    const err = new Error((body && (typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail))) || res.statusText);
    err.status = res.status;
    err.body = body;
    throw err;
  }
  return body;
}
const jsonOpts = (method, data) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

function highlight(path, spans) {
  const chars = Array.from(path || "");
  let out = "", pos = 0;
  for (const [s, e] of spans || []) {
    out += esc(chars.slice(pos, s).join("")) + "<mark>" + esc(chars.slice(s, e).join("")) + "</mark>";
    pos = e;
  }
  return out + esc(chars.slice(pos).join(""));
}

// Catalogues reçus du serveur au démarrage : repérages (n° sécu, noms…) et classement (niveaux, catégories RGPD).
let DETECTORS = [];
let CLASSES = { levels: [], categories: [], weights: [] };
// Libellés enregistrés en français dans les résultats (repérages, « dossier : … », valeurs vides) : affichés dans la langue choisie.
function shown(s) {
  if (LANG === "fr" || typeof s !== "string") return s;
  const d = DETECTORS.find((x) => x.fr === s);
  if (d) return d.label;
  if (s.startsWith("dossier : ")) return t("dossier : ") + s.slice(10);
  return ["(sans groupe)", "(racine)", "(aucune)", "(sans propriétaire)", "Données personnelles", "inconnu"].includes(s) ? t(s) : s;
}
const LEVEL_TXT = { eleve: t("Élevée"), moyen: t("Moyenne"), faible: t("Faible") };
const catShort = (id) => (CLASSES.categories.find((c) => c.id === id) || {}).short || id;
const levelSel = (v, cls = "lvl") => `<select class="${cls} small" title="${t("Sensibilité")}"><option value="">—</option>${CLASSES.levels.map((l) => `<option value="${l.id}" ${l.id === v ? "selected" : ""}>${l.label}</option>`).join("")}</select>`;
const catSel = (v, cls = "cat") => `<select class="${cls} small" title="${t("Catégorie RGPD")}"><option value="">—</option>${CLASSES.categories.map((c) => `<option value="${c.id}" ${c.id === v ? "selected" : ""} title="${esc(c.label)}">${esc(c.short)}</option>`).join("")}</select>`;

// ------------------------------------------------------------------ routeur

let leaveGuard = null;
const routes = [
  [/^#?\/?$/, () => dashboardLatest(), "dash"],
  [/^#\/a\/(\d+)$/, (m) => dashboard(+m[1]), "dash"],
  [/^#\/analyser$/, () => uploadPage(), "analyser"],
  [/^#\/mots-cles$/, () => keywordsPage(), "mots-cles"],
  [/^#\/historique$/, () => historyPage(), "historique"],
  [/^#\/comparer(\?.*)?$/, () => comparePage(), "comparer"],
  [/^#\/config$/, () => configPage().then(lockForMembers), "config"],
  [/^#\/espaces$/, () => spacesPage(), "espaces"],
  [/^#\/aide$/, () => helpPage(), "aide"],
  [/^#\/equipe$/, () => teamPage(), "equipe"],
  [/^#\/compte$/, () => accountPage(), "compte"],
];
let lastHash = location.hash;
let navToken = 0;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function route() {
  navToken++;
  if (leaveGuard && !leaveGuard()) { history.replaceState(null, "", lastHash || "#/"); return; }
  leaveGuard = null;
  lastHash = location.hash;
  const h = location.hash || "#/";
  for (const [rx, fn, nav] of routes) {
    const m = h.match(rx);
    if (m) {
      document.querySelectorAll("nav a").forEach((a) => a.classList.toggle("on", a.dataset.nav === nav));
      try { await fn(m); } catch (e) { view.innerHTML = `<div class="notice bad">${esc(e.message)}</div>`; }
      window.scrollTo(0, 0);
      return;
    }
  }
  location.hash = "#/";
}
window.addEventListener("hashchange", route);
window.addEventListener("beforeunload", (e) => { if (leaveGuard && !leaveGuard(true)) { e.preventDefault(); e.returnValue = ""; } });

// ------------------------------------------------------------------ envoi d'un fichier

async function uploadPage() {
  const kw = await api("/api/keywords");
  const groups = {};
  for (const k of kw.pos) groups[k.group || ""] = (groups[k.group || ""] || 0) + 1;
  const dets = DETECTORS.filter((d) => kw.detectors.includes(d.id));
  view.innerHTML = `
    <h1>${t("Nouvelle analyse")}</h1>
    <p class="sub">${t(`Espace <b>{space}</b>. Le fichier est analysé avec les <a href="#/mots-cles">mots-clés de cet espace</a>. Formats acceptés : CSV séparé par <code>;</code>, <code>,</code> ou tabulation.`, { space: esc(spaceName()) })}</p>
    <div class="card" style="margin-bottom:16px">
      <h2>${t("Ce qui sera cherché")}</h2>
      ${Object.keys(groups).length ? `<p class="muted chart-sub">${t("Décochez un thème pour ne pas le chercher dans ce fichier. Le choix est gardé si vous relancez l'analyse.")}</p>
      <div class="checks groups">${Object.entries(groups).sort((x, y) => x[0].localeCompare(y[0], "fr")).map(([g, n]) => `
        <label class="check"><input type="checkbox" data-grp="${esc(g)}" checked> ${esc(g || t("(sans groupe)"))} <span class="muted">${n}</span></label>`).join("")}</div>`
        : `<p class="muted">${t(`Aucun mot-clé dans cet espace : ajoutez-en (ou un jeu prêt à l'emploi) dans <a href="#/mots-cles">Mots-clés</a>.`)}</p>`}
      <p class="muted" style="margin:12px 0 0">${t("Numéros et noms de personnes :")} ${dets.length ? dets.map((d) => `<span class="tag">${esc(d.label)}</span>`).join("") : t("aucun détecteur activé")} <a href="#/mots-cles">${t("modifier")}</a></p>
    </div>
    <div class="card">
      <div class="drop" id="drop"><strong>${t("Déposez votre fichier CSV ici")}</strong>${t("ou cliquez pour le choisir")}</div>
      <input type="file" id="file" accept=".csv,.txt,text/csv" hidden>
      <div id="status" style="margin-top:16px"></div>
    </div>`;
  const groupsOff = () => [...view.querySelectorAll("[data-grp]")].filter((c) => !c.checked).map((c) => c.dataset.grp);
  const drop = $("#drop"), input = $("#file");
  drop.onclick = () => input.click();
  drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove("over"); if (e.dataTransfer.files[0]) send(e.dataTransfer.files[0]); };
  input.onchange = () => input.files[0] && send(input.files[0]);

  async function send(file, column = "") {
    const status = $("#status");
    status.innerHTML = `<div class="notice">${t("Analyse de <b>{name}</b> en cours…", { name: esc(file.name) })}</div>`;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("column", column);
    fd.append("groups_off", JSON.stringify(groupsOff()));
    try {
      status.innerHTML = `<div class="notice">${t("Envoi de <b>{name}</b>…", { name: esc(file.name) })}</div>`;
      const r = await api("/api/analyses", { method: "POST", body: fd });
      location.hash = "#/a/" + r.id;
    } catch (e) {
      if (e.status === 409 && e.body && e.body.headers) {
        status.innerHTML = `
          <div class="notice warn">${esc(e.body.detail)}</div>
          <div class="row"><select id="col">${e.body.headers.map((h) => `<option>${esc(h)}</option>`).join("")}</select>
          <button class="primary" id="go">${t("Analyser avec cette colonne")}</button></div>`;
        $("#go").onclick = () => send(file, $("#col").value);
      } else {
        status.innerHTML = `<div class="notice bad">${esc(e.message)}</div>`;
      }
    }
  }
}

// ------------------------------------------------------------------ mots-clés

async function keywordsPage() {
  let saved = await api("/api/keywords");
  const packs = await api("/api/packs");
  let st = structuredClone(saved);
  const dirty = () => JSON.stringify(st) !== JSON.stringify(saved);
  leaveGuard = (silent) => !dirty() || (!silent && confirm(t("Les mots-clés ont été modifiés sans être enregistrés. Quitter quand même ?")));

  view.innerHTML = `
    <div class="row"><h1>${t("Mots-clés")} <span class="muted" style="font-weight:400;font-size:16px">· ${esc(spaceName())}</span></h1><div class="spacer"></div>
      <span id="dirty" class="muted"></span>
      <button id="cancel">${t("Annuler les modifications")}</button>
      <button class="primary" id="save">${t("Enregistrer")}</button></div>
    <p class="sub">${t("Une ligne est <b>détectée</b> si son chemin contient un mot positif, sauf s'il contient aussi un mot <b>négatif</b> (l'exclusion l'emporte). Majuscules ignorées.")}</p>
    <div class="card" style="margin-bottom:16px">
      <h2>${t("Tester un chemin")}</h2>
      <div class="row"><input type="text" id="t-path" placeholder="${t("ex. /Partage/RH/Bulletins de notes/2024.pdf")}" style="flex:1;min-width:280px"></div>
      <div id="t-res" style="margin-top:10px" class="muted">${t("Le test utilise les listes ci-dessous, même non enregistrées.")}</div>
    </div>
    <div class="card" style="margin-bottom:16px">
      <h2>${t("Jeux de mots-clés prêts à l'emploi")}</h2>
      <p class="muted chart-sub">${t("Ajoute les mots d'un thème avec leur groupe et leur couleur ; les mots déjà présents ne sont pas dupliqués. Avant chaque analyse, vous pouvez décocher les thèmes à ne pas chercher.")}</p>
      <div class="packs" id="packs"></div>
    </div>
    <div class="card" style="margin-bottom:16px">
      <div class="row"><h2 style="margin:0">${t("Classement et score de risque")}</h2><div class="spacer"></div>
        <button id="auto-cls" title="${t("D'après les jeux de mots-clés : rien n'est envoyé à l'extérieur")}">${t("Classer automatiquement les mots sans classement")}</button>
        <button id="ai-cls" ${canClaude() ? "" : "hidden"} title="${t("Envoie à Claude les seuls mots sans classement (et leur groupe), termes masqués compris")}">${t("Proposer avec Claude ✦")}</button></div>
      <p class="muted chart-sub">${t("Chaque ligne détectée prend la <b>sensibilité</b> la plus élevée des mots trouvés (sauf si son dossier a un niveau fixé), et toutes leurs <b>catégories RGPD</b>. Les changements s'appliquent aux analyses existantes sans les relancer.")}</p>
      <div class="grid g2">
        <div><h3>${t("Par groupe")}</h3><div id="cls-groups"></div></div>
        <div><h3>${t("Poids du score de risque")} <button class="link" id="w-reset">${t("valeurs par défaut")}</button></h3>
          <p class="muted" style="margin:4px 0 8px">${t("Points donnés à chaque critère ; le total est ramené sur 100.")}</p>
          <div id="weights"></div></div>
      </div>
    </div>
    <div class="grid g2">
      <div class="card" style="grid-column:1/-1"><div class="row"><h2 style="margin:0">${t("Mots-clés positifs")} <span class="muted" id="n-pos"></span></h2></div>
        <p class="muted" style="margin:6px 0 10px">${t("La couleur est celle de la ligne dans l'export Excel. Si plusieurs mots sont trouvés, le premier de la liste donne la couleur. Les deux dernières colonnes donnent la sensibilité et la catégorie RGPD du mot.")}</p>
        <div id="pos"></div></div>
      <div class="card"><div class="row"><h2 style="margin:0">${t("Mots-clés négatifs")} <span class="muted" id="n-neg"></span></h2></div>
        <p class="muted" style="margin:6px 0 10px">${t("Une ligne qui en contient un est ignorée, même si elle contient un mot positif.")}</p>
        <div id="neg"></div>
        <div class="row" style="margin-top:24px"><h2 style="margin:0">${t("Dossiers exclus")} <span class="muted" id="n-dir"></span></h2></div>
        <p class="muted" style="margin:6px 0 10px">${t("Tout ce qui est dans ces dossiers (et leurs sous-dossiers) est ignoré, même avec un mot-clé. Indiquez le chemin du dossier, par ex. <code>/Partage/Commun/Photos</code>. Astuce : le bouton « Exclure… » d'une ligne du tableau de bord le remplit pour vous.")}</p>
        <div id="dir"></div>
      </div>
      <div class="card">
        <h2>${t("Options")}</h2>
        <label class="row"><input type="checkbox" id="accents"> ${t("Ignorer les accents (« rhone » trouve aussi « Rhône »)")}</label>
        <label class="row" style="align-items:flex-start;margin-top:6px"><input type="checkbox" id="variants"> <span>${t("Reconnaître les variantes")}<br><span class="muted">${t("Pluriels (« salaire » trouve « salaires »), mots collés (« BulletinPaie », « paie2024 ») et abréviations courantes (« bull. », « CV », « NDF », « mdp »).")}</span></span></label>
        <h2 style="margin-top:24px">${t("Numéros et noms de personnes")}</h2>
        <p class="muted" style="margin:6px 0 10px">${t("En plus des mots-clés, repère les numéros et les noms de personnes écrits dans les noms de fichiers ou de dossiers. Les numéros sont vérifiés par leur clé de contrôle ; les noms s'appuient sur la liste officielle des prénoms (Insee). À droite : sensibilité et catégorie RGPD de chaque repérage.")}</p>
        <div id="dets"></div>
        <h2 style="margin-top:24px">${t("Importer / exporter")}</h2>
        <div class="row">
          <a class="btn" href="/api/keywords/export.csv?${spaceQS()}">${t("Exporter (CSV)")}</a>
          <button id="imp">${t("Importer…")}</button>
          <label class="row muted"><input type="checkbox" id="imp-add"> ${t("ajouter aux listes au lieu de les remplacer")}</label>
          <input type="file" id="imp-file" accept=".csv,.xlsm,.xlsx" hidden>
        </div>
        <p class="muted">${t("Import possible depuis un CSV exporté ici ou directement depuis le classeur <code>Macro mots clés.xlsm</code>.")}</p>
        <button class="danger" id="reset">${t("Revenir aux listes de la macro")}</button>
      </div>
    </div>`;

  const modeSel = (m) => `<select class="mode">${Object.entries(MODES).map(([k, l]) => `<option value="${k}" ${k === m ? "selected" : ""}>${l}</option>`).join("")}</select>`;
  function renderList(lst) {
    const items = st[lst];
    const isPos = lst === "pos", isDir = lst === "dir";
    const other = new Set(isDir ? [] : st[isPos ? "neg" : "pos"].map((k) => k.term.trim().toLowerCase()));
    $("#" + lst).innerHTML = `
      <table class="kwtable"><thead><tr><th>${isDir ? t("Dossier") : t("Mot")}</th>${isDir ? "" : `<th>${t("Recherche")}</th>`}${isPos ? `<th>${t("Groupe")}</th><th></th><th>${t("Sensib.")}</th><th>${t("Catégorie")}</th>` : ""}<th></th></tr></thead>
      <tbody>${items.map((k, i) => `
        <tr data-i="${i}" class="${other.has(k.term.trim().toLowerCase()) ? "conflict" : ""}" ${other.has(k.term.trim().toLowerCase()) ? `title="${t("Ce mot est aussi dans l'autre liste")}"` : ""}>
          <td><input type="text" class="term" value="${esc(k.term)}"></td>
          ${isDir ? "" : `<td>${modeSel(k.mode)}</td>`}
          ${isPos ? `<td><input type="text" class="group" value="${esc(k.group)}" list="groups" style="width:120px"></td>
                     <td><input type="color" class="color" value="${esc(k.color)}"></td>
                     <td>${levelSel(k.level || "")}</td><td>${catSel(k.cat || "")}</td>` : ""}
          <td style="white-space:nowrap"><button class="icon up" title="${t("Monter")}">↑</button><button class="icon down" title="${t("Descendre")}">↓</button><button class="icon del danger" title="${t("Supprimer")}">✕</button></td>
        </tr>`).join("")}</tbody></table>
      <datalist id="groups">${[...new Set(st.pos.map((k) => k.group).filter(Boolean))].map((g) => `<option value="${esc(g)}">`).join("")}</datalist>
      <div style="margin-top:12px">
        <textarea class="bulk" placeholder="${isDir ? t("Ajouter des dossiers : un chemin par ligne") : t("Ajouter des mots : un par ligne")}"></textarea>
        <div class="row" style="margin-top:6px"><button class="add">${t("Ajouter")}</button>
        ${[...other].some((t) => items.some((k) => k.term.trim().toLowerCase() === t)) ? `<span class="muted">${t("Les mots encadrés en orange sont dans les deux listes : la ligne sera exclue.")}</span>` : ""}</div>
      </div>`;
    $("#n-" + lst).textContent = `(${items.length})`;
    const root = $("#" + lst);
    root.querySelectorAll("tbody tr").forEach((tr) => {
      const i = +tr.dataset.i, k = items[i];
      tr.querySelector(".term").oninput = (e) => { k.term = e.target.value; changed(false); };
      tr.querySelector(".term").onchange = () => changed(true);
      if (!isDir) tr.querySelector(".mode").onchange = (e) => { k.mode = e.target.value; changed(false); };
      if (isPos) {
        tr.querySelector(".group").oninput = (e) => { k.group = e.target.value; changed(false); };
        tr.querySelector(".color").oninput = (e) => { k.color = e.target.value.toUpperCase(); changed(false); };
        tr.querySelector(".lvl").onchange = (e) => { k.level = e.target.value; changed(false); renderClasses(); };
        tr.querySelector(".cat").onchange = (e) => { k.cat = e.target.value; changed(false); renderClasses(); };
      }
      tr.querySelector(".up").onclick = () => { if (i > 0) { [items[i - 1], items[i]] = [items[i], items[i - 1]]; changed(true); } };
      tr.querySelector(".down").onclick = () => { if (i < items.length - 1) { [items[i + 1], items[i]] = [items[i], items[i + 1]]; changed(true); } };
      tr.querySelector(".del").onclick = () => { items.splice(i, 1); changed(true); };
    });
    root.querySelector(".add").onclick = () => {
      const lines = root.querySelector(".bulk").value.split("\n").map((s) => s.trim()).filter(Boolean);
      const existing = new Set(items.map((k) => k.term.trim().toLowerCase()));
      let n = 0;
      for (const t of lines) {
        if (existing.has(t.toLowerCase())) continue;
        existing.add(t.toLowerCase());
        items.push(isPos ? { term: t, mode: "debut", color: "#FFFF00", group: "", level: "", cat: "" } : { term: t, mode: "debut", color: "#DDDDDD", group: "" });
        n++;
      }
      changed(true);
      toast(n ? t("{n} élément(s) ajouté(s) — pensez à enregistrer", { n }) : t("Déjà dans la liste"));
    };
  }
  function renderPacks() {
    const have = new Set(st.pos.map((k) => k.term.trim().toLowerCase()));
    $("#packs").innerHTML = packs.map((p, i) => {
      const missing = p.keywords.filter((k) => !have.has(k.term.toLowerCase())).length;
      return `<div class="pack"><div class="row"><span class="sw" style="background:${esc(p.color)}"></span><b>${esc(p.label)}</b><span class="muted">${t("{n} mots", { n: p.keywords.length })}</span></div>
        <p class="muted">${esc(p.description)}</p>
        <div class="row"><button data-pack="${i}" ${missing ? "" : "disabled"}>${missing ? (missing > 1 ? t("Ajouter {n} mots", { n: missing }) : t("Ajouter {n} mot", { n: missing })) : t("Déjà ajouté")}</button>
        <button class="link" data-see="${i}">${t("Voir les mots")}</button></div></div>`;
    }).join("");
    $("#packs").querySelectorAll("[data-pack]").forEach((b) => (b.onclick = () => {
      const p = packs[+b.dataset.pack];
      const have2 = new Set(st.pos.map((k) => k.term.trim().toLowerCase()));
      const add = p.keywords.filter((k) => !have2.has(k.term.toLowerCase()));
      st.pos.push(...add.map((k) => ({ ...k })));
      changed(true);
      toast(t("{n} mot(s) « {label} » ajouté(s) — pensez à enregistrer", { n: add.length, label: p.label }));
    }));
    $("#packs").querySelectorAll("[data-see]").forEach((b) => (b.onclick = () => {
      const p = packs[+b.dataset.see];
      modal(`<h2>${esc(p.label)}</h2><p class="muted">${esc(p.description)}</p>
        <div class="chips">${p.keywords.map((k) => `<span class="chip">${esc(k.term)}${k.mode === "mot" ? ` <span class="muted">(${t("mot entier")})</span>` : ""}</span>`).join("")}</div>
        <div class="acts"><button data-close>${t("Fermer")}</button></div>`);
    }));
  }
  function renderDets() {
    $("#dets").innerHTML = DETECTORS.map((d) => { const dc = st.det_classes[d.id] || { level: d.level, cat: d.cat }; return `<div class="row det" style="margin:8px 0;align-items:flex-start">
      <label class="row" style="align-items:flex-start;flex:1 1 260px;flex-wrap:nowrap"><input type="checkbox" data-det="${d.id}" ${st.detectors.includes(d.id) ? "checked" : ""}>
      <span><b>${esc(d.label)}</b><br><span class="muted">${esc(d.description)}</span></span></label>
      <span class="row" data-dc="${d.id}" style="flex-wrap:nowrap;margin-left:24px">${levelSel(dc.level)}${catSel(dc.cat)}</span></div>`; }).join("");
    $("#dets").querySelectorAll("[data-det]").forEach((c) => (c.onchange = () => {
      st.detectors = DETECTORS.map((d) => d.id).filter((id) => (id === c.dataset.det ? c.checked : st.detectors.includes(id)));
      changed(false);
    }));
    $("#dets").querySelectorAll("[data-dc]").forEach((sp) => {
      const id = sp.dataset.dc;
      sp.querySelector(".lvl").onchange = (e) => { st.det_classes[id] = { ...st.det_classes[id], level: e.target.value }; changed(false); };
      sp.querySelector(".cat").onchange = (e) => { st.det_classes[id] = { ...st.det_classes[id], cat: e.target.value }; changed(false); };
    });
  }
  function renderClasses() {
    const groups = [...new Set(st.pos.map((k) => k.group || ""))];
    const one = (vals) => (new Set(vals).size === 1 ? vals[0] : "*");
    $("#cls-groups").innerHTML = groups.length ? `<table class="kwtable"><thead><tr><th>${t("Groupe")}</th><th>${t("Mots")}</th><th>${t("Sensibilité")}</th><th>${t("Catégorie")}</th></tr></thead><tbody>
      ${groups.map((g) => { const ks = st.pos.filter((k) => (k.group || "") === g); const lv = one(ks.map((k) => k.level || "")), ct = one(ks.map((k) => k.cat || ""));
        return `<tr data-g="${esc(g)}"><td>${g ? esc(g) : `<span class="muted">${t("(sans groupe)")}</span>`}</td><td>${ks.length}</td>
          <td>${lv === "*" ? levelSel("", "lvl").replace('<option value="">—</option>', `<option value="" selected>${t("mixte")}</option>`) : levelSel(lv)}</td>
          <td>${ct === "*" ? catSel("", "cat").replace('<option value="">—</option>', `<option value="" selected>${t("mixte")}</option>`) : catSel(ct)}</td></tr>`; }).join("")}</tbody></table>
      <p class="muted" style="margin-top:6px">${t("Changer une valeur ici l'applique à tous les mots du groupe.")}</p>` : `<p class="muted">${t("Aucun mot-clé positif.")}</p>`;
    $("#cls-groups").querySelectorAll("tr[data-g]").forEach((tr) => {
      const g = tr.dataset.g;
      tr.querySelector(".lvl").onchange = (e) => { st.pos.forEach((k) => { if ((k.group || "") === g) k.level = e.target.value; }); changed(true); };
      tr.querySelector(".cat").onchange = (e) => { st.pos.forEach((k) => { if ((k.group || "") === g) k.cat = e.target.value; }); changed(true); };
    });
    $("#weights").innerHTML = CLASSES.weights.map((w) => `<label class="row weight"><span style="flex:1">${esc(w.label)}</span>
      <input type="range" min="0" max="100" step="5" data-w="${w.id}" value="${st.weights[w.id] ?? w.default}"><b class="wv">${st.weights[w.id] ?? w.default}</b></label>`).join("");
    $("#weights").querySelectorAll("[data-w]").forEach((r) => (r.oninput = () => {
      st.weights = { ...st.weights, [r.dataset.w]: +r.value };
      r.nextElementSibling.textContent = r.value;
      changed(false);
    }));
  }
  function renderAll() {
    renderList("pos");
    renderList("neg");
    renderList("dir");
    renderDets();
    renderClasses();
    $("#accents").checked = st.ignore_accents;
    $("#variants").checked = st.variants;
    changed(false);
  }
  function changed(rerender) {
    if (rerender) { renderList("pos"); renderList("neg"); renderList("dir"); renderClasses(); }
    renderPacks();
    const d = dirty();
    $("#dirty").textContent = d ? t("Modifications non enregistrées") : "";
    $("#save").disabled = !d;
    $("#cancel").disabled = !d;
    runTest();
  }
  let tT;
  function runTest() {
    clearTimeout(tT);
    tT = setTimeout(async () => {
      const path = $("#t-path").value;
      if (!path.trim()) { $("#t-res").innerHTML = t("Le test utilise les listes ci-dessous, même non enregistrées."); return; }
      try {
        const r = await api("/api/keywords/test", jsonOpts("POST", { path, pos: st.pos.filter((k) => k.term.trim()), neg: st.neg.filter((k) => k.term.trim()),
          dir: st.dir.filter((k) => k.term.trim()), ignore_accents: st.ignore_accents, detectors: st.detectors, variants: st.variants }));
        if ($("#t-path").value !== path) return; // une frappe plus récente a pris le relais
        const label = { match: t("Détecté"), exclu: t("Exclu"), rien: t("Aucun mot-clé") }[r.status];
        $("#t-res").innerHTML = `<span class="pill ${r.status}">${label}</span>
          <span class="path" style="font-family:ui-monospace,monospace;margin-left:8px">${highlight(path, r.spans).replace(/<mark>/g, '<mark style="background:none;color:var(--hl);font-weight:700">')}</span>
          <div style="margin-top:6px">${r.keywords.map((k) => `<span class="tag">${esc(k)}</span>`).join("")}
          ${r.excluded_by.map((k) => `<span class="tag exclu">⊘ ${esc(k)}</span>`).join("")}</div>`;
      } catch (e) { $("#t-res").textContent = e.message; }
    }, 120);
  }
  $("#t-path").oninput = runTest;
  $("#accents").onchange = (e) => { st.ignore_accents = e.target.checked; changed(false); };
  $("#variants").onchange = (e) => { st.variants = e.target.checked; changed(false); };
  $("#w-reset").onclick = () => { st.weights = Object.fromEntries(CLASSES.weights.map((w) => [w.id, w.default])); renderClasses(); changed(false); };
  $("#ai-cls").onclick = async () => {
    const todo = st.pos.filter((k) => k.term.trim() && !k.level && !k.cat);
    if (!todo.length) { toast(t("Tous les mots ont déjà un classement")); return; }
    if (!confirm(t("Envoyer à Claude les {n} mot(s) sans classement (le mot et son groupe seulement) ?", { n: todo.length }))) return;
    const b = $("#ai-cls");
    b.disabled = true; b.innerHTML = `<span class="spinner"></span> ${t("Claude classe…")}`;
    try {
      const r = await api("/api/keywords/classify-ai", jsonOpts("POST", { pos: todo }));
      const by = Object.fromEntries(r.items.map((x) => [x.term.trim().toLowerCase(), x]));
      let n = 0;
      st.pos.forEach((k) => { const x = by[k.term.trim().toLowerCase()]; if (x && !k.level && !k.cat) { k.level = x.level; k.cat = x.cat; n++; } });
      changed(true);
      toast(t("{n} mot(s) classé(s) par Claude ({cost}) — vérifiez puis enregistrez", { n, cost: money(r.cost) }));
    } catch (e) { toast(e.message); }
    b.disabled = false; b.textContent = t("Proposer avec Claude ✦");
  };
  $("#auto-cls").onclick = async () => {
    try {
      const r = await api("/api/keywords/suggest-classes", jsonOpts("POST", { pos: st.pos }));
      let n = 0;
      r.pos.forEach((k, i) => { if (k.suggested && st.pos[i] && !st.pos[i].level && !st.pos[i].cat) { st.pos[i].level = k.level; st.pos[i].cat = k.cat; n++; } });
      changed(true);
      toast(n ? t("{n} mot(s) classé(s) d'après les jeux de mots-clés — vérifiez puis enregistrez", { n }) : t("Aucun mot à classer automatiquement : choisissez les niveaux à la main"));
    } catch (e) { toast(e.message); }
  };
  $("#cancel").onclick = () => { st = structuredClone(saved); renderAll(); };
  $("#save").onclick = async () => {
    try {
      saved = await api("/api/keywords", jsonOpts("PUT", { ...st, pos: st.pos.filter((k) => k.term.trim()), neg: st.neg.filter((k) => k.term.trim()), dir: st.dir.filter((k) => k.term.trim()) }));
      st = structuredClone(saved);
      renderAll();
      toast(t("Mots-clés enregistrés"));
    } catch (e) { toast(e.message); }
  };
  $("#imp").onclick = () => $("#imp-file").click();
  $("#imp-file").onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    if (dirty() && !confirm(t("Les modifications non enregistrées seront perdues. Continuer ?"))) return;
    const fd = new FormData();
    fd.append("file", f);
    fd.append("replace", $("#imp-add").checked ? "false" : "true");
    try {
      saved = await api("/api/keywords/import", { method: "POST", body: fd });
      st = structuredClone(saved);
      renderAll();
      toast(t("Import terminé : {pos} positifs, {neg} négatifs", { pos: saved.pos.length, neg: saved.neg.length }));
    } catch (err) { toast(err.message); }
    e.target.value = "";
  };
  $("#reset").onclick = async () => {
    if (!confirm(t("Remplacer les listes actuelles par celles du classeur de la macro ?"))) return;
    saved = await api("/api/keywords/reset", { method: "POST" });
    st = structuredClone(saved);
    renderAll();
    toast(t("Listes de la macro restaurées"));
  };
  renderAll();
}

// ------------------------------------------------------------------ historique

async function historyPage() {
  const list = await api("/api/analyses");
  view.innerHTML = `
    <div class="row"><h1>${t("Historique")} <span class="muted" style="font-weight:400;font-size:16px">· ${esc(spaceName())}</span></h1><div class="spacer"></div>${list.filter((a) => a.status === "done").length >= 2 ? `<a class="btn" href="#/comparer">${t("Comparer deux analyses")}</a>` : ""}<a class="btn primary" href="#/analyser">${t("Nouvelle analyse")}</a></div>
    <p class="sub">${t("Les fichiers envoyés sont conservés pour pouvoir relancer l'analyse ou exporter en Excel.")}</p>
    <div class="card">${list.length ? `
      <table><thead><tr><th>${t("Fichier")}</th><th>${t("Date")}</th><th>${t("Lignes")}</th><th>${t("Détectées")}</th><th>${t("Exclues")}</th><th></th></tr></thead>
      <tbody>${list.map((a) => `<tr>
        <td><a href="#/a/${a.id}">${esc(a.filename)}</a></td><td>${esc(a.created)}</td>
        ${a.status === "running" ? `<td colspan="3" class="muted">${t("Analyse en cours… {p} %", { p: Math.round(100 * a.progress) })}</td>`
          : a.status === "error" ? `<td colspan="3" class="muted">${t("Échec : {error}", { error: esc(a.error) })}</td>`
          : `<td>${fmt(a.total)}</td><td>${fmt(a.matched)} <span class="muted">(${pct(a.matched, a.total)})</span></td><td>${fmt(a.excluded)}</td>`}
        <td><button class="danger icon" data-del="${a.id}" title="${t("Supprimer")}">${t("Supprimer")}</button></td></tr>`).join("")}</tbody></table>`
      : `<p class="empty">${t("Aucune analyse.")}</p>`}</div>`;
  view.querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => {
    if (!confirm(t("Supprimer cette analyse et le fichier envoyé ?"))) return;
    await api(`/api/analyses/${b.dataset.del}`, { method: "DELETE" });
    toast(t("Analyse supprimée"));
    historyPage();
  }));
}

// ------------------------------------------------------------------ aide

function helpPage() {
  view.innerHTML = `<div class="card help">
    <h1>${t(`Aide`)}</h1>
    <p>${t(`Cet outil remplace la macro Excel <code>HighlightKeywords</code> : il repère, dans un export CSV, les lignes dont le chemin de fichier contient un mot-clé sensible.`)}</p>
    <h2>${t(`1. Lancer une analyse`)}</h2>
    <ol><li>${t(`Ouvrez <a href="#/analyser">Nouvelle analyse</a> et déposez le fichier CSV.`)}</li>
      <li>${t(`La colonne <code>Path (resource)</code> est trouvée toute seule. Si elle n'existe pas, l'outil vous demande quelle colonne contient les chemins.`)}</li>
      <li>${t(`L'analyse tourne en fond avec une barre de progression. Vous pouvez aller sur une autre page pendant ce temps : le tableau de bord s'affiche dès qu'elle est terminée.`)}</li></ol>
    <h2>${t(`2. Lire le tableau de bord`)}</h2>
    <ul><li>${t(`<b>Détectées</b> : lignes qui contiennent au moins un mot positif et aucun mot négatif.`)}</li>
      <li>${t(`<b>Exclues</b> : lignes écartées parce qu'elles contiennent un mot négatif (par exemple un prénom comme « christine »).`)}</li>
      <li>${t(`Cliquez sur une barre (mot-clé, groupe, dossier, type de fichier, sensibilité, propriétaire) pour filtrer la liste des lignes en bas de page. Survolez une barre pour voir sa valeur, et le lien <b>Tableau</b> de chaque graphique affiche les mêmes chiffres en clair.`)}</li>
      <li>${t(`<b>Mots-clés jamais trouvés</b> : utile pour faire le ménage dans les listes.`)}</li></ul>
    <h2>${t(`3. Exporter`)}</h2>
    <ul><li>${t(`<b>Excel coloré</b> : préparé automatiquement juste après l'analyse (le bouton indique « Excel en préparation… » en attendant). C'est le fichier complet, avec les lignes détectées colorées comme le faisait la macro, plus les colonnes Statut, Mots-clés trouvés, Exclu par, Sensibilité et Risque.`)}</li>
      <li>${t(`<b>Exporter ces lignes (CSV)</b> : seulement les lignes affichées avec les filtres en cours.`)}</li></ul>
    <h2>${t(`4. Définir les mots-clés`)}</h2>
    <p>${t(`Page <a href="#/mots-cles">Mots-clés</a>. Les modifications ne comptent qu'après <b>Enregistrer</b>. Les analyses déjà faites ne changent pas : ouvrez-les et cliquez sur <b>Relancer avec les mots-clés actuels</b>.`)}</p>
    <p>${t(`Trois façons de chercher un mot :`)}</p>
    <ul><li>${t(`<b>Début de mot</b> (conseillé) : le mot doit commencer un nom de dossier ou un mot. « paie » trouve <code>/Paie 2024/</code> et <code>paiement.xlsx</code>, mais pas <code>copaie</code>. C'est l'équivalent de l'espace devant le mot dans la macro.`)}</li>
      <li>${t(`<b>Mot entier</b> : « PV » trouve <code>/PV/</code> ou <code>PV CA.pdf</code>, mais pas <code>PVC</code>.`)}</li>
      <li>${t(`<b>N'importe où</b> : « RH » trouve aussi <code>Marhaba</code> (au milieu d’un mot). À réserver aux mots longs.`)}</li></ul>
    <p>${t(`Les séparateurs <code>/ \\ _ - .</code> comptent comme des espaces : « mot de passe » trouve aussi <code>mot_de_passe.txt</code>. Les majuscules sont toujours ignorées, et les accents aussi si l'option est cochée.`)}</p>
    <p>${t(`Le <b>groupe</b> sert à regrouper les mots dans le tableau de bord (Finance, RH…). La <b>couleur</b> est celle de la ligne dans l'export Excel. Quand plusieurs mots sont trouvés, c'est le premier de la liste qui donne la couleur : utilisez ↑ ↓ pour changer l'ordre.`)}</p>
    <p>${t(`Le cadre <b>Tester un chemin</b> montre tout de suite si un chemin serait détecté, avant même d'enregistrer.`)}</p>
    <h2>${t(`5. Exclure un dossier entier`)}</h2>
    <p>${t(`Dans le tableau des lignes, le bouton <b>Exclure…</b> propose les dossiers du chemin : choisissez le niveau, et tout ce qu'il contient sera ignoré (même avec un mot-clé). La liste se gère aussi en bas de la page <a href="#/mots-cles">Mots-clés</a>. Relancez l'analyse pour l'appliquer.`)}</p>
    <h2>${t(`6. Risque, propriétaires, accès`)}</h2>
    <p>${t(`Si l'export contient des colonnes propriétaire, nombre de personnes ayant accès ou date de modification (par ex. <code>Owner</code>, <code>Users with access</code>, <code>Last modified</code>), elles sont reconnues toutes seules ; sinon choisissez-les dans la carte <b>Colonnes utilisées</b>.`)}</p>
    <p>${t(`Le <b>score de risque</b> (0 à 100) combine la sensibilité du dossier (élevée 100, moyenne 60, faible 30, non évaluée 50) et le nombre de personnes ayant accès : <code>score = sensibilité × (0,4 + 0,6 × accès)</code>, où l'accès va de 0 à 1 sur une échelle logarithmique (1 = le fichier le plus ouvert de l'analyse). Triez les lignes par risque pour commencer par le plus urgent.`)}</p>
    <h2>${t(`7. Suivi des lignes`)}</h2>
    <p>${t(`Chaque ligne peut être marquée <b>À traiter</b>, <b>Vu</b> ou <b>Faux positif</b>, avec une note (📝). Le suivi est gardé <b>par chemin</b> : il se retrouve dans les analyses suivantes du même partage. Les boutons au-dessus du tableau marquent d'un coup toutes les lignes du filtre en cours. Les faux positifs marqués sont transmis à Claude quand vous lui demandez de « Repérer les faux positifs ».`)}</p>
    <h2>${t(`8. Comparer deux analyses`)}</h2>
    <p>${t(`Page <a href="#/comparer">Comparer</a> : choisissez l'analyse « avant » et « après » (par exemple deux exports à un mois d'écart). Vous voyez les lignes sensibles nouvelles, celles qui ont disparu (ou ne sont plus détectées), et l'évolution par mot-clé et par sensibilité.`)}</p>
    <h2>${t(`9. Assistant Claude`)}</h2>
    <p>${t(`Ajoutez votre clé API dans <a href="#/config">Configuration</a>. Quatre actions sont alors disponibles en bas du tableau de bord :`)}</p>
    <ul><li>${t(`<b>Suggérer des mots-clés</b> : Claude lit les noms de dossiers et de fichiers <i>non détectés</i> et propose des mots manquants. Pour chaque suggestion, l'appli calcule sur votre fichier combien de lignes elle ajouterait, avec de vrais exemples. Cochez, ajustez, puis « Ajouter ».`)}</li>
      <li>${t(`<b>Repérer les faux positifs</b> : Claude relit jusqu'à 12 chemins par mot-clé et vos lignes marquées « faux positif », donne un verdict par mot et propose des corrections (mot négatif, changement de mode, retrait). L'appli calcule combien de lignes chaque correction retirerait.`)}</li>
      <li>${t(`<b>Évaluer la sensibilité</b> : Claude classe chaque dossier concerné (élevée, moyenne, faible). Le score de risque, les graphiques et l'export Excel en tiennent compte ; vous pouvez corriger un niveau à la main (« Voir et corriger les dossiers évalués »).`)}</li>
      <li>${t(`<b>Rédiger la synthèse</b> : une synthèse pour un responsable, à partir des chiffres seulement (et des 10 dossiers les plus touchés si vous cochez la case). Copiable et téléchargeable.`)}</li></ul>
    <p>${t(`Avant chaque envoi, une fenêtre montre <b>exactement ce qui part</b> chez Anthropic et le coût estimé. Les autres colonnes (propriétaires, droits, dates) ne sont jamais envoyées. Rien n'est appliqué sans votre accord. La page Configuration fixe le modèle, une limite de dépense par jour et le journal des appels avec leur coût.`)}</p>
    <p>${t(`L'administrateur active Claude compte par compte, dans la page Équipe. Sans cet accès, l'assistant, ses boutons et son journal n'apparaissent pas.`)}</p>
    <h2>${t(`10. Espaces (un par client)`)}</h2>
    <p>${t(`Le menu <b>Espace</b>, en haut à droite, choisit le client sur lequel vous travaillez. Chaque espace a ses propres mots-clés, analyses, suivi des lignes, durée « fichier ancien » et contexte pour Claude. « Gérer les espaces… » permet d'en créer un (en partant des listes de la macro, d'une copie d'un autre espace ou de rien, avec des jeux prêts à l'emploi), de le renommer ou de le supprimer. Vos données d'avant la version 1.3 sont dans l'espace « Mon espace ».`)}</p>
    <h2>${t(`11. Jeux de mots-clés et numéros personnels`)}</h2>
    <p>${t(`En haut de la page <a href="#/mots-cles">Mots-clés</a>, sept jeux prêts à l'emploi (RH, santé, finance, juridique, mots de passe, pièces d'identité, direction) s'ajoutent en un clic, avec leur groupe et leur couleur. Au moment de lancer une analyse, décochez les thèmes à ne pas chercher dans ce fichier.`)}</p>
    <p>${t(`La même page active la recherche de <b>numéros et noms de personnes</b> dans les noms : n° de sécurité sociale, IBAN, carte bancaire, SIREN/SIRET (vérifiés par leur clé de contrôle), passeport, date de naissance, plaque, adresse e-mail, téléphone, et <b>nom de personne</b> (un prénom de la liste officielle de l'Insee suivi d'un nom : « Jean DUPONT », « DUPONT Jean », « Jean Dupont », ou « Mme Durand »). Ils apparaissent comme des mots-clés (« N° IBAN »…) dans le groupe « Données personnelles », et un indicateur du tableau de bord les compte.`)}</p>
    <h2>${t(`12. Fichiers anciens`)}</h2>
    <p>${t(`Avec une colonne de date, la carte <b>Fichiers anciens</b> compte les fichiers sensibles non modifiés depuis plus de N ans (5 par défaut, réglable sur la carte, pour tout l'espace). Le RGPD limite la durée de conservation des données personnelles : ce sont des candidats à l'archivage ou à la suppression.`)}</p>
    <h2>${t(`13. Livrables`)}</h2>
    <ul><li>${t(`<b>Rapport client…</b> : un document Word (modifiable) ou PDF avec les chiffres clés, un plan d'action déduit des résultats, les graphiques, les fichiers les plus à risque et la méthode. La synthèse de Claude y est ajoutée si vous l'avez rédigée. Le document est fabriqué sur le serveur, rien n'est envoyé à Claude.`)}</li>
      <li>${t(`<b>Un fichier par propriétaire…</b> : un zip avec, pour chaque propriétaire, un Excel (ou CSV) de ses lignes classées par risque, un sommaire et un message type à lui envoyer. Les lignes marquées « faux positif » sont écartées par défaut.`)}</li></ul>
    <h2>${t(`14. Poser une question en français`)}</h2>
    <p>${t(`Au-dessus du tableau des lignes, écrivez par exemple « les fichiers RH de plus de 5 ans ouverts à plus de 50 personnes ». Claude traduit la question en filtres (thème, ancienneté, accès, propriétaire, tri…) qui s'appliquent tout de suite. Seuls la question, vos mots-clés et le nom des colonnes sont envoyés ; un nom de propriétaire cité est retrouvé sur le serveur, pas chez Anthropic.`)}</p>
    <h2>${t(`15. Variantes des mots-clés`)}</h2>
    <p>${t(`Option <b>Reconnaître les variantes</b> de la page Mots-clés (activée pour les nouveaux espaces) : les pluriels (« salaire » en mot entier trouve « salaires »), les mots collés (« BulletinPaie », « paie2024 », « bulletinpaie » si « bulletin » est aussi un mot-clé) et les abréviations courantes (« bulletin » trouve « bull. », « curriculum vitae » trouve « CV », « note de frais » trouve « NDF »…). Relancez l'analyse pour l'appliquer.`)}</p>
    <h2>${t(`16. Classement : sensibilité, catégories RGPD, score`)}</h2>
    <p>${t(`Dans <a href="#/mots-cles">Mots-clés</a>, chaque mot positif et chaque repérage a une <b>sensibilité</b> (faible, moyenne, élevée) et une <b>catégorie RGPD</b> (courantes, financières, identité, sensibles art. 9, judiciaires art. 10, codes d'accès). Une ligne prend la sensibilité la plus élevée des mots trouvés, sauf si son dossier a un niveau fixé (par Claude ou à la main), et toutes leurs catégories. Le bouton <b>Classer automatiquement</b> propose un classement d'après les jeux de mots-clés ; le tableau « Par groupe » règle tout un groupe d'un coup.`)}</p>
    <p>${t(`Le <b>score de risque</b> additionne des points : sensibilité, nombre de personnes ayant accès, numéro ou nom de personne, données sensibles, fichier ancien. Les poids se règlent sur la même page. Survolez un score dans le tableau des lignes pour voir son détail. Ces réglages s'appliquent aux analyses existantes sans les relancer.`)}</p>
    <h2>${t(`17. Propositions pour améliorer la détection`)}</h2>
    <p>${t(`Carte <b>Améliorer la détection</b> du tableau de bord, calculée sur le serveur (rien n'est envoyé à Claude) :`)}</p>
    <ul><li>${t(`<b>Mots à ajouter</b> : mots fréquents dans les fichiers non détectés rangés dans les mêmes dossiers que des fichiers détectés, et rares ailleurs. Un clic les ajoute, avec le groupe proposé.`)}</li>
      <li>${t(`<b>Exclusions proposées</b> : après avoir marqué des lignes « Faux positif », les mots (« modele », « vierge »…) et les dossiers qu'elles ont en commun, avec le nombre d'autres lignes qui seraient aussi exclues.`)}</li></ul>
    <h2>${t(`18. Termes à ne jamais envoyer à Claude`)}</h2>
    <p>${t(`Dans <a href="#/config">Configuration</a> (pour tous les espaces) et dans chaque espace (page <a href="#/espaces">Espaces</a>), listez les termes confidentiels : nom de l'organisation, d'un client, d'une personne, d'un projet… Avant chaque envoi, ils sont remplacés par des repères [[T1]], [[T2]]… partout (chemins, dossiers, mots-clés, contexte, question) ; les réponses de Claude sont remises en clair sur le serveur. Une option masque aussi les noms de personnes et les numéros repérés. L'aperçu affiché avant chaque envoi montre le texte déjà masqué.`)}</p>
    <h2>${t(`19. Claude : classer et trier`)}</h2>
    <ul><li>${t(`<b>Proposer avec Claude</b> (page Mots-clés, carte « Classement ») : sensibilité et catégorie RGPD pour les mots qui n'en ont pas. Vérifiez puis enregistrez.`)}</li>
      <li>${t(`<b>Trier avec Claude</b> (fenêtre « Mots à ajouter ») : Claude garde les vrais termes sensibles, grise les codes et noms de projets, propose un groupe.`)}</li>
      <li>${t(`<b>Classer les lignes ambiguës</b> (assistant du tableau de bord) : pour les lignes sans sensibilité ou repérées seulement par un nom de personne. Vous cochez celles à valider ; leur classement vaut ensuite pour tout l'espace, même après une relance.`)}</li>
      <li>${t(`<b>Mode économique</b> (sensibilité des dossiers, lignes ambiguës) : moitié prix, réponse en quelques minutes ; vous pouvez fermer la page.`)}</li></ul>
    <h2>${t(`Différences avec la macro`)}</h2>
    <ul><li>${t(`Tous les mots-clés trouvés sont listés, pas seulement le premier, et toutes leurs occurrences sont surlignées.`)}</li>
      <li>${t(`Les lignes sont lues jusqu'à la fin du fichier, même si la colonne A est vide.`)}</li>
      <li>${t(`Plus de nom de classeur imposé ni de plantage si la colonne Path manque ou si une liste est vide.`)}</li></ul>
  </div>`;
}

window.addEventListener("DOMContentLoaded", async () => {
  translateStatic();
  if (!(await loadUser())) return;   // pas connecté : écran de connexion (account.js)
  try {
    [DETECTORS, CLASSES] = await Promise.all([api("/api/detectors"), api("/api/classes"), loadSpaces()]);
  } catch (e) { toast(e.message); }
  route();
});
