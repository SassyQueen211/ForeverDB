#!/usr/bin/env python3
"""
Work out where items come from and write raw/item_sources.json, which import_db2.py merges into item pages.

    python tools/import_item_sources.py        # then run import_db2.py

Sources:
- raw/questiedb/*.zip (QuestieDB Forever release, GPL-3.0): quest rewards, plus drops, vendors and
  containers for quest-related items. This is WoW: Forever data.
- raw/cmangos/*.sql.gz (CMaNGOS Classic DB, GPL-3.0): full loot tables with drop chances (creatures,
  shared "reference" loot, chests, containers, skinning, pickpocketing) and vendor lists.
  This is WoW Classic data, so Forever may differ.
- raw/AreaTable.csv: zone names.
Crafting ("created by") is worked out by import_db2.py straight from the Forever client data.
"""
import csv
import glob
import gzip
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from questiedb_baked import BakedRelease, lua_list  # noqa: E402
import import_cmangos_quests as cm  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
KEEP = 12  # entries stored per list (the total count is stored too)


def fnum(v):
    try:
        return float(v or 0)
    except ValueError:
        return 0.0


def group_chances(rows):
    """Effective chance (0-100) per row of one loot template entry, CMaNGOS rules:
    negative chance = quest-only drop; in a group (groupid > 0) exactly one item drops and items
    with chance 0 share whatever the explicit chances leave over."""
    out = []
    groups = defaultdict(list)
    for r in rows:
        if cm.iv(r, "mincountOrRef") < 0:  # references are never part of a group (CMaNGOS LootTemplate)
            out.append((r, abs(fnum(r.get("ChanceOrQuestChance")))))
        else:
            groups[cm.iv(r, "groupid")].append(r)
    for gid, rs in groups.items():
        if gid == 0:
            out += [(r, abs(fnum(r.get("ChanceOrQuestChance")))) for r in rs]
            continue
        explicit = sum(abs(fnum(r.get("ChanceOrQuestChance"))) for r in rs)
        zero = [r for r in rs if fnum(r.get("ChanceOrQuestChance")) == 0]
        share = max(0.0, 100 - explicit) / len(zero) if zero else 0
        out += [(r, abs(fnum(r.get("ChanceOrQuestChance"))) or share) for r in rs]
    return out


def resolve(template_rows, refs):
    """{lootId: {itemId: chance}} including one level of shared reference tables."""
    by_entry = defaultdict(list)
    for r in template_rows:
        by_entry[cm.iv(r, "entry")].append(r)
    result = {}
    for entry, rows in by_entry.items():
        items = {}
        for r, chance in group_chances(rows):
            ref = cm.iv(r, "mincountOrRef")
            if ref < 0:  # roll `maxcount` times on reference table -ref
                rolls = max(1, cm.iv(r, "maxcount"))
                for item, c in refs.get(-ref, {}).items():
                    items[item] = max(items.get(item, 0), min(100.0, chance / 100 * c * rolls))
            else:
                item = cm.iv(r, "item")
                items[item] = max(items.get(item, 0), chance)
        result[entry] = items
    return result


