"""kit.planeorder: the plane_order block's rules (each can fail), check over a segment folder, and set's writes."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from kit import planeorder as P


def block(**kw):
    b = P.build("forward", "both", "reader-x", [17, 43], auc_forward=0.71, auc_reversed=0.52, labels_source="labels/a",
                check_method="example-check", check_forward=1.4, check_reversed=0.9, now="2026-12-17T20:00:00Z")
    b.update(kw)
    return b


class Validate(unittest.TestCase):
    def test_good_block(self):
        e, w = P.validate(block())
        self.assertEqual((e, w), ([], []))

    def test_labels_contradict_order(self):
        e, _ = P.validate(block(order="reversed"))
        self.assertTrue(any("labels prefers forward" in m for m in e))
        self.assertTrue(any("without_labels prefers forward" in m for m in e))

    def test_both_disagree_refused(self):
        b = block()
        b["without_labels"]["forward"], b["without_labels"]["reversed"] = 0.5, 0.9
        e, _ = P.validate(b)
        self.assertTrue(any("disagree" in m for m in e))

    def test_lower_is_ink_flips_preference(self):
        b = block(chosen_by="without-labels")
        b.pop("labels")
        b["without_labels"].update(forward=0.5, reversed=0.9, higher_is_ink=False)
        self.assertEqual(P.validate(b)[0], [])

    def test_undecided_margin_warns(self):
        b = block(chosen_by="labels")
        b.pop("without_labels")
        b["labels"].update(auc_forward=0.61, auc_reversed=0.60)
        e, w = P.validate(b)
        self.assertEqual(e, [])
        self.assertTrue(any("undecided" in m for m in w))

    def test_bad_values(self):
        e, _ = P.validate(block(order="sideways", chosen_by="vibes", model="", layers=[5, 5]))
        self.assertEqual(len(e), 4)
        b = block(chosen_by="labels")
        b["labels"]["auc_forward"] = float("nan")
        self.assertTrue(any("finite" in m for m in P.validate(b)[0]))
        self.assertTrue(P.validate("forward")[0])

    def test_margin_boundary(self):
        b = block(chosen_by="labels")
        b.pop("without_labels")
        b["labels"].update(auc_forward=0.02, auc_reversed=0.0)      # a difference of exactly MARGIN is decided
        e, w = P.validate(b)
        self.assertEqual(e, [])
        self.assertFalse(any("undecided" in m for m in w))

    def test_one_bad_auc_is_enough(self):
        for f, r in ((0.7, float("nan")), (float("inf"), 0.5), (1.2, 0.5), (0.7, -0.1)):
            b = block(chosen_by="labels")
            b.pop("without_labels")
            b["labels"].update(auc_forward=f, auc_reversed=r)
            self.assertTrue(any("finite numbers in [0, 1]" in m for m in P.validate(b)[0]), (f, r))
        b = block(chosen_by="without-labels")
        b.pop("labels")
        b["without_labels"]["reversed"] = float("nan")
        self.assertTrue(any("finite numbers" in m for m in P.validate(b)[0]))

    def test_a_number_too_large_for_a_float_is_an_error_and_no_crash(self):
        b = block()
        b["labels"]["auc_forward"] = b["without_labels"]["forward"] = 10 ** 400
        self.assertEqual(sum("finite" in m for m in P.validate(b)[0]), 2)

    def test_empty_names_refused(self):
        b = block()
        b["labels"]["source"] = "  "
        b["without_labels"]["method"] = ""
        e, _ = P.validate(b)
        self.assertTrue(any("source names" in m for m in e))
        self.assertTrue(any("method names" in m for m in e))
        b = block()
        b["labels"]["source"] = 5
        self.assertTrue(any("source names" in m for m in P.validate(b)[0]))

    def test_missing_evidence_blocks(self):
        b = block()
        b.pop("labels")
        b.pop("without_labels")
        e, _ = P.validate(b)
        self.assertTrue(any(m.startswith("labels:") for m in e))
        self.assertTrue(any(m.startswith("without_labels:") for m in e))

    def test_layers_shape(self):
        for lay in ([1], [1, 2, 3], [3, 1], [True, 2], "1,2"):
            self.assertTrue(any(m.startswith("layers") for m in P.validate(block(layers=lay))[0]), lay)

    def test_assumed_warns(self):
        b = {"order": "forward", "chosen_by": "assumed", "model": "m", "layers": [0, 30]}
        e, w = P.validate(b)
        self.assertEqual(e, [])
        self.assertTrue(any("nothing checked" in m for m in w))

    def test_control_file_name_warns(self):
        _, w = P.validate(block(), "seg_reader-x_reverse_171226.tif")
        self.assertTrue(any("control" in m for m in w))
        _, w = P.validate(block(), "seg_reader-x_forward_171226.tif")
        self.assertEqual(w, [])
        _, w = P.validate(block(), "seg_reverse.tif")               # villa also reads a direction at the name's end
        self.assertTrue(any("control" in m for m in w))


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.seg = Path(self.tmp.name)
        (self.seg / "ink").mkdir()
        (self.seg / "ink" / "map.png").write_bytes(b"x")
        (self.seg / "preds").mkdir()
        (self.seg / "preds" / "seg_reader-x_forward_171226.tif").write_bytes(b"x")
        (self.seg / "ink-detections.json").write_text(json.dumps([{"local_file": "ink/map.png", "segment_id": "s"}]))

    def tearDown(self):
        self.tmp.cleanup()

    def test_empty_folder_is_not_ok(self):
        (self.seg / "ink-detections.json").write_text("[]")
        for f in (self.seg / "preds").iterdir():
            f.unlink()
        rep = P.check(self.seg)
        self.assertFalse(rep["ok"], "a folder with no maps checks nothing, so it is not a pass")

    def test_sidecar_without_block(self):
        side = self.seg / "preds" / "seg_reader-x_forward_171226.tif.json"
        side.write_text(json.dumps({"other": 1}))
        P.set_block(self.seg, "ink/map.png", block())
        rep = P.check(self.seg)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["missing"], 1)

    def test_missing_is_not_ok(self):
        rep = P.check(self.seg)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["missing"], 2)
        P.set_block(self.seg, "ink/map.png", block())
        rep = P.check(self.seg)                                      # the prediction file alone is still unrecorded
        self.assertEqual((rep["ok"], rep["missing"]), (False, 1))

    def test_set_then_check(self):
        P.set_block(self.seg, "ink/map.png", block())
        P.set_block(self.seg, "preds/seg_reader-x_forward_171226.tif", block())
        rec = json.loads((self.seg / "ink-detections.json").read_text())[0]
        self.assertEqual(rec["plane_order"]["order"], "forward")
        self.assertEqual(rec["segment_id"], "s")                     # the rest of the record is kept
        self.assertTrue((self.seg / "preds" / "seg_reader-x_forward_171226.tif.json").is_file())
        rep = P.check(self.seg)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(len(rep["items"]), 2)

    def test_set_refuses_bad_block_and_unknown_map(self):
        with self.assertRaises(P.PlaneOrderError):
            P.set_block(self.seg, "ink/map.png", block(order="reversed"))
        with self.assertRaises(P.PlaneOrderError):
            P.set_block(self.seg, "ink/other.png", block())
        self.assertNotIn("plane_order", json.loads((self.seg / "ink-detections.json").read_text())[0])

    def test_file_name_that_is_no_text(self):
        (self.seg / "ink-detections.json").write_text(json.dumps([{"local_file": 5, "plane_order": block()}]))
        self.assertEqual(P.check(self.seg)["items"][0]["status"], "ok")

    def test_name_the_output_cannot_hold_is_escaped(self):
        (self.seg / "ink-detections.json").write_text(json.dumps([{"local_file": "\ud800.png"}]))
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="utf-8")
        with contextlib.redirect_stdout(out):
            self.assertEqual(P.main(["check", str(self.seg)]), 1)
        out.flush()
        self.assertIn(b"\\ud800.png", raw.getvalue())

    def set_cli(self, name, *more, chosen="assumed"):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = P.main(["set", str(self.seg), name, "--order", "forward", "--chosen-by", chosen, "--model", "m",
                           "--layers", "0", "5", *more])
        return code, err.getvalue()

    def tree(self):
        return {str(p): p.read_bytes() for p in self.seg.rglob("*") if p.is_file()}

    def test_a_bad_sidecar_is_refused_before_anything_is_written(self):
        name = "preds/seg_reader-x_forward_171226.tif"
        (self.seg / "ink-detections.json").write_text(json.dumps([{"local_file": name}]))
        for bad in ("[1]", "null", "{", "[" * 200000):
            with self.subTest(bad[:5]):
                (self.seg / (name + ".json")).write_text(bad)
                before = self.tree()
                self.assertEqual(self.set_cli(name)[0], 2)
                self.assertEqual(self.tree(), before)

    def test_a_sidecar_keeps_its_other_keys(self):
        name = "preds/seg_reader-x_forward_171226.tif"
        (self.seg / (name + ".json")).write_text('{"other": 1}')
        self.assertEqual(self.set_cli(name)[0], 0)
        self.assertEqual(json.loads((self.seg / (name + ".json")).read_text())["other"], 1)

    def test_no_sidecar_outside_the_folder(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "preds"
            out.mkdir()
            (out / "x.tif").write_bytes(b"x")
            (self.seg / "link").symlink_to(d)
            for name, more in ((str(out / "x.tif"), ()), ("link/preds/x.tif", ()),
                               (str(out / "x.tif"), ("--sidecar",))):
                with self.subTest(name):
                    code, err = self.set_cli(name, *more)
                    self.assertEqual(code, 2)
                    self.assertIn("outside", err)
                    self.assertFalse((out / "x.tif.json").exists())

    def test_no_sidecar_for_a_mistyped_name(self):
        code, err = self.set_cli("preds/typo.tif")
        self.assertEqual(code, 2)
        self.assertIn("not a file", err)
        self.assertFalse((self.seg / "preds" / "typo.tif.json").exists())

    def test_deeply_nested_json_is_no_crash(self):
        (self.seg / "preds" / "seg_reader-x_forward_171226.tif.json").write_text("[" * 200000)
        self.assertEqual(P.check(self.seg)["errors"], 1)
        (self.seg / "ink-detections.json").write_text("[" * 200000)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(P.main(["check", str(self.seg)]), 2)

    def test_evidence_that_would_be_dropped_is_refused(self):
        before = self.tree()
        for chosen, more in (("assumed", ("--auc-forward", "0.4", "--auc-reversed", "0.7")),
                             ("without-labels", ("--auc-reversed", "0")),
                             ("assumed", ("--check-reversed", "0")), ("labels", ("--check-forward", "1"))):
            with self.subTest(chosen=chosen, more=more):
                code, err = self.set_cli("ink/map.png", *more, chosen=chosen)
                self.assertEqual(code, 2)
                self.assertIn("were given", err)
        self.assertEqual(self.tree(), before)

    def test_cli(self):
        self.assertEqual(P.main(["check", str(self.seg)]), 1)
        rc = P.main(["set", str(self.seg), "ink/map.png", "--order", "forward", "--chosen-by", "labels",
                     "--model", "m", "--layers", "17", "43", "--auc-forward", "0.7", "--auc-reversed", "0.5",
                     "--labels-source", "labels/a"])
        self.assertEqual(rc, 0)
        rc = P.main(["set", str(self.seg), "preds/seg_reader-x_forward_171226.tif", "--order", "forward",
                     "--chosen-by", "assumed", "--model", "m", "--layers", "17", "43"])
        self.assertEqual(rc, 0)
        self.assertEqual(P.main(["check", str(self.seg)]), 0)
        self.assertEqual(P.main(["template"]), 0)


if __name__ == "__main__":
    unittest.main()
