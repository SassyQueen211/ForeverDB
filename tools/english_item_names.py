#!/usr/bin/env python3
"""
Write raw/item_names_en.json: English item names (and Classic flavour text) for items whose only
hotfix record is in another language (see fetch_hotfixes.py).

    python tools/english_item_names.py

Sources, in priority order:
- QuestieDB Forever release (raw/questiedb/*.zip): English names of Forever items.
- CMaNGOS classic-db (raw/cmangos/*.sql.gz): English names and descriptions of Classic items.
"""
import glob
import gzip
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from questiedb_baked import BakedRelease  # noqa: E402
import import_cmangos_quests as cm  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")


def main():
    names, descs = {}, {}
    dumps = sorted(glob.glob(os.path.join(RAW, "cmangos", "*.sql.gz")))
    if dumps:
        sql = gzip.open(dumps[-1], "rt", encoding="utf-8", errors="replace").read()
        for r in cm.table(sql, "item_template"):
            iid = cm.iv(r, "entry")
            if r.get("name"):
                names[iid] = r["name"]
            if r.get("description"):
                descs[iid] = r["description"]
        print(f"CMaNGOS: {len(names):,} names")
    zips = sorted(glob.glob(os.path.join(RAW, "questiedb", "*.zip")))
    if zips:
        rel = BakedRelease(zips[-1])
        n = 0
        for iid in rel.ids("Item"):
            name = rel.field("Item", iid, 1)
            if isinstance(name, bytes):
                name = name.decode("utf-8", "replace")
            if name:
                names[iid] = name
                n += 1
        print(f"QuestieDB {rel.version}: {n:,} names")
    out = {str(i): {"name": n, **({"desc": descs[i]} if i in descs else {})} for i, n in names.items()}
    with open(os.path.join(RAW, "item_names_en.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False)
    print(f"Wrote {len(out):,} English item names to raw/item_names_en.json")


if __name__ == "__main__":
    main()
