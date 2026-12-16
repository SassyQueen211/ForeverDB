import {
  CONFIG, esc, nl2br, money, secs, fmtInt, iconHTML, link, getJSON, getIndex, getItem, getSpell, getQuest,
  loadLookups, installTooltips, hideTooltip, itemTooltipHTML, spellTooltipHTML, QUALITY, INV_TYPE, SLOT_FILTERS,
  itemClasses, subclassName, SCHOOLS, schoolName, schoolColor, POWER, classesFromMask, classColor, classIcon,
  svg, DIVIDER, pageHeader, seededShuffle, getNpc, NPC_RANK, levelText, setDataVersion, questText, setDataLocales, t, tn, LANG, variantText,
} from "./lib.js?v=20261203a";
import { talentPicker, talentCalc } from "./talents.js?v=20261203a";
import { mapsList, mapPage, mapViewer } from "./maps.js?v=20261203a";
import { npcPage, REACT } from "./npcs.js?v=20261203a";
import { itemSetList, itemSetPage, professionIndex, professionPage, factionList, factionPage } from "./extras.js?v=20261203a";
import { whatsNew, patchList, patchPage, itemChangesHTML } from "./whatsnew.js?v=20261203a";
import { lootFinder } from "./lootfinder.js?v=20261203a";
import { planner } from "./planner.js?v=20261203a";
import { comparePage } from "./compare.js?v=20261203a";
import { search, installSuggest, resultRow, TYPES, loadAll, filterWord } from "./search.js?v=20261203a";
import { decorateDetail, shortcutsHTML, wireShortcuts, shareUrl, DETAIL } from "./prefs.js?v=20261203a";
import { applyStatic, setLang, LANGS } from "./i18n.js?v=20261203a";

const app = document.getElementById("app");
let meta = { counts: {} };
let shareMeta = null; // data/share.json, written by tools/build_share_pages.py
const today = new Date().toISOString().slice(0, 10);

