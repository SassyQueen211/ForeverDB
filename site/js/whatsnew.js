// "What's new in Forever" (vs WoW Classic) and the patch tracker (build to build).
import { mapCard } from "./maps.js?v=20261203a";
import { esc, fmtInt, iconHTML, link, getJSON, getIndex, pageHeader, statName, resistText, QUALITY, classColor, classIcon, t as T } from "./lib.js?v=20261203a";
// (per-class talent diffs are called "t" below, so the translator is imported as T)

const itemLink = (r) => `<span class="name-cell">${iconHTML(r[8], r[1], "sm", r[2])}${link.item(r[0], r[1], r[2])}</span>`;
const fieldName = (f) => f.startsWith("stat:") ? statName(+f.slice(5)) : f.startsWith("resist:") ? resistText(+f.slice(7)) : T(f);
const fmtVal = (f, v) => f === "Quality" ? `<span class="q${v}">${QUALITY[v] || v}</span>` : f === "Speed" ? (v / 1000).toFixed(2) : esc(v ?? "—");
export const changeRows = (ch) => ch.map(([f, a, b]) => `<tr><td>${esc(fieldName(f))}</td><td class="num old">${fmtVal(f, a)}</td>
  <td class="num">${fmtVal(f, b)}${typeof a === "number" && typeof b === "number" && f !== "Quality" ? ` <span class="${b > a ? "rep-up" : "rep-down"} small">(${b > a ? "+" : ""}${f === "Speed" ? ((b - a) / 1000).toFixed(2) : b - a})</span>` : ""}</td></tr>`).join("");

/** Box for item pages: how this item differs from Classic. Empty string when unchanged. */
export async function itemChangesHTML(id) {
  const ch = (await getJSON(`whatsnew/items/${Math.floor(id / 1000)}.json`).catch(() => ({})))[id];
  if (!ch) return "";
  return `<section class="panel changed-box"><h2>${T("Changed in Forever")}</h2>
    <table class="mini"><thead><tr><th></th><th class="num">Classic</th><th class="num">Forever</th></tr></thead><tbody>${changeRows(ch)}</tbody></table>
    <p class="muted small" style="margin-top:8px">${T("Compared with WoW Classic 1.12.")} <a href="#/whatsnew?tab=changed">${T("All changed items")} →</a></p></section>`;
}

const TABS = [["", "Overview"], ["items", "New items"], ["changed", "Changed items"], ["quests", "New quests"], ["talents", "Talents"], ["abilities", "Class abilities"]].map(([k, l]) => [k, T(l)]);

