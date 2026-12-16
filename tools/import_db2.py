#!/usr/bin/env python3
"""
Build the website's JSON data from WoW client DB2 tables exported as CSV
(for example from wago.tools, product "wowf").

Usage:
    python tools/import_db2.py                      # reads raw/, writes site/data/
    python tools/import_db2.py --raw path/to/csvs --build 1.15.x.12345
    python tools/import_db2.py --inspect ItemSparse  # print the columns of one table

Column names differ slightly between client builds, so every field is looked up
under several candidate names. Anything that can't be found is skipped and
reported at the end instead of crashing.
"""
import argparse
import csv
import datetime
import json
import math
import os
import re
import shutil
import sys
from collections import Counter, defaultdict
from itertools import permutations

csv.field_size_limit(2**31 - 1)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# --------------------------------------------------------------------------- #
# CSV loading helpers
# --------------------------------------------------------------------------- #
def norm(header):
    header = header.strip().lstrip("﻿")
    header = re.sub(r"\[(\d+)\]", r"_\1", header)
    return header.lower()


class Raw:
    def __init__(self, folder, locale=""):
        self.folder = folder
        self.locale = locale  # e.g. "deDE": text columns come from raw/<locale>/<Table>.csv (tools/fetch_locale.py)
        self.files = {}
        if not os.path.isdir(folder):
            sys.exit(f"ERROR: raw data folder not found: {folder}")
        for f in sorted(os.listdir(folder), key=lambda f: os.path.getmtime(os.path.join(folder, f))):
            if f.lower().endswith(".csv"):
                # "ItemSparse.csv" or "ItemSparse.1.15.8.12345.csv" -> "itemsparse"
                self.files[f.split(".")[0].lower()] = os.path.join(folder, f)
        self.loaded, self.missing = [], []

    def has(self, name):
        return name.lower() in self.files

    def table(self, name, required=False):
        path = self.files.get(name.lower())
        if not path:
            self.missing.append(name)
            if required:
                sys.exit(f"ERROR: {name}.csv is required but was not found in {self.folder}")
            return []
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            header = [norm(h) for h in next(reader)]
            rows = [dict(zip(header, r)) for r in reader]
        note = self.merge_hotfixes(name, header, rows)
        if self.locale:
            note += self.merge_locale(name, rows)
        self.loaded.append(f"{name} ({len(rows):,} rows{note})")
        return rows

    def merge_locale(self, name, rows):
        """Replace the *_lang text columns with the translated table, matched by ID. Numbers stay English-run
        identical, so tools/import_locale.py can compare both outputs field by field."""
        path = os.path.join(self.folder, self.locale, f"{name}.csv")
        if not os.path.exists(path):
            return ""
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            header = [norm(h) for h in next(reader)]
            tr = {r.get("id"): r for r in (dict(zip(header, x)) for x in reader)}
        hits = 0
        for row in rows:
            t = tr.get(row.get("id"))
            if not t:
                continue
            hits += 1
            for k, v in t.items():
                if k.endswith("_lang") and v and k in row:
                    row[k] = v
        return f", {hits:,} translated ({self.locale})"

    def merge_hotfixes(self, name, header, rows):
        """Add/replace rows from raw/hotfix_<Table>.json (see tools/fetch_hotfixes.py). Server hotfixes
        carry thousands of Forever items that aren't in the client files at all."""
        path = os.path.join(self.folder, f"hotfix_{name}.json")
        if not os.path.exists(path):
            return ""
        with open(path, encoding="utf-8") as fh:
            hot = json.load(fh)
        by_id = {r.get("id"): i for i, r in enumerate(rows)}
        added = replaced = skipped = 0
        english = {}
        en_path = os.path.join(self.folder, "item_names_en.json")
        if name.lower() == "itemsparse" and os.path.exists(en_path):
            with open(en_path, encoding="utf-8") as fh:
                english = json.load(fh)  # tools/english_item_names.py

        def flat(values):
            for v in values:
                if isinstance(v, list):
                    yield from flat(v)
                else:
                    yield "" if v is None else str(v)

        for rid, e in hot.items():
            vals = list(flat(e["row"]))
            if len(vals) != len(header):
                skipped += 1
                continue
            row = dict(zip(header, vals))
            row["id"] = rid
            if rid in by_id:
                old = rows[by_id[rid]]
                if e["locale"] != "enUS":  # keep English text from the client file
                    row.update({k: v for k, v in old.items() if k.endswith("_lang")})
                rows[by_id[rid]] = row
                replaced += 1
            else:
                if e["locale"] != "enUS":
                    en = english.get(rid)
                    if not en:  # no English name anywhere: leave it out rather than show it in Spanish
                        skipped += 1
                        continue
                    for k in row:
                        if k.endswith("_lang"):
                            row[k] = ""
                    row["display_lang"] = en["name"]
                    row["description_lang"] = en.get("desc", "")
                rows.append(row)
                added += 1
        return f", +{added:,} from hotfixes, {replaced:,} hotfixed" + (f", {skipped:,} skipped (no English name or column mismatch)" if skipped else "")


def g(row, *names, default=""):
    for n in names:
        v = row.get(n.lower())
        if v not in (None, ""):
            return v
    return default


def num(row, *names, default=0):
    v = g(row, *names, default=None)
    if v is None:
        return default
    try:
        f = float(v)
    except ValueError:
        return default
    return int(f) if f.is_integer() else f


def by_id(rows, key="id"):
    return {num(r, key): r for r in rows}


# --------------------------------------------------------------------------- #
# Spell description token resolver ($s1, $d, $o1, ${...} etc.)
# --------------------------------------------------------------------------- #
def fmt_num(x):
    x = abs(x)
    if abs(x - round(x)) < 1e-6:
        return str(int(round(x)))
    return f"{x:.1f}".rstrip("0").rstrip(".")


# Words the spell-text resolver inserts itself; --locale switches them to the client's wording.
WORDS = {"": {"to": "to", "cancel": "until cancelled", "sec": "sec", "min": "min", "hrs": "hrs", "days": "days"},
         # from the client's GlobalStrings (INT_SPELL_POINTS_SPREAD_TEMPLATE, SPELL_DURATION_UNTIL_CANCELLED, INT_SPELL_DURATION_*)
         "deDE": {"to": "bis", "cancel": "bis abgebrochen", "sec": "Sek.", "min": "Min.", "hrs": "Std.", "days": "Tage"},
         "frFR": {"to": "à", "cancel": "jusqu’à annulation", "sec": "s", "min": "min", "hrs": "h", "days": "jours"},
         "esES": {"to": "a", "cancel": "hasta que se cancele", "sec": "s", "min": "min", "hrs": "h", "days": "días"},
         "esMX": {"to": "a", "cancel": "hasta que se cancela", "sec": "s", "min": "min", "hrs": "h", "days": "días"},
         "ptBR": {"to": "a", "cancel": "até ser cancelado", "sec": "s", "min": "min", "hrs": "h", "days": "dias"},
         "ruRU": {"to": "-", "cancel": "до отмены", "sec": "сек.", "min": "мин.", "hrs": "ч", "days": "д."}}
W = WORDS[""]


def fmt_dur(ms):
    if ms is None or ms <= 0:
        return W["cancel"]
    s = ms / 1000
    if s < 60:
        return f"{fmt_num(s)} {W['sec']}"
    if s < 3600:
        return f"{fmt_num(s / 60)} {W['min']}"
    if s < 86400:
        return f"{fmt_num(s / 3600)} {W['hrs']}"
    return f"{fmt_num(s / 86400)} {W['days']}"


def curve_value(points, x):
    """Piecewise-linear lookup in sorted [(x, y)] points, clamped at the ends."""
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0) if x1 != x0 else y1
    return points[-1][1]


