"use strict";
// Connexion, compte personnel et équipe (administrateur).

let USER = null;
const isAdmin = () => USER && USER.role === "admin";
const canClaude = () => !!(USER && USER.claude);  // accès à Claude, activé compte par compte (1.9)

async function loadUser() {
  try {
    USER = (await api("/api/auth/me")).user;
  } catch (e) {
    if (e.status === 401) { showLogin(); return false; }
    document.body.innerHTML = `<main><div class="notice bad">${esc(e.message)}</div></main>`;
    return false;
  }
  const pick = $("#user-pick");
  pick.textContent = USER.name || USER.email;
  pick.title = t("Mon compte");
  pick.hidden = false;
  $("#nav-team").hidden = !isAdmin();
  return true;
}

function showLogin() {
  if (document.body.dataset.login) return;
  document.body.dataset.login = "1";
  document.body.innerHTML = `
    <main class="login">
      <form class="card" id="login-form">
        <div class="brand">${LANG === "fr" ? "Repérage <span>mots-clés</span>" : "Keyword <span>finder</span>"}</div>
        <h1>${t("Connexion")}</h1>
        <label class="f" for="lg-email">${t("Adresse e-mail")}</label>
        <input type="email" id="lg-email" autocomplete="username" required>
        <label class="f" for="lg-pw">${t("Mot de passe")}</label>
        <input type="password" id="lg-pw" autocomplete="current-password" required>
        <button class="primary" type="submit" style="margin-top:14px;width:100%">${t("Se connecter")}</button>
        <p class="muted" id="lg-err" role="alert"></p>
        <p class="help">${t("Pas de compte ? Demandez-le à l'administrateur de l'outil.")}</p>
      </form>
      <div class="toast" id="toast"></div>
    </main>`;
  $("#lg-email").focus();
  $("#login-form").onsubmit = async (ev) => {
    ev.preventDefault();
    $("#lg-err").textContent = "";
    try {
      await api("/api/auth/login", jsonOpts("POST", { email: $("#lg-email").value, password: $("#lg-pw").value }));
      location.reload();
    } catch (e) { $("#lg-err").textContent = e.message; }
  };
}

// ------------------------------------------------------------------ mon compte

async function accountPage() {
  view.innerHTML = `
    <h1>${t("Mon compte")}</h1>
    <p class="sub">${esc(USER.email)} · ${USER.role === "admin" ? t("Administrateur") : t("Membre")}</p>
    <div class="grid g2">
      <form class="card cfg" id="pw-form">
        <h2>${t("Changer de mot de passe")}</h2>
        <label class="f" for="pw-cur">${t("Mot de passe actuel")}</label>
        <input type="password" id="pw-cur" autocomplete="current-password" required>
        <label class="f" for="pw-new">${t("Nouveau mot de passe")}</label>
        <input type="password" id="pw-new" autocomplete="new-password" minlength="10" required>
        <p class="help">${t("Au moins 10 caractères. Vos autres sessions ouvertes seront fermées.")}</p>
        <button class="primary" type="submit">${t("Enregistrer")}</button>
      </form>
      <div class="card cfg">
        <h2>${t("Session")}</h2>
        <p class="help">${t("La session reste ouverte 14 jours sur ce navigateur.")}</p>
        <button id="logout">${t("Se déconnecter")}</button>
      </div>
    </div>`;
  $("#pw-form").onsubmit = async (ev) => {
    ev.preventDefault();
    try {
      await api("/api/auth/password", jsonOpts("POST", { current: $("#pw-cur").value, new: $("#pw-new").value }));
      toast(t("Mot de passe changé"));
      ev.target.reset();
    } catch (e) { toast(e.message); }
  };
  $("#logout").onclick = async () => {
    try { await api("/api/auth/logout", { method: "POST" }); } catch { /* déjà déconnecté */ }
    location.hash = "#/";
    location.reload();
  };
}

// ------------------------------------------------------------------ équipe (administrateur)