export async function whatsNew(app, params) {
  const s = await getJSON("whatsnew/summary.json").catch(() => null);
  if (!s) {
    app.innerHTML = `${pageHeader(T("What's New in Forever"), "", "i-gem")}<p class="empty">${T("Not generated yet. Run tools/diff_classic.py (see the README).")}</p>`;
    return;
  }
  const tab = TABS.some(([k]) => k === params.get("tab")) ? params.get("tab") : "";
  const page = Math.max(1, +(params.get("page") || 1)), per = 100;
  const [items, quests, maps, classes] = await Promise.all([getIndex("items"), getIndex("quests"), getIndex("maps"), getJSON("classes.json").catch(() => ({}))]);
  const I = new Map(items.map((r) => [r[0], r])), Q = new Map(quests.map((r) => [r[0], r])), M = new Map(maps.map((r) => [r[0], r]));
  const talentCount = Object.values(s.talents).reduce((n, t) => n + t.added.length, 0);
  const pager = (total) => total > per ? `<div class="pager">${page > 1 ? `<a class="btn" href="#/whatsnew?tab=${tab}&page=${page - 1}">← ${T("Previous")}</a>` : ""}
    <span class="chip">${T("Page {p} of {n}", { p: page, n: Math.ceil(total / per) })}</span>${page * per < total ? `<a class="btn" href="#/whatsnew?tab=${tab}&page=${page + 1}">${T("Next")} →</a>` : ""}</div>` : "";
  const slice = (list) => list.slice((page - 1) * per, page * per);

  let body = "";
  if (!tab) {
    const card = (n, label, href, sub) => `<a class="stat" href="${href}"><div><strong>${fmtInt(n)}</strong><span>${label}</span>${sub ? `<small class="muted">${sub}</small>` : ""}</div></a>`;
    body = `<section class="stats whatsnew-stats">
        ${card(s.items.length, T("New items"), "#/whatsnew?tab=items")}${card(s.changed.length, T("Changed items"), "#/whatsnew?tab=changed")}
        ${card(s.quests.length, T("New quests"), "#/whatsnew?tab=quests")}${card(talentCount, T("New talents"), "#/whatsnew?tab=talents")}</section>
      <section class="home-section"><div class="section-head"><h2>${T("New zones &amp; dungeons")}</h2></div>
        <div class="map-grid">${s.maps.map((k) => M.get(k)).filter(Boolean).map(mapCard).join("")}</div></section>
      <section class="home-section two-col"><div><div class="section-head"><h2>${T("Top new items")}</h2><a href="#/whatsnew?tab=items">${T("All {n}", { n: fmtInt(s.items.length) })} →</a></div>
        <ul class="plain">${s.items.slice(0, 12).map((i) => I.get(i)).filter(Boolean).map((r) => `<li>${itemLink(r)}</li>`).join("")}</ul></div>
        <div><div class="section-head"><h2>${T("Biggest item changes")}</h2><a href="#/whatsnew?tab=changed">${T("All {n}", { n: fmtInt(s.changed.length) })} →</a></div>
        <ul class="plain">${s.changed.slice(0, 12).map((i) => I.get(i)).filter(Boolean).map((r) => `<li>${itemLink(r)}</li>`).join("")}</ul></div></section>`;
  } else if (tab === "items") {
    body = `<div class="table-wrap"><table class="list"><thead><tr><th>${T("Item")}</th><th class="num">${T("iLvl")}</th><th class="num">${T("Req.")}</th></tr></thead><tbody>
      ${slice(s.items).map((i) => I.get(i)).filter(Boolean).map((r) => `<tr><td>${itemLink(r)}</td><td class="num">${r[3]}</td><td class="num">${r[4] || ""}</td></tr>`).join("")}
      </tbody></table></div>${pager(s.items.length)}`;
  } else if (tab === "changed") {
    const ids = slice(s.changed);
    const chunks = {};
    await Promise.all([...new Set(ids.map((i) => Math.floor(i / 1000)))].map(async (c) => { chunks[c] = await getJSON(`whatsnew/items/${c}.json`).catch(() => ({})); }));
    body = `<div class="changed-list">${ids.map((i) => [I.get(i), chunks[Math.floor(i / 1000)]?.[i]]).filter(([r, ch]) => r && ch).map(([r, ch]) => `
      <section class="panel"><h3>${itemLink(r)}</h3><table class="mini"><thead><tr><th></th><th class="num">Classic</th><th class="num">Forever</th></tr></thead>
      <tbody>${changeRows(ch)}</tbody></table></section>`).join("")}</div>${pager(s.changed.length)}`;
  } else if (tab === "quests") {
    body = `<div class="table-wrap"><table class="list"><thead><tr><th>${T("Quest")}</th><th class="num">${T("Level")}</th><th>${T("Faction")}</th><th>${T("Zone")}</th></tr></thead><tbody>
      ${slice(s.quests).map((q) => Q.get(q)).filter(Boolean).map((r) => `<tr><td>${link.quest(r[0], r[1])}</td><td class="num">${r[2]}</td>
        <td><span class="side side-${esc(r[4]).toLowerCase()}">${esc(T(r[4]))}</span></td><td>${esc(r[5])}</td></tr>`).join("")}
      </tbody></table></div>${pager(s.quests.length)}`;
  } else if (tab === "talents") {
    body = `<div class="talent-diff">${Object.entries(s.talents).map(([file, t]) => `<section class="panel tc" style="--cls:${classColor(file)}">
      <h2 class="name-cell">${iconHTML(classIcon(file), t.class, "sm")}<a href="#/talents/${file}">${esc(t.class)}</a></h2>
      <p class="muted small">${T("{kept} talents kept from Classic · {added} new · {removed} removed", { kept: t.kept, added: t.added.length, removed: t.removed.length })}</p>
      <h3 class="diff-h">${T("New")}</h3><ul class="plain">${t.added.map(([n, icon, sid]) => `<li class="name-cell">${iconHTML(icon, n, "sm")}${link.spell(sid, n)}</li>`).join("")}</ul>
      ${t.removed.length ? `<h3 class="diff-h">${T("Removed")}</h3><p class="muted small">${t.removed.map(esc).join(" · ")}</p>` : ""}</section>`).join("")}</div>`;
  } else if (tab === "abilities") {
    body = `<div class="talent-diff">${Object.entries(s.abilities).map(([cid, list]) => {
      const c = classes[cid];
      return c ? `<section class="panel tc" style="--cls:${classColor(c.file)}"><h2 class="name-cell">${iconHTML(classIcon(c.file), c.name, "sm")}${esc(c.name)}</h2>
        <ul class="plain">${list.map(([sid, n]) => `<li>${link.spell(sid, n)}</li>`).join("")}</ul></section>` : "";
    }).join("")}</div>`;
  }

  app.innerHTML = `${pageHeader(T("What's New in Forever"), T("Compared with WoW Classic (items: Classic 1.12; talents, zones and abilities: Classic Era {b})", { b: esc(s.baseline) }), "i-gem")}
    <div class="tabs">${TABS.map(([k, label]) => `<a class="chip${k === tab ? " active" : ""}" href="#/whatsnew${k ? `?tab=${k}` : ""}">${label}</a>`).join("")}</div>
    ${body}`;
}

