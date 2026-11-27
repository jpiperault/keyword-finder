"use strict";
// Tableau de bord d'une analyse.

async function dashboardLatest() {
  const list = await api("/api/analyses");
  if (!list.length) {
    view.innerHTML = `
      <h1>${t("Tableau de bord")}</h1>
      <p class="sub">${t("Aucune analyse dans l'espace <b>{space}</b> pour l'instant.", { space: esc(spaceName()) })}</p>
      <div class="card empty">
        <p>${t("Déposez un export CSV contenant une colonne <code>Path (resource)</code> pour repérer les fichiers sensibles.")}</p>
        <p><a class="btn primary" href="#/analyser">${t("Lancer une analyse")}</a></p>
      </div>`;
    return;
  }
  history.replaceState(null, "", "#/a/" + list[0].id);
  lastHash = location.hash;
  return dashboard(list[0].id);
}

async function waitAnalysis(id, token) {
  let a = await api(`/api/analyses/${id}`);
  while (a.status === "running" && token === navToken) {
    view.innerHTML = `
      <h1>${esc(a.filename)}</h1>
      <p class="sub">${t("Analyse en cours… Vous pouvez aller sur une autre page, le calcul continue.")}</p>
      <div class="card">
        <div class="row"><b>${Math.round(100 * a.progress)} %</b><span class="muted">${t("{total} lignes lues · {matched} détectées · {excluded} exclues", { total: fmt(a.total), matched: fmt(a.matched), excluded: fmt(a.excluded) })}</span></div>
        <div style="margin-top:10px;height:14px;background:var(--soft);border-radius:6px;overflow:hidden">
          <div style="height:100%;width:${Math.max(2, 100 * a.progress)}%;background:var(--accent);transition:width .6s"></div></div>
      </div>`;
    await sleep(700);
    if (token !== navToken) return null;
    a = await api(`/api/analyses/${id}`);
  }
  return token === navToken ? a : null;
}

const catTags = (cs, inline = false) => (cs && cs.length ? `${inline ? "" : "<br>"}${cs.map((c) => `<span class="tag cat${c === "sensible" || c === "judiciaire" ? " hi" : ""}" title="${t("Catégorie RGPD")}">${esc(catShort(c))}</span>`).join("")}` : "");
const riskTitle = (h) => t("Détail du score : ") + ((h.risk_detail || []).map((d) => `${d.label} +${d.points}`).join(" · ") || t("aucun critère"));
const riskCls = (r) => (r == null ? "" : r >= 70 ? "hi" : r >= 40 ? "mid" : "lo");
const lvBadge = (lv) => { const L = LEVELS[lv || "aucun"]; return `<span class="lv"><span class="ic ${L.cls}">${L.icon}</span>${L.label}</span>`; };

