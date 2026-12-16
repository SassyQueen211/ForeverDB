// Item sets, professions and factions (data from tools/import_extras.py).
import { esc, fmtInt, iconHTML, link, getJSON, getIndex, pageHeader, QUALITY, INV_TYPE, classesFromMask, t, tn, LANG } from "./lib.js?v=20261203a";

const factsHTML = (facts) => `<dl class="facts">${facts.map(([k, v]) => `<dt>${t(k)}</dt><dd>${v}</dd>`).join("")}</dl>`;
const itemMap = async () => new Map((await getIndex("items")).map((r) => [r[0], r]));
const itemLink = (items, id, extra = "") => {
  const r = items.get(id);
  return r ? `<span class="name-cell">${iconHTML(r[8], r[1], "sm", r[2])}${link.item(id, r[1], r[2])}${extra}</span>` : `${t("Item")} #${id}`;
};
const range = (a, b) => (a === b ? `${a}` : `${a}–${b}`);
const tabs = (list, active, href) => `<div class="tabs">${list.map(([k, label]) =>
  `<a class="chip${k === active ? " active" : ""}" href="${href(k)}">${label}</a>`).join("")}</div>`;

// ---------------------------------------------------------------- item sets
// index row: [id, name, pieces, quality, minIlvl, maxIlvl, req, classMask, icon]
export async function itemSetList(app, params) {
  const index = await getIndex("itemsets");
  const cls = params.get("class") || "";
  const q = (params.get("q") || "").toLowerCase();
  const classes = await getJSON("classes.json").catch(() => ({}));
  const classOpts = Object.entries(classes).map(([id, c]) => [String(1 << (id - 1)), c.name]);
  const rows = index.filter((r) => (!cls || (r[7] & +cls)) && (!q || r[1].toLowerCase().includes(q) || r.en?.toLowerCase().includes(q)));
  app.innerHTML = `${pageHeader(t("Item Sets"), t("{n} gear sets with their bonuses", { n: fmtInt(index.length) }), "i-sword")}
    <form class="filters filter-row" id="set-f">
      <label class="field grow"><span>${t("Name")}</span><input type="search" name="q" value="${esc(params.get("q") || "")}" placeholder="${t("Set name…")}"></label>
      <label class="field"><span>${t("Class")}</span><select name="class"><option value="">${t("Any class")}</option>${classOpts.map(([v, n]) =>
        `<option value="${v}"${v === cls ? " selected" : ""}>${esc(n)}</option>`).join("")}</select></label>
    </form>
    <div class="set-grid">${rows.map((r) => `<a class="set-card" href="#/itemset/${r[0]}" style="--tint: var(--q${r[3]})">
      ${iconHTML(r[8], r[1], "lg", r[3])}<div class="meta"><strong class="q${r[3]}">${esc(r[1])}</strong>
      <span>${t("{n} pieces · item level {ilvl}", { n: r[2], ilvl: range(r[4], r[5]) })}${r[6] > 1 ? ` · ${t("level {n}", { n: r[6] })}` : ""}</span>
      ${r[7] ? `<span class="muted small">${esc(classesFromMask(r[7]).join(", "))}</span>` : ""}</div></a>`).join("") || `<p class="empty">${t("No sets match.")}</p>`}</div>`;
  const f = app.querySelector("#set-f");
  f.onchange = f.oninput = debounce(() => {
    const p = new URLSearchParams([...new FormData(f)].filter(([, v]) => v));
    history.replaceState(null, "", `#/itemsets${p.toString() ? `?${p}` : ""}`);
    itemSetList(app, p).then(() => { const i = app.querySelector("[name=q]"); i.focus(); i.setSelectionRange(i.value.length, i.value.length); });
  }, 250);
}