TOKEN = re.compile(r"\$(\d+)?([a-zA-Z])(\d)?")
SAFE_EXPR = re.compile(r"^[\d\s.+\-*/(),<>=]+$")
MAX_LEVEL = 60  # level-scaled spell text is shown at the level cap
EXPR_FUNCS = {
    "max": max, "min": min, "floor": math.floor, "ceil": math.ceil, "abs": abs,
    "cond": lambda c, a, b=0: a if c else b, "gt": lambda a, b: a > b, "lt": lambda a, b: a < b,
    "gte": lambda a, b: a >= b, "lte": lambda a, b: a <= b, "eq": lambda a, b: a == b,
}


class SpellData:
    def __init__(self, raw):
        self.names = {}
        self.text = {}
        for r in raw.table("SpellName", required=True):
            self.names[num(r, "id")] = g(r, "Name_lang", "Name")
        for r in raw.table("Spell"):
            self.text[num(r, "id")] = r
        self.misc = {}
        for r in raw.table("SpellMisc"):
            self.misc.setdefault(num(r, "SpellID"), r)
        self.effects = defaultdict(dict)
        for r in raw.table("SpellEffect"):
            self.effects[num(r, "SpellID")][num(r, "EffectIndex")] = r
        self.cast = {num(r, "id"): num(r, "Base") for r in raw.table("SpellCastTimes")}
        self.dur = {num(r, "id"): num(r, "Duration") for r in raw.table("SpellDuration")}
        self.range = {num(r, "id"): num(r, "RangeMax_0", "RangeMax") for r in raw.table("SpellRange")}
        self.radius = {num(r, "id"): num(r, "Radius") for r in raw.table("SpellRadius")}
        self.cooldown = {num(r, "SpellID"): r for r in raw.table("SpellCooldowns")}
        self.power = {}
        for r in raw.table("SpellPower"):
            self.power.setdefault(num(r, "SpellID"), r)
        self.levels = {num(r, "SpellID"): r for r in raw.table("SpellLevels")}
        self.aura_opts = {num(r, "SpellID"): r for r in raw.table("SpellAuraOptions")}
        self._rank_sid, self._rank = None, 1
        self.rank_curves = {}  # spellID -> {effectIndex: [(rank, value), ...]}, filled by build_trait_talents
        self.max_targets = {}
        for r in raw.table("SpellTargetRestrictions"):
            if num(r, "MaxTargets"):
                self.max_targets.setdefault(num(r, "SpellID"), num(r, "MaxTargets"))
        var_sets = {}
        for r in raw.table("SpellDescriptionVariables"):
            vs = {}
            for m in re.finditer(r"\$(\w+)=(.*?)(?=\n\s*\$\w+=|\Z)", g(r, "Variables"), re.S):
                vs[m.group(1).lower()] = m.group(2).strip()
            var_sets[num(r, "id")] = vs
        self.desc_vars = {}
        for r in raw.table("SpellXDescriptionVariables"):
            self.desc_vars[num(r, "SpellID")] = var_sets.get(num(r, "SpellDescriptionVariablesID"), {})
        self.unresolved = 0

    # ---- raw numbers ----
    def eff(self, sid, i):
        return self.effects.get(sid, {}).get(i - 1)

    def duration_ms(self, sid):
        m = self.misc.get(sid)
        return self.dur.get(num(m, "DurationIndex"), 0) if m else 0

    def value(self, sid, i):
        e = self.eff(sid, i)
        if not e:
            return None
        bp = float(num(e, "EffectBasePointsF", "EffectBasePoints"))
        if sid == self._rank_sid:  # multi-rank trait talents: per-rank value from TraitDefinitionEffectPoints curves
            pts = self.rank_curves.get(sid, {}).get(i - 1)
            if pts:
                bp = curve_value(pts, self._rank)
        var = float(num(e, "Variance"))
        if var > 0:
            # modern clients: base value +/- variance/2, e.g. Fireball 18 +/-22% = 14 to 22
            return (math.floor(bp * (1 - var / 2) + 1e-3), math.floor(bp * (1 + var / 2) + 1e-3))
        ds = int(num(e, "EffectDieSides"))
        if ds <= 0:
            return (bp, bp)
        if ds == 1:
            return (bp + 1, bp + 1)
        return (bp + 1, bp + ds)

    def numeric(self, sid, letter, i):
        """Return (low, high) for a token, or None if unknown."""
        i = i or 1
        l = letter.lower()
        e = self.eff(sid, i)
        if l in ("s", "m", "w"):
            v = self.value(sid, i)
            if v and l == "m":
                v = (v[0], v[0])
            return v
        if l == "o":
            v = self.value(sid, i)
            if not v:
                return None
            period = num(e, "EffectAuraPeriod") if e else 0
            d = self.duration_ms(sid)
            ticks = d / period if period and d > 0 else 1
            return (v[0] * ticks, v[1] * ticks)
        if l == "t":
            return (num(e, "EffectAuraPeriod") / 1000,) * 2 if e else None
        if l == "d":
            return (self.duration_ms(sid) / 1000,) * 2
        if l == "a":
            if not e:
                return None
            idx = num(e, "EffectRadiusIndex_0", "EffectRadiusIndex") or num(e, "EffectRadiusIndex_1")
            r = self.radius.get(idx)
            return (r, r) if r is not None else None
        if l == "i":
            t = self.max_targets.get(sid)
            return (t, t) if t else None
        if l in ("h", "n", "u"):
            o = self.aura_opts.get(sid)
            if not o:
                return None
            v = num(o, {"h": "ProcChance", "n": "ProcCharges", "u": "CumulativeAura"}[l])
            return (v, v)
        if l == "x":
            return (num(e, "EffectChainTargets"),) * 2 if e else None
        if l == "e":
            return (num(e, "EffectAmplitude"),) * 2 if e else None
        if l == "q":
            return (num(e, "EffectMiscValue_0", "EffectMiscValue"),) * 2 if e else None
        if l == "b":
            return (num(e, "EffectPointsPerResource", "EffectPointsPerComboPoint"),) * 2 if e else None
        if l == "r":
            m = self.misc.get(sid)
            r = self.range.get(num(m, "RangeIndex")) if m else None
            return (r, r) if r is not None else None
        return None

    # ---- text ----
    def token_text(self, sid, letter, i):
        if letter.lower() == "d":
            return fmt_dur(self.duration_ms(sid))
        v = self.numeric(sid, letter, i)
        if v is None:
            return None
        lo, hi = v
        return fmt_num(lo) if abs(lo - hi) < 1e-6 else f"{fmt_num(lo)} {W['to']} {fmt_num(hi)}"

    def resolve(self, text, sid, rank=None):
        if not text:
            return ""
        self._rank_sid, self._rank = (sid, rank) if rank is not None else (None, 1)
        try:
            out = self._resolve(text, sid)
            # an abbreviation that ends in a dot ("12 сек.", "12 Sek.") at the end of a sentence: drop the second dot
            for w in {v for v in W.values() if v.endswith(".")}:
                out = out.replace(w + ".", w)
            return out
        except Exception:
            self.unresolved += 1
            return text
        finally:
            self._rank_sid, self._rank = None, 1

    # ---- description variables ($<name>), defined per spell in SpellDescriptionVariables ----
    def var_expr(self, sid, name, depth=0):
        raw = self.desc_vars.get(sid, {}).get(name.lower())
        if raw is None or depth > 6:
            return None
        e = self.strip_conditionals(raw.strip())
        if e.startswith("${") and e.endswith("}"):
            e = e[2:-1]
        def sub(m):
            v = self.var_expr(sid, m.group(1), depth + 1)
            return f"({v})" if v is not None else m.group(0)
        return re.sub(r"\$<(\w+)>", sub, e)

    COND = re.compile(
        r"\$\?[!]?[a-zA-Z]{0,2}\d*(?:[&|][!]?[a-zA-Z]{0,2}\d+)*\s*\[[^\[\]]*\]"
        r"(?:\s*\?[!]?[a-zA-Z]{0,2}\d*(?:[&|][!]?[a-zA-Z]{0,2}\d+)*\s*\[[^\[\]]*\])*\s*\[([^\[\]]*)\]"
    )

    def strip_conditionals(self, text):
        """$?s123[if][else] (and chains) -> the 'else' branch, i.e. the baseline text."""
        for _ in range(10):
            new = self.COND.sub(lambda m: m.group(1), text)
            if new == text:
                break
            text = new
        return text

    def _resolve(self, text, sid, depth=0):
        text = text.replace("\r\n", "\n")

        # references to other spells' text
        def ref(m):
            kind, other = m.group(1).lower(), int(m.group(2))
            if kind == "spellicon":
                return ""
            if kind == "spellname":
                return self.names.get(other, "")
            if depth > 3:
                return ""
            col = ("AuraDescription_lang", "AuraDescription") if kind == "spellaura" else ("Description_lang", "Description")
            return self._resolve(g(self.text.get(other, {}), *col), other, depth + 1)

        text = re.sub(r"\$@(spelldesc|spellname|spellicon|spellaura|spelltooltip)<?(\d+)>?", ref, text, flags=re.I)
        text = self.strip_conditionals(text)

        # $<var> inside ${...} becomes a bracketed sub-expression; elsewhere it becomes its own ${...}
        def inline_vars(m):
            return "${" + re.sub(r"\$<(\w+)>", lambda v: f"({self.var_expr(sid, v.group(1)) or v.group(0)})", m.group(1)) + "}"
        text = re.sub(r"\$\{([^{}]*)\}", inline_vars, text)
        text = re.sub(r"\$<(\w+)>", lambda v: "${" + self.var_expr(sid, v.group(1)) + "}" if self.var_expr(sid, v.group(1)) else v.group(0), text)
        text = re.sub(r"\$PL\b", str(MAX_LEVEL), text)

        def tok_num(m, factor=1.0):
            ref = int(m.group(1)) if m.group(1) else sid
            v = self.numeric(ref, m.group(2), int(m.group(3)) if m.group(3) else None)
            return None if v is None else v[0] * factor

        # ${expression}
        def expr(m):
            inner = m.group(1)
            ok = True

            def sub(t):
                nonlocal ok
                v = tok_num(t)
                if v is None:
                    ok = False
                    return "0"
                return repr(float(v))

            inner = re.sub(r"\$(" + "|".join(EXPR_FUNCS) + r")\(", r"\1(", inner, flags=re.I).lower()
            # character stats (attack power, spell power...) -> 0, giving the base value
            inner = re.sub(r"\$(apm|ap|rap|sp|spa|sph|spfi|spfr|spn|sps|spsh|ph)\b", "0", inner)
            inner = TOKEN.sub(sub, inner)
            if not ok or not SAFE_EXPR.match(re.sub(r"\b(" + "|".join(EXPR_FUNCS) + r")\(", "(", inner)):
                self.unresolved += 1
                return m.group(0)
            try:
                val = eval(inner, {"__builtins__": {}}, dict(EXPR_FUNCS))
            except Exception:
                self.unresolved += 1
                return m.group(0)
            decimals = m.group(3)
            return f"{abs(val):.{decimals}f}" if decimals else fmt_num(val)

        text = re.sub(r"\$\{([^}]*)\}(\.(\d))?", expr, text)

        # $/1000;S1   and   $*2;s1
        def scaled(m, op):
            n = float(m.group(1))
            ref = int(m.group(2)) if m.group(2) else sid
            v = self.numeric(ref, m.group(3), int(m.group(4)) if m.group(4) else None)
            if v is None:
                self.unresolved += 1
                return m.group(0)
            return fmt_num(v[0] / n if op == "/" else v[0] * n)

        text = re.sub(r"\$/(\d+);(\d+)?([a-zA-Z])(\d)?", lambda m: scaled(m, "/"), text)
        text = re.sub(r"\$\*(\d+);(\d+)?([a-zA-Z])(\d)?", lambda m: scaled(m, "*"), text)

        # plain tokens: $s1, $d, $12345s1 ...
        def plain(m):
            letter = m.group(2)
            if letter.lower() in ("l", "g"):
                return m.group(0)
            ref = int(m.group(1)) if m.group(1) else sid
            t = self.token_text(ref, letter, int(m.group(3)) if m.group(3) else None)
            if t is None:
                self.unresolved += 1
                return m.group(0)
            return t

        text = TOKEN.sub(plain, text)

        # $lsingular:plural;  -> choose by the last number before it
        def plural(m):
            before = re.findall(r"(\d+(?:\.\d+)?)", m.string[: m.start()])
            one = before and float(before[-1]) == 1
            return m.group(1) if one else m.group(2)

        text = re.sub(r"\$[lL]([^:;]*):([^;]*);", plural, text)
        text = re.sub(r"\$[gG]([^:;]*):([^;]*);", lambda m: m.group(1), text)
        return text


