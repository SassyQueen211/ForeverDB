#!/usr/bin/env python3
"""
Download translated quest story text from AzerothCore (GPL-2.0) into raw/azerothcore/.

    python tools/fetch_quest_text.py

AzerothCore is a WoW 3.3.5 server whose world database has quest descriptions and completion texts in deDE, frFR,
esES, esMX and ruRU (no ptBR: the 3.3.5 client had no Brazilian Portuguese). Old-world quest text barely changed
between Classic and 3.3.5, and tools/import_locale.py only uses a translation when AzerothCore's English text matches
the Classic English the site shows. Four files, about 60 MB.
"""
import datetime
import os
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "raw", "azerothcore")
REPO = "https://raw.githubusercontent.com/azerothcore/azerothcore-wotlk/master/"
FILES = [
    "data/sql/base/db_world/quest_template.sql",           # English description (QuestDescription)
    "data/sql/base/db_world/quest_template_locale.sql",    # translated description (Details)
    "data/sql/base/db_world/quest_offer_reward.sql",       # English completion text (RewardText)
    "data/sql/base/db_world/quest_offer_reward_locale.sql",  # translated completion text
    "LICENSE",
]


def main():
    os.makedirs(OUT, exist_ok=True)
    for path in FILES:
        req = urllib.request.Request(REPO + path, headers={"User-Agent": "forever-codex-importer"})
        data = urllib.request.urlopen(req, timeout=300).read()
        with open(os.path.join(OUT, os.path.basename(path)), "wb") as fh:
            fh.write(data)
        print(f"{os.path.basename(path)}: {len(data) / 1e6:.1f} MB", flush=True)
    with open(os.path.join(OUT, "SOURCE"), "w") as fh:
        fh.write(f"{REPO} (master), downloaded {datetime.date.today().isoformat()}; licence GPL-2.0 (LICENSE)\n")
    print(f"Saved in {os.path.relpath(OUT, ROOT)}/; now run tools/import_locale.py for each language")


if __name__ == "__main__":
    main()
