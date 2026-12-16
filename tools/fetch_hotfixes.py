#!/usr/bin/env python3
"""
Download server hotfixes for one client table from wago.tools and save them as raw/hotfix_<Table>.json.

    python tools/fetch_hotfixes.py ItemSparse 1.60.1.71091 [more builds...]

Why: WoW: Forever's client files only contain part of the item data. Thousands of items (including most
dungeon loot) are sent by the server as "hotfixes" when you log in, so they're missing from the
plain DB2 export. wago.tools records those hotfixes. import_db2.py merges this file into the table.

Output: {"<id>": {"locale": "enUS", "push": 123, "row": [...field values in table order...]}}
English rows win over other languages; for the same language, the newest push wins.
Rows with status 1 are valid records; other statuses (deleted/invalid) are skipped.
"""
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "https://wago.tools/hotfixes?build={build}&search={search}&page={page}"


def fetch(url):
    for attempt in range(6):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "forever-codex-importer"})
            text = urllib.request.urlopen(req, timeout=60).read().decode("utf-8")
            m = re.search(r'data-page="([^"]+)"', text)
            return json.loads(html.unescape(m.group(1)))["props"]["hotfixes"]
        except Exception as e:  # noqa: BLE001
            wait = 5 * (attempt + 1)
            print(f"  {e}; retrying in {wait}s", flush=True)
            time.sleep(wait)
    raise SystemExit(f"giving up on {url}")


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    table, builds = sys.argv[1], sys.argv[2:]
    path = os.path.join(ROOT, "raw", f"hotfix_{table}.json")
    out = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}

    def better(new, old):
        if old is None:
            return True
        en_new, en_old = new["locale"] == "enUS", old["locale"] == "enUS"
        return en_new > en_old or (en_new == en_old and new["push"] >= old["push"])

    for build in builds:
        search = urllib.parse.quote(f"{build.split('.')[-1]} {table.lower()}")
        page, last = 1, 1
        while page <= last:
            hf = fetch(URL.format(build=build, search=search, page=page))
            last = hf.get("last_page") or 1
            for h in hf["data"]:
                if h["table_name"] != table or h["status"] != 1 or not h["data"]:
                    continue
                e = {"locale": h["locale"], "push": h["push_id"], "row": h["data"]}
                if better(e, out.get(str(h["record_id"]))):
                    out[str(h["record_id"])] = e
            if page % 25 == 0 or page == last:
                print(f"  {build}: page {page}/{last}, {len(out):,} records", flush=True)
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(out, fh, ensure_ascii=False)
            page += 1
            time.sleep(1.0)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False)
    print(f"Saved {len(out):,} {table} hotfix records to {path}")


if __name__ == "__main__":
    main()