# --------------------------------------------------------------------------- #
# Icons
# --------------------------------------------------------------------------- #
def load_icons(raw):
    """FileDataID -> icon name, from a community listfile or ManifestInterfaceData."""
    icons = {}
    lf = os.path.join(raw.folder, "listfile.csv")
    if os.path.exists(lf):
        with open(lf, encoding="utf-8", errors="replace") as f:
            for line in f:
                fid, _, path = line.strip().partition(";")
                if path.lower().startswith("interface/icons/"):
                    icons[int(fid)] = os.path.splitext(os.path.basename(path))[0].lower()
        raw.loaded.append(f"listfile ({len(icons):,} icons)")
    elif raw.has("ManifestInterfaceData"):
        for r in raw.table("ManifestInterfaceData"):
            if "icons" in g(r, "FilePath").lower():
                icons[num(r, "id")] = os.path.splitext(g(r, "FileName"))[0].lower()
    return icons


# --------------------------------------------------------------------------- #
# Builders
# --------------------------------------------------------------------------- #
def build_spells(sd, icons):
    index, details = [], {}
    for sid, name in sd.names.items():
        if not name or INTERNAL_NAME.search(name):
            continue
        t = sd.text.get(sid, {})
        m = sd.misc.get(sid, {})
        rank = g(t, "NameSubtext_lang", "NameSubtext")
        desc = sd.resolve(g(t, "Description_lang", "Description"), sid)
        aura = sd.resolve(g(t, "AuraDescription_lang", "AuraDescription"), sid)
        icon = icons.get(num(m, "SpellIconFileDataID", "SpellIconFileDataId")) if m else None
        school = num(m, "SchoolMask", default=1) if m else 1
        d = {"name": name}
        if rank:
            d["rank"] = rank
        if desc:
            d["desc"] = desc
        if aura:
            d["aura"] = aura
        if icon:
            d["icon"] = icon
        d["school"] = school
        if m:
            cast = sd.cast.get(num(m, "CastingTimeIndex"))
            if cast:
                d["cast"] = cast
            dur = sd.duration_ms(sid)
            if dur:
                d["duration"] = dur
            rng = sd.range.get(num(m, "RangeIndex"))
            if rng:
                d["range"] = rng
        cd = sd.cooldown.get(sid)
        if cd:
            c = max(num(cd, "RecoveryTime"), num(cd, "CategoryRecoveryTime"))
            if c:
                d["cooldown"] = c
        p = sd.power.get(sid)
        if p:
            cost = num(p, "ManaCost")
            pct = num(p, "PowerCostPct", "ManaCostPercentage")
            if cost or pct:
                d["cost"] = [cost, num(p, "PowerType"), pct]
        lv = sd.levels.get(sid)
        if lv and num(lv, "SpellLevel", "BaseLevel"):
            d["level"] = num(lv, "SpellLevel", "BaseLevel")
        details[sid] = d
        index.append([sid, name, rank, school, icon or "", 1 if desc else 0])
    index.sort(key=lambda r: (r[1].lower(), r[0]))
    return index, details


TRIGGERS = {0: "Use", 1: "Equip", 2: "Chance on hit", 5: "Use", 6: "Use"}

