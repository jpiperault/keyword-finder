"use strict";
// Langue de l'interface. Les textes sont écrits en français dans le code : t("texte", {var: valeur}).
// En anglais, t() prend la traduction dans static/i18n/en-*.js (Object.assign(EN, {"français": "English"})).
// Un texte sans traduction reste en français. {nom} est remplacé par vars.nom.
const LANG = document.documentElement.dataset.lang === "fr" ? "fr" : "en";
const LOCALE = LANG === "fr" ? "fr-FR" : "en-GB";
const EN = {};
function t(fr, vars) {
  let s = LANG === "fr" ? fr : (EN[fr] ?? fr);
  if (vars) s = s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m));
  return s;
}
// Textes fixes de index.html : <a data-t>Texte</a> et data-t-title / data-t-aria.
function translateStatic(root = document) {
  root.querySelectorAll("[data-t]").forEach((el) => { el.textContent = t(el.textContent.trim()); });
  root.querySelectorAll("[data-t-aria]").forEach((el) => el.setAttribute("aria-label", t(el.getAttribute("aria-label"))));
  document.title = t(document.title);
}
