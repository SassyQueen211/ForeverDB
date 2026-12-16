#!/usr/bin/env python3
"""
Build the NPC database: site/data/npcs/index.json + site/data/npcs/<id//1000>.json,
and raw/npc_givers.json (quest givers per zone map, merged into zone pages by import_maps.py).

    python tools/import_npcs.py     # run after import_db2.py, before import_maps.py

Sources:
- QuestieDB Forever release (raw/questiedb/*.zip, GPL-3.0): names, levels, rank, spawn points (zone map
  percentages), quests started/ended, faction. This is WoW: Forever data.
- CMaNGOS classic-db (raw/cmangos/*.sql.gz, GPL-3.0): loot tables and vendor stock (WoW Classic data).
- Forever client tables: AreaTable, UiMap, UiMapAssignment (which zone map a spawn belongs to).
- site/data/items/index.json and quests/index.json: only link things that exist on the site.
"""
import csv
import glob
import gzip
import json
import os
import re
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from questiedb_baked import BakedRelease, lua_list  # noqa: E402
import import_cmangos_quests as cm  # noqa: E402
from import_item_sources import resolve  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
DATA = os.path.join(ROOT, "site", "data")
INTERNAL = re.compile(r"\b(trigger|dummy|invisible|gm can see|\[dnd\]|\[ph\]|test|unused|deprecated|bunny|controller)\b|^\(|^zz", re.I)
MAX_POINTS = 80   # spawn points kept per zone
MAX_LOOT = 60


