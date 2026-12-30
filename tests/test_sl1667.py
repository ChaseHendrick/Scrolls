"""The PHerc. 1667 wrapper of the self-label loop: fold units, the merge gate between two runs, and score's VOID
without the merge record."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:  # the core kit is standard library only
    np = None

REPO = Path(__file__).resolve().parents[1]
P = REPO / "scripts" / "letters" / "selflabel" / "pherc1667.py"


def load():
    spec = importlib.util.spec_from_file_location("sl_1667", P)
    m = importlib.util.module_from_spec(spec)
    sys.modules["sl_1667"] = m
    spec.loader.exec_module(m)
    return m


def onehot(k):
    v = np.full(24, -9.0)
    v[k] = 0.0
    return list(v)


@unittest.skipIf(np is None, "numpy not installed")
class SL1667Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load()

    def boxes(self):
        out = []
        for seg, col, n in (("w018", 17, 3), ("w018", 18, 2), ("w018", 19, 2), ("w023", 16, 1)):
            for j in range(n):
                out.append({"id": f"{seg}:c{col}:l0:{j}", "segment": seg, "column": col, "line": 0, "index": j,
                            "letter": "Α", "box": [0, 1, 0, 1]})
        return {"note": "test", "boxes": out}

    def test_foldunits_alternate_over_columns_and_keep_the_map(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "b.json", Path(d) / "f.json"
            src.write_text(json.dumps(self.boxes()))
            rec = self.m.foldunits(src, dst)
            self.assertEqual({u: r["fold"] for u, r in rec.items()},
                             {"w018-c17": "A", "w018-c18": "B", "w018-c19": "A", "w023-c16": "B"})
            new = json.loads(dst.read_text())["boxes"]
            self.assertTrue(all(b["map_segment"] in ("w018", "w023") for b in new))
            self.assertEqual([b["letter"] for b in new], [b["letter"] for b in self.boxes()["boxes"]])
            # a line lies in one fold unit, so no box's readers trained on its own pseudo-label
            units = {(b["map_segment"], b["column"], b["line"]): b["segment"] for b in new}
            self.assertEqual(len(units), len(set(units.values())))

    def test_foldunits_keeps_only_the_units_named(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "b.json", Path(d) / "f.json"
            src.write_text(json.dumps(self.boxes()))
            rec = self.m.foldunits(src, dst, ["w018-c18", "w023-c16"])
            self.assertEqual({u: (r["fold"], r["boxes"]) for u, r in rec.items()},
                             {"w018-c18": ("A", 2), "w023-c16": ("B", 1)})
            self.assertEqual(len(json.loads(dst.read_text())["boxes"]), 3)
            with self.assertRaises(SystemExit) as cm:
                self.m.foldunits(src, dst, ["w018-c18", "w018-c99"])
            self.assertIn("w018-c99", str(cm.exception.code))

    def test_foldunits_refuses_a_letter_in_both_folds(self):
        """One column seen on two segments: units a-c1 A, a-c2 B, b-c1 A keep column 1 in one fold; without a-c2,
        b-c1 falls in fold B and column 1's letters would train the models that read them."""
        def box(seg, col, j):
            return {"id": f"{seg}:c{col}:l3:{j}", "segment": seg, "column": col, "line": 3, "index": j, "letter": "Α",
                    "box": [0, 1, 0, 1]}
        both = [box("a", 1, 0), box("a", 1, 1), box("a", 2, 0), box("b", 1, 1)]
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "b.json", Path(d) / "f.json"
            src.write_text(json.dumps({"boxes": both}))
            self.assertEqual({u: r["fold"] for u, r in self.m.foldunits(src, dst).items()},
                             {"a-c1": "A", "a-c2": "B", "b-c1": "A"})
            dst.unlink()
            with self.assertRaises(SystemExit) as cm:
                self.m.foldunits(src, dst, ["a-c1", "b-c1"])
            self.assertIn("1 letter(s) of column 1", str(cm.exception.code))
            self.assertFalse(dst.exists())                       # refused before anything is written
            src.write_text(json.dumps({"boxes": [both[0], both[3]]}))   # the column on both, no letter twice
            self.assertEqual(len(self.m.foldunits(src, dst)), 2)

    def test_text_turns_unknown_letters_and_gaps_into_question_marks(self):
        """The line format of github.com/nerln/pherc1667-letters, on made-up lines."""
        lines = [{"column": 9, "line": 2, "letters": "ΣΑ·ΒΓ", "states": ["certain", "uncertain", "trace", "restored", "deleted"],
                  "gap_before": []},
                 {"column": 9, "line": 1, "letters": "ΚΑΙ", "states": ["certain"] * 3, "gap_before": [0, 2]},
                 {"column": 10, "line": 4, "letters": "ΤΟ", "states": ["above_line", "certain"]}]
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "e.json", Path(d) / "text.json"
            src.write_text(json.dumps(lines), encoding="utf-8")
            self.m.text(src, dst)
            res = json.loads(dst.read_text(encoding="utf-8"))
        self.assertEqual(res, {"columns": {"9": [{"line": 1, "letters": "?ΚΑ?Ι"}, {"line": 2, "letters": "ϹΑ??Γ"}],
                                           "10": [{"line": 4, "letters": "ΤΟ"}]}})
        # what C3 makes of it: no letter counts across a gap
        lm = self.m.S.UnigramLM(np.zeros(24))
        bits, n = self.m.S.c3_bits(["?".join(L["letters"] for L in res["columns"]["9"])], lm, need=1)
        self.assertEqual(n, 2)                                   # Α after Κ, Α after Ϲ
        self.assertAlmostEqual(bits, np.log2(24))
        with self.assertRaises(SystemExit):
            self.m.edition_text([{"column": 1, "line": 1, "letters": "ΑΒ", "states": ["certain"]}])

    def write_run(self, root, reads, sham=True, digest="d0"):
        (root / "r0").mkdir(parents=True)
        (root / "lines.json").write_text(json.dumps({"lines": [], "digest": digest}))
        (root / "r0" / "read.json").write_text(json.dumps({"read": reads, "between": reads}))
        if sham:
            (root / "sham" / "r1").mkdir(parents=True)
            (root / "sham" / "r1" / "dec.json").write_text("{}")

    def test_merge_copies_sham_and_records_agreement(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a", Path(d) / "b"
            reads = {f"x{i}": onehot(i % 24) for i in range(50)}
            self.write_run(a, reads, sham=False)
            self.write_run(b, reads)
            rec = self.m.merge(a, b)
            self.assertTrue(rec["ok"])
            self.assertEqual(rec["agree"], 1.0)
            self.assertTrue((a / "sham" / "r1" / "dec.json").exists())

    def test_merge_gate_fails_when_jobs_disagree(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a", Path(d) / "b"
            ra = {f"x{i}": onehot(0) for i in range(50)}
            rb = {f"x{i}": onehot(0 if i < 45 else 1) for i in range(50)}
            self.write_run(a, ra, sham=False)
            self.write_run(b, rb)
            rec = self.m.merge(a, b)
            self.assertFalse(rec["ok"])
            self.assertEqual(rec["agree"], 0.9)

    def test_merge_gate_passes_at_exactly_the_bar(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a", Path(d) / "b"
            ra = {f"x{i}": onehot(0) for i in range(50)}
            rb = {f"x{i}": onehot(0 if i < 49 else 1) for i in range(50)}
            self.write_run(a, ra, sham=False)
            self.write_run(b, rb)
            rec = self.m.merge(a, b)
            self.assertEqual(rec["agree"], 0.98)
            self.assertTrue(rec["ok"])

    def test_merge_gate_fails_when_the_jobs_prepared_different_lines(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a", Path(d) / "b"
            reads = {f"x{i}": onehot(0) for i in range(50)}
            self.write_run(a, reads, sham=False)
            self.write_run(b, reads, digest="other")
            rec = self.m.merge(a, b)
            self.assertFalse(rec["ok"])

    def test_merge_refuses_a_second_sham(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a", Path(d) / "b"
            reads = {"x": onehot(0)}
            self.write_run(a, reads)
            self.write_run(b, reads)
            with self.assertRaises(SystemExit):
                self.m.merge(a, b)

    def test_score_voids_without_the_merge_record(self):
        m = self.m
        fake = {"note": "t", "boxes": 10, "lines": 2, "gates": {}, "verdict": "CLIMBS", "digest": "x",
                "rounds": {"lm": [{"round": 0, "raw": 0.6, "decoded": 0.7}]}}
        orig = m.loop.score
        m.loop.score = lambda *a, **k: json.loads(json.dumps(fake))
        try:
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / "r0").mkdir()
                res = m.score(d, "unused", Path(d) / "s.json", "unused")
                self.assertEqual(res["verdict"], "VOID")
                (Path(d) / "r0" / "jobs-agree.json").write_text(json.dumps({"agree": 1.0, "boxes": 10, "ok": True}))
                res = m.score(d, "unused", Path(d) / "s.json", "unused")
                self.assertEqual(res["verdict"], "CLIMBS")
                self.assertAlmostEqual(res["reported"]["raw_o5_error"], 0.4)
                (Path(d) / "r0" / "jobs-agree.json").write_text(json.dumps({"agree": 1.0, "boxes": 5, "ok": True}))
                res = m.score(d, "unused", Path(d) / "s.json", "unused")
                self.assertEqual(res["verdict"], "VOID")   # the agreement covers too few boxes
                for bad in ({"agree": 0.9, "boxes": 10, "same_lines": True, "ok": False},
                            {"agree": 1.0, "boxes": 10, "same_lines": False, "ok": False}):
                    (Path(d) / "r0" / "jobs-agree.json").write_text(json.dumps(bad))
                    res = m.score(d, "unused", Path(d) / "s.json", "unused")
                    self.assertEqual(res["verdict"], "VOID")   # a present record that says the Jobs disagree
        finally:
            m.loop.score = orig


@unittest.skipIf(np is None, "numpy not installed")
class CropsAndPrepTests(unittest.TestCase):
    """crops.py cuts the boxes from a map; loop.py prep keeps only geometry and blanked crops."""

    def test_crops_then_prep_blank_every_letter(self):
        import importlib
        sl = REPO / "scripts" / "letters" / "selflabel"
        sys.path.insert(0, str(sl))
        try:
            crops = importlib.import_module("crops")
            loop = importlib.import_module("loop")
        finally:
            sys.path.remove(str(sl))
        boxes = {"boxes": []}
        for col, seg in ((1, "sA"), (2, "sB")):
            for j in range(3):
                boxes["boxes"].append({"id": f"{seg}:c{col}:l0:{j}", "segment": seg, "column": col, "line": 0,
                                       "index": j, "letter": "ΑΒΓ"[j], "box": [100, 186, 100 + 60 * j, 160 + 60 * j],
                                       "line_pitch": 172.0, "prev": "?", "next": "?"})
        rng = np.random.default_rng(0)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for seg in ("sA", "sB"):
                (d / "maps" / seg).mkdir(parents=True)
                np.save(d / "maps" / seg / "map.npy", rng.random((600, 500)).astype(np.float32))
            items = crops.crops(boxes, d / "maps")
            between = crops.crops(boxes, d / "maps", shift_rows=0.5)
            self.assertEqual(len(items), 6)
            self.assertEqual(items[0][3], "Α")                        # the crop file still holds the letter
            self.assertTrue(all(g.dtype == np.uint8 for *_, g in items))
            self.assertFalse(np.array_equal(items[0][4], between[0][4]))
            # the fold-unit file is cut from the same maps (map_segment) into the same crops
            (d / "b0.json").write_text(json.dumps(boxes), encoding="utf-8")
            load().foldunits(d / "b0.json", d / "folds.json")
            again = crops.crops(json.loads((d / "folds.json").read_text(encoding="utf-8")), d / "maps")
            self.assertEqual([x[:4] for x in again], [x[:4] for x in items])
            self.assertTrue(all(np.array_equal(x[4], y[4]) for x, y in zip(again, items)))
            import maplook
            maplook.save_dev(items, d / "crops.npz")
            maplook.save_dev(between, d / "between.npz")
            (d / "boxes.json").write_text(json.dumps(boxes), encoding="utf-8")
            rec = loop.prep(d / "boxes.json", d / "crops.npz", d / "between.npz", d / "run")
            self.assertEqual((rec["boxes"], rec["lines"], rec["unlab"]), (6, 2, 6))
            self.assertEqual(set(maplook.load_dev(d / "run" / "unlab.npz")["letter"]), {"?"})
            self.assertNotIn("letter", (d / "run" / "lines.json").read_text(encoding="utf-8"))
            with self.assertRaises(SystemExit):
                loop.prep(d / "boxes.json", d / "crops.npz", d / "between.npz", d / "run2", exclude=["sB"])


if __name__ == "__main__":
    unittest.main()
