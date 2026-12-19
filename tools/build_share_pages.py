#!/usr/bin/env python3
"""
Optional: tiny static pages so links shared in Discord, Slack, Reddit etc. show a proper preview
(title, description, icon) instead of the generic site card.

    python tools/build_share_pages.py --base-url https://your-site.example/

The site uses "#/item/19019" style links, and chat apps never see anything after the "#". This writes
site/s/<type>/<id>.html for items, NPCs, quests and maps: each holds that page's preview tags and
immediately forwards visitors to the real page. The "Copy link" button uses these URLs once
site/data/share.json exists. About 35,000 files of ~1 KB; delete site/s/ and share.json to turn it off.

The output isn't committed to Git: run this wherever the site is published (.github/workflows/pages.yml
does it for GitHub Pages). Preview pictures for maps, NPCs and quests need --base-url, because chat apps
only accept full image addresses.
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
FALLBACK = "img/preview.png"  # shown when a page has no picture of its own
# Same names as STAT_EN and RESIST_EN in site/js/lib.js.
STATS = {0: "Mana", 1: "Health", 3: "Agility", 4: "Strength", 5: "Intellect", 6: "Spirit", 7: "Stamina",
         12: "Defense Rating", 13: "Dodge Rating", 14: "Parry Rating", 15: "Block Rating",
         16: "Melee Hit Rating", 17: "Ranged Hit Rating", 18: "Spell Hit Rating", 19: "Melee Critical Strike Rating",
         20: "Ranged Critical Strike Rating", 21: "Spell Critical Strike Rating", 28: "Melee Haste Rating",
         29: "Ranged Haste Rating", 30: "Spell Haste Rating", 31: "Hit Rating", 32: "Critical Strike Rating",
         35: "Resilience", 36: "Haste Rating", 37: "Expertise Rating", 38: "Attack Power", 39: "Ranged Attack Power",
         40: "Attack Power in Cat, Bear, and Dire Bear forms", 41: "Healing", 42: "Spell Damage",
         43: "Mana per 5 sec.", 44: "Armor Penetration Rating", 45: "Spell Power", 46: "Health per 5 sec.",
         47: "Spell Penetration", 48: "Block Value", 49: "Mastery"}
PRIMARY = {0, 1, 3, 4, 5, 6, 7}
RESISTS = ["Holy", "Fire", "Nature", "Frost", "Shadow", "Arcane"]

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>{title} · {site}</title>
<meta name="description" content="{desc}">
<meta property="og:site_name" content="{site}"><meta property="og:type" content="website">
<meta property="og:title" content="{title}"><meta property="og:description" content="{desc}">
{image}{url}<meta name="theme-color" content="{color}">
<meta name="twitter:card" content="{card}">
<meta http-equiv="refresh" content="0; url={target}">
<link rel="canonical" href="{target}">
<script>location.replace({target_js})</script>
</head><body><p><a href="{target}">{title}</a></p></body></html>
"""


def load(path):
    p = os.path.join(DATA, path)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []


def item_details():
    """id -> full item record, from the numbered chunk files in data/items/."""
    items = {}
    for path in glob.glob(os.path.join(DATA, "items", "[0-9]*.json")):
        with open(path, encoding="utf-8") as fh:
            items.update(json.load(fh))
    return items


