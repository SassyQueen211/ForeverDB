#!/usr/bin/env python3
"""
"What's new in Forever": compare WoW: Forever with WoW Classic Era.

    bash tools/fetch_classic_baseline.sh      # once, downloads raw/classic/*.csv
    python tools/diff_classic.py              # run after the other importers

Writes site/data/whatsnew/summary.json (new items, quests, zones, dungeons, talents, class abilities)
and site/data/whatsnew/items/<id//1000>.json (per-item stat changes, shown on item pages).

Classic item stats come from CMaNGOS classic-db (1.12, GPL-3.0), because the Classic Era client receives
many items by hotfix and its tables are incomplete. Only primary stats, armor, resistances, weapon damage,
speed, item level, required level and quality are compared, as 1.12 stores bonuses like attack power differently.
"""
import csv
import glob
import gzip
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_db2 import num, g, INTERNAL_NAME  # noqa: E402
import import_cmangos_quests as cm  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
CLASSIC = os.path.join(RAW, "classic")
DATA = os.path.join(ROOT, "site", "data")
OUT = os.path.join(DATA, "whatsnew")


def rows(folder, name):
    path = os.path.join(folder, name + ".csv")
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{k.lower(): v for k, v in r.items()} for r in csv.DictReader(f)]


def details(kind):
    out = {}
    for f in glob.glob(os.path.join(DATA, kind, "*.json")):
        if os.path.basename(f) != "index.json":
            out.update({int(k): v for k, v in json.load(open(f, encoding="utf-8")).items()})
    return out


def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, separators=(",", ":"))


def classic_items():
    """Classic 1.12 item stats from CMaNGOS item_template (the Classic Era client gets many items by hotfix,
    so its tables are incomplete). Only stats both games store the same way are compared."""
    dumps = sorted(glob.glob(os.path.join(RAW, "cmangos", "*.sql.gz")))
    if not dumps:
        sys.exit("ERROR: need raw/cmangos/*.sql.gz for the Classic item baseline")
    sql = gzip.open(dumps[-1], "rt", encoding="utf-8", errors="replace").read()
    out = {}
    for r in cm.table(sql, "item_template"):
        iid = cm.iv(r, "entry")
        stats = [[cm.iv(r, f"stat_type{i}"), cm.iv(r, f"stat_value{i}")] for i in range(1, 11) if cm.iv(r, f"stat_value{i}")]
        res = [cm.iv(r, f"{k}_res") for k in ("holy", "fire", "nature", "frost", "shadow", "arcane")]
        d = {"name": r.get("name") or "", "quality": cm.iv(r, "Quality"), "ilvl": cm.iv(r, "ItemLevel"), "req": cm.iv(r, "RequiredLevel"),
             "stats": stats, "armor": cm.iv(r, "armor"), "resist": res if any(res) else None}
        lo, hi = float(r.get("dmg_min1") or 0), float(r.get("dmg_max1") or 0)
        if hi:
            d["dmg"] = [int(lo), int(hi)]
            d["speed"] = cm.iv(r, "delay")
        out[iid] = d
    return out, set(out)


def item_changes(old, new):
    ch = []
    for k, label in (("quality", "Quality"), ("ilvl", "Item level"), ("req", "Required level"), ("armor", "Armor"), ("speed", "Speed")):
        a, b = old.get(k) or 0, new.get(k) or 0
        if a != b:
            ch.append([label, a, b])
    prim = lambda lst: {st: v for st, v in (lst or []) if st <= 7}  # noqa: E731  (mana, health, agi, str, int, spi, sta)
    so, sn = prim(old.get("stats")), prim(new.get("stats"))
    for st in sorted(set(so) | set(sn)):
        if so.get(st, 0) != sn.get(st, 0):
            ch.append([f"stat:{st}", so.get(st, 0), sn.get(st, 0)])
    ro, rn = old.get("resist") or [0] * 6, new.get("resist") or [0] * 6
    for i in range(6):
        if ro[i] != rn[i]:
            ch.append([f"resist:{i}", ro[i], rn[i]])
    do, dn = old.get("dmg"), new.get("dmg")
    if (do or dn) and (do or [0, 0])[:2] != (dn or [0, 0])[:2]:
        ch.append(["Damage", "–".join(map(str, (do or [0, 0])[:2])), "–".join(map(str, (dn or [0, 0])[:2]))])
    return ch


