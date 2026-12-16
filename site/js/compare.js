// Item comparison: up to four items side by side, with their tooltips and a stat-by-stat table.
// URL: #/compare?i=<id>,<id>,…   The list is also kept in localStorage so "Add to compare" on item pages adds to it.
import { esc, getIndex, getItem, iconHTML, itemTooltipHTML, link, pageHeader, statName, resistText, fmtInt, t } from "./lib.js?v=20261203a";
import { score, deaccent } from "./search.js?v=20261203a";

export const MAX_COMPARE = 4;
const KEY = "fc.compare";
export const compareList = () => { try { return JSON.parse(localStorage.getItem(KEY) || "[]").filter(Number.isInteger); } catch { return []; } };
export const setCompareList = (ids) => { try { localStorage.setItem(KEY, JSON.stringify(ids.slice(-MAX_COMPARE))); } catch { /* storage unavailable */ } };
export const compareHash = (ids) => `#/compare${ids.length ? `?i=${ids.join(",")}` : ""}`;

const PRIMARY = [4, 3, 7, 5, 6, 1, 0]; // Strength, Agility, Stamina, Intellect, Spirit, Health, Mana

/** All comparable numbers of one item: [key, label, value, higherIsBetter, group] */
function values(d) {
  const out = [["ilvl", t("Item level"), d.ilvl, true, 0]];
  if (d.req > 1) out.push(["req", t("Required level"), d.req, null, 0]);
  if (d.armor) out.push(["armor", t("Armor"), d.armor, true, 1]);
  if (d.dmg && d.speed) {
    const [lo, hi] = d.dmg;
    out.push(["dps", t("Damage per second"), +(((lo + hi) / 2) / (d.speed / 1000)).toFixed(1), true, 1]);
    out.push(["dmgmax", t("Maximum damage"), hi, true, 1]);
    out.push(["speed", t("Speed"), +(d.speed / 1000).toFixed(2), null, 1]);
  }
  for (const [st, v] of d.stats || []) out.push([`s${st}`, statName(st), v, true, PRIMARY.includes(st) ? 2 : 3]);
  (d.resist || []).forEach((v, i) => v && out.push([`r${i}`, resistText(i), v, true, 4]));
  // "Equip: Increases damage and healing done by magical spells and effects by up to 12." -> one comparable row
  for (const [trig, , text] of d.effects || []) {
    const nums = String(text).match(/\d+(\.\d+)?/g);
    if (trig === "Equip" && nums?.length === 1) {
      const label = text.replace(/\d+(\.\d+)?/, "X").replace(/\.$/, "");
      out.push([`fx:${label}`, label, +nums[0], true, 5]);
    }
  }
  return out;
}

