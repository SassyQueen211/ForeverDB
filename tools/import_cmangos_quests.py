#!/usr/bin/env python3
"""
TEMPORARY quest source: convert the CMaNGOS Classic (1.12) world database into
raw/quests.csv, the format import_db2.py reads. Replace once a proper
WoW: Forever quest database exists.

    python tools/import_cmangos_quests.py            # then run import_db2.py

Source: https://github.com/cmangos/classic-db (GPL-3.0), Full_DB/*.sql.gz,
downloaded to raw/cmangos/. Zone names come from the Forever client's
AreaTable.csv / QuestSort.csv in raw/.
"""
import csv
import glob
import gzip
import os
import re
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")


# --------------------------------------------------------------------------- #
# Minimal MySQL dump reader
# --------------------------------------------------------------------------- #
def columns(sql, table):
    m = re.search(r"CREATE TABLE `" + table + r"` \((.*?)\n\)", sql, re.S)
    if not m:
        sys.exit(f"ERROR: table {table} not found in dump")
    return re.findall(r"^\s*`(\w+)`", m.group(1), re.M)


def parse_values(sql, start):
    """Parse '(..),(..);' starting at index `start`. Yields lists of str|None."""
    i, n = start, len(sql)
    row, field, in_str, rows = [], [], False, []
    while i < n:
        c = sql[i]
        if in_str:
            if c == "\\":
                nxt = sql[i + 1]
                field.append({"n": "\n", "r": "", "t": "\t", "0": ""}.get(nxt, nxt))
                i += 2
                continue
            if c == "'":
                if sql[i + 1] == "'":
                    field.append("'")
                    i += 2
                    continue
                in_str = False
            else:
                field.append(c)
        elif c == "'":
            in_str = True
        elif c == "(" and not row and not field:
            pass
        elif c == ",":
            row.append(_val(field))
            field = []
        elif c == ")":
            row.append(_val(field))
            rows.append(row)
            row, field = [], []
            # skip to next tuple or end
            j = i + 1
            while sql[j] in " \n\r\t":
                j += 1
            if sql[j] == ";":
                return rows
            j += 1  # past ',', then any line break before the next tuple (AzerothCore dumps put one there)
            while sql[j] in " \n\r\t":
                j += 1
            i = j  # at '('
            continue
        else:
            field.append(c)
        i += 1
    return rows


def _val(chars):
    s = "".join(chars).strip()
    return None if s == "NULL" else s


class Row(dict):
    """Case-insensitive column access (the dump mixes `entry` and `Entry`)."""

    def get(self, key, default=None):
        return super().get(key.lower(), default)


def table(sql, name):
    cols = columns(sql, name)
    out = []
    for m in re.finditer(r"INSERT INTO `" + name + r"`\s*(?:\(([^)]*)\))?\s*VALUES\s*", sql):
        cs = [c.strip(" `") for c in m.group(1).split(",")] if m.group(1) else cols
        for r in parse_values(sql, m.end()):
            out.append(Row((c.lower(), v) for c, v in zip(cs, r)))
    return out


# --------------------------------------------------------------------------- #
def iv(r, k):
    try:
        return int(float(r.get(k) or 0))
    except ValueError:
        return 0


def clean_text(s):
    if not s:
        return ""
    s = s.replace("$B", "\n").replace("$b", "\n")
    s = re.sub(r"\$[Gg]\s*([^:;]*):([^;]*);", lambda m: m.group(1).strip(), s)
    s = re.sub(r"\$[Nn]", "<name>", s)
    s = re.sub(r"\$[Cc]", "<class>", s)
    s = re.sub(r"\$[Rr]", "<race>", s)
    return s.strip()


ALLIANCE, HORDE = 1 | 4 | 8 | 64, 2 | 16 | 32 | 128
TYPES = {1: "Group", 21: "Life", 41: "PvP", 62: "Raid", 81: "Dungeon", 82: "World Event", 83: "Legendary", 84: "Escort"}
UNUSED = re.compile(r"<[^>]*>|\[(dep|deprecated|unused|ph|nyi)\]|\b(unused|deprecated|test|nyi|dnd|dnt)\b", re.I)


def load_names(name, id_col, name_col):
    path = os.path.join(RAW, name + ".csv")
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        return {int(r[id_col]): r[name_col] for r in csv.DictReader(f)}


