// Shared helpers: data loading, game constants, formatting, tooltips.
import { t, tn, tc, has, LANG, NUM_LOCALE } from "./i18n.js?v=20261203a";
export { t, tn, LANG };
export const CONFIG = Object.assign(
  { siteName: "Forever Codex", talentPoints: 51, firstTalentLevel: 10, pointsPerTier: 5, iconUrl: null, pageSize: 50 },
  window.SITE_CONFIG || {}
);

// ------------------------------------------------------------------ data ---
const cache = new Map();
// Data files carry ?v=<meta.generated> so browsers fetch fresh copies after every import instead of
// mixing cached old chunks with new indexes. meta.json itself is always revalidated.
let dataVersion = "";
export const setDataVersion = (v) => { dataVersion = v ? `?v=${encodeURIComponent(v)}` : ""; };
// Translated data (tools/import_locale.py): full copies of these files live in data/<lang>/, and items, spells,
// quests and NPCs have per-chunk overlays that are merged over the English records.
let translated = false;
export const setDataLocales = (list) => { translated = LANG !== "en" && (list || []).includes(LANG); };
const FULL_COPY = /^((items|spells|quests|npcs|maps|factions|itemsets|professions)\/index\.json|(maps|factions|professions|talents|usedfor)\/.+|itemsets\/sets\.json|lookups\.json|classes\.json)$/;
const OVERLAY = new Set(["items", "spells", "quests", "npcs"]);
const fetchJSON = (path, opts) => fetch("data/" + path + (path === "meta.json" ? "" : dataVersion), opts).then((r) => {
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return r.json();
});
export function getJSON(path) {
  if (!cache.has(path)) {
    let p;
    if (path === "meta.json") p = fetchJSON(path, { cache: "no-cache" });
    else if (translated && FULL_COPY.test(path)) p = fetchJSON(`${LANG}/${path}`).catch(() => fetchJSON(path));
    else p = fetchJSON(path);
    cache.set(path, p);
  }
  return cache.get(path);
}
const chunk = (id) => Math.floor(id / 1000);
async function getDetail(kind, id) {
  try {
    const c = await getJSON(`${kind}/${chunk(id)}.json`);
    if (!c[id]) return null;
    if (!translated || !OVERLAY.has(kind)) return c[id];
    const o = await getJSON(`${LANG}/${kind}/${chunk(id)}.json`).catch(() => ({}));
    return o[id] ? { ...c[id], ...o[id] } : c[id];
  } catch {
    return null;
  }
}
export const getItem = (id) => getDetail("items", id);
export const getSpell = (id) => getDetail("spells", id);
export const getQuest = (id) => getDetail("quests", id);
export const getNpc = (id) => getDetail("npcs", id);
// Translated indexes end with the English name; it moves to row.en so search can match both languages.
const indexes = new Map();
export const getIndex = (kind) => {
  if (!indexes.has(kind)) {
    indexes.set(kind, getJSON(`${kind}/index.json`).then((rows) => {
      if (translated && FULL_COPY.test(`${kind}/index.json`) && kind !== "talents") for (const r of rows) if (Array.isArray(r)) r.en = r.pop();
      return rows;
    }).catch(() => []));
  }
  return indexes.get(kind);
};

let lookups = {};
let classes = {};
export async function loadLookups() {
  [lookups, classes] = await Promise.all([
    getJSON("lookups.json").catch(() => ({})),
    getJSON("classes.json").catch(() => ({})),
  ]);
}

// ------------------------------------------------------------- constants ---
export const QUALITY_EN = ["Poor", "Common", "Uncommon", "Rare", "Epic", "Legendary", "Artifact", "Heirloom"];
export const QUALITY = QUALITY_EN.map((q) => t(q));

