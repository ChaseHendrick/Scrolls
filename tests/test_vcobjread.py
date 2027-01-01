"""scripts/vcobjread/vcobjread.py on small synthetic stores built here: no scan data, no network."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import sqlite3
import struct
import subprocess
import sys
import tempfile
import unittest
import uuid

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "vcobjread",
                      "vcobjread.py")
_spec = importlib.util.spec_from_file_location("vcobjread", SCRIPT)
V = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(V)

ENDS = ", ".join("%s_%s_%s REAL" % (s, w, x) for s in "ab" for w in ("anchor", "dir") for x in "xyz")
COMMON = """
CREATE TABLE fibers(object_id INTEGER PRIMARY KEY, family TEXT NOT NULL DEFAULT '', manual_family INTEGER NOT NULL
  DEFAULT 0, width REAL NOT NULL DEFAULT 0, width_gap_fraction REAL NOT NULL DEFAULT 0.2,
  optimization_mode TEXT NOT NULL DEFAULT '');
CREATE TABLE object_tags(object_id INTEGER NOT NULL, tag TEXT NOT NULL, PRIMARY KEY(object_id, tag));
"""
OLD = COMMON + """
CREATE TABLE objects(id INTEGER PRIMARY KEY, uuid BLOB NOT NULL UNIQUE, kind TEXT NOT NULL, name TEXT NOT NULL,
  generation INTEGER NOT NULL DEFAULT 1, created_by TEXT NOT NULL, created_at TEXT NOT NULL, changed_at TEXT,
  meta TEXT NOT NULL DEFAULT '{}');
