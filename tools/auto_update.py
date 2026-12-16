#!/usr/bin/env python3
"""
Check for new WoW: Forever data and rebuild the site when something changed.

    python tools/auto_update.py --check        # only report what's new (exit 10 if an update is available)
    python tools/auto_update.py                # update if needed
    python tools/auto_update.py --force        # rebuild even if nothing changed
    python tools/auto_update.py --hotfixes     # also refresh server item hotfixes (slow: hours)
    python tools/auto_update.py --no-locales   # English only (faster)

Watches two sources:
  - the newest Forever client build on wago.tools (product "wowf")  -> raw/*.csv, hotfixes, locales
  - the newest QuestieDB release that has a Forever zip (GitHub)     -> raw/questiedb/forever.zip
(The CMaNGOS Classic dump is a fixed 1.12 file and isn't checked.)

How an update runs, so a bad download never leaves the site half-built:
  1. download everything into a temp folder and sanity-check it (nothing in raw/ or site/ is touched yet)
  2. back up the raw inputs and site/data into backups/<timestamp>/ (the newest KEEP backups are kept)
  3. copy the new files in and run the importers in README order
  4. if any step fails, restore the backup and exit 1; otherwise record what was applied in raw/update_state.json

Run it from cron / Task Scheduler / a systemd timer, e.g. every 6 hours. Only one run at a time
(raw/update.lock). Exit codes: 0 up to date or updated, 1 failed (data restored), 10 update available (--check).
Standard library only. Set GITHUB_TOKEN to lift GitHub's anonymous rate limit.
"""
import argparse
import datetime
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
SITE_DATA = os.path.join(ROOT, "site", "data")
TOOLS = os.path.join(ROOT, "tools")
BACKUPS = os.path.join(ROOT, "backups")
STATE = os.path.join(RAW, "update_state.json")
LOCK = os.path.join(RAW, "update.lock")
KEEP = 3
LOCALES = ["deDE", "frFR", "esES", "esMX", "ptBR", "ruRU"]
# tables wago.tools may not offer for every build: keep the old file when they're missing
OPTIONAL_TABLES = {"UiMapLink", "WorldMapArea"}
# raw/*.csv files that importers generate rather than wago.tools
GENERATED = {"quests"}
UA = {"User-Agent": "forever-codex-updater"}