const tr = (obj) => Object.fromEntries(Object.entries(obj).map(([k, v]) => [k, t(v)]));
export const INV_TYPE_EN = {
  1: "Head", 2: "Neck", 3: "Shoulder", 4: "Shirt", 5: "Chest", 6: "Waist", 7: "Legs", 8: "Feet",
  9: "Wrist", 10: "Hands", 11: "Finger", 12: "Trinket", 13: "One-Hand", 14: "Off Hand", 15: "Ranged",
  16: "Back", 17: "Two-Hand", 18: "Bag", 19: "Tabard", 20: "Chest", 21: "Main Hand", 22: "Off Hand",
  23: "Held In Off-hand", 24: "Ammo", 25: "Thrown", 26: "Ranged", 28: "Relic",
};
export const INV_TYPE = tr(INV_TYPE_EN);
// Slot filter groups (robe and chest are the same slot, etc.)
export const SLOT_FILTERS = [
  ["Head", [1]], ["Neck", [2]], ["Shoulder", [3]], ["Back", [16]], ["Chest", [5, 20]], ["Shirt", [4]],
  ["Tabard", [19]], ["Wrist", [9]], ["Hands", [10]], ["Waist", [6]], ["Legs", [7]], ["Feet", [8]],
  ["Finger", [11]], ["Trinket", [12]], ["One-Hand", [13]], ["Main Hand", [21]], ["Off Hand", [14, 22, 23]],
  ["Two-Hand", [17]], ["Ranged", [15, 25, 26]], ["Relic", [28]], ["Bag", [18]], ["Ammo", [24]],
];

const BASE_ITEM_CLASSES = {
  0: { name: t("Consumable"), subs: {} },
  1: { name: t("Container"), subs: {} },
  2: { name: t("Weapon"), subs: tr({ 0: "Axe (1H)", 1: "Axe (2H)", 2: "Bow", 3: "Gun", 4: "Mace (1H)", 5: "Mace (2H)",
    6: "Polearm", 7: "Sword (1H)", 8: "Sword (2H)", 10: "Staff", 13: "Fist Weapon", 14: "Miscellaneous",
    15: "Dagger", 16: "Thrown", 18: "Crossbow", 19: "Wand", 20: "Fishing Pole" }) },
  4: { name: t("Armor"), subs: tr({ 0: "Miscellaneous", 1: "Cloth", 2: "Leather", 3: "Mail", 4: "Plate", 6: "Shield",
    7: "Libram", 8: "Idol", 9: "Totem" }) },
  5: { name: t("Reagent"), subs: {} },
  6: { name: t("Projectile"), subs: tr({ 2: "Arrow", 3: "Bullet" }) },
  7: { name: t("Trade Goods"), subs: {} },
  9: { name: t("Recipe"), subs: {} },
  11: { name: t("Quiver"), subs: {} },
  12: { name: t("Quest"), subs: {} },
  13: { name: t("Key"), subs: {} },
  15: { name: t("Miscellaneous"), subs: {} },
};
export function itemClasses() {
  const out = structuredClone(BASE_ITEM_CLASSES);
  for (const [c, v] of Object.entries(lookups.itemclasses || {})) {
    out[c] = out[c] || { name: v.name, subs: {} };
    if (v.name) out[c].name = v.name;
    Object.assign(out[c].subs, v.subs);
  }
  return out;
}
export function subclassName(cls, sub) {
  return itemClasses()[cls]?.subs?.[sub] || "";
}

export const STAT_EN = {
  0: "Mana", 1: "Health", 3: "Agility", 4: "Strength", 5: "Intellect", 6: "Spirit", 7: "Stamina",
  12: "Defense Rating", 13: "Dodge Rating", 14: "Parry Rating", 15: "Block Rating",
  16: "Melee Hit Rating", 17: "Ranged Hit Rating", 18: "Spell Hit Rating", 19: "Melee Critical Strike Rating",
  20: "Ranged Critical Strike Rating", 21: "Spell Critical Strike Rating", 28: "Melee Haste Rating",
  29: "Ranged Haste Rating", 30: "Spell Haste Rating", 31: "Hit Rating", 32: "Critical Strike Rating",
  35: "Resilience", 36: "Haste Rating", 37: "Expertise Rating", 38: "Attack Power", 39: "Ranged Attack Power",
  40: "Attack Power in Cat, Bear, and Dire Bear forms", 41: "Healing", 42: "Spell Damage", 43: "Mana per 5 sec.",
  44: "Armor Penetration Rating", 45: "Spell Power", 46: "Health per 5 sec.", 47: "Spell Penetration",
  48: "Block Value", 49: "Mastery",
};
export const STAT = tr(STAT_EN);
/**
 * A tooltip line like "+10 Stamina" in the game client's wording when the language has one ("{n} Stamina":
 * "{n} p. de aguante" / "{n} к выносливости"), otherwise number + translated name.
 */