def main():
    dumps = sorted(glob.glob(os.path.join(RAW, "cmangos", "*.sql.gz")))
    if not dumps:
        sys.exit("ERROR: put the CMaNGOS classic-db Full_DB .sql.gz in raw/cmangos/")
    print(f"Reading {os.path.basename(dumps[-1])} ...")
    sql = gzip.open(dumps[-1], "rt", encoding="utf-8", errors="replace").read()

    quests = table(sql, "quest_template")
    creatures = {iv(r, "entry"): r.get("Name") for r in table(sql, "creature_template")}
    objects = {iv(r, "entry"): r.get("name") for r in table(sql, "gameobject_template")}
    item_names = {iv(r, "entry"): r.get("name") for r in table(sql, "item_template")}
    item_starts = {iv(r, "startquest"): iv(r, "entry") for r in table(sql, "item_template") if iv(r, "startquest")}

    start, end = defaultdict(list), defaultdict(list)
    for rel, target, names in [("creature_questrelation", start, creatures), ("creature_involvedrelation", end, creatures),
                               ("gameobject_questrelation", start, objects), ("gameobject_involvedrelation", end, objects)]:
        for r in table(sql, rel):
            n = names.get(iv(r, "id"))
            if n and n not in target[iv(r, "quest")]:
                target[iv(r, "quest")].append(n)

    areas = load_names("AreaTable", "ID", "AreaName_lang")
    sorts = load_names("QuestSort", "ID", "SortName_lang")

    out, skipped = [], 0
    for q in quests:
        qid, title = iv(q, "entry"), (q.get("Title") or "").strip()
        has_starter = start.get(qid) or qid in item_starts
        if not title or UNUSED.search(title) or not has_starter:
            skipped += 1
            continue
        zs = iv(q, "ZoneOrSort")
        zone = areas.get(zs, "") if zs > 0 else sorts.get(-zs, "") if zs < 0 else ""
        races = iv(q, "RequiredRaces")
        side = "Both"
        if races and not races & HORDE:
            side = "Alliance"
        elif races and not races & ALLIANCE:
            side = "Horde"

        def items(prefix_id, prefix_count, n):
            parts = []
            for i in range(1, n + 1):
                iid = iv(q, f"{prefix_id}{i}")
                if iid > 0:
                    parts.append(f"{iid}:{max(1, iv(q, f'{prefix_count}{i}'))}")
            return ";".join(parts)

        kills = []
        for i in range(1, 5):
            cid, cnt = iv(q, f"ReqCreatureOrGOId{i}"), iv(q, f"ReqCreatureOrGOCount{i}")
            name = creatures.get(cid) if cid > 0 else objects.get(-cid) if cid < 0 else None
            text = (q.get(f"ObjectiveText{i}") or "").strip()
            if (name or text) and cnt:
                kills.append(f"{(text or name).replace(';', ',').replace(':', ' ')}:{cnt}")

        starter = ", ".join(start.get(qid, [])[:3])
        if not starter and qid in item_starts:
            starter = f"Item: {item_names.get(item_starts[qid], item_starts[qid])}"
        money = iv(q, "RewOrReqMoney")
        out.append({
            "ID": qid,
            "Name": title,
            "Level": max(iv(q, "QuestLevel"), 0),
            "MinLevel": iv(q, "MinLevel"),
            "Side": side,
            "Zone": zone,
            "Category": TYPES.get(iv(q, "Type"), ""),
            "Classes": iv(q, "RequiredClasses"),
            "Description": clean_text(q.get("Details")).replace("\n", "\\n"),
            "Objectives": clean_text(q.get("Objectives")).replace("\n", "\\n"),
            "Completion": clean_text(q.get("OfferRewardText")).replace("\n", "\\n"),
            "RewardXP": 0,
            "RewardMoney": money if money > 0 else 0,
            "RewardItems": items("RewItemId", "RewItemCount", 4),
            "ChoiceItems": items("RewChoiceItemId", "RewChoiceItemCount", 6),
            "RequiredItems": items("ReqItemId", "ReqItemCount", 4),
            "Kills": ";".join(kills),
            "PrevQuest": abs(iv(q, "PrevQuestId")),
            "NextQuest": iv(q, "NextQuestInChain"),
            "StartNPC": starter,
            "EndNPC": ", ".join(end.get(qid, [])[:3]),
            "Source": "classic",
        })

    path = os.path.join(RAW, "quests.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    print(f"Wrote {len(out):,} quests to {path} (skipped {skipped:,} unused/unobtainable)")


if __name__ == "__main__":
    main()
