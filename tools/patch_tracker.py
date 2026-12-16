#!/usr/bin/env python3
"""
Patch tracker: what changed between two imported Forever builds.

import_db2.py calls record() after each import (with --build). It saves a compact snapshot of items,
spells and talents to raw/snapshots/<build>.json, compares it with the newest snapshot from a
different build, and writes site/data/patches/<build>.json plus site/data/patches/index.json.

    python tools/patch_tracker.py            # re-run the comparison for the latest snapshot
"""
import glob
import json
import os
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = os.path.join(ROOT, "raw", "snapshots")
DATA = os.path.join(ROOT, "site", "data")
ITEM_FIELDS = ("name", "quality", "ilvl", "req", "stats", "armor", "resist", "dmg", "speed", "effects", "set")
MAX_LIST = 2000


def _item(d):
    out = {}
    for k in ITEM_FIELDS:
        v = d.get(k)
        if k == "effects" and v:
            v = [e[2] for e in v]
        elif k == "set" and v:
            v = v.get("name")
        if v not in (None, [], 0, ""):
            out[k] = v
    return out


def snapshot(items, spells, talent_files):
    return {
        "items": {str(i): _item(d) for i, d in items.items()},
        "spells": {str(i): [d.get("name", ""), d.get("rank", ""), d.get("desc", "")] for i, d in spells.items() if d.get("desc")},
        "talents": {f: {t["name"]: [len(t["spells"]), (t.get("desc") or [""])[-1], tab["name"]]
                        for tab in data["tabs"] for t in tab["talents"]} for f, data in talent_files.items()},
    }


def _diff_maps(old, new, fields=None):
    added = [k for k in new if k not in old]
    removed = [k for k in old if k not in new]
    changed = []
    for k in new:
        if k in old and old[k] != new[k]:
            a, b = old[k], new[k]
            if isinstance(a, dict):
                ch = [[f, a.get(f), b.get(f)] for f in (fields or sorted(set(a) | set(b))) if a.get(f) != b.get(f)]
            else:
                ch = [["value", a, b]]
            changed.append([k, ch])
    return added, removed, changed


def compare(old, new, old_build, new_build):
    out = {"build": new_build, "from": old_build, "date": date.today().isoformat()}
    a, r, c = _diff_maps(old["items"], new["items"], ITEM_FIELDS)
    out["items"] = {"added": [int(i) for i in a][:MAX_LIST], "removed": [[int(i), old["items"][i].get("name", "")] for i in r][:MAX_LIST],
                    "changed": [[int(i), ch] for i, ch in c][:MAX_LIST], "counts": [len(a), len(r), len(c)]}
    a, r, c = _diff_maps(old["spells"], new["spells"])
    out["spells"] = {"added": [int(i) for i in a][:MAX_LIST], "removed": [[int(i), old["spells"][i][0]] for i in r][:MAX_LIST],
                     "changed": [[int(i), new["spells"][i][0], old["spells"][i][2], new["spells"][i][2]] for i, _ in c][:MAX_LIST],
                     "counts": [len(a), len(r), len(c)]}
    tal = {}
    for f in sorted(set(old["talents"]) | set(new["talents"])):
        o, n = old["talents"].get(f, {}), new["talents"].get(f, {})
        ta, tr, tc = _diff_maps(o, n)
        if ta or tr or tc:
            tal[f] = {"added": ta, "removed": tr, "changed": [[name, o[name], n[name]] for name, _ in tc]}
    out["talents"] = tal
    return out


def record(build, items, spells, talent_files):
    """Save this build's snapshot and write the patch notes against the previous build."""
    if not build:
        return None
    os.makedirs(SNAP, exist_ok=True)
    snap = snapshot(items, spells, talent_files)
    with open(os.path.join(SNAP, f"{build}.json"), "w", encoding="utf-8") as fh:
        json.dump(snap, fh, ensure_ascii=False, separators=(",", ":"))
    return write_patch(build, snap)


def write_patch(build, snap=None):
    others = sorted((f for f in glob.glob(os.path.join(SNAP, "*.json")) if os.path.basename(f)[:-5] != build),
                    key=lambda f: [int(x) for x in os.path.basename(f)[:-5].split(".") if x.isdigit()])
    os.makedirs(os.path.join(DATA, "patches"), exist_ok=True)
    idx_path = os.path.join(DATA, "patches", "index.json")
    index = json.load(open(idx_path, encoding="utf-8")) if os.path.exists(idx_path) else []
    # keep patch notes for earlier builds that are still on disk
    index = [e for e in index if e["build"] != build and os.path.exists(os.path.join(DATA, "patches", f"{e['build']}.json"))]
    older = [f for f in others if [int(x) for x in os.path.basename(f)[:-5].split(".")] < [int(x) for x in build.split(".")]]
    if not older:
        json.dump(index, open(idx_path, "w", encoding="utf-8"))
        print(f"Patch tracker: first snapshot ({build}); changes will be listed from the next build on.")
        return None
    prev = older[-1]
    if snap is None:
        snap = json.load(open(os.path.join(SNAP, f"{build}.json"), encoding="utf-8"))
    old = json.load(open(prev, encoding="utf-8"))
    patch = compare(old, snap, os.path.basename(prev)[:-5], build)
    with open(os.path.join(DATA, "patches", f"{build}.json"), "w", encoding="utf-8") as fh:
        json.dump(patch, fh, ensure_ascii=False, separators=(",", ":"))
    index.append({"build": build, "from": patch["from"], "date": patch["date"],
                  "items": patch["items"]["counts"], "spells": patch["spells"]["counts"],
                  "talents": sum(len(v["added"]) + len(v["removed"]) + len(v["changed"]) for v in patch["talents"].values())})
    index.sort(key=lambda e: [int(x) for x in e["build"].split(".")], reverse=True)
    json.dump(index, open(idx_path, "w", encoding="utf-8"))
    print(f"Patch tracker: {patch['from']} → {build}: items +{patch['items']['counts'][0]} -{patch['items']['counts'][1]} "
          f"~{patch['items']['counts'][2]}, spells ~{patch['spells']['counts'][2]}, talents {index[0]['talents']}")
    return patch


if __name__ == "__main__":
    snaps = sorted(glob.glob(os.path.join(SNAP, "*.json")), key=lambda f: [int(x) for x in os.path.basename(f)[:-5].split(".") if x.isdigit()])
    if not snaps:
        sys.exit("No snapshots yet: run import_db2.py with --build first.")
    write_patch(os.path.basename(snaps[-1])[:-5])