def log(msg):
    print(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def http(url, retries=4, binary=False, timeout=120):
    headers = dict(UA)
    if "api.github.com" in url and os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
                data = r.read()
            return data if binary else data.decode("utf-8")
        except Exception as e:  # noqa: BLE001
            if attempt == retries - 1:
                raise
            time.sleep(5 * (attempt + 1))
            log(f"  retrying {url}: {e}")


def build_key(v):
    return tuple(int(x) for x in v.split("."))


def latest_forever_build():
    builds = json.loads(http("https://wago.tools/api/builds"))["wowf"]
    return max((b["version"] for b in builds), key=build_key)


def latest_questiedb():
    """(tag, version, zip url) of the newest release that has a Forever zip."""
    for rel in json.loads(http("https://api.github.com/repos/Questie/QuestieDB/releases?per_page=15")):
        if rel.get("prerelease") or rel.get("draft"):
            continue
        for a in rel["assets"]:
            if a["name"].endswith("-Forever.zip"):
                return rel["tag_name"], rel["tag_name"].lstrip("v"), a["browser_download_url"]
    raise RuntimeError("no QuestieDB release with a Forever zip found")


def load_state():
    if os.path.exists(STATE):
        return json.load(open(STATE, encoding="utf-8"))
    state = {}
    try:  # first run: take what the site was last built from
        meta = json.load(open(os.path.join(SITE_DATA, "meta.json"), encoding="utf-8"))
        state["build"] = meta.get("build")
        state["questie"] = (meta.get("questMeta") or {}).get("version")
    except Exception:  # noqa: BLE001
        pass
    return state


def save_state(state):
    json.dump(state, open(STATE, "w", encoding="utf-8"), indent=2)


def run(*args):
    log("$ " + " ".join(args))
    r = subprocess.run([sys.executable, os.path.join(TOOLS, args[0]), *args[1:]], cwd=ROOT)
    if r.returncode:
        raise RuntimeError(f"{args[0]} exited with {r.returncode}")


def download(build, questie_url, tmp, tables):
    """Fetch new inputs into tmp; raise if anything required is missing or looks wrong."""
    if questie_url:
        log("downloading QuestieDB Forever zip")
        data = http(questie_url, binary=True, timeout=300)
        if len(data) < 1_000_000 or data[:2] != b"PK":
            raise RuntimeError("QuestieDB download isn't a valid zip")
        os.makedirs(os.path.join(tmp, "questiedb"))
        open(os.path.join(tmp, "questiedb", "forever.zip"), "wb").write(data)
    if build:
        log(f"downloading {len(tables)} client tables for build {build}")
        os.makedirs(os.path.join(tmp, "csv"))
        for i, t in enumerate(tables, 1):
            try:
                body = http(f"https://wago.tools/db2/{t}/csv?build={build}", binary=True)
            except Exception as e:  # noqa: BLE001
                if t in OPTIONAL_TABLES:
                    log(f"  {t}: not available for this build, keeping the old file")
                    continue
                raise RuntimeError(f"table {t}: {e}")
            old = os.path.join(RAW, t + ".csv")
            if len(body) < 100 or (os.path.exists(old) and len(body) < 0.5 * os.path.getsize(old)):
                raise RuntimeError(f"table {t} looks truncated ({len(body):,} bytes)")
            open(os.path.join(tmp, "csv", t + ".csv"), "wb").write(body)
            if i % 20 == 0:
                log(f"  {i}/{len(tables)} tables")
            time.sleep(0.5)


def backup(stamp, tables_changed):
    dest = os.path.join(BACKUPS, stamp)
    os.makedirs(dest)
    for rel in ["questiedb/forever.zip", "quests.csv", "quests_meta.json", "hotfix_ItemSparse.json", "item_names_en.json",
                "item_sources.json", "npc_givers.json", "update_state.json", *[f"{t}.csv" for t in tables_changed]]:
        src = os.path.join(RAW, rel)
        if os.path.exists(src):
            os.makedirs(os.path.dirname(os.path.join(dest, "raw", rel)), exist_ok=True)
            shutil.copy2(src, os.path.join(dest, "raw", rel))
    if os.path.exists(SITE_DATA):
        shutil.copytree(SITE_DATA, os.path.join(dest, "site_data"))
    for name in sorted(os.listdir(BACKUPS))[:-KEEP]:
        shutil.rmtree(os.path.join(BACKUPS, name), ignore_errors=True)
    return dest


def restore(dest):
    log(f"restoring backup {dest}")
    raw_b = os.path.join(dest, "raw")
    if os.path.isdir(raw_b):
        for root, _, files in os.walk(raw_b):
            for f in files:
                src = os.path.join(root, f)
                tgt = os.path.join(RAW, os.path.relpath(src, raw_b))
                os.makedirs(os.path.dirname(tgt), exist_ok=True)
                shutil.copy2(src, tgt)
    sd = os.path.join(dest, "site_data")
    if os.path.isdir(sd):
        shutil.rmtree(SITE_DATA, ignore_errors=True)
        shutil.copytree(sd, SITE_DATA)


def apply_update(a, build, questie, state):
    tables = sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(RAW, "*.csv"))
                    if os.path.basename(p)[:-4] not in GENERATED)
    tmp = tempfile.mkdtemp(prefix="forever_update_")
    try:
        download(build, questie[2] if questie else None, tmp, tables)
        os.makedirs(BACKUPS, exist_ok=True)
        got = [os.path.basename(p)[:-4] for p in glob.glob(os.path.join(tmp, "csv", "*.csv"))]
        dest = backup(datetime.datetime.now().strftime("%Y%m%d-%H%M%S"), got)
        log(f"backup saved to {dest}")
        try:
            for p in glob.glob(os.path.join(tmp, "csv", "*.csv")):
                shutil.copy2(p, os.path.join(RAW, os.path.basename(p)))
            if questie:
                shutil.copy2(os.path.join(tmp, "questiedb", "forever.zip"), os.path.join(RAW, "questiedb", "forever.zip"))
            b = build or state.get("build")
            run("import_questiedb_quests.py")
            if a.hotfixes:
                run("fetch_hotfixes.py", "ItemSparse", b)
            run("english_item_names.py")
            run("import_item_sources.py")
            run("import_db2.py", "--build", b)
            run("import_npcs.py")
            run("import_maps.py")
            run("import_extras.py")
            run("diff_classic.py")
            if a.locales:
                for l in LOCALES:
                    run("fetch_locale.py", l, b)
                    run("import_db2.py", "--build", b, "--locale", l)
                    run("import_locale.py", l)
        except Exception:
            restore(dest)
            raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="only report, change nothing")
    ap.add_argument("--force", action="store_true", help="rebuild even if nothing is new")
    ap.add_argument("--hotfixes", action="store_true", help="also refresh item hotfixes (takes hours)")
    ap.add_argument("--no-locales", dest="locales", action="store_false", help="skip the six translations")
    a = ap.parse_args()

    state = load_state()
    try:
        build = latest_forever_build()
        qtag, qver, qurl = latest_questiedb()
    except Exception as e:  # noqa: BLE001
        log(f"couldn't check for updates: {e}")
        return 1
    new_build = build != state.get("build")
    new_questie = qver != state.get("questie")
    log(f"Forever client: {state.get('build')} -> {build}{'  (new)' if new_build else ''}")
    log(f"QuestieDB:      {state.get('questie')} -> {qver}{'  (new)' if new_questie else ''}")
    if not (new_build or new_questie or a.force):
        log("up to date")
        return 0
    if a.check:
        log("update available")
        return 10

    if os.path.exists(LOCK) and time.time() - os.path.getmtime(LOCK) < 12 * 3600:
        log("another update is running (raw/update.lock); exiting")
        return 0
    open(LOCK, "w").write(str(os.getpid()))
    try:
        apply_update(a, build if (new_build or a.force) else None,
                     (qtag, qver, qurl) if (new_questie or a.force) else None, state)
    except Exception as e:  # noqa: BLE001
        log(f"UPDATE FAILED, previous data restored: {e}")
        return 1
    finally:
        if os.path.exists(LOCK):
            os.remove(LOCK)
    state.update(build=build, questie=qver, updated=datetime.datetime.now().isoformat(timespec="seconds"))
    if a.hotfixes:
        state["hotfixes_build"] = build
    save_state(state)
    log(f"updated to Forever {build}, QuestieDB {qver}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