export function statLine(v, en, local = t(en)) {
  const n = typeof v === "number" ? `${v > 0 ? "+" : ""}${v}` : v;
  return has(`{n} ${en}`) ? t(`{n} ${en}`, { n }) : `${n} ${local}`;
}
const PRIMARY_STATS = new Set([0, 1, 3, 4, 5, 6, 7]);

// What each class can equip (Classic rules). armor: item class 4 subclasses; weapons: item class 2 subclasses.
// Armor subclass 0 (rings, necks, trinkets, cloaks are cloth/misc) is always allowed.
export const CLASS_GEAR = {
  1: { armor: [0, 1, 2, 3, 4, 6], weapons: [0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 13, 15, 16, 18] }, // warrior
  2: { armor: [0, 1, 2, 3, 4, 6, 7], weapons: [0, 1, 4, 5, 6, 7, 8] }, // paladin
  3: { armor: [0, 1, 2, 3], weapons: [0, 1, 2, 3, 6, 7, 8, 10, 13, 15, 16, 18] }, // hunter
  4: { armor: [0, 1, 2], weapons: [2, 3, 4, 7, 13, 15, 16, 18] }, // rogue
  5: { armor: [0, 1], weapons: [4, 10, 15, 19] }, // priest
  7: { armor: [0, 1, 2, 3, 6, 9], weapons: [0, 1, 4, 5, 10, 13, 15] }, // shaman
  8: { armor: [0, 1], weapons: [7, 10, 15, 19] }, // mage
  9: { armor: [0, 1], weapons: [7, 10, 15, 19] }, // warlock
  11: { armor: [0, 1, 2, 8], weapons: [4, 5, 10, 13, 15] }, // druid
};
/** Can a class (id) equip this item index row? Checks proficiency and the item's own class restriction (r[9]). */
export function canUse(classId, r) {
  const g = CLASS_GEAR[classId];
  if (!g) return true;
  if (r[9] && !(r[9] & (1 << (classId - 1)))) return false;
  if (r[5] === 4) return g.armor.includes(r[6]) || (r[6] === 1 && r[7] === 16);
  if (r[5] === 2) return g.weapons.includes(r[6]);
  return true;
}
export const statName = (id) => STAT[id] || t("Stat {id}", { id });
export const RESIST_EN = ["Holy", "Fire", "Nature", "Frost", "Shadow", "Arcane"];
export const RESIST = RESIST_EN.map((r) => t(r));
/** "Fire Resistance" / "Feuerwiderstand" / "Сопротивление огню": one key per school, since the school's word form changes. */
export const resistText = (i) => t(`${RESIST_EN[i]} Resistance`);
export const BIND = tr({ 1: "Binds when picked up", 2: "Binds when equipped", 3: "Binds when used", 4: "Quest Item" });
export const SCHOOLS = [[1, "Physical"], [2, "Holy"], [4, "Fire"], [8, "Nature"], [16, "Frost"], [32, "Shadow"], [64, "Arcane"]].map(([b, n]) => [b, t(n)]);
export const POWER = tr({ 0: "Mana", 1: "Rage", 2: "Focus", 3: "Energy", 6: "Runic Power" });

