#!/usr/bin/env python3
"""
Item sets, professions (recipes) and factions (reputation).

    python tools/import_extras.py     # run after import_db2.py and import_npcs.py

Writes site/data/itemsets/, site/data/professions/, site/data/factions/ and site/data/usedfor/
(which recipes and quests use each item, shown as "Used For" on item pages).

Sources:
- Forever client tables (raw/*.csv): SkillLine, SkillLineAbility, SpellReagents, SpellEffect, SpellName,
  Faction, FactionTemplate. Item and quest details come from what import_db2.py already wrote.
- CMaNGOS classic-db (raw/cmangos/*.sql.gz, GPL-3.0): profession trainers (WoW Classic data).
"""
import csv
import glob
import gzip
import json
import os
import re
import shutil
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import import_cmangos_quests as cm  # noqa: E402
import datastamp  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
DATA = os.path.join(ROOT, "site", "data")
PROFESSIONS = ["Alchemy", "Blacksmithing", "Enchanting", "Engineering", "Leatherworking", "Tailoring",
               "Mining", "Cooking", "First Aid", "Poisons"]
PROF_ICON = {"Alchemy": "trade_alchemy", "Blacksmithing": "trade_blacksmithing", "Enchanting": "trade_engraving",
             "Engineering": "trade_engineering", "Leatherworking": "trade_leatherworking", "Tailoring": "trade_tailoring",
             "Mining": "trade_mining", "Cooking": "inv_misc_food_15", "First Aid": "spell_holy_sealofsacrifice",
             "Poisons": "trade_brewpoison"}
INTERNAL = re.compile(r"\b(test|dnd|dnt|unused|deprecated|\[ph\])\b|^zz", re.I)


