#!/usr/bin/env python3
"""
Build the Maps section: zones, cities, continents, dungeons, raids and battlegrounds.

    python tools/import_maps.py              # downloads missing map tiles, then writes the data
    python tools/import_maps.py --no-images  # data only (keeps existing images)

Writes site/data/maps/index.json, site/data/maps/<key>.json and site/maps/<uiMapId>.jpg.
Run it after import_db2.py (it reads site/data/items/index.json to keep only items that exist in Forever).

Sources:
- Forever client tables from wago.tools (raw/*.csv): Map, UiMap, UiMapAssignment, UiMapXMapArt, UiMapArt,
  UiMapArtTile, UiMapArtStyleLayer, WorldMapOverlay, WorldMapOverlayTile, AreaTable, AreaPOI, AreaTrigger,
  LFGDungeons, DungeonEncounter, MapDifficulty, ContentTuning.
- Map art: the client's BLP textures, downloaded by FileDataID from wago.tools into raw/maptiles/ (cached)
  and stitched with Pillow (pip install Pillow). The explored-area overlays are drawn on top so the
  whole zone is visible.
- raw/quests.csv: quest counts and quest level ranges per zone.
- raw/cmangos/*.sql.gz (CMaNGOS classic-db, GPL-3.0): boss loot and dungeon entrance triggers.
  This is WoW Classic data, so Forever may differ.
"""
import csv
import glob
import gzip
import json
import os
import re
import sys
import time
import urllib.request
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import import_cmangos_quests as cm  # noqa: E402
from import_item_sources import fnum, resolve  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
SITE = os.path.join(ROOT, "site")
TILES = os.path.join(RAW, "maptiles")
CASC = "https://wago.tools/api/casc/{}?download"

CITIES = {"Stormwind City", "Orgrimmar", "Ironforge", "Thunder Bluff", "Darnassus", "Undercity"}
# LFGDungeons names that differ from the Map table name
LFG_ALIAS = {"Stormwind Stockades": 34, "Zul'Farak": 209, "Onyxia": 249, "Lower Blackrock Spire": 229,
             "Upper Blackrock Spire": 229, "Dire Maul - East": 429, "Dire Maul - West": 429,
             "Dire Maul - North": 429, "Sunken Temple": 109, "Hall of Thanes": 3065}
WINGS = {"Lower Blackrock Spire", "Upper Blackrock Spire", "Dire Maul - East", "Dire Maul - West", "Dire Maul - North"}
# Classic raids that aren't in the LFG list but are part of the base game
EXTRA_INSTANCES = {509, 531, 533}
# quest "zone" names used for instances, besides the map name
QUEST_ZONE_ALIAS = {36: ["The Deadmines"], 34: ["The Stockade"], 531: ["Ahn'Qiraj"], 109: ["The Temple of Atal'Hakkar"],
                    229: ["Blackrock Mountain"], 230: ["Blackrock Mountain"], 409: ["Blackrock Mountain"],
                    469: ["Blackrock Mountain"]}
# encounters whose name differs from the creature(s) that drop the loot
ENCOUNTER_NPCS = {
    "Kirtonos": ["Kirtonos the Herald"], "Ras Frostwhisperer": ["Ras Frostwhisper"], "Geilhast": ["Gelihast"],
    "Ring of Law": ["Gorosh the Dervish", "Grizzle", "Eviscerator", "Ok'thor the Breaker", "Anub'shiah", "Hedrum the Creeper"],
    "The Seven": ["Anger'rel", "Seeth'rel", "Dope'rel", "Gloom'rel", "Vile'rel", "Hate'rel", "Doom'rel"],
    "The Vault": ["Watchman Doomgrip"],
    "Edge of Madness": ["Gri'lek", "Hazza'rah", "Renataki", "Wushoolay"],
    "Silithid Royalty": ["Lord Kri", "Princess Yauj", "Vem"],
    "Twin Emperors": ["Emperor Vek'lor", "Emperor Vek'nilash"],
    "The Lost Dwarves": ["Baelog", "Olaf", 'Eric "The Swift"'],
}
# entrances right on a zone border, where the map data can't tell the zones apart
ENTRANCE_ZONE = {70: "Badlands", 129: "The Barrens"}
KIND = {1: "dungeon", 2: "raid", 3: "battleground"}


