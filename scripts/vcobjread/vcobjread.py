#!/usr/bin/env python3
"""Read VC3D project files (.vcobj, villa's vc_object_store) in plain Python, standard library only.

    python3 vcobjread.py info STORE                     schema version, integrity check, counts (JSON)
    python3 vcobjread.py list STORE [--kind K] [--json]  one row per object, no coordinates
    python3 vcobjread.py stats STORE [--json]            counts by kind, author, state, day, revisions
    python3 vcobjread.py export STORE --out DIR          fibers as VC3D fiber JSON, version 4

A .vcobj file is one SQLite database with application id 0x56434f42 and its schema version in PRAGMA user_version.
This reader knows schema 16, 17, 21 and 22 and refuses every other one, packed containers, directory stores, and a
store with a write-ahead log or a rollback journal still beside it. The store is opened read only and immutable, so
nothing is ever created next to it. villa's own package (ScrollPrize/villa, vc_object_store) is the reference.

Layouts. Schema 16 and 17 keep the current geometry in `geometry_heads` and `geometry_revisions`, where a revision is
a full manifest or a delta (XOR runs, raw or zstd) on its parent. Schema 21 and 22 keep the current manifest on the
`objects` row, checked by `data_checksum`. Every array is a list of SHA-256 chunk hashes, and every chunk, metadata
bucket and delta is checked against its hash before use. Schema 22 stores edge kinds as integer codes and lets most
edge columns be absent.

Exit codes: 0 done; 1 some objects were not exported, or the integrity check failed; 2 refused or unreadable.
"""
import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import sqlite3
import struct
import sys
import tempfile
import uuid as uuidlib

APPLICATION_ID = 0x56434F42
KNOWN_SCHEMAS = (16, 17, 21, 22)
KNOWN_FEATURES = {"direct-geometry-v1", "binary-sha256-v1", "direct-endpoint-keys-v1", "object-state-v1",
                  "binary-uuid-v1"}
EDGE_KINDS = {0: "parallel", 1: "perpendicular", 2: "same-surface", 3: "point-surface", 4: "crossing",
              5: "fiber_branch", 6: "attachment", 7: "declared_reference", 8: "point_link", 9: "collection_winding"}
STATES = {0: "active", 1: "retired", 2: "deleted"}
SQLITE_MAGIC = b"SQLite format 3\x00"
PACKED_MAGIC = b"VCOBJPK2"
JOURNAL_MAGIC = bytes.fromhex("d9d505f920a163d7")
DTYPES = {"<f8": ("d", 8), "<f4": ("f", 4), "<i8": ("q", 8), "<i4": ("i", 4), "<u8": ("Q", 8), "<u4": ("I", 4),
          "<i2": ("h", 2), "<u2": ("H", 2), "|u1": ("B", 1), "<u1": ("B", 1), "|i1": ("b", 1)}
