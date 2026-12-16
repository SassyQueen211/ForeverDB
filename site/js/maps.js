// Maps section: zones, cities, continents, dungeons, raids and battlegrounds (data from tools/import_maps.py).
import { esc, fmtInt, iconHTML, link, getJSON, getIndex, svg, pageHeader, getNpc, NPC_RANK, levelText, t, tn, LANG } from "./lib.js?v=20261203a";

// index rows: instances [key, name, kind, level, players, zone, thumb]
//             (thumb is the entrance zone's map when behindThumb is 1)    + [behindThumb]
//             zones     [key, name, kind, minQuestLevel, 0, continent, thumb, faction, maxQuestLevel]
export const KINDS = Object.fromEntries(Object.entries({
  dungeon: { plural: "Dungeons", one: "Dungeon", icon: "i-gate" },
  raid: { plural: "Raids", one: "Raid", icon: "i-skull" },
  battleground: { plural: "Battlegrounds", one: "Battleground", icon: "i-swords" },
  zone: { plural: "Zones", one: "Zone", icon: "i-map" },
  city: { plural: "Cities", one: "City", icon: "i-map" },
  continent: { plural: "Continents", one: "Continent", icon: "i-map" },
}).map(([k, v]) => [k, { ...v, plural: t(v.plural), one: t(v.one), word: LANG === "en" ? v.one.toLowerCase() : t(v.one) }]));
const ORDER = ["dungeon", "raid", "battleground", "zone", "city", "continent"];
const INSTANCE = new Set(["dungeon", "raid", "battleground"]);

export const getMapIndex = () => getIndex("maps");
const getMap = (key) => getJSON(`maps/${encodeURIComponent(key)}.json`).catch(() => null);
const factsHTML = (facts) => `<dl class="facts">${facts.map(([k, v]) => `<dt>${t(k)}</dt><dd>${v}</dd>`).join("")}</dl>`;
const range = (a, b) => (a && b && a !== b ? `${a}–${b}` : `${a || b}`);

function cardSub(r) {
  if (INSTANCE.has(r[2])) {
    return [r[3] && t("Level {n}", { n: r[3] }), r[4] && t("{n} players", { n: r[4] }), r[5]].filter(Boolean).join(" · ");
  }
  return [r[2] === "zone" && r[3] && t("Levels {n}", { n: range(r[3], r[8]) }), r[7] && r[7] !== "Contested" && t(r[7])].filter(Boolean).join(" · ")
    || KINDS[r[2]].one;
}

export const mapCard = (r) => `<a class="map-card k-${r[2]}" href="#/map/${r[0]}">
  <div class="map-thumb${INSTANCE.has(r[2]) && r[7] ? " behind" : ""}">${r[6] ? `<img src="${esc(r[6])}" alt="" loading="lazy">` : ""}
    ${!r[6] || (INSTANCE.has(r[2]) && r[7]) ? `<div class="map-ph">${svg(KINDS[r[2]].icon)}</div>` : ""}
    <span class="kind-tag">${KINDS[r[2]].one}</span></div>
  <div class="map-meta"><strong>${esc(r[1])}</strong><span>${esc(cardSub(r))}</span></div></a>`;

export const mapSearchRow = (r) => `<li class="name-cell"><span class="kind-ico k-${r[2]}">${svg(KINDS[r[2]].icon)}</span>
  <a href="#/map/${r[0]}">${esc(r[1])}</a> <span class="muted small">${KINDS[r[2]].one}${r[5] ? ` · ${esc(r[5])}` : ""}</span></li>`;