def main():
    zips = sorted(glob.glob(os.path.join(RAW, "questiedb", "*.zip")))
    dumps = sorted(glob.glob(os.path.join(RAW, "cmangos", "*.sql.gz")))
    if not zips and not dumps:
        sys.exit("ERROR: need raw/questiedb/*.zip and/or raw/cmangos/*.sql.gz")
    areas = {}
    if os.path.exists(os.path.join(RAW, "AreaTable.csv")):
        with open(os.path.join(RAW, "AreaTable.csv"), newline="", encoding="utf-8-sig") as f:
            areas = {int(r["ID"]): r["AreaName_lang"] for r in csv.DictReader(f)}

    rel = BakedRelease(zips[-1]) if zips else None
    npc_cache = {}

    def npc(nid, fallback=""):
        """(name, zone) preferring QuestieDB's Forever NPC data."""
        if nid not in npc_cache:
            name, zone = fallback, ""
            if rel:
                row = rel.row("Npc", nid)
                if row:
                    name = row.get(1) or fallback
                    zone = areas.get(row.get(9) or 0, "")
            npc_cache[nid] = (name, zone)
        return npc_cache[nid]

    src = defaultdict(lambda: defaultdict(dict))  # item -> kind -> key -> value

    # ---------------------------------------------------------- Classic loot
    if dumps:
        print(f"Reading Classic loot from {os.path.basename(dumps[-1])} ...")
        sql = gzip.open(dumps[-1], "rt", encoding="utf-8", errors="replace").read()
        refs = resolve(cm.table(sql, "reference_loot_template"), {})
        creatures = cm.table(sql, "creature_template")
        cname = {cm.iv(c, "Entry"): c.get("Name") or "" for c in creatures}
        loot_of = defaultdict(list)
        for c in creatures:
            for kind, col in (("drop", "LootId"), ("skin", "SkinningLootId"), ("pick", "PickpocketLootId")):
                lid = cm.iv(c, col)
                if lid:
                    loot_of[(kind, lid)].append(cm.iv(c, "Entry"))

        for kind, table in (("drop", "creature_loot_template"), ("skin", "skinning_loot_template"),
                            ("pick", "pickpocketing_loot_template")):
            for lid, items in resolve(cm.table(sql, table), refs).items():
                for cid in loot_of.get((kind, lid), []):
                    for item, chance in items.items():
                        src[item][kind][cid] = max(src[item][kind].get(cid, 0), chance)

        # chests / fishing etc: gameobject data1 is the loot id for chest (3) and fishing hole (25) types
        objs = cm.table(sql, "gameobject_template")
        oname = {cm.iv(o, "entry"): o.get("name") or "" for o in objs}
        go_loot = defaultdict(list)
        for o in objs:
            if cm.iv(o, "type") in (3, 25) and cm.iv(o, "data1"):
                go_loot[cm.iv(o, "data1")].append(cm.iv(o, "entry"))
        for lid, items in resolve(cm.table(sql, "gameobject_loot_template"), refs).items():
            for oid in go_loot.get(lid, []):
                for item, chance in items.items():
                    src[item]["object"][oid] = max(src[item]["object"].get(oid, 0), chance)

        for container, items in resolve(cm.table(sql, "item_loot_template"), refs).items():
            for item, chance in items.items():
                src[item]["container"][container] = chance

        vend_tpl = defaultdict(list)
        for r in cm.table(sql, "npc_vendor_template"):
            vend_tpl[cm.iv(r, "entry")].append(cm.iv(r, "item"))
        for c in creatures:
            for item in vend_tpl.get(cm.iv(c, "VendorTemplateId"), []):
                src[item]["vendor"][cm.iv(c, "Entry")] = 1
        for r in cm.table(sql, "npc_vendor"):
            src[cm.iv(r, "item")]["vendor"][cm.iv(r, "entry")] = 1
    else:
        cname, oname = {}, {}

    # ------------------------------------------------------- QuestieDB (Forever)
    if rel:
        print(f"Reading QuestieDB {rel.version} item sources ...")
        for iid in rel.ids("Item"):
            row = rel.row("Item", iid) or {}
            f = lambda i: rel.field("Item", iid, i, row)  # noqa: E731
            for n in lua_list(f(2)):
                src[iid]["drop"].setdefault(n, None)
            for o in lua_list(f(3)):
                src[iid]["object"].setdefault(o, None)
            for c in lua_list(f(4)):
                src[iid]["container"].setdefault(c, None)
            for v in lua_list(f(14)):
                src[iid]["vendor"][v] = 1
            for q in lua_list(f(6)):
                src[iid]["quest"][q] = 1
        for oid in {o for s in src.values() for o in s["object"]}:
            if oid not in oname:
                oname[oid] = rel.field("Object", oid, 1) or ""

    # ------------------------------------------------------------------ write
    def ranked(d):
        # known chances first (highest), then QuestieDB-only entries without a chance
        return sorted(d.items(), key=lambda kv: (kv[1] is None, -(kv[1] or 0)))

    out = {}
    for item, kinds in src.items():
        e = {}
        if kinds["drop"]:
            lst = ranked(kinds["drop"])
            e["drops"] = [[nid, *npc(nid, cname.get(nid, "")), round(c, 2) if c is not None else None]
                          for nid, c in lst[:KEEP] if npc(nid, cname.get(nid, ""))[0]]
            e["dropCount"] = len(lst)
        if kinds["object"]:
            # many chests share a name (one object per spawn variant): merge by name, keep the best chance
            by_name = {}
            for o, c in kinds["object"].items():
                n = oname.get(o)
                if n and (n not in by_name or (c or 0) > (by_name[n] or 0)):
                    by_name[n] = c
            lst = ranked(by_name)
            e["objects"] = [[n, round(c, 2) if c is not None else None] for n, c in lst[:KEEP]]
            e["objectCount"] = len(lst)
        if kinds["container"]:
            e["containers"] = [[c, round(ch, 2) if ch is not None else None] for c, ch in ranked(kinds["container"])[:KEEP]]
        if kinds["vendor"]:
            seen, vs = set(), []
            for v in kinds["vendor"]:
                name, zone = npc(v, cname.get(v, ""))
                if name and (name, zone) not in seen:
                    seen.add((name, zone))
                    vs.append([v, name, zone])
            e["vendors"] = vs[:KEEP]
            e["vendorCount"] = len(vs)
        if kinds["skin"]:
            e["skinning"] = len(kinds["skin"])
        if kinds["pick"]:
            e["pickpocket"] = len(kinds["pick"])
        if kinds["quest"]:
            e["quests"] = sorted(kinds["quest"])
        if e:
            out[item] = e

    path = os.path.join(RAW, "item_sources.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote sources for {len(out):,} items to {path}")


if __name__ == "__main__":
    main()
