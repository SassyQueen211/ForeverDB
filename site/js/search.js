// Site-wide search: ranking, typo tolerance, quick filters and the live-suggestion dropdown.
import { esc, getIndex, iconHTML, svg, NPC_RANK, levelText, INV_TYPE, INV_TYPE_EN, QUALITY, QUALITY_EN, classesFromMask, t, variantText } from "./lib.js?v=20261203a";

export const TYPES = [
  ["item", "Items", "i-sword"], ["npc", "NPCs", "i-npc"], ["quest", "Quests", "i-scroll"],
  ["map", "Maps", "i-map"], ["spell", "Spells", "i-flame"],
];
const INDEX = { item: "items", npc: "npcs", quest: "quests", map: "maps", spell: "spells" };
const MAP_ICON = { dungeon: "i-gate", raid: "i-skull", battleground: "i-swords" };
let all = null;
export const loadAll = () => (all ||= Promise.all(TYPES.map(([t]) => getIndex(INDEX[t]))).then((lists) =>
  Object.fromEntries(TYPES.map(([t], i) => [t, t === "spell" ? lists[i].filter((r) => r[5]) : lists[i]]))));

// Accent-insensitive matching: "epee" finds "Épée", "ёж" finds "еж". Names are folded once and cached.
const plain = /^[\x00-\x7f]*$/;
export const deaccent = (s) => (plain.test(s) ? s : s.normalize("NFD").replace(/\p{M}+/gu, "").normalize("NFC"));
const folded = new Map();
const norm = (name) => {
  const n = name.toLowerCase();
  if (plain.test(n)) return n;
  let f = folded.get(n);
  if (f === undefined) folded.set(n, (f = deaccent(n)));
  return f;
};
const NOT_WORD = /[^\p{L}\p{N}']/u;

// ---------------------------------------------------------- query parsing ---
// Quick filters: "type:npc", "ilvl:60" (or ilvl:60-70 / ilvl:>60), "lvl:20-30", "slot:head", "q:epic".
// Filter words work in English and the site language (slot:kopf, slot:tête, q:épico, slot:голова); they're folded
// (German umlauts -> ae/oe/ue, other accents dropped), so "slot:füße"/"slot:fuesse" and "slot:tête"/"slot:tete" both work.
const fold = (s) => deaccent(s.toLowerCase().replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/ß/g, "ss")).replace(/[^\p{L}\p{N}]/gu, "");
/** How a translated slot or quality name is typed as a filter word ("Kopf" -> "kopf", "Main droite" -> "maindroite"). */
export const filterWord = (s) => s.toLowerCase().replace(/[\s'’-]+/g, "");
const SLOT_WORDS = Object.fromEntries([...Object.entries(INV_TYPE_EN), ...Object.entries(INV_TYPE)].map(([k, v]) => [fold(v), +k]));
// short words people type, in every site language (none of them clash)
const SLOT_ALIASES = {
  13: "weapon waffe einhand arme unemain arma unamano umamao оружие одноручное",
  21: "mainhand waffenhand maindroite manoprincipal manoderecha maoprincipal праваярука",
  22: "offhand schildhand maingauche manosecundaria manoizquierda maosecundaria леваярука",
  17: "2h zweihand deuxmains dosmanos duasmaos двуручное",
  11: "ring anneau bague anillo anel кольцо", 12: "trinket schmuck bijou abalorio alhaja berloque аксессуар",
  2: "neck hals cou collier cuello collar pescoco colar шея ожерелье",
  16: "cloak back umhang cape dos capa espalda manto costas плащ спина",
  14: "shield schild bouclier escudo щит", 15: "ranged distanz distance distancia longoalcance дальнийбой",
};
for (const [slot, words] of Object.entries(SLOT_ALIASES)) for (const w of words.split(" ")) SLOT_WORDS[fold(w)] = +slot;
const QUALITY_WORDS = Object.fromEntries([...QUALITY_EN, ...QUALITY].map((q, i) => [fold(q), i % QUALITY_EN.length]));
const TYPE_WORDS = { items: "item", npcs: "npc", quests: "quest", maps: "map", spells: "spell", zone: "map",
  gegenstand: "item", gegenstaende: "item", karte: "map", karten: "map", gebiet: "map", zauber: "spell", faehigkeit: "spell",
  objet: "item", objets: "item", pnj: "npc", quete: "quest", quetes: "quest", carte: "map", cartes: "map", sort: "spell", sorts: "spell",
  objeto: "item", objetos: "item", mision: "quest", misiones: "quest", mapa: "map", mapas: "map", hechizo: "spell", hechizos: "spell",
  itens: "item", missao: "quest", missoes: "quest", feitico: "spell", feiticos: "spell",
  предмет: "item", предметы: "item", нип: "npc", задание: "quest", задания: "quest", карта: "map", карты: "map", заклинание: "spell", заклинания: "spell" };
for (const [type, label] of TYPES) TYPE_WORDS[fold(t(label))] ||= type;

function numRange(v) {
  let m;
  if ((m = v.match(/^(\d+)-(\d+)$/))) return [+m[1], +m[2]];
  if ((m = v.match(/^>=?(\d+)$/))) return [+m[1], 999];
  if ((m = v.match(/^<=?(\d+)$/))) return [0, +m[1]];
  if ((m = v.match(/^(\d+)\+$/))) return [+m[1], 999];
  if ((m = v.match(/^(\d+)$/))) return [+m[1], +m[1]];
  return null;
}

export function parseQuery(raw) {
  const filters = {};
  const words = [];
  for (const tok of raw.trim().split(/\s+/)) {
    const m = tok.match(/^(type|ilvl|lvl|level|slot|q|quality):(.+)$/i);
    if (!m) { if (tok) words.push(tok); continue; }
    const [, k, v] = m;
    const key = k.toLowerCase(), val = v.toLowerCase();
    if (key === "type") filters.type = TYPE_WORDS[fold(val)] || val.replace(/s$/, "");
    else if (key === "ilvl") filters.ilvl = numRange(val);
    else if (key === "lvl" || key === "level") filters.lvl = numRange(val);
    else if (key === "slot") filters.slot = SLOT_WORDS[fold(val)];
    else filters.quality = QUALITY_WORDS[fold(val)] ?? (/^\d$/.test(val) ? +val : undefined);
  }
  return { term: deaccent(words.join(" ").toLowerCase()), filters };
}

// level used for "lvl:" per type
const levelOf = { item: (r) => r[4], npc: (r) => r[3], quest: (r) => r[2], map: (r) => r[3], spell: () => 0 };
function passes(type, r, f) {
  if (f.type && f.type !== type) return false;
  const itemOnly = f.ilvl || f.slot !== undefined || f.quality !== undefined;
  if (itemOnly && type !== "item") return false;
  if (f.ilvl && (r[3] < f.ilvl[0] || r[3] > f.ilvl[1])) return false;
  if (f.slot !== undefined && !(r[7] === f.slot || (f.slot === 5 && r[7] === 20) || (f.slot === 13 && [13, 17, 21, 22].includes(r[7])))) return false;
  if (f.quality !== undefined && r[2] !== f.quality) return false;
  if (f.lvl) { const l = levelOf[type](r); if (l < f.lvl[0] || l > f.lvl[1]) return false; }
  return true;
}

// ---------------------------------------------------------------- ranking ---
// 0 exact · 1 starts with the whole term as a word · 2 prefix · 3 contains it as a whole word · 4 a word starts with it · 5 substring
export function score(name, term) {
  const n = norm(name);
  if (n === term) return 0;
  const at = n.indexOf(term);
  if (at < 0) return 9;
  const after = n[at + term.length];
  const wordEnd = after === undefined || NOT_WORD.test(after);
  if (at === 0) return wordEnd ? 1 : 2;
  const wordStart = NOT_WORD.test(n[at - 1]);
  if (wordStart) return wordEnd ? 3 : 4;
  return 5;
}

// typo tolerance: every term word must be within edit distance 1 (2 for long words) of some name word
function within(a, b, max) {
  if (Math.abs(a.length - b.length) > max) return false;
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    let best = i;
    for (let j = 1; j <= b.length; j++) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      best = Math.min(best, cur[j]);
    }
    if (best > max) return false;
    prev = cur;
  }
  return prev[b.length] <= max;
}
function lev(a, b) {
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    prev = cur;
  }
  return prev[b.length];
}
/** How far a name is from the typed words (lower is closer), or Infinity when it's not a near match. */
function fuzzy(name, words) {
  const nw = norm(name).split(/[^\p{L}\p{N}']+/u).filter(Boolean);
  let total = 0;
  for (const w of words) {
    const max = w.length >= 8 ? 2 : 1;
    let best = Infinity;
    for (const x of nw) {
      if (w.length < 4) { if (x.startsWith(w)) best = 0; continue; }
      if (x.startsWith(w)) { best = 0; break; }
      if (within(w, x, max)) best = Math.min(best, lev(w, x));
    }
    if (best === Infinity) return Infinity;
    total += best;
  }
  return total + (nw.length - words.length) * 0.1; // prefer names without extra words
}

/** Search everything. Returns { results: {type: [[score, row]...]}, fuzzy: bool, term, filters } */
export async function search(raw) {
  const data = await loadAll();
  const { term, filters } = parseQuery(raw);
  const results = {};
  const hasFilters = Object.keys(filters).length > 0;
  let usedFuzzy = false;
  for (const [type] of TYPES) {
    const rows = data[type];
    let hits = [];
    if (term) {
      for (const r of rows) {
        const s = r.en ? Math.min(score(r[1], term), score(r.en, term)) : score(r[1], term); // translated rows also match English
        if (s < 9 && passes(type, r, filters)) hits.push([s, r]);
      }
    } else if (hasFilters) {
      hits = rows.filter((r) => passes(type, r, filters)).map((r) => [5, r]);
    }
    results[type] = hits;
  }
  const total = Object.values(results).reduce((n, h) => n + h.length, 0);
  if (!total && term.length >= 4) {
    const words = term.split(/\s+/);
    for (const [type] of TYPES) {
      results[type] = data[type].filter((r) => passes(type, r, filters))
        .map((r) => [6 + Math.min(fuzzy(r[1], words), r.en ? fuzzy(r.en, words) : Infinity), r]).filter(([d]) => d < Infinity);
    }
    usedFuzzy = true;
  }
  const quality = (type, r) => (type === "item" ? r[2] : 0);
  for (const [type] of TYPES) {
    results[type].sort((a, b) => a[0] - b[0] || quality(type, b[1]) - quality(type, a[1]) || a[1][1].length - b[1][1].length || a[1][1].localeCompare(b[1][1]));
  }
  return { results, fuzzy: usedFuzzy, term, filters };
}

// ------------------------------------------------------------ presentation ---
const cap = (s) => s[0].toUpperCase() + s.slice(1);
export const ROW = {
  item: (r) => [iconHTML(r[8], r[1], "sm", r[2]), `<span class="q${r[2]}">${esc(r[1])}</span>`,
    `${t("Item · level {n}", { n: r[3] })}${INV_TYPE[r[7]] ? ` · ${INV_TYPE[r[7]]}` : ""}${r[10] ? ` · ${esc(variantText(r[10]))}` : r[9] ? ` · ${esc(classesFromMask(r[9]).join(", "))}` : ""}`, `#/item/${r[0]}`, `item:${r[0]}`],
  npc: (r) => [`<span class="sg-ico">${svg("i-npc")}</span>`, esc(r[1]), `${t("NPC · level {n}", { n: levelText([r[2], r[3]]) })}${r[4] ? ` ${NPC_RANK[r[4]]}` : ""}${r[5] ? ` · ${esc(r[5])}` : ""}`, `#/npc/${r[0]}`, `npc:${r[0]}`],
  quest: (r) => [`<span class="sg-ico">${svg("i-scroll")}</span>`, esc(r[1]), `${t("Quest · level {n}", { n: r[2] })}${r[5] ? ` · ${esc(r[5])}` : ""}`, `#/quest/${r[0]}`, `quest:${r[0]}`],
  map: (r) => [`<span class="sg-ico">${svg(MAP_ICON[r[2]] || "i-map")}</span>`, esc(r[1]), `${t(cap(r[2]))}${r[5] ? ` · ${esc(r[5])}` : ""}`, `#/map/${r[0]}`, ""],
  spell: (r) => [iconHTML(r[4], r[1], "sm"), esc(r[1]), `${t("Spell")}${r[2] ? ` · ${esc(r[2])}` : ""}`, `#/spell/${r[0]}`, `spell:${r[0]}`],
};
export const resultRow = (type, r) => {
  const [ico, name, sub, href, tt] = ROW[type](r);
  return `<a class="result" href="${href}"${tt ? ` data-tt="${tt}"` : ""}>${ico}<span class="sg-text"><span class="sg-name">${name}</span><span class="sg-sub">${sub}</span></span></a>`;
};

/** Live suggestions dropdown for a search input. `list` is an empty <ul> placed after the input. */
export function installSuggest(input, list, { max = 8 } = {}) {
  let active = -1, timer = 0, seq = 0;
  const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); active = -1; };
  const highlight = (i) => {
    const lis = [...list.children];
    if (!lis.length) return;
    active = (i + lis.length) % lis.length;
    lis.forEach((li, j) => li.classList.toggle("sel", j === active));
    lis[active].scrollIntoView({ block: "nearest" });
  };
  async function update() {
    const raw = input.value.trim();
    const my = ++seq;
    if (parseQuery(raw).term.length < 2 && !raw.includes(":")) return close();
    const { results, fuzzy: fz } = await search(raw);
    if (my !== seq) return;
    const quota = { map: 3, item: 5, npc: 3, quest: 3, spell: 3 };
    const hits = TYPES.flatMap(([k]) => results[k].slice(0, quota[k]).map(([s, r]) => [s, k, r]))
      .sort((a, b) => a[0] - b[0]).slice(0, max);
    if (!hits.length) return close();
    const q = encodeURIComponent(raw);
    list.innerHTML = hits.map(([, k, r]) => `<li role="option">${resultRow(k, r)}</li>`).join("") +
      `<li role="option" class="sg-all"><a href="#/search?q=${q}">${svg("i-search")}<span>${t(fz ? "Did you mean… see close matches for “{q}”" : "See all results for “{q}”", { q: esc(raw) })}</span></a></li>`;
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    active = -1;
  }
  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(update, 110); });
  input.addEventListener("focus", () => { loadAll(); if (input.value.trim().length >= 2) update(); });
  input.addEventListener("keydown", (e) => {
    if (list.hidden) return;
    if (e.key === "ArrowDown") { e.preventDefault(); highlight(active + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); highlight(active - 1); }
    else if (e.key === "Escape") close();
  });
  input.addEventListener("blur", () => setTimeout(close, 150));
  // Enter on a highlighted suggestion opens it instead of the results page
  input.form?.addEventListener("submit", (e) => {
    const sel = list.querySelector("li.sel a");
    if (sel) { e.preventDefault(); e.stopImmediatePropagation(); close(); location.hash = sel.getAttribute("href"); input.blur(); }
  }, true);
}
