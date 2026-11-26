"use strict";
// Petits graphiques en HTML/CSS, sans bibliothèque.
// Règles suivies : barres fines (≤ 24 px) à bout arrondi, une seule échelle, couleur = identité ou
// état (jamais le rang), textes dans les couleurs de texte, infobulle au survol, et pour chaque
// graphique un bouton « Tableau » qui affiche les mêmes valeurs en clair.

const LEVELS = {
  eleve: { label: t("Élevée"), icon: "▲", cls: "lv-eleve" },
  moyen: { label: t("Moyenne"), icon: "■", cls: "lv-moyen" },
  faible: { label: t("Faible"), icon: "▼", cls: "lv-faible" },
  aucun: { label: t("Non évaluée"), icon: "○", cls: "lv-aucun" },
};
const REVIEWS = {
  a_traiter: { label: t("À traiter"), icon: "●", cls: "rv-a_traiter" },
  vu: { label: t("Vu"), icon: "✓", cls: "rv-vu" },
  faux_positif: { label: t("Faux positif"), icon: "⊘", cls: "rv-faux_positif" },
  aucun: { label: t("Sans suivi"), icon: "○", cls: "rv-aucun" },
};

// --------------------------------------------------------------- infobulle partagée
const tip = document.createElement("div");
tip.className = "tip";
document.body.appendChild(tip);
document.addEventListener("mouseover", (e) => {
  const el = e.target.closest("[data-tip]");
  if (!el) { tip.classList.remove("on"); return; }
  tip.innerHTML = el.dataset.tip;
  tip.classList.add("on");
});
document.addEventListener("mousemove", (e) => {
  if (!tip.classList.contains("on")) return;
  const w = tip.offsetWidth, h = tip.offsetHeight;
  let x = e.clientX + 14, y = e.clientY + 14;
  if (x + w > innerWidth - 8) x = e.clientX - w - 14;
  if (y + h > innerHeight - 8) y = e.clientY - h - 14;
  tip.style.transform = `translate(${x}px, ${y}px)`;
});

const tipText = (label, n, total) => `<b>${esc(label)}</b><br>${fmt(n)}${total ? ` · ${pct(n, total)}` : ""}`;

// --------------------------------------------------------------- carte avec vue tableau
let chartSeq = 0;
function chartCard(title, body, rows, { sub = "", extra = "", id = "" } = {}) {
  const cid = "c" + ++chartSeq;
  const table = rows && rows.length ? `
    <table class="ctable" hidden id="${cid}-t"><thead><tr><th>${esc(rows.head[0])}</th><th class="r">${esc(rows.head[1])}</th></tr></thead>
    <tbody>${rows.map((r) => `<tr><td>${esc(r[0])}</td><td class="r">${fmt(r[1])}</td></tr>`).join("")}</tbody></table>` : "";
  return `<div class="card chart" ${id ? `id="${id}"` : ""}>
    <div class="row chart-head"><h2>${esc(title)}</h2><div class="spacer"></div>
      ${table ? `<button class="link" data-toggle="${cid}" aria-expanded="false">${t("Tableau")}</button>` : ""}</div>
    ${sub ? `<p class="muted chart-sub">${sub}</p>` : ""}
    <div id="${cid}-g">${body}</div>${table}${extra}</div>`;
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-toggle]");
  if (!b) return;
  const id = b.dataset.toggle, t = document.getElementById(id + "-t"), g = document.getElementById(id + "-g");
  const show = t.hidden;
  t.hidden = !show;
  g.hidden = show;
  b.textContent = show ? window.t("Graphique") : window.t("Tableau");
  b.setAttribute("aria-expanded", String(show));
});
const asRows = (items, head, label = (i) => i.name, value = (i) => i.n) => {
  const r = items.map((i) => [label(i), value(i)]);
  r.head = head;
  return r;
};

// --------------------------------------------------------------- barres horizontales
// items : [{name, n, swatch?, cls?, icon?}] ; onClick(item) facultatif
function hbars(items, { total = 0, empty = t("Rien à afficher."), clickable = true, max = null } = {}) {
  if (!items.length) return `<p class="muted">${esc(empty)}</p>`;
  const m = max || Math.max(1, ...items.map((i) => i.n));
  return `<div class="bars">${items.map((i, idx) => `
    <div class="bar ${clickable ? "click" : ""}" data-i="${idx}" data-tip="${esc(tipText(shown(i.name), i.n, total))}">
      <div class="name">${i.swatch ? `<span class="sw" style="background:${esc(i.swatch)}"></span>` : ""}${i.icon ? `<span class="ic ${i.cls || ""}">${i.icon}</span>` : ""}<span class="txt">${esc(shown(i.name))}</span></div>
      <div class="track"><div class="fill ${i.cls || ""}" style="width:${Math.max(i.n ? 1.5 : 0, (100 * i.n) / m)}%"></div></div>
      <div class="n">${fmt(i.n)}</div>
    </div>`).join("")}</div>`;
}
function bindBars(container, items, onClick) {
  if (!container) return;
  container.querySelectorAll(".bar.click").forEach((b) => b.addEventListener("click", () => onClick(items[+b.dataset.i])));
}

