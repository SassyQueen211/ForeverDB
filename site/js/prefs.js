// Per-browser conveniences: recently viewed pages, favourites, copy-link. Stored in localStorage;
// every access is wrapped so the site works the same when storage is blocked (private mode etc.).
import { esc, svg, CONFIG, t } from "./lib.js?v=20261203a";
import { compareList, setCompareList, compareHash, MAX_COMPARE } from "./compare.js?v=20261203a";

const KEY_RECENT = "fc.recent", KEY_FAV = "fc.favs", MAX_RECENT = 12;
const read = (k) => { try { return JSON.parse(localStorage.getItem(k) || "[]"); } catch { return []; } };
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* storage unavailable */ } };

export const DETAIL = { item: "Item", npc: "NPC", quest: "Quest", spell: "Spell", map: "Map" };
const ICON = { item: "i-sword", npc: "i-npc", quest: "i-scroll", spell: "i-flame", map: "i-map" };

export const recent = () => read(KEY_RECENT);
export const favourites = () => read(KEY_FAV);
const isFav = (h) => favourites().some((e) => e.h === h);

/** Called by the router after a detail page renders: remembers it and adds the ☆ and copy-link buttons. */
export function decorateDetail(app, kind, hash, share) {
  const h1 = app.querySelector(".page-head h1, .detail-hero h1");
  if (!h1) return;
  const q = (h1.className.match(/\bq(\d)\b/) || [])[1];
  const entry = { h: hash, t: h1.textContent.trim(), k: kind, ...(q ? { q: +q } : {}) };
  write(KEY_RECENT, [entry, ...recent().filter((e) => e.h !== hash)].slice(0, MAX_RECENT));

  const bar = document.createElement("div");
  bar.className = "page-actions";
  bar.innerHTML = `<button class="act fav" aria-pressed="${isFav(hash)}" title="${t("Add to favourites")}">${svg("i-star")}<span>${t("Favourite")}</span></button>
    <button class="act share" title="${t("Copy a link to this page")}">${svg("i-link")}<span>${t("Copy link")}</span></button>`;
  (h1.closest(".page-head") || h1.closest(".detail-hero")).appendChild(bar);
  if (kind === "item") compareButtons(bar, +hash.split("/").pop());
  const fav = bar.querySelector(".fav");
  fav.onclick = () => {
    const on = !isFav(hash);
    write(KEY_FAV, on ? [entry, ...favourites().filter((e) => e.h !== hash)] : favourites().filter((e) => e.h !== hash));
    fav.setAttribute("aria-pressed", on);
  };
  bar.querySelector(".share").onclick = async (e) => {
    const btn = e.currentTarget;
    const url = share || location.href;
    try { await navigator.clipboard.writeText(url); } catch {
      const t = document.createElement("textarea"); t.value = url; document.body.append(t); t.select();
      try { document.execCommand("copy"); } catch { /* ignore */ } t.remove();
    }
    btn.querySelector("span").textContent = t("Copied!");
    setTimeout(() => { btn.querySelector("span").textContent = t("Copy link"); }, 1600);
  };
}

/** Item pages: "Add to compare" toggle plus a link to the comparison once it has items. */
function compareButtons(bar, id) {
  bar.insertAdjacentHTML("afterbegin", `<button class="act cmp-toggle" title="${t("Add this item to the comparison (up to {n})", { n: MAX_COMPARE })}">${svg("i-swords")}<span></span></button>
    <a class="act cmp-view" hidden></a>`);
  const btn = bar.querySelector(".cmp-toggle"), view = bar.querySelector(".cmp-view");
  const draw = () => {
    const list = compareList(), on = list.includes(id);
    btn.setAttribute("aria-pressed", on);
    btn.querySelector("span").textContent = t(on ? "In comparison" : "Add to compare");
    view.hidden = !list.length || (list.length === 1 && on);
    view.href = compareHash(on ? list : [...list, id].slice(-MAX_COMPARE));
    view.textContent = `${t("Compare ({n})", { n: on ? list.length : Math.min(list.length + 1, MAX_COMPARE) })} ›`;
  };
  btn.onclick = () => {
    const list = compareList();
    setCompareList(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
    draw();
  };
  draw();
}

/** Chips for the start page: favourites first, then recently viewed. Empty string when there's nothing. */
export function shortcutsHTML() {
  const chip = (e) => `<a class="chip short" href="${esc(e.h)}" title="${t(DETAIL[e.k] || "")}">${svg(ICON[e.k] || "i-gem")}<span class="${e.q != null ? `q${e.q}` : ""}">${esc(e.t)}</span></a>`;
  const favs = favourites(), rec = recent().filter((e) => !favs.some((f) => f.h === e.h)).slice(0, 8);
  const row = (title, list, clear) => list.length ? `<div class="short-row"><span class="short-label">${title}</span>${list.map(chip).join("")}
    ${clear ? `<button class="chip short-clear" data-clear="${clear}" title="${t("Clear")}">×</button>` : ""}</div>` : "";
  const html = row(t("Favourites"), favs) + row(t("Recently viewed"), rec, "recent");
  return html ? `<div class="shortcuts">${html}</div>` : "";
}
export function wireShortcuts(root, rerender) {
  root.querySelector("[data-clear=recent]")?.addEventListener("click", () => { write(KEY_RECENT, []); rerender(); });
}

/** Static share page URL for Discord/Slack previews when tools/build_share_pages.py has been run. */
export function shareUrl(kind, id, shareMeta) {
  if (!shareMeta?.types?.includes(kind)) return "";
  const base = (CONFIG.siteUrl || location.href.split("#")[0]).replace(/index\.html$/, "").replace(/\/?$/, "/");
  return `${base}s/${kind}/${encodeURIComponent(id)}.html`;
}