// ------------------------------------------------------------------ list ---
export async function mapsList(app, params) {
  const index = await getMapIndex();
  if (!index.length) {
    app.innerHTML = `${pageHeader(t("Maps"), "", "i-map")}<p class="empty">${t("No map data yet. Run tools/import_maps.py (see the README).")}</p>`;
    return;
  }
  const type = KINDS[params.get("type")] ? params.get("type") : "";
  const count = (k) => index.filter((r) => r[2] === k).length;
  const tabs = [["", t("All")], ...ORDER.filter(count).map((k) => [k, KINDS[k].plural])];
  const byLevel = (a, b) => (a[3] || 99) - (b[3] || 99) || a[1].localeCompare(b[1]);

  const section = (k) => {
    let rows = index.filter((r) => r[2] === k);
    if (!rows.length) return "";
    const head = `<div class="section-head"><h2>${svg(KINDS[k].icon, "h-ico")} ${KINDS[k].plural} <small>${rows.length}</small></h2></div>`;
    if (k === "zone") {
      const groups = {};
      rows.sort(byLevel).forEach((r) => (groups[r[5] || t("Islands")] ||= []).push(r));
      return `<section class="home-section">${head}${Object.entries(groups).sort().map(([cont, rs]) => `
        <h3 class="map-group">${esc(cont)}</h3><div class="map-grid">${rs.map(mapCard).join("")}</div>`).join("")}</section>`;
    }
    rows = k === "city" || k === "continent" || k === "battleground" ? rows.sort((a, b) => a[1].localeCompare(b[1])) : rows.sort(byLevel);
    return `<section class="home-section">${head}<div class="map-grid">${rows.map(mapCard).join("")}</div></section>`;
  };

  app.innerHTML = `${pageHeader(t("Maps"), t("{n} zones, dungeons, raids and battlegrounds", { n: fmtInt(index.length) }), "i-map")}
    <div class="tabs" role="tablist">${tabs.map(([k, label]) =>
      `<a class="chip${k === type ? " active" : ""}" href="#/maps${k ? `?type=${k}` : ""}">${label}</a>`).join("")}</div>
    ${(type ? [type] : ORDER).map(section).join("")}
    <p class="muted small map-credit">${t("Map art, zones, instances and boss lists come from the Forever game client. Dungeon entrances and boss loot come from WoW Classic data ({src}), so they're missing for the new Forever dungeons.",
      { src: `<a href="https://github.com/cmangos/classic-db">CMaNGOS classic-db</a>` })}</p>`;
}

// ---------------------------------------------------------------- viewer ---
// pins: [label, x%, y%, kind, target]; target is a map key ("z1429"), a full hash ("#/npc/448") or empty.
export function mapViewer(img, pins = [], { highlight, caption, compact, layers = "" } = {}) {
  return `<figure class="map-view">
    ${layers ? `<div class="map-layers">${layers}</div>` : ""}
    <div class="map-canvas${highlight ? " has-hl" : ""}${compact ? " compact" : ""}" style="aspect-ratio:${img.w} / ${img.h}">
      <img src="${esc(img.src)}" alt="" loading="lazy">
      ${pins.map(([name, x, y, kind, key]) => {
        const tag = key ? "a" : "span";
        const hl = highlight && (key === highlight || name === highlight);
        const href = key && (key.startsWith("#") ? key : `#/map/${key}`);
        return `<${tag} class="pin pin-${kind}${hl ? " hl" : ""}" style="left:${x}%;top:${y}%"${href ? ` href="${href}"` : ""}>
          <i aria-hidden="true"></i><b>${esc(name)}</b></${tag}>`;
      }).join("")}
    </div>
    <figcaption><span>${caption || ""}</span><a href="${esc(img.src)}" target="_blank" rel="noopener">${t("Full size")} ↗</a></figcaption>
  </figure>`;
}

// quest givers as "!" pins (hidden until the layer is switched on)
const giverPins = (givers = []) => givers.map(([id, name, x, y, n]) => [`${name} (${tn(n, "{n} quest", "{n} quests")})`, x, y, "giver", `#/npc/${id}`]);

