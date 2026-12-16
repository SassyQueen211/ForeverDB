// Gear planner: a paperdoll with stat totals and set bonuses, shareable by link.
// URL: #/planner/<class>?g=<slot>:<itemId>,...&t=<talent build>
import { esc, fmtInt, iconHTML, link, getJSON, getIndex, getItem, svg, pageHeader, canUse, statName, resistText,
  classColor, classIcon, t, QUALITY } from "./lib.js?v=20261203a";
import { score, deaccent } from "./search.js?v=20261203a";

const DUAL_WIELD = new Set([1, 3, 4]); // warrior, hunter, rogue
const RELIC = new Set([2, 7, 11]);     // paladin libram, shaman totem, druid idol
export const SLOTS = [
  ["head", "Head", [1]], ["neck", "Neck", [2]], ["shoulder", "Shoulder", [3]], ["back", "Back", [16]],
  ["chest", "Chest", [5, 20]], ["wrist", "Wrist", [9]], ["hands", "Hands", [10]], ["waist", "Waist", [6]],
  ["legs", "Legs", [7]], ["feet", "Feet", [8]], ["finger1", "Finger", [11]], ["finger2", "Finger", [11]],
  ["trinket1", "Trinket", [12]], ["trinket2", "Trinket", [12]],
  ["main", "Main Hand", [13, 17, 21]], ["off", "Off Hand", [13, 14, 22, 23]], ["ranged", "Ranged", [15, 25, 26, 28]],
];
const LEFT = ["head", "neck", "shoulder", "back", "chest", "wrist"];
const RIGHT = ["hands", "waist", "legs", "feet", "finger1", "finger2", "trinket1", "trinket2"];
const BOTTOM = ["main", "off", "ranged"];

function slotInvs(slotKey, classId, gear, itemRows) {
  const s = SLOTS.find(([k]) => k === slotKey);
  let inv = s[2];
  if (slotKey === "off" && !DUAL_WIELD.has(classId)) inv = inv.filter((t) => t !== 13);
  if (slotKey === "ranged") inv = RELIC.has(classId) ? [28] : inv.filter((t) => t !== 28); // relic classes use the slot for librams/idols/totems
  if (slotKey === "off" && gear.main && itemRows.get(gear.main)?.[7] === 17) return [];
  return inv;
}