// ------------------------------------------------------------------ patches
export async function patchList(app) {
  const index = await getJSON("patches/index.json").catch(() => []);
  const meta = await getJSON("meta.json").catch(() => ({}));
  app.innerHTML = `${pageHeader(T("Patch Tracker"), T("What changed in each WoW: Forever client build"), "i-scroll")}
    ${index.length ? `<div class="table-wrap"><table class="list"><thead><tr><th>${T("Build")}</th><th>${T("Compared with")}</th><th>${T("Imported")}</th>
      <th class="num">${T("Items +/−/changed")}</th><th class="num">${T("Spells +/−/changed")}</th><th class="num">${T("Talent changes")}</th></tr></thead><tbody>
      ${index.map((e) => `<tr><td><a href="#/patch/${esc(e.build)}">${esc(e.build)}</a></td><td class="muted">${esc(e.from)}</td><td>${esc(e.date)}</td>
        <td class="num">${e.items.map(fmtInt).join(" / ")}</td><td class="num">${e.spells.map(fmtInt).join(" / ")}</td><td class="num">${fmtInt(e.talents)}</td></tr>`).join("")}
      </tbody></table></div>`
      : `<p class="empty">${T("No patch notes yet. Each import (currently build {b}) is compared with the previous one, so changes appear after the next client update.", { b: esc(meta.build || "?") })}</p>`}`;
}