def item_stats(d):
    """The stat lines of an item's tooltip, as plain text."""
    lines = []
    if d.get("dmg"):
        lo, hi, kind = d["dmg"]
        school = f"{RESISTS[kind - 1]} " if 0 < kind <= len(RESISTS) else ""
        line = f"{lo} - {hi} {school}Damage"
        if d.get("speed"):
            speed = d["speed"] / 1000
            line += f" · speed {speed:.2f} ({(lo + hi) / 2 / speed:.1f} dps)"
        lines.append(line)
    if d.get("armor"):
        lines.append(f"{d['armor']} Armor")
    stats = d.get("stats") or []
    primary = [f"{v:+} {STATS[s]}" for s, v in stats if s in PRIMARY]
    primary += [f"{v:+} {RESISTS[i]} Resistance" for i, v in enumerate(d.get("resist") or []) if v]
    if primary:
        lines.append(", ".join(primary))
    lines += [f"Equip: Increases {STATS.get(s, f'Stat {s}')} by {v}." for s, v in stats if s not in PRIMARY]
    for trigger, _spell, text in d.get("effects") or []:
        text = " ".join(text.split())
        if len(text) > 160:
            text = text[:159].rsplit(" ", 1)[0] + "…"
        lines.append(f"{trigger}: {text}")
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="", help="public address of the site, e.g. https://forevercodex.example/")
    args = ap.parse_args()
    base = args.base_url.rstrip("/") + "/" if args.base_url else ""
    site_name = "Forever Codex"

    out = os.path.join(SITE, "s")
    shutil.rmtree(out, ignore_errors=True)
    written = {}

    def write(kind, ident, title, desc, icon=None, color="#d9b15a", picture=None):
        os.makedirs(os.path.join(out, kind), exist_ok=True)
        target = f"../../#/{kind}/{ident}"
        # picture: a large image from this site (a map); icon: a small square one.
        card = "summary"
        if picture and base:
            image, card = base + picture, "summary_large_image"
        elif icon:
            image = ICON.format(icon)
        else:
            image = base + FALLBACK if base else ""
        page = PAGE.format(
            title=html.escape(title), site=site_name, desc=html.escape(desc).replace("\n", "&#10;"), color=color,
            card=card, image=f'<meta property="og:image" content="{html.escape(image)}">\n' if image else "",
            url=f'<meta property="og:url" content="{base}s/{kind}/{ident}.html">\n' if base else "",
            target=html.escape(target), target_js=json.dumps(target))
        with open(os.path.join(out, kind, f"{ident}.html"), "w", encoding="utf-8") as fh:
            fh.write(page)
        written[kind] = written.get(kind, 0) + 1

    # items: [id, name, quality, ilvl, req, class, subclass, inv, icon]
    details = item_details()
    for r in load("items/index.json"):
        q = r[2] if 0 <= r[2] < len(QUALITY) else 1
        desc = f"{QUALITY[q]} · item level {r[3]}" + (f" · requires level {r[4]}" if r[4] > 1 else "")
        desc = "\n".join([desc] + item_stats(details.get(str(r[0]), {})))
        write("item", r[0], r[1], desc, r[8] or None, QCOLOR[q])
    # npcs: [id, name, min, max, rank, zone, sub, react, vendor, starts]
    for r in load("npcs/index.json"):
        lvl = "??" if r[3] >= 63 else (f"{r[2]}–{r[3]}" if r[2] != r[3] else str(r[3]))
        desc = " · ".join(x for x in [f"<{r[6]}>" if r[6] else "", f"Level {lvl}" + (f" {RANK[r[4]]}" if r[4] in RANK else ""), r[5]] if x)
        write("npc", r[0], r[1], desc)
    # quests: [id, name, level, minLevel, side, zone]
    for r in load("quests/index.json"):
        write("quest", r[0], r[1], f"Level {r[2]} quest" + (f" in {r[5]}" if r[5] else "") + (f" · {r[4]}" if r[4] and r[4] != "Both" else ""))
    # maps: [key, name, kind, level, players, zone, thumbnail, ...]
    for r in load("maps/index.json"):
        write("map", r[0], r[1], f"{r[2].capitalize()}" + (f" · level {r[3]}" if r[3] else "") + (f" · {r[5]}" if r[5] else ""),
              picture=r[6].replace("-t.jpg", ".jpg") or None)

    with open(os.path.join(DATA, "share.json"), "w", encoding="utf-8") as fh:
        json.dump({"types": sorted(written), "baseUrl": base}, fh)
    print("Share pages:", written, "->", out)


if __name__ == "__main__":
    main()
    import datastamp  # tells the website its cached data files are out of date
    datastamp.touch()
