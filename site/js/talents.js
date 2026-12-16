// Talent calculator (classic-style trees: 5 points per tier, prerequisites, shareable build strings).
import {
  CONFIG, esc, getJSON, iconHTML, showTooltip, positionTooltip, hideTooltip, pageHeader, classColor, classIcon, t as T, tn as Tn,
} from "./lib.js?v=20261203a";
// (talent objects are called "t" throughout this file, so the translator is imported as T)

const CELL = 44, GAP = 18, COLS = 4;

export async function talentPicker(app) {
  const classes = await getJSON("talents/index.json").catch(() => []);
  if (!classes.length) {
    app.innerHTML = `${pageHeader(T("Talent Calculator"), "", "i-tree")}<p class="empty">${T("No talent data has been imported yet.")}</p>`;
    return;
  }
  app.innerHTML = `${pageHeader(T("Talent Calculator"), T("Choose a class to plan a build. Builds are saved in the link, so you can bookmark or share them."), "i-tree")}
    <div class="class-grid">${classes.map((c) => `<a class="class-tile" href="#/talents/${esc(c.file)}" style="--cls:${classColor(c.file)}">
      ${iconHTML(classIcon(c.file), c.name)}<span>${esc(c.name)}</span></a>`).join("")}</div>`;
}

export async function talentCalc(app, file, build) {
  let data, classes;
  try {
    [data, classes] = await Promise.all([getJSON(`talents/${file}.json`), getJSON("talents/index.json")]);
  } catch {
    app.innerHTML = `${pageHeader(T("Talent Calculator"), "", "i-tree")}<p class="empty">${T("Unknown class “{c}”.", { c: esc(file) })} <a href="#/talents">${T("Pick a class")}</a>.</p>`;
    return;
  }
  const tabs = data.tabs;
  const byId = new Map();
  tabs.forEach((tab, ti) => tab.talents.forEach((t) => byId.set(t.id, { ...t, tab: ti })));
  const ranks = new Map();
  let removeMode = false;

  // ---------------- build string ----------------
  const encode = () => tabs.map((tab) => tab.talents.map((t) => ranks.get(t.id) || 0).join("").replace(/0+$/, ""))
    .join("-").replace(/-+$/, "");
  const decode = (s) => {
    (s || "").split("-").forEach((part, ti) => {
      const tab = tabs[ti];
      if (!tab) return;
      [...part].forEach((ch, i) => {
        const t = tab.talents[i];
        const r = Math.min(+ch || 0, t ? t.spells.length : 0);
        if (t && r) ranks.set(t.id, r);
      });
    });
  };

  // ---------------- rules ----------------
  const rank = (t) => ranks.get(t.id) || 0;
  const tabPoints = (ti) => tabs[ti].talents.reduce((n, t) => n + rank(t), 0);
  const total = () => tabs.reduce((n, _, ti) => n + tabPoints(ti), 0);
  const pointsBelow = (ti, row) => tabs[ti].talents.reduce((n, t) => n + (t.row < row ? rank(t) : 0), 0);
  const tierNeed = (row) => row * CONFIG.pointsPerTier;
  const prereqOk = (t) => !t.prereq || (ranks.get(t.prereq[0]) || 0) >= t.prereq[1];
  const tierOk = (t, ti) => pointsBelow(ti, t.row) >= tierNeed(t.row);

  const canAdd = (t, ti) => total() < CONFIG.talentPoints && rank(t) < t.spells.length && tierOk(t, ti) && prereqOk(t);
  const canRemove = (t, ti) => {
    if (!rank(t)) return false;
    ranks.set(t.id, rank(t) - 1);
    const ok = tabs[ti].talents.every((u) => !rank(u) || (tierOk(u, ti) && prereqOk(u)));
    ranks.set(t.id, rank(t) + 1);
    return ok;
  };

  decode(build);

  // ---------------- render ----------------
  const treeHTML = (tab, ti) => {
    const rows = Math.max(7, ...tab.talents.map((t) => t.row + 1));
    const w = COLS * CELL + (COLS - 1) * GAP, h = rows * CELL + (rows - 1) * GAP;
    const pos = (t) => ({ x: t.col * (CELL + GAP), y: t.row * (CELL + GAP) });
    const arrows = tab.talents.filter((t) => t.prereq && byId.has(t.prereq[0])).map((t) => {
      const p = pos(byId.get(t.prereq[0])), c = pos(t);
      const x1 = p.x + CELL / 2, y1 = p.y + CELL / 2, x2 = c.x + CELL / 2, y2 = c.y + CELL / 2;
      // straight down, or right/left then down
      const d = y1 === y2
        ? `M${x1 + (x2 > x1 ? CELL / 2 : -CELL / 2)},${y1} H${x2 + (x2 > x1 ? -CELL / 2 - 4 : CELL / 2 + 4)}`
        : (x1 === x2 ? `M${x1},${y1 + CELL / 2} V${y2 - CELL / 2 - 4}`
          : `M${x1 + (x2 > x1 ? CELL / 2 : -CELL / 2)},${y1} H${x2} V${y2 - CELL / 2 - 4}`);
      return `<path data-arrow="${t.id}" d="${d}" marker-end="url(#ah-${ti})"/>`;
    }).join("");
    return `<section class="tree" data-tab="${ti}">
      <header class="tree-head"><h2>${esc(tab.name)}</h2><span class="tree-pts" data-pts="${ti}">0</span></header>
      <div class="tree-grid" style="width:${w}px;height:${h}px">
        <svg class="tree-arrows" width="${w}" height="${h}" aria-hidden="true">
          <defs><marker id="ah-${ti}" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
            <path d="M0,0 L10,5 L0,10 z"/></marker></defs>${arrows}</svg>
        ${tab.talents.map((t) => {
          const p = pos(t);
          return `<button class="talent" data-id="${t.id}" style="left:${p.x}px;top:${p.y}px" aria-label="${esc(t.name)}">
            ${iconHTML(t.icon, t.name)}<span class="rank" data-rank="${t.id}"></span></button>`;
        }).join("")}
      </div></section>`;
  };

  app.innerHTML = `<div class="tc" style="--cls:${classColor(file)}">
    <div class="tc-head">
      <header class="page-head"><div class="page-head-icon">${iconHTML(classIcon(file), data.class)}</div>
        <div><h1><span>${esc(data.class)}</span> <span class="gold-text">${T("Talents")}</span></h1>
        <p class="page-sub">${tabs.map((t) => esc(t.name)).join(" · ")}</p></div>
      <div class="class-switch">${classes.map((c) =>
        `<a href="#/talents/${esc(c.file)}" class="chip ${c.file === file ? "active" : ""}" style="--cc:${classColor(c.file)}">${iconHTML(classIcon(c.file), c.name)}${esc(c.name)}</a>`).join("")}</div></header>
    </div>
    <div class="tc-bar">
      <div class="tc-stats">
        <div><span class="label">${T("Points spent")}</span><strong id="tc-spent">0</strong></div>
        <div><span class="label">${T("Remaining")}</span><strong id="tc-left">${CONFIG.talentPoints}</strong></div>
        <div><span class="label">${T("Required level")}</span><strong id="tc-level">–</strong></div>
        <div><span class="label">${T("Spec")}</span><strong id="tc-split">0/0/0</strong></div>
      </div>
      <div class="tc-actions">
        <button class="btn" id="tc-remove" aria-pressed="false" title="${T("For touch screens: tap talents to remove points")}">${T("Remove mode")}</button>
        <button class="btn" id="tc-reset">${T("Reset")}</button>
        <a class="btn" id="tc-gear" href="#/planner/${file}">${T("Plan gear")}</a>
        <button class="btn primary" id="tc-copy">${T("Copy link")}</button>
      </div>
    </div>
    <p class="muted small tc-help">Click a talent to add a point. Right-click or Shift-click to remove one.</p>
    <div class="tc-trees">${tabs.map(treeHTML).join("")}</div></div>`;

  const update = () => {
    const spent = total();
    document.getElementById("tc-spent").textContent = spent;
    document.getElementById("tc-left").textContent = CONFIG.talentPoints - spent;
    document.getElementById("tc-level").textContent = spent ? CONFIG.firstTalentLevel + spent - 1 : "–";
    document.getElementById("tc-split").textContent = tabs.map((_, ti) => tabPoints(ti)).join("/");
    tabs.forEach((tab, ti) => {
      app.querySelector(`[data-pts="${ti}"]`).textContent = tabPoints(ti);
      tab.talents.forEach((t) => {
        const el = app.querySelector(`.talent[data-id="${t.id}"]`);
        const r = rank(t), max = t.spells.length;
        const avail = tierOk(t, ti) && prereqOk(t) && (spent < CONFIG.talentPoints || r > 0);
        el.classList.toggle("maxed", r === max);
        el.classList.toggle("partial", r > 0 && r < max);
        el.classList.toggle("available", avail && r < max);
        el.classList.toggle("locked", !avail && r === 0);
        app.querySelector(`[data-rank="${t.id}"]`).textContent = `${r}/${max}`;
        const arrow = app.querySelector(`[data-arrow="${t.id}"]`);
        if (arrow) arrow.classList.toggle("met", prereqOk(t) && tierOk(t, ti));
      });
    });
    const s = encode();
    history.replaceState(null, "", `#/talents/${file}${s ? "/" + s : ""}`);
    const gearLink = app.querySelector("#tc-gear");
    if (gearLink) gearLink.href = `#/planner/${file}${s ? `?t=${s}` : ""}`;
  };

  const tipHTML = (t, ti) => {
    const r = rank(t), max = t.spells.length;
    const L = [`<div class="tt-name">${esc(t.name)}</div><div>${T("Rank {r}/{max}", { r, max })}</div>`];
    if (!tierOk(t, ti)) L.push(`<div class="tt-red">${T("Requires {n} points in {tree} Talents", { n: tierNeed(t.row), tree: esc(tabs[ti].name) })}</div>`);
    if (!prereqOk(t)) {
      const p = byId.get(t.prereq[0]);
      L.push(`<div class="tt-red">${Tn(t.prereq[1], "Requires {n} point in {name}", "Requires {n} points in {name}", { name: esc(p?.name || "?") })}</div>`);
    }
    if (r > 0) L.push(`<div class="tt-gold">${esc(t.desc[r - 1])}</div>`);
    if (r < max) L.push(`${r ? `<div class="tt-next">${T("Next rank:")}</div>` : ""}<div class="tt-gold">${esc(t.desc[r])}</div>`);
    if (canAdd(t, ti)) L.push(`<div class="tt-green">${T("Click to learn")}</div>`);
    if (canRemove(t, ti)) L.push(`<div class="tt-muted">${T("Right-click to unlearn")}</div>`);
    return `<div class="tt-body">${L.join("")}</div>`;
  };

  const act = (el, remove, e) => {
    const t = byId.get(+el.dataset.id);
    const ti = t.tab;
    const orig = tabs[ti].talents.find((x) => x.id === t.id);
    if (remove ? canRemove(orig, ti) : canAdd(orig, ti)) {
      ranks.set(orig.id, rank(orig) + (remove ? -1 : 1));
      update();
      el.classList.remove("pop");
      void el.offsetWidth; // restart the animation
      el.classList.add("pop");
    }
    if (e && !matchMedia("(hover: none)").matches) showTooltip(tipHTML(orig, ti), e.clientX, e.clientY);
  };

  const trees = app.querySelector(".tc-trees");
  trees.addEventListener("click", (e) => {
    const el = e.target.closest(".talent");
    if (el) act(el, e.shiftKey || removeMode, e);
  });
  trees.addEventListener("contextmenu", (e) => {
    const el = e.target.closest(".talent");
    if (el) { e.preventDefault(); act(el, true, e); }
  });
  trees.addEventListener("mouseover", (e) => {
    const el = e.target.closest(".talent");
    if (!el) return;
    const t = byId.get(+el.dataset.id);
    showTooltip(tipHTML(tabs[t.tab].talents.find((x) => x.id === t.id), t.tab), e.clientX, e.clientY);
  });
  trees.addEventListener("mousemove", (e) => e.target.closest(".talent") && positionTooltip(e.clientX, e.clientY));
  trees.addEventListener("mouseout", (e) => {
    const el = e.target.closest(".talent");
    if (el && !el.contains(e.relatedTarget)) hideTooltip();
  });
  // keyboard: Enter adds, Delete/Backspace removes
  trees.addEventListener("keydown", (e) => {
    const el = e.target.closest(".talent");
    if (el && (e.key === "Delete" || e.key === "Backspace")) { e.preventDefault(); act(el, true); }
  });

  document.getElementById("tc-reset").onclick = () => { ranks.clear(); update(); };
  const rm = document.getElementById("tc-remove");
  rm.onclick = () => { removeMode = !removeMode; rm.setAttribute("aria-pressed", removeMode); rm.classList.toggle("active", removeMode); };
  const copy = document.getElementById("tc-copy");
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(location.href);
      copy.textContent = T("Copied!");
    } catch {
      prompt(T("Copy this link:"), location.href);
    }
    setTimeout(() => (copy.textContent = T("Copy link")), 1500);
  };
  update();
}