export async function itemSetPage(app, id, notFound) {
  const [sets, items] = await Promise.all([getJSON("itemsets/sets.json").catch(() => ({})), itemMap()]);
  const s = sets[id];
  if (!s) return notFound("Item set");
  app.innerHTML = `<nav class="breadcrumbs"><a href="#/itemsets">${t("Item Sets")}</a></nav>
    ${pageHeader(s.name, t("{n}-piece {quality} set · item level {ilvl}", { n: s.items.length, quality: LANG === "en" ? QUALITY[s.quality]?.toLowerCase() || "" : QUALITY[s.quality] || "", ilvl: range(...s.ilvl) }), "i-sword")}
    <div class="quest-layout">
      <div class="map-main">
        <section class="panel"><h2>${t("Pieces")}</h2><ul class="plain set-pieces">${s.items.map((i) => `<li>${itemLink(items, i, ` <span class="muted small">${esc(slotName(items.get(i)))}</span>`)}</li>`).join("")}</ul></section>
        ${s.bonuses?.length ? `<section class="panel"><h2>${t("Set Bonuses")}</h2><ul class="plain set-bonuses">${s.bonuses.map(([n, sid, text]) =>
          `<li><span class="set-n">${n}</span>${link.spell(sid, text)}</li>`).join("")}</ul></section>` : ""}
      </div>
      <div class="side"><section class="panel"><h2>${t("Quick Facts")}</h2>${factsHTML([
        ["Pieces", s.items.length], ["Quality", `<span class="q${s.quality}">${QUALITY[s.quality] || "?"}</span>`],
        ["Item level", range(...s.ilvl)], s.req > 1 && ["Requires level", s.req],
        s.classes && ["Classes", esc(classesFromMask(s.classes).join(", "))],
        ["Plan it", `<a href="#/planner?set=${id}">${t("Open in the gear planner")} →</a>`],
      ].filter(Boolean))}</section></div>
    </div>`;
}
const SLOT = { 1: "Head", 2: "Neck", 3: "Shoulder", 5: "Chest", 20: "Chest", 6: "Waist", 7: "Legs", 8: "Feet", 9: "Wrist", 10: "Hands",
  11: "Finger", 12: "Trinket", 13: "One-Hand", 14: "Shield", 15: "Ranged", 16: "Back", 17: "Two-Hand", 21: "Main Hand", 22: "Off Hand", 23: "Held In Off-hand", 26: "Ranged" };
const slotName = (r) => (r ? t(SLOT[r[7]] || "") : "");

// ------------------------------------------------------------- professions
export async function professionIndex(app) {
  const index = await getIndex("professions");
  app.innerHTML = `${pageHeader(t("Professions"), t("{n} recipes with reagents and skill-ups", { n: fmtInt(index.reduce((n, r) => n + r[2], 0)) }), "i-flame")}
    <div class="class-grid prof-grid">${index.map(([slug, name, n, icon, max]) => `<a class="class-tile" href="#/profession/${slug}">
      ${iconHTML(icon, name)}<span>${esc(name)}</span><small class="muted">${t("{n} recipes · up to {max}", { n, max })}</small></a>`).join("")}</div>`;
}

