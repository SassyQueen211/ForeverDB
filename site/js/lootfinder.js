// Dungeon loot finder: best boss drops per slot for a class and level range.
import { esc, fmtInt, iconHTML, link, getJSON, getIndex, pageHeader, QUALITY, SLOT_FILTERS, canUse, t } from "./lib.js?v=20261203a";

const SLOTS = SLOT_FILTERS.filter(([n]) => !["Shirt", "Tabard", "Bag", "Ammo", "Relic"].includes(n));

export async function lootFinder(app, params) {
  const [loot, items, maps, classes] = await Promise.all([
    getJSON("maps/loot.json").catch(() => []), getIndex("items"), getIndex("maps"), getJSON("classes.json").catch(() => ({})),
  ]);
  const itemById = new Map(items.map((r) => [r[0], r]));
  const inst = new Map(maps.map((r) => [r[0], r]));
  const p = (k, d = "") => params.get(k) ?? d;
  const cls = p("class"), slot = p("slot"), kind = p("kind"), minq = +p("q", "2");
  const maxlvl = +p("lvl", "60") || 60;
  const minChance = +p("chance", "0");

  // one entry per item: keep the best source
  const best = new Map();
  for (const [iid, key, boss, chance] of loot) {
    const r = itemById.get(iid), m = inst.get(key);
    if (!r || !m || r[7] === 0) continue; // equippable only
    if (r[2] < minq || (cls && !canUse(+cls, r)) || r[4] > maxlvl || (kind && m[2] !== kind) || chance < minChance) continue;
    if (slot) { const s = SLOTS.find(([n]) => n === slot); if (!s || !s[1].includes(r[7])) continue; }
    const cur = best.get(iid);
    if (!cur || chance > cur[3]) best.set(iid, [r, m, boss, chance]);
  }
  const groups = SLOTS.map(([name, invs]) => [name, [...best.values()].filter(([r]) => invs.includes(r[7]))
    .sort((a, b) => b[0][3] - a[0][3] || b[0][2] - a[0][2] || b[3] - a[3])]).filter(([, rs]) => rs.length);
  const opt = (v, label, cur) => `<option value="${v}"${String(v) === String(cur) ? " selected" : ""}>${esc(label)}</option>`;

  app.innerHTML = `${pageHeader(t("Loot Finder"), t("The best dungeon and raid drops for your class, slot by slot"), "i-gate")}
    <form class="filters filter-row" id="lf">
      <label class="field"><span>${t("Class")}</span><select name="class">${opt("", t("Any class"), cls)}${Object.entries(classes).map(([id, c]) => opt(id, c.name, cls)).join("")}</select></label>
      <label class="field"><span>${t("Slot")}</span><select name="slot">${opt("", t("All slots"), slot)}${SLOTS.map(([n]) => opt(n, t(n), slot)).join("")}</select></label>
      <label class="field narrow"><span>${t("Your level")}</span><input type="number" name="lvl" min="1" max="60" value="${esc(p("lvl", "60"))}"></label>
      <label class="field"><span>${t("Quality")}</span><select name="q">${[2, 3, 4, 5].map((q) => opt(q, `${QUALITY[q]}+`, minq)).join("")}</select></label>
      <label class="field"><span>${t("Content")}</span><select name="kind">${opt("", t("Dungeons & raids"), kind)}${opt("dungeon", t("Dungeons only"), kind)}${opt("raid", t("Raids only"), kind)}</select></label>
      <label class="field"><span>${t("Drop chance")}</span><select name="chance">${[0, 5, 10, 20].map((c) => opt(c, c ? `${c}%+` : t("Any"), minChance)).join("")}</select></label>
    </form>
    <p class="muted small">${t("{n} items match. Gear you can't equip, and items that need a higher level, are hidden. Drop chances are from WoW Classic (CMaNGOS); loot Forever hasn't released yet isn't listed.", { n: fmtInt(best.size) })}</p>
    <div class="lf-groups">${groups.map(([name, rs]) => `<section class="panel"><div class="section-head"><h2>${esc(t(name))} <small>${rs.length}</small></h2></div>
      <div class="table-wrap flat"><table class="list"><thead><tr><th>${t("Item")}</th><th class="num">${t("iLvl")}</th><th class="num">${t("Req.")}</th><th>${t("Drops from")}</th><th class="num">${t("Chance")}</th></tr></thead><tbody>
      ${rs.slice(0, slot ? 100 : 8).map(([r, m, boss, ch]) => `<tr><td><span class="name-cell">${iconHTML(r[8], r[1], "sm", r[2])}${link.item(r[0], r[1], r[2])}</span></td>
        <td class="num">${r[3]}</td><td class="num">${r[4] || ""}</td>
        <td>${esc(boss)} <span class="muted small">· <a href="#/map/${m[0]}">${esc(m[1])}</a></span></td>
        <td class="num">${ch >= 10 ? Math.round(ch) : ch}%</td></tr>`).join("")}
      </tbody></table></div>
      ${!slot && rs.length > 8 ? `<p class="small more"><a href="#/lootfinder?${new URLSearchParams({ ...Object.fromEntries(params), slot: name })}">${t("All {n} {slot} items", { n: rs.length, slot: esc(t(name)) })} →</a></p>` : ""}
    </section>`).join("") || `<p class="empty">${t("Nothing matches. Try a lower quality or another slot.")}</p>`}</div>`;

  const f = app.querySelector("#lf");
  f.onchange = () => {
    const ps = new URLSearchParams([...new FormData(f)].filter(([, v]) => v !== ""));
    location.hash = `#/lootfinder?${ps}`;
  };
}
