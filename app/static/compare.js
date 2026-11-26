"use strict";
// Comparer deux analyses (deux exports du même partage à des dates différentes).

async function comparePage() {
  const list = (await api("/api/analyses")).filter((a) => a.status === "done");
  const qs = new URLSearchParams(location.hash.split("?")[1] || "");
  if (list.length < 2) {
    view.innerHTML = `<h1>${t("Comparer deux analyses")}</h1>
      <div class="card empty"><p>${t("Il faut au moins deux analyses terminées, par exemple deux exports du même partage à des dates différentes.")}</p>
      <p><a class="btn primary" href="#/analyser">${t("Lancer une analyse")}</a></p></div>`;
    return;
  }
  const b = +(qs.get("b") || list[0].id), a = +(qs.get("a") || list.find((x) => x.id !== b).id);
  const opt = (sel) => list.map((x) => `<option value="${x.id}" ${x.id === sel ? "selected" : ""}>${esc(x.filename)} — ${esc(x.created)}</option>`).join("");
  view.innerHTML = `
    <h1>${t("Comparer deux analyses")}</h1>
    <p class="sub">${t("Les lignes sont rapprochées par chemin : « nouvelles » = détectées dans la plus récente et pas dans l'autre.")}</p>
    <div class="card" style="margin-bottom:16px"><div class="row">
      <label>${t("Avant")} <select id="ca">${opt(a)}</select></label>
      <label>${t("Après")} <select id="cb">${opt(b)}</select></label>
      <button id="swap" title="${t("Inverser")}">⇄</button>
    </div></div>
    <div id="cmp"></div>`;
  const go = () => { location.hash = `#/comparer?a=${$("#ca").value}&b=${$("#cb").value}`; };
  $("#ca").onchange = go;
  $("#cb").onchange = go;
  $("#swap").onclick = () => { location.hash = `#/comparer?a=${b}&b=${a}`; };
  let c;
  try { c = await api(`/api/compare?a=${a}&b=${b}`); } catch (e) { $("#cmp").innerHTML = `<div class="notice warn">${esc(e.message)}</div>`; return; }
  const lvItems = c.levels.map((l) => ({ name: LEVELS[l.name].label, a: l.a, b: l.b }));
  $("#cmp").innerHTML = `
    <div class="kpis">
      <div class="card kpi"><div class="v small">${fmt(c.a.matched)} → ${fmt(c.b.matched)}</div><div class="l">${t("lignes détectées")}</div></div>
      <div class="card kpi match"><div class="v">+${fmt(c.new)}</div><div class="l">${t("nouvelles")}</div></div>
      <div class="card kpi"><div class="v" style="color:var(--ok)">−${fmt(c.gone)}</div><div class="l">${t("disparues ou plus détectées")}</div></div>
      <div class="card kpi"><div class="v">${fmt(c.kept)}</div><div class="l">${t("toujours présentes")}</div></div>
    </div>
    <div class="grid g2">
      ${chartCard(t("Évolution par mot-clé"), pairbars(c.by_keyword.map((k) => ({ ...k, name: k.term })), { a: t("Nouvelles"), b: t("Disparues"), ka: "new", kb: "gone" }),
        (() => { const r = c.by_keyword.map((k) => [k.term, k.new - k.gone]); r.head = [t("Mot-clé"), t("Écart (nouvelles − disparues)")]; return r; })(),
        { sub: t("Les 20 mots-clés qui bougent le plus.") })}
      ${chartCard(t("Sensibilité des lignes détectées"), pairbars(lvItems, { a: t("Avant"), b: t("Après") }),
        (() => { const r = lvItems.map((l) => [l.name, l.b]); r.head = [t("Sensibilité"), t("Après")]; return r; })(),
        { sub: t("Évaluée par Claude dans chaque analyse (« Non évaluée » sinon).") })}
    </div>
    <div class="card" style="margin-top:16px">
      <div class="row"><h2 style="margin:0">${t("Lignes")}</h2><div class="spacer"></div>
        <select id="kind"><option value="new">${t("Nouvelles ({n})", { n: fmt(c.new) })}</option><option value="gone">${t("Disparues ({n})", { n: fmt(c.gone) })}</option></select></div>
      <div id="crows" style="margin-top:12px"></div>
    </div>`;
  let page = 1;
  async function rows() {
    const kind = $("#kind").value;
    const r = await api(`/api/compare/rows?a=${a}&b=${b}&kind=${kind}&page=${page}`);
    const pages = Math.max(1, Math.ceil(r.total / r.size));
    $("#crows").innerHTML = r.items.length ? `<div class="scroll-x"><table><thead><tr><th>${t("Ligne")}</th><th>${t("Chemin")}</th><th>${t("Mots-clés")}</th><th>${t("Sensibilité")}</th><th>${t("Risque")}</th></tr></thead>
      <tbody>${r.items.map((h) => `<tr><td class="num">${h.rownum}</td><td class="path">${esc(h.path)}</td>
        <td>${h.keywords.map((k) => `<span class="tag">${esc(k)}</span>`).join("")}</td><td>${lvBadge(h.level)}</td>
        <td>${h.risk != null ? `<span class="risk ${riskCls(h.risk)}">${h.risk}</span>` : ""}</td></tr>`).join("")}</tbody></table></div>
      <div class="pager">${t("{n} ligne(s) · page {page} / {pages}", { n: fmt(r.total), page, pages })}
        <button id="cprev" ${page <= 1 ? "disabled" : ""}>${t("‹ Précédente")}</button><button id="cnext" ${page >= pages ? "disabled" : ""}>${t("Suivante ›")}</button></div>
      <p class="muted" style="font-size:12px">${t("Numéros de ligne : ceux du fichier « {file} ».", { file: esc(kind === "new" ? c.b.filename : c.a.filename) })}</p>`
      : `<p class="empty">${t("Aucune ligne.")}</p>`;
    if (r.items.length) {
      $("#cprev").onclick = () => { page--; rows(); };
      $("#cnext").onclick = () => { page++; rows(); };
    }
  }
  $("#kind").onchange = () => { page = 1; rows(); };
  rows();
}