// ---------------------------------------------------------------- router ---
function parseHash() {
  const raw = location.hash.replace(/^#\/?/, "");
  const [path, qs] = raw.split("?");
  return { parts: path.split("/").filter(Boolean).map(decodeURIComponent), params: new URLSearchParams(qs || "") };
}

const SKELETON = `<div class="skeleton" aria-label="Loading"><div class="sk sk-title"></div><div class="sk sk-line"></div><div class="sk sk-block"></div></div>`;

async function route() {
  hideTooltip();
  const { parts, params } = parseHash();
  const [page, a, b] = parts;
  const section = { item: "items", spell: "spells", quest: "quests", map: "maps", npc: "npcs", itemset: "itemsets", profession: "professions", faction: "factions", patch: "patches" }[page] || page;
  document.querySelectorAll("[data-nav]").forEach((n) => n.classList.toggle("active", n.dataset.nav === section));
  document.querySelectorAll(".nav-group").forEach((g) => {
    g.querySelector(".nav-btn").classList.toggle("active", !!g.querySelector("a.active"));
    closeMenu(g);
  });
  app.innerHTML = SKELETON;
  try {
    switch (page) {
      case undefined: await home(); break;
      case "items": await itemList(params); break;
      case "item": await itemPage(+a); break;
      case "spells": await spellList(params); break;
      case "spell": await spellPage(+a); break;
      case "quests": await questList(params); break;
      case "quest": await questPage(+a); break;
      case "npcs": await npcList(params); break;
      case "npc": await npcPage(app, +a, notFound); break;
      case "itemsets": await itemSetList(app, params); break;
      case "itemset": await itemSetPage(app, +a, notFound); break;
      case "professions": await professionIndex(app); break;
      case "profession": await professionPage(app, a, params, notFound, b); break;
      case "factions": await factionList(app); break;
      case "faction": await factionPage(app, +a, params, notFound); break;
      case "lootfinder": await lootFinder(app, params); break;
      case "whatsnew": await whatsNew(app, params); break;
      case "patches": await patchList(app); break;
      case "patch": await patchPage(app, a, params, notFound); break;
      case "planner": await planner(app, a, params); break;
      case "compare": await comparePage(app, params); break;
      case "maps": await mapsList(app, params); break;
      case "map": await mapPage(app, a, notFound); break;
      case "talents": a ? await talentCalc(app, a, b) : await talentPicker(app); break;
      case "search": await searchPage(params.get("q") || "", params.get("type") || ""); break;
      default: notFound();
    }
  } catch (err) {
    console.error(err);
    app.innerHTML = `${pageHeader(t("Something went wrong"))}<p class="empty">${esc(err.message)}</p>`;
  }
  if (DETAIL[page] && a && !app.querySelector(".empty")) decorateDetail(app, page, `#/${page}/${a}`, shareUrl(page, a, shareMeta));
  const title = app.querySelector("h1")?.textContent;
  document.title = title && page ? `${title} · ${CONFIG.siteName}` : CONFIG.siteName;
}

// header dropdown menus
function closeMenu(g) {
  g.querySelector(".nav-btn").setAttribute("aria-expanded", "false");
  g.querySelector(".nav-menu").hidden = true;
}
function installNav() {
  const groups = [...document.querySelectorAll(".nav-group")];
  for (const g of groups) {
    const btn = g.querySelector(".nav-btn");
    btn.onclick = (e) => {
      e.stopPropagation();
      const open = btn.getAttribute("aria-expanded") !== "true";
      groups.forEach(closeMenu);
      btn.setAttribute("aria-expanded", String(open));
      g.querySelector(".nav-menu").hidden = !open;
    };
  }
  document.addEventListener("click", (e) => { if (!e.target.closest(".nav-group")) groups.forEach(closeMenu); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") groups.forEach(closeMenu); });
}

function notFound(what = "Page") {
  app.innerHTML = `${pageHeader(t(`${what} not found`))}<p class="empty">${t("It may not exist in the current data.")} <a href="#/">${t("Back to the home page")}</a>.</p>`;
}

const sectionHead = (title, sub, href, linkText) => `<div class="section-head"><h2>${title}${sub ? ` <small>${sub}</small>` : ""}</h2>
  ${href ? `<a href="${href}">${linkText} →</a>` : ""}</div>`;

// ------------------------------------------------------------------ home ---
// A search engine for the game: one big search box with live suggestions.
async function home() {
  const c = meta.counts || {};
  const mapCount = (await getIndex("maps")).length;
  const counts = [[c.items, "items", "{n} items"], [c.npcs, "npcs", "{n} NPCs"], [c.quests, "quests", "{n} quests"], [c.spells, "spells", "{n} spells"], [mapCount, "maps", "{n} maps"]]
    .filter(([n]) => n).map(([n, l, label]) => `<a href="#/${l}">${tn(n, label, label)}</a>`).join(" · ");
  app.innerHTML = `
    <section class="engine">
      ${svg("i-emblem", "hero-emblem")}
      <h1 class="hero-title gold-text">${esc(CONFIG.siteName)}</h1>
      <p class="engine-sub">${t("Search everything in World of Warcraft: Forever")}</p>
      <form class="search-box engine-box" id="hero-search" role="search" autocomplete="off">
        <div class="field-ico">${svg("i-search", "search-ico")}
          <input type="search" id="hero-q" placeholder="${t("Search items, NPCs, quests, zones, dungeons…")}" aria-label="${t("Search")}"
            role="combobox" aria-expanded="false" aria-controls="suggest" aria-autocomplete="list" autofocus>
          <ul class="suggest" id="suggest" role="listbox" hidden></ul>
        </div>
        <button class="btn primary">${t("Search")}</button>
      </form>
      ${counts ? `<p class="engine-counts">${counts}</p>` : ""}
      <nav class="engine-tools" aria-label="${t("Tools")}">
        <a href="#/talents">${svg("i-tree")}${t("Talent Calculator")}</a><a href="#/planner">${svg("i-sword")}${t("Gear Planner")}</a>
        <a href="#/lootfinder">${svg("i-gate")}${t("Loot Finder")}</a><a href="#/whatsnew">${svg("i-gem")}${t("What's New in Forever")}</a>
      </nav>
      <div id="shortcuts">${shortcutsHTML()}</div>
      <p class="engine-tip muted small">${t("Tip: narrow it down with {a}, {b}, {c}, {d} or {e}.", { a: "<code>type:npc</code>", b: "<code>ilvl:60</code>",
        c: "<code>lvl:20-30</code>", d: `<code>slot:${esc(filterWord(INV_TYPE[1]))}</code>`, e: `<code>q:${esc(filterWord(QUALITY[4]))}</code>` })}</p>
    </section>`;
  const input = document.getElementById("hero-q");
  document.getElementById("hero-search").onsubmit = (e) => {
    e.preventDefault();
    location.hash = `#/search?q=${encodeURIComponent(input.value.trim())}`;
  };
  installSuggest(input, document.getElementById("suggest"));
  const sc = document.getElementById("shortcuts");
  const redraw = () => { sc.innerHTML = shortcutsHTML(); wireShortcuts(sc, redraw); };
  wireShortcuts(sc, redraw);
  input.focus();
}

// ------------------------------------------------------- list framework ---
/**
 * Generic filterable, sortable, paginated table over an in-memory index.
 * filters: [{key, label, type:"text"|"select"|"number"|"checkbox", options, default}]
 */
async function listPage({ title, icon, subtitle, note = "", kind, params, filters, columns, match, defaultSort, empty }) {
  const index = await getIndex(kind);
  const state = Object.fromEntries(filters.map((f) => [f.key, params.get(f.key) ?? f.default ?? ""]));
  let sort = params.get("sort") || defaultSort;
  let page = +(params.get("page") || 1);

  const control = (f) => {
    const v = state[f.key];
    if (f.type === "select") {
      const opts = typeof f.options === "function" ? f.options(state) : f.options;
      return `<label class="field"><span>${t(f.label)}</span><select data-key="${f.key}">
        <option value="">${t("Any")}</option>${opts.map(([val, txt]) => `<option value="${esc(val)}" ${String(val) === v ? "selected" : ""}>${esc(txt)}</option>`).join("")}
      </select></label>`;
    }
    if (f.type === "checkbox") {
      return `<label class="field check"><input type="checkbox" data-key="${f.key}" ${v === "1" ? "checked" : ""}> <span>${t(f.label)}</span></label>`;
    }
    return `<label class="field ${f.type === "number" ? "narrow" : "grow"}"><span>${t(f.label)}</span>
      <input type="${f.type === "number" ? "number" : "search"}" data-key="${f.key}" value="${esc(v)}" placeholder="${esc(f.placeholder ? t(f.placeholder) : "")}" ${f.type === "number" ? 'min="0" max="100"' : ""}></label>`;
  };

  app.innerHTML = `${pageHeader(t(title), subtitle(index.length), icon)}${note}
    <form class="filters" id="filters" onsubmit="return false">${filters.map(control).join("")}
      <button type="button" class="btn ghost" id="clear">${t("Clear")}</button></form>
    <div class="result-bar"><span class="chip count-chip" id="count"></span><div class="pager" id="pager-top"></div></div>
    <div class="table-wrap"><table class="list"><thead><tr>${columns.map((c, i) =>
      `<th data-sort="${i}" class="${c.num ? "num" : ""}" scope="col"><button type="button">${t(c.label)}</button></th>`).join("")}</tr></thead>
      <tbody id="rows"></tbody></table></div>
    <div class="result-bar"><span></span><div class="pager" id="pager-bottom"></div></div>`;

  const writeURL = () => {
    const p = new URLSearchParams();
    for (const f of filters) if (state[f.key] !== "" && state[f.key] !== (f.default ?? "")) p.set(f.key, state[f.key]);
    for (const f of filters) if ((f.default ?? "") !== "" && state[f.key] === "") p.set(f.key, "");
    if (sort !== defaultSort) p.set("sort", sort);
    if (page > 1) p.set("page", page);
    history.replaceState(null, "", `#/${kind}${p.toString() ? "?" + p : ""}`);
  };

  const render = () => {
    let rows = index.filter((r) => match(r, state));
    const [col, dir] = sort.split(":");
    const c = columns[+col];
    if (c?.sortValue) {
      const m = dir === "desc" ? -1 : 1;
      rows = rows.slice().sort((a, b) => {
        const x = c.sortValue(a), y = c.sortValue(b);
        return (x < y ? -1 : x > y ? 1 : 0) * m;
      });
    }
    const pages = Math.max(1, Math.ceil(rows.length / CONFIG.pageSize));
    page = Math.min(Math.max(1, page), pages);
    const slice = rows.slice((page - 1) * CONFIG.pageSize, page * CONFIG.pageSize);
    document.getElementById("count").textContent = tn(rows.length, "{n} result", "{n} results");
    document.getElementById("rows").innerHTML = slice.length
      ? slice.map((r) => `<tr>${columns.map((c) => `<td class="${c.num ? "num" : ""}">${c.cell(r)}</td>`).join("")}</tr>`).join("")
      : `<tr><td colspan="${columns.length}" class="empty">${index.length ? t("Nothing matches these filters.") : t(empty)}</td></tr>`;
    const pager = pages > 1 ? `<button class="btn ghost" data-page="${page - 1}" ${page === 1 ? "disabled" : ""}>‹ ${t("Prev")}</button>
      <span>${t("Page {p} of {n}", { p: fmtInt(page), n: fmtInt(pages) })}</span>
      <button class="btn ghost" data-page="${page + 1}" ${page === pages ? "disabled" : ""}>${t("Next")} ›</button>` : "";
    document.getElementById("pager-top").innerHTML = pager;
    document.getElementById("pager-bottom").innerHTML = pager;
    app.querySelectorAll("th[data-sort]").forEach((th) => {
      const [sc, sd] = sort.split(":");
      th.setAttribute("aria-sort", th.dataset.sort === sc ? (sd === "desc" ? "descending" : "ascending") : "none");
    });
    writeURL();
  };

  const form = document.getElementById("filters");
  let timer;
  form.addEventListener("input", (e) => {
    const el = e.target;
    if (!el.dataset.key) return;
    state[el.dataset.key] = el.type === "checkbox" ? (el.checked ? "1" : "") : el.value;
    // dependent selects (e.g. subclass depends on class) need re-rendering
    const dependents = filters.filter((f) => f.dependsOn === el.dataset.key);
    for (const f of dependents) {
      state[f.key] = "";
      form.querySelector(`[data-key="${f.key}"]`).closest("label").outerHTML = control(f);
    }
    page = 1;
    clearTimeout(timer);
    timer = setTimeout(render, el.type === "search" || el.type === "number" ? 150 : 0);
  });
  document.getElementById("clear").onclick = () => {
    for (const f of filters) state[f.key] = f.default ?? "";
    location.hash = `#/${kind}`;
    route();
  };
  app.querySelector("thead").addEventListener("click", (e) => {
    const th = e.target.closest("th");
    if (!th) return;
    const [sc, sd] = sort.split(":");
    const numeric = columns[+th.dataset.sort].num;
    sort = th.dataset.sort === sc ? `${sc}:${sd === "desc" ? "asc" : "desc"}` : `${th.dataset.sort}:${numeric ? "desc" : "asc"}`;
    render();
  });
  for (const pager of app.querySelectorAll(".pager")) {
    pager.addEventListener("click", (e) => {
      const b = e.target.closest("[data-page]");
      if (b && !b.disabled) {
        page = +b.dataset.page;
        render();
        app.querySelector(".filters").scrollIntoView({ block: "start" });
      }
    });
  }
  render();
}

const textMatch = (name, q) => !q || name.toLowerCase().includes(q.toLowerCase().trim());
const inRange = (v, lo, hi) => (lo === "" || v >= +lo) && (hi === "" || v <= +hi);
const EMPTY = "No data has been imported yet. See the README for how to import WoW: Forever data.";
const fromBuild = () => (meta.build ? ` ${t("from client build {b}", { b: esc(meta.build) })}` : "");

// ----------------------------------------------------------------- items ---
async function itemList(params) {
  const classes = itemClasses();
  const slotMap = Object.fromEntries(SLOT_FILTERS);
  await listPage({
    title: "Items", icon: "i-sword", kind: "items", params, defaultSort: "0:asc", empty: EMPTY,
    subtitle: (n) => `${t("{n} weapons, armor and treasures", { n: fmtInt(n) })}${fromBuild()}`,
    filters: [
      { key: "q", label: "Name", type: "text", placeholder: "e.g. sword" },
      { key: "quality", label: "Quality", type: "select", options: QUALITY.map((q, i) => [i, q]) },
      { key: "class", label: "Type", type: "select", options: Object.entries(classes).map(([k, v]) => [k, v.name]) },
      { key: "sub", label: "Subtype", type: "select", dependsOn: "class",
        options: (s) => Object.entries(classes[s.class]?.subs || {}).map(([k, v]) => [k, v]) },
      { key: "slot", label: "Slot", type: "select", options: SLOT_FILTERS.map(([n]) => [n, t(n)]) },
      { key: "minreq", label: "Min req. level", type: "number" },
      { key: "maxreq", label: "Max req. level", type: "number" },
    ],
    match: (r, s) => textMatch(r[1], s.q) && (s.quality === "" || r[2] === +s.quality) &&
      (s.class === "" || r[5] === +s.class) && (s.sub === "" || r[6] === +s.sub) &&
      (s.slot === "" || (slotMap[s.slot] || []).includes(r[7])) && inRange(r[4], s.minreq, s.maxreq),
    columns: [
      { label: "Name", cell: (r) => `<span class="name-cell">${iconHTML(r[8], r[1], "sm", r[2])}${link.item(r[0], r[1], r[2])}${r[10] ? ` <span class="variant">${esc(variantText(r[10]))}</span>` : ""}</span>`, sortValue: (r) => r[1].toLowerCase() },
      { label: "Item level", num: true, cell: (r) => r[3], sortValue: (r) => r[3] },
      { label: "Req.", num: true, cell: (r) => r[4] || "", sortValue: (r) => r[4] },
      { label: "Slot", cell: (r) => INV_TYPE[r[7]] || "", sortValue: (r) => INV_TYPE[r[7]] || "" },
      { label: "Type", cell: (r) => esc(subclassName(r[5], r[6]) || classes[r[5]]?.name || ""), sortValue: (r) => subclassName(r[5], r[6]) },
    ],
  });
}

const factsHTML = (facts) => `<dl class="facts">${facts.map(([k, v]) => `<dt>${t(k)}</dt><dd>${v}</dd>`).join("")}</dl>`;

async function itemPage(id) {
  const d = await getItem(id);
  if (!d) return notFound("Item");
  const classes = itemClasses();
  const cls = classes[d.class]?.name || "";
  const sub = subclassName(d.class, d.subclass);
  const facts = [
    ["Item level", d.ilvl], ["Required level", d.req || t("None")], ["Quality", `<span class="q${d.quality}">${QUALITY[d.quality] || "?"}</span>`],
    ["Type", esc([cls, sub].filter(Boolean).join(" · "))], ["Slot", INV_TYPE[d.inv] || "—"],
    d.classes && ["Classes", esc(classesFromMask(d.classes).join(", "))],
    d.forClasses && ["Version for", `${esc(classesFromMask(d.forClasses).join(", "))} <span class="muted small">${t("(only that class's quest gives it)")}</span>`],
    d.stack > 1 && ["Stacks to", d.stack], d.buy && ["Buy price", money(d.buy)], d.sell && ["Sell price", money(d.sell)],
    ["Item ID", id],
  ].filter(Boolean);
  let questHTML = "";
  if (d.quest) {
    const q = await getQuest(d.quest);
    questHTML = `<section class="panel"><h2>${t("Starts a quest")}</h2><p>${q ? link.quest(d.quest, q.name) : `${t("Quest")} #${d.quest}`}</p></section>`;
  }
  const crumbs = [`<a href="#/items">${t("Items")}</a>`, cls && `<a href="#/items?class=${d.class}">${esc(cls)}</a>`,
    sub && `<a href="#/items?class=${d.class}&sub=${d.subclass}">${esc(sub)}</a>`].filter(Boolean).join(" › ");
  const tags = [d.forClasses && t("{classes} version", { classes: classesFromMask(d.forClasses).join(" / ") }), QUALITY[d.quality], INV_TYPE[d.inv],
    d.req > 1 && t("Requires Level {n}", { n: d.req }), t("Item level {n}", { n: d.ilvl })].filter(Boolean);
  app.innerHTML = `
    <nav class="breadcrumbs" aria-label="Breadcrumb">${crumbs}</nav>
    <div class="detail-hero" style="--tint: var(--q${d.quality})">${iconHTML(d.icon, d.name, "xl", d.quality)}
      <div><h1 class="q${d.quality}">${esc(d.name)}</h1>
        <div class="tags">${tags.map((x) => `<span class="chip">${esc(x)}</span>`).join("")}</div></div></div>
    <div class="detail-grid">
      <div><p class="inspect-label">${t("In-game tooltip")}</p><div class="tooltip static">${itemTooltipHTML(id, d)}</div></div>
      <div class="side">
        <section class="panel"><h2>${t("Quick Facts")}</h2>${factsHTML(facts)}</section>
        ${questHTML}
        ${d.twins?.length ? `<section class="panel twins"><h2>${t("Other items with this name")}</h2>
          <p class="muted small">${t("This one:")} <strong>${esc(variantText(d.variant))}</strong></p>
          <ul class="plain">${d.twins.map(([tid, lab]) => `<li><a href="#/item/${tid}" data-tt="item:${tid}" class="q${d.quality}">${esc(d.name)}</a> <span class="variant">${esc(variantText(lab))}</span></li>`).join("")}</ul></section>` : ""}
        ${await itemChangesHTML(id)}
        ${d.effects?.length ? `<section class="panel"><h2>${t("Effects")}</h2><ul class="plain">${d.effects.map(([trig, sid, txt]) =>
          `<li><span class="muted">${esc(t("{label}:", { label: t(trig) }))}</span> ${link.spell(sid, txt)}</li>`).join("")}</ul></section>` : ""}
        ${d.set ? `<section class="panel"><h2>${d.set.id ? `<a href="#/itemset/${d.set.id}">${esc(d.set.name)}</a>` : esc(d.set.name)}</h2><ul class="plain">${d.set.items.map(([iid, n]) =>
          `<li>${iid === id ? `<strong>${esc(n)}</strong>` : link.item(iid, n, d.quality)}</li>`).join("")}</ul></section>` : ""}
      </div>
    </div>
    ${obtainHTML(d, new Set((await getIndex("npcs")).map((r) => r[0])))}
    ${await usedForHTML(id)}`;
}

// "How to obtain": crafting (Forever client), quests (QuestieDB), drops/vendors/containers (Classic + QuestieDB)
const pct = (c) => (c == null ? `<span class="muted">—</span>` : c >= 10 ? `${Math.round(c)}%` : c >= 1 ? `${+c.toFixed(1)}%` : `${+c.toFixed(2)}%`);
const more = (shown, total, what) => (total > shown ? `<p class="muted small more">${t(`+ {n} more ${what}`, { n: fmtInt(total - shown) })}</p>` : "");

function obtainHTML(d, npcIds = new Set()) {
  const npc = (nid, name) => (npcIds.has(nid) ? link.npc(nid, name) : esc(name));
  const s = d.sources || {};
  const blocks = [];
  if (d.created?.length) {
    blocks.push(`<section class="panel obtain"><h2>${t("Crafted")}</h2><ul class="plain">${d.created.map(([sid, name, skill, low, high]) =>
      `<li>${link.spell(sid, name)} <span class="muted">· ${esc(skill || t("Profession"))}${low || high ? ` · ${t("skill-ups")} <span class="skill-y">${low}</span>–<span class="skill-g">${high}</span>` : ""}</span></li>`).join("")}</ul></section>`);
  }
  if (s.quests?.length) {
    blocks.push(`<section class="panel obtain"><h2>${t("Quest Reward")}</h2><ul class="plain">${s.quests.map(([qid, name, lvl]) =>
      `<li>${link.quest(qid, name)}${lvl ? ` <span class="muted small">${t("level {n}", { n: lvl })}</span>` : ""}</li>`).join("")}</ul>${more(s.quests.length, s.questCount, "quests")}</section>`);
  }
  if (s.drops?.length) {
    blocks.push(`<section class="panel obtain wide"><h2>${t("Dropped By")}</h2><div class="mini-wrap"><table class="mini"><thead><tr><th>${t("Creature")}</th><th>${t("Zone")}</th><th class="num">${t("Chance")}</th></tr></thead><tbody>
      ${s.drops.map(([nid, name, zone, c]) => `<tr><td>${npc(nid, name)}</td><td class="muted">${esc(zone)}</td><td class="num">${pct(c)}</td></tr>`).join("")}
      </tbody></table></div>${more(s.drops.length, s.dropCount, "creatures")}</section>`);
  }
  if (s.objects?.length) {
    blocks.push(`<section class="panel obtain"><h2>${t("Found In")}</h2><table class="mini"><tbody>
      ${s.objects.map(([name, c]) => `<tr><td>${esc(name)}</td><td class="num">${pct(c)}</td></tr>`).join("")}
      </tbody></table>${more(s.objects.length, s.objectCount, "objects")}</section>`);
  }
  if (s.containers?.length) {
    blocks.push(`<section class="panel obtain"><h2>${t("Contained In")}</h2><table class="mini"><tbody>
      ${s.containers.map(([iid, name, q, c]) => `<tr><td>${link.item(iid, name, q)}</td><td class="num">${pct(c)}</td></tr>`).join("")}
      </tbody></table></section>`);
  }
  if (s.vendors?.length) {
    blocks.push(`<section class="panel obtain"><h2>${t("Sold By")}</h2>${d.buy ? `<p class="small">${t("Price:")} ${money(d.buy)}</p>` : ""}<ul class="plain">
      ${s.vendors.map(([nid, name, zone]) => `<li>${npc(nid, name)}${zone ? ` <span class="muted small">· ${esc(zone)}</span>` : ""}</li>`).join("")}
      </ul>${more(s.vendors.length, s.vendorCount, "vendors")}</section>`);
  }
  const extra = [s.skinning && tn(s.skinning, "Skinned from {n} creature", "Skinned from {n} creatures"),
    s.pickpocket && tn(s.pickpocket, "Pickpocketed from {n} creature", "Pickpocketed from {n} creatures")].filter(Boolean);
  if (extra.length) blocks.push(`<section class="panel obtain"><h2>${t("Gathered")}</h2><ul class="plain">${extra.map((t) => `<li>${t}</li>`).join("")}</ul></section>`);
  if (!blocks.length) {
    // only quest / reagent items without a source are left after import (the rest are removed by import_db2.py)
    return `<section class="obtain-section">${sectionHead(t("How to Obtain"))}
      <div class="banner note no-source"><strong>${t("No source listed.")}</strong> ${t("This item is kept because a quest or a recipe uses it, but the drop, vendor and crafting data the Codex uses doesn't say where it comes from. Typical answers are disenchanting, the quest giver handing it to you, or using another item.")}</div></section>`;
  }
  const classicBits = s.drops || s.objects || s.containers || s.vendors || s.skinning || s.pickpocket;
  return `<section class="obtain-section">${sectionHead(t("How to Obtain"))}
    <div class="obtain-grid">${blocks.join("")}</div>
    ${classicBits ? `<p class="muted small obtain-note">${t("Drop chances, vendors and containers come from WoW Classic data ({cm}) and {qdb}, so Forever may differ. Crafting comes from the Forever game client.",
      { cm: `<a href="https://github.com/cmangos/classic-db">CMaNGOS</a>`, qdb: `<a href="https://github.com/Questie/QuestieDB">QuestieDB</a>` })}</p>` : ""}</section>`;
}

// "Used For": recipes that use the item as a reagent and quests that ask for it (tools/import_extras.py)
const USED_SHOWN = 12;
async function usedForHTML(id) {
  const u = (await getJSON(`usedfor/${Math.floor(id / 1000)}.json`).catch(() => ({})))[id];
  if (!u) return "";
  const profs = Object.fromEntries((await getIndex("professions")).map((r) => [r[0], r[1]]));
  const split = (list, row, wrap) => {
    const head = list.slice(0, USED_SHOWN).map(row).join(""), rest = list.slice(USED_SHOWN).map(row).join("");
    return wrap(head) + (rest ? `<details class="loot-more"><summary>${t("Show {n} more", { n: fmtInt(list.length - USED_SHOWN) })}</summary>${wrap(rest)}</details>` : "");
  };
  const blocks = [];
  if (u.recipes?.length) {
    const row = ([slug, rid, rname, made, cnt, learn, q, icon]) => `<tr>
      <td><span class="name-cell">${made ? `${iconHTML(icon, rname, "sm", q)}${link.item(made, rname, q)}` : link.spell(rid, rname)}</span></td>
      <td><a href="#/profession/${esc(slug)}">${esc(profs[slug] || slug)}</a></td><td class="num">${learn || ""}</td><td class="num">×${cnt}</td></tr>`;
    blocks.push(`<section class="panel obtain wide"><h2>${t("Reagent For")} <small class="muted">${fmtInt(u.recipes.length)}</small></h2>${split(u.recipes, row,
      (body) => `<div class="mini-wrap"><table class="mini"><thead><tr><th>${t("Recipe")}</th><th>${t("Profession")}</th><th class="num">${t("Skill")}</th><th class="num">${t("Needs")}</th></tr></thead><tbody>${body}</tbody></table></div>`)}</section>`);
  }
  if (u.quests?.length) {
    const row = ([qid, name, lvl, cnt, side]) => `<li>${link.quest(qid, name)}${cnt > 1 ? ` <span class="muted">×${cnt}</span>` : ""}
      <span class="muted small">· ${t("level {n}", { n: lvl || "?" })}${side && side !== "Both" ? ` · <span class="side-${esc(side.toLowerCase())}">${esc(t(side))}</span>` : ""}</span></li>`;
    blocks.push(`<section class="panel obtain"><h2>${t("Needed For Quests")} <small class="muted">${fmtInt(u.quests.length)}</small></h2>${split(u.quests, row, (body) => `<ul class="plain">${body}</ul>`)}</section>`);
  }
  return `<section class="obtain-section">${sectionHead(t("Used For"))}<div class="obtain-grid">${blocks.join("")}</div></section>`;
}

// ---------------------------------------------------------------- spells ---
// index row: [id, name, rank, schoolMask, icon, hasDesc]
async function spellList(params) {
  await listPage({
    title: "Spells", icon: "i-flame", kind: "spells", params, defaultSort: "0:asc", empty: EMPTY,
    subtitle: (n) => `${t("{n} abilities, auras and effects", { n: fmtInt(n) })}${fromBuild()}`,
    filters: [
      { key: "q", label: "Name", type: "text", placeholder: "e.g. fireball" },
      { key: "school", label: "School", type: "select", options: SCHOOLS.map(([b, n]) => [b, n]) },
      { key: "desc", label: "Only spells with a description", type: "checkbox", default: "1" },
    ],
    match: (r, s) => textMatch(r[1], s.q) && (s.school === "" || (r[3] & +s.school)) && (s.desc !== "1" || r[5]),
    columns: [
      { label: "Name", cell: (r) => `<span class="name-cell">${iconHTML(r[4], r[1], "sm")}${link.spell(r[0], r[1])}</span>`, sortValue: (r) => r[1].toLowerCase() },
      { label: "Rank", cell: (r) => esc(r[2]), sortValue: (r) => r[2] },
      { label: "School", cell: (r) => `<span style="color:${schoolColor(r[3])}">${schoolName(r[3])}</span>`, sortValue: (r) => schoolName(r[3]) },
      { label: "ID", num: true, cell: (r) => r[0], sortValue: (r) => r[0] },
    ],
  });
}

async function spellPage(id) {
  const d = await getSpell(id);
  if (!d) return notFound("Spell");
  const facts = [
    ["School", `<span style="color:${schoolColor(d.school)}">${schoolName(d.school)}</span>`],
    d.cast !== undefined && ["Cast time", d.cast ? secs(d.cast) : t("Instant")],
    d.duration && ["Duration", d.duration > 0 ? secs(d.duration) : t("Until cancelled")], d.range && ["Range", t("{n} yd", { n: fmtInt(+d.range.toFixed(1)) })],
    d.cooldown && ["Cooldown", secs(d.cooldown)],
    d.cost && ["Cost", d.cost[0] ? `${d.cost[0]} ${POWER[d.cost[1]] || POWER[0]}` : t("{n}% of base {power}", { n: d.cost[2], power: POWER[d.cost[1]] || POWER[0] })],
    d.level && ["Level", d.level], ["Spell ID", id],
  ].filter(Boolean);
  const tal = d.talent;
  const tags = [d.rank, schoolName(d.school), tal && t("{cls} talent", { cls: tal[1] })].filter(Boolean);
  app.innerHTML = `
    <nav class="breadcrumbs" aria-label="Breadcrumb"><a href="#/spells">${t("Spells")}</a> › <a href="#/spells?school=${[...SCHOOLS].reverse().find(([b]) => d.school & b)?.[0] || 1}">${schoolName(d.school)}</a></nav>
    <div class="detail-hero" style="--tint: ${schoolColor(d.school)}">${iconHTML(d.icon, d.name, "xl")}
      <div><h1>${esc(d.name)}</h1><div class="tags">${tags.map((x) => `<span class="chip">${esc(x)}</span>`).join("")}</div></div></div>
    <div class="detail-grid">
      <div><p class="inspect-label">${t("In-game tooltip")}</p><div class="tooltip static">${spellTooltipHTML(id, d)}</div></div>
      <div class="side">
        <section class="panel"><h2>${t("Quick Facts")}</h2>${factsHTML(facts)}</section>
        ${d.aura ? `<section class="panel"><h2>${t("Buff / Debuff Text")}</h2><p>${nl2br(d.aura)}</p></section>` : ""}
        ${tal ? `<section class="panel"><h2>${t("Talent")}</h2><p>${t("Rank {r} of {n} in the {tree} tree.", { r: tal[3], n: tal[4], tree: `<strong>${esc(tal[2])}</strong>` })}</p>
          <a class="btn" href="#/talents/${esc(tal[0])}">${svg("i-tree")} ${t("Open the {cls} calculator", { cls: esc(tal[1]) })}</a></section>` : ""}
        ${d.items?.length ? `<section class="panel"><h2>${t("Items With This Effect")}</h2><ul class="plain">${d.items.map(([iid, n, q]) =>
          `<li>${link.item(iid, n, q)}</li>`).join("")}</ul></section>` : ""}
      </div>
    </div>`;
}

// ---------------------------------------------------------------- quests ---
// index row: [id, name, level, minLevel, side, zone]
const CLASSIC_NOTE = `<div class="banner note">${t("Quest data is from {wc} until a WoW: Forever quest database is available, so Forever's new and changed quests aren't included yet. Source: {src} (GPL-3.0).",
  { wc: "<strong>WoW Classic (1.12)</strong>", src: `<a href="https://github.com/cmangos/classic-db">CMaNGOS classic-db</a>` })}</div>`;
const QUESTIE = `<a href="https://github.com/Questie/QuestieDB">QuestieDB</a>`;
const questListNote = () => {
  const m = meta.questMeta || {};
  return `<div class="banner note">${t("WoW: Forever quests from {src} (GPL-3.0): quest givers, objectives, chains, reputation and XP.", { src: `${QUESTIE}${m.version ? ` ${esc(m.version)}` : ""}` })}
    ${m.foreverOnly ? t("Story text and item rewards aren't in that data, so they're borrowed from WoW Classic where a quest existed there; the {n} quests new to Forever show objectives only.", { n: fmtInt(m.foreverOnly) })
      : t("Story text and item rewards aren't in that data, so they're borrowed from WoW Classic where a quest existed there.")}
    ${LANG === "en" ? "" : meta.storyText?.[LANG] ? t("Quest names and objectives in this language come from QuestieDB, and the story text from {src} (GPL-2.0) where it matches the Classic text; the rest is in English.", { src: AZEROTH })
      : t("Quest names and objectives in this language come from QuestieDB; the story text is only available in English.")}</div>`;
};
const AZEROTH = `<a href="https://github.com/azerothcore/azerothcore-wotlk">AzerothCore</a>`;
/** In other languages: is this quest's story text translated (tools/import_locale.py marks it storyTr)? */
const storyNote = (d) => (LANG === "en" || !(d.desc || d.completion) ? ""
  : d.storyTr ? ` ${t("The translated story text is from {src} (GPL-2.0).", { src: AZEROTH })}` : ` ${t("The story text is only available in English.")}`);
const QUEST_NOTE = {
  "questiedb+classic": (d) => `<div class="banner note">${t("Story text and item rewards on this page are from {wc} and may differ in Forever. Quest givers, objectives, reputation and XP are Forever data from {src}.",
    { wc: "<strong>WoW Classic</strong>", src: QUESTIE })}${storyNote(d)}</div>`,
  questiedb: () => `<div class="banner note"><strong>${t("New in WoW: Forever.")}</strong> ${t("Quest givers, objectives, reputation and XP come from {src}; story text and item rewards for new quests aren't in any public dataset yet.", { src: QUESTIE })}</div>`,
  classic: (d) => CLASSIC_NOTE.replace(/<\/div>\s*$/, `${storyNote(d)}</div>`),
};

const newBadge = () => `<span class="new-badge" title="${esc(t("New in WoW: Forever"))}">${t("Forever")}</span>`;

async function questList(params) {
  const index = await getIndex("quests");
  const newIds = new Set((await getJSON("whatsnew/summary.json").catch(() => ({}))).quests || []);
  const zones = [...new Set(index.map((r) => r[5]).filter(Boolean))].sort();
  await listPage({
    title: "Quests", icon: "i-scroll", kind: "quests", params, defaultSort: "0:asc",
    subtitle: (n) => t("{n} quests to discover", { n: fmtInt(n) }),
    note: meta.questSource === "classic" ? CLASSIC_NOTE : meta.questSource === "questiedb" ? questListNote() : "",
    empty: "No quest data has been imported yet. Quest details aren't stored in the game files, so they need a separate source (see the README).",
    filters: [
      { key: "q", label: "Name", type: "text" },
      { key: "side", label: "Faction", type: "select", options: [["Alliance", t("Alliance")], ["Horde", t("Horde")], ["Both", t("Both")]] },
      { key: "zone", label: "Zone", type: "select", options: zones.map((z) => [z, z]) },
      { key: "new", label: "Origin", type: "select", options: [["new", t("New in Forever")], ["old", t("Also in Classic")]] },
      { key: "min", label: "Min level", type: "number" },
      { key: "max", label: "Max level", type: "number" },
    ],
    match: (r, s) => textMatch(r[1], s.q) && (s.new === "" || (s.new === "new") === newIds.has(r[0])) && (s.side === "" || r[4] === s.side) && (s.zone === "" || r[5] === s.zone) && inRange(r[2], s.min, s.max),
    columns: [
      { label: "Name", cell: (r) => `${link.quest(r[0], r[1])}${newIds.has(r[0]) ? ` ${newBadge()}` : ""}`, sortValue: (r) => r[1].toLowerCase() },
      { label: "Level", num: true, cell: (r) => r[2] || "", sortValue: (r) => r[2] },
      { label: "Req.", num: true, cell: (r) => r[3] || "", sortValue: (r) => r[3] },
      { label: "Faction", cell: (r) => `<span class="side side-${esc(r[4]).toLowerCase()}">${esc(t(r[4]))}</span>`, sortValue: (r) => r[4] },
      { label: "Zone", cell: (r) => esc(r[5]), sortValue: (r) => r[5] },
    ],
  });
}

// ------------------------------------------------------------------ npcs ---
// index row: [id, name, minLevel, maxLevel, rank, zone, subname, reaction, isVendor, questsStarted]
async function npcList(params) {
  const index = await getIndex("npcs");
  const zones = [...new Set(index.map((r) => r[5]).filter(Boolean))].sort();
  const react = (r) => REACT[r[7]] || REACT.hostile;
  await listPage({
    title: "NPCs", icon: "i-npc", kind: "npcs", params, defaultSort: "0:asc",
    subtitle: (n) => t("{n} creatures and characters", { n: fmtInt(n) }),
    empty: "No NPC data yet. Run tools/import_npcs.py (see the README).",
    filters: [
      { key: "q", label: "Name", type: "text" },
      { key: "zone", label: "Zone", type: "select", options: zones.map((z) => [z, z]) },
      { key: "rank", label: "Rank", type: "select", options: [["1", NPC_RANK[1]], ["2", NPC_RANK[2]], ["4", NPC_RANK[4]], ["3", NPC_RANK[3]]] },
      { key: "role", label: "Role", type: "select", options: [["quest", t("Quest giver")], ["vendor", t("Vendor")]] },
      { key: "min", label: "Min level", type: "number" },
      { key: "max", label: "Max level", type: "number" },
    ],
    match: (r, s) => (textMatch(r[1], s.q) || (!!s.q && (textMatch(r[6], s.q) || (r.en && textMatch(r.en, s.q))))) && (s.zone === "" || r[5] === s.zone)
      && (s.rank === "" || r[4] === +s.rank) && (s.role === "" || (s.role === "quest" ? r[9] > 0 : r[8] > 0)) && inRange(r[3], s.min, s.max),
    columns: [
      { label: "Name", cell: (r) => `${link.npc(r[0], r[1])}${r[6] ? ` <span class="muted small">&lt;${esc(r[6])}&gt;</span>` : ""}`, sortValue: (r) => r[1].toLowerCase() },
      { label: "Level", num: true, cell: (r) => levelText([r[2], r[3]]), sortValue: (r) => r[3] },
      { label: "Rank", cell: (r) => (r[4] ? `<span class="rank-badge r${r[4]}">${NPC_RANK[r[4]]}</span>` : ""), sortValue: (r) => r[4] },
      { label: "Reaction", cell: (r) => `<span class="${react(r)[1]}">${react(r)[0]}</span>`, sortValue: (r) => r[7] },
      { label: "Zone", cell: (r) => esc(r[5]), sortValue: (r) => r[5] },
    ],
  });
}

async function questPage(id) {
  const d = await getQuest(id);
  if (!d) return notFound("Quest");
  const ids = [...(d.rewards || []), ...(d.choices || []), ...(d.required || [])].map(([i]) => i);
  const items = Object.fromEntries(await Promise.all(ids.map(async (i) => [i, await getItem(i)])));
  const [starters, enders] = (await getJSON("npcs/quests.json").catch(() => ({})))[id] || [[], []];
  const factionIds = d.reputation?.length ? Object.fromEntries((await getIndex("factions")).map((r) => [r[1], r[0]])) : {};
  const npcs = Object.fromEntries(await Promise.all([...new Set([...starters, ...enders])].map(async (n) => [n, await getNpc(n)])));
  const npcLinks = (list, fallback) => list.filter((n) => npcs[n]).map((n) => link.npc(n, npcs[n].name)).join(", ") || (fallback ? esc(fallback) : "");
  const startNpc = npcs[starters[0]], endNpc = npcs[enders[0]];
  const startZone = startNpc?.spawns?.find((z) => z.key?.startsWith("z") && z.pts.length);
  const zoneMap = startZone ? await getJSON(`maps/${startZone.key}.json`).catch(() => null) : null;
  let whereHTML = "";
  if (zoneMap?.image) {
    const pins = [[t("Start: {name}", { name: startNpc.name }), ...startZone.pts[0], "giver", `#/npc/${starters[0]}`]];
    const endZone = endNpc?.spawns?.find((z) => z.key === startZone.key && z.pts.length);
    if (endZone && enders[0] !== starters[0]) pins.push([t("Turn in: {name}", { name: endNpc.name }), ...endZone.pts[0], "turnin", `#/npc/${enders[0]}`]);
    whereHTML = `<section class="quest-where"><h2 class="where-title">${t("Where to go")}</h2>${mapViewer(zoneMap.image, pins, {
      caption: t(pins.length > 1 ? "Quest giver and turn-in in {zone}." : "Quest giver in {zone}.", { zone: `<a href="#/map/${zoneMap.key}">${esc(zoneMap.name)}</a>` }),
    }).replace('class="map-canvas', 'class="map-canvas show-givers')}</section>`;
  }
  const slot = ([iid, n]) => {
    const it = items[iid];
    return `<div class="reward-slot">${iconHTML(it?.icon, it?.name || "?", "", it?.quality)}
      <div style="min-width:0">${it ? link.item(iid, it.name, it.quality) : `${t("Item")} #${iid}`}${n > 1 ? ` <span class="muted">×${n}</span>` : ""}</div></div>`;
  };
  const facts = [
    ["Level", d.level || "?"], d.minLevel && ["Requires level", d.minLevel],
    ["Faction", `<span class="side side-${esc(d.side || "Both").toLowerCase()}">${esc(t(d.side || "Both"))}</span>`],
    d.zone && ["Zone", esc(d.zone)], d.category && ["Type", esc(t(d.category))],
    d.classes && ["Classes", esc(classesFromMask(d.classes).join(", "))],
    (starters.length || d.start) && ["Start", npcLinks(starters, d.start)], (enders.length || d.end) && ["End", npcLinks(enders, d.end)], ["Quest ID", id],
  ].filter(Boolean);
  const hasRewards = d.rewards?.length || d.choices?.length || d.money || d.xp || d.reputation?.length;
  app.innerHTML = `
    <nav class="breadcrumbs" aria-label="Breadcrumb"><a href="#/quests">${t("Quests")}</a>${d.zone ? ` › <a href="#/quests?zone=${encodeURIComponent(d.zone)}">${esc(d.zone)}</a>` : ""}</nav>
    ${pageHeader(d.name, (d.zone ? t("Level {n} quest in {zone}", { n: d.level || "?", zone: esc(d.zone) }) : t("Level {n} quest", { n: d.level || "?" })) + (d.source === "questiedb" ? ` ${newBadge()}` : ""), "i-scroll")}
    ${chainSummaryHTML(d.chain)}
    ${QUEST_NOTE[d.source]?.(d) || ""}
    <div class="quest-layout">
      <div>
        <article class="parchment">
          <h2 class="quest-title">${esc(d.name)}</h2>
          ${d.objectives || d.kills?.length ? `<section>${d.objectives ? `<p>${questText(d.objectives)}</p>` : ""}
            ${d.kills?.length ? `<ul class="plain objective-list">${d.kills.map(([n, c]) => `<li>${esc(n)}${c > 1 ? `: 0/${c}` : ""}</li>`).join("")}</ul>` : ""}</section>` : ""}
          ${d.desc ? `<section><h2>${t("Description")}</h2><p>${questText(d.desc)}</p></section>` : ""}
          ${d.required?.length ? `<section><h2>${t("Required Items")}</h2><div class="reward-grid">${d.required.map(slot).join("")}</div></section>` : ""}
          ${hasRewards ? `<section><h2>${t("Rewards")}</h2>
            ${d.choices?.length ? `<p>${t("You will be able to choose one of these rewards:")}</p><div class="reward-grid">${d.choices.map(slot).join("")}</div>` : ""}
            ${d.rewards?.length ? `<p>${t(d.choices?.length ? "You will also receive:" : "You will receive:")}</p><div class="reward-grid">${d.rewards.map(slot).join("")}</div>` : ""}
            ${d.money ? `<p class="reward-line">${t(d.rewards?.length || d.choices?.length ? "Money:" : "You will receive:")} ${money(d.money)}</p>` : ""}
            ${d.xp ? `<p class="reward-line">${t("Experience:")} ${fmtInt(d.xp)}</p>` : ""}
            ${d.reputation?.length ? `<p class="reward-line">${t("Reputation:")} ${d.reputation.map(([n, v]) =>
              factionIds[n] ? `<a class="chip" href="#/faction/${factionIds[n]}">${v > 0 ? "+" : ""}${fmtInt(v)} ${esc(n)}</a>`
                : `<span class="chip">${v > 0 ? "+" : ""}${fmtInt(v)} ${esc(n)}</span>`).join(" ")}</p>` : ""}</section>` : ""}
          ${d.completion ? `<section><h2>${t("Completion")}</h2><p>${questText(d.completion)}</p></section>` : ""}
        </article>
      </div>
      <div class="side">
        <section class="panel"><h2>${t("Quick Facts")}</h2>${factsHTML(facts)}</section>
        ${whereHTML}
        ${chainPanelHTML(d.chain)}
      </div>
    </div>`;
}

// Quest chains: computed at import time (tools/import_db2.py add_quest_chains)
const qlink = ([id, name]) => link.quest(id, name);
const qlist = (steps) => steps.map((s) => `${qlink(s)}${s[2] ? ` <span class="muted small">(${s[2]})</span>` : ""}`).join(", ");

function chainSummaryHTML(c) {
  if (!c) return "";
  const n = c.steps.length, first = c.steps[0], next = c.steps[c.pos + 1];
  const parts = [];
  if (n > 1) parts.push(t("{part} in a quest chain", { part: `<strong>${t("Part {p} of {n}", { p: c.pos + 1, n })}</strong>` }));
  if (c.pos > 0) parts.push(t("Starts with {q}", { q: qlink(first) }));
  else if (c.before) parts.push(t(c.before.length > 1 ? "Follows one of {q}" : "Follows {q}", { q: qlist(c.before) }));
  else if (n > 1) parts.push(t("This is where the chain starts"));
  if (next) parts.push(t("Continues with {q}", { q: qlink(next) }));
  else if (c.after) parts.push(t(c.after.length > 1 ? "Leads on to one of {q}" : "Leads on to {q}", { q: qlist(c.after) }));
  else if (n > 1) parts.push(t("Final quest of the chain"));
  return `<div class="chain-bar">${svg("i-scroll")}<p>${parts.join(" · ")}</p></div>`;
}

function chainPanelHTML(c) {
  if (!c) return "";
  return `<section class="panel chain"><h2>${t("Quest Chain")}</h2>
    ${c.before ? `<p class="muted small chain-branch">${t(c.before.length > 1 ? "Requires one of:" : "Requires:")} ${qlist(c.before)}</p>` : ""}
    <ol class="chain-steps">${c.steps.map(([id, name, lvl], i) => `<li class="${i === c.pos ? "current" : i < c.pos ? "done" : ""}">
      <span class="chain-num">${i + 1}</span>
      <span class="chain-name">${i === c.pos ? `<strong>${esc(name)}</strong>` : link.quest(id, name)}${lvl ? ` <span class="muted small">${lvl}</span>` : ""}</span></li>`).join("")}</ol>
    ${c.after ? `<p class="muted small chain-branch">${t(c.after.length > 1 ? "Then leads to one of:" : "Then leads to:")} ${qlist(c.after)}</p>` : ""}
  </section>`;
}

// ---------------------------------------------------------------- search ---
async function searchPage(q, type) {
  const { results, fuzzy: fz, term, filters } = q.trim() ? await search(q) : { results: {}, term: "", filters: {} };
  const counts = Object.fromEntries(TYPES.map(([k]) => [k, results[k]?.length || 0]));
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  const active = type && counts[type] ? type : "";
  const LIMIT = active ? 200 : 8;
  const qs = encodeURIComponent(q);
  const tabs = `<div class="tabs result-tabs">${[["", t("All"), total], ...TYPES.map(([k, label]) => [k, t(label), counts[k]])]
    .filter(([k, , n]) => !k || n).map(([k, label, n]) => `<a class="chip${k === active ? " active" : ""}" href="#/search?q=${qs}${k ? `&type=${k}` : ""}">${label} <small>${fmtInt(n)}</small></a>`).join("")}</div>`;
  const group = ([k, label, icon]) => {
    const hits = results[k] || [];
    if (!hits.length || (active && k !== active)) return "";
    return `<section class="panel result-group"><div class="section-head"><h2>${svg(icon, "h-ico")} ${t(label)} <small>${fmtInt(hits.length)}</small></h2>
      ${!active && hits.length > LIMIT ? `<a href="#/search?q=${qs}&type=${k}">${t("Show all")} →</a>` : ""}</div>
      <div class="result-list">${hits.slice(0, LIMIT).map(([, r]) => resultRow(k, r)).join("")}</div>
      ${active && hits.length > LIMIT ? `<p class="muted small">${t("Showing the best {n} of {total}. Add more words or a filter to narrow it down.", { n: LIMIT, total: fmtInt(hits.length) })}</p>` : ""}</section>`;
  };
  const filterNote = Object.keys(filters).length ? ` · ${t("filters:")} ${esc(q.split(/\s+/).filter((w) => w.includes(":")).join(" "))}` : "";
  app.innerHTML = `${pageHeader(t("Search"), q.trim() ? `${tn(total, "{n} result for “{q}”", "{n} results for “{q}”", { q: esc(q) })}${filterNote}` : t("Find any item, NPC, quest, spell or map"), "i-search")}
    <form class="search-box" id="s-form" role="search" style="margin:0 0 18px;max-width:none" autocomplete="off">
      <div class="field-ico">${svg("i-search", "search-ico")}<input type="search" id="s-q" value="${esc(q)}" placeholder="${t("Search items, NPCs, quests, spells and maps…")}" aria-label="${t("Search")}">
        <ul class="suggest" id="s-suggest" role="listbox" hidden></ul></div>
      <button class="btn primary">${t("Search")}</button></form>
    ${fz && total ? `<div class="banner note">${t("No exact matches for “{q}”. Showing close spellings instead.", { q: esc(term) })}</div>` : ""}
    ${total ? tabs : ""}
    <div class="search-groups">${TYPES.map(group).join("") || (q.trim() ? `<p class="empty">${t("No matches. Check the spelling, or try fewer words.")}</p>` : "")}</div>`;
  const input = document.getElementById("s-q");
  document.getElementById("s-form").onsubmit = (e) => {
    e.preventDefault();
    location.hash = `#/search?q=${encodeURIComponent(input.value.trim())}`;
  };
  installSuggest(input, document.getElementById("s-suggest"));
  if (!q.trim()) input.focus();
}

// ------------------------------------------------------------------ boot ---
async function boot() {
  document.getElementById("site-name").textContent = CONFIG.siteName;
  applyStatic();
  const langSelect = document.getElementById("lang-select");
  langSelect.innerHTML = LANGS.map(([code, name, , html]) => `<option value="${code}" lang="${html}"${code === LANG ? " selected" : ""}>${name}</option>`).join("");
  langSelect.onchange = () => setLang(langSelect.value);
  meta = await getJSON("meta.json").catch(() => ({ counts: {}, missing: true }));
  setDataVersion(meta.dataVersion || meta.generated);
  setDataLocales(meta.locales);
  await loadLookups();
  const banner = document.getElementById("banner");
  if (meta.missing) {
    banner.innerHTML = `<div class="wrap"><div class="banner warn">${t("No data found. Run the importer (see README), then serve the site folder over HTTP. Opening index.html directly won't work.")}</div></div>`;
  } else if (meta.sample) {
    banner.innerHTML = `<div class="wrap"><div class="banner"><strong>${t("Placeholder data.")}</strong> ${t("Everything shown is made-up sample content for testing the site. Import real WoW: Forever data to replace it.")}</div></div>`;
  }
  document.getElementById("data-info").innerHTML = meta.generated
    ? t("Item, spell and talent data from client build {b}, generated {d}.", { b: esc(meta.build || "?"), d: esc(meta.generated) }) +
      (meta.questSource === "classic" ? ` ${t("Quest data from WoW Classic 1.12 via {src} (GPL-3.0).", { src: `<a href="https://github.com/cmangos/classic-db">CMaNGOS classic-db</a>` })}` : "") +
      (meta.questSource === "questiedb" ? ` ${t("Quest data from {src} (GPL-3.0), with Classic story text and rewards from {cm} (GPL-3.0).", { src: `${QUESTIE}${meta.questMeta?.version ? ` ${esc(meta.questMeta.version)}` : ""}`, cm: `<a href="https://github.com/cmangos/classic-db">CMaNGOS classic-db</a>` })}` : "") +
      (CONFIG.iconUrl?.includes("zamimg") ? ` ${t("Icons via {src}.", { src: `<a href="https://www.wowhead.com">Wowhead</a>` })}` : "") : "";
  shareMeta = await getJSON("share.json").catch(() => null);
  installSuggest(document.getElementById("header-q"), document.getElementById("header-suggest"));
  document.getElementById("header-search").onsubmit = (e) => {
    e.preventDefault();
    const q = document.getElementById("header-q");
    location.hash = `#/search?q=${encodeURIComponent(q.value.trim())}`;
    q.blur();
  };
  installTooltips();
  installNav();
  // "/" jumps to the search box (like many sites), unless you're already typing somewhere
  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey || e.target.closest("input, textarea, select, [contenteditable]")) return;
    e.preventDefault();
    (document.getElementById("hero-q") || document.getElementById("header-q")).focus();
  });
  window.addEventListener("hashchange", () => { route(); window.scrollTo(0, 0); });
  route();
}
boot();