# Internal/test entries that ship in the client but aren't real game content
INTERNAL_NAME = re.compile(
    r"\b(test|qa|dnt|dnd|unused|deprecated|debug)\b|^zz|^monster - |\[ph\]|\(old\)|\[old\]|^old |\bplaceholder\b"
    r"|^\d+ (epic|green|blue|rare|superior|uncommon|purple|white) ",  # e.g. "90 Epic Frost Belt" (internal tuning gear)
    re.I,
)

# Which RandPropPoints column an inventory type uses (stat budget by slot)
PROP_INDEX = {}
for _inv in (1, 4, 5, 7, 15, 17, 20):          # head, shirt, chest, legs, ranged, 2H, robe
    PROP_INDEX[_inv] = 0
for _inv in (3, 6, 8, 10, 12):                 # shoulder, waist, feet, hands, trinket
    PROP_INDEX[_inv] = 1
for _inv in (2, 9, 11, 14, 16, 23):            # neck, wrist, finger, shield, back, held in off-hand
    PROP_INDEX[_inv] = 2
for _inv in (13, 21, 22, 26):                  # one-hand, main hand, off hand, wand/gun
    PROP_INDEX[_inv] = 3
for _inv in (24, 25, 28):                      # ammo, thrown, relic
    PROP_INDEX[_inv] = 4

# Modern stat IDs for resistances -> our resist array order (Holy, Fire, Nature, Frost, Shadow, Arcane)
RESIST_STAT = {53: 0, 51: 1, 55: 2, 52: 3, 54: 4, 56: 5}
EXTRA_ARMOR_STAT = 50


class ItemBudget:
    """Modern clients store item stats/damage/armor as budgets scaled by item level.
    Checked against known Classic values: Lionheart Helm (18 Str, 565 armor),
    Arcanite Reaper (153-256 damage), Thunderfury (5 Agi, 8 Sta, 8/9 resists)."""

    DMG_TABLES = ["ItemDamageOneHand", "ItemDamageOneHandCaster", "ItemDamageTwoHand", "ItemDamageTwoHandCaster",
                  "ItemDamageRanged", "ItemDamageThrown", "ItemDamageWand"]

    def __init__(self, raw):
        self.rpp = by_id(raw.table("RandPropPoints"))
        self.dmg = {t: {num(r, "ItemLevel", "id"): r for r in raw.table(t)} for t in self.DMG_TABLES}
        self.armor_quality = by_id(raw.table("ItemArmorQuality"))
        self.armor_total = {num(r, "ItemLevel", "id"): r for r in raw.table("ItemArmorTotal")}
        self.armor_shield = {num(r, "ItemLevel", "id"): r for r in raw.table("ItemArmorShield")}
        self.location = by_id(raw.table("ArmorLocation"))

    def points(self, ilvl, q, inv):
        row, idx = self.rpp.get(ilvl), PROP_INDEX.get(inv)
        tier = {2: "Good", 3: "Superior", 7: "Superior", 4: "Epic", 5: "Epic", 6: "Epic"}.get(q)
        if not row or idx is None or not tier:
            return 0
        return float(num(row, f"{tier}F_{idx}", f"{tier}_{idx}"))

    def stats(self, r, ilvl, q, inv):
        pts = self.points(ilvl, q, inv)
        out = []
        for i in range(10):
            st = num(r, f"StatModifier_bonusStat_{i}", default=-1)
            pct = num(r, f"StatPercentEditor_{i}")
            if st >= 0 and pct and pts:
                v = math.floor(pts * pct / 10000 + 0.5)
                if v:
                    out.append([st, v])
        return out

    def damage(self, r, ilvl, q, inv, sub):
        delay = num(r, "ItemDelay")
        if not delay or num(r, "QualityModifier"):
            # QualityModifier changes damage in a way that couldn't be verified (e.g. Thunderfury),
            # so leave damage out rather than show wrong numbers
            return None
        caster = num(r, "Flags_1") & 0x200
        if inv in (13, 21, 22):
            t = "ItemDamageOneHandCaster" if caster else "ItemDamageOneHand"
        elif inv == 17:
            t = "ItemDamageTwoHandCaster" if caster else "ItemDamageTwoHand"
        elif inv == 26 and sub == 19:
            t = "ItemDamageWand"
        elif inv in (15, 26):
            t = "ItemDamageRanged"
        elif inv == 25:
            t = "ItemDamageThrown"
        else:
            return None
        row = self.dmg[t].get(ilvl)
        if not row:
            return None
        dps = float(num(row, f"Quality_{q}"))
        if not dps:
            return None
        avg = dps * delay / 1000
        v = float(num(r, "DmgVariance"))
        return [math.floor(avg * (1 - v / 2)), math.floor(avg * (1 + v / 2) + 0.5), num(r, "DamageType")]

    def armor(self, ilvl, q, inv, cls, sub):
        if cls != 4 or q > 6:
            return 0
        if sub == 6:  # shield
            row = self.armor_shield.get(ilvl)
            return math.floor(float(num(row, f"Quality_{q}")) + 0.5) if row else 0
        if not 1 <= sub <= 4:
            return 0
        aq, at = self.armor_quality.get(ilvl), self.armor_total.get(ilvl)
        loc = self.location.get(5 if inv == 20 else inv)
        if not (aq and at and loc):
            return 0
        total = float(num(at, ["Cloth", "Leather", "Mail", "Plate"][sub - 1]))
        mod = float(num(loc, ["Clothmodifier", "Leathermodifier", "Chainmodifier", "Platemodifier"][sub - 1]))
        return math.floor(float(num(aq, f"Qualitymod_{q}")) * total * mod + 0.5)


