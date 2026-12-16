"""
Marks site/data as changed: sets meta.json "dataVersion" to the current time.

The website appends it to every data URL (?v=...), so visitors' browsers fetch fresh files after any
importer runs instead of mixing cached old files with new ones. Every importer calls touch() at the end.
"""
import datetime
import json
import os

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site", "data")


def touch(data_dir=DATA):
    path = os.path.join(data_dir, "meta.json")
    meta = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            meta = json.load(fh)
    meta["dataVersion"] = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, separators=(",", ":"))
