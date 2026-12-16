"""
Read QuestieDB's Baked release (a .zip whose .toc holds base64 CBOR rows as metadata lines).

Pure-Python, read-only: nothing from the archive is executed.
"""
import base64
import re
import struct
import zipfile
import zlib


# --------------------------------------------------------------------------- #
# Minimal CBOR decoder (RFC 8949 subset: ints, strings, arrays, maps, floats, simple)
# --------------------------------------------------------------------------- #
def cbor_loads(data):
    value, _ = _cbor(data, 0)
    return value


def _cbor(b, i):
    ib = b[i]
    major, info = ib >> 5, ib & 31
    i += 1
    if info < 24:
        arg = info
    elif info == 24:
        arg, i = b[i], i + 1
    elif info == 25:
        arg, i = struct.unpack_from(">H", b, i)[0], i + 2
    elif info == 26:
        arg, i = struct.unpack_from(">I", b, i)[0], i + 4
    elif info == 27:
        arg, i = struct.unpack_from(">Q", b, i)[0], i + 8
    elif info == 31:
        arg = None  # indefinite length
    else:
        raise ValueError(f"bad CBOR additional info {info}")

    if major == 0:
        return arg, i
    if major == 1:
        return -1 - arg, i
    if major in (2, 3):
        if arg is None:
            chunks = []
            while b[i] != 0xFF:
                c, i = _cbor(b, i)
                chunks.append(c)
            i += 1
            raw = b"".join(c if isinstance(c, bytes) else c.encode() for c in chunks)
        else:
            raw, i = bytes(b[i:i + arg]), i + arg
        # Lua strings are serialized as CBOR byte strings; they are always text here
        return raw.decode("utf-8", "replace"), i
    if major == 4:
        out = []
        if arg is None:
            while b[i] != 0xFF:
                v, i = _cbor(b, i)
                out.append(v)
            return out, i + 1
        for _ in range(arg):
            v, i = _cbor(b, i)
            out.append(v)
        return out, i
    if major == 5:
        out = {}
        n = arg
        while (n is None and b[i] != 0xFF) or (n is not None and n > 0):
            k, i = _cbor(b, i)
            v, i = _cbor(b, i)
            out[k] = v
            if n is not None:
                n -= 1
        if n is None:
            i += 1
        return out, i
    if major == 6:  # tag: ignore, return content
        return _cbor(b, i)
    # major 7
    if info == 20:
        return False, i
    if info == 21:
        return True, i
    if info in (22, 23):
        return None, i
    if info == 25:
        return _half(arg), i
    if info == 26:
        return struct.unpack(">f", struct.pack(">I", arg))[0], i
    if info == 27:
        return struct.unpack(">d", struct.pack(">Q", arg))[0], i
    return arg, i


def _half(h):
    s, e, f = (h >> 15) & 1, (h >> 10) & 31, h & 1023
    if e == 0:
        v = f * 2 ** -24
    elif e == 31:
        v = float("inf") if f == 0 else float("nan")
    else:
        v = (1 + f / 1024) * 2 ** (e - 15)
    return -v if s else v


def lua_list(v):
    """CBOR arrays decode as lists; Lua 'sparse arrays' may come as int-keyed maps."""
    if isinstance(v, dict):
        return [v[k] for k in sorted(k for k in v if isinstance(k, int))]
    return v or []


# --------------------------------------------------------------------------- #
class BakedRelease:
    def __init__(self, zip_path):
        z = zipfile.ZipFile(zip_path)
        toc_name = next(n for n in z.namelist() if n.endswith(".toc") and "QuestieDB_" in n)
        text = z.read(toc_name).decode("utf-8", "replace")
        self.meta = {}
        for line in text.splitlines():
            m = re.match(r"## ([^:]+): ?(.*)$", line)
            if m:
                self.meta[m.group(1)] = m.group(2)
        self.version = self.meta.get("Version", "")
        self.flavor = self.meta.get("X-Flavor", "")
        self.zip = z

    def stored(self, key):
        v = self.meta.get(key)
        if v is None:
            return None
        m = re.fullmatch(r"~(\d+)~", v)
        if m:
            return "".join(self.meta[f"{key}-{i}"] for i in range(1, int(m.group(1)) + 1))
        return v

    def ids(self, entity):
        raw = base64.b64decode(self.stored(f"X-{entity}-IDS"))
        for decomp in (zlib.decompress, lambda d: zlib.decompress(d, -15), lambda d: zlib.decompress(d, 31)):
            try:
                return lua_list(cbor_loads(decomp(raw)))
            except zlib.error:
                continue
        raise ValueError("couldn't decompress ID header")

    def row(self, entity, eid):
        """Scalar row: {fieldIndex: value, 'p': presence bitmask for table fields}."""
        s = self.stored(f"X-{entity}-{eid}-S")
        if not s:
            return None
        row = cbor_loads(base64.b64decode(s))
        if isinstance(row, list):  # contiguous Lua tables serialize as CBOR arrays (no presence mask)
            row = {i + 1: v for i, v in enumerate(row) if v is not None}
        return row

    def field(self, entity, eid, idx, row=None):
        row = row if row is not None else self.row(entity, eid)
        if row is None:
            return None
        if idx in row:
            return row[idx]
        p = row.get("p", 0)
        if not (p >> (idx - 1)) & 1:
            return None
        s = self.stored(f"X-{entity}-{eid}-{idx}")
        return cbor_loads(base64.b64decode(s)) if s else None

    # Translated fields per entity, in block order (see QuestieDB src/l10n/overlay.lua).
    L10N_FIELDS = {"Quest": ["name", "objectivesText", "extraObjectives"], "Npc": ["name", "subName"],
                   "Item": ["name"], "Object": ["name"]}

    def l10n(self, locale, entity):
        """Translations for one entity type: {field: {id: value}}. Each column is either a list aligned with the
        ascending ID list or a sparse map keyed by 1-based position; "extraObjectives" is an English -> translated
        text map instead. Returns {} when the release has no block for this locale."""
        s = self.stored(f"X-l10n-{locale}-{entity}")
        if not s:
            return {}
        raw = base64.b64decode(s)
        for decomp in (zlib.decompress, lambda d: zlib.decompress(d, -15), lambda d: zlib.decompress(d, 31)):
            try:
                raw = decomp(raw)
                break
            except zlib.error:
                continue
        columns, ids, out = cbor_loads(raw), self.ids(entity), {}
        for name, col in zip(self.L10N_FIELDS.get(entity, []), columns):
            if name == "extraObjectives":
                out[name] = dict(col)
                continue
            pairs = enumerate(col) if isinstance(col, list) else ((k - 1, v) for k, v in col.items() if isinstance(k, int))
            out[name] = {ids[i]: v for i, v in pairs if v not in (None, "") and 0 <= i < len(ids)}
        return out

    def text_file(self, suffix):
        name = next((n for n in self.zip.namelist() if n.endswith(suffix)), None)
        return self.zip.read(name).decode("utf-8", "replace") if name else None