async function teamPage() {
  if (!isAdmin()) { view.innerHTML = `<div class="notice bad">${t("Réservé à l'administrateur.")}</div>`; return; }
  const users = await api("/api/users");
  const role = (r) => (r === "admin" ? t("Administrateur") : t("Membre"));
  view.innerHTML = `
    <h1>${t("Équipe")}</h1>
    <p class="sub">${t("Chaque membre voit tous les espaces et peut lancer des analyses. Seul un administrateur gère l'équipe, la clé Claude et la langue.")}</p>
    <div class="card" style="margin-bottom:16px">
      <h2>${t("Ajouter un compte")}</h2>
      <form class="row" id="u-add" style="flex-wrap:wrap;gap:8px">
        <input type="email" id="u-email" placeholder="${t("Adresse e-mail")}" required style="min-width:220px">
        <input type="text" id="u-name" placeholder="${t("Nom (facultatif)")}" maxlength="100">
        <select id="u-role"><option value="member">${t("Membre")}</option><option value="admin">${t("Administrateur")}</option></select>
        <input type="text" id="u-pw" placeholder="${t("Mot de passe provisoire")}" minlength="10" required autocomplete="off">
        <label class="row" style="gap:6px"><input type="checkbox" id="u-claude"> ${t("Accès à Claude")}</label>
        <button class="primary" type="submit">${t("Ajouter")}</button>
      </form>
      <p class="help">${t("Transmettez le mot de passe provisoire par un autre moyen ; la personne le change ensuite dans « Mon compte ».")}</p>
      <p class="help">${t("Accès à Claude : sans lui, la personne ne voit ni l'assistant Claude, ni ses boutons, ni son journal, et ne peut rien lui envoyer. La clé et la limite de dépense restent communes.")}</p>
    </div>
    <div class="card">
      <table class="ctable"><thead><tr><th>${t("Adresse e-mail")}</th><th>${t("Nom")}</th><th>${t("Rôle")}</th><th>Claude</th><th>${t("Dernière connexion")}</th><th></th></tr></thead>
      <tbody>${users.map((u) => `
        <tr data-id="${u.id}" class="${u.active ? "" : "muted"}">
          <td>${esc(u.email)}${u.active ? "" : ` <span class="tag">${t("désactivé")}</span>`}</td>
          <td>${esc(u.name)}</td>
          <td>${role(u.role)}</td>
          <td><label class="row" style="gap:6px"><input type="checkbox" data-claude ${u.claude ? "checked" : ""} aria-label="${t("Accès à Claude pour {email}", { email: esc(u.email) })}"> ${u.claude ? t("activé") : t("désactivé")}</label></td>
          <td>${esc(u.last_login || "—")}</td>
          <td class="row" style="gap:6px;justify-content:flex-end">${u.id === USER.id ? `<span class="muted">${t("vous")}</span>` : `
            <button class="small" data-act="role">${u.role === "admin" ? t("Passer membre") : t("Passer administrateur")}</button>
            <button class="small" data-act="pw">${t("Nouveau mot de passe")}</button>
            <button class="small" data-act="active">${u.active ? t("Désactiver") : t("Réactiver")}</button>
            <button class="small danger" data-act="del">${t("Supprimer")}</button>`}</td>
        </tr>`).join("")}</tbody></table>
    </div>`;
  $("#u-add").onsubmit = async (ev) => {
    ev.preventDefault();
    try {
      await api("/api/users", jsonOpts("POST", { email: $("#u-email").value, name: $("#u-name").value, role: $("#u-role").value, password: $("#u-pw").value, claude: $("#u-claude").checked }));
      toast(t("Compte ajouté"));
      teamPage();
    } catch (e) { toast(e.message); }
  };
  view.querySelectorAll("[data-claude]").forEach((cb) => {
    cb.onchange = async () => {
      const id = +cb.closest("tr").dataset.id;
      try {
        await api(`/api/users/${id}`, jsonOpts("PUT", { claude: cb.checked }));
        toast(cb.checked ? t("Claude activé pour ce compte") : t("Claude désactivé pour ce compte"));
        if (id === USER.id) { location.reload(); return; }
        teamPage();
      } catch (e) { toast(e.message); cb.checked = !cb.checked; }
    };
  });
  view.querySelectorAll("[data-act]").forEach((b) => {
    b.onclick = async () => {
      const id = +b.closest("tr").dataset.id;
      const u = users.find((x) => x.id === id);
      try {
        if (b.dataset.act === "role") await api(`/api/users/${id}`, jsonOpts("PUT", { role: u.role === "admin" ? "member" : "admin" }));
        if (b.dataset.act === "active") await api(`/api/users/${id}`, jsonOpts("PUT", { active: !u.active }));
        if (b.dataset.act === "pw") {
          const pw = prompt(t("Nouveau mot de passe provisoire pour {email} (au moins 10 caractères) :", { email: u.email }));
          if (!pw) return;
          await api(`/api/users/${id}`, jsonOpts("PUT", { password: pw }));
        }
        if (b.dataset.act === "del") {
          if (!confirm(t("Supprimer le compte {email} ?", { email: u.email }))) return;
          await api(`/api/users/${id}`, { method: "DELETE" });
        }
        toast(t("Enregistré"));
        teamPage();
      } catch (e) { toast(e.message); }
    };
  });
}

// Configuration : un membre la voit (journal des appels compris) mais ne peut rien changer.
function lockForMembers() {
  if (isAdmin()) return;
  view.querySelectorAll(".cfg input, .cfg select, .cfg textarea, .cfg button, #lang-sel").forEach((el) => { el.disabled = true; });
  const h = view.querySelector("h1");
  if (h) h.insertAdjacentHTML("afterend", `<div class="notice">${t("Seul un administrateur peut modifier ces réglages.")}</div>`);
}
