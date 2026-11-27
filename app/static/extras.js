"use strict";
// Espaces par client, rapport client, export par propriétaire.

// --------------------------------------------------------------- sélecteur d'espace (en-tête)
async function loadSpaces() {
  SPACE.list = await api("/api/spaces");
  if (!SPACE.list.some((s) => s.id === SPACE.id)) setSpace(SPACE.list[0] ? SPACE.list[0].id : null, false);
  paintSpaceSelect();
}
function spaceName(id = SPACE.id) { return (SPACE.list.find((s) => s.id === id) || {}).name || ""; }
function setSpace(id, repaint = true) {
  SPACE.id = id;
  try { localStorage.setItem("espace", String(id)); } catch { /* stockage indisponible */ }
  if (repaint) paintSpaceSelect();
}
function paintSpaceSelect() {
  const sel = $("#space-sel");
  if (!sel) return;
  sel.innerHTML = SPACE.list.map((s) => `<option value="${s.id}" ${s.id === SPACE.id ? "selected" : ""}>${esc(s.name)}</option>`).join("")
    + `<option value="manage">${t("Gérer les espaces…")}</option>`;
}
document.addEventListener("change", (e) => {
  if (e.target.id !== "space-sel") return;
  if (e.target.value === "manage") { paintSpaceSelect(); location.hash = "#/espaces"; return; }
  setSpace(Number(e.target.value));
  toast(t("Espace « {name} »", { name: spaceName() }));
  if (location.hash === "#/" || location.hash === "") route(); else location.hash = "#/";
});

// --------------------------------------------------------------- page Espaces
async function spacesPage() {
  await loadSpaces();
  const packs = await api("/api/packs");
  view.innerHTML = `
    <div class="row"><h1>${t("Espaces")}</h1><div class="spacer"></div><button class="primary" id="new">${t("Nouvel espace")}</button></div>
    <p class="sub">${t("Un espace par client : ses mots-clés, ses analyses, son suivi des lignes et son contexte pour Claude restent séparés des autres. L'espace en cours se choisit en haut à droite.")}</p>
    <div class="grid g2">${SPACE.list.map((s) => `
      <div class="card space ${s.id === SPACE.id ? "current" : ""}">
        <div class="row"><h2 style="margin:0">${esc(s.name)}</h2>${s.id === SPACE.id ? `<span class="tag">${t("en cours")}</span>` : ""}<div class="spacer"></div>
          ${s.id === SPACE.id ? "" : `<button data-use="${s.id}">${t("Ouvrir")}</button>`}</div>
        <p class="muted" style="margin:6px 0 12px">${t("{n} analyse(s)", { n: fmt(s.n_analyses) })}${s.last_analysis ? " · " + t("dernière le {date}", { date: esc(s.last_analysis) }) : ""} · ${t("{n} mots-clés positifs", { n: fmt(s.n_keywords) })}</p>
        <label class="f">${t("Nom")}</label><input type="text" data-f="name" value="${esc(s.name)}" style="width:100%">
        <div ${canClaude() ? "" : "hidden"}>
        <label class="f">${t("Contexte pour Claude (facultatif)")}</label>
        <textarea data-f="context" placeholder="${t("ex. Hôpital de 1 200 agents ; « DPI » = dossier patient informatisé.")}">${esc(s.context)}</textarea>
        <label class="f">${t("Termes à ne jamais envoyer à Claude, propres à ce client (un par ligne)")}</label>
        <textarea data-f="mask_terms" placeholder="${t("ex. nom du client, de ses sites, de ses dirigeants")}">${esc((s.mask_terms || []).join("\n"))}</textarea>
        <p class="muted" style="font-size:12px;margin:2px 0 0">${t("En plus de la liste commune de Configuration.")}</p>
        </div>
        <label class="f">${t("Un fichier est « ancien » au-delà de")}</label>
        <div class="row"><input type="number" data-f="retention_years" min="1" max="50" value="${s.retention_years}" style="width:80px"> ${t("ans")}</div>
        <div class="row" style="margin-top:14px"><button data-save="${s.id}">${t("Enregistrer")}</button><div class="spacer"></div>
          ${SPACE.list.length > 1 ? `<button class="danger" data-del="${s.id}">${t("Supprimer…")}</button>` : ""}</div>
      </div>`).join("")}</div>`;
  view.querySelectorAll("[data-use]").forEach((b) => (b.onclick = () => { setSpace(Number(b.dataset.use)); location.hash = "#/"; }));
  view.querySelectorAll("[data-save]").forEach((b) => (b.onclick = async () => {
    const card = b.closest(".card"), v = (f) => card.querySelector(`[data-f=${f}]`).value;
    try {
      await api(`/api/spaces/${b.dataset.save}`, jsonOpts("PUT", { name: v("name"), context: v("context"), retention_years: Number(v("retention_years")),
        mask_terms: v("mask_terms").split("\n").map((t) => t.trim()).filter(Boolean) }));
      toast(t("Espace enregistré"));
      spacesPage();
    } catch (e) { toast(e.message); }
  }));
  view.querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => {
    const s = SPACE.list.find((x) => x.id === Number(b.dataset.del));
    const typed = prompt(`${t("Supprimer l'espace « {name} », ses {n} analyse(s), ses fichiers envoyés, ses mots-clés et son suivi ? C'est définitif.", { name: s.name, n: s.n_analyses })}\n\n${t("Tapez le nom de l'espace pour confirmer :")}`);
    if (typed === null) return;
    if (typed.trim().toLowerCase() !== s.name.toLowerCase()) { toast(t("Nom différent : rien n'a été supprimé")); return; }
    try {
      const r = await api(`/api/spaces/${s.id}`, { method: "DELETE" });
      toast(t("Espace supprimé ({n} analyse(s))", { n: r.deleted_analyses }));
      spacesPage();
    } catch (e) { toast(e.message); }
  }));
  $("#new").onclick = () => newSpaceModal(packs);
}

