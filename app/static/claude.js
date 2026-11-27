"use strict";
// Assistant Claude (tableau de bord) et page Configuration.

const AI_ACTIONS = {
  keywords: { title: "Suggérer des mots-clés", desc: "Claude lit les noms des dossiers et fichiers que vos listes n'ont PAS détectés et propose les mots manquants : variantes, anglais, abréviations, synonymes." },
  false_pos: { title: "Repérer les faux positifs", desc: "Claude relit un échantillon des lignes détectées par chaque mot-clé (et celles que vous avez marquées « faux positif ») et propose des corrections." },
  levels: { title: "Évaluer la sensibilité", desc: "Claude classe chaque dossier concerné en sensibilité élevée, moyenne ou faible. Le score de risque et l'export Excel en tiennent compte." },
  lines: { title: "Classer les lignes ambiguës", desc: "Claude propose une sensibilité et une catégorie RGPD aux lignes que le classement automatique n'a pas su trancher (sans niveau, ou repérées seulement par un nom de personne). Vous validez ligne par ligne." },
  summary: { title: "Rédiger la synthèse", desc: "Claude rédige une synthèse de l'audit pour un responsable, à partir des seuls chiffres du tableau de bord." },
};
const money = (v) => (LANG === "fr"
  ? (v < 0.01 ? "< 0,01 $" : v.toLocaleString(LOCALE, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " $")
  : (v < 0.01 ? "< $0.01" : "$" + v.toLocaleString(LOCALE, { minimumFractionDigits: 2, maximumFractionDigits: 2 })));

function renderAi(root, a, cfg, runs, refresh) {
  const token = navToken;
  root.innerHTML = `<div class="ai-grid">${Object.entries(AI_ACTIONS).map(([k, v]) => `
    <div class="card ai-card" data-kind="${k}">
      <h3>${t(v.title)}</h3><p>${t(v.desc)}</p>
      ${k === "summary" ? `<label class="muted" style="font-size:13px;display:flex;gap:6px;align-items:flex-start"><input type="checkbox" class="incl" style="margin-top:2px"> <span>${t("inclure les noms des 10 dossiers les plus touchés")}</span></label>` : ""}
      <div class="state"></div>
      <div class="acts"><button class="primary go" ${cfg.has_key ? "" : `disabled title='${t("Ajoutez une clé API dans Configuration")}'`}>${t("Lancer")}</button><button class="see" hidden>${t("Voir le résultat")}</button></div>
    </div>`).join("")}</div>`;
  const cards = Object.fromEntries([...root.querySelectorAll(".ai-card")].map((c) => [c.dataset.kind, c]));

  function paint(kind, run) {
    const c = cards[kind];
    const stEl = c.querySelector(".state"), see = c.querySelector(".see"), go = c.querySelector(".go");
    see.hidden = !(run && run.status === "done");
    go.disabled = !cfg.has_key || (run && run.status === "running");
    if (!run) { stEl.innerHTML = `<span class="muted">${t("Jamais lancé sur cette analyse.")}</span>`; return; }
    if (run.status === "running") stEl.innerHTML = `<span class="spinner"></span> ${esc(run.progress || t("En cours…"))}`;
    else if (run.status === "error") stEl.innerHTML = `<span style="color:var(--bad)">${t("Échec : {err}", { err: esc(run.error) })}</span>`;
    else stEl.innerHTML = `<span class="muted">${t("Fait le {date}", { date: esc(run.created) })} · ${money(run.cost)}${aiShort(kind, run.result)}</span>`;
  }
  async function follow(kind, rid, openWhenDone) {
    let run = await api(`/api/ai/runs/${rid}`);
    while (run.status === "running" && token === navToken) {
      paint(kind, run);
      await sleep(1500);
      run = await api(`/api/ai/runs/${rid}`);
    }
    if (token !== navToken) return;
    runs[kind] = run;
    paint(kind, run);
    if (run.status === "done" && openWhenDone) {
      if (kind === "levels") { toast(t("Sensibilité évaluée : tableau de bord mis à jour")); refresh(); }
      else if (kind === "lines") showResult(kind, run, a, refresh);
      else showResult(kind, run, a, refresh);
    } else if (run.status === "error" && openWhenDone) toast(run.error);
  }
  for (const [kind, c] of Object.entries(cards)) {
    paint(kind, runs[kind]);
    if (runs[kind] && runs[kind].status === "running") follow(kind, runs[kind].id, false);
    c.querySelector(".see").onclick = () => showResult(kind, runs[kind], a, refresh);
    c.querySelector(".go").onclick = async () => {
      const incl = !!(c.querySelector(".incl") && c.querySelector(".incl").checked);
      let pv;
      try { pv = await api(`/api/analyses/${a.id}/ai/${kind}/preview?include_folders=${incl}`); } catch (e) { toast(e.message); return; }
      const m = modal(`<h2>${t("{title} : ce qui sera envoyé à Claude", { title: t(AI_ACTIONS[kind].title) })}</h2>
        <p>${esc(pv.what)}</p>
        <p class="muted"><b>${t("Pas envoyé :")}</b> ${esc(pv.not_sent)}</p>
        ${pv.mask && (pv.mask.terms || pv.mask.personal) ? `<p class="muted"><b>${t("Masqué :")}</b> ${pv.mask.terms ? t("{n} terme(s) de vos listes", { n: fmt(pv.mask.terms) }) : ""}${pv.mask.terms && pv.mask.personal ? t(" et ") : ""}${pv.mask.personal ? t("les noms de personnes et numéros repérés") : ""}${t(", remplacés par [[T1]], [[T2]]…")} ${pv.mask.in_sample ? t("({n} dans l'aperçu ci-dessous)", { n: fmt(pv.mask.in_sample) }) : t("(aucun dans l'aperçu ci-dessous)")}. <a href="#/config" data-close>${t("Modifier la liste")}</a></p>`
          : `<p class="muted">${t("Aucun terme masqué. Vous pouvez en ajouter dans <a href=\"#/config\" data-close>Configuration</a> (« Termes à ne jamais envoyer à Claude »).")}</p>`}
        <p class="muted" style="margin-bottom:6px">${t("Aperçu :")}</p>
        <div class="sample">${pv.sample.map(esc).join("\n")}${pv.n_items > pv.sample.length ? "\n…" : ""}</div>
        ${kind === "lines" ? `<label class="row" style="margin-top:12px">${t("Lignes envoyées au plus :")}
          <select id="pv-limit">${[200, 500, 1000, 2000, 5000].map((n) => `<option value="${n}" ${n === 500 ? "selected" : ""}>${fmt(n)}</option>`).join("")}</select>
          <span class="muted">${t("({n} lignes ambiguës)", { n: fmt(pv.n_items) })}</span></label>` : ""}
        ${kind === "levels" || kind === "lines" ? `<label class="row" style="margin-top:10px;align-items:flex-start"><input type="checkbox" id="pv-batch">
          <span>${t("<b>Mode économique</b> : moitié prix, envoi en lot différé chez Anthropic. Réponse en quelques minutes en général (24 h au plus) ; vous pouvez fermer la page, et l'attente reprend si le serveur redémarre.")}</span></label>` : ""}
        <p class="muted" style="margin-top:12px">${t("Coût estimé : <b id=\"pv-cost\">{cost}</b> (≈ {tokens} jetons envoyés). Déjà dépensé aujourd'hui : {spent} sur {limit}.", { cost: money(pv.cost), tokens: fmt(pv.tokens_in), spent: money(cfg.spent_today), limit: money(cfg.daily_limit) })}
          ${t("Les consignes communes à plusieurs envois sont mises en cache (relues à prix réduit). Les données partent chez Anthropic (États-Unis) via votre clé API.")}</p>
        <div class="acts"><button data-close>${t("Annuler")}</button><button class="primary" id="send">${t("Envoyer à Claude")}</button></div>`, { wide: true });
      const recost = () => {
        const batch = m.el.querySelector("#pv-batch") && m.el.querySelector("#pv-batch").checked;
        const lim = m.el.querySelector("#pv-limit") ? +m.el.querySelector("#pv-limit").value : 0;
        const base = kind === "lines" ? pv.per_item * Math.min(lim, pv.n_items) : pv.cost;
        m.el.querySelector("#pv-cost").textContent = money(base * (batch ? 0.5 : 1));
      };
      m.el.querySelectorAll("#pv-batch, #pv-limit").forEach((x) => (x.onchange = recost));
      if (kind === "lines") recost();
      if (kind === "lines" && !pv.n_items) {
        const s = m.el.querySelector("#send");
        s.disabled = true;
        s.title = t("Aucune ligne ambiguë : toutes les lignes détectées ont déjà une sensibilité");
      }
      m.el.querySelector("#send").onclick = async () => {
        const opts = { include_folders: incl, batch: !!(m.el.querySelector("#pv-batch") && m.el.querySelector("#pv-batch").checked) };
        if (m.el.querySelector("#pv-limit")) opts.limit = +m.el.querySelector("#pv-limit").value;
        m.close();
        try {
          const r = await api(`/api/analyses/${a.id}/ai/${kind}`, jsonOpts("POST", opts));
          paint(kind, { status: "running", progress: t("Envoi…") });
          follow(kind, r.id, true);
        } catch (e) { toast(e.message); }
      };
    };
  }
}

function aiShort(kind, res) {
  if (!res) return "";
  if (kind === "keywords") return " · " + t("{n} suggestion(s)", { n: res.suggestions.length });
  if (kind === "false_pos") return " · " + t("{n} correction(s) proposée(s)", { n: res.suggestions.length });
  if (kind === "levels") return " · " + t("{n} dossier(s) évalué(s)", { n: fmt(res.rated) });
  if (kind === "lines") return " · " + t("{n} ligne(s) classée(s) sur {sent}", { n: fmt(res.items.length), sent: fmt(res.sent) });
  return "";
}

const MODE_OPTS = (m) => Object.entries(MODES).map(([k, l]) => `<option value="${k}" ${k === m ? "selected" : ""}>${t(l)}</option>`).join("");

async function afterKeywordChange(a, refresh, msg) {
  if (confirm(`${msg}\n\n${t("Relancer l'analyse maintenant avec les nouveaux mots-clés ?")}`)) {
    await api(`/api/analyses/${a.id}/rerun`, { method: "POST" });
    dashboard(a.id);
  } else refresh();
}

function showResult(kind, run, a, refresh) {
  const res = run.result;
  if (kind === "summary") {
    const m = modal(`<div class="row"><h2>${t("Synthèse de l'audit")}</h2><div class="spacer"></div>
        <button id="copy">${t("Copier")}</button><a class="btn" id="dl" download="${t("synthese")}-${esc(a.filename.replace(/\.[^.]+$/, ""))}.md">${t("Télécharger (.md)")}</a></div>
      <p class="muted">${res.include_folders
        ? t("Rédigée par Claude le {date} à partir des chiffres du tableau de bord et des 10 dossiers les plus touchés. À relire avant diffusion.", { date: esc(run.created) })
        : t("Rédigée par Claude le {date} à partir des chiffres du tableau de bord. À relire avant diffusion.", { date: esc(run.created) })}</p>
      <div class="md">${markdown(res.markdown)}</div>
      <div class="acts"><button data-close>${t("Fermer")}</button></div>`, { wide: true });
    m.el.querySelector("#dl").href = URL.createObjectURL(new Blob([res.markdown], { type: "text/markdown" }));
    m.el.querySelector("#copy").onclick = async () => { await navigator.clipboard.writeText(res.markdown); toast(t("Synthèse copiée")); };
    return;
  }
  if (kind === "levels") { levelsModal(a.id, refresh); return; }
  if (kind === "lines") { linesModal(res, a, refresh); return; }
  if (kind === "keywords") {
    const s = res.suggestions;
    const m = modal(`<h2>${t("Mots-clés suggérés par Claude")}</h2>
      <p class="muted">${t("« Lignes en plus » = lignes de ce fichier, aujourd'hui non détectées, que le mot attraperait (calculé sur le fichier, pas estimé). Vérifiez les exemples avant d'ajouter.")}</p>
      ${s.length ? `<div class="scroll-x" style="max-height:62vh;overflow:auto"><table><thead><tr><th></th><th>${t("Mot")}</th><th>${t("Recherche")}</th><th>${t("Groupe")}</th><th>${t("Lignes en plus")}</th><th>${t("Exemples réels / raison")}</th></tr></thead>
      <tbody>${s.map((x, i) => `<tr>
        <td><input type="checkbox" data-i="${i}" ${x.would_detect ? "checked" : ""}></td>
        <td><input type="text" class="t" value="${esc(x.term)}" style="width:140px"></td>
        <td><select class="m">${MODE_OPTS(x.mode)}</select></td>
        <td><input type="text" class="g" value="${esc(x.group)}" style="width:110px"></td>
        <td><b>${fmt(x.would_detect)}</b></td>
        <td style="white-space:normal"><div class="examples">${x.examples.map(esc).join("<br>") || t("aucun exemple dans ce fichier")}</div><div class="muted" style="font-size:12px;margin-top:3px">${esc(x.reason)}</div></td></tr>`).join("")}</tbody></table></div>`
        : `<p class="empty">${t("Claude n'a rien trouvé à ajouter.")}</p>`}
      <div class="acts"><button data-close>${t("Fermer")}</button>${s.length ? `<button class="primary" id="apply">${t("Ajouter les mots cochés")}</button>` : ""}</div>`, { wide: true });
    if (!s.length) return;
    m.el.querySelector("#apply").onclick = async () => {
      const kw = await api("/api/keywords");
      const have = new Set(kw.pos.map((k) => k.term.toLowerCase()));
      let n = 0;
      m.el.querySelectorAll("tbody tr").forEach((tr) => {
        if (!tr.querySelector("input[type=checkbox]").checked) return;
        const term = tr.querySelector(".t").value.trim();
        if (!term || have.has(term.toLowerCase())) return;
        kw.pos.push({ term, mode: tr.querySelector(".m").value, group: tr.querySelector(".g").value.trim(), color: "#FFFF00" });
        have.add(term.toLowerCase());
        n++;
      });
      if (!n) { toast(t("Aucun mot coché")); return; }
      await api("/api/keywords", jsonOpts("PUT", kw));
      m.close();
      afterKeywordChange(a, refresh, t("{n} mot(s) ajouté(s) aux mots-clés positifs.", { n }));
    };
    return;
  }
  // faux positifs
  const label = (x) => x.action === "add_negative" ? t("Ajouter <b>{v}</b> aux mots négatifs", { v: esc(x.value) })
    : x.action === "change_mode" ? t("Passer <b>{k}</b> en « {mode} »", { k: esc(x.keyword), mode: esc(MODES[x.value] ? t(MODES[x.value]) : x.value) })
      : t("Retirer le mot-clé <b>{k}</b>", { k: esc(x.keyword) });
  const m = modal(`<h2>${t("Faux positifs : avis de Claude")}</h2>
    <p class="muted">${t("Estimations faites sur un échantillon de {what}. « Lignes retirées » est calculé sur toutes les lignes détectées du fichier.", { what: run.result.keywords.length ? t("12 chemins au plus par mot-clé") : t("chemins") })}</p>
    <h3 style="margin:14px 0 6px">${t("Par mot-clé")}</h3>
    <div class="scroll-x" style="max-height:30vh;overflow:auto"><table><thead><tr><th>${t("Mot-clé")}</th><th>${t("Lignes")}</th><th>${t("Verdict")}</th><th>${t("Faux positifs estimés")}</th><th>${t("Commentaire")}</th></tr></thead>
    <tbody>${res.keywords.sort((x, y) => y.false_positive_pct - x.false_positive_pct).map((v) => `<tr><td><b>${esc(v.keyword)}</b></td><td class="small">${fmt(v.n)}</td>
      <td><span class="verdict ${v.verdict}">${t({ fiable: "✓ Fiable", a_surveiller: "! À surveiller", problematique: "✕ Problématique" }[v.verdict])}</span></td>
      <td>${t("{n} %", { n: v.false_positive_pct })}</td><td class="small" style="white-space:normal">${esc(v.comment)}</td></tr>`).join("")}</tbody></table></div>
    <h3 style="margin:16px 0 6px">${t("Corrections proposées")}</h3>
    ${res.suggestions.length ? `<div class="scroll-x" style="max-height:34vh;overflow:auto"><table><thead><tr><th></th><th>${t("Correction")}</th><th>${t("Lignes retirées")}</th><th>${t("Exemples retirés / raison")}</th></tr></thead>
    <tbody>${res.suggestions.map((x, i) => `<tr><td><input type="checkbox" data-i="${i}" checked></td><td>${label(x)}</td><td><b>${fmt(x.would_remove)}</b></td>
      <td style="white-space:normal"><div class="examples">${(x.examples || []).map(esc).join("<br>")}</div><div class="muted" style="font-size:12px;margin-top:3px">${esc(x.reason)}</div></td></tr>`).join("")}</tbody></table></div>`
      : `<p class="muted">${t("Aucune correction proposée.")}</p>`}
    <div class="acts"><button data-close>${t("Fermer")}</button>${res.suggestions.length ? `<button class="primary" id="apply">${t("Appliquer les corrections cochées")}</button>` : ""}</div>`, { wide: true });
  if (!res.suggestions.length) return;
  m.el.querySelector("#apply").onclick = async () => {
    const kw = await api("/api/keywords");
    let n = 0;
    m.el.querySelectorAll("input[type=checkbox][data-i]").forEach((cb) => {
      if (!cb.checked) return;
      const x = res.suggestions[+cb.dataset.i];
      if (x.action === "add_negative" && !kw.neg.some((k) => k.term.toLowerCase() === x.value.toLowerCase())) {
        kw.neg.push({ term: x.value, mode: "debut", color: "#DDDDDD", group: "" }); n++;
      } else if (x.action === "change_mode") {
        const k = kw.pos.find((k) => k.term === x.keyword);
        if (k) { k.mode = x.value; n++; }
      } else if (x.action === "remove_keyword") {
        const before = kw.pos.length;
        kw.pos = kw.pos.filter((k) => k.term !== x.keyword);
        n += before - kw.pos.length;
      }
    });
    if (!n) { toast(t("Rien à appliquer")); return; }
    await api("/api/keywords", jsonOpts("PUT", kw));
    m.close();
    afterKeywordChange(a, refresh, t("{n} correction(s) appliquée(s) aux mots-clés.", { n }));
  };
}

// ------------------------------------------------------------------ page Configuration

async function configPage() {
  if (!canClaude() && !isAdmin()) {
    view.innerHTML = `
      <h1>${t("Configuration")}</h1>
      <div class="card cfg" id="lang-card" style="margin-bottom:16px">
        <h2>Langue / Language</h2>
        <div class="row"><select id="lang-sel" aria-label="Langue / Language"><option value="en" ${LANG === "en" ? "selected" : ""}>English</option><option value="fr" ${LANG === "fr" ? "selected" : ""}>Français</option></select>
        <span class="muted">${t("Interface, aide, rapports et exports.")}</span></div>
      </div>
      <p class="muted">${t("L'assistant Claude n'est pas activé pour votre compte. Demandez-le à l'administrateur si besoin.")}</p>`;
    return;
  }
  const [cfg, runs] = await Promise.all([api("/api/config/ai"), api("/api/ai/runs?limit=100")]);
  view.innerHTML = `
    <h1>${t("Configuration")}</h1>
    <p class="sub">${t("Réglages de l'assistant Claude. La clé est gardée dans la base de données de l'appli, sur ce serveur, et n'est jamais réaffichée.")}</p>
    <div class="card cfg" id="lang-card" style="margin-bottom:16px">
      <h2>Langue / Language</h2>
      <div class="row"><select id="lang-sel" aria-label="Langue / Language"><option value="en" ${LANG === "en" ? "selected" : ""}>English</option><option value="fr" ${LANG === "fr" ? "selected" : ""}>Français</option></select>
      <span class="muted">${t("Interface, aide, rapports, exports et réponses de Claude.")}</span></div>
    </div>
    <div class="grid g2">
      <div class="card cfg">
        <h2>${t("Clé API Claude")}</h2>
        <p class="help">${t("À créer sur <a href=\"https://platform.claude.com/settings/keys\" target=\"_blank\" rel=\"noopener\">platform.claude.com</a> (Paramètres → Clés API). Elle commence par <code>sk-ant-</code>. Les appels sont facturés sur ce compte.")}</p>
        <label class="f" for="key">${t("Clé")} ${cfg.has_key ? `<span class="muted" style="font-weight:400">${t("(enregistrée : {hint})", { hint: esc(cfg.key_hint) })}</span>` : ""}</label>
        <input type="password" id="key" autocomplete="off" placeholder="${cfg.has_key ? t("Laisser vide pour garder la clé actuelle") : "sk-ant-…"}">
        <div class="row" style="margin-top:10px">
          <button id="test" ${cfg.has_key ? "" : "disabled"}>${t("Tester la connexion")}</button>
          ${cfg.has_key ? `<button class="danger" id="forget">${t("Effacer la clé")}</button>` : ""}
          <span id="test-res" class="muted"></span>
        </div>
        <label class="f" for="model">${t("Modèle")}</label>
        <select id="model">${cfg.models.map((m) => `<option value="${m.id}" ${m.id === cfg.model ? "selected" : ""}>${esc(m.label)} — ${t("{a} $ / {b} $ par million de jetons", { a: m.price[0], b: m.price[1] })}</option>`).join("")}</select>
        <p class="help">${t("Opus donne les meilleures suggestions. Haiku coûte environ 40 fois moins cher, avec des réponses moins fines.")}</p>
        <label class="f" for="effort">${t("Effort de réflexion")}</label>
        <select id="effort">${[["low", "Faible (rapide, économique)"], ["medium", "Moyen (conseillé)"], ["high", "Élevé (plus soigné, plus cher)"]].map(([k, l]) => `<option value="${k}" ${k === cfg.effort ? "selected" : ""}>${t(l)}</option>`).join("")}</select>
        <label class="f" for="limit">${t("Limite de dépense par jour ($)")}</label>
        <input type="number" id="limit" min="0" step="0.5" value="${cfg.daily_limit}">
        <p class="help">${t("Au-delà, les actions Claude sont bloquées jusqu'au lendemain. Dépensé aujourd'hui : {today} · ce mois-ci : {month}.", { today: money(cfg.spent_today), month: money(cfg.spent_month) })}</p>
        <label class="f" for="ctx">${t("Contexte de votre organisation (facultatif)")}</label>
        <textarea id="ctx" placeholder="${t("ex. Mairie de 40 agents ; « CA » = conseil d'administration ; les dossiers « Archives » sont en lecture seule.")}">${esc(cfg.context)}</textarea>
        <p class="help">${t("Envoyé à Claude avec chaque demande pour mieux juger ce qui est sensible chez vous.")}</p>
        <label class="f" for="mask">${t("Termes à ne jamais envoyer à Claude (un par ligne)")}</label>
        <textarea id="mask" placeholder="${t("ex. nom de l'organisation, d'un client, d'une personne, d'un projet confidentiel")}">${esc((cfg.mask_terms || []).join("\n"))}</textarea>
        <p class="help">${t("Remplacés par des repères [[T1]], [[T2]]… dans tout ce qui part (chemins, dossiers, mots-clés, contexte, question), puis remis en clair dans les réponses, sur le serveur. Majuscules, accents et séparateurs ignorés : « CHU Nice » masque aussi « chu_nice ». Valable pour tous les espaces ; chaque espace peut ajouter les siens (page Espaces).")}</p>
        <label class="row" style="align-items:flex-start;margin-top:8px"><input type="checkbox" id="mask-perso" ${cfg.mask_personal ? "checked" : ""}>
          <span>${t("Masquer aussi les noms de personnes et numéros repérés")}<br><span class="muted" style="font-size:13px">${t("Noms (prénom de la liste Insee + nom), n° sécu, IBAN, carte, passeport, date de naissance, e-mail, téléphone, plaque : même s'ils ne sont pas dans la liste.")}</span></span></label>
        <div class="row" style="margin-top:16px"><button class="primary" id="save">${t("Enregistrer")}</button></div>
      </div>
      <div class="card">
        <h2>${t("Ce qui est envoyé à Claude")}</h2>
        <ul class="muted" style="padding-left:18px;font-size:14px">
          <li>${t("Rien n'est envoyé sans clic : chaque action montre d'abord un aperçu de ce qui partira et une estimation du coût.")}</li>
          <li>${t("Seuls des noms de dossiers ou de fichiers (ou des chiffres pour la synthèse) sont envoyés. Jamais les autres colonnes : propriétaires, droits, dates.")}</li>
          <li>${t("Claude propose, vous décidez : aucune suggestion n'est appliquée sans votre accord.")}</li>
          <li>${t("Les termes de la liste « à ne jamais envoyer » (et ceux de l'espace) sont remplacés par des repères avant l'envoi ; l'aperçu les montre déjà masqués.")}</li>
          <li>${t("Les données passent par l'API d'Anthropic avec votre clé. Vérifiez que c'est compatible avec vos obligations (RGPD, contrat client) si les chemins contiennent des noms de personnes.")}</li>
        </ul>
        <h2 style="margin-top:20px">${t("Journal des appels")}</h2>
        ${runs.length ? `<div class="scroll-x" style="max-height:420px;overflow:auto"><table><thead><tr><th>${t("Date")}</th><th>${t("Action")}</th><th>${t("Analyse")}</th><th>${t("Modèle")}</th><th>${t("Jetons")}</th><th>${t("Coût")}</th></tr></thead>
        <tbody>${runs.map((r) => `<tr><td class="small">${esc(r.created)}</td><td>${esc(r.label)}${r.status === "error" ? ` <span title="${esc(r.error)}" style="color:var(--bad)">${t("échec")}</span>` : r.status === "running" ? ' <span class="spinner"></span>' : ""}</td>
          <td class="small">${r.analysis_id ? `<a href="#/a/${r.analysis_id}">${esc(r.filename || "#" + r.analysis_id)}</a>` : ""}</td><td class="small">${esc(r.model)}</td>
          <td class="small">${fmt(r.input_tokens)} + ${fmt(r.output_tokens)}</td><td class="small">${money(r.cost)}</td></tr>`).join("")}</tbody></table></div>`
          : `<p class="muted">${t("Aucun appel pour l'instant.")}</p>`}
      </div>
    </div>`;
  const body = () => ({ model: $("#model").value, effort: $("#effort").value, daily_limit: parseFloat($("#limit").value || "0"), context: $("#ctx").value,
    mask_terms: $("#mask").value.split("\n").map((s) => s.trim()).filter(Boolean), mask_personal: $("#mask-perso").checked });
  $("#lang-sel").onchange = async (e) => {
    try { await api("/api/lang", jsonOpts("PUT", { lang: e.target.value })); location.reload(); } catch (err) { toast(err.message); }
  };
  $("#save").onclick = async () => {
    const b = body();
    if ($("#key").value.trim()) b.key = $("#key").value.trim();
    try { await api("/api/config/ai", jsonOpts("PUT", b)); toast(t("Configuration enregistrée")); configPage(); } catch (e) { toast(e.message); }
  };
  if ($("#forget")) $("#forget").onclick = async () => {
    if (!confirm(t("Effacer la clé API ? Les actions Claude seront désactivées."))) return;
    await api("/api/config/ai", jsonOpts("PUT", { ...body(), key: "" }));
    toast(t("Clé effacée"));
    configPage();
  };
  $("#test").onclick = async () => {
    $("#test").disabled = true;
    $("#test-res").innerHTML = `<span class="spinner"></span> ${t("Appel en cours…")}`;
    try {
      const r = await api("/api/config/ai/test", { method: "POST" });
      $("#test-res").innerHTML = `<span style="color:var(--ok)">${t("✓ Connexion réussie")}</span> · ${esc(r.model)} · ${LANG === "fr" ? String(r.seconds).replace(".", ",") : String(r.seconds)} s · ${money(r.cost)}`;
    } catch (e) { $("#test-res").innerHTML = `<span style="color:var(--bad)">✕ ${esc(e.message)}</span>`; }
    $("#test").disabled = false;
  };
}

// Lignes ambiguës : propositions de Claude à valider (niveau et catégorie modifiables avant validation)
function linesModal(res, a, refresh) {
  const items = res.items;
  const m = modal(`<h2>${t("Lignes ambiguës : propositions de Claude")}</h2>
    <p class="muted">${t("{n} ligne(s) classée(s) sur {sent} envoyée(s) ({total} lignes ambiguës dans l'analyse).", { n: fmt(items.length), sent: fmt(res.sent), total: fmt(res.total) })}
      ${t("Les lignes validées gardent ce classement dans tout l'espace, même après une relance ou dans une nouvelle analyse du même partage ; il compte avant celui du dossier et des mots-clés.")}</p>
    <div class="row" style="margin:8px 0">${t("Afficher :")}
      <select id="ln-f"><option value="">${t("tout")}</option>${["eleve", "moyen", "faible"].map((k) => `<option value="${k}">${t(LEVEL_TXT[k])} (${fmt(items.filter((x) => x.level === k).length)})</option>`).join("")}</select>
      <button class="link" id="ln-all">${t("tout cocher")}</button><button class="link" id="ln-none">${t("tout décocher")}</button><div class="spacer"></div>
      <button class="link danger" id="ln-clear" title="${t("Les lignes de cette analyse reprennent le classement des mots-clés et des dossiers")}">${t("Retirer les classements déjà validés…")}</button></div>
    <div class="scroll-x" style="max-height:58vh;overflow:auto"><table><thead><tr><th></th><th>${t("Chemin")}</th><th>${t("Sensibilité")}</th><th>${t("Catégorie")}</th><th>${t("Raison")}</th></tr></thead>
    <tbody>${items.map((x, i) => `<tr data-i="${i}" data-lv="${x.level}"><td><input type="checkbox" class="ck" checked></td>
      <td><div class="path">${esc(x.path)}</div><div>${x.keywords.map((k) => `<span class="tag">${esc(k)}</span>`).join("")}</div></td>
      <td>${levelSel(x.level)}</td><td>${catSel(x.cat)}</td><td class="small" style="white-space:normal;min-width:200px">${esc(x.reason)}</td></tr>`).join("")}</tbody></table></div>
    <div class="acts"><button data-close>${t("Fermer")}</button><button class="primary" id="ln-go">${t("Valider les lignes cochées")}</button></div>`, { wide: true });
  const rows = [...m.el.querySelectorAll("tbody tr")];
  m.el.querySelector("#ln-f").onchange = (e) => rows.forEach((tr) => (tr.hidden = !!e.target.value && tr.dataset.lv !== e.target.value));
  m.el.querySelector("#ln-all").onclick = () => rows.forEach((tr) => { if (!tr.hidden) tr.querySelector(".ck").checked = true; });
  m.el.querySelector("#ln-none").onclick = () => rows.forEach((tr) => { if (!tr.hidden) tr.querySelector(".ck").checked = false; });
  m.el.querySelector("#ln-clear").onclick = async () => {
    if (!confirm(t("Retirer tous les classements de lignes déjà validés pour les chemins de cette analyse ?"))) return;
    const r = await api(`/api/analyses/${a.id}/line-classes`, { method: "DELETE" });
    toast(t("{n} classement(s) retiré(s)", { n: fmt(r.n) }));
  };
  m.el.querySelector("#ln-go").onclick = async () => {
    const body = rows.filter((tr) => tr.querySelector(".ck").checked).map((tr) => {
      const x = items[+tr.dataset.i];
      return { path: x.path, level: tr.querySelector(".lvl").value, cat: tr.querySelector(".cat").value, reason: x.reason };
    });
    if (!body.length) { toast(t("Aucune ligne cochée")); return; }
    try {
      const r = await api(`/api/analyses/${a.id}/line-classes`, jsonOpts("PUT", { items: body }));
      m.close();
      toast(t("{n} ligne(s) classée(s) : sensibilité, catégories et score mis à jour", { n: fmt(r.n) }));
      refresh();
    } catch (e) { toast(e.message); }
  };
}