def build_items(raw, sd, icons):
    sparse = raw.table("ItemSparse", required=True)
    item = by_id(raw.table("Item"))
    budget = ItemBudget(raw)
    sparse = [r for r in sparse if not INTERNAL_NAME.search(g(r, "Display_lang", "Display3_lang", "Name_lang"))]

    # Item effects (Use / Equip / Chance on hit)
    effects = defaultdict(list)
    eff_rows = raw.table("ItemEffect")
    x_rows = raw.table("ItemXItemEffect") if raw.has("ItemXItemEffect") else []
    eff_parent = {}
    for r in x_rows:
        eff_parent[num(r, "ItemEffectID")] = num(r, "ItemID")
    for r in eff_rows:
        parent = num(r, "ParentItemID", "ItemID") or eff_parent.get(num(r, "id"))
        spell = num(r, "SpellID")
        if not parent or not spell or spell not in sd.names:
            continue
        trig = num(r, "TriggerType")
        t = sd.text.get(spell, {})
        text = sd.resolve(g(t, "Description_lang", "Description"), spell) or sd.names[spell]
        effects[parent].append([TRIGGERS.get(trig, "Use"), spell, text, num(r, "LegacySlotIndex", "OrderIndex")])
    for lst in effects.values():
        lst.sort(key=lambda e: e[3])
        for e in lst:
            e.pop()

    # Item sets
    sets = {}
    set_bonus = defaultdict(list)
    for r in raw.table("ItemSetSpell"):
        sp = num(r, "SpellID")
        t = sd.text.get(sp, {})
        set_bonus[num(r, "ItemSetID")].append(
            [num(r, "Threshold"), sp, sd.resolve(g(t, "Description_lang", "Description"), sp) or sd.names.get(sp, "")]
        )
    for r in raw.table("ItemSet"):
        ids = [num(r, f"ItemID_{i}") for i in range(17)]
        sets[num(r, "id")] = {"id": num(r, "id"), "name": g(r, "Name_lang", "Name"), "ids": [i for i in ids if i]}

    names = {num(r, "id"): g(r, "Display_lang", "Display3_lang", "Name_lang") for r in sparse}
    for s in sets.values():
        s["items"] = [[i, names.get(i, f"Item #{i}")] for i in s.pop("ids")]
    for sid, b in set_bonus.items():
        if sid in sets:
            sets[sid]["bonuses"] = sorted(b)

    index, details = [], {}
    for r in sparse:
        iid = num(r, "id")
        name = names.get(iid)
        if not name:
            continue
        base = item.get(iid, {})
        q = num(r, "OverallQualityID", "Quality")
        inv = num(r, "InventoryType", default=num(base, "InventoryType"))
        cls = num(base, "ClassID")
        sub = num(base, "SubclassID")
        icon = icons.get(num(base, "IconFileDataID")) or ""
        d = {
            "name": name,
            "quality": q,
            "ilvl": num(r, "ItemLevel"),
            "req": num(r, "RequiredLevel"),
            "class": cls,
            "subclass": sub,
            "inv": inv,
        }
        if icon:
            d["icon"] = icon
        stats = []
        for i in range(10):
            st = num(r, f"StatModifier_bonusStat_{i}", f"Stat_{i}", default=-1)
            v = num(r, f"ItemStatValue_{i}", f"StatModifier_bonusAmount_{i}", f"StatValue_{i}")
            if st >= 0 and v:
                stats.append([st, v])
        if not stats:  # modern format: percentages of an item-level budget
            stats = budget.stats(r, d["ilvl"], q, inv)
        armor = num(r, "Resistances_0", "Armor") or budget.armor(d["ilvl"], q, inv, cls, sub)
        res = [num(r, f"Resistances_{i}") for i in range(1, 7)]
        kept = []
        for st, v in stats:
            if st in RESIST_STAT:
                res[RESIST_STAT[st]] += v
            elif st == EXTRA_ARMOR_STAT:
                armor += v
            else:
                kept.append([st, v])
        if kept:
            d["stats"] = kept
        if armor:
            d["armor"] = armor
        if any(res):
            d["resist"] = res
        dmin = num(r, "MinDamage_0", "DamageMin_0", "ItemDamageMin_0")
        dmax = num(r, "MaxDamage_0", "DamageMax_0", "ItemDamageMax_0")
        delay = num(r, "ItemDelay")
        if dmax:
            d["dmg"] = [dmin, dmax, num(r, "DamageDamageType_0", "DamageType_0")]
        else:
            dmg = budget.damage(r, d["ilvl"], q, inv, sub)
            if dmg:
                d["dmg"] = dmg
        if delay and cls == 2:
            d["speed"] = delay
        for key, cols in {
            "bind": ("Bonding",),
            "dura": ("MaxDurability",),
            "sell": ("SellPrice",),
            "buy": ("BuyPrice",),
            "stack": ("Stackable",),
            "slots": ("ContainerSlots",),
            "skill": ("RequiredSkill",),
            "skillRank": ("RequiredSkillRank",),
            "quest": ("StartQuestID",),
            "unique": ("MaxCount",),
        }.items():
            v = num(r, *cols)
            if v:
                d[key] = v
        ac = num(r, "AllowableClass", default=-1)
        if ac not in (-1, 0) and ac & 0x7FF != 0x7FF:
            d["classes"] = ac
        desc = g(r, "Description_lang", "Description")
        if desc:
            d["desc"] = desc
        if effects.get(iid):
            d["effects"] = effects[iid]
        set_id = num(r, "ItemSet")
        if set_id in sets:
            d["set"] = sets[set_id]
        details[iid] = d
        index.append([iid, name, q, d["ilvl"], d["req"], cls, sub, inv, icon, d.get("classes", 0)])
    index.sort(key=lambda r: (r[1].lower(), r[0]))

    # "Created by": spells whose effect creates the item (Effect 24), with profession and skill from SkillLineAbility
    skill_of, skill_rows = {}, {}
    for r in raw.table("SkillLineAbility"):
        skill_of.setdefault(num(r, "Spell"), (num(r, "SkillLine"), num(r, "MinSkillLineRank"), num(r, "TrivialSkillLineRankHigh")))
        skill_rows.setdefault(num(r, "Spell"), r)
    skill_names = {num(r, "id"): g(r, "DisplayName_lang") for r in raw.table("SkillLine")}
    for sid, effs in sd.effects.items():
        if sid not in skill_of or INTERNAL_NAME.search(sd.names.get(sid, "")):
            continue
        for e in effs.values():
            iid = num(e, "EffectItemType")
            if num(e, "Effect") == 24 and iid in details:
                line, _min, grey = skill_of[sid]
                yellow = num(skill_rows.get(sid, {}), "TrivialSkillLineRankLow")
                # this client has no "required to learn" rank; store the skill-up range (yellow -> grey)
                details[iid].setdefault("created", []).append(
                    [sid, sd.names.get(sid, ""), skill_names.get(line, ""), yellow, grey])
    return index, details


def build_talents(raw, sd, icons, classes):
    tabs = raw.table("TalentTab")
    talents = raw.table("Talent")
    if not tabs or not talents:
        return [], {}
    by_tab = defaultdict(list)
    for t in talents:
        by_tab[num(t, "TabID")].append(t)

    out = defaultdict(lambda: {"tabs": []})
    for tab in tabs:
        mask = num(tab, "ClassMask")
        if not mask or num(tab, "PetTalentMask"):
            continue
        cid = next((b + 1 for b in range(32) if mask & (1 << b)), None)
        if cid not in classes:
            continue
        tlist = []
        for t in by_tab.get(num(tab, "id"), []):
            ranks = [num(t, f"SpellRank_{i}") for i in range(9)]
            ranks = [s for s in ranks if s]
            if not ranks:
                continue
            first = ranks[0]
            misc = sd.misc.get(first, {})
            entry = {
                "id": num(t, "id"),
                "row": num(t, "TierID"),
                "col": num(t, "ColumnIndex"),
                "name": sd.names.get(first, f"Talent {num(t, 'id')}"),
                "icon": icons.get(num(misc, "SpellIconFileDataID")) or "",
                "spells": ranks,
                "desc": [sd.resolve(g(sd.text.get(s, {}), "Description_lang", "Description"), s) for s in ranks],
            }
            pre = num(t, "PrereqTalent_0")
            if pre:
                # Classic stores the required rank 0-based (4 = rank 5)
                entry["prereq"] = [pre, num(t, "PrereqRank_0") + 1]
            tlist.append(entry)
        tlist.sort(key=lambda e: (e["row"], e["col"]))
        # clamp prereq ranks to the prereq talent's max rank
        maxr = {e["id"]: len(e["spells"]) for e in tlist}
        for e in tlist:
            if "prereq" in e and e["prereq"][0] in maxr:
                e["prereq"][1] = min(e["prereq"][1], maxr[e["prereq"][0]])
        out[cid]["tabs"].append(
            {"id": num(tab, "id"), "name": g(tab, "Name_lang", "Name"), "order": num(tab, "OrderIndex"), "talents": tlist}
        )
    # WoW: Forever's real trees live in the modern Trait tables; the Talent table holds old Classic trees
    trait = build_trait_talents(raw, sd, icons, classes, talents, tabs)
    if trait:
        out = trait
    index, files = [], {}
    for cid, data in sorted(out.items()):
        data["tabs"].sort(key=lambda t: t["order"])
        c = classes[cid]
        data["class"] = c["name"]
        data["classId"] = cid
        files[c["file"]] = data
        index.append({"id": cid, "name": c["name"], "file": c["file"]})
    return index, files


TRAIT_GRID = 600  # distance between talent columns/rows in TraitNode PosX/PosY


