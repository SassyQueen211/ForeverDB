#!/usr/bin/env python3
"""
Build raw/quests.csv from QuestieDB's WoW: Forever release (GPL-3.0), the format import_db2.py reads.

    python tools/import_questiedb_quests.py        # then run import_db2.py

Sources:
- raw/questiedb/*.zip: a QuestieDB "Forever" release asset, e.g. QuestieDB-1.1.6-Forever.zip
  from https://github.com/Questie/QuestieDB/releases. It decides which quests exist and gives names,
  levels, quest givers, objectives, chains, zones, reputation and observed quest XP.
- raw/cmangos/*.sql.gz (optional): the CMaNGOS Classic database. QuestieDB has no story text or
  item rewards, so for quests that also existed in Classic (same ID and name) those come from here.
- raw/AreaTable.csv, QuestSort.csv, Faction.csv: zone and faction names from the Forever client.
"""
import csv
import glob
import gzip
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from questiedb_baked import BakedRelease, lua_list  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")

# race bitmasks; Forever adds Skyborne as bit 32 (Alliance) and bit 33 (Horde)
ALLIANCE = 1 | 4 | 8 | 64 | (1 << 32)
HORDE = 2 | 16 | 32 | 128 | (1 << 33)


def load_names(name, id_col="ID", name_col="Name_lang"):
    path = os.path.join(RAW, name + ".csv")
    if not os.path.exists(path):
        print(f"  (no {name}.csv; names from it will be missing)")
        return {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        return {int(r[id_col]): r[name_col] for r in csv.DictReader(f)}


def load_xp(rel):
    """{questId: xp}; observed Forever traces override the Classic baseline."""
    xp = {}
    for suffix in ("xpDB-classic.lua", "xpDB-traces.lua"):
        text = rel.text_file(suffix) or ""
        for qid, _lvl, amount in re.findall(r"\[(\d+)\]\s*=\s*\{\s*(-?\d+)\s*,\s*(\d+)\s*\}", text):
            xp[int(qid)] = int(amount)
    return xp


def load_classic():
    """Optional CMaNGOS Classic data: {questId: row} plus item-count lookup."""
    dumps = sorted(glob.glob(os.path.join(RAW, "cmangos", "*.sql.gz")))
    if not dumps:
        print("  (no CMaNGOS dump in raw/cmangos: quests will have no story text or item rewards)")
        return {}
    import import_cmangos_quests as cm
    print(f"Reading Classic text and rewards from {os.path.basename(dumps[-1])} ...")
    sql = gzip.open(dumps[-1], "rt", encoding="utf-8", errors="replace").read()
    return {cm.iv(q, "entry"): q for q in cm.table(sql, "quest_template")}


def main():
    zips = sorted(glob.glob(os.path.join(RAW, "questiedb", "*.zip")))
    if not zips:
        sys.exit("ERROR: put a QuestieDB Forever release .zip in raw/questiedb/")
    rel = BakedRelease(zips[-1])
    if rel.flavor != "Forever":
        sys.exit(f"ERROR: {os.path.basename(zips[-1])} is the {rel.flavor or 'unknown'} flavor, not Forever")
    print(f"QuestieDB {rel.version} ({rel.flavor}) from {os.path.basename(zips[-1])}")

    areas, sorts, factions = load_names("AreaTable", name_col="AreaName_lang"), load_names("QuestSort", name_col="SortName_lang"), load_names("Faction")
    xp = load_xp(rel)
    classic = load_classic()
    if classic:
        import import_cmangos_quests as cm

    name_cache = {}

    def name_of(entity, eid):
        key = (entity, eid)
        if key not in name_cache:
            name_cache[key] = rel.field(entity, eid, 1) or ""
        return name_cache[key]

    def givers(v, with_items=True):
        v = lua_list(v) if v else []
        npcs = lua_list(v[0]) if len(v) > 0 and v[0] else []
        objs = lua_list(v[1]) if len(v) > 1 and v[1] else []
        items = lua_list(v[2]) if with_items and len(v) > 2 and v[2] else []
        names = [name_of("Npc", i) for i in npcs] + [name_of("Object", i) for i in objs]
        names = [n for n in dict.fromkeys(names) if n]
        if not names and items:
            names = [f"Item: {name_of('Item', items[0]) or items[0]}"]
        return ", ".join(names[:3])

    out, skipped = [], 0
    ids = rel.ids("Quest")
    print(f"Converting {len(ids):,} quests ...")
    for qid in ids:
        row = rel.row("Quest", qid) or {}
        f = lambda idx: rel.field("Quest", qid, idx, row)  # noqa: E731
        name = (f(1) or "").strip()
        if not name or re.search(r"<[^>]*>|\[(dep|deprecated|unused|ph|nyi)\]|\b(unused|deprecated|test|nyi|dnd|dnt)\b", name, re.I):
            skipped += 1
            continue

        zs = f(17) or 0
        zone = areas.get(zs, "") if zs > 0 else sorts.get(-zs, "") if zs < 0 else ""
        races = f(6) or 0
        side = "Both"
        if races and races & ALLIANCE and not races & HORDE:
            side = "Alliance"
        elif races and races & HORDE and not races & ALLIANCE:
            side = "Horde"

        # objectives: positional groups 1 creature, 2 object, 3 item, 4 reputation, 5 kill credit, 6 spell
        obj = lua_list(f(10)) if f(10) is not None else []
        if isinstance(f(10), dict):
            obj = [f(10).get(i) for i in range(1, 7)]
        group = lambda i: lua_list(obj[i]) if len(obj) > i and obj[i] else []  # noqa: E731

        c = classic.get(qid) if classic else None
        if c and (c.get("Title") or "").strip().lower() != name.lower():
            c = None  # same ID but a different quest in Forever: don't borrow its text

        def classic_count(prefix_id, prefix_count, n, target):
            if not c:
                return 1
            for i in range(1, n + 1):
                if cm.iv(c, f"{prefix_id}{i}") in (target, -target):
                    return max(1, cm.iv(c, f"{prefix_count}{i}"))
            return 1

        kills = []
        for entry in group(0):
            e = lua_list(entry)
            cid, text = e[0], (e[1] if len(e) > 1 else None)
            label = text or name_of("Npc", cid)
            if label:
                kills.append((label, classic_count("ReqCreatureOrGOId", "ReqCreatureOrGOCount", 4, cid)))
        for entry in group(1):
            e = lua_list(entry)
            oid, text = e[0], (e[1] if len(e) > 1 else None)
            label = text or name_of("Object", oid)
            if label:
                kills.append((label, classic_count("ReqCreatureOrGOId", "ReqCreatureOrGOCount", 4, oid)))
        for entry in group(4):
            e = lua_list(entry)
            label = (e[2] if len(e) > 2 and e[2] else None) or (name_of("Npc", e[1]) if len(e) > 1 and e[1] else "")
            if label:
                kills.append((label, 1))
        for entry in group(5):
            e = lua_list(entry)
            label = (e[1] if len(e) > 1 and e[1] else None)
            if label:
                kills.append((label, 1))
        rep_obj = group(3)
        required_items = []
        for entry in group(2):
            e = lua_list(entry)
            required_items.append(f"{e[0]}:{classic_count('ReqItemId', 'ReqItemCount', 4, e[0])}")

        objectives_text = " ".join(t for t in lua_list(f(8)) if isinstance(t, str)).strip()
        reps = [f"{factions.get(fac, f'Faction {fac}').replace(';', ',').replace(':', ' ')}:{val}"
                for fac, val in (lua_list(p) for p in lua_list(f(26)))]
        if rep_obj and len(rep_obj) >= 2:
            kills.append((f"Reach {rep_obj[1]:,} reputation with {factions.get(rep_obj[0], 'a faction')}", 1))

        pre = lua_list(f(13)) or lua_list(f(12))
        d = {
            "ID": qid, "Name": name, "Level": max(f(5) or 0, 0), "MinLevel": f(4) or 0, "Side": side, "Zone": zone,
            "Category": cm.TYPES.get(cm.iv(c, "Type"), "") if c else "", "Classes": f(7) or 0,
            "Description": "", "Objectives": objectives_text.replace("\n", "\\n"), "Completion": "",
            "RewardXP": xp.get(qid, 0), "RewardMoney": 0, "RewardItems": "", "ChoiceItems": "",
            "RequiredItems": ";".join(required_items),
            "Kills": ";".join(f"{n.replace(';', ',').replace(':', ' ')}:{k}" for n, k in kills),
            "Reputation": ";".join(reps),
            "PrevQuest": abs(pre[0]) if pre else 0, "NextQuest": f(22) or 0,
            "StartNPC": givers(f(2)), "EndNPC": givers(f(3), with_items=False),
            "Source": "questiedb+classic" if c else "questiedb",
        }
        if c:
            money = cm.iv(c, "RewOrReqMoney")
            items = lambda pid, pcount, n: ";".join(  # noqa: E731
                f"{cm.iv(c, f'{pid}{i}')}:{max(1, cm.iv(c, f'{pcount}{i}'))}" for i in range(1, n + 1) if cm.iv(c, f"{pid}{i}") > 0)
            d.update({
                "Description": cm.clean_text(c.get("Details")).replace("\n", "\\n"),
                "Completion": cm.clean_text(c.get("OfferRewardText")).replace("\n", "\\n"),
                "RewardMoney": money if money > 0 else 0,
                "RewardItems": items("RewItemId", "RewItemCount", 4),
                "ChoiceItems": items("RewChoiceItemId", "RewChoiceItemCount", 6),
            })
        out.append(d)

    path = os.path.join(RAW, "quests.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    with_text = sum(1 for d in out if d["Source"] == "questiedb+classic")
    import json
    with open(os.path.join(RAW, "quests_meta.json"), "w", encoding="utf-8") as fh:
        json.dump({"source": "questiedb", "version": rel.version, "withClassicText": with_text,
                   "foreverOnly": len(out) - with_text}, fh)
    print(f"Wrote {len(out):,} quests to {path} (skipped {skipped:,} internal); "
          f"{with_text:,} with Classic story text/rewards, {len(out) - with_text:,} Forever-only data, "
          f"{sum(1 for d in out if d['RewardXP']):,} with XP")


if __name__ == "__main__":
    main()