def rows(name):
    path = os.path.join(RAW, name + ".csv")
    if not os.path.exists(path):
        print(f"  missing raw/{name}.csv")
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def n(v, cast=int):
    try:
        return cast(float(v))
    except (TypeError, ValueError):
        return cast(0)


# --------------------------------------------------------------- map images
def fetch_tile(fdid):
    path = os.path.join(TILES, f"{fdid}.blp")
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    for attempt in range(5):
        try:
            req = urllib.request.Request(CASC.format(fdid), headers={"User-Agent": "forever-codex-importer"})
            data = urllib.request.urlopen(req, timeout=60).read()
            if data[:4] != b"BLP2":
                raise ValueError("not a BLP2 file")
            with open(path, "wb") as fh:
                fh.write(data)
            time.sleep(0.35)
            return path
        except Exception as e:  # noqa: BLE001
            wait = 3 * (attempt + 1)
            print(f"    tile {fdid}: {e}; retrying in {wait}s")
            time.sleep(wait)
    return None


def build_image(ui_id, art, style, base_tiles, overlays, out_path):
    from PIL import Image
    w, h, tw, th = style
    canvas = Image.new("RGB", (w, h), (12, 10, 8))
    for (row, col), fdid in base_tiles.items():
        p = fetch_tile(fdid)
        if p:
            canvas.paste(Image.open(p).convert("RGB"), (col * tw, row * th))
    for ov in overlays:
        for (row, col), fdid in ov["tiles"].items():
            p = fetch_tile(fdid)
            if p:
                img = Image.open(p).convert("RGBA")
                canvas.paste(img, (ov["x"] + col * 256, ov["y"] + row * 256), img)
    canvas.save(out_path, "JPEG", quality=84, optimize=True, progressive=True)
    thumb = canvas.copy()
    thumb.thumbnail((360, 240))
    thumb.save(out_path.replace(".jpg", "-t.jpg"), "JPEG", quality=78, optimize=True)


_alpha = {}


def opaque_at(path, x, y):
    """Is the overlay texture drawn (not transparent) at this pixel? Checks a small neighbourhood."""
    from PIL import Image
    if path not in _alpha:
        _alpha[path] = Image.open(path).convert("RGBA").getchannel("A")
    a = _alpha[path]
    return any(a.getpixel((min(a.width - 1, max(0, x + dx)), min(a.height - 1, max(0, y + dy)))) > 40
               for dx in (-3, 0, 3) for dy in (-3, 0, 3))