export function schoolName(mask) {
  const names = SCHOOLS.filter(([b]) => mask & b).map(([, n]) => n);
  return names.join("/") || t("Physical");
}
export function className(id) {
  return classes[id]?.name || t("Class {id}", { id });
}
export function classesFromMask(mask) {
  return Object.keys(classes).filter((id) => mask & (1 << (id - 1))).map(className);
}
export const skillName = (id) => lookups.skills?.[id] || t("Skill #{id}", { id });

// ------------------------------------------------------------ formatting ---
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
export const nl2br = (s) => esc(s).replace(/\n/g, "<br>");
// Quest text: the game fills in <name>, <class> and <race>; other <…> are emotes such as <snort>.
const PLACEHOLDER = { name: ["Name", "Your character's name"], class: ["Class", "Your character's class"], race: ["Race", "Your character's race"] };
export const questText = (s) => nl2br(s).replace(/&lt;(\p{L}[\p{L} ]{0,30})&gt;/giu, (m, w) => {
  const ph = PLACEHOLDER[w.toLowerCase()];
  return ph ? `<span class="ph" title="${esc(t(ph[1]))}">${esc(tc("player", ph[0]))}</span>` : `<i class="emote">&lt;${w}&gt;</i>`;
});

export function money(c) {
  if (!c) return "";
  const g = Math.floor(c / 10000), s = Math.floor((c % 10000) / 100), cp = c % 100;
  return [g && `<span class="coin gold">${g}</span>`, s && `<span class="coin silver">${s}</span>`,
    cp && `<span class="coin copper">${cp}</span>`].filter(Boolean).join(" ");
}
export function secs(ms) {
  const s = ms / 1000;
  const n = (x) => (+x.toFixed(1)).toLocaleString(NUM_LOCALE);
  if (s < 60) return t("{n} sec", { n: n(s) });
  if (s < 3600) return t("{n} min", { n: n(s / 60) });
  return t("{n} hr", { n: n(s / 3600) });
}
export const fmtInt = (n) => Number(n).toLocaleString(NUM_LOCALE);

export const CLASS_COLORS = {
  warrior: "#C69B6D", paladin: "#F48CBA", hunter: "#AAD372", rogue: "#FFF468", priest: "#FFFFFF",
  shaman: "#0070DD", mage: "#3FC7EB", warlock: "#8788EE", druid: "#FF7C0A", deathknight: "#C41E3A", monk: "#00FF98",
};
export const classColor = (file) => CLASS_COLORS[file] || "#d9b15a";
export const classIcon = (file) => `classicon_${file}`;
const SCHOOL_COLORS = { 1: "#d8c8a8", 2: "#ffe680", 4: "#ff8040", 8: "#5cff5c", 16: "#80d4ff", 32: "#a98cff", 64: "#ff80ff" };
export function schoolColor(mask) {
  const bit = SCHOOLS.map(([b]) => b).reverse().find((b) => mask & b && b !== 1) || 1;
  return SCHOOL_COLORS[bit];
}

// Ornaments / svg sprite helpers (symbols live in index.html)
export const svg = (id, cls = "") => `<svg class="${cls}" aria-hidden="true"><use href="#${id}"/></svg>`;
export const DIVIDER = `<div class="divider" aria-hidden="true">${svg("i-gem")}</div>`;
export function pageHeader(title, sub = "", icon = "i-gem") {
  return `<header class="page-head"><div class="page-head-icon">${svg(icon)}</div>
    <div><h1 class="gold-text">${esc(title)}</h1>${sub ? `<p class="page-sub">${sub}</p>` : ""}</div></header>${DIVIDER}`;
}