export async function comparePage(app, params) {
  const fromUrl = (params.get("i") || "").split(",").map(Number).filter((n) => Number.isInteger(n) && n > 0);
  const ids = [...new Set(fromUrl.length ? fromUrl : compareList())].slice(0, MAX_COMPARE);
  setCompareList(ids);
  if (!fromUrl.length && ids.length) history.replaceState(null, "", compareHash(ids));
  const items = (await Promise.all(ids.map(async (id) => [id, await getItem(id)]))).filter(([, d]) => d);

  // rows: every key any item has, in group order, keeping the first label seen
  const per = items.map(([, d]) => new Map(values(d).map((v) => [v[0], v])));
  const rows = new Map();
  for (const m of per) for (const v of m.values()) if (!rows.has(v[0])) rows.set(v[0], v);
  const ordered = [...rows.values()].sort((a, b) => a[4] - b[4]);

  const cell = (m, [key, , , better], first) => {
    const v = m.get(key)?.[2];
    if (v == null) return `<td class="num muted">–</td>`;
    const all = per.map((x) => x.get(key)?.[2] ?? 0);
    const best = better && items.length > 1 && v === Math.max(...all) && all.some((x) => x !== v);
    const base = first.get(key)?.[2];
    const diff = m === first || better == null || base == null ? "" : +(v - base).toFixed(2);
    return `<td class="num${best ? " best" : ""}">${fmtInt(v)}${diff ? ` <small class="${diff > 0 ? "up" : "down"}">${diff > 0 ? "+" : ""}${fmtInt(diff)}</small>` : ""}</td>`;
  };

  app.innerHTML = `${pageHeader(t("Compare Items"), items.length ? t("{n} of {max} items · differences are shown against the first item", { n: items.length, max: MAX_COMPARE }) : t("Put up to four items side by side"), "i-sword")}
    <form class="filters cmp-add" id="cmp-add" autocomplete="off">
      <label class="field grow"><span>${t("Add an item")}</span><input type="search" id="cmp-q" placeholder="${t("Search by name…")}" ${items.length >= MAX_COMPARE ? "disabled" : ""}></label>
      ${items.length ? `<button type="button" class="btn ghost" id="cmp-clear">${t("Clear all")}</button>` : ""}
      <div class="cmp-hits" id="cmp-hits"></div>
    </form>
    ${items.length ? `
    <div class="cmp-cols" style="--n:${items.length}">${items.map(([id, d], i) => `<div class="cmp-col">
      <div class="cmp-head">${iconHTML(d.icon, d.name, "", d.quality)}${link.item(id, d.name, d.quality)}
        <button class="act cmp-x" data-remove="${id}" title="${t("Remove from comparison")}" aria-label="${t("Remove {name}", { name: esc(d.name) })}">×</button></div>
      <div class="tooltip static">${itemTooltipHTML(id, d)}</div>${i === 0 && items.length > 1 ? `<p class="muted small cmp-base">${t("Baseline")}</p>` : ""}</div>`).join("")}</div>
    ${items.length > 1 ? `<div class="table-wrap cmp-table"><table class="list"><thead><tr><th scope="col">${t("Stat")}</th>${items.map(([id, d]) =>
      `<th scope="col" class="num"><span class="q${d.quality}">${esc(d.name)}</span></th>`).join("")}</tr></thead>
      <tbody>${ordered.map((r) => `<tr><td>${esc(r[1])}</td>${per.map((m) => cell(m, r, per[0])).join("")}</tr>`).join("")}</tbody></table></div>
      <p class="muted small" style="margin-top:12px">${t("Green numbers are better than the first item, red ones worse; the highest value in each row is highlighted. Equip effects with a single number (spell damage, crit chance…) are compared too; other effects are only in the tooltips.")}</p>` : ""}`
    : `<p class="empty">${t("Nothing to compare yet. Search for an item above, or use “Add to compare” on any item page.")}</p>`}`;

  const go = (list) => { setCompareList(list); location.hash = compareHash(list); };
  app.querySelectorAll("[data-remove]").forEach((b) => { b.onclick = () => go(ids.filter((x) => x !== +b.dataset.remove)); });
  app.querySelector("#cmp-clear")?.addEventListener("click", () => go([]));

  const q = app.querySelector("#cmp-q"), hits = app.querySelector("#cmp-hits");
  const index = await getIndex("items");
  const equippable = index.filter((r) => r[7] > 0); // inventory type > 0: something you can wear or wield
  q.oninput = () => {
    const term = deaccent(q.value.toLowerCase().trim());
    if (term.length < 2) { hits.innerHTML = ""; return; }
    const found = equippable.map((r) => [r.en ? Math.min(score(r[1], term), score(r.en, term)) : score(r[1], term), r]).filter(([s]) => s < 9)
      .sort((a, b) => a[0] - b[0] || b[1][3] - a[1][3]).slice(0, 10);
    hits.innerHTML = found.map(([, r]) => `<button type="button" class="pk-item" data-add="${r[0]}" data-tt="item:${r[0]}">${iconHTML(r[8], r[1], "sm", r[2])}
      <span class="sg-text"><span class="sg-name q${r[2]}">${esc(r[1])}</span><span class="sg-sub">${t("Item level {n}", { n: r[3] })}${r[4] > 1 ? ` · ${t("requires {n}", { n: r[4] })}` : ""}</span></span></button>`).join("")
      || `<p class="muted small">${t("No items match.")}</p>`;
  };
  hits.onclick = (e) => {
    const b = e.target.closest("[data-add]");
    if (b && !ids.includes(+b.dataset.add)) go([...ids, +b.dataset.add]);
  };
  app.querySelector("#cmp-add").onsubmit = (e) => { e.preventDefault(); hits.querySelector("[data-add]")?.click(); };
  if (items.length < MAX_COMPARE) q.focus();
}