// --------------------------------------------------------------- colonnes (une série, une échelle)
function niceMax(v) {
  if (v <= 5) return 5;
  const p = 10 ** Math.floor(Math.log10(v));
  for (const k of [1, 2, 2.5, 5, 10]) if (k * p >= v) return k * p;
  return 10 * p;
}
const compact = (n) => (n >= 10000 ? (n / 1000).toLocaleString(LOCALE, { maximumFractionDigits: 0 }) + " k" : fmt(n));
function columns(items, { height = 150, cls = "", total = 0, labelEvery = 0, empty = t("Rien à afficher.") } = {}) {
  if (!items.length || !items.some((i) => i.n)) return `<p class="muted">${esc(empty)}</p>`;
  const top = niceMax(Math.max(...items.map((i) => i.n)));
  const every = labelEvery || Math.max(1, Math.ceil(items.length / 7));
  const ticks = [top, top / 2, 0];
  return `<div class="cols" style="--h:${height}px">
    <div class="yaxis">${ticks.map((t) => `<span>${compact(t)}</span>`).join("")}</div>
    <div class="plot">
      <div class="grid-lines"><i></i><i></i><i></i></div>
      <div class="colrow">${items.map((i) => `
        <div class="col" data-tip="${esc(tipText(i.name, i.n, total))}">
          <div class="cbar ${i.cls || cls}" style="height:${(100 * i.n) / top}%"></div>
        </div>`).join("")}</div>
      <div class="xlabels">${items.map((i, k) => `<span>${k % every === 0 ? esc(i.short || i.name) : ""}</span>`).join("")}</div>
    </div></div>`;
}

// --------------------------------------------------------------- barre segmentée (un tout, ses parts)
// parts : [{name, n, cls}]
function segbar(parts, { total = null } = {}) {
  const t = total ?? parts.reduce((s, p) => s + p.n, 0);
  if (!t) return `<p class="muted">${window.t("Rien à afficher.")}</p>`;
  return `<div class="seg">${parts.filter((p) => p.n).map((p) => `
      <div class="segpart ${p.cls}" style="flex:${p.n}" data-tip="${esc(tipText(p.name, p.n, t))}"></div>`).join("")}</div>
    <div class="legend">${parts.map((p) => `
      <span class="lg"><span class="sw ${p.cls}"></span>${p.icon ? `<span class="ic ${p.cls}">${p.icon}</span>` : ""}${esc(p.name)} <b>${fmt(p.n)}</b> <span class="muted">${pct(p.n, t)}</span></span>`).join("")}</div>`;
}

// --------------------------------------------------------------- barres à deux séries (comparaison)
function pairbars(items, { a = t("Avant"), b = t("Après"), ka = "a", kb = "b", clsA = "s1", clsB = "s2" } = {}) {
  if (!items.length) return `<p class="muted">${t("Rien à afficher.")}</p>`;
  const m = Math.max(1, ...items.flatMap((i) => [i[ka], i[kb]]));
  return `<div class="legend" style="margin:0 0 10px"><span class="lg"><span class="sw ${clsA}"></span>${esc(a)}</span>
      <span class="lg"><span class="sw ${clsB}"></span>${esc(b)}</span></div>
    <div class="bars">${items.map((i) => `
    <div class="bar pair" data-tip="${esc(t("<b>{name}</b><br>{a} : {na}<br>{b} : {nb}", { name: esc(i.name), a: esc(a), na: fmt(i[ka]), b: esc(b), nb: fmt(i[kb]) }))}">
      <div class="name"><span class="txt">${esc(shown(i.name))}</span></div>
      <div class="pairs">
        <div class="track"><div class="fill ${clsA}" style="width:${Math.max(i[ka] ? 1.5 : 0, (100 * i[ka]) / m)}%"></div></div>
        <div class="track"><div class="fill ${clsB}" style="width:${Math.max(i[kb] ? 1.5 : 0, (100 * i[kb]) / m)}%"></div></div>
      </div>
      <div class="n">${fmt(i[ka])}<br>${fmt(i[kb])}</div>
    </div>`).join("")}</div>`;
}

// --------------------------------------------------------------- petit rendu Markdown (synthèse Claude)
function markdown(md) {
  const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\*(.+?)\*/g, "<i>$1</i>").replace(/`(.+?)`/g, "<code>$1</code>");
  const out = [];
  let list = null;
  const close = () => { if (list) { out.push(`</${list}>`); list = null; } };
  for (const raw of md.split("\n")) {
    const line = raw.trimEnd();
    let m;
    if ((m = line.match(/^(#{1,4})\s+(.*)$/))) { close(); const l = Math.min(4, m[1].length + 1); out.push(`<h${l}>${inline(m[2])}</h${l}>`); }
    else if ((m = line.match(/^\s*[-*]\s+(.*)$/))) { if (list !== "ul") { close(); out.push("<ul>"); list = "ul"; } out.push(`<li>${inline(m[1])}</li>`); }
    else if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) { if (list !== "ol") { close(); out.push("<ol>"); list = "ol"; } out.push(`<li>${inline(m[1])}</li>`); }
    else if (!line.trim()) close();
    else { close(); out.push(`<p>${inline(line)}</p>`); }
  }
  close();
  return out.join("");
}

// --------------------------------------------------------------- fenêtre modale
function modal(html, { wide = false } = {}) {
  const wrap = document.createElement("div");
  wrap.className = "modal-bg";
  wrap.innerHTML = `<div class="modal ${wide ? "wide" : ""}" role="dialog" aria-modal="true">${html}</div>`;
  document.body.appendChild(wrap);
  const close = () => wrap.remove();
  wrap.addEventListener("click", (e) => { if (e.target === wrap || e.target.closest("[data-close]")) close(); });
  document.addEventListener("keydown", function k(e) { if (e.key === "Escape") { close(); document.removeEventListener("keydown", k); } });
  return { el: wrap.firstElementChild, close };
}