def main():
    if not os.path.isdir(CLASSIC):
        sys.exit("ERROR: raw/classic/ is missing. Run: bash tools/fetch_classic_baseline.sh")
    baseline = open(os.path.join(CLASSIC, "BUILD")).read().strip() if os.path.exists(os.path.join(CLASSIC, "BUILD")) else "?"
    print(f"Comparing with WoW Classic Era {baseline} ...")
    items = details("items")
    old_items, old_ids = classic_items()
    old_ids |= {num(r, "id") for r in rows(CLASSIC, "Item")}  # also not new if the Classic Era client has it

    new_items, changed = [], {}
    for iid, d in items.items():
        if iid not in old_ids:
            if d["quality"] >= 1 and not INTERNAL_NAME.search(d["name"]) and "NOT USED" not in d["name"].upper():
                new_items.append(iid)
            continue
        o = old_items.get(iid)
        if not o or d["quality"] < 2 or o["name"] != d["name"]:
            continue
        # an item that lost *all* its stats/resistances is almost always missing data, not a real change
        if (o.get("stats") or o.get("resist")) and not (d.get("stats") or d.get("resist")):
            continue
        ch = item_changes(o, d)
        if ch:
            changed[iid] = ch
    new_items.sort(key=lambda i: (-items[i]["quality"], -items[i]["ilvl"], items[i]["name"]))
    buckets = defaultdict(dict)
    for iid, ch in changed.items():
        buckets[iid // 1000][iid] = ch
    for old in glob.glob(os.path.join(OUT, "items", "*.json")):
        os.remove(old)
    for b, d in buckets.items():
        dump(os.path.join(OUT, "items", f"{b}.json"), d)
    changed_list = sorted(changed, key=lambda i: (-items[i]["quality"], -items[i]["ilvl"]))

    # quests: QuestieDB quests that have no Classic counterpart
    quests = details("quests")
    new_quests = sorted((q for q, d in quests.items() if d.get("source") == "questiedb"), key=lambda q: (quests[q].get("level", 0), q))

    # zones and instances
    old_maps = {num(r, "id") for r in rows(CLASSIC, "Map")}
    old_ui = {g(r, "Name_lang") for r in rows(CLASSIC, "UiMap")}
    map_index = json.load(open(os.path.join(DATA, "maps", "index.json"), encoding="utf-8")) if os.path.exists(os.path.join(DATA, "maps", "index.json")) else []
    new_maps = [r[0] for r in map_index if (r[0].startswith("i") and int(r[0][1:]) not in old_maps) or (r[0].startswith("z") and r[1] not in old_ui)]

    # talents: by name, per class
    old_names = {num(r, "id"): g(r, "Name_lang") for r in rows(CLASSIC, "SpellName")}
    tab_class = {}
    for t in rows(CLASSIC, "TalentTab"):
        mask = num(t, "ClassMask")
        if mask and not num(t, "PetTalentMask"):
            tab_class[num(t, "id")] = next((b + 1 for b in range(32) if mask & (1 << b)), 0)
    old_talents = defaultdict(set)
    for t in rows(CLASSIC, "Talent"):
        cid = tab_class.get(num(t, "TabID"))
        name = old_names.get(num(t, "SpellRank_0"))
        if cid and name:
            old_talents[cid].add(name)
    talents = {}
    for f in glob.glob(os.path.join(DATA, "talents", "*.json")):
        if os.path.basename(f) == "index.json":
            continue
        t = json.load(open(f, encoding="utf-8"))
        cid = t.get("classId")
        now = {x["name"]: x for tab in t["tabs"] for x in tab["talents"]}
        before = old_talents.get(cid, set())
        talents[os.path.basename(f)[:-5]] = {
            "class": t["class"],
            "added": sorted([n, now[n]["icon"], now[n]["spells"][0]] for n in now if n not in before),
            "removed": sorted(n for n in before if n not in now),
            "kept": len([n for n in now if n in before]),
        }

    # class abilities taught to a class (SkillLineAbility with a class mask) that Classic Era doesn't have
    def abilities(folder):
        out = defaultdict(set)
        names = {num(r, "id"): g(r, "Name_lang") for r in rows(folder, "SpellName")}
        for r in rows(folder, "SkillLineAbility"):
            mask = num(r, "ClassMask")
            if mask and mask & 0x7FF != 0x7FF and names.get(num(r, "Spell")):
                for b in range(11):
                    if mask & (1 << b):
                        out[b + 1].add((names[num(r, "Spell")], num(r, "Spell")))
        return out
    old_ab, new_ab = abilities(CLASSIC), abilities(RAW)
    spells_index = {r[0] for r in json.load(open(os.path.join(DATA, "spells", "index.json"), encoding="utf-8"))}
    ability_diff = {}
    for cid, lst in new_ab.items():
        old_n = {n for n, _ in old_ab.get(cid, set())}
        added = sorted({n: s for n, s in lst if n not in old_n and s in spells_index and not INTERNAL_NAME.search(n)}.items())
        if added:
            ability_diff[cid] = [[s, n] for n, s in added]

    summary = {"baseline": baseline, "items": new_items, "changed": changed_list, "quests": new_quests, "maps": new_maps,
               "talents": talents, "abilities": ability_diff}
    dump(os.path.join(OUT, "summary.json"), summary)
    print(f"New items: {len(new_items):,} · changed items: {len(changed_list):,} · new quests: {len(new_quests):,} · "
          f"new zones/instances: {len(new_maps)} · new talents: {sum(len(t['added']) for t in talents.values())} · "
          f"new class abilities: {sum(len(v) for v in ability_diff.values())}")


if __name__ == "__main__":
    main()
    import datastamp  # tells the website its cached data files are out of date
    datastamp.touch()