async function dashboard(id, keepScroll = false) {
  const token = navToken;
  const a = await waitAnalysis(id, token);
  if (!a) return;
  if (a.status === "error") {
    view.innerHTML = `<h1>${esc(a.filename)}</h1>
      <div class="notice bad">${t("L'analyse a échoué : {error}", { error: esc(a.error) })}</div>
      <button id="rerun">${t("Relancer l'analyse")}</button>`;
    $("#rerun").onclick = async () => { await api(`/api/analyses/${id}/rerun`, { method: "POST" }); dashboard(id); };
    return;
  }
  if (a.space_id !== SPACE.id) { setSpace(a.space_id); } // analyse d'un autre espace : on bascule dessus
  const [ins, runs, cfg] = await Promise.all([
    api(`/api/analyses/${id}/insights`),
    canClaude() ? api(`/api/analyses/${id}/ai`) : {}, canClaude() ? api("/api/config/ai") : null,
  ]);
  if (token !== navToken) return;
  const y = scrollY;
  const EMPTY = { status: "match", kw: "", q: "", group: "", folder: "", level: "", owner: "", review: "", age: "", access_min: 0, perso: "", cat: "", sort: "ligne", page: 1 };
  const st = { ...EMPTY };
  const hasSummary = !!(runs.summary && runs.summary.status === "done");
  const dets = a.by_detector || [];
  const nothing = a.total - a.matched - a.excluded;
  const hasCols = !!(ins.columns.owner || ins.columns.access || ins.columns.date);
  const lv = Object.fromEntries(ins.levels.map((l) => [l.name, l.n]));
  const rv = Object.fromEntries(ins.reviews.map((r) => [r.name, r.n]));
  const highRisk = ins.risk.slice(7).reduce((s, b) => s + b.n, 0);
  const cats = (ins.categories || []).filter((c) => c.n);
  const catN = Object.fromEntries((ins.categories || []).map((c) => [c.name, c.n]));
  const catItems = cats.map((c) => ({ name: c.name === "aucune" ? t("Sans catégorie") : catShort(c.name), key: c.name, n: c.n, cls: c.name === "sensible" || c.name === "judiciaire" ? "lv-eleve" : "" }));
  const hasCats = cats.some((c) => c.name !== "aucune");
  const L = t("Lignes");

  view.innerHTML = `
    <div class="row" style="margin-bottom:4px">
      <h1>${esc(a.filename)}</h1><div class="spacer"></div>
      <span id="xlsx"></span>
      <button id="report">${t("Rapport client…")}</button>
      <button id="owners" ${a.owner_column ? "" : `disabled title="${t("Choisissez d'abord la colonne propriétaire dans « Colonnes utilisées »")}"`}>${t("Un fichier par propriétaire…")}</button>
      <button id="rerun">${t("Relancer avec les mots-clés actuels")}</button>
    </div>
    <p class="sub">${t("Espace <b>{space}</b> · analysé le {date}", { space: esc(a.space_name), date: esc(a.created) })}${a.seconds != null ? t(" en {s} s", { s: LANG === "fr" ? String(a.seconds).replace(".", ",") : String(a.seconds) }) : ""}${t(" · colonne « {col} » · {pos} mots-clés positifs, {neg} négatifs", { col: esc(a.path_column), pos: a.n_pos, neg: a.n_neg })}</p>
    ${a.stale ? `<div class="notice warn">${t("Les mots-clés ont changé depuis cette analyse. Cliquez sur « Relancer avec les mots-clés actuels » pour mettre les résultats à jour.")}</div>` : ""}
    <div class="kpis">
      <div class="card kpi"><div class="v">${fmt(a.total)}</div><div class="l">${t("lignes analysées")}</div></div>
      <div class="card kpi match"><div class="v">${fmt(a.matched)}</div><div class="l">${t("détectées · {pct}", { pct: pct(a.matched, a.total) })}</div></div>
      <div class="card kpi exclu"><div class="v">${fmt(a.excluded)}</div><div class="l">${t("exclues")}</div></div>
      <div class="card kpi"><div class="v">${fmt(lv.eleve || 0)}</div><div class="l">${t("sensibilité élevée")}${lv.aucun === a.matched ? t(" · non évaluée") : ""}</div></div>
      <div class="card kpi"><div class="v">${fmt(highRisk)}</div><div class="l">${t("risque ≥ 70")}</div></div>
      ${a.detectors.length ? `<div class="card kpi click" id="k-perso" title="${t("Voir ces lignes")}"><div class="v">${fmt(a.perso || 0)}</div><div class="l">${t("avec un numéro ou un nom de personne")}</div></div>` : ""}
      ${catN.sensible ? `<div class="card kpi click" id="k-art9" title="${t("Voir ces lignes")}"><div class="v">${fmt(catN.sensible)}</div><div class="l">${t("données sensibles (art. 9 RGPD)")}</div></div>` : ""}
      ${ins.old ? `<div class="card kpi click" id="k-old" title="${t("Voir ces lignes")}"><div class="v">${fmt(ins.old.n)}</div><div class="l">${t("non modifiées depuis plus de {n} ans", { n: ins.retention_years })}</div></div>` : ""}
      <div class="card kpi"><div class="v">${fmt(rv.a_traiter || 0)}</div><div class="l">${t("à traiter")}</div></div>
    </div>
    ${a.groups_off.length ? `<p class="muted" style="margin:-6px 0 14px">${t("Thèmes non cherchés dans cette analyse : ")}${a.groups_off.map((g) => `<span class="tag">${esc(g || t("(sans groupe)"))}</span>`).join("")}</p>` : ""}
    <div class="card" style="margin-bottom:16px"><h2>${t("Répartition des lignes")}</h2>
      ${segbar([{ name: t("Détectées"), n: a.matched, cls: "s1" }, { name: t("Exclues"), n: a.excluded, cls: "s2" }, { name: t("Sans mot-clé"), n: nothing, cls: "neutral" }])}</div>

    <div class="section-title"><h2>${t("Mots-clés")}</h2><span class="muted">${t("Cliquez sur une barre pour filtrer les lignes.")}</span></div>
    <div class="grid g2">
      ${chartCard(t("Détections par mot-clé"), `<div id="b-kw"></div>`, asRows(a.by_keyword || [], [t("Mot-clé"), L], (i) => i.term),
        { sub: t("La pastille rappelle la couleur de la ligne dans l'export Excel.") })}
      ${chartCard(t("Par groupe"), `<div id="b-grp"></div>`, asRows(a.by_group || [], [t("Groupe"), L]))}
      ${chartCard(t("Dossiers les plus concernés"), `<div id="b-folder"></div>`, asRows(a.by_folder || [], [t("Dossier"), L]))}
      ${chartCard(t("Par type de fichier"), `<div id="b-ext"></div>`, asRows(a.by_ext || [], [t("Extension"), L]))}
      ${chartCard(t("Exclusions"), `<div id="b-neg"></div>`, asRows(a.by_negative || [], [t("Exclu par"), L], (i) => i.term),
        { extra: a.unused && a.unused.length ? `<h2 style="margin:18px 0 8px;font-size:14px">${t("Mots-clés jamais trouvés ({n})", { n: a.unused.length })}</h2>
            <div class="chips">${a.unused.map((t) => `<span class="chip">${esc(t)}</span>`).join("")}</div>` : "" })}
      <div class="card"><h2>${t("Améliorer la détection")}</h2>
        <p class="muted chart-sub">${t("Propositions calculées sur le serveur à partir de ce fichier, sans Claude : rien n'est envoyé à l'extérieur.")}</p>
        <div class="improve">
          <div><b>${t("Mots à ajouter")}</b><p class="muted">${t("Mots fréquents dans le nom des fichiers <i>non</i> détectés rangés dans le même dossier que des fichiers détectés (ex. « mutuelle » dans un dossier RH).")}</p>
            <button id="sg-terms">${t("Chercher des mots à ajouter…")}</button></div>
          <div><b>${t("Exclusions proposées")}</b><p class="muted">${t("Mots et dossiers communs aux lignes marquées « Faux positif » ({n} pour l'instant), rares dans les autres.", { n: fmt(rv.faux_positif || 0) })}</p>
            <button id="sg-excl" ${rv.faux_positif ? "" : `disabled title="${t("Marquez d'abord quelques lignes « Faux positif » dans le tableau des lignes")}"`}>${t("Voir les exclusions proposées…")}</button></div>
        </div></div>
    </div>

    <div class="section-title"><h2>${t("Risque")}</h2><span class="muted">${t(`Score 0-100 : sensibilité, nombre de personnes ayant accès, numéros personnels, données sensibles, ancienneté. Poids réglables dans <a href="#/mots-cles">Mots-clés</a> ; survolez un score pour voir son détail.`)}</span></div>
    <div class="grid g3">
      ${chartCard(t("Sensibilité"), `<div id="b-lv"></div>`, asRows(ins.levels, [t("Sensibilité"), L], (i) => LEVELS[i.name].label), {
        sub: (lv.aucun === a.matched ? (cfg ? t(`Pas encore évaluée : classez les mots-clés dans <a href="#/mots-cles">Mots-clés</a>, ou faites évaluer les dossiers par Claude ci-dessous.`)
          : t(`Pas encore évaluée : classez les mots-clés dans <a href="#/mots-cles">Mots-clés</a>.`))
          : t("Niveau du dossier s'il est fixé, sinon le plus élevé des mots trouvés.")) + (ins.folders_rated ? t(" {n} dossiers évalués.", { n: fmt(ins.folders_rated) }) : ""),
        extra: ins.folders_rated ? `<button class="link" id="see-levels" style="margin-top:10px">${t("Voir et corriger les dossiers évalués")}</button>` : "" })}
      ${chartCard(t("Catégories RGPD"), `<div id="b-cat"></div>`, asRows(catItems, [t("Catégorie"), L]), {
        sub: hasCats ? t("Un fichier peut relever de plusieurs catégories. Cliquez pour voir les lignes.") : t(`Aucune catégorie : choisissez-les dans <a href="#/mots-cles">Mots-clés</a> (« Classement et score de risque »).`) })}
      ${chartCard(t("Score de risque"), columns(ins.risk.map((r) => ({ ...r, short: r.name.split("–")[0] }))), asRows(ins.risk, [t("Score"), L]), { sub: t("Nombre de lignes détectées par tranche de score.") })}
      ${chartCard(t("Suivi des lignes détectées"), segbar(ins.reviews.map((r) => ({ name: REVIEWS[r.name].label, n: r.n, cls: REVIEWS[r.name].cls, icon: REVIEWS[r.name].icon }))),
        asRows(ins.reviews, [t("Suivi"), L], (i) => REVIEWS[i.name].label), { sub: t("Le suivi est gardé par chemin d'une analyse à l'autre.") })}
      ${ins.columns.owner ? chartCard(t("Propriétaires les plus exposés"), `<div id="b-owner"></div>`, asRows(ins.owners, [t("Propriétaire"), L]), { sub: t("Classés par risque cumulé.") }) : ""}
      ${ins.columns.access ? chartCard(t("Personnes ayant accès"), columns(ins.access), asRows(ins.access, [t("Personnes"), L]), { sub: t("Colonne « {col} ».", { col: esc(ins.columns.access) }) }) : ""}
      ${dets.length ? chartCard(t("Numéros et noms de personnes"), `<div id="b-det"></div>`, asRows(dets, [t("Type"), L], (i) => i.term),
        { sub: t("Numéros dont la clé de contrôle est juste, noms reconnus par leur prénom. Cliquez pour voir les lignes.") }) : ""}
      ${ins.old ? `<div class="card chart"><h2>${t("Fichiers anciens")}</h2>
        <p class="muted chart-sub">${t("Fichiers sensibles non modifiés depuis plus de")}
          <select id="old-years">${[1, 2, 3, 5, 7, 10, 15, 20].map((y) => `<option value="${y}" ${y === ins.retention_years ? "selected" : ""}>${y > 1 ? t("{n} ans", { n: y }) : t("{n} an", { n: y })}</option>`).join("")}</select>
          ${t("(avant {date}) : candidats à l'archivage ou à la suppression.", { date: esc(LANG === "fr" ? ins.old.cutoff.split("-").reverse().join("/") : ins.old.cutoff) })}</p>
        <div class="bigs"><div><b>${fmt(ins.old.n)}</b><span>${t("fichiers · {pct} des détectés", { pct: pct(ins.old.n, a.matched) })}</span></div>
          <div><b>${fmt(ins.old.eleve)}</b><span>${t("de sensibilité élevée")}</span></div>
          ${ins.columns.access ? `<div><b>${fmt(ins.old.open50)}</b><span>${t("ouverts à 50 personnes ou plus")}</span></div>` : ""}</div>
        <button id="old-see" style="margin-top:12px" ${ins.old.n ? "" : "disabled"}>${t("Voir ces lignes")}</button></div>` : ""}
      ${ins.columns.date ? chartCard(t("Dernière modification"), columns(ins.months.map((m) => ({ ...m, short: m.name.length > 4 ? m.name.slice(2).replace("-", "/") : m.name }))), asRows(ins.months, [t("Mois"), L]), { sub: t("Colonne « {col} ».", { col: esc(ins.columns.date) }) }) : ""}
      <div class="card"><h2>${t("Colonnes utilisées")}</h2>
        <p class="muted chart-sub">${hasCols ? t("Devinées d'après leur nom ; modifiables.") : t("Aucune colonne propriétaire, accès ou date reconnue : choisissez-les pour activer le score complet.")}</p>
        ${[["owner_column", t("Propriétaire")], ["access_column", t("Nombre de personnes ayant accès")], ["date_column", t("Dernière modification")]].map(([k, l]) => `
          <label class="muted" style="display:block;margin-top:8px;font-size:13px">${l}</label>
          <select data-col="${k}" style="width:100%"><option value="">${t("(aucune)")}</option>${a.headers.filter((h) => h !== a.path_column).map((h) => `<option ${a[k] === h ? "selected" : ""}>${esc(h)}</option>`).join("")}</select>`).join("")}
        <button id="cols-apply" style="margin-top:12px">${t("Appliquer et relancer")}</button>
      </div>
    </div>
    ${ins.top.length ? `<div class="card" style="margin-top:16px"><h2>${t("Les 10 fichiers les plus à risque")}</h2>
      <div class="scroll-x"><table><thead><tr><th>${t("Risque")}</th><th>${t("Chemin")}</th><th>${t("Sensibilité")}</th>${ins.columns.owner ? `<th>${t("Propriétaire")}</th>` : ""}${ins.columns.access ? `<th>${t("Accès")}</th>` : ""}</tr></thead>
      <tbody>${ins.top.map((t) => `<tr><td><span class="risk ${riskCls(t.risk)}">${t.risk}</span></td><td class="path">${esc(t.path)}${catTags(t.cats)}</td><td>${lvBadge(t.level)}</td>
        ${ins.columns.owner ? `<td class="small">${esc(t.owner || "")}</td>` : ""}${ins.columns.access ? `<td class="small">${t.access ?? ""}</td>` : ""}</tr>`).join("")}</tbody></table></div></div>` : ""}

    ${cfg ? `<div class="section-title"><h2>${t("Assistant Claude")}</h2><span class="muted">${cfg.has_key ? t("Modèle : {model} · dépensé aujourd'hui : {spent} $ sur {limit} $", { model: esc((cfg.models.find((m) => m.id === cfg.model) || {}).label || cfg.model), spent: cfg.spent_today.toFixed(2), limit: cfg.daily_limit.toFixed(2) }) : t(`Ajoutez votre clé API dans <a href="#/config">Configuration</a> pour l'activer.`)}</span></div>
    <div id="ai"></div>` : ""}

    <div class="card" style="margin-top:24px" id="lines">
      <div class="row" style="margin-bottom:12px"><h2 style="margin:0">${L}</h2><div class="spacer"></div>
        <a class="btn" id="csv">${t("Exporter ces lignes (CSV)")}</a></div>
      ${cfg ? `<form class="ask" id="ask">
        <input type="search" id="ask-q" maxlength="500" placeholder="${cfg.has_key ? t("Posez une question, ex. « les fichiers RH de plus de 5 ans ouverts à plus de 50 personnes »") : t("Question en français : ajoutez d'abord votre clé API dans Configuration")}" ${cfg.has_key ? "" : "disabled"}>
        <button class="primary" ${cfg.has_key ? "" : "disabled"}>${t("Demander à Claude")}</button>
      </form>
      <p class="muted ask-note">${t("Seuls votre question, vos mots-clés et le nom des colonnes sont envoyés, aucune donnée du fichier. Claude choisit les filtres ci-dessous ; vous pouvez les modifier ensuite.")}</p>
      <div id="ask-res"></div>` : ""}
      <div class="filters">
        <select id="f-status"><option value="match">${t("Détectées")}</option><option value="exclu">${t("Exclues")}</option><option value="">${t("Détectées + exclues")}</option></select>
        <select id="f-level"><option value="">${t("Toute sensibilité")}</option>${Object.entries(LEVELS).map(([k, v]) => `<option value="${k}">${v.label}</option>`).join("")}</select>
        <select id="f-review"><option value="">${t("Tout suivi")}</option>${Object.entries(REVIEWS).map(([k, v]) => `<option value="${k}">${v.label}</option>`).join("")}</select>
        <select id="f-sort"><option value="ligne">${t("Tri : n° de ligne")}</option><option value="risque">${t("Tri : risque")}</option>${ins.columns.access ? `<option value="acces">${t("Tri : nombre d'accès")}</option>` : ""}</select>
        <input type="search" id="f-q" placeholder="${t("Rechercher dans les chemins…")}" style="min-width:220px;flex:1">
      </div>
      <div class="chips" id="f-chips" style="margin-bottom:10px"></div>
      <div class="row muted" id="bulk" style="margin-bottom:10px;font-size:13px"></div>
      <div id="rows"></div>
    </div>`;

  // --- graphiques cliquables
  const setFilter = (patch) => { Object.assign(st, patch, { page: 1 }); loadRows(); $("#lines").scrollIntoView({ behavior: "smooth", block: "start" }); };
  const kwItems = (a.by_keyword || []).map((k) => ({ name: k.term, n: k.n, swatch: k.color }));
  $("#b-kw").innerHTML = hbars(kwItems, { total: a.matched });
  bindBars($("#b-kw"), kwItems, (k) => setFilter({ kw: k.name, status: "match" }));
  $("#b-grp").innerHTML = hbars(a.by_group || [], { total: a.matched });
  bindBars($("#b-grp"), a.by_group || [], (g) => setFilter({ group: g.name, status: "match" }));
  $("#b-folder").innerHTML = hbars(a.by_folder || [], { total: a.matched });
  bindBars($("#b-folder"), a.by_folder || [], (f) => setFilter({ folder: f.name, status: "match" }));
  $("#b-ext").innerHTML = hbars(a.by_ext || [], { total: a.matched });
  bindBars($("#b-ext"), a.by_ext || [], (e) => setFilter({ q: e.name.startsWith(".") ? e.name : "", status: "match" }));
  const negItems = (a.by_negative || []).map((k) => ({ name: k.term, n: k.n }));
  $("#b-neg").innerHTML = hbars(negItems, { total: a.excluded, empty: t("Aucune ligne exclue.") });
  bindBars($("#b-neg"), negItems, (k) => setFilter({ kw: k.name.startsWith("dossier : ") ? "" : k.name, q: k.name.startsWith("dossier : ") ? k.name.slice(10) : "", status: "exclu" }));
  const lvItems = ins.levels.map((l) => ({ name: LEVELS[l.name].label, key: l.name, n: l.n, cls: LEVELS[l.name].cls, icon: LEVELS[l.name].icon }));
  $("#b-lv").innerHTML = hbars(lvItems, { total: a.matched });
  bindBars($("#b-lv"), lvItems, (l) => setFilter({ level: l.key, status: "match" }));
  if ($("#b-owner")) {
    const ow = ins.owners.map((o) => ({ ...o, name: o.name }));
    $("#b-owner").innerHTML = hbars(ow, { total: a.matched, empty: t("Aucun propriétaire renseigné.") });
    bindBars($("#b-owner"), ow, (o) => setFilter({ owner: o.name, status: "match", sort: "risque" }));
  }
  $("#b-cat").innerHTML = hasCats ? hbars(catItems, { total: a.matched }) : "";
  if (hasCats) bindBars($("#b-cat"), catItems, (c) => setFilter({ ...EMPTY, cat: c.key, sort: "risque" }));
  if ($("#k-art9")) $("#k-art9").onclick = () => setFilter({ ...EMPTY, cat: "sensible", sort: "risque" });
  $("#sg-terms").onclick = () => suggestTermsModal(a);
  $("#sg-excl").onclick = () => suggestExclModal(a);
  if ($("#see-levels")) $("#see-levels").onclick = () => levelsModal(id, () => dashboard(id, true));
  if ($("#b-det")) {
    const di = dets.map((d) => ({ name: d.term, n: d.n, cls: "lv-eleve" }));
    $("#b-det").innerHTML = hbars(di, { total: a.matched, empty: t("Aucun numéro trouvé.") });
    bindBars($("#b-det"), di, (d) => setFilter({ kw: d.name, status: "match" }));
  }
  if ($("#k-perso")) $("#k-perso").onclick = () => setFilter({ ...EMPTY, perso: "1", sort: "risque" });
  if ($("#k-old")) $("#k-old").onclick = () => setFilter({ ...EMPTY, age: "ancien", sort: "risque" });
  if ($("#old-see")) $("#old-see").onclick = () => setFilter({ ...EMPTY, age: "ancien", sort: "risque" });
  if ($("#old-years")) $("#old-years").onchange = async (e) => {
    await api(`/api/spaces/${a.space_id}/retention`, jsonOpts("PATCH", { retention_years: Number(e.target.value) }));
    toast(t("Fichier ancien = plus de {n} an(s), pour tout l'espace", { n: e.target.value }));
    dashboard(id, true);
  };
  $("#report").onclick = () => reportModal(a, hasSummary);
  $("#owners").onclick = () => ownersModal(a, filterParams, filterLabel());
  if ($("#ask")) $("#ask").onsubmit = async (e) => {
    e.preventDefault();
    const q = $("#ask-q").value.trim();
    if (q.length < 3) return;
    const btn = $("#ask button");
    btn.disabled = true;
    $("#ask-res").innerHTML = `<div class="notice"><span class="spinner"></span> ${t("Claude traduit votre question en filtres…")}</div>`;
    try {
      const r = await api(`/api/analyses/${id}/ask`, jsonOpts("POST", { question: q }));
      Object.assign(st, EMPTY, r.filters, { page: 1 });
      $("#ask-res").innerHTML = `<div class="notice">✦ ${esc(r.explanation)}${r.notes.length ? `<br><span class="muted">${t("Non appliqué : {notes}.", { notes: esc(r.notes.join(" ; ")) })}</span>` : ""}
        <span class="muted"> · ${money(r.cost)}</span> <button class="link" id="ask-clear">${t("Retirer ces filtres")}</button></div>`;
      $("#ask-clear").onclick = () => { $("#ask-res").innerHTML = ""; Object.assign(st, EMPTY); loadRows(); };
      await loadRows();
    } catch (err) { $("#ask-res").innerHTML = `<div class="notice bad">${esc(err.message)}</div>`; }
    btn.disabled = false;
  };

  $("#cols-apply").onclick = async () => {
    const body = {};
    view.querySelectorAll("[data-col]").forEach((s) => (body[s.dataset.col] = s.value));
    try { await api(`/api/analyses/${id}/columns`, jsonOpts("PUT", body)); dashboard(id); } catch (e) { toast(e.message); }
  };
  $("#rerun").onclick = async () => {
    $("#rerun").disabled = true;
    try { await api(`/api/analyses/${id}/rerun`, { method: "POST" }); dashboard(id); }
    catch (e) { toast(e.message); $("#rerun").disabled = false; }
  };
  (async () => { // bouton Excel : préparé en fond
    let x = a.xlsx;
    while (token === navToken) {
      const el = $("#xlsx");
      if (!el) return;
      if (x === "ready") { el.innerHTML = `<a class="btn" href="/api/analyses/${id}/export.xlsx">${t("Excel coloré")}</a>`; return; }
      if (x === "error") { el.innerHTML = `<button disabled title="${t("La préparation a échoué : relancez l'analyse")}">${t("Excel indisponible")}</button>`; return; }
      el.innerHTML = `<button disabled>${t("Excel en préparation…")}</button>`;
      await sleep(1500);
      try { x = (await api(`/api/analyses/${id}`)).xlsx; } catch { return; }
    }
  })();

  if (cfg) renderAi($("#ai"), a, cfg, runs, () => dashboard(id, true));

  // --- lignes
  ["status", "level", "review", "sort"].forEach((k) => ($("#f-" + k).onchange = (e) => setFilter({ [k]: e.target.value })));
  let qT;
  $("#f-q").oninput = (e) => { clearTimeout(qT); qT = setTimeout(() => { Object.assign(st, { q: e.target.value.trim(), page: 1 }); loadRows(); }, 250); };
  const FKEYS = ["status", "kw", "q", "group", "folder", "level", "owner", "review", "age", "access_min", "perso", "cat"];
  const filterParams = () => new URLSearchParams(Object.fromEntries(FKEYS.filter((k) => st[k] || k === "status").map((k) => [k, st[k]])));
  const CHIPS = [["kw", t("Mot-clé")], ["group", t("Groupe")], ["folder", t("Dossier")], ["owner", t("Propriétaire")], ["q", t("Recherche")],
    ["age", t("Ancien"), () => t("plus de {n} ans", { n: ins.retention_years })], ["access_min", t("Accès"), (v) => t("{n} personnes ou plus", { n: fmt(v) })],
    ["perso", t("Numéro personnel"), () => t("oui")], ["cat", t("Catégorie"), (v) => (v === "aucune" ? t("aucune") : catShort(v))]];
  const kv = (label, value) => t("{label} : {value}", { label, value });
  const filterLabel = () => [
    ...CHIPS.filter(([k]) => st[k]).map(([k, l, f]) => kv(l, f ? f(st[k]) : st[k])),
    ...(st.level ? [kv(t("Sensibilité"), LEVELS[st.level].label)] : []), ...(st.review ? [kv(t("Suivi"), REVIEWS[st.review].label)] : []),
  ].join(", ");

  async function loadRows() {
    for (const k of ["status", "level", "review", "sort"]) $("#f-" + k).value = st[k];
    if ($("#f-q").value.trim() !== st.q) $("#f-q").value = st.q;
    const chips = CHIPS.filter(([k]) => st[k] && k !== "q");
    $("#f-chips").innerHTML = chips.map(([k, l, f]) => `<span class="chip">${kv(l, esc(f ? f(st[k]) : st[k]))} <button data-k="${k}" title="${t("Retirer")}">✕</button></span>`).join("");
    $("#f-chips").querySelectorAll("button").forEach((b) => (b.onclick = () => setFilter({ [b.dataset.k]: b.dataset.k === "access_min" ? 0 : "" })));
    const params = filterParams();
    $("#csv").href = `/api/analyses/${id}/export.csv?${params}`;
    params.set("page", st.page);
    params.set("sort", st.sort);
    const r = await api(`/api/analyses/${id}/rows?${params}`);
    const pages = Math.max(1, Math.ceil(r.total / r.size));
    $("#bulk").innerHTML = r.total ? `${t("Marquer les {n} ligne(s) de ce filtre :", { n: fmt(r.total) })}
      ${Object.entries(REVIEWS).filter(([k]) => k !== "aucun").map(([k, v]) => `<button data-bulk="${k}">${v.label}</button>`).join("")}
      <button data-bulk="">${t("Retirer le suivi")}</button>` : "";
    $("#bulk").querySelectorAll("[data-bulk]").forEach((b) => (b.onclick = async () => {
      if (r.total > 200 && !confirm(t("Appliquer à {n} lignes ?", { n: fmt(r.total) }))) return;
      const body = Object.fromEntries(filterParams());
      body.state = b.dataset.bulk;
      const res = await api(`/api/analyses/${id}/reviews`, jsonOpts("PUT", body));
      toast(t("{n} ligne(s) mises à jour", { n: fmt(res.n) }));
      loadRows();
    }));
    const c = ins.columns;
    $("#rows").innerHTML = r.items.length ? `<div class="scroll-x">
      <table>
        <thead><tr><th>${t("Ligne")}</th><th>${t("Chemin et mots-clés")}</th><th>${t("Sensibilité")}</th><th>${t("Risque")}</th>
          ${c.owner ? `<th>${t("Propriétaire")}</th>` : ""}${c.access ? `<th>${t("Accès")}</th>` : ""}${c.date ? `<th>${t("Modifié")}</th>` : ""}<th>${t("Suivi")}</th><th></th></tr></thead>
        <tbody>${r.items.map((h, i) => `
          <tr class="hit" style="--rowc:${h.status === "match" ? esc(h.color || "#ccc") : "transparent"}">
            <td class="num">${h.rownum}</td>
            <td><div class="path">${highlight(h.path, h.spans)}</div>
              <div style="margin-top:3px">${h.keywords.map((k) => `<span class="tag click" data-kw="${esc(k)}">${esc(shown(k))}</span>`).join("")}
              ${h.excluded_by.map((k) => `<span class="tag exclu" title="${t("Exclu")}">⊘ ${esc(shown(k))}</span>`).join("")}${catTags(h.cats, true)}
              ${h.note ? `<span class="muted" style="font-size:12px">📝 ${esc(h.note)}</span>` : ""}</div></td>
            <td>${h.status === "match" ? lvBadge(h.level) : ""}</td>
            <td>${h.risk != null ? `<span class="risk ${riskCls(h.risk)}" title="${esc(riskTitle(h))}">${h.risk}</span>` : ""}</td>
            ${c.owner ? `<td class="small">${esc(h.owner || "")}</td>` : ""}${c.access ? `<td class="small">${h.access ?? ""}</td>` : ""}${c.date ? `<td class="small">${esc(h.modified || "")}</td>` : ""}
            <td><select class="review" data-i="${i}"><option value="">—</option>${Object.entries(REVIEWS).filter(([k]) => k !== "aucun").map(([k, v]) => `<option value="${k}" ${h.review === k ? "selected" : ""}>${v.label}</option>`).join("")}</select></td>
            <td class="rowtools" style="white-space:nowrap"><button data-note="${i}" title="${t("Ajouter une note")}">📝</button> <button data-dir="${i}" title="${t("Exclure tout un dossier")}">${t("Exclure…")}</button></td>
          </tr>`).join("")}</tbody>
      </table></div>
      <div class="pager">${t("{n} ligne(s) · page {page} / {pages}", { n: fmt(r.total), page: st.page, pages })}
        <button id="prev" ${st.page <= 1 ? "disabled" : ""}>${t("‹ Précédente")}</button>
        <button id="next" ${st.page >= pages ? "disabled" : ""}>${t("Suivante ›")}</button></div>`
      : `<p class="empty">${t("Aucune ligne ne correspond à ces filtres.")}</p>`;
    $("#rows").querySelectorAll(".tag.click").forEach((t) => (t.onclick = () => setFilter({ kw: t.dataset.kw })));
    $("#rows").querySelectorAll("select.review").forEach((s) => (s.onchange = async () => {
      const h = r.items[+s.dataset.i];
      await api("/api/reviews", jsonOpts("PUT", { paths: [h.path], state: s.value, aid: id }));
      h.review = s.value;
      toast(s.value ? t("Marquée « {label} »", { label: REVIEWS[s.value].label }) : t("Suivi retiré"));
    }));
    $("#rows").querySelectorAll("[data-note]").forEach((b) => (b.onclick = async () => {
      const h = r.items[+b.dataset.note];
      const note = prompt(t("Note pour cette ligne (vide pour effacer) :"), h.note || "");
      if (note === null) return;
      await api("/api/reviews", jsonOpts("PUT", { paths: [h.path], state: h.review || "a_traiter", note, aid: id }));
      toast(t("Note enregistrée"));
      loadRows();
    }));
    $("#rows").querySelectorAll("[data-dir]").forEach((b) => (b.onclick = () => excludeDirModal(r.items[+b.dataset.dir].path, id)));
    if (r.items.length) {
      $("#prev").onclick = () => { st.page--; loadRows(); };
      $("#next").onclick = () => { st.page++; loadRows(); };
    }
  }
  await loadRows();
  if (keepScroll) scrollTo(0, y);
}

// « Exclure… » : choisir jusqu'à quel niveau de dossier exclure
function excludeDirModal(path, aid) {
  const segs = path.split(/[\\/]+/).filter(Boolean);
  const lead = /^[\\/]{2}/.test(path) ? "\\\\" : path.startsWith("/") ? "/" : "";
  const sep = path.includes("\\") && !path.includes("/") ? "\\" : "/";
  const options = segs.slice(0, -1).map((_, i) => lead + segs.slice(0, i + 1).join(sep)).reverse();
  if (!options.length) { toast(t("Ce chemin n'a pas de dossier.")); return; }
  const m = modal(`<h2>${t("Exclure un dossier entier")}</h2>
    <p class="muted">${t("Les fichiers de ce dossier (et de ses sous-dossiers) ne seront plus détectés, même s'ils contiennent un mot-clé. Choisissez le niveau :")}</p>
    ${options.map((o, i) => `<label class="row" style="margin:6px 0"><input type="radio" name="dir" value="${esc(o)}" ${i === 0 ? "checked" : ""}><code>${esc(o)}</code></label>`).join("")}
    <div class="acts"><button data-close>${t("Annuler")}</button><button class="primary" id="go">${t("Ajouter aux dossiers exclus")}</button></div>`);
  m.el.querySelector("#go").onclick = async () => {
    const dir = m.el.querySelector("input[name=dir]:checked").value;
    const kw = await api("/api/keywords");
    if (!kw.dir.some((d) => d.term.toLowerCase() === dir.toLowerCase())) kw.dir.push({ term: dir, mode: "debut", color: "#DDDDDD", group: "" });
    await api("/api/keywords", jsonOpts("PUT", kw));
    m.close();
    const again = confirm(t("« {dir} » ajouté aux dossiers exclus.\n\nRelancer l'analyse maintenant pour l'appliquer ?", { dir }));
    if (again) { await api(`/api/analyses/${aid}/rerun`, { method: "POST" }); dashboard(aid); }
  };
}

// Dossiers évalués par Claude, avec correction manuelle du niveau
async function levelsModal(aid, onChange) {
  const rows = await api(`/api/analyses/${aid}/levels`);
  let changed = false;
  const m = modal(`<h2>${t("Sensibilité des dossiers")}</h2>
    <p class="muted">${t("Évaluée par Claude à partir des noms de dossiers et des mots-clés trouvés. Vous pouvez corriger un niveau : le score de risque est recalculé aussitôt.")}</p>
    <div class="scroll-x" style="max-height:60vh;overflow:auto"><table><thead><tr><th>${t("Dossier")}</th><th>${t("Niveau")}</th><th>${t("Lignes")}</th><th>${t("Risque max")}</th><th>${t("Raison")}</th></tr></thead>
    <tbody>${rows.map((r, i) => `<tr><td class="path">${esc(r.folder)}</td>
      <td><select data-i="${i}">${["eleve", "moyen", "faible"].map((k) => `<option value="${k}" ${r.level === k ? "selected" : ""}>${LEVELS[k].icon} ${LEVELS[k].label}</option>`).join("")}</select></td>
      <td class="small">${fmt(r.n)}</td><td>${r.risk != null ? `<span class="risk ${riskCls(r.risk)}">${r.risk}</span>` : ""}</td><td class="small" style="white-space:normal">${esc(r.reason)}</td></tr>`).join("")}</tbody></table></div>
    <div class="acts"><button data-close id="close">${t("Fermer")}</button></div>`, { wide: true });
  m.el.querySelectorAll("select[data-i]").forEach((s) => (s.onchange = async () => {
    await api(`/api/analyses/${aid}/levels`, jsonOpts("PUT", { folder: rows[+s.dataset.i].folder, level: s.value }));
    changed = true;
    toast(t("Niveau corrigé"));
  }));
  m.el.parentElement.addEventListener("click", (e) => { if ((e.target === m.el.parentElement || e.target.closest("[data-close]")) && changed) onChange(); });
}