def build_trait_talents(raw, sd, icons, classes, old_talents, old_tabs):
    """Classic-style trees stored in the modern Trait system (one TraitTree per class,
    the three specs side by side as separate column bands)."""
    if not raw.has("TraitNode"):
        return None
    nodes = raw.table("TraitNode")
    entries = by_id(raw.table("TraitNodeEntry"))
    defs = by_id(raw.table("TraitDefinition"))
    edges = raw.table("TraitEdge")
    n2e = defaultdict(list)
    for r in sorted(raw.table("TraitNodeXTraitNodeEntry"), key=lambda r: num(r, "_Index")):
        n2e[num(r, "TraitNodeID")].append(num(r, "TraitNodeEntryID"))

    # per-rank effect values: TraitDefinitionEffectPoints -> Curve points (rank -> value)
    curve_pts = defaultdict(list)
    for p in raw.table("CurvePoint") if raw.has("TraitDefinitionEffectPoints") else []:
        curve_pts[num(p, "CurveID")].append((float(num(p, "Pos_0")), float(num(p, "Pos_1"))))
    for r in raw.table("TraitDefinitionEffectPoints"):
        d = defs.get(num(r, "TraitDefinitionID"))
        pts = sorted(curve_pts.get(num(r, "CurveID"), []))
        if d and pts and num(r, "OperationType") == 0:
            sd.rank_curves.setdefault(num(d, "SpellID"), {})[num(r, "EffectIndex")] = pts

    # Names from the old Classic tables, used only to label each tree with its class and specs
    tab_rows = {num(t, "id"): t for t in old_tabs}
    name_cls, name_tab = {}, {}
    for t in old_talents:
        tab = tab_rows.get(num(t, "TabID"))
        nm = sd.names.get(num(t, "SpellRank_0"))
        if tab and nm:
            mask = num(tab, "ClassMask")
            name_cls[nm] = next((b + 1 for b in range(32) if mask & (1 << b)), None)
            name_tab[nm] = g(tab, "Name_lang", "Name")

    by_tree = defaultdict(list)
    for n in nodes:
        by_tree[num(n, "TraitTreeID")].append(n)

    out = {}
    for tree, ns in sorted(by_tree.items()):
        if len(ns) < 45:  # pet, legacy and other small side trees (full class trees have ~50+ nodes)
            continue
        items = []
        for n in ns:
            es = [entries[e] for e in n2e.get(num(n, "id"), []) if e in entries]
            if not es:
                continue
            e = es[0]
            d = defs.get(num(e, "TraitDefinitionID"), {})
            sid = num(d, "SpellID")
            name = g(d, "OverrideName_lang") or sd.names.get(sid, "")
            if not name:
                continue
            items.append({
                "node": num(n, "id"), "x": num(n, "PosX"), "y": num(n, "PosY"), "name": name, "sid": sid,
                "ranks": max(1, num(e, "MaxRanks")),
                "desc": g(d, "OverrideDescription_lang") or g(sd.text.get(sid, {}), "Description_lang", "Description"),
                "icon": icons.get(num(d, "OverrideIcon")) or icons.get(num(sd.misc.get(sid, {}), "SpellIconFileDataID")) or "",
            })
        votes = Counter(name_cls[i["name"]] for i in items if name_cls.get(i["name"]))
        if not votes:
            print(f"  ! trait tree {tree}: couldn't tell which class it belongs to, skipped")
            continue
        cid = votes.most_common(1)[0][0]
        if cid not in classes:
            continue
        # several trees can match a class (e.g. a small 36-node side tree); keep the full class tree
        if cid in out and out[cid]["_size"] >= len(items):
            continue

        # split the canvas into spec bands wherever there's a big horizontal gap
        xs = sorted({i["x"] for i in items})
        bands = [[xs[0]]]
        for x in xs[1:]:
            if x - bands[-1][-1] <= TRAIT_GRID * 2:
                bands[-1].append(x)
            else:
                bands.append([x])
        # Nodes parked far off the visible canvas (e.g. Hunter's Lightning Reflexes at X=102800,
        # Priest's Holy Specialization at row 32) are talents the game no longer shows: drop them.
        sizes = {id(b): sum(1 for i in items if b[0] <= i["x"] <= b[-1]) for b in bands}
        dropped = [b for b in bands if sizes[id(b)] < 4]
        bands = [b for b in bands if sizes[id(b)] >= 4]
        y0 = min(i["y"] for i in items)
        def off_canvas(i):
            return any(b[0] <= i["x"] <= b[-1] for b in dropped) or (i["y"] - y0) / TRAIT_GRID > 10
        removed = [i["name"] for i in items if off_canvas(i)]
        items = [i for i in items if not off_canvas(i)]
        if removed:
            print(f"  - {classes[cid]['name']}: left out off-canvas talent(s): {', '.join(removed)}")
        if len(bands) != 3:
            print(f"  ! trait tree {tree} ({classes[cid]['name']}): found {len(bands)} spec columns instead of 3")

        # Name each band after the old Classic tree it shares most talents with, each name used once
        band_items = [[i for i in items if b[0] <= i["x"] <= b[-1]] for b in bands]
        old_names = [g(t, "Name_lang", "Name") for t in sorted(
            (t for t in old_tabs if num(t, "ClassMask") & (1 << (cid - 1))), key=lambda t: num(t, "OrderIndex"))]
        best, best_score = None, -1
        for perm in permutations(old_names, min(len(old_names), len(bands))):
            score = sum(sum(1 for i in band_items[bi] if name_tab.get(i["name"]) == n) for bi, n in enumerate(perm))
            if score > best_score:
                best, best_score = perm, score

        tabs = []
        for bi, band in enumerate(bands):
            in_band = band_items[bi]
            talents = []
            for i in in_band:
                talents.append({
                    "id": i["node"], "row": round((i["y"] - y0) / TRAIT_GRID), "col": round((i["x"] - band[0]) / TRAIT_GRID),
                    "name": i["name"], "icon": i["icon"], "spells": [i["sid"]] * i["ranks"],
                    "desc": [sd.resolve(i["desc"], i["sid"], r) for r in range(1, i["ranks"] + 1)],
                })
            if max(t["col"] for t in talents) > 3:
                print(f"  ! trait tree {tree} band {bi}: more than 4 columns")
            talents.sort(key=lambda t: (t["row"], t["col"]))
            tabs.append({"id": tree * 10 + bi, "name": best[bi] if best and bi < len(best) else f"Tree {bi + 1}",
                         "order": bi, "talents": talents})

        # prerequisite arrows: the left node must be fully learned
        maxr = {t["id"]: len(t["spells"]) for tab in tabs for t in tab["talents"]}
        by_node = {t["id"]: t for tab in tabs for t in tab["talents"]}
        for e in edges:
            left, right = num(e, "LeftTraitNodeID"), num(e, "RightTraitNodeID")
            if right in by_node and left in maxr:
                if by_node[left]["row"] > by_node[right]["row"]:
                    # stored backwards (e.g. Bestial Wrath -> Intimidation); a prerequisite always sits above
                    left, right = right, left
                by_node[right]["prereq"] = [left, maxr[left]]
        out[cid] = {"tabs": tabs, "_size": len(items)}
    for v in out.values():
        v.pop("_size")
    return out or None


DEFAULT_CLASSES = {
    1: "Warrior", 2: "Paladin", 3: "Hunter", 4: "Rogue", 5: "Priest",
    6: "Death Knight", 7: "Shaman", 8: "Mage", 9: "Warlock", 10: "Monk", 11: "Druid",
}


def load_classes(raw):
    rows = raw.table("ChrClasses")
    if rows:
        return {
            num(r, "id"): {
                "name": g(r, "Name_lang", "Name_male_lang", "Name"),
                "file": re.sub(r"[^\w-]", "", (g(r, "Filename", "FileName") or g(r, "Name_lang")).lower()),  # becomes a file name: no / or .
            }
            for r in rows
        }
    return {k: {"name": v, "file": v.lower().replace(" ", "")} for k, v in DEFAULT_CLASSES.items()}