function newSpaceModal(packs) {
  const m = modal(`<h2>${t("Nouvel espace")}</h2>
    <label class="f">${t("Nom du client")}</label><input type="text" id="ns-name" style="width:100%" placeholder="${t("ex. Mairie de Saint-Clair")}">
    <label class="f">${t("Mots-clés de départ")}</label>
    <label class="row" style="margin:4px 0"><input type="radio" name="ns-start" value="macro" checked> ${t("Listes du classeur de la macro")}</label>
    ${SPACE.list.map((s) => `<label class="row" style="margin:4px 0"><input type="radio" name="ns-start" value="copie:${s.id}"> ${t("Copie des mots-clés de « {name} »", { name: esc(s.name) })}</label>`).join("")}
    <label class="row" style="margin:4px 0"><input type="radio" name="ns-start" value="vide"> ${t("Aucun (seulement les jeux cochés ci-dessous)")}</label>
    <label class="f">${t("Jeux à ajouter")}</label>
    <div class="checks">${packs.map((p) => `<label class="check"><input type="checkbox" data-np="${p.id}"> <span class="sw" style="background:${esc(p.color)}"></span>${esc(p.label)}</label>`).join("")}</div>
    <div ${canClaude() ? "" : "hidden"}><label class="f">${t("Contexte pour Claude (facultatif)")}</label><textarea id="ns-ctx"></textarea></div>
    <div class="acts"><button data-close>${t("Annuler")}</button><button class="primary" id="ns-go">${t("Créer et ouvrir")}</button></div>`);
  m.el.querySelector("#ns-name").focus();
  m.el.querySelector("#ns-go").onclick = async () => {
    const start = m.el.querySelector("input[name=ns-start]:checked").value;
    const body = {
      name: m.el.querySelector("#ns-name").value.trim(), context: m.el.querySelector("#ns-ctx").value,
      start: start.startsWith("copie:") ? "copie" : start, copy_from: start.startsWith("copie:") ? Number(start.slice(6)) : null,
      packs: [...m.el.querySelectorAll("[data-np]:checked")].map((c) => c.dataset.np),
    };
    if (!body.name) { toast(t("Donnez un nom à l'espace")); return; }
    try {
      const s = await api("/api/spaces", jsonOpts("POST", body));
      m.close();
      await loadSpaces();
      setSpace(s.id);
      toast(t("Espace « {name} » créé", { name: s.name }));
      location.hash = "#/mots-cles";
    } catch (e) { toast(e.message); }
  };
}

