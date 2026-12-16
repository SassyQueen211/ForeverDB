#!/usr/bin/env python3
"""
Download the client tables that hold translatable text, in another language, into raw/<locale>/.

    python tools/fetch_locale.py deDE 1.60.1.71091

Only the text columns (*_lang) of these files are used: import_db2.py --locale and import_locale.py read
them next to the English tables in raw/. Takes about a minute (one request every 1.5 seconds).
"""
import os
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "https://wago.tools/db2/{table}/csv?build={build}&locale={locale}"
TABLES = [
    # items, spells, talents (import_db2.py)
    "ItemSparse", "ItemSet", "ItemClass", "ItemSubClass", "SpellName", "Spell", "SkillLine", "ChrClasses",
    "TalentTab", "TraitDefinition",
    # zones, dungeons, factions, quest categories (import_locale.py)
    "AreaTable", "Map", "UiMap", "AreaPOI", "LFGDungeons", "DungeonEncounter", "Faction", "QuestSort",
]


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    locale, build = sys.argv[1], sys.argv[2]
    folder = os.path.join(ROOT, "raw", locale)
    os.makedirs(folder, exist_ok=True)
    for i, table in enumerate(TABLES):
        if i:
            time.sleep(1.5)
        req = urllib.request.Request(URL.format(table=table, build=build, locale=locale),
                                     headers={"User-Agent": "forever-codex-importer"})
        data = urllib.request.urlopen(req, timeout=120).read()
        with open(os.path.join(folder, f"{table}.csv"), "wb") as fh:
            fh.write(data)
        print(f"{table}: {data.count(b'\n') - 1:,} rows", flush=True)
    with open(os.path.join(folder, "BUILD"), "w") as fh:
        fh.write(build + "\n")
    print(f"Saved {len(TABLES)} {locale} tables for build {build} in raw/{locale}/")


if __name__ == "__main__":
    main()