# --------------------------------------------------------------- main
def main():
    images = "--no-images" not in sys.argv
    os.makedirs(TILES, exist_ok=True)
    os.makedirs(os.path.join(SITE, "maps"), exist_ok=True)
    out_dir = os.path.join(SITE, "data", "maps")
    os.makedirs(out_dir, exist_ok=True)

    maps = {n(r["ID"]): r for r in rows("Map")}
    uimaps = {n(r["ID"]): r for r in rows("UiMap")}
    areas = {n(r["ID"]): r for r in rows("AreaTable")}
    ct = {n(r["ID"]): r for r in rows("ContentTuning")}
    assigns = defaultdict(list)
    for r in rows("UiMapAssignment"):
        assigns[n(r["UiMapID"])].append({
            "map": n(r["MapID"]), "area": n(r["AreaID"]),
            "ui": [n(r[f"UiMin_{i}"], float) for i in (0, 1)] + [n(r[f"UiMax_{i}"], float) for i in (0, 1)],
            "reg": [n(r[f"Region_{i}"], float) for i in range(6)]})

    def ui_pos(ui_id, cont, x, y):
        """World (x, y) on continent `cont` -> percent position on UiMap ui_id, or None."""
        for a in assigns.get(ui_id, []):
            if a["map"] != cont:
                continue
            x0, y0, _, x1, y1, _ = a["reg"]
            if not (x0 <= x <= x1 and y0 <= y <= y1):
                continue
            u0, v0, u1, v1 = a["ui"]
            u = u0 + (u1 - u0) * (y1 - y) / (y1 - y0)
            v = v0 + (v1 - v0) * (x1 - x) / (x1 - x0)
            return round(u * 100, 1), round(v * 100, 1)
        return None

    zone_ids = [u for u, r in uimaps.items() if n(r["Type"]) == 3 and assigns.get(u)]
    # drop duplicate UiMaps with the same name (keep the one with an AreaID)
    by_name = {}
    for u in sorted(zone_ids, key=lambda u: (not any(a["area"] for a in assigns[u]), u)):
        by_name.setdefault(uimaps[u]["Name_lang"], u)
    zone_ids = set(by_name.values())

    # ----- art
    xart = {}
    for r in sorted(rows("UiMapXMapArt"), key=lambda r: n(r["ID"])):
        if n(r["PhaseID"]) == 0:
            xart.setdefault(n(r["UiMapID"]), n(r["UiMapArtID"]))
    art_style = {n(r["ID"]): n(r["UiMapArtStyleID"]) for r in rows("UiMapArt")}
    styles = {n(r["UiMapArtStyleID"]): (n(r["LayerWidth"]), n(r["LayerHeight"]), n(r["TileWidth"]), n(r["TileHeight"]))
              for r in rows("UiMapArtStyleLayer") if n(r["LayerIndex"]) == 0}
    art_tiles = defaultdict(dict)
    for r in rows("UiMapArtTile"):
        if n(r["LayerIndex"]) == 0:
            art_tiles[n(r["UiMapArtID"])][(n(r["RowIndex"]), n(r["ColIndex"]))] = n(r["FileDataID"])
    ov_tiles = defaultdict(dict)
    for r in rows("WorldMapOverlayTile"):
        if n(r["LayerIndex"]) == 0:
            ov_tiles[n(r["WorldMapOverlayID"])][(n(r["RowIndex"]), n(r["ColIndex"]))] = n(r["FileDataID"])
    overlays = defaultdict(list)
    for r in rows("WorldMapOverlay"):
        if n(r["PlayerConditionID"]) == 0 and ov_tiles.get(n(r["ID"])):
            overlays[n(r["UiMapArtID"])].append({"x": n(r["OffsetX"]), "y": n(r["OffsetY"]), "w": n(r["TextureWidth"]),
                                                  "h": n(r["TextureHeight"]), "tiles": ov_tiles[n(r["ID"])]})

    def covered(u, pos):
        """True if the point lies on one of the zone's explored-area overlays (i.e. on the zone's own land)."""
        art = xart.get(u)
        style = styles.get(art_style.get(art))
        if not style:
            return False
        if not overlays.get(art):  # fully drawn map (cities): everything inside the frame is the zone
            return 0 <= pos[0] <= 100 and 0 <= pos[1] <= 100
        px, py = pos[0] / 100 * style[0], pos[1] / 100 * style[1]
        for o in overlays.get(art, []):
            if o["x"] <= px < o["x"] + o["w"] and o["y"] <= py < o["y"] + o["h"]:
                lx, ly = int(px - o["x"]), int(py - o["y"])
                fdid = o["tiles"].get((ly // 256, lx // 256))
                path = fdid and os.path.join(TILES, f"{fdid}.blp")
                if not path or not os.path.exists(path):
                    return True  # no texture to check: trust the box
                if opaque_at(path, lx % 256, ly % 256):
                    return True
        return False

    def zone_at(cont, x, y):
        """The zone a world point belongs to: prefer zones whose explored art covers it, then the most central."""
        best = None
        for u in zone_ids:
            pos = ui_pos(u, cont, x, y)
            if pos:
                score = (not covered(u, pos), max(abs(pos[0] - 50), abs(pos[1] - 50)))
                if best is None or score < best[0]:
                    best = (score, u)
        return best and best[1]

    area_zone = {}  # AreaTable id -> top-level zone area id

    def top_area(aid):
        if aid not in area_zone:
            seen, cur = set(), aid
            while cur in areas and n(areas[cur]["ParentAreaID"]) and cur not in seen:
                seen.add(cur)
                cur = n(areas[cur]["ParentAreaID"])
            area_zone[aid] = cur
        return area_zone[aid]

    zone_of_area = {a["area"]: u for u in zone_ids for a in assigns[u] if a["area"]}

    # ----- quests per zone name
    quest_levels = defaultdict(list)
    qpath = os.path.join(RAW, "quests.csv")
    if os.path.exists(qpath):
        with open(qpath, newline="", encoding="utf-8") as f:
            for q in csv.DictReader(f):
                if q.get("Zone"):
                    quest_levels[q["Zone"]].append(n(q.get("Level")))

    def quest_info(names):
        lv = sorted(l for z in names for l in quest_levels.get(z, []) if l > 0)
        cnt = sum(len(quest_levels.get(z, [])) for z in names)
        zone = max(names, key=lambda z: len(quest_levels.get(z, [])), default=None)
        if not cnt:
            return {}
        info = {"quests": cnt, "questZone": zone}
        if lv:
            info["questLevels"] = [lv[int(len(lv) * 0.1)], lv[min(len(lv) - 1, int(len(lv) * 0.9))]]
        return info

    # ----- points of interest (towns)
    pois = defaultdict(list)
    for p in rows("AreaPOI"):
        if n(p["Importance"]) < 3 or not p["Name_lang"]:
            continue
        cont, x, y = n(p["ContinentID"]), n(p["Pos_0"], float), n(p["Pos_1"], float)
        u = zone_of_area.get(top_area(n(p["AreaID"]))) if n(p["AreaID"]) else None
        u = u if u and ui_pos(u, cont, x, y) else zone_at(cont, x, y)
        if u:
            pos = ui_pos(u, cont, x, y)
            if pos and covered(u, pos) and all(abs(q[1] - pos[0]) + abs(q[2] - pos[1]) > 2 for q in pois[u]):
                pois[u].append([p["Name_lang"], *pos, "town"])

    def image_for(ui_id):
        art = xart.get(ui_id)
        style = styles.get(art_style.get(art))
        if not art or not style or not art_tiles.get(art):
            return None
        rel = f"maps/{ui_id}.jpg"
        path = os.path.join(SITE, rel)
        if images and not os.path.exists(path):
            print(f"  map art {ui_id} {uimaps[ui_id]['Name_lang']} ({len(art_tiles[art])} tiles, {len(overlays.get(art, []))} overlays)")
            build_image(ui_id, art, style, art_tiles[art], overlays.get(art, []), path)
        if not os.path.exists(path):
            return None
        return {"src": rel, "thumb": rel.replace(".jpg", "-t.jpg"), "w": style[0], "h": style[1]}

    # ----- instances
    lfg_level = {}
    for r in rows("LFGDungeons"):
        mid = LFG_ALIAS.get(r["Name_lang"]) or next((m for m, mr in maps.items() if mr["MapName_lang"] == r["Name_lang"]), None)
        if mid and n(r["TypeID"]) in (0, 5):
            c = ct.get(n(r["ContentTuningID"]))
            lvl = n(c["MinLevelSquish"]) if c else 0
            e = lfg_level.setdefault(mid, {"levels": set(), "wings": []})
            if lvl:
                e["levels"].add(lvl)
            if r["Name_lang"] in WINGS:
                e["wings"].append(r["Name_lang"])
    instance_ids = {m for m in lfg_level if n(maps[m]["InstanceType"]) in KIND} | EXTRA_INSTANCES
    instance_ids |= {m for m, r in maps.items() if n(r["InstanceType"]) == 3 and (r["PvpShortDescription_lang"] or r["MapDescription0_lang"])
                     and "Winter" not in r["MapName_lang"]}

    players = defaultdict(int)
    for r in rows("MapDifficulty"):
        players[n(r["MapID"])] = max(players[n(r["MapID"])], n(r["MaxPlayers"]))

    encounters = defaultdict(list)
    for r in rows("DungeonEncounter"):
        encounters[n(r["MapID"])].append((n(r["DifficultyID"]), n(r["OrderIndex"]), n(r["ID"]), r["Name_lang"]))

    def bosses_for(mid):
        enc = encounters.get(mid, [])
        normal = [e for e in enc if e[0] in (0, 1)] or enc
        seen, out = set(), []
        for _, _, _, name in sorted(normal, key=lambda e: (e[1], e[2])):
            if name not in seen:
                seen.add(name)
                out.append(name)
        return out

    # ----- Classic loot + entrances from CMaNGOS
    npc_to_enc = defaultdict(set)  # creature name -> encounter names it belongs to
    for m in instance_ids:
        for b in bosses_for(m):
            for npc in ENCOUNTER_NPCS.get(b, [b]):
                npc_to_enc[npc.lower()].add(b.lower())
    boss_loot, boss_level, boss_npc, entrances = {}, {}, {}, {}
    dumps = sorted(glob.glob(os.path.join(RAW, "cmangos", "*.sql.gz")))
    if dumps:
        print(f"Reading boss loot from {os.path.basename(dumps[-1])} ...")
        sql = gzip.open(dumps[-1], "rt", encoding="utf-8", errors="replace").read()
        refs = resolve(cm.table(sql, "reference_loot_template"), {})
        loot = resolve(cm.table(sql, "creature_loot_template"), refs)
        for c in cm.table(sql, "creature_template"):
            name = (c.get("Name") or "").lower()
            lid = cm.iv(c, "LootId")
            for enc in npc_to_enc.get(name, ()) if lid in loot else ():
                cur = boss_loot.setdefault(enc, {})
                for item, chance in loot[lid].items():
                    cur[item] = max(cur.get(item, 0), chance)
                boss_level[enc] = max(boss_level.get(enc, 0), cm.iv(c, "MaxLevel"))
                boss_npc.setdefault(enc, cm.iv(c, "Entry"))
        for t in cm.table(sql, "instance_template"):  # the corpse-run entrance of each instance
            m, x, y = cm.iv(t, "map"), fnum(t.get("ghostEntranceX")), fnum(t.get("ghostEntranceY"))
            if m in instance_ids and (x or y):
                entrances[m] = (cm.iv(t, "ghostEntranceMap"), x, y)
        trig = {n(r["ID"]): r for r in rows("AreaTrigger")}
        for t in cm.table(sql, "areatrigger_teleport"):
            tm, tid = cm.iv(t, "target_map"), cm.iv(t, "id")
            r = trig.get(tid)
            if tm in instance_ids and r and n(r["ContinentID"]) != tm and tm not in entrances:
                entrances[tm] = (n(r["ContinentID"]), n(r["Pos_0"], float), n(r["Pos_1"], float))
    for p in rows("AreaPOI"):  # a few entrances are also map POIs
        for m in instance_ids:
            if p["Name_lang"] == maps[m]["MapName_lang"] and m not in entrances:
                entrances[m] = (n(p["ContinentID"]), n(p["Pos_0"], float), n(p["Pos_1"], float))

    gpath = os.path.join(RAW, "npc_givers.json")
    givers = json.load(open(gpath, encoding="utf-8")) if os.path.exists(gpath) else {}
    npath = os.path.join(SITE, "data", "npcs", "index.json")
    npc_pages = {r[0] for r in json.load(open(npath, encoding="utf-8"))} if os.path.exists(npath) else set()
    item_index = {}
    ipath = os.path.join(SITE, "data", "items", "index.json")
    if os.path.exists(ipath):
        with open(ipath, encoding="utf-8") as fh:
            item_index = {r[0]: r for r in json.load(fh)}

    # ----- assemble
    index, details = [], {}
    ui_by_map_name = {uimaps[u]["Name_lang"]: u for u in uimaps}
    entrance_pins = defaultdict(list)

    for mid in sorted(instance_ids):
        m = maps[mid]
        kind = KIND[n(m["InstanceType"])]
        key = f"i{mid}"
        name = m["MapName_lang"]
        d = {"key": key, "name": name, "kind": kind, "mapId": mid}
        lv = lfg_level.get(mid, {})
        if lv.get("levels"):
            d["level"] = sorted(lv["levels"])
        elif kind == "raid":
            d["level"] = [60]
        if lv.get("wings"):
            d["wings"] = lv["wings"]
        if players.get(mid) and kind != "battleground":
            d["players"] = players[mid]
        elif n(m["MaxPlayers"]) and kind != "battleground":
            d["players"] = n(m["MaxPlayers"])
        area = areas.get(n(m["AreaTableID"]))
        qnames = [name] + ([area["AreaName_lang"]] if area else []) + QUEST_ZONE_ALIAS.get(mid, [])
        d.update(quest_info(list(dict.fromkeys(qnames))))
        desc = [t for t in (m["MapDescription0_lang"], m["MapDescription1_lang"]) if t]
        if desc:
            d["desc"] = desc[0] if len(set(desc)) == 1 else desc
        if m["PvpShortDescription_lang"]:
            d["objective"] = m["PvpShortDescription_lang"]
        ent_img = None
        if mid in entrances:
            cont, x, y = entrances[mid]
            if cont in instance_ids:
                d["inside"] = [f"i{cont}", maps[cont]["MapName_lang"]]
            else:
                z = by_name.get(ENTRANCE_ZONE.get(mid)) or zone_at(cont, x, y)
                pos = z and ui_pos(z, cont, x, y)
                if pos:
                    ent_img = image_for(z)
                    d["entrance"] = [f"z{z}", uimaps[z]["Name_lang"], *pos]
                    entrance_pins[z].append([name, *pos, kind, key])
        bosses = []
        for b in bosses_for(mid):
            e = {"name": b}
            if boss_npc.get(b.lower()) in npc_pages:
                e["npc"] = boss_npc[b.lower()]
            if boss_level.get(b.lower()):
                e["level"] = boss_level[b.lower()]
            # skip the tiny shares that come from Classic's shared "world drop" tables
            items = [(i, c) for i, c in boss_loot.get(b.lower(), {}).items()
                     if i in item_index and (c >= 1 or (item_index[i][2] >= 4 and c >= 0.3))]
            items.sort(key=lambda ic: (-item_index[ic[0]][2], -ic[1]))
            if items:
                e["loot"] = [[i, round(c, 1)] for i, c in items[:40]]
            bosses.append(e)
        if bosses:
            d["bosses"] = bosses
        ui = ui_by_map_name.get(name)
        img = image_for(ui) if ui and n(uimaps[ui]["Type"]) == 6 else None
        if img:
            d["image"] = img
            d["pins"] = pois.get(ui, [])
        details[key] = d
        index.append([key, name, kind, (d.get("level") or [0])[0], d.get("players", 0),
                      d.get("entrance", [None, d.get("inside", [None, ""])[1]])[1],
                      img["thumb"] if img else ent_img["thumb"] if ent_img else "", 0 if img else 1])

    continents = {}
    for u in sorted(u for u, r in uimaps.items() if n(r["Type"]) == 2 and assigns.get(u)):
        continents.setdefault(uimaps[u]["Name_lang"], u)  # the client has two copies of each; keep the first
    for u in sorted(zone_ids | set(continents.values())):
        r = uimaps[u]
        if n(r["Type"]) == 6:
            continue
        name = r["Name_lang"]
        kind = "continent" if n(r["Type"]) == 2 else "city" if name in CITIES else "zone"
        key = f"z{u}"
        img = image_for(u)
        if kind == "continent" and not img:
            continue
        parent = uimaps.get(n(r["ParentUiMapID"]))
        d = {"key": key, "name": name, "kind": kind}
        if parent and n(parent["Type"]) == 2:
            d["continent"] = [f"z{n(parent['ID'])}", parent["Name_lang"]]
        area_id = next((a["area"] for a in assigns[u] if a["area"]), 0)
        area = areas.get(area_id)
        if area:
            fm = n(area["FactionGroupMask"])
            d["faction"] = "Alliance" if fm == 2 else "Horde" if fm == 4 else "Contested"
            subs = sorted({a["AreaName_lang"] for a in areas.values() if n(a["ParentAreaID"]) == area_id and a["AreaName_lang"]
                           and not re.search(r"not used|unused|\btest\b|\[ph\]|deprecated", a["AreaName_lang"], re.I)})
            if subs:
                d["subzones"] = subs
        d.update(quest_info([name]))
        if img:
            d["image"] = img
            d["pins"] = pois.get(u, []) + entrance_pins.get(u, [])
            if givers.get(key):
                d["givers"] = givers[key]  # [npcId, name, x, y, questCount, reaction] from import_npcs.py
        if kind == "continent":
            # label each zone at the centre of its area on the continent map
            labels = []
            for z in zone_ids:
                for a in assigns[z]:
                    if assigns[u] and a["map"] == assigns[u][0]["map"]:
                        x0, y0, _, x1, y1, _ = a["reg"]
                        pos = ui_pos(u, a["map"], (x0 + x1) / 2, (y0 + y1) / 2)
                        if pos and 0 < pos[0] < 100 and 0 < pos[1] < 100:
                            labels.append([uimaps[z]["Name_lang"], *pos, "zone", f"z{z}"])
                        break
            d["pins"] = labels
            d["zones"] = sorted(lb[0] for lb in labels)
        inst = [[details[k]["key"], details[k]["name"], details[k]["kind"]] for k in details
                if details[k].get("entrance", [None])[0] == key]
        if inst:
            d["instances"] = inst
        details[key] = d
        index.append([key, name, kind, (d.get("questLevels") or [0])[0], 0, d.get("continent", [None, ""])[1], img["thumb"] if img else "",
                      d.get("faction", ""), d.get("questLevels", [0, 0])[1]])

    # zones -> the instances inside them; instances list their zone's quest levels for context
    for key, d in details.items():
        with open(os.path.join(out_dir, f"{key}.json"), "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(out_dir, "index.json"), "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, separators=(",", ":"))
    # every boss drop in one list for the loot finder: [itemId, instanceKey, bossName, chance]
    loot = [[i, key, b["name"], c] for key, d in details.items() for b in d.get("bosses", []) for i, c in b.get("loot", [])]
    with open(os.path.join(out_dir, "loot.json"), "w", encoding="utf-8") as fh:
        json.dump(loot, fh, ensure_ascii=False, separators=(",", ":"))
    counts = defaultdict(int)
    for r in index:
        counts[r[2]] += 1
    print("Maps:", dict(counts), f"- with art: {sum(1 for r in index if r[6])}, bosses with loot: "
          f"{sum(1 for d in details.values() for b in d.get('bosses', []) if b.get('loot'))}")


if __name__ == "__main__":
    main()
    import datastamp  # tells the website its cached data files are out of date
    datastamp.touch()