// --------------------------------------------------------------- rapport client (Word / PDF)
function reportModal(a, hasSummary) {
  const m = modal(`<h2>${t("Rapport client")}</h2>
    <p class="muted">${t("Un document prêt à remettre : chiffres clés, plan d'action déduit des résultats, graphiques, fichiers les plus à risque et méthode. Il est fabriqué sur ce serveur ; rien n'est envoyé à Claude.")}</p>
    <label class="f">${t("Format")}</label>
    <div class="row"><label class="row"><input type="radio" name="rp-f" value="docx" checked> ${t("Word (modifiable)")}</label>
      <label class="row"><input type="radio" name="rp-f" value="pdf"> PDF</label></div>
    <label class="f">${t("Auteur (facultatif)")}</label><input type="text" id="rp-author" style="width:100%" placeholder="${t("ex. Cabinet Durand – audit RGPD")}">
    <label class="f">${t("Contenu")}</label>
    <label class="row" style="margin:4px 0" ${canClaude() ? "" : "hidden"}><input type="checkbox" id="rp-sum" ${hasSummary && canClaude() ? "checked" : "disabled"}> ${t("Synthèse rédigée par Claude")} ${hasSummary ? "" : `<span class="muted">${t("(à rédiger d'abord dans « Assistant Claude »)")}</span>`}</label>
    <label class="row" style="margin:4px 0"><input type="checkbox" id="rp-own" ${a.owner_column ? "checked" : "disabled"}> ${t("Noms des propriétaires les plus exposés")}</label>
    <label class="row" style="margin:4px 0">${t("Fichiers les plus à risque :")}
      <select id="rp-top"><option value="0">${t("aucun")}</option><option value="10">10</option><option value="20" selected>20</option><option value="50">50</option></select></label>
    <p class="muted" style="font-size:13px">${t("Le client du rapport est le nom de l'espace : <b>{name}</b>.", { name: esc(a.space_name) })}</p>
    <div class="acts"><button data-close>${t("Annuler")}</button><button class="primary" id="rp-go">${t("Télécharger")}</button></div>`);
  m.el.querySelector("#rp-go").onclick = async () => {
    const b = m.el.querySelector("#rp-go");
    const q = new URLSearchParams({
      format: m.el.querySelector("input[name=rp-f]:checked").value, author: m.el.querySelector("#rp-author").value,
      summary: m.el.querySelector("#rp-sum").checked ? 1 : 0, owners: m.el.querySelector("#rp-own").checked ? 1 : 0,
      top: m.el.querySelector("#rp-top").value,
    });
    b.disabled = true;
    b.innerHTML = `<span class="spinner"></span> ${t("Préparation…")}`;
    try { await download(`/api/analyses/${a.id}/report?${q}`); m.close(); }
    catch (e) { toast(e.message); b.disabled = false; b.textContent = t("Télécharger"); }
  };
}

// --------------------------------------------------------------- un fichier par propriétaire
function ownersModal(a, filterParams, filterLabel) {
  const m = modal(`<h2>${t("Un fichier par propriétaire")}</h2>
    <p class="muted">${t("Un fichier zip qui contient, pour chaque propriétaire, la liste de ses lignes détectées (classées par risque), un sommaire et un message type à lui envoyer.")}</p>
    <label class="f">${t("Format")}</label>
    <div class="row"><label class="row"><input type="radio" name="ow-f" value="xlsx" checked> Excel</label>
      <label class="row"><input type="radio" name="ow-f" value="csv"> CSV</label></div>
    <label class="f">${t("Lignes")}</label>
    <label class="row" style="margin:4px 0"><input type="checkbox" id="ow-fp" checked> ${t("Ne pas inclure les lignes marquées « faux positif »")}</label>
    <label class="row" style="margin:4px 0"><input type="checkbox" id="ow-filt" ${filterLabel ? "" : "disabled"}> ${t("Seulement les lignes du filtre en cours")} ${filterLabel ? `<span class="muted">(${esc(filterLabel)})</span>` : `<span class="muted">${t("(aucun filtre)")}</span>`}</label>
    <div class="acts"><button data-close>${t("Annuler")}</button><button class="primary" id="ow-go">${t("Télécharger le zip")}</button></div>`);
  m.el.querySelector("#ow-go").onclick = async () => {
    const b = m.el.querySelector("#ow-go");
    const q = m.el.querySelector("#ow-filt").checked ? filterParams() : new URLSearchParams();
    q.set("format", m.el.querySelector("input[name=ow-f]:checked").value);
    q.set("hide_fp", m.el.querySelector("#ow-fp").checked ? 1 : 0);
    b.disabled = true;
    b.innerHTML = `<span class="spinner"></span> ${t("Préparation…")}`;
    try { await download(`/api/analyses/${a.id}/owners.zip?${q}`); m.close(); }
    catch (e) { toast(e.message); b.disabled = false; b.textContent = t("Télécharger le zip"); }
  };
}

