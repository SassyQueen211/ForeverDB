#!/usr/bin/env python3
"""
Build the translated website data for one client language into site/data/<lang>/.
Languages: deDE -> de, frFR -> fr, esES -> es, esMX -> es-mx, ptBR -> pt-br, ruRU -> ru (see LANG below).

    python tools/fetch_locale.py deDE 1.60.1.xxxxx          # translated client tables -> raw/deDE/
    python tools/import_db2.py --build 1.60.1.xxxxx --locale deDE   # translated items/spells/talents -> raw/deDE/site-data/
    python tools/import_locale.py deDE                       # -> site/data/de/

Run it last, after all the other importers (it reads their English output in site/data/).

Sources:
- raw/deDE/site-data/ (import_db2.py --locale): item, spell and talent names and text, item classes, classes.
- raw/deDE/*.csv (fetch_locale.py): zone, dungeon, map, faction, skill and boss names.
- QuestieDB's translation blocks for the locale (raw/questiedb/*.zip): quest names and objectives, NPC names and titles, object names,
  and translated names for items that are missing from the client tables.
- AzerothCore (raw/azerothcore/, tools/fetch_quest_text.py): quest descriptions and completion texts, used only where
  its English matches the site's. Not available for ptBR, and missing for quests new to Forever; those stay English.

What gets written (the website merges it over the English data when that language is selected):
- <kind>/index.json  full translated copies of the list indexes, with the English name appended to each row so
                     search finds both languages (items, spells, quests, npcs, maps, factions, itemsets, professions)
- <kind>/<n>.json    per-chunk overlays {id: {field: translated value}} for items, spells, quests and npcs
- full translated copies of maps/*, factions/*, professions/*, talents/*, usedfor/*, itemsets/sets.json,
  maps/loot.json, lookups.json and classes.json
"""
import csv
import glob
import json
import os
import re
import shutil
import sys
from collections import Counter, defaultdict
from difflib import SequenceMatcher

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import datastamp  # noqa: E402
import import_cmangos_quests as cm  # noqa: E402  (MySQL dump parser and quest text cleanup)
from questiedb_baked import BakedRelease  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
DATA = os.path.join(ROOT, "site", "data")
# client locale -> website language code: the languages of the EU/NA game client (Classic Era has no Italian)
LANG = {"deDE": "de", "frFR": "fr", "esES": "es", "esMX": "es-mx", "ptBR": "pt-br", "ruRU": "ru"}


# ------------------------------------------------------------------ helpers
def load(path, default=None):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else default


def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, separators=(",", ":"))


def csv_rows(path):
    if not os.path.exists(path):
        print(f"  missing {os.path.relpath(path, ROOT)}")
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def chunks(folder):
    """{id: record} for every chunk file of one kind (items, spells, …)."""
    out = {}
    for f in glob.glob(os.path.join(folder, "*.json")):
        if os.path.basename(f)[:-5].isdigit():  # numbered chunks only (npcs/ also holds quests.json etc.)
            out.update({int(k): v for k, v in load(f).items()})
    return out


class Dict:
    """English -> translated names, collected from pairs; the most common translation wins."""
    def __init__(self):
        self.seen = defaultdict(Counter)

    def add(self, en, tr):
        if en and tr and isinstance(en, str) and isinstance(tr, str):
            self.seen[en.strip()][tr.strip()] += 1

    def __call__(self, s):
        if not isinstance(s, str) or s not in self.seen:
            return s
        return self.seen[s].most_common(1)[0][0]

    def __len__(self):
        return len(self.seen)


def pair_table(name, locale, *cols, into=None):
    """Pair the English and translated client table by ID; returns {id: (en_row, tr_row)} and fills `into`."""
    en = {r.get("ID"): r for r in csv_rows(os.path.join(RAW, f"{name}.csv"))}
    tr = {r.get("ID"): r for r in csv_rows(os.path.join(RAW, locale, f"{name}.csv"))}
    pairs = {i: (en[i], tr[i]) for i in en if i in tr}
    if into is not None:
        for e, t in pairs.values():
            for c in cols:
                into.add(e.get(c), t.get(c))
    return pairs


