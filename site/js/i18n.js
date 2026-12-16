// Site language: English (default) plus the other languages of the EU/NA game client. Strings are keyed by their
// English text (gettext style), so a missing translation simply shows English. Game data comes translated from
// site/data/<lang>/ (tools/import_locale.py). Each language's UI strings live in ./i18n/<code>.js.
const VERSION = "20261203a";
const KEY = "fc.lang";

/** [site code, name in that language, short label, <html lang>, number/date locale] */
export const LANGS = [
  ["en", "English", "EN", "en", "en-US"],
  ["de", "Deutsch", "DE", "de", "de-DE"],
  ["fr", "Français", "FR", "fr", "fr-FR"],
  ["es", "Español (EU)", "ES", "es-ES", "es-ES"],
  ["es-mx", "Español (AL)", "MX", "es-MX", "es-MX"],
  ["pt-br", "Português", "PT", "pt-BR", "pt-BR"],
  ["ru", "Русский", "RU", "ru", "ru-RU"],
];
const known = (c) => LANGS.some(([code]) => code === c);

/** Browser language -> site language: any Latin American Spanish uses es-mx, any Portuguese uses pt-br. */
function fromBrowser(tag) {
  const [base, region = ""] = tag.toLowerCase().split(/[-_]/);
  if (base === "es") return !region || region === "es" ? "es" : "es-mx";
  if (base === "pt") return "pt-br";
  return known(base) ? base : null;
}

function detect() {
  try {
    const saved = localStorage.getItem(KEY);
    if (known(saved)) return saved;
  } catch { /* storage unavailable */ }
  for (const tag of navigator.languages || [navigator.language || ""]) {
    const code = fromBrowser(tag);
    if (code) return code;
  }
  return "en";
}

export const LANG = detect();
const INFO = LANGS.find(([c]) => c === LANG);
export const HTML_LANG = INFO[3];
export const NUM_LOCALE = INFO[4];
const DICT = LANG === "en" ? {} : (await import(`./i18n/${LANG}.js?v=${VERSION}`)).default;
const PLURAL = new Intl.PluralRules(HTML_LANG);

// Untranslated strings seen on this page, for checking coverage: window.__i18nMissing
const missing = new Set();
if (LANG !== "en") window.__i18nMissing = missing;

const fill = (s, vars) => (vars ? s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m)) : s);

/** Translate an English UI string; {name} placeholders are filled from vars. */
export function t(s, vars) {
  let out = DICT[s];
  if (out == null) {
    out = s;
    if (LANG !== "en" && s) missing.add(s);
  } else if (typeof out === "object") out = out.other ?? out.many ?? Object.values(out)[0];
  return fill(out, vars);
}

/** A word that needs a different translation in one context: tc("player", "Name") looks up "player|Name" and
 *  falls back to the plain "Name" (Russian: "Имя" for a person, "Название" for a thing). */
export const tc = (ctx, s, vars) => (DICT[`${ctx}|${s}`] != null ? t(`${ctx}|${s}`, vars) : t(s, vars));

/** Does the current language have its own wording for this key? (English: no.) */
export const has = (s) => DICT[s] != null;

/**
 * Singular/plural: tn(3, "{n} quest", "{n} quests"). A dictionary can give the plural key an object with the
 * language's plural forms ({one, few, many, other}, see Intl.PluralRules), e.g. Russian 1 / 2–4 / 5+.
 */
export function tn(n, one, other, vars = {}) {
  const v = { n: Number(n).toLocaleString(NUM_LOCALE), ...vars };
  const forms = DICT[other];
  if (forms && typeof forms === "object") {
    const cat = PLURAL.select(Number(n));
    return fill(forms[cat] ?? forms.other ?? forms.many, v);
  }
  return t(n === 1 ? one : other, v);
}

export function setLang(code) {
  try { localStorage.setItem(KEY, code); } catch { /* storage unavailable */ }
  location.reload();
}

/** Static page text in index.html: data-i18n (text), data-i18n-placeholder, data-i18n-aria, data-i18n-title. */
export function applyStatic(root = document) {
  document.documentElement.lang = HTML_LANG;
  if (LANG === "en") return;
  root.querySelectorAll("[data-i18n]").forEach((el) => {
    // translate only the element's own text node(s), keeping icons inside links; whitespace is collapsed for the key
    for (const n of el.childNodes) {
      const key = n.nodeType === 3 ? n.textContent.replace(/\s+/g, " ").trim() : "";
      if (key) n.textContent = n.textContent.replace(/\S[\s\S]*\S|\S/, t(key));
    }
  });
  for (const [attr, prop] of [["data-i18n-placeholder", "placeholder"], ["data-i18n-aria", "aria-label"], ["data-i18n-title", "title"]]) {
    root.querySelectorAll(`[${attr}]`).forEach((el) => el.setAttribute(prop, t(el.getAttribute(prop))));
  }
}