def build_quests(raw):
    """raw/quests.csv in this project's own simple format (see README)."""
    rows = raw.table("quests")
    index, details = [], {}

    def items(s):
        out = []
        for part in filter(None, (p.strip() for p in s.split(";"))):
            iid, _, cnt = part.partition(":")
            out.append([int(iid), int(cnt or 1)])
        return out

    for r in rows:
        qid = num(r, "ID")
        name = g(r, "Name")
        if not qid or not name:
            continue
        d = {
            "name": name,
            "level": num(r, "Level"),
            "minLevel": num(r, "MinLevel"),
            "side": g(r, "Side", default="Both"),
            "zone": g(r, "Zone"),
            "category": g(r, "Category"),
            "desc": g(r, "Description").replace("\\n", "\n"),
            "objectives": g(r, "Objectives").replace("\\n", "\n"),
            "xp": num(r, "RewardXP"),
            "money": num(r, "RewardMoney"),
            "rewards": items(g(r, "RewardItems")),
            "choices": items(g(r, "ChoiceItems")),
            "required": items(g(r, "RequiredItems")),
            "kills": [[n, int(c or 1)] for n, _, c in (p.rpartition(":") for p in g(r, "Kills").split(";") if p)],
            "reputation": [[n, float(v or 0) if "." in v else int(v or 0)] for n, _, v in (p.rpartition(":") for p in g(r, "Reputation").split(";") if p)],
            "classes": num(r, "Classes"),
            "completion": g(r, "Completion").replace("\\n", "\n"),
            "source": g(r, "Source"),
            "prev": num(r, "PrevQuest"),
            "next": num(r, "NextQuest"),
            "start": g(r, "StartNPC"),
            "end": g(r, "EndNPC"),
        }
        details[qid] = {k: v for k, v in d.items() if v not in ("", 0, [], None)}
        index.append([qid, name, d["level"], d["minLevel"], d["side"], d["zone"]])
    index.sort(key=lambda r: (r[1].lower(), r[0]))
    return index, details