# ------------------------------------------------------- quest story text
def story_text(locale):
    """Translated quest descriptions and completion texts from AzerothCore (tools/fetch_quest_text.py), keyed by
    quest ID, plus AzerothCore's English for the same quests. Returns ({}, {}, {}, {}) when the files are missing."""
    folder = os.path.join(RAW, "azerothcore")
    paths = [os.path.join(folder, f) for f in ("quest_template.sql", "quest_template_locale.sql",
                                               "quest_offer_reward.sql", "quest_offer_reward_locale.sql")]
    if not all(os.path.exists(p) for p in paths):
        print("  no raw/azerothcore/ (tools/fetch_quest_text.py): quest story text stays English")
        return {}, {}, {}, {}
    read = lambda p: open(p, encoding="utf-8").read()
    en_desc = {cm.iv(r, "ID"): cm.clean_text(r.get("QuestDescription")) for r in cm.table(read(paths[0]), "quest_template")}
    en_comp = {cm.iv(r, "ID"): cm.clean_text(r.get("RewardText")) for r in cm.table(read(paths[2]), "quest_offer_reward")}
    tr_desc = {cm.iv(r, "ID"): tr_text(r.get("Details")) for r in cm.table(read(paths[1]), "quest_template_locale")
               if r.get("locale") == locale and r.get("Details")}
    tr_comp = {cm.iv(r, "ID"): tr_text(r.get("RewardText")) for r in cm.table(read(paths[3]), "quest_offer_reward_locale")
               if r.get("locale") == locale and r.get("RewardText")}
    return en_desc, en_comp, tr_desc, tr_comp


def tr_text(s):
    """Like cm.clean_text, but gendered words keep both forms ("$gein Held:eine Heldin;" -> "ein Held/eine Heldin"),
    since translations depend on them far more than English does."""
    s = re.sub(r"\$[Gg]\s*([^:;]*):([^;]*);", lambda m: f"{m.group(1).strip()}/{m.group(2).strip()}", s or "")
    return cm.clean_text(s)


def same_text(a, b):
    """Is AzerothCore's English (3.3.5) the text the site shows (Classic)? Typo fixes are fine, rewrites are not."""
    a, b = (re.sub(r"\s+", " ", x or "").strip().lower() for x in (a, b))
    return bool(a and b) and (a == b or SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.9)