// ------------------------------------------------------------------ page ---
export async function mapPage(app, key, notFound) {
  const d = await getMap(key);
  if (!d) return notFound("Map");
  const kind = KINDS[d.kind];
  const isInstance = INSTANCE.has(d.kind);
  const entranceZone = d.entrance ? await getMap(d.entrance[0]) : null;
  const items = d.bosses?.some((b) => b.loot) ? new Map((await getIndex("items")).map((r) => [r[0], r])) : new Map();
  // rare and rare-elite NPCs filed under this zone or instance (npc index: [id, name, minLvl, maxLvl, rank, zone, ...])
  const rares = d.kind === "continent" ? [] : (await getIndex("npcs")).filter((r) => (r[4] === 2 || r[4] === 4) && r[5] === d.name)
    .sort((a, b) => a[2] - b[2] || a[1].localeCompare(b[1]));
  const rarePins = d.image ? (await Promise.all(rares.map(async (r) => {
    const pts = (await getNpc(r[0]))?.spawns?.find((sp) => sp.key === d.key)?.pts || [];
    // many rares have dozens of spawn points along a patrol; keep one marker per ~4% of the map
    const kept = [];
    for (const [x, y] of pts) if (!kept.some(([a, b]) => Math.hypot(a - x, b - y) < 4)) kept.push([x, y]);
    return kept.map(([x, y]) => [`${r[1]} (${t("level {n}", { n: levelText([r[2], r[3]]) })})`, x, y, "rare", `#/npc/${r[0]}`]);
  }))).flat() : [];

  const questsLink = d.quests ? `<a href="#/quests?zone=${encodeURIComponent(d.questZone)}">${tn(d.quests, "{n} quest", "{n} quests")}</a>` : "";
  const facts = [
    ["Type", kind.one],
    d.level && ["Recommended level", d.level.join(" / ")],
    d.players && ["Group size", t("Up to {n} players", { n: d.players })],
    d.entrance && ["Entrance", `<a href="#/map/${d.entrance[0]}">${esc(d.entrance[1])}</a> <span class="muted small">(${Math.round(d.entrance[2])}, ${Math.round(d.entrance[3])})</span>`],
    d.inside && ["Entrance", t("Inside {place}", { place: `<a href="#/map/${d.inside[0]}">${esc(d.inside[1])}</a>` })],
    d.continent && ["Continent", `<a href="#/map/${d.continent[0]}">${esc(d.continent[1])}</a>`],
    d.faction && ["Territory", `<span class="side side-${d.faction === "Contested" ? "both" : d.faction.toLowerCase()}">${esc(t(d.faction))}</span>`],
    d.wings && ["Wings", d.wings.map(esc).join("<br>")],
    d.questLevels && d.kind !== "city" && [isInstance ? "Quest levels" : "Levels", `${range(...d.questLevels)} <span class="muted small">${t("(from quests)")}</span>`],
    questsLink && ["Quests", questsLink],
  ].filter(Boolean);

  const subtitle = isInstance
    ? [d.level && t("Level {n}", { n: d.level.join(" / ") }), kind.word, d.entrance && t("in {place}", { place: esc(d.entrance[1]) }), d.inside && t("inside {place}", { place: esc(d.inside[1]) })].filter(Boolean).join(" ")
    : [kind.one, d.continent && t("in {place}", { place: esc(d.continent[1]) }), d.questLevels && d.kind === "zone" && `· ${t("levels {n}", { n: range(...d.questLevels) })}`].filter(Boolean).join(" ");

  let viewer = "";
  if (d.image) {
    const layers = (d.givers?.length ? `<label class="chip layer-toggle"><input type="checkbox" data-layer="show-givers"> <span class="giver-mark">!</span> ${t("Quest givers")} <small>${d.givers.length}</small></label>` : "")
      + (rarePins.length ? `<label class="chip layer-toggle"><input type="checkbox" data-layer="show-rares"> <span class="rare-mark" aria-hidden="true"></span> ${t("Rare spawns")} <small>${rares.length}</small></label>` : "");
    viewer = mapViewer(d.image, [...(d.pins || []), ...giverPins(d.givers), ...rarePins], {
      layers, compact: d.kind === "continent", caption: d.kind === "continent" ? t("Hover a marker to see the zone, click to open its map.") : "",
    });
  } else if (entranceZone?.image) {
    viewer = mapViewer(entranceZone.image, entranceZone.pins, {
      highlight: d.key,
      caption: t("The entrance to {name} in {zone}.", { name: esc(d.name), zone: `<a href="#/map/${entranceZone.key}">${esc(entranceZone.name)}</a>` }),
    });
  }

  const bossesHTML = d.bosses?.length ? `<section class="panel bosses"><h2>${t("Bosses")} <small class="muted">${d.bosses.length}</small></h2>
    <ol class="boss-list">${d.bosses.map((b, i) => bossHTML(b, i, items)).join("")}</ol>
    ${d.bosses.some((b) => b.loot) ? `<p class="muted small">${t("Loot and drop chances are from WoW Classic (CMaNGOS) and may differ in Forever. Items Forever hasn't released yet (for example the Molten Core gear) are left out.")}</p>`
      : `<p class="muted small">${t("Boss loot for this {kind} isn't in any public dataset yet.", { kind: kind.word })}</p>`}
  </section>` : "";

  const listSection = (title, rows) => rows?.length ? `<section class="panel"><h2>${title}</h2><ul class="plain map-links">${rows.join("")}</ul></section>` : "";
  const instancesHere = (d.instances || []).map(([k, n, kd]) => `<li><span class="kind-ico k-${kd}">${svg(KINDS[kd].icon)}</span><a href="#/map/${k}">${esc(n)}</a>
    <span class="muted small">${KINDS[kd].one}</span></li>`);
  const zonesHere = d.kind === "continent" ? (d.pins || []).filter((p) => p[4]).sort((a, b) => a[0].localeCompare(b[0]))
    .map(([n, , , , k]) => `<li><a href="#/map/${k}">${esc(n)}</a></li>`) : [];

  app.innerHTML = `
    <nav class="breadcrumbs" aria-label="Breadcrumb"><a href="#/maps">${t("Maps")}</a> › <a href="#/maps?type=${d.kind}">${kind.plural}</a>
      ${d.continent ? ` › <a href="#/map/${d.continent[0]}">${esc(d.continent[1])}</a>` : ""}</nav>
    ${pageHeader(d.name, subtitle, kind.icon)}
    <div class="quest-layout map-layout">
      <div class="map-main">
        ${viewer}
        ${d.desc ? `<article class="parchment map-desc">${[].concat(d.desc).map((t) => `<p>${esc(t)}</p>`).join("")}
          ${d.objective ? `<p><strong>${t("Objective:")}</strong> ${esc(d.objective)}</p>` : ""}</article>` : ""}
        ${bossesHTML}
        ${!d.image && !entranceZone && isInstance && d.kind !== "battleground" ? `<p class="muted small">${t("The Forever client has no map for this instance, and its entrance location isn't in public data yet.")}</p>` : ""}
      </div>
      <div class="side">
        <section class="panel"><h2>${t("Quick Facts")}</h2>${factsHTML(facts)}</section>
        ${listSection(t("Dungeons &amp; Raids Here"), instancesHere)}
        ${listSection(t("Zones"), zonesHere)}
        ${rares.length ? `<section class="panel rares"><h2>${t("Rare Spawns")} <small class="muted">${rares.length}</small></h2><ul class="plain">${rares.map((r) =>
          `<li data-rare="${r[0]}">${link.npc(r[0], r[1])} <span class="muted small">${levelText([r[2], r[3]])}</span> <span class="rank-badge r${r[4]}">${NPC_RANK[r[4]]}</span></li>`).join("")}</ul>
          ${rarePins.length ? `<p class="muted small" style="margin:10px 0 0">${t("Switch on “Rare spawns” above the map to see where they appear.")}</p>` : ""}</section>` : ""}
        ${d.subzones?.length ? `<section class="panel"><h2>${t("Areas")} <small class="muted">${d.subzones.length}</small></h2>
          <div class="subzones">${d.subzones.map((s) => `<span class="chip">${esc(s)}</span>`).join("")}</div></section>` : ""}
      </div>
    </div>`;
  const canvas = app.querySelector(".map-canvas");
  app.querySelectorAll("[data-layer]").forEach((box) => {
    box.onchange = () => canvas.classList.toggle(box.dataset.layer, box.checked);
  });
  // hovering a rare in the list shows just that rare's markers
  if (canvas) app.querySelectorAll("[data-rare]").forEach((li) => {
    const pins = canvas.querySelectorAll(`.pin-rare[href="#/npc/${li.dataset.rare}"]`);
    if (!pins.length) return;
    li.onmouseenter = () => { canvas.classList.add("rare-focus"); pins.forEach((p) => p.classList.add("on")); };
    li.onmouseleave = () => { canvas.classList.remove("rare-focus"); pins.forEach((p) => p.classList.remove("on")); };
  });
}