export async function professionPage(app, slug, params, notFound, sub = "") {
  if (sub === "guide") return professionGuide(app, slug, params, notFound);
  const [p, items, npcs] = await Promise.all([getJSON(`professions/${slug}.json`).catch(() => null), itemMap(),
    getIndex("npcs").then((r) => new Map(r.map((x) => [x[0], x[1]])))]);
  if (!p) return notFound("Profession");
  const q = (params.get("q") || "").toLowerCase();
  const min = +(params.get("min") || 0), max = +(params.get("max") || 999);
  const src = params.get("src") || "";
  const rows = p.recipes.filter((r) => (!q || r.name.toLowerCase().includes(q) || (r.makes && items.get(r.makes[0])?.[1].toLowerCase().includes(q)))
    && (r.learn || 0) >= min && (r.learn || 0) <= max
    && (!src || (src === "trainer" ? r.trainers || r.auto : src === "item" ? r.items : !r.trainers && !r.items && !r.auto)));
  const learnHTML = (r) => {
    const out = [];
    if (r.auto) out.push(`<span class="muted">${t("Automatic")}</span>`);
    for (const [iid] of r.items || []) out.push(itemLink(items, iid));
    if (r.trainers?.length) out.push(`${r.trainerCount > 1 ? t("Trainers ({n})", { n: r.trainerCount }) : t("Trainer")}: ${r.trainers.slice(0, 3).map(([n]) => link.npc(n, npcs.get(n) || `#${n}`)).join(", ")}${r.trainerCount > 3 ? "…" : ""}`);
    return out.join("<br>") || `<span class="muted">${t("Unknown")}</span>`;
  };
  // shopping list for the visible recipes (one craft each)
  const shop = new Map();
  for (const r of rows) for (const [i, c] of r.reagents || []) shop.set(i, (shop.get(i) || 0) + c);
  app.innerHTML = `<nav class="breadcrumbs"><a href="#/professions">${t("Professions")}</a></nav>
    ${pageHeader(p.name, tn(p.recipes.length, "{n} recipe", "{n} recipes"), "i-flame")}
    ${guideTabs(slug, p, "recipes")}
    <form class="filters filter-row" id="prof-f">
      <label class="field grow"><span>${t("Recipe or item")}</span><input type="search" name="q" value="${esc(params.get("q") || "")}"></label>
      <label class="field narrow"><span>${t("Min skill")}</span><input type="number" name="min" value="${esc(params.get("min") || "")}"></label>
      <label class="field narrow"><span>${t("Max skill")}</span><input type="number" name="max" value="${esc(params.get("max") || "")}"></label>
      <label class="field"><span>${t("Learned from")}</span><select name="src"><option value="">${t("Anywhere")}</option>
        ${[["trainer", "Trainer"], ["item", "Recipe item"], ["other", "Other / unknown"]].map(([v, l]) => `<option value="${v}"${v === src ? " selected" : ""}>${t(l)}</option>`).join("")}</select></label>
    </form>
    <div class="table-wrap"><table class="list recipes"><thead><tr><th>${t("Recipe")}</th><th>${t("Reagents")}</th><th class="num">${t("Learn")}</th><th>${t("Skill-ups")}</th><th>${t("Learned from")}</th></tr></thead><tbody>
    ${rows.map((r) => `<tr><td>${r.makes ? itemLink(items, r.makes[0], r.makes[1] > 1 ? ` <span class="muted">×${r.makes[1]}</span>` : "") : `<span class="name-cell">${link.spell(r.id, r.name)}</span>`}</td>
      <td class="reagents">${(r.reagents || []).map(([i, c]) => { const it = items.get(i); return it ? `<a href="#/item/${i}" data-tt="item:${i}" class="reagent">${iconHTML(it[8], it[1], "sm", it[2])}<b>${c}</b></a>` : ""; }).join("")}</td>
      <td class="num">${r.learn || ""}</td>
      <td class="skillups">${skillUps(r)}</td>
      <td class="small">${learnHTML(r)}</td></tr>`).join("") || `<tr><td colspan="5" class="empty">${t("No recipes match.")}</td></tr>`}
    </tbody></table></div>
    ${shop.size && rows.length <= 60 ? `<section class="panel" style="margin-top:20px"><h2>${t("Shopping list")} <small class="muted">${t("one of each recipe shown")}</small></h2>
      <ul class="loot">${[...shop].sort((a, b) => b[1] - a[1]).map(([i, c]) => `<li>${itemLink(items, i)}<span class="chance">×${c}</span></li>`).join("")}</ul></section>` : ""}
    <p class="muted small" style="margin-top:14px">${t("Recipes, reagents and skill-up colours come from the Forever game client. Trainers are from WoW Classic data (CMaNGOS).")}</p>`;
  const f = app.querySelector("#prof-f");
  f.onchange = f.oninput = debounce(() => {
    const ps = new URLSearchParams([...new FormData(f)].filter(([, v]) => v));
    history.replaceState(null, "", `#/profession/${slug}${ps.toString() ? `?${ps}` : ""}`);
    professionPage(app, slug, ps, notFound).then(() => {
      const el = document.activeElement?.name ? app.querySelector(`[name=${document.activeElement.name}]`) : null;
      if (el && el.type !== "select-one") { el.focus(); el.setSelectionRange?.(el.value.length, el.value.length); }
    });
  }, 300);
}

// ------------------------------------------------------- leveling guide ---
const hasGuide = (p) => p.recipes.filter((r) => r.skill).length >= 5; // gathering professions have (almost) no recipes
const guideTabs = (slug, p, active) => (hasGuide(p) ? tabs([["recipes", t("Recipes")], ["guide", t("Leveling guide")]], active,
  (k) => `#/profession/${slug}${k === "guide" ? "/guide" : ""}`) : "");
// Classic profession ranks: you must visit a trainer before the cap of each rank
const RANKS = [[50, 75, "Journeyman", 10], [125, 150, "Expert", 20], [200, 225, "Artisan", 35]];
// secondary professions raise their rank differently (Expert from a book, Artisan from a quest)
const SECONDARY = new Set(["first-aid", "cooking", "poisons"]);

/** Chance that one craft at skill s gives a point: certain while orange, falling to 0 between yellow and grey. */
function skillChance(r, s) {
  const [yellow, grey] = r.skill;
  if (s >= grey) return 0;
  if (s < Math.max(yellow, r.learn || 0)) return 1;
  return Math.max(0, (grey - s) / Math.max(1, grey - yellow));
}

/**
 * Greedy plan: at each skill level craft the allowed recipe with the best chance of a skill-up,
 * preferring fewer reagents on ties. Consecutive levels with the same recipe become one step.
 */
export function levelingPlan(recipes, from, to, allow, fallback = () => false) {
  const usable = recipes.filter((r) => r.skill && allow(r));
  const spare = recipes.filter((r) => r.skill && !allow(r) && fallback(r)); // used only where nothing allowed works
  const steps = [];
  let s = from, gap = null;
  const pick = (pool, s) => {
    let best = null, bestChance = 0, bestCost = Infinity;
    for (const r of pool) {
      if ((r.learn || 1) > s) continue;
      const c = skillChance(r, s);
      const cost = (r.reagents || []).reduce((n, [, k]) => n + k, 0);
      if (c > bestChance + 1e-9 || (c > 0 && Math.abs(c - bestChance) < 1e-9 && cost < bestCost)) { best = r; bestChance = c; bestCost = cost; }
    }
    return [best, bestChance];
  };
  while (s < to) {
    let [best, bestChance] = pick(usable, s);
    if (!best) [best, bestChance] = pick(spare, s);
    if (!best) { gap = s; break; }
    const last = steps[steps.length - 1];
    if (last && last.r === best) { last.to = s + 1; last.crafts += 1 / bestChance; } else steps.push({ r: best, from: s, to: s + 1, crafts: 1 / bestChance });
    s++;
  }
  for (const st of steps) st.crafts = Math.ceil(st.crafts - 1e-9);
  // shopping list: everything the steps use, minus what earlier steps make (bolts, bars, …)
  const need = new Map(), made = new Map();
  for (const st of steps) {
    for (const [i, c] of st.r.reagents || []) need.set(i, (need.get(i) || 0) + c * st.crafts);
    if (st.r.makes) made.set(st.r.makes[0], (made.get(st.r.makes[0]) || 0) + st.r.makes[1] * st.crafts);
  }
  const shop = [...need].map(([i, c]) => [i, c - Math.min(c, made.get(i) || 0), made.get(i) || 0]).filter(([, c]) => c > 0);
  return { steps, gap, shop, reached: gap ?? to };
}

async function professionGuide(app, slug, params, notFound) {
  const [p, items] = await Promise.all([getJSON(`professions/${slug}.json`).catch(() => null), itemMap()]);
  if (!p) return notFound("Profession");
  const top = Math.max(...p.recipes.map((r) => r.skill?.[1] || 0));
  const from = Math.max(1, Math.min(+(params.get("from") || 1), top - 1));
  const to = Math.max(from + 1, Math.min(+(params.get("to") || Math.min(300, top)), top));
  const withItems = params.get("items") === "1";
  const allow = (r) => r.auto || r.trainers?.length || (withItems && r.items?.length);
  // trainer recipes first; recipes from drops/vendors fill in only where no trainer recipe gives points
  const plan = levelingPlan(p.recipes, from, to, allow, (r) => r.items?.length);
  const filled = !withItems && plan.steps.some((st) => !allow(st.r));
  const made = (r) => (r.makes ? itemLink(items, r.makes[0], r.makes[1] > 1 ? ` <span class="muted">×${r.makes[1]}</span>` : "") : `<span class="name-cell">${link.spell(r.id, r.name)}</span>`);
  const source = (r) => (r.auto ? `<span class="muted">${t("Known")}</span>` : r.trainers?.length ? t("Trainer") : r.items?.length ? itemLink(items, r.items[0][0]) : "");
  const rows = [];
  for (const st of plan.steps) {
    for (const [at, cap, name, lvl] of SECONDARY.has(slug) ? [] : RANKS) {
      if (st.from <= at && at < st.to) {
        rows.push(`<tr class="rank-row" data-rank="${name}"><td colspan="5">${t("At {at}: learn {rank} from a trainer (character level {lvl}) to go past {cap}.",
          { at, lvl, cap, rank: `<strong>${t(`${name} {prof}`, { prof: esc(p.name) })}</strong>` })}</td></tr>`);
      }
    }
    rows.push(`<tr><td class="num skill-range">${st.from}–${st.to}</td><td>${made(st.r)}</td><td class="num">~${fmtInt(st.crafts)}×</td>
      <td class="reagents">${(st.r.reagents || []).map(([i, c]) => { const it = items.get(i); return it ? `<a href="#/item/${i}" data-tt="item:${i}" class="reagent">${iconHTML(it[8], it[1], "sm", it[2])}<b>${c}</b></a>` : ""; }).join("")}</td>
      <td class="small">${source(st.r)}</td></tr>`);
  }
  app.innerHTML = `<nav class="breadcrumbs"><a href="#/professions">${t("Professions")}</a> › <a href="#/profession/${slug}">${esc(p.name)}</a></nav>
    ${pageHeader(t("{prof} Leveling Guide", { prof: p.name }), t("What to craft from skill {from} to {to}", { from, to: plan.reached }), "i-flame")}
    ${guideTabs(slug, p, "guide")}
    <form class="filters filter-row" id="guide-f">
      <label class="field narrow"><span>${t("From skill")}</span><input type="number" name="from" min="1" max="${top}" value="${from}"></label>
      <label class="field narrow"><span>${t("To skill")}</span><input type="number" name="to" min="2" max="${top}" value="${to}"></label>
      <label class="field check"><input type="checkbox" name="items" value="1" ${withItems ? "checked" : ""}> <span>${t("Include recipes from drops and vendors")}</span></label>
    </form>
    ${plan.gap != null ? `<div class="banner warn">${t("No known recipe gives skill-ups at {n}, so the guide stops there.", { n: plan.gap })}</div>` : ""}
    ${filled ? `<div class="banner note">${t("Trainers don't teach anything that gives points at some levels, so those steps use a recipe you have to find (marked in the last column).")}</div>` : ""}
    ${plan.steps.length ? `<div class="guide-layout">
      <div class="table-wrap"><table class="list guide"><thead><tr><th class="num">${t("Skill")}</th><th>${t("Craft")}</th><th class="num">${t("About")}</th><th>${t("Reagents (each)")}</th><th>${t("Recipe from")}</th></tr></thead>
        <tbody>${rows.join("")}</tbody></table></div>
      <section class="panel guide-shop"><h2>${t("Materials")}</h2><ul class="plain">${plan.shop.sort((a, b) => b[1] - a[1]).map(([i, c, own]) =>
        `<li class="shop-row">${itemLink(items, i)}<span class="num">${fmtInt(c)}</span>${own ? `<small class="muted"> ${t("(+{n} you craft)", { n: fmtInt(own) })}</small>` : ""}</li>`).join("")}</ul>
        <p class="muted small">${t("Amounts are estimates: orange recipes always give a point, yellow ones usually, green ones rarely. Materials made by earlier steps (bolts, bars, …) are already subtracted.")}</p></section></div>` : ""}
    ${SECONDARY.has(slug) ? `<p class="muted small" style="margin-top:14px">${t("Remember to raise your {prof} rank before 75, 150 and 225: the higher ranks come from a trainer, a book or a quest.", { prof: esc(p.name) })}</p>` : ""}
    <p class="muted small" style="margin-top:14px">${t("Skill-up colours come from the Forever game client. Which recipes trainers teach is WoW Classic data (CMaNGOS), so check in game.")}</p>`;
  const f = app.querySelector("#guide-f");
  f.onchange = debounce(() => {
    const ps = new URLSearchParams([...new FormData(f)].filter(([, v]) => v));
    location.hash = `#/profession/${slug}/guide?${ps}`;
  }, 250);
}

// orange (learn) → yellow → green → grey, kept in order even when the learn rank is above the yellow rank
function skillUps(r) {
  if (!r.skill) return "";
  const o = r.learn || r.skill[0];
  const y = Math.max(r.skill[0], o), grey = Math.max(r.skill[1], y), g = Math.max(Math.round((y + grey) / 2), y);
  return `<span class="skill-o">${o}</span> <span class="skill-y">${y}</span> <span class="skill-g">${g}</span> <span class="skill-grey">${grey}</span>`;
}

// ---------------------------------------------------------------- factions
// index row: [id, name, parent, questCount, totalRep, npcCount, side]
export async function factionList(app) {
  const index = await getIndex("factions");
  const groups = {};
  for (const r of index) (groups[r[2] || ""] ||= []).push(r);
  app.innerHTML = `${pageHeader(t("Factions"), t("{n} factions and the quests that raise your reputation", { n: index.length }), "i-gem")}
    ${Object.entries(groups).sort(([a], [b]) => (a === "") - (b === "") || a.localeCompare(b)).map(([g, rs]) => `
      <section class="home-section"><h3 class="map-group">${esc(g || t("Other"))}</h3>
      <div class="table-wrap"><table class="list"><thead><tr><th>${t("Faction")}</th><th class="num">${t("Quests")}</th><th class="num">${t("Reputation from quests")}</th><th class="num">${t("NPCs")}</th></tr></thead><tbody>
      ${rs.map((r) => `<tr><td><a href="#/faction/${r[0]}">${esc(r[1])}</a>${r[6] && r[6] !== "Both" ? ` <span class="side side-${r[6].toLowerCase()} small">${t(r[6])}</span>` : ""}</td>
        <td class="num">${fmtInt(r[3])}</td><td class="num">${r[4] ? fmtInt(Math.round(r[4])) : ""}</td><td class="num">${r[5] ? fmtInt(r[5]) : ""}</td></tr>`).join("")}
      </tbody></table></div></section>`).join("")}`;
}

export async function factionPage(app, id, params, notFound) {
  const d = await getJSON(`factions/${id}.json`).catch(() => null);
  if (!d) return notFound("Faction");
  const side = params.get("side") || "";
  const npcs = d.npcs.length ? new Map((await getIndex("npcs")).map((r) => [r[0], r])) : new Map();
  const qs = d.quests.filter((q) => !side || q[4] === side || q[4] === "Both");
  const total = qs.reduce((n, q) => n + Math.max(0, q[3]), 0);
  app.innerHTML = `<nav class="breadcrumbs"><a href="#/factions">${t("Factions")}</a>${d.parent ? ` › ${esc(d.parent)}` : ""}</nav>
    ${pageHeader(d.name, d.desc ? esc(d.desc) : d.parent ? t("Part of {group}", { group: esc(d.parent) }) : t("Faction"), "i-gem")}
    <div class="quest-layout">
      <div class="map-main">
        ${d.quests.length ? `<section class="panel"><div class="section-head"><h2>${t("Reputation Quests")} <small>${qs.length}</small></h2>
          ${tabs([["", t("All")], ["Alliance", t("Alliance")], ["Horde", t("Horde")]], side, (k) => `#/faction/${id}${k ? `?side=${k}` : ""}`)}</div>
          <div class="table-wrap flat"><table class="list"><thead><tr><th>${t("Quest")}</th><th class="num">${t("Level")}</th><th>${t("Side")}</th><th class="num">${t("Reputation")}</th></tr></thead><tbody>
          ${qs.map(([qid, name, lvl, val, s]) => `<tr><td>${link.quest(qid, name)}</td><td class="num">${lvl || ""}</td>
            <td><span class="side side-${s.toLowerCase()}">${t(s)}</span></td><td class="num ${val > 0 ? "rep-up" : "rep-down"}">${val > 0 ? "+" : ""}${fmtInt(val)}</td></tr>`).join("")}
          </tbody></table></div></section>` : ""}
        ${d.npcs.length ? `<section class="panel"><h2>${t("Members")} <small class="muted">${tn(d.npcCount, "{n} NPC", "{n} NPCs")}</small></h2>
          <ul class="plain npc-cols">${d.npcs.map((n) => npcs.get(n)).filter(Boolean).slice(0, 150).map((r) => `<li>${link.npc(r[0], r[1])}
            <span class="muted small">${r[5] ? esc(r[5]) : ""}</span></li>`).join("")}</ul></section>` : ""}
      </div>
      <div class="side"><section class="panel"><h2>${t("Quick Facts")}</h2>${factsHTML([
        d.parent && ["Group", esc(d.parent)], ["Quests", fmtInt(qs.length)],
        total && ["Total from quests", t("{n} reputation", { n: fmtInt(Math.round(total)) })],
        total && ["That's about", `${repLevels(total)}`],
        d.npcCount && ["NPCs", fmtInt(d.npcCount)],
      ].filter(Boolean))}
        <p class="muted small" style="margin-top:10px">${t("Totals add every quest once, including repeatable ones, and ignore racial bonuses.")}</p></section></div>
    </div>`;
}
// Neutral → Friendly 3000, Honored 6000, Revered 12000, Exalted 21000
function repLevels(total) {
  const steps = [["Friendly", 3000], ["Honored", 6000], ["Revered", 12000], ["Exalted", 21000]];
  let left = total, from = "Neutral";
  for (const [name, need] of steps) {
    if (left < need) return `${t(from)} + ${fmtInt(Math.round(left))}/${fmtInt(need)}`;
    left -= need; from = name;
  }
  return t("Exalted");
}

function debounce(fn, ms) {
  let t = 0;
  return () => { clearTimeout(t); t = setTimeout(fn, ms); };
}