export async function planner(app, classFile, params) {
  const [classes, itemRows] = await Promise.all([getJSON("classes.json").catch(() => ({})), getIndex("items")]);
  const entry = Object.entries(classes).find(([, c]) => c.file === classFile);
  if (!entry) {
    app.innerHTML = `${pageHeader(t("Gear Planner"), t("Pick a class to start planning a set of gear"), "i-sword")}
      <div class="class-grid">${Object.values(classes).map((c) => `<a class="class-tile" href="#/planner/${c.file}${params.get("set") ? `?set=${encodeURIComponent(params.get("set"))}` : ""}" style="--cls:${classColor(c.file)}">
        ${iconHTML(classIcon(c.file), c.name)}<span>${esc(c.name)}</span></a>`).join("")}</div>`;
    return;
  }
  const classId = +entry[0], cls = entry[1];
  const rows = new Map(itemRows.map((r) => [r[0], r]));
  const gear = {};
  for (const part of (params.get("g") || "").split(",")) {
    const [k, v] = part.split(":");
    if (SLOTS.some(([s]) => s === k) && rows.has(+v)) gear[k] = +v;
  }
  // "Open in the gear planner" from an item set page: fill the set's pieces into free slots
  if (params.get("set") && !params.get("g")) {
    const sets = await getJSON("itemsets/sets.json").catch(() => ({}));
    for (const iid of sets[params.get("set")]?.items || []) {
      const r = rows.get(iid);
      const slot = r && SLOTS.find(([k, , invs]) => invs.includes(r[7]) && !gear[k]);
      if (slot) gear[slot[0]] = iid;
    }
  }
  const talents = params.get("t") || "";

  const state = () => {
    const g = SLOTS.filter(([k]) => gear[k]).map(([k]) => `${k}:${gear[k]}`).join(",");
    const ps = new URLSearchParams();
    if (g) ps.set("g", g);
    if (talents) ps.set("t", talents);
    return `#/planner/${cls.file}${ps.toString() ? `?${ps}` : ""}`;
  };

  async function render() {
    history.replaceState(null, "", state());
    const ids = Object.values(gear);
    const details = Object.fromEntries(await Promise.all(ids.map(async (i) => [i, await getItem(i)])));
    // totals
    const stats = new Map(), resist = [0, 0, 0, 0, 0, 0];
    let armor = 0;
    const setCount = new Map();
    for (const i of ids) {
      const d = details[i];
      if (!d) continue;
      for (const [st, v] of d.stats || []) stats.set(st, (stats.get(st) || 0) + v);
      armor += d.armor || 0;
      (d.resist || []).forEach((v, j) => { resist[j] += v; });
      if (d.set?.id) {
        const e = setCount.get(d.set.id) || { set: d.set, n: 0 };
        e.n++;
        setCount.set(d.set.id, e);
      }
    }
    const main = details[gear.main];
    const dps = main?.dmg && main.speed ? ((main.dmg[0] + main.dmg[1]) / 2 / (main.speed / 1000)) : 0;
    const ilvls = ids.map((i) => rows.get(i)?.[3] || 0);
    const avg = ilvls.length ? ilvls.reduce((a, b) => a + b, 0) / ilvls.length : 0;

    const slotBtn = (k) => {
      const [, label] = SLOTS.find(([s]) => s === k);
      const r = gear[k] && rows.get(gear[k]);
      const disabled = k === "off" && gear.main && rows.get(gear.main)?.[7] === 17;
      return `<button class="slot${r ? " filled" : ""}" data-slot="${k}"${disabled ? " disabled" : ""}${r ? ` data-tt="item:${r[0]}"` : ""}>
        ${r ? iconHTML(r[8], r[1], "", r[2]) : `<span class="slot-empty"></span>`}
        <span class="slot-text"><span class="slot-label">${t(label)}</span><span class="slot-name ${r ? `q${r[2]}` : "muted"}">${r ? esc(r[1]) : disabled ? t("Two-hander equipped") : t("Empty")}</span></span></button>`;
    };
    app.innerHTML = `
      <nav class="breadcrumbs"><a href="#/planner">${t("Gear Planner")}</a></nav>
      <header class="page-head tc" style="--cls:${classColor(cls.file)}">${iconHTML(classIcon(cls.file), cls.name, "lg")}
        <div><h1 class="gold-text">${t("{cls} Gear", { cls: esc(cls.name) })}</h1><p class="page-sub">${t("{n} of {total} slots filled", { n: ids.length, total: SLOTS.length })}${avg ? ` · ${t("average item level {n}", { n: fmtInt(+avg.toFixed(1)) })}` : ""}</p></div>
        <div class="page-actions"><button class="act" id="pl-copy">${svg("i-link")}<span>${t("Copy build link")}</span></button>
          <button class="act" id="pl-clear">${svg("i-gem")}<span>${t("Clear")}</span></button></div></header>
      <div class="divider" aria-hidden="true">${svg("i-gem")}</div>
      <div class="paperdoll">
        <div class="pd-col">${LEFT.map(slotBtn).join("")}</div>
        <section class="panel pd-stats"><h2>${t("Totals")}</h2>
          ${ids.length ? `<dl class="facts">
            ${armor ? `<dt>${t("Armor")}</dt><dd>${fmtInt(armor)}</dd>` : ""}
            ${[...stats].sort((a, b) => a[0] - b[0]).map(([st, v]) => `<dt>${esc(statName(st))}</dt><dd>+${fmtInt(v)}</dd>`).join("")}
            ${resist.map((v, j) => v ? `<dt>${resistText(j)}</dt><dd>+${v}</dd>` : "").join("")}
            ${dps ? `<dt>${t("Main-hand DPS")}</dt><dd>${fmtInt(+dps.toFixed(1))}</dd>` : ""}
          </dl>` : `<p class="muted">${t("Click a slot to choose an item. Only gear a {cls} can equip is offered.", { cls: esc(cls.name) })}</p>`}
          ${setCount.size ? `<h2 style="margin-top:16px">${t("Set Bonuses")}</h2>${[...setCount.values()].map(({ set, n }) => `
            <div class="pd-set"><a href="#/itemset/${set.id}" class="tt-gold">${esc(set.name)}</a> <span class="muted small">(${n}/${set.items.length})</span>
            <ul class="plain">${(set.bonuses || []).map(([th, sid, text]) => `<li class="${n >= th ? "set-on" : "muted"}">(${th}) ${link.spell(sid, text)}</li>`).join("")}</ul></div>`).join("")}` : ""}
          <h2 style="margin-top:16px">${t("Talents")}</h2>
          ${talents ? `<p><a class="btn" href="#/talents/${cls.file}/${esc(talents)}">${svg("i-tree")} ${t("Open this talent build")}</a></p>` : ""}
          <form id="pl-t" class="pl-talent"><input type="text" name="t" placeholder="${t("Paste a talent link or build code")}" value="${esc(talents)}"><button class="btn">${t("Attach")}</button></form>
        </section>
        <div class="pd-col">${RIGHT.map(slotBtn).join("")}</div>
        <div class="pd-bottom">${BOTTOM.map(slotBtn).join("")}</div>
      </div>
      <div id="picker" class="picker" hidden></div>`;

    app.querySelectorAll(".slot").forEach((b) => (b.onclick = () => openPicker(b.dataset.slot)));
    app.querySelector("#pl-clear").onclick = () => { for (const k of Object.keys(gear)) delete gear[k]; render(); };
    app.querySelector("#pl-copy").onclick = async (e) => {
      const btn = e.currentTarget;
      try { await navigator.clipboard.writeText(location.href); } catch { /* ignore */ }
      btn.querySelector("span").textContent = t("Copied!");
      setTimeout(() => { btn.querySelector("span").textContent = t("Copy build link"); }, 1600);
    };
    app.querySelector("#pl-t").onsubmit = (e) => {
      e.preventDefault();
      const v = new FormData(e.target).get("t").trim();
      const m = v.match(/talents\/[a-z]+\/([0-9-]+)/) || v.match(/^([0-9-]+)$/);
      location.hash = state().replace(/([?&])t=[^&]*/, "$1").replace(/[?&]$/, "") + (m ? `${state().includes("?") ? "&" : "?"}t=${m[1]}` : "");
    };
  }

  function openPicker(slotKey) {
    const invs = slotInvs(slotKey, classId, gear, rows);
    const pool = itemRows.filter((r) => invs.includes(r[7]) && canUse(classId, r) && r[2] >= 1 && r[4] <= 60);
    const box = app.querySelector("#picker");
    const label = SLOTS.find(([k]) => k === slotKey)[1];
    box.hidden = false;
    box.innerHTML = `<div class="picker-card panel" role="dialog" aria-label="${t("Choose {slot}", { slot: esc(t(label)) })}">
      <div class="section-head"><h2>${esc(t(label))}</h2><button class="act" data-close>${"×"}</button></div>
      <div class="picker-bar"><input type="search" id="pk-q" placeholder="${t("Search {n} items…", { n: fmtInt(pool.length) })}" autocomplete="off">
        <select id="pk-q2"><option value="2">${QUALITY[2]}+</option><option value="3">${QUALITY[3]}+</option><option value="4">${QUALITY[4]}+</option><option value="0">${t("Any quality")}</option></select>
        ${gear[slotKey] ? `<button class="btn" data-remove>${t("Remove")}</button>` : ""}</div>
      <div class="picker-list" id="pk-list"></div></div>`;
    const q = box.querySelector("#pk-q"), qmin = box.querySelector("#pk-q2"), list = box.querySelector("#pk-list");
    const draw = () => {
      const term = deaccent(q.value.toLowerCase().trim()), mq = +qmin.value;
      const hits = pool.filter((r) => r[2] >= mq).map((r) => [term ? (r.en ? Math.min(score(r[1], term), score(r.en, term)) : score(r[1], term)) : 0, r]).filter(([s]) => s < 9)
        .sort((a, b) => a[0] - b[0] || b[1][3] - a[1][3] || b[1][2] - a[1][2]).slice(0, 60);
      list.innerHTML = hits.map(([, r]) => `<button class="pk-item" data-id="${r[0]}" data-tt="item:${r[0]}">${iconHTML(r[8], r[1], "sm", r[2])}
        <span class="sg-text"><span class="sg-name q${r[2]}">${esc(r[1])}</span><span class="sg-sub">${t("Item level {n}", { n: r[3] })}${r[4] > 1 ? ` · ${t("requires {n}", { n: r[4] })}` : ""}</span></span></button>`).join("")
        || `<p class="empty">${t("No items match.")}</p>`;
    };
    draw();
    q.oninput = draw;
    qmin.onchange = draw;
    q.focus();
    const close = () => { box.hidden = true; box.innerHTML = ""; };
    box.onclick = (e) => {
      if (e.target === box || e.target.closest("[data-close]")) return close();
      if (e.target.closest("[data-remove]")) { delete gear[slotKey]; close(); return render(); }
      const it = e.target.closest(".pk-item");
      if (it) {
        gear[slotKey] = +it.dataset.id;
        if (slotKey === "main" && rows.get(gear.main)?.[7] === 17) delete gear.off;
        close();
        render();
      }
    };
    box.onkeydown = (e) => { if (e.key === "Escape") close(); };
  }

  await render();
}