// Téléchargement avec message d'erreur lisible (un simple lien afficherait la réponse JSON brute)
async function download(url) {
  const res = await fetch(url);
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch { /* pas du JSON */ }
    throw new Error(msg);
  }
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") || "";
  const name = decodeURIComponent((cd.match(/filename\*=utf-8''([^;]+)/i) || [])[1] || (cd.match(/filename="?([^";]+)"?/) || [])[1] || "export");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
}

// --------------------------------------------------------------- propositions locales (sans Claude)
// Mots à ajouter (fichiers non détectés à côté de fichiers détectés) et exclusions (d'après les faux positifs).
async function addKeyword(body) {
  return api("/api/keywords/add", jsonOpts("POST", body));
}
function rerunAfter(a, n) {
  if (!n) return;
  if (confirm(`${t("{n} ajout(s) aux mots-clés de l'espace « {name} ».", { n, name: spaceName() })}\n\n${t("Relancer l'analyse maintenant pour les appliquer ?")}`)) {
    api(`/api/analyses/${a.id}/rerun`, { method: "POST" }).then(() => dashboard(a.id)).catch((e) => toast(e.message));
  } else dashboard(a.id, true);
}
async function suggestTermsModal(a) {
  let added = 0;
  const m = modal(`<h2>${t("Mots à ajouter")}</h2><div id="sg-body"><p><span class="spinner"></span> ${t("Lecture du fichier (une à quelques dizaines de secondes pour un très gros export)…")}</p></div>
    <div class="acts"><button data-close id="sg-close">${t("Fermer")}</button></div>`, { wide: true });
  m.el.parentElement.addEventListener("click", (e) => { if (e.target === m.el.parentElement || e.target.closest("[data-close]")) rerunAfter(a, added); });
  let r;
  try { r = await api(`/api/analyses/${a.id}/suggest/terms`); } catch (e) { m.el.querySelector("#sg-body").innerHTML = `<div class="notice bad">${esc(e.message)}</div>`; return; }
  const groups = [...new Set((await api("/api/keywords")).pos.map((k) => k.group).filter(Boolean))];
  m.el.querySelector("#sg-body").innerHTML = r.items.length ? `
    <p class="muted">${t("{n} fichiers non détectés examinés, dont ceux de {folders} dossiers qui contiennent des fichiers détectés ({sec} s). Chaque mot est fréquent dans ces dossiers et rare ailleurs. Vérifiez les exemples avant d'ajouter.", { n: fmt(r.scanned), folders: fmt(r.hot_folders), sec: LANG === "fr" ? String(r.seconds).replace(".", ",") : String(r.seconds) })}</p>
    <div class="row" style="margin:6px 0" ${canClaude() ? "" : "hidden"}><button id="sg-ai">${t("Trier avec Claude ✦")}</button><span class="muted" id="sg-ai-res" style="font-size:13px">${t("Envoie les mots, leur nombre et le nom de 2 fichiers d'exemple (termes masqués compris) ; Claude écarte les codes et noms de projets et propose un groupe.")}</span></div>
    <div class="scroll-x" style="max-height:58vh;overflow:auto"><table><thead><tr><th>${t("Mot")}</th><th>${t("À côté")}</th><th>${t("Ailleurs")}</th><th>${t("Exemples")}</th><th>${t("Groupe")}</th><th></th></tr></thead>
    <tbody>${r.items.map((s, i) => `<tr data-i="${i}"><td><b>${esc(s.term)}</b><div class="sg-why muted" style="font-size:12px"></div></td><td class="num">${fmt(s.n)}</td><td class="num muted">${fmt(s.elsewhere)}</td>
      <td class="small" style="white-space:normal;max-width:460px">${s.examples.map((p) => `<div class="path">${esc(p)}</div>`).join("")}</td>
      <td><input type="text" class="sg-grp" data-i="${i}" value="${esc(s.group)}" list="sg-groups" style="width:120px"></td>
      <td><button class="primary" data-add="${i}">${t("Ajouter")}</button></td></tr>`).join("")}</tbody></table></div>
    <datalist id="sg-groups">${groups.map((g) => `<option value="${esc(g)}">`).join("")}</datalist>`
    : `<p>${t("Aucune proposition : les fichiers non détectés ne partagent pas de mot fréquent avec les dossiers détectés.")}</p>`;
  if (m.el.querySelector("#sg-ai")) m.el.querySelector("#sg-ai").onclick = async (ev) => {
    const btn = ev.target;
    btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> ${t("Claude trie…")}`;
    try {
      const res = await api(`/api/analyses/${a.id}/suggest/terms/review`, jsonOpts("POST", { items: r.items.map((s) => ({ term: s.term, n: s.n, examples: s.examples })) }));
      const by = Object.fromEntries(res.items.map((x) => [x.term, x]));
      let kept = 0;
      const tbody = m.el.querySelector("tbody");
      const trs = [...tbody.querySelectorAll("tr")];
      trs.forEach((tr) => {
        const s = r.items[+tr.dataset.i], x = by[s.term];
        if (!x) return;
        tr.querySelector(".sg-why").textContent = (x.keep ? t("✦ à garder : ") : t("✦ à écarter : ")) + x.reason;
        if (x.keep) { kept++; if (x.group) tr.querySelector(".sg-grp").value = x.group; }
        else tr.classList.add("dim");
      });
      trs.sort((p, q) => p.classList.contains("dim") - q.classList.contains("dim")).forEach((tr) => tbody.appendChild(tr));
      m.el.querySelector("#sg-ai-res").textContent = t("Claude garde {kept} mot(s) sur {n} ({cost}) ; les mots à écarter sont grisés en bas de liste.", { kept, n: r.items.length, cost: money(res.cost) });
      btn.textContent = t("Trié ✓");
    } catch (e) { toast(e.message); btn.disabled = false; btn.textContent = t("Trier avec Claude ✦"); }
  };
  m.el.querySelectorAll("[data-add]").forEach((b) => (b.onclick = async () => {
    const s = r.items[+b.dataset.add];
    const group = m.el.querySelector(`.sg-grp[data-i="${b.dataset.add}"]`).value.trim();
    try {
      const res = await addKeyword({ list: "pos", term: s.term, mode: "debut", group });
      b.disabled = true; b.textContent = res.added ? t("Ajouté ✓") : t("Déjà présent");
      if (res.added) added++;
    } catch (e) { toast(e.message); }
  }));
}
async function suggestExclModal(a) {
  let added = 0;
  const m = modal(`<h2>${t("Exclusions proposées")}</h2><div id="sg-body"><p><span class="spinner"></span> ${t("Calcul…")}</p></div>
    <div class="acts"><button data-close>${t("Fermer")}</button></div>`, { wide: true });
  m.el.parentElement.addEventListener("click", (e) => { if (e.target === m.el.parentElement || e.target.closest("[data-close]")) rerunAfter(a, added); });
  let r;
  try { r = await api(`/api/analyses/${a.id}/suggest/exclusions`); } catch (e) { m.el.querySelector("#sg-body").innerHTML = `<div class="notice bad">${esc(e.message)}</div>`; return; }
  m.el.querySelector("#sg-body").innerHTML = r.items.length ? `
    <p class="muted">${t("D'après les {n} lignes marquées « Faux positif ». « Autres lignes » = lignes détectées non marquées qui seraient aussi exclues : plus ce nombre est bas, plus la proposition est sûre.", { n: fmt(r.n_fp) })}</p>
    <div class="scroll-x" style="max-height:58vh;overflow:auto"><table><thead><tr><th>${t("Proposition")}</th><th>${t("Faux positifs")}</th><th>${t("Autres lignes")}</th><th>${t("Exemples")}</th><th></th></tr></thead>
    <tbody>${r.items.map((s, i) => `<tr><td>${s.kind === "dir" ? `${t("Dossier exclu")}<br><code>${esc(s.term)}</code>` : `${t("Mot négatif")}<br><b>${esc(s.term)}</b>`}</td>
      <td class="num">${fmt(s.fp)}</td><td class="num ${s.others ? "warn-txt" : "muted"}">${fmt(s.others)}</td>
      <td class="small" style="white-space:normal;max-width:460px">${s.examples.map((p) => `<div class="path">${esc(p)}</div>`).join("")}</td>
      <td><button class="primary" data-add="${i}">${t("Ajouter")}</button></td></tr>`).join("")}</tbody></table></div>`
    : `<p>${t("Aucune proposition : les faux positifs n'ont pas de mot ou de dossier commun qui les distingue des autres lignes.")}</p>`;
  m.el.querySelectorAll("[data-add]").forEach((b) => (b.onclick = async () => {
    const s = r.items[+b.dataset.add];
    try {
      const res = await addKeyword({ list: s.kind === "dir" ? "dir" : "neg", term: s.term, mode: "debut" });
      b.disabled = true; b.textContent = res.added ? t("Ajouté ✓") : t("Déjà présent");
      if (res.added) added++;
    } catch (e) { toast(e.message); }
  }));
}