CREATE TABLE object_lifecycle(object_id INTEGER PRIMARY KEY, retired INTEGER NOT NULL);
CREATE TABLE geometry_chunks(hash TEXT PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE geometry_revisions(uuid BLOB PRIMARY KEY, object_uuid BLOB NOT NULL, parent_uuid BLOB,
  content_hash TEXT NOT NULL, manifest TEXT NOT NULL, object_generation INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE geometry_heads(object_uuid BLOB PRIMARY KEY, revision_uuid BLOB NOT NULL);
CREATE TABLE geometry_deltas(revision_uuid BLOB PRIMARY KEY, data BLOB NOT NULL, manifest_hash TEXT NOT NULL);
CREATE TABLE geometry_materializations(object_uuid BLOB PRIMARY KEY, revision_uuid BLOB, manifest TEXT NOT NULL);
CREATE TABLE geometry_current_chunks(object_uuid BLOB, array_name TEXT, chunk_index INTEGER, hash TEXT, data BLOB,
  PRIMARY KEY(object_uuid, array_name, chunk_index));
CREATE TABLE edges(id INTEGER PRIMARY KEY, uuid BLOB NOT NULL UNIQUE, a_id INTEGER, b_id INTEGER, kind TEXT,
  approval_state TEXT NOT NULL DEFAULT 'pending', meta TEXT, a_dependencies TEXT, b_dependencies TEXT, %s);
""" % ENDS
NEW = COMMON + """
CREATE TABLE store_manifest(singleton INTEGER PRIMARY KEY, schema_version INTEGER, commit_sequence INTEGER,
  history_enabled INTEGER);
CREATE TABLE store_required_features(name TEXT PRIMARY KEY);
CREATE TABLE objects(id INTEGER PRIMARY KEY, uuid BLOB NOT NULL UNIQUE, state INTEGER NOT NULL DEFAULT 0,
  kind TEXT NOT NULL, name TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, created_by TEXT NOT NULL,
  created_at TEXT NOT NULL, changed_at TEXT, storage_ref TEXT NOT NULL DEFAULT '', data_checksum TEXT,
  geometry_manifest TEXT, meta TEXT);
CREATE TABLE geometry_chunks(hash BLOB PRIMARY KEY CHECK(length(hash) = 32), data BLOB NOT NULL);
"""
HISTORY = """
CREATE TABLE geometry_revisions(uuid BLOB PRIMARY KEY, object_uuid BLOB NOT NULL, parent_uuid BLOB,
  content_hash BLOB NOT NULL, manifest TEXT NOT NULL, object_version INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE object_revisions(seq INTEGER PRIMARY KEY AUTOINCREMENT, object_uuid BLOB, geometry_uuid BLOB);
CREATE TABLE geometry_deltas(revision_uuid BLOB PRIMARY KEY, data BLOB NOT NULL,
  manifest_hash BLOB NOT NULL CHECK(typeof(manifest_hash) = 'blob' AND length(manifest_hash) = 32));
CREATE TABLE geometry_materializations(object_uuid BLOB PRIMARY KEY, revision_uuid BLOB, manifest TEXT NOT NULL);
CREATE TABLE geometry_current_chunks(object_uuid BLOB NOT NULL, array_name TEXT NOT NULL, chunk_index INTEGER NOT NULL,
  hash BLOB NOT NULL, data BLOB NOT NULL, PRIMARY KEY(object_uuid, array_name, chunk_index));
"""
EDGES = {21: "CREATE TABLE edges(id INTEGER PRIMARY KEY, uuid BLOB, state INTEGER NOT NULL DEFAULT 0, a_uuid BLOB, "
             "b_uuid BLOB, kind TEXT, approval_state TEXT NOT NULL DEFAULT 'pending', meta TEXT, a_dependencies TEXT, "
             "b_dependencies TEXT, %s);" % ENDS,
         22: "CREATE TABLE edges(uuid BLOB PRIMARY KEY, state INTEGER NOT NULL DEFAULT 0, a_uuid BLOB, b_uuid BLOB, "
             "kind INTEGER NOT NULL, commit_sequence INTEGER NOT NULL DEFAULT 0, approval_state INTEGER NOT NULL "
             "DEFAULT 0, meta TEXT, a_dependencies TEXT, "
             "b_dependencies TEXT, %s) WITHOUT ROWID;" % ENDS,
         "slim": "CREATE TABLE edges(uuid BLOB PRIMARY KEY, a_uuid BLOB, b_uuid BLOB, kind INTEGER NOT NULL, "
                 "commit_sequence INTEGER NOT NULL DEFAULT 0) WITHOUT ROWID;"}


def h(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def dump(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True)


def pts(n, off=0.0):
    return [[1234.5 + i + off, 200.25 + 2 * i, 300.0 + 0.5 * i] for i in range(n)]


def doubles(rows):
    return struct.pack("<%dd" % (3 * len(rows)), *[v for r in rows for v in r])


def varint(n):
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    return bytes(out + bytes([n]))


class Store:
    """A store with the tables and columns the reader uses, in the layout of one schema version."""

    def __init__(self, path, version, slim=False, history=False):
        self.con, self.version, self.slim, self.n = sqlite3.connect(path), version, slim, 0
        self.history = history
        self.con.executescript(OLD if version < 21 else NEW + EDGES["slim" if slim else version])
        if history:
            self.con.executescript(HISTORY)
        self.con.execute("PRAGMA application_id=%d" % 0x56434F42)
        self.con.execute("PRAGMA user_version=%d" % version)
        if version >= 21:
            self.con.execute("INSERT INTO store_manifest VALUES(1, ?, 7, 0)", (version,))
            self.con.execute("INSERT INTO store_required_features VALUES('binary-sha256-v1')")

    def chunk(self, data):
        k = h(data)
        self.con.execute("INSERT OR IGNORE INTO geometry_chunks VALUES(?, ?)",
                         (k if self.version < 21 else bytes.fromhex(k), data))
        return k

    def manifest(self, rows, ids=None, split=False):
        """Points as control and line points, a tag on every control point, and point ids (default: the rows)."""
        ids = list(range(len(rows))) if ids is None else ids
        data, idb = doubles(rows), struct.pack("<%dq" % len(ids), *ids)
        parts = [data[:24], data[24:]] if split else [data]
        arr = {"dtype": "<f8", "shape": [len(rows), 3], "byte_length": len(data),
               "chunks": [self.chunk(p) for p in parts]}
        bucket = {str(i): {"row": i, "annotation": {"inline": {"tags": ["t%d" % i]}}} for i in range(len(rows))}
        root = self.chunk(dump({"0": self.chunk(dump(bucket).encode())}).encode())
        return {"kind": "fiber", "arrays": {"control_points": arr, "line_points": dict(arr), "control_point_ids": {
            "dtype": "<i8", "shape": [len(ids)], "byte_length": len(idb), "chunks": [self.chunk(idb)]}},
            "sequences": {"control_points": {"identities": root}}}

    def fiber(self, name, rows, state=0, filename=None, ids=None, split=False, man=None, meta=None):
        self.n += 1
        oid, blob = self.n, uuid.uuid5(uuid.NAMESPACE_URL, "%d/%s" % (self.n, name)).bytes
        src = {"username": "ann", "started_at": "20300102T030405678"}
        if filename:
            src["filename"] = filename
        meta = json.dumps({"source": src, "coordinates": {"volume_uuid": "scan-a"}}) if meta is None else meta
        text = dump(man or self.manifest(rows, ids, split))
        when = "2030-01-02T04:00:00Z"
        if self.version < 21:
            rev = uuid.uuid4().bytes
            self.con.execute("INSERT INTO objects VALUES(?, ?, 'fiber', ?, 1, 'ann', ?, ?, ?)",
                             (oid, blob, name, when, when, meta))
            self.con.execute("INSERT INTO geometry_revisions VALUES(?, ?, NULL, ?, ?, 1, ?)",
                             (rev, blob, h(text), text, when))
            self.con.execute("INSERT INTO geometry_heads VALUES(?, ?)", (blob, rev))
            if state:
                self.con.execute("INSERT INTO object_lifecycle VALUES(?, 1)", (oid,))
        else:
            rev = uuid.uuid4()
            self.con.execute("INSERT INTO objects VALUES(?, ?, ?, 'fiber', ?, 1, 'ann', ?, ?, ?, ?, ?, ?)",
                             (oid, blob, state, name, when, when, str(rev), h(text), text, meta))
            if self.history:
                self.con.execute("INSERT INTO geometry_revisions VALUES(?, ?, NULL, ?, ?, 1, ?)",
                                 (rev.bytes, blob, self.key(h(text)), text, when))
        self.con.execute("INSERT INTO fibers VALUES(?, 'V', 0, 0, 0.2, 'trace')", (oid,))
        self.con.execute("INSERT INTO object_tags VALUES(?, 'checked')", (oid,))
        return oid, blob, str(uuid.UUID(bytes=blob))

    def key(self, digest):
        """A hash as this schema stores it: text up to 17, 32 bytes from 21 on."""
        return digest if self.version < 21 else bytes.fromhex(digest)

    def edit(self, blob, old, new, materialize=False):
        """A coordinate edit kept as a raw delta on the current revision. Schema 21 and 22 always materialize it."""
        q = "SELECT r.uuid, r.content_hash, r.manifest FROM geometry_revisions r WHERE r.uuid = ?"
        if self.version < 21:
            head = self.con.execute("SELECT revision_uuid FROM geometry_heads WHERE object_uuid = ?", (blob,))
        else:
            head = self.con.execute("SELECT storage_ref FROM objects WHERE uuid = ?", (blob,))
        head = head.fetchone()[0]
        parent, phash, ptext = self.con.execute(q, (head if self.version < 21 else uuid.UUID(head).bytes,)).fetchone()
        phash = V.as_hex(phash)
        a, b = doubles(old), doubles(new)
        runs, i = [], 0
        while i < len(a):
            j = i
            while j < len(a) and a[j] != b[j]:
                j += 1
            if j > i:
                runs.append((i, j))
            i = max(j, i + 1)
        payload, end = varint(len(runs)), 0
        for i, j in runs:
            payload += varint(i - end) + varint(j - i) + a[i:j] + bytes(x ^ y for x, y in zip(a[i:j], b[i:j]))
            end = j
        full = json.loads(ptext)
        full.pop("delta", None)
        full["arrays"]["control_points"]["chunks"] = [h(b)]
        desc = dict(full, delta={"codec": "raw", "raw_size": len(payload), "raw_hash": h(payload),
                                 "payload_hash": h(payload), "parent_hash": phash, "result_hash": h(dump(full)),
                                 "chunks": [{"array": "control_points", "index": 0, "before": h(a), "after": h(b)}]})
        rev, text = uuid.uuid4().bytes, dump(desc)
        self.con.execute("INSERT INTO geometry_revisions VALUES(?, ?, ?, ?, ?, 2, '2030-01-03T00:00:00Z')",
                         (rev, blob, parent, self.key(h(dump(full))), text))
        self.con.execute("INSERT INTO geometry_deltas VALUES(?, ?, ?)", (rev, payload, self.key(h(text))))
        if self.version < 21:
            self.con.execute("UPDATE geometry_heads SET revision_uuid = ? WHERE object_uuid = ?", (rev, blob))
        else:
            self.con.execute("UPDATE objects SET storage_ref = ?, geometry_manifest = ?, data_checksum = ? WHERE uuid = ?",
                             (str(uuid.UUID(bytes=rev)), dump(full), h(dump(full)), blob))
        if materialize or self.version >= 21:
            self.con.execute("INSERT OR REPLACE INTO geometry_materializations VALUES(?, ?, ?)",
                             (blob, rev, dump(full)))
            self.con.execute("INSERT OR REPLACE INTO geometry_current_chunks VALUES(?, 'control_points', 0, ?, ?)",
                             (blob, self.key(h(b)), b))

    def branch(self, a, b, pa, pb, state=0, kind=5, approval="pending", meta=None):
        """An edge joining point id pa of fiber a to point id pb of fiber b."""
        dep = [dump({"points": [{"array": "control_point_ids", "index": [p]}]}) for p in (pa, pb)]
        ends = [1, 2, 3, 0, 0, 1, 4, 5, 6, 0, 1, 0]
        name = V.EDGE_KINDS[kind]
        if self.slim:
            self.con.execute("INSERT INTO edges VALUES(?, ?, ?, ?, 0)", (uuid.uuid4().bytes, a[1], b[1], kind))
            return
        cols = {"a_dependencies": dep[0], "b_dependencies": dep[1], "uuid": uuid.uuid4().bytes,
                "approval_state": approval if self.version < 22 else ("pending", "approved", "rejected").index(approval),
                "meta": json.dumps(meta) if meta else "{}" if self.version < 22 else None}
        if self.version < 21:
            cols.update(a_id=a[0], b_id=b[0], kind=name)
        else:
            cols.update(state=state, a_uuid=a[1], b_uuid=b[1],
                        kind=name if self.version == 21 else kind)
        names = list(cols) + ["%s_%s_%s" % (s, w, x) for s in "ab" for w in ("anchor", "dir") for x in "xyz"]
        self.con.execute("INSERT INTO edges(%s) VALUES(%s)" % (", ".join(names), ", ".join("?" * len(names))),
                         list(cols.values()) + ends)
        return str(uuid.UUID(bytes=cols["uuid"]))

    def close(self):
        self.con.commit()
        self.con.close()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.folder = os.path.join(self.dir, "stores")
        os.mkdir(self.folder)
        self.path = os.path.join(self.folder, "s.vcobj")
        self.out = os.path.join(self.dir, "deep", "out")

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = V.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def refused(self, *args, says):
        """Exit 2, one line on stderr that says why."""
        code, out, err = self.cli(*args)
        self.assertEqual((code, out), (2, ""), err)
        self.assertEqual(len(err.splitlines()), 1, err)
        self.assertIn(says, err)

    def doc(self, name):
        with open(os.path.join(self.out, name)) as fh:
            return json.load(fh)

    def tree(self):
        return sorted(os.path.relpath(os.path.join(d, f), self.dir) for d, _, fs in os.walk(self.dir) for f in fs)


class EverySchema(Base):
    def build(self, version, slim=False):
        s = Store(self.path, version, slim)
        a = s.fiber("one", pts(4), filename="one.json")
        b = s.fiber("two", pts(3, 9), ids=[7, 5, 6])          # ids and rows differ
        c = s.fiber("three", pts(2, 20), state=1)
        s.branch(a, b, 1, 5)
        s.branch(a, b, 1, 5, kind=4)                          # a crossing, not a branch
        s.close()
        return a, b, c

    def test_round_trip(self):
        for version in (16, 17, 21, 22):
            with self.subTest(schema=version), tempfile.TemporaryDirectory() as tmp:
                self.path, self.out = os.path.join(tmp, "s.vcobj"), os.path.join(tmp, "out")
                a, b, c = self.build(version)
                with open(self.path, "rb") as fh:
                    before = fh.read()
                code, text, err = self.cli("info", self.path)
                self.assertEqual((code, err), (0, ""))
                doc = json.loads(text)
                self.assertEqual((doc["schema_version"], doc["quick_check"], doc["kinds"]),
                                 (version, "ok", {"fiber": 3}))
                self.assertEqual(doc["edge_kinds"], {"fiber_branch": 1, "crossing": 1})
                code, text, _ = self.cli("list", self.path, "--json")
                self.assertEqual([(r["name"], r["state"], r["control_points"], r["revisions"], r["problem"])
                                  for r in json.loads(text)],
                                 [("one", "active", 4, 1, None), ("two", "active", 3, 1, None),
                                  ("three", "retired", 2, 1, None)])
                code, stats, _ = self.cli("stats", self.path, "--json")
                stats = json.loads(stats)
                self.assertEqual((stats["by_state"], stats["by_volume"], stats["started_by_day"]),
                                 ({"active": 2, "retired": 1}, {"scan-a": 3}, {"2030-01-02": 3}))
                self.assertNotIn("1234.5", text + self.cli("stats", self.path)[1] + self.cli("list", self.path)[1])
                code, text, err = self.cli("export", self.path, "--out", self.out)
                self.assertEqual((code, err), (0, ""))
                self.assertIn("exported 2 fibers", text)
                self.assertIn("1 retired", text)
                self.assertEqual(sorted(os.listdir(self.out)), sorted([a[2] + ".json", b[2] + ".json",
                                                                       "export.sha256"]))
                d = self.doc(a[2] + ".json")
                self.assertEqual([p["position"] for p in d["control_points"]], pts(4))
                self.assertEqual([p["tags"] for p in d["control_points"]], [["t0"], ["t1"], ["t2"], ["t3"]])
                self.assertEqual(d["line_points"], pts(4))
                self.assertEqual((d["type"], d["version"], d["uuid"], d["filename"], d["tags"], d["username"]),
                                 ("vc3d_fiber", 4, a[2], a[2] + ".json", ["checked"], "ann"))
                self.assertEqual((d["optimization_mode"], d["hv_classification"]),
                                 ("trace", {"manual_tag": "", "automatic_tag": "V"}))
                self.assertEqual(len(d["branches"]), 1)
                br, back = d["branches"][0], self.doc(b[2] + ".json")["branches"][0]
                self.assertEqual((br["control_point_index"], br["branch_file"], br["branch_control_point_index"]),
                                 (1, b[2] + ".json", 1))          # id 5 of fiber two sits in row 1
                self.assertEqual((br["control_point_position"], br["branch_control_point_position"]),
                                 (pts(4)[1], pts(3, 9)[1]))   # the points' own, not the edge's copy
                self.assertEqual((back["control_point_index"], back["branch_file"],
                                  back["branch_control_point_index"]), (1, a[2] + ".json", 1))
                with open(os.path.join(self.out, "export.sha256")) as fh:
                    for line in fh:
                        want, name = line.split()
                        with open(os.path.join(self.out, name), "rb") as f:
                            self.assertEqual(h(f.read()), want)
                with open(self.path, "rb") as fh:
                    self.assertEqual(fh.read(), before)       # the source is byte-identical
                self.assertEqual(sorted(os.listdir(tmp)), ["out", "s.vcobj"])   # and has no side files

    def test_deleted_edges_are_left_out(self):
        for version in (21, 22):
            with self.subTest(schema=version):
                path = os.path.join(self.folder, "%d.vcobj" % version)
                s = Store(path, version)
                a, b = s.fiber("one", pts(4)), s.fiber("two", pts(3))
                s.branch(a, b, 0, 0, state=2)
                s.branch(a, b, 2, 2)
                s.close()
                with V.open_store(path) as con:
                    self.assertEqual([x["control_point_index"] for x in V.Exporter(con).fiber(a[0])["branches"]], [2])

    def test_slim_edges_give_empty_ends(self):
        a, b, _ = self.build(22, slim=True)
        with V.open_store(self.path) as con:
            br = V.Exporter(con).fiber(a[0])["branches"]
        self.assertEqual(len(br), 1)
        self.assertEqual((br[0]["branch_file"], br[0]["control_point_index"], br[0]["control_point_position"]),
                         (b[2] + ".json", None, [None, None, None]))
        self.assertTrue(br[0]["pending"])                     # villa reads an absent approval as pending

    def test_ids_pick_objects_and_report_the_missing(self):
        _, _, c = self.build(22)
        ids, gone = os.path.join(self.dir, "ids.txt"), str(uuid.uuid4())
        with open(ids, "w") as fh:
            fh.write("# wanted\n%s\n%s\tx\n%s\n" % (c[2], gone, c[2]))
        code, text, err = self.cli("export", self.path, "--out", self.out, "--ids", ids)
        self.assertEqual(code, 1)
        self.assertIn("exported 1 fibers", text)
        self.assertIn("%s: not in the store" % gone, err)
        self.assertEqual([p["position"] for p in self.doc(c[2] + ".json")["control_points"]], pts(2, 20))
        with open(ids, "w") as fh:
            fh.write("nonsense\n")
        self.refused("export", self.path, "--out", self.out, "--ids", ids, says="line 1")


class WhatVillaWrites(Base):
    """Fields that villa's own export (formats/FiberJson.cpp) writes and its import reads."""

    def fiber(self, oid, **kw):
        with V.open_store(self.path) as con:
            return V.Exporter(con, **kw).fiber(oid)

    def each(self, **kw):
        for version in (16, 17, 21, 22):
            self.path = os.path.join(self.folder, "%d.vcobj" % version)
            yield Store(self.path, version, **kw)

    def test_coordinates_come_from_the_object(self):
        frame, bind = {"volume_uuid": "scan-b", "scale_factor": 0.25}, {"kind": "made-up"}
        meta = {"source": {"volume_uuid": "old", "scale_factor": 1, "coordinates": {"volume_uuid": "old"},
                           "coordinate_binding": "old"}, "coordinates": frame, "coordinate_binding": bind}
        for s in self.each():
            a = s.fiber("one", pts(2), meta=json.dumps(meta))
            b = s.fiber("two", pts(2), meta=json.dumps(dict(source=meta["source"])))
            s.close()
            d, e = self.fiber(a[0]), self.fiber(b[0])
            self.assertEqual((d["coordinates"], d["coordinate_binding"]), (frame, bind))
            self.assertEqual(e["coordinates"], {"volume_uuid": None, "scale_factor": None})
            for doc in (d, e):
                self.assertFalse({"volume_uuid", "scale_factor"} & set(doc))
            self.assertNotIn("coordinate_binding", e)

    def test_record_fields_win_over_the_imported_file(self):
        src = {"name": "old", "width": 9.0, "width_gap_fraction": 0.9, "optimization_mode": "old",
               "hv_classification": {"score": 3, "manual_tag": "H"}}
        for s in self.each():
            a = s.fiber("old", pts(2), meta=json.dumps({"source": src}))
            s.con.execute("UPDATE objects SET name = 'new'")
            s.con.execute("UPDATE fibers SET width = 0, optimization_mode = '', family = ''")
            s.close()
            d = self.fiber(a[0])
            self.assertEqual((d["name"], d["width"], d["width_gap_fraction"]), ("new", 0, 0.2))
            self.assertNotIn("optimization_mode", d)
            self.assertEqual(d["hv_classification"], {"score": 3, "manual_tag": "", "automatic_tag": ""})

    def test_control_point_ids(self):
        for s in self.each():
            a = s.fiber("one", pts(3), ids=[7, 5, 6])
            s.close()
            self.assertEqual(self.fiber(a[0])["control_point_ids"], [7, 5, 6])

    def test_branch_identity_and_approval(self):
        for s in self.each():
            a, b = s.fiber("one", pts(6)), s.fiber("two", pts(6))
            made = [s.branch(a, b, 0, 1, approval="approved", meta={"auto": True}), s.branch(a, b, 1, 2),
                    s.branch(a, b, 2, 3, approval="rejected"), s.branch(a, b, 3, 4, meta={"auto": True}),
                    s.branch(a, b, 4, 5, meta={"auto": True, "adjacent": True})]
            s.close()
            for me, other in ((a, b), (b, a)):
                d = self.fiber(me[0])
                got = {e["edge_uuid"]: (e["target_uuid"], e["pending"], e.get("auto"))
                       for e in d["branches"] + d["adjacent_branches"]}
                self.assertEqual(got, dict(zip(made, [(other[2], False, None), (other[2], True, None),
                                                      (other[2], True, None), (other[2], True, True),
                                                      (other[2], True, None)])))
                self.assertEqual([e["edge_uuid"] for e in d["adjacent_branches"]], made[4:])

    def test_branch_file_names_the_file_written(self):
        for by_name in (False, True):
            with self.subTest(by_name=by_name):
                self.path = os.path.join(self.folder, "%s.vcobj" % by_name)
                self.out = os.path.join(self.dir, "out%s" % by_name)
                s = Store(self.path, 22)
                a = s.fiber("one", pts(2), filename="same.json")
                b = s.fiber("two", pts(2), filename="same.json")       # taken: falls back to its UUID
                s.branch(a, b, 0, 1)
                s.close()
                self.assertEqual(self.cli("export", self.path, "--out", self.out, *["--by-name"] * by_name)[0], 0)
                for name in os.listdir(self.out):
                    if name.endswith(".json"):
                        d = self.doc(name)
                        self.assertEqual(d["filename"], name)
                        for e in d["branches"]:
                            self.assertEqual(self.doc(e["branch_file"])["uuid"], e["target_uuid"])


class History(Base):
    def positions(self, oid, **kw):
        with V.open_store(self.path) as con:
            return [p["position"] for p in V.Exporter(con, **kw).fiber(oid)["control_points"]]

    def test_deltas_replay_and_materialized_heads(self):
        for materialize in (False, True):
            with self.subTest(materialize=materialize):
                self.path = os.path.join(self.folder, "%s.vcobj" % materialize)
                s = Store(self.path, 17)
                a = s.fiber("one", pts(5))
                s.edit(a[1], pts(5), pts(5, 2))
                s.edit(a[1], pts(5, 2), pts(5, 7), materialize)
                s.close()
                self.assertEqual(self.positions(a[0]), pts(5, 7))
                self.assertEqual(self.positions(a[0], first=True), pts(5))

    def test_sparse_edits_in_a_store_with_history(self):
        """Schema 21 and 22 keep an edited chunk only in geometry_current_chunks, under 32 raw bytes, or only as a
        delta once an earlier revision was restored (villa's restoreGeometryReference)."""
        for version in (21, 22):
            for restored in (False, True):
                with self.subTest(schema=version, restored=restored):
                    self.path = os.path.join(self.folder, "%d%s.vcobj" % (version, restored))
                    s = Store(self.path, version, history=True)
                    a = s.fiber("one", pts(5))
                    s.edit(a[1], pts(5), pts(5, 2))
                    s.edit(a[1], pts(5, 2), pts(5, 7))
                    if restored:
                        s.con.execute("DELETE FROM geometry_current_chunks")
                        s.con.execute("DELETE FROM geometry_materializations")
                    s.close()
                    self.assertEqual(self.positions(a[0]), pts(5, 7))
                    self.assertEqual(self.positions(a[0], first=True), pts(5))

    def test_first_uses_the_first_geometry_of_both_ends(self):
        s = Store(self.path, 17)
        a, b = s.fiber("one", pts(3)), s.fiber("two", pts(3, 9), ids=[7, 5, 6])
        s.branch(a, b, 1, 5)
        rev, text = uuid.uuid4().bytes, dump(s.manifest(pts(4, 50), ids=[8, 7, 6, 5]))      # two's points, rearranged
        s.con.execute("INSERT INTO geometry_revisions VALUES(?, ?, NULL, ?, ?, 2, '2030-01-03T00:00:00Z')",
                      (rev, b[1], h(text), text))
        s.con.execute("UPDATE geometry_heads SET revision_uuid = ? WHERE object_uuid = ?", (rev, b[1]))
        s.close()
        for first, row, at in ((False, 3, pts(4, 50)[3]), (True, 1, pts(3, 9)[1])):
            with V.open_store(self.path) as con:
                br = V.Exporter(con, first).fiber(a[0])["branches"][0]
            self.assertEqual((br["branch_control_point_index"], br["branch_control_point_position"]), (row, at))

    def test_corrupt_delta_is_refused(self):
        s = Store(self.path, 17)
        a = s.fiber("one", pts(5))
        s.edit(a[1], pts(5), pts(5, 2))
        s.con.execute("UPDATE geometry_deltas SET data = CAST(data || x'00' AS BLOB)")
        s.close()
        with self.assertRaisesRegex(V.StoreError, "corrupt payload"):
            self.positions(a[0])
        self.assertEqual(self.positions(a[0], first=True), pts(5))      # the base is still good

    @unittest.skipUnless(importlib.util.find_spec("zstandard"), "needs the zstandard package")
    def test_zstd_reads_and_is_bounded(self):
        import zstandard
        self.assertEqual(V._unzstd(zstandard.compress(b"a" * 100), 100), b"a" * 100)
        self.assertEqual(len(V._unzstd(zstandard.compress(bytes(10 ** 6)), 100)), 101)
        with self.assertRaises(V.StoreError):
            V._unzstd(b"not zstd", 10)

    def test_first_is_the_published_root(self):
        s = Store(self.path, 22)
        s.con.executescript(HISTORY)
        a = s.fiber("one", pts(4))
        for rows, ver, published in ((pts(4, 500), 0, False), (pts(4, 100), 1, True), (pts(4), 2, True)):
            text, rev = dump(s.manifest(rows)), uuid.uuid4().bytes
            s.con.execute("INSERT INTO geometry_revisions VALUES(?, ?, NULL, ?, ?, ?, '2030-01-01T00:00:00Z')",
                          (rev, a[1], bytes.fromhex(h(text)), text, ver))
            if published:
                s.con.execute("INSERT INTO object_revisions(object_uuid, geometry_uuid) VALUES(?, ?)", (a[1], rev))
        s.close()
        self.assertEqual(self.positions(a[0], first=True), pts(4, 100))
        self.assertEqual(self.positions(a[0]), pts(4))

    def test_first_without_history_is_refused(self):
        s = Store(self.path, 21)
        a = s.fiber("one", pts(4))
        s.close()
        with self.assertRaisesRegex(V.StoreError, "no history"):
            self.positions(a[0], first=True)


class Refusals(Base):
    def one(self, version=22, **kw):
        s = Store(self.path, version)
        a = s.fiber("one", pts(4), **kw)
        return s, a

    def test_corrupt_chunk(self):
        for version in (17, 22):
            with self.subTest(schema=version):
                self.path = os.path.join(self.folder, "%d.vcobj" % version)
                self.out = os.path.join(self.dir, "out%d" % version)
                s, a = self.one(version)
                b = s.fiber("two", pts(3, 9))
                good = doubles(pts(4))
                bad = bytes([good[0] ^ 1]) + good[1:]
                key = h(good) if version < 21 else bytes.fromhex(h(good))
                self.assertEqual(s.con.execute("UPDATE geometry_chunks SET data = ? WHERE hash = ?",
                                               (bad, key)).rowcount, 1)
                s.close()
                code, _, err = self.cli("export", self.path, "--out", self.out)
                self.assertEqual(code, 1)
                self.assertIn("fails its SHA-256", err)
                self.assertEqual(sorted(os.listdir(self.out)), [b[2] + ".json", "export.sha256"])

    def test_corrupt_manifest(self):
        s, _ = self.one()
        s.con.execute("UPDATE objects SET data_checksum = ?", ("0" * 64,))
        s.close()
        code, _, err = self.cli("export", self.path, "--out", self.out)
        self.assertEqual(code, 1)
        self.assertIn("corrupt current manifest", err)

    def test_malformed_manifests_give_one_line(self):
        s = Store(self.path, 22)
        good = s.manifest(pts(4))

        def broken(**kw):
            return dict(good, arrays=dict(good["arrays"], control_points=dict(good["arrays"]["control_points"], **kw)))
        cases = [{"kind": "fiber"}, {"kind": "fiber", "arrays": {"control_points": {}}}, broken(shape=[5, 3]),
                 broken(shape=[2, 6]), broken(chunks=None), broken(chunks=["../x"]), broken(dtype="<q9"),
                 broken(tile_shape=[1]), {"kind": "surface", "arrays": {}}]
        for i, man in enumerate(cases):
            s.fiber("bad%d" % i, [], man=man)
        s.fiber("badmeta", pts(2), meta="[1]")
        s.close()
        code, text, err = self.cli("export", self.path, "--out", self.out)
        self.assertEqual(code, 1)
        self.assertIn("exported 0 fibers", text)
        self.assertEqual(len(err.splitlines()), len(cases) + 1, err)
        code, text, _ = self.cli("list", self.path, "--json")
        self.assertEqual(code, 0)
        self.assertIsNotNone(json.loads(text)[-1]["problem"])

    def test_unknown_schemas(self):
        self.one()[0].close()
        self.assertEqual(self.cli("info", self.path)[0], 0)             # the same file, before its number changes
        for version in (0, 15, 18, 20, 23):
            con = sqlite3.connect(self.path)
            con.execute("PRAGMA user_version=%d" % version)
            con.commit()
            con.close()
            for cmd in (["info"], ["list"], ["stats"], ["export", "--out", self.out]):
                with self.subTest(schema=version, cmd=cmd[0]):
                    self.refused(cmd[0], self.path, *cmd[1:], says="store schema %d" % version)
        self.assertFalse(os.path.exists(self.out))

    def test_layout_that_contradicts_its_number(self):
        self.one(17)[0].close()
        con = sqlite3.connect(self.path)
        con.execute("PRAGMA user_version=22")
        con.close()
        self.refused("list", self.path, says="lacks")

    def test_unknown_required_feature(self):
        s, _ = self.one()
        s.con.execute("INSERT INTO store_required_features VALUES('made-up-v9')")
        s.close()
        self.refused("export", self.path, "--out", self.out, says="made-up-v9")
        self.assertEqual(json.loads(self.cli("info", self.path)[1])["unknown_required_features"], ["made-up-v9"])
        self.assertEqual(self.cli("export", self.path, "--out", self.out, "--allow-unknown-features")[0], 0)

    def test_files_that_are_not_stores(self):
        def file(name, data):
            p = os.path.join(self.dir, name)
            with open(p, "wb") as fh:
                fh.write(data)
            return p
        self.refused("info", file("text", b"hello"), says="not an SQLite file")
        self.refused("info", file("empty", b""), says="not an SQLite file")
        self.refused("info", file("packed", b"VCOBJPK2" + bytes(72)), says="packed container")
        self.refused("info", self.folder, says="directory")
        self.refused("info", os.path.join(self.dir, "none"), says="not a file")
        self.refused("info", file("torn", b"SQLite format 3\x00" + b"\xff" * 4096), says="SQLite")
        other = os.path.join(self.dir, "other.db")
        con = sqlite3.connect(other)
        con.execute("CREATE TABLE objects(id)")
        con.commit()
        con.close()
        self.refused("info", other, says="not a vc_object_store")

    def test_write_ahead_log(self):
        s, _ = self.one()
        s.close()
        con = sqlite3.connect(self.path)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA wal_autocheckpoint=0")
        con.execute("UPDATE objects SET name = 'renamed'")
        con.commit()                                         # the new name is only in the log
        self.assertGreater(os.path.getsize(self.path + "-wal"), 0)
        self.refused("list", self.path, says="write-ahead log")
        link = os.path.join(self.dir, "link.vcobj")
        os.symlink(self.path, link)
        self.refused("list", link, says="write-ahead log")   # the log lies beside the real file
        con.close()                                          # the last close folds the log in
        code, text, err = self.cli("list", self.path)
        self.assertEqual(code, 0)
        self.assertIn("renamed", text)
        self.assertIn("note: this store is in write-ahead mode", err)
        self.assertEqual(os.listdir(self.folder), ["s.vcobj"])

    def test_hot_journal(self):
        self.one()[0].close()
        with open(self.path + "-journal", "wb") as fh:
            fh.write(bytes.fromhex("d9d505f920a163d7") + bytes(504))
        self.refused("list", self.path, says="rollback journal")

    def test_store_that_changes_while_read(self):
        self.one()[0].close()
        with self.assertRaisesRegex(V.StoreError, "changed while it was read"):
            with V.open_store(self.path):
                os.utime(self.path, ns=(1, 1))


class OutputFolder(Base):
    def test_hostile_names_stay_inside(self):
        names = ["../../x", "../../x.json", "/abs/x.json", "..\\x.json", ".hidden.json", "con.json", "a\nb.json",
                 "export.sha256", "c:x.json", "good.json", "GOOD.json"]
        s = Store(self.path, 22)
        made = [s.fiber(n, pts(2), filename=n) for n in names]
        s.close()
        before = self.tree()
        code, _, err = self.cli("export", self.path, "--out", self.out, "--by-name")
        self.assertEqual((code, err), (0, ""))
        inside = os.path.relpath(self.out, self.dir) + os.sep
        new = [p for p in self.tree() if p not in before]
        self.assertTrue(all(p.startswith(inside) and os.sep not in p[len(inside):] for p in new), new)
        want = {"good.json", "export.sha256", "export.sha256.json"} | \
            {m[2] + ".json" for m, n in zip(made, names) if n not in ("good.json", "export.sha256")}
        self.assertEqual({p[len(inside):] for p in new}, want)
        code, text, _ = self.cli("list", self.path)          # a newline in a name cannot forge a row
        self.assertEqual(len(text.splitlines()), 1 + len(names))

    def test_default_names_are_uuids(self):
        s = Store(self.path, 17)
        a = s.fiber("../../x", pts(2), filename="../../x.json")
        s.close()
        before = self.tree()
        self.assertEqual(self.cli("export", self.path, "--out", self.out)[0], 0)
        rel = os.path.relpath(self.out, self.dir)
        self.assertEqual(sorted(set(self.tree()) - set(before)),
                         sorted(os.path.join(rel, n) for n in (a[2] + ".json", "export.sha256")))

    def test_existing_files_need_the_flag(self):
        s = Store(self.path, 22)
        a = s.fiber("one", pts(2))
        s.close()
        os.makedirs(self.out)
        mine = os.path.join(self.out, a[2] + ".json")
        with open(mine, "w") as fh:
            fh.write("mine")
        code, _, err = self.cli("export", self.path, "--out", self.out)
        self.assertEqual(code, 1)
        self.assertIn("--overwrite", err)
        with open(mine) as fh:
            self.assertEqual(fh.read(), "mine")
        self.refused("export", self.path, "--out", self.out, says="already holds an export")
        self.assertEqual(self.cli("export", self.path, "--out", self.out, "--overwrite")[0], 0)
        self.assertEqual(self.doc(a[2] + ".json")["uuid"], a[2])

    def test_links_are_not_followed(self):
        s = Store(self.path, 22)
        a = s.fiber("one", pts(2))
        s.close()
        os.makedirs(self.out)
        victim = os.path.join(self.dir, "victim")
        with open(victim, "w") as fh:
            fh.write("keep")
        os.symlink(victim, os.path.join(self.out, a[2] + ".json"))
        self.assertEqual(self.cli("export", self.path, "--out", self.out)[0], 1)
        self.assertEqual(self.cli("export", self.path, "--out", self.out, "--overwrite")[0], 0)
        with open(victim) as fh:
            self.assertEqual(fh.read(), "keep")
        self.assertEqual(self.doc(a[2] + ".json")["uuid"], a[2])

    def test_runs_as_a_script_on_a_path_with_url_characters(self):
        self.path = os.path.join(self.folder, "a#b?c%20d.vcobj")
        s = Store(self.path, 22)
        s.fiber("one", pts(2))
        s.close()
        run = subprocess.run([sys.executable, "-I", SCRIPT, "list", self.path], capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stderr, len(run.stdout.splitlines())), (0, "", 2))
        run = subprocess.run([sys.executable, "-I", SCRIPT, "info", SCRIPT], capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stdout), (2, ""))
        self.assertNotIn("Traceback", run.stderr)


if __name__ == "__main__":
    unittest.main()