export async function patchPage(app, build, params, notFound) {
  const p = await getJSON(`patches/${build}.json`).catch(() => null);
  if (!p) return notFound("Patch");
  const tab = params.get("tab") || "items";
  const items = new Map((await getIndex("items")).map((r) => [r[0], r]));
  const spells = new Map((await getIndex("spells")).map((r) => [r[0], r]));
  const il = (i) => (items.get(i) ? itemLink(items.get(i)) : `${T("Item")} #${i}`);
  let body = "";
  if (tab === "items") {
    body = `${p.items.added.length ? `<section class="panel"><h2>${T("Added")} <small class="muted">${fmtInt(p.items.counts[0])}</small></h2><ul class="loot">${p.items.added.slice(0, 300).map((i) => `<li>${il(i)}</li>`).join("")}</ul></section>` : ""}
      ${p.items.removed.length ? `<section class="panel"><h2>${T("Removed")} <small class="muted">${fmtInt(p.items.counts[1])}</small></h2><p class="muted">${p.items.removed.slice(0, 300).map(([, n]) => esc(n)).join(" · ")}</p></section>` : ""}
      ${p.items.changed.length ? `<section class="panel"><h2>${T("Changed")} <small class="muted">${fmtInt(p.items.counts[2])}</small></h2>
        <div class="changed-list">${p.items.changed.slice(0, 200).map(([i, ch]) => `<div><h3>${il(i)}</h3><table class="mini"><thead><tr><th></th><th>${T("Before")}</th><th>${T("After")}</th></tr></thead><tbody>
        ${ch.map(([f, a, b]) => `<tr><td>${esc(f)}</td><td class="old">${esc(JSON.stringify(a ?? "—"))}</td><td>${esc(JSON.stringify(b ?? "—"))}</td></tr>`).join("")}</tbody></table></div>`).join("")}</div></section>` : ""}`;
  } else if (tab === "spells") {
    body = `${p.spells.added.length ? `<section class="panel"><h2>${T("Added")} <small class="muted">${fmtInt(p.spells.counts[0])}</small></h2><ul class="plain npc-cols">${p.spells.added.slice(0, 300).map((i) => `<li>${link.spell(i, spells.get(i)?.[1] || `Spell #${i}`)}</li>`).join("")}</ul></section>` : ""}
      ${p.spells.changed.length ? `<section class="panel"><h2>${T("Changed text")} <small class="muted">${fmtInt(p.spells.counts[2])}</small></h2>
        <div class="changed-list">${p.spells.changed.slice(0, 200).map(([i, n, a, b]) => `<div><h3>${link.spell(i, n)}</h3><p class="old small">${esc(a)}</p><p class="small">${esc(b)}</p></div>`).join("")}</div></section>` : ""}`;
  } else {
    body = Object.entries(p.talents).map(([f, t]) => `<section class="panel"><h2><a href="#/talents/${f}">${esc(f[0].toUpperCase() + f.slice(1))}</a></h2>
      ${t.added.length ? `<p><strong>${T("New:")}</strong> ${t.added.map(esc).join(", ")}</p>` : ""}${t.removed.length ? `<p><strong>${T("Removed:")}</strong> ${t.removed.map(esc).join(", ")}</p>` : ""}
      ${t.changed.map(([n, a, b]) => `<div class="small"><strong>${esc(n)}</strong>${a[0] !== b[0] ? ` · ${T("ranks {a} → {b}", { a: a[0], b: b[0] })}` : ""}${a[1] !== b[1] ? `<p class="old">${esc(a[1])}</p><p>${esc(b[1])}</p>` : ""}</div>`).join("")}</section>`).join("")
      || `<p class="empty">${T("No talent changes.")}</p>`;
  }
  const tabs = [["items", `${T("Items")} (${fmtInt(p.items.counts.reduce((a, b) => a + b, 0))})`], ["spells", `${T("Spells")} (${fmtInt(p.spells.counts.reduce((a, b) => a + b, 0))})`], ["talents", T("Talents")]];
  app.innerHTML = `<nav class="breadcrumbs"><a href="#/patches">${T("Patch Tracker")}</a></nav>
    ${pageHeader(T("Build {b}", { b: p.build }), T("Changes since {from} · imported {date}", { from: esc(p.from), date: esc(p.date) }), "i-scroll")}
    <div class="tabs">${tabs.map(([k, l]) => `<a class="chip${k === tab ? " active" : ""}" href="#/patch/${esc(build)}?tab=${k}">${l}</a>`).join("")}</div>
    <div class="patch-body">${body || `<p class="empty">${T("No changes in this category.")}</p>`}</div>`;
}