def rows(name):
    path = os.path.join(RAW, name + ".csv")
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def n(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def text(v):
    return v.decode("utf-8", "replace") if isinstance(v, bytes) else (v or "")


def main():
    zips = sorted(glob.glob(os.path.join(RAW, "questiedb", "*.zip")))
    if not zips:
        sys.exit("ERROR: need raw/questiedb/*.zip (see README)")
    rel = BakedRelease(zips[-1])

    def load(path, default):
        p = os.path.join(DATA, path)
        return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default
    items = {r[0]: r for r in load("items/index.json", [])}
    quests = {r[0]: r for r in load("quests/index.json", [])}
    map_index = {r[0]: r[1] for r in load("maps/index.json", [])}

    fac_of_template = {n(r["ID"]): n(r["Faction"]) for r in rows("FactionTemplate")}

    # ----- area id -> map page key ("z<UiMap>" for zones/cities, "i<MapID>" for instances)
    areas = {n(r["ID"]): r for r in rows("AreaTable")}
    uinames = {n(r["ID"]): r["Name_lang"] for r in rows("UiMap")}
    area_ui = {}
    for r in rows("UiMapAssignment"):
        if n(r["AreaID"]) and n(r["UiMapID"]) in uinames:
            area_ui.setdefault(n(r["AreaID"]), n(r["UiMapID"]))

    def map_key(aid):
        seen = set()
        cur = aid
        while cur and cur not in seen:
            seen.add(cur)
            if cur in area_ui:
                key = f"z{area_ui[cur]}"
                return key, map_index.get(key, uinames[area_ui[cur]])
            a = areas.get(cur)
            if not a:
                break
            if not n(a["ParentAreaID"]):
                key = f"i{n(a['ContinentID'])}"
                if key in map_index:
                    return key, map_index[key]
                return None, a["AreaName_lang"]
            cur = n(a["ParentAreaID"])
        return None, areas.get(aid, {}).get("AreaName_lang", "")

    # ----- Classic loot + vendors
    loot_by_npc, sells = {}, defaultdict(set)
    dumps = sorted(glob.glob(os.path.join(RAW, "cmangos", "*.sql.gz")))
    if dumps:
        print(f"Reading loot and vendors from {os.path.basename(dumps[-1])} ...")
        sql = gzip.open(dumps[-1], "rt", encoding="utf-8", errors="replace").read()
        refs = resolve(cm.table(sql, "reference_loot_template"), {})
        loot = resolve(cm.table(sql, "creature_loot_template"), refs)
        vend_tpl = defaultdict(list)
        for r in cm.table(sql, "npc_vendor_template"):
            vend_tpl[cm.iv(r, "entry")].append(cm.iv(r, "item"))
        for c in cm.table(sql, "creature_template"):
            e = cm.iv(c, "Entry")
            if cm.iv(c, "LootId") in loot:
                loot_by_npc[e] = loot[cm.iv(c, "LootId")]
            for it in vend_tpl.get(cm.iv(c, "VendorTemplateId"), []):
                sells[e].add(it)
        for r in cm.table(sql, "npc_vendor"):
            sells[cm.iv(r, "entry")].add(cm.iv(r, "item"))

    # QuestieDB (Forever) drops and vendors for quest-related items
    qdrops = defaultdict(set)
    for iid in rel.ids("Item"):
        row = rel.row("Item", iid) or {}
        for nid in lua_list(rel.field("Item", iid, 2, row)):
            qdrops[nid].add(iid)
        for nid in lua_list(rel.field("Item", iid, 14, row)):
            sells[nid].add(iid)

    # ----- NPCs
    print(f"Reading QuestieDB {rel.version} NPCs ...")
    index, chunks, givers = [], defaultdict(dict), defaultdict(list)
    quest_npcs = defaultdict(lambda: [[], []])  # quest -> [start npc ids, end npc ids]
    skipped = 0
    for nid in rel.ids("Npc"):
        row = rel.row("Npc", nid)
        if not row:
            continue
        f = lambda i: rel.field("Npc", nid, i, row)  # noqa: E731
        name = text(f(1)).strip()
        spawns_raw = f(7) or {}
        starts = [q for q in lua_list(f(10)) if q in quests]
        ends = [q for q in lua_list(f(11)) if q in quests]
        if not name or INTERNAL.search(name) or (not spawns_raw and not starts and not ends and nid not in loot_by_npc):
            skipped += 1
            continue
        d = {"name": name}
        sub = text(f(14)).strip()
        if sub:
            d["sub"] = sub
        lo, hi = n(f(4)), n(f(5))
        d["level"] = [lo, hi or lo]
        if n(f(6)):
            d["rank"] = n(f(6))  # 1 elite, 2 rare elite, 3 boss, 4 rare
        fac = fac_of_template.get(n(f(12)), 0)
        if fac:
            d["faction"] = fac
        react = text(f(13))
        d["react"] = "both" if react == "AH" else "alliance" if react == "A" else "horde" if react == "H" else "hostile"

        spawns = []
        for aid, pts in (spawns_raw.items() if isinstance(spawns_raw, dict) else []):
            key, zname = map_key(n(aid))
            pts = [[round(p[0], 1), round(p[1], 1)] for p in (pts or []) if isinstance(p, list) and len(p) >= 2 and p[0] >= 0]
            if len(pts) > MAX_POINTS:
                step = len(pts) / MAX_POINTS
                pts = [pts[int(i * step)] for i in range(MAX_POINTS)]
            spawns.append({"key": key, "zone": zname, "pts": pts})
        spawns.sort(key=lambda s: -len(s["pts"]))
        if spawns:
            d["spawns"] = spawns
        zone = spawns[0]["zone"] if spawns else map_key(n(f(9)))[1] if n(f(9)) else ""

        ql = lambda ids: [[q, quests[q][1], quests[q][2]] for q in sorted(set(ids), key=lambda q: quests[q][2])]  # noqa: E731
        for q in starts:
            quest_npcs[q][0].append(nid)
        for q in ends:
            quest_npcs[q][1].append(nid)
        if starts:
            d["starts"] = ql(starts)
        if ends:
            d["ends"] = ql(ends)

        lt = {i: c for i, c in loot_by_npc.get(nid, {}).items() if i in items}
        for i in qdrops.get(nid, ()):
            if i in items:
                lt.setdefault(i, None)
        if lt:
            keep = [(i, c) for i, c in lt.items() if c is None or c >= 0.5 or (items[i][2] >= 3 and c >= 0.1)]
            keep.sort(key=lambda ic: (ic[1] is None, -(ic[1] or 0), -items[ic[0]][2]))
            d["loot"] = [[i, round(c, 2) if c is not None else None] for i, c in keep[:MAX_LOOT]]
            d["lootCount"] = len(keep)
        stock = sorted((i for i in sells.get(nid, ()) if i in items), key=lambda i: (items[i][5], items[i][4], items[i][1]))
        if stock:
            d["sells"] = stock

        chunks[nid // 1000][nid] = d
        index.append([nid, name, lo, hi or lo, d.get("rank", 0), zone, sub, d["react"], int(bool(stock)), len(starts), fac])

        if starts:
            for s in spawns:
                if s["key"] and s["key"].startswith("z") and s["pts"]:
                    x, y = s["pts"][0]
                    givers[s["key"]].append([nid, name, x, y, len(starts), d["react"]])

    out = os.path.join(DATA, "npcs")
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(out, "*.json")):
        os.remove(old)
    for c, entries in chunks.items():
        with open(os.path.join(out, f"{c}.json"), "w", encoding="utf-8") as fh:
            json.dump(entries, fh, ensure_ascii=False, separators=(",", ":"))
    index.sort(key=lambda r: r[1])
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(out, "quests.json"), "w", encoding="utf-8") as fh:  # quest id -> [[starters], [enders]]
        json.dump(quest_npcs, fh, separators=(",", ":"))
    with open(os.path.join(RAW, "npc_givers.json"), "w", encoding="utf-8") as fh:
        json.dump(givers, fh, ensure_ascii=False, separators=(",", ":"))

    meta_path = os.path.join(DATA, "meta.json")
    if os.path.exists(meta_path):
        meta = json.load(open(meta_path, encoding="utf-8"))
        meta.setdefault("counts", {})["npcs"] = len(index)
        json.dump(meta, open(meta_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"NPCs: {len(index):,} written ({skipped:,} internal/empty skipped), "
          f"{sum(1 for c in chunks.values() for d in c.values() if 'loot' in d):,} with loot, "
          f"{sum(1 for r in index if r[8]):,} vendors, {sum(len(g) for g in givers.values()):,} quest-giver markers")


if __name__ == "__main__":
    main()
    import datastamp  # tells the website its cached data files are out of date
    datastamp.touch()