ARRAY_KEYS = {"dtype", "shape", "byte_length", "chunks", "source_revision"}
MAX_DELTA = 1 << 30            # refuse a delta that claims to unpack to more than this
HASH_LIST = "export.sha256"
PLAIN_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._+-]{0,199}")
DEVICE_NAME = re.compile(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?", re.I)


class StoreError(Exception):
    """A refusal, with a message for the person who ran the command."""


class MissingPayload(StoreError):
    """A payload that no table holds under its hash; a past revision may still rebuild it."""


# what a malformed store can make the decoder raise; always turned into one line
MALFORMED = (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError, RecursionError, MemoryError,
             struct.error, sqlite3.Error)


def reason(e):
    """One printable line for an exception."""
    if isinstance(e, StoreError):
        text = str(e)
    elif isinstance(e, (sqlite3.Error, OSError)):
        text = "%s: %s" % ("SQLite" if isinstance(e, sqlite3.Error) else "file", e)
    else:
        text = "malformed data (%s: %s)" % (type(e).__name__, e)
    return clean(text)[:400]


def clean(value):
    """Text from a store, safe for a terminal and for a tab-separated row."""
    return "".join(c if c.isprintable() else "?" for c in str(value))


# ------------------------------------------------------------------ opening

def _leading(path, n):
    with open(path, "rb") as fh:
        return fh.read(n)


def _side_files(path):
    """Refuse a store whose latest pages are still in a side file: an immutable read would not see them."""
    wal, journal = path + "-wal", path + "-journal"
    if os.path.exists(wal) and os.path.getsize(wal):
        raise StoreError("%s has a write-ahead log beside it (%s), so its latest changes may not be in the file yet. "
                         "Close VC3D, or make a complete copy with: sqlite3 STORE \".backup COPY\" and read the copy"
                         % (path, os.path.basename(wal)))
    if os.path.exists(journal) and _leading(journal, 8) == JOURNAL_MAGIC:
        raise StoreError("%s has a rollback journal beside it (%s): a write is running or was cut off. Let VC3D "
                         "finish or repair it first" % (path, os.path.basename(journal)))


def _stamp(path):
    s = os.stat(path)
    return s.st_size, s.st_mtime_ns


@contextlib.contextmanager
def open_store(path):
    """A checked read-only connection. Refuses what this reader cannot read, and refuses at the end when the file
    changed while it was read."""
    if os.path.isdir(path):
        raise StoreError("%s is a directory: a sharded or collection store, which this reader does not resolve; use "
                         "villa's vc_object_export or its Python package" % path)
    if not os.path.isfile(path):
        raise StoreError("%s is not a file" % path)
    path = os.path.realpath(path)          # SQLite looks for side files beside the real file
    head = _leading(path, 20)
    if head[:8] == PACKED_MAGIC:
        raise StoreError("%s is a packed container (VCOBJPK2); use villa's vc_object_export or its Python package"
                         % path)
    if head[:16] != SQLITE_MAGIC:
        raise StoreError("%s is not an SQLite file, so not a plain .vcobj store" % path)
    _side_files(path)
    if head[18:19] == b"\x02":
        print("note: this store is in write-ahead mode and no log lies beside it. If it was copied while VC3D had it "
              "open, the newest changes may be missing.", file=sys.stderr)
    before = _stamp(path)
    con = sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        _check_schema(con, path)
        yield con
    finally:
        con.close()
    _side_files(path)
    if _stamp(path) != before:
        raise StoreError("%s changed while it was read; discard this output and run again on a finished copy" % path)


def version(con):
    return con.execute("PRAGMA user_version").fetchone()[0]


def on_row(con):
    """True for schema 21 and 22: the current geometry manifest is on the objects row."""
    return version(con) >= 21


def has_table(con, name):
    return con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def columns(con, table):
    """Column names, generated columns included."""
    return {r[1] for r in con.execute("PRAGMA table_xinfo(%s)" % table)}


def _check_schema(con, path):
    app = con.execute("PRAGMA application_id").fetchone()[0]
    if app != APPLICATION_ID:
        raise StoreError("%s is an SQLite file but not a vc_object_store (application id %#x, not %#x)"
                         % (path, app & 0xFFFFFFFF, APPLICATION_ID))
    ver = version(con)
    if ver not in KNOWN_SCHEMAS:
        raise StoreError("%s has store schema %d; this reader knows only %s. Use villa's own package, or "
                         "vc_object_convert" % (path, ver, ", ".join(map(str, KNOWN_SCHEMAS))))
    need = ["objects", "object_tags", "geometry_chunks"] + ([] if ver >= 21 else ["geometry_heads",
                                                                                "geometry_revisions"])
    missing = [t for t in need if not has_table(con, t)]
    if ver >= 21 and "objects" not in missing and not {"state", "geometry_manifest", "data_checksum"} <= \
            columns(con, "objects"):
        missing.append("objects.state, geometry_manifest or data_checksum")
    if missing:
        raise StoreError("%s says schema %d but lacks %s" % (path, ver, ", ".join(missing)))
    if has_table(con, "store_manifest"):
        row = con.execute("SELECT schema_version FROM store_manifest").fetchone()
        if row is not None and row[0] != ver:
            raise StoreError("%s says schema %d in its header and %s in its store manifest" % (path, ver, row[0]))


def required_features(con):
    if not has_table(con, "store_required_features"):
        return []
    return sorted(str(r) for (r,) in con.execute("SELECT name FROM store_required_features"))


def check_features(con, allow=False):
    unknown = [f for f in required_features(con) if f not in KNOWN_FEATURES]
    if unknown and not allow:
        raise StoreError("the store requires features this reader does not know (%s); use villa's own package, or "
                         "pass --allow-unknown-features to try, at your own risk" % ", ".join(unknown))


# ------------------------------------------------------------------ small helpers

def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def as_hex(v):
    """A content hash as lower-case hex: older schemas store text, newer ones 32 raw bytes."""
    return bytes(v).hex() if isinstance(v, (bytes, bytearray, memoryview)) else v


def fmt_uuid(blob):
    return str(uuidlib.UUID(bytes=bytes(blob)))


def load_object(text, what):
    """A JSON object from a text column that may be NULL or empty."""
    doc = json.loads(text or "{}")
    if not isinstance(doc, dict):
        raise StoreError("%s is not a JSON object" % what)
    return doc


def source_of(meta):
    """The imported file's fields, as the store kept them."""
    src = meta.get("source") or {}
    if not isinstance(src, dict):
        raise StoreError("object metadata: source is not a JSON object")
    return src


def stored_filename(name, meta):
    """The fiber's file name as VC3D knows it: the imported file's, else the object's name."""
    name = source_of(meta).get("filename") or str(name or "")
    return str(name) if str(name).endswith(".json") else "%s.json" % name


def day_of(text):
    """The UTC day of VC3D's started_at ("20300102T030405678") or of an ISO time; "none" or "unreadable"."""
    if not text:
        return "none"
    m = re.match(r"(\d{4})-?(\d{2})-?(\d{2})(?!\d)", str(text))
    try:
        return dt.date(*map(int, m.groups())).isoformat() if m else "unreadable"
    except ValueError:
        return "unreadable"


def edge_kind_counts(con):
    if not has_table(con, "edges"):
        return {}
    out = {}
    for kind, n in con.execute("SELECT kind, count(*) FROM edges GROUP BY kind"):
        name = EDGE_KINDS.get(kind, "unknown code %d" % kind) if isinstance(kind, int) else str(kind)
        out[name] = out.get(name, 0) + n
    return out


# ------------------------------------------------------------------ info, list, stats (no coordinates)

def info(con, path):
    ver, count = version(con), lambda t: con.execute("SELECT count(*) FROM %s" % t).fetchone()[0] \
        if has_table(con, t) else 0
    out = {"path": os.path.abspath(path), "bytes": os.path.getsize(path), "schema_version": ver,
           "quick_check": con.execute("PRAGMA quick_check").fetchone()[0],
           "kinds": dict(con.execute("SELECT kind, count(*) FROM objects GROUP BY kind")),
           "edge_kinds": edge_kind_counts(con), "geometry_revisions": count("geometry_revisions"),
           "delta_revisions": count("geometry_deltas")}
    if ver >= 21:
        if has_table(con, "store_manifest"):
            row = con.execute("SELECT commit_sequence, history_enabled FROM store_manifest").fetchone()
            out["commit_sequence"], out["history_enabled"] = (row[0], bool(row[1])) if row else (None, None)
        out["required_features"] = required_features(con)
        out["unknown_required_features"] = [f for f in out["required_features"] if f not in KNOWN_FEATURES]
    return out


def _states(con):
    if on_row(con):
        return dict(con.execute("SELECT id, state FROM objects"))
    if not has_table(con, "object_lifecycle"):
        return {}
    return dict(con.execute("SELECT object_id, 1 FROM object_lifecycle WHERE retired = 1"))


def objects(con, kind=None):
    """One metadata row per object. Point counts come from the manifest's array shapes; no coordinate is read."""
    states, revs = _states(con), {}
    if has_table(con, "geometry_revisions"):
        revs = {bytes(o): n for o, n in con.execute("SELECT object_uuid, count(*) FROM geometry_revisions "
                                                    "GROUP BY object_uuid")}
    tags = dict(con.execute("SELECT object_id, count(*) FROM object_tags GROUP BY object_id"))
    have = columns(con, "objects")
    pick = ", ".join(c if c in have else "NULL" for c in ("changed_at", "data_checksum", "geometry_manifest"))
    where, args = (" WHERE kind = ?", (kind,)) if kind else ("", ())
    rows = []
    for oid, ub, k, name, by, created, changed, chash, man, meta in con.execute(
            "SELECT id, uuid, kind, name, created_by, created_at, %s, meta FROM objects%s ORDER BY id"
            % (pick, where), args):
        ub, state = bytes(ub), states.get(oid, 0)
        row = {"uuid": fmt_uuid(ub), "kind": k, "name": name, "created_by": by, "created_at": created,
               "changed_at": changed, "started_at": None, "filename": None, "state": STATES.get(state, str(state)),
               "tags": tags.get(oid, 0), "revisions": revs.get(ub, 0), "control_points": None, "line_points": None,
               "geometry_hash": None, "problem": None}
        if not on_row(con):
            got = con.execute("SELECT r.content_hash, r.manifest FROM geometry_heads h JOIN geometry_revisions r ON "
                              "r.uuid = h.revision_uuid WHERE h.object_uuid = ?", (ub,)).fetchone()
            chash, man = got if got else (None, None)
        elif man is not None:
            row["revisions"] = max(row["revisions"], 1)      # history may be off: then only the current one exists
        try:
            src = source_of(load_object(meta, "object metadata"))
            row["started_at"], row["filename"] = src.get("started_at"), src.get("filename")
            if man is not None:
                row["geometry_hash"] = as_hex(chash)
                arrays = load_object(man, "geometry manifest").get("arrays") or {}
                for an in ("control_points", "line_points"):
                    if an in arrays:
                        row[an] = int(arrays[an]["shape"][0])
        except (StoreError,) + MALFORMED as e:
            row["problem"] = reason(e)
        rows.append(row)
    return rows


def stats(con):
    rows = objects(con)

    def count(key):
        c = {}
        for r in rows:
            c[key(r)] = c.get(key(r), 0) + 1
        return dict(sorted(c.items()))

    volumes = {}
    for (meta,) in con.execute("SELECT meta FROM objects"):
        try:
            v = str((load_object(meta, "meta").get("coordinates") or {}).get("volume_uuid") or "none")
        except (StoreError,) + MALFORMED:
            v = "unreadable"
        volumes[v] = volumes.get(v, 0) + 1
    return {"schema_version": version(con), "objects": len(rows), "by_kind": count(lambda r: str(r["kind"])),
            "by_author": count(lambda r: "%s/%s" % (r["kind"], r["created_by"])),
            "by_state": count(lambda r: r["state"]), "created_by_day": count(lambda r: day_of(r["created_at"])),
            "started_by_day": count(lambda r: day_of(r["started_at"])),
            "revisions": {str(k): v for k, v in count(lambda r: r["revisions"]).items()},
            "imported_from_file": sum(bool(r["filename"]) for r in rows), "edge_kinds": edge_kind_counts(con),
            "tags": {str(t): n for t, n in con.execute("SELECT tag, count(*) FROM object_tags GROUP BY tag")},
            "by_volume": dict(sorted(volumes.items())), "problems": sum(bool(r["problem"]) for r in rows)}


# ------------------------------------------------------------------ geometry

def _unzstd(data, size):
    """At most size + 1 bytes, so a small frame cannot unpack without bound."""
    try:
        from compression import zstd            # Python 3.14
    except ImportError:
        zstd = None
    try:
        if zstd is not None:
            return zstd.ZstdDecompressor().decompress(data, max_length=size + 1)
        import zstandard
        with zstandard.ZstdDecompressor().stream_reader(data) as fh:
            return fh.read(size + 1)
    except ImportError:
        raise StoreError("a zstd geometry delta needs Python 3.14 or the zstandard package")
    except Exception as e:                      # each library has its own error class
        raise StoreError("geometry delta: zstd cannot read it (%s)" % e)


def shared(con, want):
    """A payload named by its SHA-256 in hex, checked. Schemas 16 and 17 key it by that text, 21 and 22 by bytes."""
    if not isinstance(want, str) or not re.fullmatch(r"[0-9a-f]{64}", want):
        raise StoreError("a manifest names %r, which is not a SHA-256" % (want,))
    row = con.execute("SELECT data FROM geometry_chunks WHERE hash = ? OR hash = ?",
                      (want, bytes.fromhex(want))).fetchone()
    if row is None and has_table(con, "geometry_current_chunks"):
        row = con.execute("SELECT data FROM geometry_current_chunks WHERE hash = ? OR hash = ?",
                          (want, bytes.fromhex(want))).fetchone()
    if row is None:
        raise MissingPayload("payload %s is missing" % want)
    if sha(bytes(row[0])) != want:
        raise StoreError("payload %s fails its SHA-256" % want)
    return bytes(row[0])


def _varint(buf, pos):
    out, shift = 0, 0
    while True:
        if pos >= len(buf):
            raise StoreError("geometry delta: truncated integer")
        b = buf[pos]
        pos += 1
        out |= (b & 127) << shift
        if not b & 128:
            return out, pos
        shift += 7
        if shift > 63:
            raise StoreError("geometry delta: invalid integer")


def decode_delta(con, rev, desc):
    """{(array, index): (before hash, after hash, [(offset, old bytes, new bytes)])} of one delta revision."""
    d = desc["delta"]
    row = con.execute("SELECT data FROM geometry_deltas WHERE revision_uuid = ?", (rev,)).fetchone()
    if row is None:
        raise StoreError("geometry delta: missing payload")
    data, size = bytes(row[0]), int(d["raw_size"])
    if sha(data) != d["payload_hash"]:
        raise StoreError("geometry delta: corrupt payload")
    if not 0 <= size <= MAX_DELTA:
        raise StoreError("geometry delta: unpacked size %d is out of range" % size)
    if d["codec"] == "zstd":
        data = _unzstd(data, size)
    elif d["codec"] != "raw":
        raise StoreError("geometry delta: unsupported codec %s" % d["codec"])
    if len(data) != size or sha(data) != d["raw_hash"]:
        raise StoreError("geometry delta: corrupt decoded payload")
    pos, out = 0, {}
    for entry in d["chunks"]:
        n, pos = _varint(data, pos)
        end, runs = 0, []
        for _ in range(n):
            gap, pos = _varint(data, pos)
            length, pos = _varint(data, pos)
            if pos + 2 * length > len(data):
                raise StoreError("geometry delta: truncated run")
            old, xor = data[pos:pos + length], data[pos + length:pos + 2 * length]
            pos += 2 * length
            runs.append((end + gap, old, bytes(a ^ b for a, b in zip(old, xor))))
            end += gap + length
        out[(entry["array"], int(entry["index"]))] = (entry["before"], entry["after"], runs)
    if pos != len(data):
        raise StoreError("geometry delta: trailing payload")
    return out


def _revision(con, rev):
    row = con.execute("SELECT content_hash, manifest, object_uuid, parent_uuid FROM geometry_revisions WHERE uuid = ?",
                      (rev,)).fetchone()
    if row is None:
        raise StoreError("geometry revision %s not found" % fmt_uuid(rev))
    return as_hex(row[0]), row[1], bytes(row[2]), (bytes(row[3]) if row[3] is not None else None)


class Geometry:
    """One geometry resolved to its full manifest and its chunk bytes, every chunk checked by SHA-256."""

    def __init__(self, con, obj, rev=None, current=None):
        self.con, self.object, self.deltas, self.materialized, self._decoded = con, obj, [], False, {}
        self.source, self._source = None, None  # the revision to ask for a chunk that is not stored whole
        if current is not None:                 # schema 21 and 22: (data_checksum, manifest text, revision) of the row
            self.source = current[2]
            if sha(current[1]) != as_hex(current[0]):
                raise StoreError("geometry: corrupt current manifest")
            self.manifest = json.loads(current[1])
            return
        chash, text, owner, parent = _revision(con, rev)
        if owner != obj:
            raise StoreError("geometry: the revision belongs to another object")
        man = json.loads(text)
        self.source = parent
        if "delta" not in man:
            if sha(text) != chash:
                raise StoreError("geometry: corrupt revision manifest")
            self.manifest = man
            return
        row = con.execute("SELECT manifest_hash FROM geometry_deltas WHERE revision_uuid = ?", (rev,)).fetchone()
        if row is None or as_hex(row[0]) != sha(text) or man["delta"].get("result_hash") != chash:
            raise StoreError("geometry delta: corrupt or unsupported revision manifest")
        mat = con.execute("SELECT manifest FROM geometry_materializations WHERE object_uuid = ? AND revision_uuid = ?",
                          (obj, rev)).fetchone() if has_table(con, "geometry_materializations") else None
        if mat is not None:
            self.manifest, self.materialized = json.loads(mat[0]), True
            for c in man["delta"]["chunks"]:
                if self.manifest["arrays"][c["array"]]["chunks"][int(c["index"])] != c["after"]:
                    raise StoreError("geometry delta: the materialized manifest disagrees with its delta")
            return
        desc, rid, seen = man, rev, set()
        while "delta" in desc:
            if rid in seen or parent is None:
                raise StoreError("geometry delta: cyclic or missing parent")
            seen.add(rid)
            self.deltas.append((rid, desc))
            pchash, ptext, pobj, grand = _revision(con, parent)
            if pobj != obj or pchash != desc["delta"]["parent_hash"]:
                raise StoreError("geometry delta: invalid parent")
            rid, desc, parent = parent, json.loads(ptext), grand
            if "delta" not in desc and sha(ptext) != pchash:
                raise StoreError("geometry: corrupt base manifest")
        self.source = parent                    # the parent of the base
        self.deltas.reverse()                   # oldest first
        for _, ddesc in self.deltas:
            for c in ddesc["delta"]["chunks"]:
                hashes, i = desc["arrays"][c["array"]]["chunks"], int(c["index"])
                if hashes[i] != c["before"]:
                    raise StoreError("geometry delta: parent hash mismatch")
                hashes[i] = c["after"]
        self.manifest = desc

    def _payload(self, want, name, index):
        """A chunk by its hash. When it is not stored whole, the source revision rebuilds it from its deltas, as long
        as it names the same chunk."""
        try:
            return shared(self.con, want)
        except MissingPayload:
            if self.source is None or not has_table(self.con, "geometry_revisions"):
                raise
            if self._source is None:
                self._source = Geometry(self.con, self.object, rev=self.source)
            spec = (self._source.manifest.get("arrays") or {}).get(name) or {}
            if index >= len(spec.get("chunks") or []) or spec["chunks"][index] != want:
                raise
            return self._source.chunk(name, index)

    def chunk(self, name, index):
        want = self.manifest["arrays"][name]["chunks"][index]
        if self.materialized and has_table(self.con, "geometry_current_chunks"):
            row = self.con.execute("SELECT data FROM geometry_current_chunks WHERE object_uuid = ? AND array_name = ? "
                                   "AND chunk_index = ? AND (hash = ? OR hash = ?)",
                                   (self.object, name, index, want, bytes.fromhex(want))).fetchone()
            if row is not None:
                if sha(bytes(row[0])) != want:
                    raise StoreError("geometry: corrupt current chunk")
                return bytes(row[0])
        data = None
        for rid, ddesc in self.deltas:
            if rid not in self._decoded:
                self._decoded[rid] = decode_delta(self.con, rid, ddesc)
            if (name, index) not in self._decoded[rid]:
                continue
            before, after, runs = self._decoded[rid][(name, index)]
            if data is None:
                data = bytearray(self._payload(before, name, index))
            if sha(bytes(data)) != before:
                raise StoreError("geometry delta: parent chunk mismatch")
            for off, old, new in runs:
                if bytes(data[off:off + len(old)]) != old:
                    raise StoreError("geometry delta: original bytes mismatch")
                data[off:off + len(new)] = new
            if sha(bytes(data)) != after:
                raise StoreError("geometry delta: result chunk mismatch")
        if data is None:
            return self._payload(want, name, index)
        if sha(bytes(data)) != want:
            raise StoreError("geometry delta: replayed chunk does not match the manifest")
        return bytes(data)

    def array(self, name):
        spec = self.manifest["arrays"][name]
        extra = set(spec) - ARRAY_KEYS
        if extra:
            raise StoreError("array %s has an unsupported layout (%s)" % (name, ", ".join(sorted(extra))))
        if spec["dtype"] not in DTYPES:
            raise StoreError("array %s has unsupported dtype %s" % (name, spec["dtype"]))
        data = b"".join(self.chunk(name, i) for i in range(len(spec["chunks"])))
        code, size = DTYPES[spec["dtype"]]
        shape, n = spec["shape"], 1
        for v in shape:
            n *= v
        if len(shape) not in (1, 2) or min(shape) < 0 or len(data) != spec["byte_length"] or len(data) != n * size:
            raise StoreError("array %s has %d bytes, but its manifest says %s bytes and shape %s"
                             % (name, len(data), spec["byte_length"], shape))
        vals = list(struct.unpack("<%d%s" % (n, code), data))
        if len(shape) == 1:
            return vals
        return [vals[i * shape[1]:(i + 1) * shape[1]] for i in range(shape[0])]

    def points(self, name):
        if name not in (self.manifest.get("arrays") or {}):
            return []
        shape = self.manifest["arrays"][name]["shape"]
        if len(shape) != 2 or shape[1] != 3:
            raise StoreError("array %s has shape %s, not N by 3" % (name, shape))
        return self.array(name)

    def annotations(self, name):
        """{row: annotation} of a point sequence, from its metadata buckets."""
        seq = (self.manifest.get("sequences") or {}).get(name) or {}
        root = seq.get("identities") or seq.get("annotations")
        if not root:
            return {}
        out = {}
        for bucket, want in json.loads(shared(self.con, root)).items():
            for slot, entry in json.loads(shared(self.con, want)).items():
                if "identities" in seq:
                    row, ann = entry["row"], entry.get("annotation") or {}
                else:
                    row, ann = int(bucket) * 128 + int(slot), entry
                out[int(row)] = self._unpack(ann)
        return out

    def _unpack(self, ann):
        if isinstance(ann, dict) and "inline" in ann:
            return ann["inline"]
        if isinstance(ann, dict) and "annotation_chunks" in ann:
            data = b"".join(shared(self.con, h) for h in ann["annotation_chunks"])
            if len(data) != ann["byte_length"]:
                raise StoreError("annotation has %d bytes, manifest says %s" % (len(data), ann["byte_length"]))
            return json.loads(data)
        return ann


def _first_revision(con, blob):
    """The earliest revision the store still holds: on schema 21 and 22 the first one its published history names,
    else the one with the lowest object version."""
    if not has_table(con, "geometry_revisions"):
        raise StoreError("the store keeps no history, so the first revision is gone")
    row = None
    if on_row(con) and has_table(con, "object_revisions") and "geometry_uuid" in columns(con, "object_revisions"):
        row = con.execute("SELECT g.uuid FROM object_revisions r JOIN geometry_revisions g ON g.uuid = "
                          "r.geometry_uuid WHERE g.object_uuid = ? ORDER BY r.seq LIMIT 1", (blob,)).fetchone()
    if row is None:
        row = con.execute("SELECT uuid FROM geometry_revisions WHERE object_uuid = ? ORDER BY %s, created_at LIMIT 1"
                          % ("object_version" if on_row(con) else "object_generation"), (blob,)).fetchone()
    return row


def _archived(con, ref):
    """The UUID bytes of the revision a schema 21 or 22 row points to, when the store keeps that revision."""
    try:
        rev = uuidlib.UUID(str(ref)).bytes
    except ValueError:
        return None
    if has_table(con, "geometry_revisions") and con.execute("SELECT 1 FROM geometry_revisions WHERE uuid = ?",
                                                            (rev,)).fetchone():
        return rev
    return None


def open_geometry(con, blob, first=False):
    """The object's current fiber geometry, or its earliest stored one."""
    if on_row(con) and not first:
        row = con.execute("SELECT data_checksum, geometry_manifest, storage_ref FROM objects WHERE uuid = ? AND "
                          "geometry_manifest IS NOT NULL", (blob,)).fetchone()
        geo = Geometry(con, blob, current=(row[0], row[1], _archived(con, row[2]))) if row else None
    else:
        row = _first_revision(con, blob) if first else con.execute(
            "SELECT revision_uuid FROM geometry_heads WHERE object_uuid = ?", (blob,)).fetchone()
        geo = Geometry(con, blob, rev=bytes(row[0])) if row else None
    if geo is None:
        raise StoreError("the object has no geometry")
    if geo.manifest.get("kind") not in (None, "fiber"):
        raise StoreError("the geometry is a %s, not a fiber" % geo.manifest.get("kind"))
    return geo


# ------------------------------------------------------------------ export

class Exporter:
    """Turns stored fibers into VC3D fiber JSON version 4."""

    def __init__(self, con, first=False):
        self.con, self.first = con, first
        self.by_id, self.by_uuid = {}, {}
        for oid, ub, kind, name, meta in con.execute("SELECT id, uuid, kind, name, meta FROM objects ORDER BY id"):
            self.by_id[oid] = (bytes(ub), kind, name, meta)
            self.by_uuid[bytes(ub)] = oid
        self._points, self.names = {}, {}       # names: the output file of each fiber, when not its UUID

    def filename(self, oid):
        """The file this export gives an object: its UUID, as villa's own export names it, unless a name was chosen."""
        return self.names.get(oid) or fmt_uuid(self.by_id[oid][0]) + ".json"

    def stored_name(self, oid):
        """The stored file name of an object, or None when its metadata cannot be read."""
        if oid not in self.by_id:
            return None
        try:
            return stored_filename(self.by_id[oid][2], load_object(self.by_id[oid][3], "object metadata"))
        except (StoreError, ValueError):
            return None

    def _points_of(self, oid):
        """({control point id: row}, [position]) of an object, in the same geometry (current or first) as the export.
        Ids and rows differ once points were inserted or removed, and fiber JSON wants rows."""
        if oid is None:
            return {}, []
        if oid not in self._points:
            try:
                geo = open_geometry(self.con, self.by_id[oid][0], self.first)
                ids, pts = geo.array("control_point_ids"), geo.points("control_points")
                self._points[oid] = {int(v): i for i, v in enumerate(ids)}, pts
            except (StoreError,) + MALFORMED:
                self._points[oid] = {}, []
        return self._points[oid]

    def _edges(self, oid):
        have = columns(self.con, "edges")
        numeric = "a_id" in have
        ends = ("a_id", "b_id") if numeric else ("a_uuid", "b_uuid")
        wanted = ["meta", "a_dependencies", "b_dependencies"] + ["%s_%s_%s" % (s, w, x) for s in "ab" for w in (
            "anchor", "dir") for x in "xyz"] + ["uuid", "approval_state"]
        me = oid if numeric else self.by_id[oid][0]
        q = "SELECT %s, %s, %s FROM edges WHERE kind IN ('fiber_branch', 5)%s AND (%s = ? OR %s = ?) ORDER BY %s" % (
            ends[0], ends[1], ", ".join(c if c in have else "NULL" for c in wanted),
            " AND (state IS NULL OR state = 0)" if "state" in have else "", ends[0], ends[1],
            "id" if "id" in have else "commit_sequence, uuid")
        for r in self.con.execute(q, (me, me)):
            a, b = [(e, self.by_id[e][0]) if numeric else (self.by_uuid.get(bytes(e)), bytes(e)) for e in r[:2]]
            yield (a, r[3], r[5:8], r[8:11]), (b, r[4], r[11:14], r[14:17]), load_object(r[2], "edge metadata"), \
                r[17], r[18] in ("approved", 1)

    def _end(self, end):
        """(row, position, direction) of one end. The position is the control point's own, as villa writes it; only
        when the point cannot be found, the one stored on the edge."""
        (oid, _), dep, anchor, direction = end
        pts = load_object(dep, "edge dependencies").get("points") or []
        rows, positions = self._points_of(oid)
        row = rows.get(int(pts[0]["index"][0])) if pts and pts[0].get("array") == "control_point_ids" else None
        return row, positions[row] if row is not None and row < len(positions) else list(anchor), list(direction)

    def branches(self, oid):
        plain, adjacent = [], []
        if not has_table(self.con, "edges"):
            return plain, adjacent
        for a, b, meta, edge, approved in self._edges(oid):
            for own, other in ((a, b), (b, a)):
                if own[0][0] != oid:
                    continue
                target = fmt_uuid(other[0][1])
                row, position, direction = self._end(own)
                far_row, far_position, far_direction = self._end(other)
                entry = {"edge_uuid": fmt_uuid(edge) if edge else None, "target_uuid": target,
                         "branch_file": target + ".json" if other[0][0] is None else self.filename(other[0][0]),
                         "control_point_index": row, "control_point_position": position,
                         "control_point_direction": direction, "branch_control_point_index": far_row,
                         "branch_control_point_position": far_position,
                         "branch_control_point_direction": far_direction, "pending": not approved}
                if not edge:
                    del entry["edge_uuid"]
                if not approved and meta.get("auto") and not meta.get("adjacent"):
                    entry["auto"] = True        # a link nobody has reviewed yet
                (adjacent if meta.get("adjacent") else plain).append(entry)
        return plain, adjacent

    def fiber(self, oid):
        """The fiber as a version 4 document: the imported file's fields, points with their annotations, branches."""
        blob, kind, name, meta = self.by_id[oid]
        if kind != "fiber":
            raise StoreError("kind %s is not exported, only fiber" % kind)
        meta = load_object(meta, "object metadata")
        geo = open_geometry(self.con, blob, self.first)
        control, line = geo.points("control_points"), geo.points("line_points")
        ids = geo.array("control_point_ids") if "control_point_ids" in geo.manifest["arrays"] else []
        if ids and len(ids) != len(control):
            raise StoreError("%d control point ids for %d control points" % (len(ids), len(control)))
        # the object's own metadata wins over what the imported file said, as in villa's geometryTransferMetadata
        out = {k: v for k, v in source_of(meta).items() if k not in (
            "control_points_attributes", "line_points_attributes", "volume_uuid", "scale_factor", "coordinate_binding")}
        out["coordinates"] = dict({"volume_uuid": None, "scale_factor": None}, **(meta.get("coordinates") or {}))
        if "coordinate_binding" in meta:
            out["coordinate_binding"] = meta["coordinate_binding"]
        tags = sorted(str(t) for (t,) in self.con.execute("SELECT tag FROM object_tags WHERE object_id = ?", (oid,)))
        out.update(type="vc3d_fiber", version=4, uuid=fmt_uuid(blob), name=name, filename=self.filename(oid),
                   tags=tags)
        if ids:
            out["control_point_ids"] = ids
        self._fiber_row(oid, out)
        for key, pts in (("control_points", control), ("line_points", line)):
            ann = geo.annotations(key)
            whole = key == "control_points" or any(ann.values())
            out[key] = []
            for i, p in enumerate(pts):
                extra = {k: v for k, v in (ann.get(i) or {}).items() if k != "position"}
                out[key].append(dict(extra, position=p) if whole else p)
        out["branches"], out["adjacent_branches"] = self.branches(oid)
        return out

    def _fiber_row(self, oid, out):
        """Fields villa moves from the file into the fibers table at import, and puts back at export."""
        f = self.con.execute("SELECT optimization_mode, width_gap_fraction, width, family, manual_family FROM fibers "
                             "WHERE object_id = ?", (oid,)).fetchone() if has_table(self.con, "fibers") else None
        if f is None:
            return
        out.pop("optimization_mode", None)
        if f[0]:
            out["optimization_mode"] = f[0]
        out["width_gap_fraction"], out["width"] = f[1], f[2]
        hv = dict(out.get("hv_classification") or {}, manual_tag=f[3] if f[4] else "")
        if not f[4]:
            hv["automatic_tag"] = f[3]
        out["hv_classification"] = hv


def output_name(uid, stored, by_name, taken):
    """A file name that stays in the output folder. By default the object's UUID. With by_name the stored file name,
    but only when it is a plain name (letters, digits, dot, dash, underscore, plus) not used yet; else the UUID."""
    if by_name and stored and PLAIN_NAME.fullmatch(stored) and not DEVICE_NAME.fullmatch(stored) \
            and stored.endswith(".json") and stored.casefold() not in taken:
        return stored
    return uid + ".json"


def write_file(folder, name, data, overwrite):
    """Write one file. Without overwrite an existing file (or link) is refused; with it, it is replaced whole and a
    link is replaced rather than followed."""
    path = os.path.join(folder, name)
    if not overwrite:
        try:
            with open(path, "xb") as fh:
                fh.write(data)
        except FileExistsError:
            raise StoreError("%s exists; pass --overwrite to replace it" % path)
        return
    fd, tmp = tempfile.mkstemp(prefix=".vcobjread-", dir=folder)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def export(con, store, out_dir, ids=None, first=False, by_name=False, overwrite=False):
    """Write fibers into out_dir. ids: UUID strings; None means every active fiber. Returns ([(uuid, file, sha256)],
    [(uuid, reason)], number of retired or deleted fibers left out)."""
    ex, states, left_out = Exporter(con, first), _states(con), 0
    if ids is None:
        fibers = [oid for oid, o in ex.by_id.items() if o[1] == "fiber"]
        chosen = [oid for oid in fibers if states.get(oid, 0) == 0]
        left_out = len(fibers) - len(chosen)
        todo = [(fmt_uuid(ex.by_id[oid][0]), oid) for oid in chosen]
    else:
        todo = [(u, ex.by_uuid.get(uuidlib.UUID(u).bytes)) for u in dict.fromkeys(ids)]
    os.makedirs(out_dir, exist_ok=True)
    if os.path.lexists(os.path.join(out_dir, HASH_LIST)) and not overwrite:
        raise StoreError("%s already holds an export (%s); use an empty folder or pass --overwrite"
                         % (out_dir, HASH_LIST))
    done, failed, taken = [], [], {HASH_LIST}
    for uid, oid in todo:                       # all names first, so that branches can point to them
        if oid is not None:
            ex.names[oid] = output_name(uid, ex.stored_name(oid), by_name, taken)
            taken.add(ex.names[oid].casefold())
    for uid, oid in todo:
        try:
            if oid is None:
                raise StoreError("not in the store")
            data = (json.dumps(ex.fiber(oid), indent=1, allow_nan=False) + "\n").encode()
            name = ex.names[oid]
            target = os.path.join(out_dir, name)
            if os.path.exists(target) and os.path.samefile(target, store):
                raise StoreError("the output file would replace the store itself")
            write_file(out_dir, name, data, overwrite)
        except (StoreError,) + MALFORMED as e:
            failed.append((uid, reason(e)))
            continue
        done.append((uid, name, sha(data)))
    target = os.path.join(out_dir, HASH_LIST)
    if os.path.exists(target) and os.path.samefile(target, store):
        raise StoreError("the hash list would replace the store itself")
    write_file(out_dir, HASH_LIST, "".join("%s  %s\n" % (h, n) for _, n, h in done).encode(), overwrite)
    return done, failed, left_out


def read_ids(path):
    """UUIDs from a text file, one per line; the first column of a tab or comma separated file works too."""
    out = []
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            word = re.split(r"[\t ,]", line.strip())[0]
            if not word or word.startswith("#"):
                continue
            try:
                out.append(str(uuidlib.UUID(word)))
            except ValueError:
                raise StoreError("%s line %d: %r is not a UUID" % (path, n, word))
    return out


# ------------------------------------------------------------------ command line

LIST_COLUMNS = ("uuid", "kind", "name", "created_by", "created_at", "started_at", "state", "revisions",
                "control_points", "line_points", "geometry_hash", "problem")


def print_rows(rows):
    print("\t".join(LIST_COLUMNS))
    for r in rows:
        cells = dict(r, geometry_hash=(str(r["geometry_hash"])[:16] if r["geometry_hash"] else None))
        print("\t".join("" if cells[k] is None else clean(cells[k]) for k in LIST_COLUMNS))


def build_parser():
    p = argparse.ArgumentParser(prog="vcobjread.py", description="Read VC3D project files (.vcobj) without VC3D.")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("info", help="schema version, integrity check and counts, as JSON")
    s.add_argument("store")
    s = sub.add_parser("list", help="one row per object, without coordinates")
    s.add_argument("store")
    s.add_argument("--kind", help="only this kind, such as fiber")
    s.add_argument("--json", action="store_true", help="all fields as JSON instead of a tab-separated table")
    s.add_argument("--allow-unknown-features", action="store_true", help="try a store that requires unknown features")
    s = sub.add_parser("stats", help="counts by kind, author, state, day and revisions")
    s.add_argument("store")
    s.add_argument("--json", action="store_true", help="as JSON")
    s.add_argument("--allow-unknown-features", action="store_true", help="try a store that requires unknown features")
    s = sub.add_parser("export", help="fibers to VC3D fiber JSON version 4, one file each")
    s.add_argument("store")
    s.add_argument("--out", required=True, help="output folder, made if missing")
    s.add_argument("--ids", help="a text file with one object UUID per line (default: every active fiber)")
    s.add_argument("--first", action="store_true", help="the earliest stored geometry instead of the current one")
    s.add_argument("--by-name", action="store_true", help="name files by their stored file name where it is a plain, "
                   "unused name (default: by UUID)")
    s.add_argument("--overwrite", action="store_true", help="replace existing files")
    s.add_argument("--allow-unknown-features", action="store_true", help="try a store that requires unknown features")
    return p


def run(args):
    with open_store(args.store) as con:
        if args.command == "info":
            doc = info(con, args.store)
            print(json.dumps(doc, indent=1))
            return 0 if doc["quick_check"] == "ok" else 1
        check_features(con, args.allow_unknown_features)
        if args.command == "list":
            rows = objects(con, args.kind)
            print(json.dumps(rows, indent=1)) if args.json else print_rows(rows)
        elif args.command == "stats":
            doc = stats(con)
            print(json.dumps(doc, indent=1) if args.json else
                  "\n".join("%s: %s" % (k, json.dumps(v)) for k, v in doc.items()))
        else:
            ids = read_ids(args.ids) if args.ids else None
            done, failed, left_out = export(con, args.store, args.out, ids, args.first, args.by_name, args.overwrite)
            print("exported %d fibers to %s; %d failed; %d retired or deleted left out"
                  % (len(done), clean(args.out), len(failed), left_out))
            for uid, why in failed:
                print("  %s: %s" % (uid, why), file=sys.stderr)
            return 1 if failed else 0
    return 0


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        code = run(args)
        sys.stdout.flush()
        return code
    except BrokenPipeError:                     # the reader of our output stopped, as `| head` does
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except (StoreError, OSError) + MALFORMED as e:
        print("vcobjread: %s" % reason(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