def rows(name):
    path = os.path.join(RAW, name + ".csv")
    if not os.path.exists(path):
        print(f"  missing raw/{name}.csv")
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def n(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def load(path, default=None):
    p = os.path.join(DATA, path)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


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


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# ------------------------------------------------------------------ item sets
def build_itemsets(items):
    sets = {}
    for iid, d in items.items():
        s = d.get("set")
        if not s or "id" not in s:
            continue
        e = sets.setdefault(s["id"], {"name": s["name"], "items": set(), "bonuses": s.get("bonuses", [])})
        e["items"].add(iid)
    index, out = [], {}
    for sid, e in sets.items():
        ids = sorted(e["items"], key=lambda i: (items[i]["inv"] % 100, i))
        if len(ids) < 2 or INTERNAL.search(e["name"]):
            continue
        its = [items[i] for i in ids]
        q = max(it["quality"] for it in its)
        ilvls = [it["ilvl"] for it in its]
        req = max(it.get("req", 0) for it in its)
        cls = 0
        for it in its:
            cls |= it.get("classes", 0)
        out[sid] = {"name": e["name"], "items": ids, "bonuses": e["bonuses"], "quality": q, "ilvl": [min(ilvls), max(ilvls)],
                    "req": req, "classes": cls}
        index.append([sid, e["name"], len(ids), q, min(ilvls), max(ilvls), req, cls, its[0].get("icon", "")])
    index.sort(key=lambda r: (-r[5], r[1]))
    dump(os.path.join(DATA, "itemsets", "index.json"), index)
    dump(os.path.join(DATA, "itemsets", "sets.json"), out)
    return len(index)


# --------------------------------------------------------------- professions
def build_professions(items, spell_names, npc_names):
    lines = {n(r["ID"]): r["DisplayName_lang"] for r in rows("SkillLine")
             if r["DisplayName_lang"] in PROFESSIONS and not INTERNAL.search(r["DisplayName_lang"])}
    reagents = {}
    for r in rows("SpellReagents"):
        reagents[n(r["SpellID"])] = [[n(r[f"Reagent_{i}"]), n(r[f"ReagentCount_{i}"]) or 1] for i in range(8) if n(r[f"Reagent_{i}"]) > 0]
    product, learn_trigger = {}, {}
    for e in rows("SpellEffect"):
        sid, eff = n(e["SpellID"]), n(e["Effect"])
        if eff == 24 and n(e["EffectItemType"]):
            cnt = max(1, int(round(float(e.get("EffectBasePointsF") or e.get("EffectBasePoints") or 1))))
            product.setdefault(sid, [n(e["EffectItemType"]), cnt])
        elif eff == 36 and n(e["EffectTriggerSpell"]):
            learn_trigger[sid] = n(e["EffectTriggerSpell"])
    # Trainers (CMaNGOS) list the "teach" spell, not the recipe. Most teach spells were removed from the Forever client,
    # so fall back to the WoW Classic Era client (raw/classic/SpellEffect.csv, from tools/fetch_classic_baseline.sh).
    classic_effects = os.path.join(RAW, "classic", "SpellEffect.csv")
    if os.path.exists(classic_effects):
        with open(classic_effects, newline="", encoding="utf-8-sig") as f:
            for e in csv.DictReader(f):
                if n(e["Effect"]) == 36 and n(e["EffectTriggerSpell"]):
                    learn_trigger.setdefault(n(e["SpellID"]), n(e["EffectTriggerSpell"]))
    else:
        print("  raw/classic/SpellEffect.csv missing: most recipes won't show their trainers (run tools/fetch_classic_baseline.sh)")

    recipes = defaultdict(dict)  # profession -> spell -> recipe
    for r in rows("SkillLineAbility"):
        line, sid = n(r["SkillLine"]), n(r["Spell"])
        if line not in lines or sid not in spell_names or INTERNAL.search(spell_names[sid]):
            continue
        prof = lines[line]
        if sid not in reagents and sid not in product:
            continue  # passives, skill ranks etc.
        rec = recipes[prof].setdefault(sid, {"id": sid, "name": spell_names[sid]})
        low, high = n(r.get("TrivialSkillLineRankLow")), n(r.get("TrivialSkillLineRankHigh"))
        if high:
            rec["skill"] = [low, high]
        if n(r.get("AcquireMethod")) == 1:
            rec["auto"] = 1  # learned automatically with the profession
        if sid in product and product[sid][0] in items:
            rec["makes"] = product[sid]
        if sid in reagents:
            rec["reagents"] = [x for x in reagents[sid] if x[0] in items] or reagents[sid]

    by_spell = {sid: prof for prof, rs in recipes.items() for sid in rs}
    # recipe items ("Recipe: ...", "Pattern: ..."): an item whose Use effect is the recipe spell itself
    for iid, d in items.items():
        for _t, sid, _txt in d.get("effects", []):
            sid = learn_trigger.get(sid, sid)
            if sid in by_spell:
                rec = recipes[by_spell[sid]][sid]
                rec.setdefault("items", []).append([iid, d.get("skillRank", 0)])

    # trainers (CMaNGOS)
    dumps = sorted(glob.glob(os.path.join(RAW, "cmangos", "*.sql.gz")))
    if dumps:
        sql = gzip.open(dumps[-1], "rt", encoding="utf-8", errors="replace").read()
        tpl = defaultdict(list)
        for t in cm.table(sql, "npc_trainer_template"):
            tpl[cm.iv(t, "entry")].append(t)
        teach = defaultdict(list)  # recipe spell -> [(npc, reqskill)]
        rowsets = [(cm.iv(t, "entry"), t) for t in cm.table(sql, "npc_trainer")]
        for c in cm.table(sql, "creature_template"):
            for t in tpl.get(cm.iv(c, "TrainerTemplateId"), []):
                rowsets.append((cm.iv(c, "Entry"), t))
        for npc, t in rowsets:
            sid = cm.iv(t, "spell")
            sid = sid if sid in by_spell else learn_trigger.get(sid, sid)
            if sid in by_spell and npc in npc_names:
                teach[sid].append((npc, cm.iv(t, "reqskillvalue")))
        for sid, lst in teach.items():
            rec = recipes[by_spell[sid]][sid]
            seen = {}
            for npc, req in lst:
                seen.setdefault(npc, req)
            rec["trainers"] = [[npc, req] for npc, req in sorted(seen.items(), key=lambda kv: npc_names[kv[0]])][:12]
            rec["trainerCount"] = len(seen)

    index = []
    for prof in PROFESSIONS:
        rs = list(recipes.get(prof, {}).values())
        if not rs:
            continue
        for r in rs:  # skill needed to learn: recipe item or trainer value, else the yellow rank
            learn = [x[1] for x in r.get("items", []) if x[1]] + [x[1] for x in r.get("trainers", []) if x[1]]
            r["learn"] = min(learn) if learn else (r.get("skill", [0])[0] if r.get("auto") is None else 1)
        rs.sort(key=lambda r: (r.get("learn", 0), r.get("skill", [0, 0])[0], r["name"]))
        dump(os.path.join(DATA, "professions", f"{slug(prof)}.json"), {"name": prof, "icon": PROF_ICON.get(prof, ""), "recipes": rs})
        index.append([slug(prof), prof, len(rs), PROF_ICON.get(prof, ""), max((r.get("skill", [0, 0])[1] for r in rs), default=0)])
    dump(os.path.join(DATA, "professions", "index.json"), index)
    return {p[1]: p[2] for p in index}, recipes


# ------------------------------------------------------------------ factions
def build_factions(quests, npc_index):
    fac = {n(r["ID"]): r for r in rows("Faction")}
    by_name = {}
    for fid, r in fac.items():
        by_name.setdefault(r["Name_lang"], fid)
    q_by = defaultdict(list)
    for qid, d in quests.items():
        for name, val in d.get("reputation", []):
            fid = by_name.get(name)
            if fid:
                q_by[fid].append([qid, d["name"], d.get("level", 0), val, d.get("side", "Both")])
    npc_by = defaultdict(list)
    for r in npc_index:
        if len(r) > 10 and r[10]:
            npc_by[r[10]].append(r[0])
    index = []
    for fid, r in fac.items():
        qs, ns = q_by.get(fid, []), npc_by.get(fid, [])
        if n(r["ReputationIndex"]) < 0 or not (qs or ns) or INTERNAL.search(r["Name_lang"]):
            continue
        parent = fac.get(n(r["ParentFactionID"]))
        qs.sort(key=lambda q: (q[2], q[1]))
        total = sum(q[3] for q in qs if q[3] > 0)
        d = {"name": r["Name_lang"], "desc": r["Description_lang"], "parent": parent["Name_lang"] if parent else "",
             "quests": qs, "npcs": ns[:400], "npcCount": len(ns), "total": total}
        dump(os.path.join(DATA, "factions", f"{fid}.json"), d)
        sides = {q[4] for q in qs}
        side = "Alliance" if sides == {"Alliance"} else "Horde" if sides == {"Horde"} else "Both" if qs else ""
        index.append([fid, r["Name_lang"], d["parent"], len(qs), total, len(ns), side])
    index.sort(key=lambda r: (r[2], r[1]))
    dump(os.path.join(DATA, "factions", "index.json"), index)
    return len(index)


# ------------------------------------------------------------------ used for
def build_usedfor(recipes, quests, items):
    """Reverse index: for each item, the recipes that use it as a reagent and the quests that ask for it.
    Written in the same 1,000-id chunks as the item files."""
    used = defaultdict(lambda: {"recipes": [], "quests": []})
    for prof, rs in recipes.items():
        for r in rs.values():
            for iid, cnt in r.get("reagents", []):
                # [profession slug, recipe spell, recipe name, item it makes (0 = none), count, skill to learn,
                #  made item's quality, made item's icon]
                made = (r.get("makes") or [0])[0]
                it = items.get(made, {})
                used[iid]["recipes"].append([slug(prof), r["id"], r["name"], made, cnt, r.get("learn", 0),
                                             it.get("quality", 1), it.get("icon", "")])
    for qid, d in quests.items():
        for iid, cnt in d.get("required", []):
            used[iid]["quests"].append([qid, d["name"], d.get("level", 0), cnt, d.get("side", "Both")])
    chunks = defaultdict(dict)
    for iid, u in used.items():
        u["recipes"].sort(key=lambda r: (r[0], r[5], r[2]))
        u["quests"].sort(key=lambda q: (q[2], q[1]))
        chunks[iid // 1000][iid] = {k: v for k, v in u.items() if v}
    out = os.path.join(DATA, "usedfor")
    shutil.rmtree(out, ignore_errors=True)
    for c, entries in chunks.items():
        dump(os.path.join(out, f"{c}.json"), entries)
    return len(used)


def main():
    items = details("items")
    if not items:
        sys.exit("ERROR: run import_db2.py first")
    quests = details("quests")
    spell_names = {r[0]: r[1] for r in load("spells/index.json", [])}
    npc_index = load("npcs/index.json", [])
    npc_names = {r[0]: r[1] for r in npc_index}
    sets = build_itemsets(items)
    profs, recipes = build_professions(items, spell_names, npc_names)
    facs = build_factions(quests, npc_index)
    used = build_usedfor(recipes, quests, items)
    meta = load("meta.json", {})
    meta.setdefault("counts", {}).update({"itemsets": sets, "recipes": sum(profs.values()), "factions": facs})
    dump(os.path.join(DATA, "meta.json"), meta)
    datastamp.touch(DATA)
    print(f"Item sets: {sets:,} · recipes: {profs} · factions: {facs} · items with uses: {used:,}")


if __name__ == "__main__":
    main()
