#!/usr/bin/env python3
"""
Optional: tiny static pages so links shared in Discord, Slack, Reddit etc. show a proper preview
(title, description, icon) instead of the generic site card.

    python tools/build_share_pages.py --base-url https://your-site.example/

The site uses "#/item/19019" style links, and chat apps never see anything after the "#". This writes
site/s/<type>/<id>.html for items, NPCs, quests and maps: each holds that page's preview tags and
immediately forwards visitors to the real page. The "Copy link" button uses these URLs once
site/data/share.json exists. About 40,000 files of ~1 KB; delete site/s/ and share.json to turn it off.
"""
import argparse
import glob
import html
import json
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
DATA = os.path.join(SITE, "data")
ICON = "https://wow.zamimg.com/images/wow/icons/large/{}.jpg"
QUALITY = ["Poor", "Common", "Uncommon", "Rare", "Epic", "Legendary", "Artifact", "Heirloom"]
QCOLOR = ["#9d9d9d", "#ffffff", "#1eff00", "#0070dd", "#a335ee", "#ff8000", "#e6cc80", "#00ccff"]
RANK = {1: "Elite", 2: "Rare Elite", 3: "Boss", 4: "Rare"}

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>{title} · {site}</title>
<meta name="description" content="{desc}">
<meta property="og:site_name" content="{site}"><meta property="og:type" content="website">
<meta property="og:title" content="{title}"><meta property="og:description" content="{desc}">
{image}{url}<meta name="theme-color" content="{color}">
<meta name="twitter:card" content="summary">
<meta http-equiv="refresh" content="0; url={target}">
<link rel="canonical" href="{target}">
<script>location.replace({target_js})</script>
</head><body><p><a href="{target}">{title}</a></p></body></html>
"""


def load(path):
    p = os.path.join(DATA, path)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="", help="public address of the site, e.g. https://forevercodex.example/")
    args = ap.parse_args()
    base = args.base_url.rstrip("/") + "/" if args.base_url else ""
    site_name = "Forever Codex"

    out = os.path.join(SITE, "s")
    shutil.rmtree(out, ignore_errors=True)
    written = {}

    def write(kind, ident, title, desc, icon=None, color="#d9b15a"):
        os.makedirs(os.path.join(out, kind), exist_ok=True)
        target = f"../../#/{kind}/{ident}"
        page = PAGE.format(
            title=html.escape(title), site=site_name, desc=html.escape(desc), color=color,
            image=f'<meta property="og:image" content="{ICON.format(icon)}">\n' if icon else "",
            url=f'<meta property="og:url" content="{base}s/{kind}/{ident}.html">\n' if base else "",
            target=html.escape(target), target_js=json.dumps(target))
        with open(os.path.join(out, kind, f"{ident}.html"), "w", encoding="utf-8") as fh:
            fh.write(page)
        written[kind] = written.get(kind, 0) + 1

    # items: [id, name, quality, ilvl, req, class, subclass, inv, icon]
    for r in load("items/index.json"):
        q = r[2] if 0 <= r[2] < len(QUALITY) else 1
        desc = f"{QUALITY[q]} · item level {r[3]}" + (f" · requires level {r[4]}" if r[4] > 1 else "")
        write("item", r[0], r[1], desc, r[8] or None, QCOLOR[q])
    # npcs: [id, name, min, max, rank, zone, sub, react, vendor, starts]
    for r in load("npcs/index.json"):
        lvl = "??" if r[3] >= 63 else (f"{r[2]}–{r[3]}" if r[2] != r[3] else str(r[3]))
        desc = " · ".join(x for x in [f"<{r[6]}>" if r[6] else "", f"Level {lvl}" + (f" {RANK[r[4]]}" if r[4] in RANK else ""), r[5]] if x)
        write("npc", r[0], r[1], desc)
    # quests: [id, name, level, minLevel, side, zone]
    for r in load("quests/index.json"):
        write("quest", r[0], r[1], f"Level {r[2]} quest" + (f" in {r[5]}" if r[5] else "") + (f" · {r[4]}" if r[4] and r[4] != "Both" else ""))
    # maps: [key, name, kind, level, ...]
    for r in load("maps/index.json"):
        write("map", r[0], r[1], f"{r[2].capitalize()}" + (f" · level {r[3]}" if r[3] else "") + (f" · {r[5]}" if r[5] else ""))

    with open(os.path.join(DATA, "share.json"), "w", encoding="utf-8") as fh:
        json.dump({"types": sorted(written), "baseUrl": base}, fh)
    print("Share pages:", written, "->", out)


if __name__ == "__main__":
    main()
    import datastamp  # tells the website its cached data files are out of date
    datastamp.touch()
