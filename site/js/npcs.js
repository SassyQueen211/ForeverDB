// NPC pages (data from tools/import_npcs.py).
import { esc, fmtInt, iconHTML, link, getJSON, getIndex, getNpc, svg, pageHeader, NPC_RANK, levelText, t, tn } from "./lib.js?v=20261203a";
import { mapViewer } from "./maps.js?v=20261203a";

// index row: [id, name, minLevel, maxLevel, rank, zone, subname, reaction, isVendor, questsStarted]
export const REACT = { alliance: [t("Alliance"), "side-alliance"], horde: [t("Horde"), "side-horde"], both: [t("Friendly"), "side-both"], hostile: [t("Hostile"), "react-hostile"] };
const getMap = (key) => getJSON(`maps/${encodeURIComponent(key)}.json`).catch(() => null);
const factsHTML = (facts) => `<dl class="facts">${facts.map(([k, v]) => `<dt>${t(k)}</dt><dd>${v}</dd>`).join("")}</dl>`;
const chance = (c) => (c == null ? `<span class="muted">${t("quest")}</span>` : `${c >= 10 ? Math.round(c) : c}%`);

export const npcSearchRow = (r) => `<li class="name-cell"><span class="kind-ico">${svg("i-npc")}</span>${link.npc(r[0], r[1])}
  <span class="muted small">${t("Level {n}", { n: levelText([r[2], r[3]]) })}${r[4] ? ` ${NPC_RANK[r[4]]}` : ""}${r[5] ? ` · ${esc(r[5])}` : ""}</span></li>`;

export async function npcPage(app, id, notFound) {
  const d = await getNpc(id);
  if (!d) return notFound("NPC");
  const [items, zoneMaps] = await Promise.all([
    d.loot || d.sells ? getIndex("items").then((rows) => new Map(rows.map((r) => [r[0], r]))) : new Map(),
    Promise.all((d.spawns || []).map((s) => (s.key ? getMap(s.key) : null))),
  ]);
  const react = REACT[d.react] || REACT.hostile;
  const first = d.spawns?.[0];
  const where = (s) => (s.key ? `<a href="#/map/${s.key}">${esc(s.zone)}</a>` : esc(s.zone));

  const facts = [
    ["Level", `${levelText(d.level)}${d.rank ? ` <span class="rank-badge r${d.rank}">${NPC_RANK[d.rank]}</span>` : ""}`],
    ["Reaction", `<span class="${react[1]}">${react[0]}</span>`],
    d.spawns?.length && ["Location", d.spawns.map(where).join(", ")],
    first?.pts?.length && first.key?.startsWith("z") && ["Coordinates", `${Math.round(first.pts[0][0])}, ${Math.round(first.pts[0][1])}${first.pts.length > 1 ? ` <span class="muted small">${t("(+{n} more)", { n: first.pts.length - 1 })}</span>` : ""}`],
    ["NPC ID", id],
  ].filter(Boolean);

  // map: one tab per zone that has art; spawn dots on it
  const mapped = (d.spawns || []).map((s, i) => [s, zoneMaps[i]]).filter(([s, m]) => m?.image && s.pts.length && s.key.startsWith("z"));
  const viewer = (i) => {
    const [s, m] = mapped[i];
    return mapViewer(m.image, s.pts.map(([x, y]) => [d.name, x, y, d.react === "hostile" ? "spawn-hostile" : "spawn-friendly", ""]), {
      caption: t(s.pts.length === 1 ? "Location in {zone}." : "{n} spawn points in {zone}.", { n: s.pts.length, zone: `<a href="#/map/${s.key}">${esc(s.zone)}</a>` }),
      layers: mapped.length > 1 ? mapped.map(([z], j) => `<button class="chip${j === i ? " active" : ""}" data-zone="${j}">${esc(z.zone)}</button>`).join("") : "",
    });
  };
  const inInstance = (d.spawns || []).find((s) => s.key?.startsWith("i"));

  const questList = (title, qs) => qs?.length ? `<section class="panel"><h2>${t(title)} <small class="muted">${qs.length}</small></h2>
    <ul class="plain">${qs.map(([q, n, l]) => `<li>${link.quest(q, n)} <span class="muted small">(${l})</span></li>`).join("")}</ul></section>` : "";

  const loot = (d.loot || []).map(([i, c]) => [items.get(i), c]).filter(([r]) => r);
  const lootHTML = loot.length ? `<section class="panel"><h2>${t("Drops")} <small class="muted">${d.lootCount > loot.length ? t("top {n} of {total}", { n: loot.length, total: fmtInt(d.lootCount) }) : loot.length}</small></h2>
    <ul class="loot">${loot.map(([r, c]) => `<li>${iconHTML(r[8], r[1], "sm", r[2])}${link.item(r[0], r[1], r[2])}<span class="chance">${chance(c)}</span></li>`).join("")}</ul>
    <p class="muted small" style="margin-top:10px">${t("Drop chances are from WoW Classic (CMaNGOS) and may differ in Forever; \"quest\" marks quest-item drops from QuestieDB.")}</p></section>` : "";
  const sells = (d.sells || []).map((i) => items.get(i)).filter(Boolean);
  const sellsHTML = sells.length ? `<section class="panel"><h2>${t("Sells")} <small class="muted">${sells.length}</small></h2>
    <ul class="loot">${sells.map((r) => `<li>${iconHTML(r[8], r[1], "sm", r[2])}${link.item(r[0], r[1], r[2])}</li>`).join("")}</ul></section>` : "";

  const sub = [d.sub && `&lt;${esc(d.sub)}&gt;`, `${t("Level {n}", { n: levelText(d.level) })}${d.rank ? ` ${NPC_RANK[d.rank]}` : ""}`, first && t("in {place}", { place: esc(first.zone) })].filter(Boolean).join(" · ");
  app.innerHTML = `
    <nav class="breadcrumbs" aria-label="Breadcrumb"><a href="#/npcs">${t("NPCs")}</a>${first ? ` › <a href="#/npcs?zone=${encodeURIComponent(first.zone)}">${esc(first.zone)}</a>` : ""}</nav>
    ${pageHeader(d.name, sub, "i-npc")}
    <div class="quest-layout">
      <div class="map-main">
        ${mapped.length ? `<div id="npc-map">${viewer(0)}</div>` : ""}
        ${inInstance && !mapped.length ? `<p class="chain-bar">${svg("i-gate")}<span>${t("Found inside {place}.", { place: `<a href="#/map/${inInstance.key}">${esc(inInstance.zone)}</a>` })}</span></p>` : ""}
        ${lootHTML}${sellsHTML}
      </div>
      <div class="side">
        <section class="panel"><h2>${t("Quick Facts")}</h2>${factsHTML(facts)}</section>
        ${questList("Starts", d.starts)}
        ${questList("Ends", d.ends)}
      </div>
    </div>`;
  const box = app.querySelector("#npc-map");
  box?.addEventListener("click", (e) => {
    const b = e.target.closest("[data-zone]");
    if (b) box.innerHTML = viewer(+b.dataset.zone);
  });
}