function bossHTML(b, i, items) {
  const loot = (b.loot || []).map(([id, ch]) => [items.get(id), ch]).filter(([r]) => r);
  const main = loot.filter(([r]) => r[2] >= 2), rest = loot.filter(([r]) => r[2] < 2);
  const li = ([r, ch]) => `<li>${iconHTML(r[8], r[1], "sm", r[2])}${link.item(r[0], r[1], r[2])}<span class="chance">${ch >= 100 ? "100" : ch >= 10 ? Math.round(ch) : ch}%</span></li>`;
  return `<li class="boss">
    <div class="boss-head"><span class="chain-num">${i + 1}</span><h3>${b.npc ? `<a href="#/npc/${b.npc}">${esc(b.name)}</a>` : esc(b.name)}</h3>
      ${b.level ? `<span class="muted small">${b.level >= 63 ? t("Boss level ??") : t("Level {n}", { n: b.level })}</span>` : ""}</div>
    ${main.length ? `<ul class="loot">${main.map(li).join("")}</ul>` : ""}
    ${rest.length ? `<details class="loot-more"><summary>${main.length ? tn(rest.length, "{n} more common drop", "{n} more common drops") : tn(rest.length, "{n} common drop", "{n} common drops")}</summary><ul class="loot">${rest.map(li).join("")}</ul></details>` : ""}
  </li>`;
}