# ------------------------------------------------------------------- main
def main():
    if len(sys.argv) != 2 or sys.argv[1] not in LANG:
        sys.exit(__doc__)
    locale = sys.argv[1]
    lang = LANG[locale]
    src = os.path.join(RAW, locale, "site-data")
    out = os.path.join(DATA, lang)
    if not os.path.isdir(src):
        sys.exit(f"ERROR: {os.path.relpath(src, ROOT)} not found: run tools/import_db2.py --locale {locale} first")
    shutil.rmtree(out, ignore_errors=True)

    # ---- name dictionaries -------------------------------------------------
    zone, text, faction, skill = Dict(), Dict(), Dict(), Dict()
    pair_table("AreaTable", locale, "AreaName_lang", into=zone)
    pair_table("Map", locale, "MapName_lang", into=zone)
    pair_table("UiMap", locale, "Name_lang", into=zone)
    pair_table("LFGDungeons", locale, "Name_lang", into=zone)
    pair_table("AreaPOI", locale, "Name_lang", into=zone)
    pair_table("Map", locale, "MapDescription0_lang", "MapDescription1_lang", "PvpShortDescription_lang", into=text)
    pair_table("LFGDungeons", locale, "Description_lang", into=text)
    fac_pairs = pair_table("Faction", locale, "Name_lang", into=faction)
    pair_table("SkillLine", locale, "DisplayName_lang", into=skill)
    encounter = Dict()
    pair_table("DungeonEncounter", locale, "Name_lang", into=encounter)

    zips = sorted(glob.glob(os.path.join(RAW, "questiedb", "*.zip")))
    qdb = BakedRelease(zips[-1]) if zips else None
    q_l10n = qdb.l10n(locale, "Quest") if qdb else {}
    n_l10n = qdb.l10n(locale, "Npc") if qdb else {}
    i_l10n = qdb.l10n(locale, "Item") if qdb else {}
    o_l10n = qdb.l10n(locale, "Object") if qdb else {}
    obj = Dict()
    for oid, name in o_l10n.get("name", {}).items():
        row = qdb.row("Object", oid) or {}
        obj.add(row.get(1), name)

    npc_name, npc_sub = n_l10n.get("name", {}), n_l10n.get("subName", {})
    quest_name = q_l10n.get("name", {})
    quest_obj = q_l10n.get("objectivesText", {})
    extra_obj = q_l10n.get("extraObjectives", {})

    # English output of the other importers
    en_items, en_spells = chunks(os.path.join(DATA, "items")), chunks(os.path.join(DATA, "spells"))
    en_quests, en_npcs = chunks(os.path.join(DATA, "quests")), chunks(os.path.join(DATA, "npcs"))
    tr_items, tr_spells = chunks(os.path.join(src, "items")), chunks(os.path.join(src, "spells"))

    def item_tr(iid, en_name=None):
        if iid in tr_items and tr_items[iid]["name"] != (en_items.get(iid) or {}).get("name"):
            return tr_items[iid]["name"]
        return i_l10n.get("name", {}).get(iid) or en_name or (en_items.get(iid) or {}).get("name")

    spell_tr = lambda sid, en: (tr_spells.get(sid) or {}).get("name") or en  # noqa: E731
    quest_tr = lambda qid, en: quest_name.get(qid) or en  # noqa: E731
    npc_tr = lambda nid, en: npc_name.get(nid) or en  # noqa: E731
    # NPC names by English name too, for quest texts that only store the name (start/end, kill objectives)
    npc_by_name = Dict()
    for nid, d in en_npcs.items():
        npc_by_name.add(d.get("name"), npc_name.get(nid))
    item_by_name = Dict()
    for iid, d in en_items.items():
        item_by_name.add(d.get("name"), item_tr(iid))
    objective_name = lambda s: npc_by_name(s) if npc_by_name(s) != s else (item_by_name(s) if item_by_name(s) != s else obj(s))  # noqa: E731

    def overlay(en, tr):
        """Only the top-level fields whose translated value differs."""
        return {k: v for k, v in tr.items() if en.get(k) != v}

    def write_overlays(kind, records):
        by_chunk = defaultdict(dict)
        for i, o in records.items():
            if o:
                by_chunk[i // 1000][i] = o
        for c, entries in by_chunk.items():
            dump(os.path.join(out, kind, f"{c}.json"), entries)
        return sum(len(v) for v in by_chunk.values())

    def index_with_english(kind, translate_row):
        rows = load(os.path.join(DATA, kind, "index.json"), [])
        res = []
        for r in rows:
            t = translate_row(list(r))
            res.append(t + [r[1]])  # English name last, so search matches both languages
        dump(os.path.join(out, kind, "index.json"), res)
        return len(res)

    counts = {}

    # ---- items -------------------------------------------------------------
    def tr_sources(s):
        s = json.loads(json.dumps(s))
        for d in s.get("drops", []):
            d[1], d[2] = npc_tr(d[0], d[1]), zone(d[2])
        for d in s.get("objects", []):
            d[0] = obj(d[0])
        for d in s.get("containers", []):
            d[1] = item_tr(d[0], d[1])
        for d in s.get("vendors", []):
            d[1] = npc_tr(d[0], d[1])
            if len(d) > 2:
                d[2] = zone(d[2])
        for d in s.get("quests", []):
            d[1] = quest_tr(d[0], d[1])
        return s

    item_over = {}
    for iid, en in en_items.items():
        tr = dict(tr_items.get(iid, {}))
        t = {k: tr[k] for k in ("name", "desc", "effects", "set") if k in tr}
        if "name" not in t or t["name"] == en["name"]:
            t["name"] = item_tr(iid)
        if en.get("sources"):
            t["sources"] = tr_sources(en["sources"])
        if en.get("created"):
            t["created"] = [[sid, spell_tr(sid, n), skill(sk), lo, hi] for sid, n, sk, lo, hi in en["created"]]
        item_over[iid] = overlay(en, t)
    counts["items"] = write_overlays("items", item_over)
    index_with_english("items", lambda r: [r[0], item_tr(r[0], r[1])] + r[2:])

    # ---- spells ------------------------------------------------------------
    spell_over = {}
    for sid, en in en_spells.items():
        tr = tr_spells.get(sid)
        if not tr:
            continue
        t = {k: tr[k] for k in ("name", "rank", "desc", "aura", "talent") if k in tr}
        if en.get("items"):
            t["items"] = [[i, item_tr(i, n), q] for i, n, q in en["items"]]
        spell_over[sid] = overlay(en, t)
    counts["spells"] = write_overlays("spells", spell_over)
    tr_spell_rows = {r[0]: r for r in load(os.path.join(src, "spells", "index.json"), [])}
    index_with_english("spells", lambda r: [r[0], tr_spell_rows.get(r[0], r)[1], tr_spell_rows.get(r[0], r)[2]] + r[3:])

    # ---- quests ------------------------------------------------------------
    quest_over = {}
    ac_desc, ac_comp, story_desc, story_comp = story_text(locale)
    story = Counter()
    for qid, en in en_quests.items():
        t = {"name": quest_tr(qid, en["name"]), "zone": zone(en.get("zone"))}
        # story text: only where AzerothCore's English matches ours, so the translation is of the same text
        for field, ac_en, tr in (("desc", ac_desc, story_desc), ("completion", ac_comp, story_comp)):
            if en.get(field) and tr.get(qid) and same_text(en[field], ac_en.get(qid)):
                t[field] = tr[qid]
                story[field] += 1
        if any(en.get(f) for f in ("desc", "completion")) and all(t.get(f) or not en.get(f) for f in ("desc", "completion")):
            t["storyTr"] = 1  # every story text this quest has is translated
        if quest_obj.get(qid):
            t["objectives"] = "\n".join(x for x in quest_obj[qid] if x)
        for k in ("start", "end"):
            if en.get(k):
                t[k] = npc_by_name(en[k])
        if en.get("kills"):
            t["kills"] = [[extra_obj.get(n) or objective_name(n), c] for n, c in en["kills"]]
        if en.get("reputation"):
            t["reputation"] = [[faction(n), v] for n, v in en["reputation"]]
        if en.get("chain"):
            ch = json.loads(json.dumps(en["chain"]))
            for key in ("steps", "branches", "next", "prev"):
                for st in ch.get(key, []) if isinstance(ch.get(key), list) else []:
                    if isinstance(st, list) and len(st) > 1 and isinstance(st[0], int):
                        st[1] = quest_tr(st[0], st[1])
            t["chain"] = ch
        quest_over[qid] = overlay(en, t)
    counts["quests"] = write_overlays("quests", quest_over)
    index_with_english("quests", lambda r: [r[0], quest_tr(r[0], r[1]), r[2], r[3], r[4], zone(r[5])] + r[6:])

    # ---- npcs --------------------------------------------------------------
    npc_over = {}
    for nid, en in en_npcs.items():
        t = {"name": npc_tr(nid, en["name"])}
        if en.get("sub"):
            t["sub"] = npc_sub.get(nid) or en["sub"]
        if en.get("spawns"):
            t["spawns"] = [dict(sp, zone=zone(sp.get("zone"))) for sp in en["spawns"]]
        npc_over[nid] = overlay(en, t)
    counts["npcs"] = write_overlays("npcs", npc_over)
    index_with_english("npcs", lambda r: [r[0], npc_tr(r[0], r[1]), r[2], r[3], r[4], zone(r[5]),
                                          npc_sub.get(r[0]) or r[6]] + r[7:])

    # ---- maps --------------------------------------------------------------
    for f in glob.glob(os.path.join(DATA, "maps", "*.json")):
        name = os.path.basename(f)
        d = load(f)
        if name == "index.json":
            rows = [[r[0], zone(r[1]), r[2], r[3], r[4], zone(r[5])] + r[6:] + [r[1]] for r in d]
            dump(os.path.join(out, "maps", name), rows)
            continue
        if name == "loot.json":  # [item, map key, boss, chance]
            dump(os.path.join(out, "maps", name), [[i, k, npc_by_name(b) if npc_by_name(b) != b else encounter(b), c] for i, k, b, c in d])
            continue
        d["name"] = zone(d["name"])
        for k in ("continent", "entrance", "inside"):
            if isinstance(d.get(k), list) and len(d[k]) > 1:
                d[k][1] = zone(d[k][1])
        for k in ("subzones", "wings"):
            if d.get(k):
                d[k] = [zone(x) for x in d[k]]
        for p in d.get("pins", []):
            p[0] = zone(p[0])
        for g in d.get("givers", []):
            g[1] = npc_tr(g[0], g[1])
        for i in d.get("instances", []):
            i[1] = zone(i[1])
        for b in d.get("bosses", []):
            b["name"] = npc_tr(b.get("npc"), b["name"]) if b.get("npc") in npc_name else encounter(b["name"])
        if d.get("desc"):
            d["desc"] = [text(x) for x in d["desc"]] if isinstance(d["desc"], list) else text(d["desc"])
        if d.get("objective"):
            d["objective"] = text(d["objective"])
        if d.get("questZone"):
            d["questZone"] = zone(d["questZone"])
        dump(os.path.join(out, "maps", name), d)

    # ---- factions ----------------------------------------------------------
    fdesc = {e.get("Name_lang"): t.get("Description_lang") for e, t in fac_pairs.values()}
    for f in glob.glob(os.path.join(DATA, "factions", "*.json")):
        name = os.path.basename(f)
        d = load(f)
        if name == "index.json":
            dump(os.path.join(out, "factions", name), [[r[0], faction(r[1]), faction(r[2])] + r[3:] + [r[1]] for r in d])
            continue
        d["desc"] = fdesc.get(d["name"]) or d.get("desc", "")
        d["name"], d["parent"] = faction(d["name"]), faction(d.get("parent"))
        for q in d.get("quests", []):
            q[1] = quest_tr(q[0], q[1])
        dump(os.path.join(out, "factions", name), d)

    # ---- professions -------------------------------------------------------
    for f in glob.glob(os.path.join(DATA, "professions", "*.json")):
        name = os.path.basename(f)
        d = load(f)
        if name == "index.json":
            dump(os.path.join(out, "professions", name), [[r[0], skill(r[1])] + r[2:] + [r[1]] for r in d])
            continue
        d["name"] = skill(d["name"])
        for r in d["recipes"]:
            r["name"] = spell_tr(r["id"], r["name"])
        dump(os.path.join(out, "professions", name), d)

    # ---- item sets, used-for, talents, lookups -----------------------------
    sets = load(os.path.join(DATA, "itemsets", "sets.json"), {})
    for sid, s in sets.items():
        member = next((tr_items[i]["set"] for i in s["items"] if i in tr_items and tr_items[i].get("set")), None)
        if member:
            s["name"], s["bonuses"] = member.get("name", s["name"]), member.get("bonuses", s["bonuses"])
    dump(os.path.join(out, "itemsets", "sets.json"), sets)
    dump(os.path.join(out, "itemsets", "index.json"),
         [[r[0], sets.get(str(r[0]), {}).get("name", r[1])] + r[2:] + [r[1]] for r in load(os.path.join(DATA, "itemsets", "index.json"), [])])
    for f in glob.glob(os.path.join(DATA, "usedfor", "*.json")):
        d = load(f)
        for u in d.values():
            for r in u.get("recipes", []):
                r[2] = item_tr(r[3], spell_tr(r[1], r[2])) if r[3] else spell_tr(r[1], r[2])
            for q in u.get("quests", []):
                q[1] = quest_tr(q[0], q[1])
        dump(os.path.join(out, "usedfor", os.path.basename(f)), d)
    for f in glob.glob(os.path.join(src, "talents", "*.json")):
        shutil.copy(f, os.path.join(os.makedirs(os.path.join(out, "talents"), exist_ok=True) or os.path.join(out, "talents"), os.path.basename(f)))
    for name in ("lookups.json", "classes.json"):
        if os.path.exists(os.path.join(src, name)):
            shutil.copy(os.path.join(src, name), os.path.join(out, name))

    # ---- meta --------------------------------------------------------------
    meta_path = os.path.join(DATA, "meta.json")
    meta = load(meta_path, {})
    meta["locales"] = sorted(set(meta.get("locales", [])) | {lang})
    meta.setdefault("storyText", {})[lang] = story["desc"] + story["completion"]  # translated quest story texts
    dump(meta_path, meta)
    datastamp.touch(DATA)
    print(f"{locale} -> site/data/{lang}/: dictionaries zones {len(zone):,}, factions {len(faction):,}, objects {len(obj):,}; "
          f"overlays items {counts['items']:,}, spells {counts['spells']:,}, quests {counts['quests']:,}, npcs {counts['npcs']:,}; "
          f"quest story text (AzerothCore) descriptions {story['desc']:,}, completions {story['completion']:,}")


if __name__ == "__main__":
    main()