// Deterministic shuffle (e.g. seeded by today's date, so picks change daily)
export function seededShuffle(arr, seed) {
  let s = 0;
  for (const ch of String(seed)) s = (s * 31 + ch.charCodeAt(0)) >>> 0;
  const rand = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
  const a = arr.slice();
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

export function iconHTML(icon, label = "", size = "", quality) {
  const cls = `icon ${size}${quality != null ? ` iq${quality}` : ""}`;
  if (CONFIG.iconUrl && icon) {
    return `<img class="${cls}" src="${esc(CONFIG.iconUrl.replace("{icon}", icon))}" alt="" loading="lazy">`;
  }
  const letters = String(label).replace(/^Sample\s+/, "").split(/\s+/).map((w) => w[0]).join("").slice(0, 2);
  return `<span class="${cls} icon-ph" aria-hidden="true">${esc(letters || "?")}</span>`;
}

export const link = {
  item: (id, name, q) => `<a href="#/item/${id}" class="q${q ?? 1}" data-tt="item:${id}">${esc(name)}</a>`,
  spell: (id, name) => `<a href="#/spell/${id}" data-tt="spell:${id}">${esc(name)}</a>`,
  quest: (id, name) => `<a href="#/quest/${id}" class="quest-link" data-tt="quest:${id}">${esc(name)}</a>`,
  npc: (id, name) => `<a href="#/npc/${id}" class="npc-link" data-tt="npc:${id}">${esc(name)}</a>`,
};

// --------------------------------------------------------- tooltip HTML ---
export function itemTooltipHTML(id, d) {
  const L = [];
  L.push(`<div class="tt-name q${d.quality}">${esc(d.name)}</div>`);
  if (d.bind) L.push(`<div>${BIND[d.bind] || ""}</div>`);
  if (d.unique === 1) L.push(`<div>${t("Unique")}</div>`);
  if (d.quest) L.push(`<div>${t("This Item Begins a Quest")}</div>`);
  const slot = INV_TYPE[d.inv];
  let sub = "";
  if (d.class === 2) sub = subclassName(2, d.subclass).replace(/\s*\(.*\)/, "");
  else if (d.class === 4 && [1, 2, 3, 4, 6, 7, 8, 9].includes(d.subclass)) sub = subclassName(4, d.subclass);
  if (slot) L.push(`<div class="tt-row"><span>${slot}</span><span>${esc(sub)}</span></div>`);
  if (d.slots) L.push(`<div>${t("{n} Slot {bag}", { n: d.slots, bag: esc(itemClasses()[d.class]?.name || t("Bag")) })}</div>`);
  const dec = (x, digits) => x.toLocaleString(NUM_LOCALE, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  if (d.dmg) {
    const [lo, hi, type] = d.dmg;
    const dmg = RESIST_EN[type - 1] ? t(`{lo} - {hi} ${RESIST_EN[type - 1]} Damage`, { lo, hi }) : t("{lo} - {hi} Damage", { lo, hi });
    L.push(`<div class="tt-row"><span>${dmg}</span><span>${d.speed ? t("Speed {s}", { s: dec(d.speed / 1000, 2) }) : ""}</span></div>`);
    if (d.speed) L.push(`<div>${t("({dps} damage per second)", { dps: dec(((lo + hi) / 2) / (d.speed / 1000), 1) })}</div>`);
  }
  if (d.armor) L.push(`<div>${t("{n} Armor", { n: d.armor })}</div>`);
  const greens = [];
  for (const [st, v] of d.stats || []) {
    if (PRIMARY_STATS.has(st)) L.push(`<div>${statLine(v, STAT_EN[st], STAT[st])}</div>`);
    else greens.push(`<div class="tt-green">${t("Equip: Increases {stat} by {n}.", { stat: statName(st), n: v })}</div>`);
  }
  (d.resist || []).forEach((v, i) => v && L.push(`<div>${statLine(v, `${RESIST_EN[i]} Resistance`, resistText(i))}</div>`));
  if (d.dura) L.push(`<div>${t("Durability {n} / {n}", { n: d.dura })}</div>`);
  if (d.classes) L.push(`<div>${t("Classes: {list}", { list: classesFromMask(d.classes).join(", ") })}</div>`);
  else if (d.forClasses) L.push(`<div class="tt-muted">${t("{classes} version (class quest reward)", { classes: classesFromMask(d.forClasses).join(", ") })}</div>`);
  if (d.req > 1) L.push(`<div>${t("Requires Level {n}", { n: d.req })}</div>`);
  if (d.skill) L.push(`<div>${t("Requires {skill}", { skill: esc(skillName(d.skill)) })}${d.skillRank ? ` (${d.skillRank})` : ""}</div>`);
  L.push(...greens);
  for (const [trig, sid, text] of d.effects || []) {
    L.push(`<div class="tt-green">${esc(t("{label}:", { label: t(trig) }))} <a href="#/spell/${sid}">${esc(text)}</a></div>`);
  }
  if (d.set) {
    L.push(`<div class="tt-set"><div class="tt-gold">${esc(d.set.name)} (0/${d.set.items.length})</div>`);
    for (const [iid, n] of d.set.items) L.push(`<div class="tt-indent tt-muted">${esc(n)}</div>`);
    for (const [th, sid, text] of d.set.bonuses || []) L.push(`<div class="tt-muted">(${th}) ${t("Set:")} ${esc(text)}</div>`);
    L.push(`</div>`);
  }
  if (d.desc) L.push(`<div class="tt-gold">"${esc(d.desc)}"</div>`);
  if (d.sell) L.push(`<div>${t("Sell Price:")} ${money(d.sell)}</div>`);
  return `<div class="tt-body">${L.join("")}</div>`;
}

export function spellTooltipHTML(id, d) {
  const L = [];
  L.push(`<div class="tt-row"><span class="tt-name">${esc(d.name)}</span><span class="tt-muted">${esc(d.rank || "")}</span></div>`);
  const num = (x) => (+x.toFixed(2)).toLocaleString(NUM_LOCALE);
  const cost = d.cost ? (d.cost[0] ? `${d.cost[0]} ${POWER[d.cost[1]] || POWER[0]}` : t("{n}% of base {power}", { n: d.cost[2], power: POWER[d.cost[1]] || POWER[0] })) : "";
  const range = d.range ? t("{n} yd range", { n: num(d.range) }) : "";
  if (cost || range) L.push(`<div class="tt-row"><span>${cost}</span><span>${range}</span></div>`);
  const cast = d.cast ? t("{n} sec cast", { n: num(d.cast / 1000) }) : (d.desc ? t("Instant") : "");
  const cd = d.cooldown ? t("{time} cooldown", { time: secs(d.cooldown) }) : "";
  if (cast || cd) L.push(`<div class="tt-row"><span>${cast}</span><span>${cd}</span></div>`);
  if (d.level) L.push(`<div>${t("Requires Level {n}", { n: d.level })}</div>`);
  if (d.desc) L.push(`<div class="tt-gold">${nl2br(d.desc)}</div>`);
  return `<div class="tt-body">${L.join("")}</div>`;
}

export function questTooltipHTML(id, d) {
  return `<div class="tt-body"><div class="tt-name tt-gold">${esc(d.name)}</div>
    <div class="tt-muted">${t("Level {n}", { n: d.level || "?" })}${d.minLevel ? ` · ${t("Requires {n}", { n: d.minLevel })}` : ""}${d.zone ? ` · ${esc(d.zone)}` : ""}</div>
    ${d.objectives ? `<div style="margin-top:6px">${questText(d.objectives)}</div>` : ""}</div>`;
}

/** Item variant labels from the importer ("item level 60 · +8 Stamina, Rare", "identical copy", "Warlock") in the site language. */
export function variantText(label) {
  if (LANG === "en" || !label) return label;
  return String(label).split(" · ").map((part) => part.split(", ").map((x) => {
    let m;
    if ((m = x.match(/^item level (\d+)$/))) return t("item level {n}", { n: m[1] });
    if ((m = x.match(/^requires level (\d+)$/))) return t("requires level {n}", { n: m[1] });
    if ((m = x.match(/^([+-]\d+) (.+)$/))) return statLine(m[1], m[2]);
    return t(x);
  }).join(", ")).join(" · ");
}

export const NPC_RANK = tr({ 1: "Elite", 2: "Rare Elite", 3: "Boss", 4: "Rare" });
export const levelText = ([a, b] = []) => (a >= 63 || b >= 63 ? "??" : a && b && a !== b ? `${a}–${b}` : `${a || b || "?"}`);
export function npcTooltipHTML(id, d) {
  const react = t({ alliance: "Friendly to Alliance", horde: "Friendly to Horde", both: "Friendly", hostile: "Hostile" }[d.react] || "");
  return `<div class="tt-body"><div class="tt-name ${d.react === "hostile" ? "tt-hostile" : "tt-friendly"}">${esc(d.name)}</div>
    ${d.sub ? `<div class="tt-muted">&lt;${esc(d.sub)}&gt;</div>` : ""}
    <div>${t("Level {n}", { n: levelText(d.level) })}${d.rank ? ` ${NPC_RANK[d.rank]}` : ""}</div>
    ${d.spawns?.[0]?.zone ? `<div class="tt-muted">${esc(d.spawns[0].zone)}</div>` : ""}
    ${react ? `<div class="tt-muted">${react}</div>` : ""}
    ${d.starts?.length ? `<div class="tt-gold" style="margin-top:6px">${tn(d.starts.length, "Starts {n} quest", "Starts {n} quests")}</div>` : ""}</div>`;
}

// ------------------------------------------------------- tooltip engine ---
const tip = () => document.getElementById("tooltip");
let tipToken = 0;

export function showTooltip(html, x, y) {
  const t = tip();
  t.innerHTML = html;
  t.hidden = false;
  positionTooltip(x, y);
}
export function positionTooltip(x, y) {
  const t = tip();
  if (t.hidden) return;
  const pad = 14, w = t.offsetWidth, h = t.offsetHeight;
  let left = x + pad, top = y + pad;
  if (left + w > window.innerWidth - 8) left = Math.max(8, x - w - pad);
  if (top + h > window.innerHeight - 8) top = Math.max(8, window.innerHeight - h - 8);
  t.style.left = left + "px";
  t.style.top = top + "px";
}
export function hideTooltip() {
  tipToken++;
  tip().hidden = true;
}

export function installTooltips() {
  if (matchMedia("(hover: none)").matches) return; // touch devices: tap goes straight to the page
  document.addEventListener("mouseover", async (e) => {
    const a = e.target.closest("[data-tt]");
    if (!a) return;
    const [kind, id] = a.dataset.tt.split(":");
    const token = ++tipToken;
    const { clientX: x, clientY: y } = e;
    const d = await ({ item: getItem, spell: getSpell, quest: getQuest, npc: getNpc })[kind]?.(+id);
    if (!d || token !== tipToken) return;
    const html = { item: itemTooltipHTML, spell: spellTooltipHTML, quest: questTooltipHTML, npc: npcTooltipHTML }[kind](id, d);
    showTooltip(html, x, y);
  });
  document.addEventListener("mousemove", (e) => {
    if (e.target.closest("[data-tt]")) positionTooltip(e.clientX, e.clientY);
  });
  document.addEventListener("mouseout", (e) => {
    const a = e.target.closest("[data-tt]");
    if (a && !a.contains(e.relatedTarget)) hideTooltip();
  });
  // keyboard users: show the tooltip next to the focused link
  document.addEventListener("focusin", async (e) => {
    const a = e.target.closest?.("[data-tt]");
    if (!a || !a.matches(":focus-visible")) return;
    const [kind, id] = a.dataset.tt.split(":");
    const token = ++tipToken;
    const d = await ({ item: getItem, spell: getSpell, quest: getQuest, npc: getNpc })[kind]?.(+id);
    if (!d || token !== tipToken || document.activeElement !== a) return;
    const r = a.getBoundingClientRect();
    showTooltip({ item: itemTooltipHTML, spell: spellTooltipHTML, quest: questTooltipHTML, npc: npcTooltipHTML }[kind](id, d), r.left, r.bottom);
  });
  document.addEventListener("focusout", (e) => { if (e.target.closest?.("[data-tt]")) hideTooltip(); });
}