def add_quest_chains(quests, window=40):
    """Give every quest that is part of a chain a `chain`:
    steps (the linear run of quests around it), its position, and branches where the chain
    splits ("before": several possible prerequisites, "after": several possible follow-ups)."""
    # The explicit "next quest in chain" link wins; "quests that require this one" is only a fallback,
    # because popular prerequisites (e.g. a starting-zone intro quest) unlock many unrelated quests.
    rev_next, rev_prev = defaultdict(set), defaultdict(set)
    for q, d in quests.items():
        if d.get("next") in quests and d["next"] != q:
            rev_next[d["next"]].add(q)
        if d.get("prev") in quests and d["prev"] != q:
            rev_prev[d["prev"]].add(q)
    succ, pred = defaultdict(set), defaultdict(set)
    for q, d in quests.items():
        n, p = d.get("next"), d.get("prev")
        succ[q] = {n} if n in quests and n != q else set(rev_prev[q])
        pred[q] = {p} if p in quests and p != q else set(rev_next[q])

    def walk(start, links):
        out, seen, cur = [], {start}, start
        while len(links[cur]) == 1:
            nxt = next(iter(links[cur]))
            if nxt in seen:  # guard against loops in the data
                break
            seen.add(nxt)
            out.append(nxt)
            cur = nxt
        return out

    step = lambda q: [q, quests[q]["name"], quests[q].get("level", 0)]  # noqa: E731
    by_level = lambda qs: sorted(qs, key=lambda q: (quests[q].get("level", 0), q))  # noqa: E731
    count = 0
    for q in quests:
        if not succ[q] and not pred[q]:
            continue
        back = walk(q, pred)[::-1]
        fwd = walk(q, succ)
        steps = back + [q] + fwd
        pos = len(back)
        if len(steps) > window:  # keep a window around this quest in very long chains
            lo = max(0, min(pos - window // 2, len(steps) - window))
            steps, pos = steps[lo:lo + window], pos - lo
        chain = {"steps": [step(s) for s in steps], "pos": pos}
        first, last = steps[0], steps[-1]
        if len(pred[first]) > 1:
            chain["before"] = [step(s) for s in by_level(pred[first])][:8]
        if len(succ[last]) > 1:
            chain["after"] = [step(s) for s in by_level(succ[last])][:8]
        if len(steps) > 1 or "before" in chain or "after" in chain:
            quests[q]["chain"] = chain
            count += 1
    print(f"  quest chains: {count:,} quests are part of a chain")


def build_lookups(raw):
    out = {}
    sub = raw.table("ItemSubClass")
    cls = raw.table("ItemClass")
    if sub or cls:
        ic = {}
        for r in cls:
            ic.setdefault(str(num(r, "ClassID", "id")), {"name": g(r, "ClassName_lang", "Name_lang"), "subs": {}})
        for r in sub:
            c = ic.setdefault(str(num(r, "ClassID")), {"name": "", "subs": {}})
            c["subs"][str(num(r, "SubClassID"))] = g(r, "DisplayName_lang", "VerboseName_lang")
        out["itemclasses"] = ic
    skills = raw.table("SkillLine")
    if skills:
        out["skills"] = {str(num(r, "id")): g(r, "DisplayName_lang", "Name_lang") for r in skills}
    return out


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


TWIN_QUALITY = ["Poor", "Common", "Uncommon", "Rare", "Epic", "Legendary", "Artifact", "Heirloom"]
TWIN_STATS = {0: "Mana", 1: "Health", 3: "Agility", 4: "Strength", 5: "Intellect", 6: "Spirit", 7: "Stamina"}


def short_text(t, limit=48):
    t = t.split(". ")[0].rstrip(".")
    t = re.sub(r"^Permanently (adds|increases) ", "+", t)
    return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0] + "…"


def label_twins(items, item_index, classes):
    """Several items can share one name (class versions, Classic leftovers, re-used copies). Give each one a
    short label saying what sets it apart, store the siblings on every item page ("twins") and put the label
    in the index (column 10) so search results and lists can show it."""
    groups = defaultdict(list)
    for iid, d in items.items():
        groups[d["name"]].append(iid)

    def cls_names(mask):
        return ", ".join(c["name"] for cid, c in sorted(classes.items()) if mask & (1 << (int(cid) - 1)))

    def has_source(d):
        return bool(d.get("sources") or d.get("created"))

    candidates = [  # (what differs, how to describe one item); the first that tells the group apart wins
        (lambda d: d.get("classes") or d.get("forClasses") or 0, lambda d: cls_names(d.get("classes") or d.get("forClasses") or 0) or "Any class"),
        (lambda d: d["ilvl"], lambda d: f"item level {d['ilvl']}"),
        (lambda d: d["quality"], lambda d: TWIN_QUALITY[d["quality"]] if d["quality"] < len(TWIN_QUALITY) else ""),
        (lambda d: d.get("req", 0), lambda d: f"requires level {d['req']}" if d.get("req") else "no level requirement"),
        (lambda d: tuple(e[2] for e in d.get("effects", [])), lambda d: short_text((d.get("effects") or [["", 0, "no effect"]])[0][2])),
        (lambda d: json.dumps(d.get("stats")), lambda d: ", ".join(f"+{v} {TWIN_STATS.get(s, 'stat')}" for s, v in (d.get("stats") or [])[:2]) or "no stats"),
        (lambda d: has_source(d), lambda d: "has a known source" if has_source(d) else "no known source"),
    ]
    labels = {}
    for name, ids in groups.items():
        if len(ids) < 2:
            continue
        parts = {i: [] for i in ids}
        for key, describe in candidates:
            vals = {i: key(items[i]) for i in ids}
            if len(set(vals.values())) > 1:
                for i in ids:
                    parts[i].append(describe(items[i]))
                # stop once every item has a different combined label
                if len({tuple(p) for p in parts.values()}) == len(ids):
                    break
        for i in ids:
            lab = " · ".join(p for p in parts[i] if p) or "identical copy"
            labels[i] = lab
            items[i]["variant"] = lab
        for i in ids:
            items[i]["twins"] = [[j, labels[j]] for j in sorted(ids) if j != i]
    for r in item_index:
        r.append(labels.get(r[0], ""))


def write_chunked(out, kind, index, details):
    dump(os.path.join(out, kind, "index.json"), index)
    buckets = defaultdict(dict)
    for i, d in details.items():
        buckets[i // 1000][i] = d
    for b, d in buckets.items():
        dump(os.path.join(out, kind, f"{b}.json"), d)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", default=os.path.join(ROOT, "raw"), help="folder with the exported CSV files")
    ap.add_argument("--out", default=os.path.join(ROOT, "site", "data"), help="output folder (replaced)")
    ap.add_argument("--build", default="", help="client build label shown on the site, e.g. 1.15.8.12345")
    ap.add_argument("--sample", action="store_true", help="mark the output as placeholder sample data")
    ap.add_argument("--inspect", metavar="TABLE", help="print the columns of one table and exit")
    ap.add_argument("--locale", default="", help="e.g. deDE: build translated text into raw/<locale>/site-data "
                    "(input for tools/import_locale.py) instead of the website data")
    a = ap.parse_args()
    if a.locale:
        a.out = os.path.join(a.raw, a.locale, "site-data")
        W.update(WORDS.get(a.locale, {}))

    raw = Raw(a.raw, a.locale)
    if a.inspect:
        rows = raw.table(a.inspect, required=True)
        print(f"{a.inspect}: {len(rows):,} rows")
        for k in rows[0].keys() if rows else []:
            print(" ", k, "=", rows[0][k][:60])
        return

    print(f"Reading CSVs from {a.raw}")
    icons = load_icons(raw)
    classes = load_classes(raw)
    sd = SpellData(raw)

    spell_index, spells = build_spells(sd, icons)
    item_index, items = build_items(raw, sd, icons)
    talent_index, talent_files = build_talents(raw, sd, icons, classes)
    quest_index, quests = build_quests(raw)
    lookups = build_lookups(raw)

    add_quest_chains(quests)

    # Where items come from: raw/item_sources.json (tools/import_item_sources.py) + quest rewards
    src_path = os.path.join(a.raw, "item_sources.json")
    sources = {int(k): v for k, v in json.load(open(src_path, encoding="utf-8")).items()} if os.path.exists(src_path) else {}
    if sources:
        raw.loaded.append(f"item_sources ({len(sources):,} items)")
    reward_q = defaultdict(set)
    for qid, q in quests.items():
        for iid, _ in q.get("rewards", []) + q.get("choices", []):
            reward_q[iid].add(qid)
    for iid, d in items.items():
        s = dict(sources.get(iid, {}))
        qids = (set(s.pop("quests", [])) | reward_q.get(iid, set())) & set(quests)
        if qids:
            qs = sorted(qids, key=lambda q: (quests[q].get("level", 0), q))
            s["quests"] = [[q, quests[q]["name"], quests[q].get("level", 0)] for q in qs[:12]]
            s["questCount"] = len(qs)
        if s.get("containers"):
            s["containers"] = [[c, items[c]["name"], items[c]["quality"], ch] for c, ch in s["containers"] if c in items]
        if s:
            d["sources"] = s
        # Items with no class restriction of their own that only come from class-only quests (e.g. the four
        # Atiesh staves, one per class): remember which classes the item is meant for.
        if qids and not d.get("classes") and not d.get("created") and not any(s.get(k) for k in ("drops", "objects", "containers", "vendors")):
            masks = [quests[q].get("classes", 0) for q in qids]
            if all(m and m & 0x7FF != 0x7FF for m in masks):
                mask = 0
                for m in masks:
                    mask |= m
                d["forClasses"] = mask
    for r in item_index:  # the index carries it too, so lists, search and the gear planner can use it
        if not r[9] and items[r[0]].get("forClasses"):
            r[9] = items[r[0]]["forClasses"]
    # Leave out items nobody can be shown a way to get: no drop, vendor, quest reward, recipe, container or
    # gathering source. Keep the ones the site still needs: quest objectives and quest-starting items (often
    # handed out by the quest itself), and crafting reagents (so recipe pages stay complete).
    needed = set()
    for q in quests.values():
        needed.update(i for i, _ in q.get("required", []))
    needed.update(iid for iid, d in items.items() if d.get("quest"))
    # reagents of real profession recipes only (other spells also list "reagents", e.g. combining the two
    # Warglaives of Azzinoth, and those must not keep a sourceless item alive)
    professions = {num(r, "id") for r in raw.table("SkillLine") if num(r, "CategoryID") in (9, 11)}
    recipe_spells = {num(r, "Spell") for r in raw.table("SkillLineAbility") if num(r, "SkillLine") in professions and num(r, "ClassMask") in (0, -1)}
    for r in raw.table("SpellReagents"):
        if num(r, "SpellID") in recipe_spells:
            needed.update(num(r, f"Reagent_{i}") for i in range(8))
    no_source = [iid for iid, d in items.items() if not (d.get("sources") or d.get("created")) and iid not in needed]
    for iid in no_source:
        del items[iid]
    item_index[:] = [r for r in item_index if r[0] in items]
    for d in items.values():  # set lists on the remaining items shouldn't link to removed pieces
        if d.get("set"):
            d["set"]["items"] = [x for x in d["set"]["items"] if x[0] in items]
    raw.loaded.append(f"{len(no_source):,} items without a known source left out")

    label_twins(items, item_index, classes)

    # Cross-links: which items / talents use a spell
    for iid, d in items.items():
        for e in d.get("effects", []):
            spells.get(e[1], {}).setdefault("items", []).append([iid, d["name"], d["quality"]])
    for f, data in talent_files.items():
        for tab in data["tabs"]:
            for t in tab["talents"]:
                for r, s in enumerate(t["spells"]):
                    if s in spells:
                        spells[s]["talent"] = [f, data["class"], tab["name"], r + 1, len(t["spells"])]

    # replace only what this script writes; maps/, npcs/ etc. come from the other importers
    for sub in ("spells", "items", "quests", "talents"):
        shutil.rmtree(os.path.join(a.out, sub), ignore_errors=True)
    write_chunked(a.out, "spells", spell_index, spells)
    write_chunked(a.out, "items", item_index, items)
    write_chunked(a.out, "quests", quest_index, quests)
    dump(os.path.join(a.out, "talents", "index.json"), talent_index)
    for f, data in talent_files.items():
        dump(os.path.join(a.out, "talents", f"{f}.json"), data)
    dump(os.path.join(a.out, "lookups.json"), lookups)
    dump(os.path.join(a.out, "classes.json"), {str(k): v for k, v in classes.items()})

    meta = {
        "build": a.build,
        "sample": a.sample,
        "generated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "questSource": next((d.get("source") for d in quests.values() if d.get("source")), "").split("+")[0],
        "questMeta": json.load(open(os.path.join(a.raw, "quests_meta.json"), encoding="utf-8"))
        if os.path.exists(os.path.join(a.raw, "quests_meta.json")) else {},
        "counts": {
            "items": len(item_index),
            "spells": len(spell_index),
            "quests": len(quest_index),
            "talentClasses": len(talent_index),
        },
    }
    dump(os.path.join(a.out, "meta.json"), meta)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import datastamp
    datastamp.touch(a.out)

    if a.locale:
        print(f"Translated ({a.locale}) data written to {a.out}; now run: python tools/import_locale.py {a.locale}")
        return
    # patch tracker: snapshot this build and list what changed since the previous one
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from patch_tracker import record
        record(a.build, items, spells, talent_files)
    except Exception as e:  # noqa: BLE001  (never let the tracker break an import)
        print(f"Patch tracker skipped: {e}")

    print("\nLoaded:   " + ", ".join(raw.loaded))
    if raw.missing:
        print("Missing:  " + ", ".join(sorted(set(raw.missing))) + "  (optional unless noted)")
    print(f"Wrote:    {meta['counts']}")
    print(f"Spell text tokens left unresolved: {sd.unresolved:,}")
    print(f"Output:   {a.out}")


if __name__ == "__main__":
    main()
