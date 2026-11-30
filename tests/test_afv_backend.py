"""afv_backend: backend command lines, logical AFV identity ignoring the uuid, and difference reporting."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "fibrs"))
import afv_backend as B  # noqa: E402


def write_afv(path, fibres, uuid="u-1"):
    """A minimal AFV in the generator's schema: (family, (N, 3) xyz points) per fibre, one block each."""
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE fibers(id INTEGER PRIMARY KEY, name TEXT, family TEXT, point_count INTEGER, length REAL);
        CREATE TABLE blocks(id INTEGER PRIMARY KEY, fiber_id INTEGER, first_segment INTEGER, points BLOB);
        CREATE VIRTUAL TABLE block_bounds USING rtree(id, min_x, max_x, min_y, max_y, min_z, max_z);""")
    db.execute("INSERT INTO metadata VALUES ('uuid', ?)", (json.dumps(uuid),))
    db.execute("INSERT INTO metadata VALUES ('source', '\"AVF_SPLINE_GENERATOR\"')")
    for i, (fam, p) in enumerate(fibres, 1):
        p = np.asarray(p, "<f8")
        db.execute("INSERT INTO fibers VALUES (?, ?, ?, ?, ?)", (i, f"f{i}", fam, len(p), 0.0))
        db.execute("INSERT INTO blocks VALUES (?, ?, 0, ?)", (i, i, p.tobytes()))
        lo, hi = p.min(0), p.max(0)
        db.execute("INSERT INTO block_bounds VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (i, lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]))
    db.commit()
    db.close()


LINE_V = [(10, 10, z) for z in range(0, 40)]
LINE_H = [(x, 20, 15) for x in range(0, 40)]


class TestCommands(unittest.TestCase):
    def test_same_flags_both_backends(self):
        args = ["--predictions", "p.npy", "--voxel-size-um", "9.362"]
        o, oe = B.tracer_cmd("original", "o.afv", "w", args, original_path="/x", threads=4, py="py")
        f, fe = B.tracer_cmd("fibrs", "o.afv", "w", args, fibrs_bin="/bin/fibrs", threads=4)
        self.assertEqual(o[:3], ["py", "-m", "avf_spline_generator"])
        self.assertEqual(oe, {"PYTHONPATH": "/x"})
        self.assertEqual(f[0], "/bin/fibrs")
        self.assertEqual(o[3:], f[1:-2])           # identical tracer flags
        self.assertEqual(f[-2:], ["--device", "cpu"])  # the original's default device, passed explicitly

    def test_unknown_backend(self):
        with self.assertRaises(ValueError):
            B.tracer_cmd("other", "o", "w", [])


@unittest.skipIf(np is None, "needs numpy")
class TestCompare(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def test_uuid_ignored(self):
        a, b = self.d / "a.afv", self.d / "b.afv"
        write_afv(a, [("V", LINE_V), ("H", LINE_H)], uuid="one")
        write_afv(b, [("V", LINE_V), ("H", LINE_H)], uuid="two")
        r = B.compare(a, b)
        self.assertTrue(r["logically_identical"])
        self.assertTrue(r["exact"]["identical"])
        self.assertEqual(r["metadata_differing"], {})

    def test_other_metadata_difference_counts(self):
        a, b = self.d / "a.afv", self.d / "b.afv"
        write_afv(a, [("V", LINE_V)], uuid="one")
        write_afv(b, [("V", LINE_V)], uuid="two")
        db = sqlite3.connect(b)
        db.execute("UPDATE metadata SET value = '\"other\"' WHERE key = 'source'")
        db.commit()
        db.close()
        r = B.compare(a, b)
        self.assertFalse(r["logically_identical"])
        self.assertIn("source", r["metadata_differing"])
        self.assertTrue(r["exact"]["identical"])     # same fibres: only the metadata check catches it

    def test_difference_can_fail(self):
        a, b = self.d / "a.afv", self.d / "b.afv"
        write_afv(a, [("V", LINE_V), ("H", LINE_H)])
        moved = [(x + 3, y, z) for x, y, z in LINE_V]   # 3 voxels away: inside 4, outside 1 and 2
        write_afv(b, [("V", moved), ("H", LINE_H)])
        r = B.compare(a, b, dists=(1, 4))
        self.assertFalse(r["logically_identical"])
        self.assertFalse(r["exact"]["identical"])
        v = r["near"]["families"]["V"]
        self.assertEqual(v["recall@1"], 0.0)
        self.assertEqual(v["recall@4"], 1.0)
        self.assertEqual(r["near"]["families"]["H"]["recall@1"], 1.0)

    def test_stats(self):
        a = self.d / "a.afv"
        write_afv(a, [("V", LINE_V), ("H", LINE_H)])
        s = B.family_stats(a)
        self.assertEqual(s["V"], {"fibres": 1, "points": 40, "length_vox": 39.0})

    def test_measured_run(self):
        r = B.run_measured([sys.executable, "-c", "x = bytearray(50 << 20)"])
        self.assertEqual(r["returncode"], 0)
        self.assertGreater(r["peak_rss_mib"], 40)


if __name__ == "__main__":
    unittest.main()
