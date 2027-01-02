"""kit.modelcard: the made-up good card passes, the bad one is refused fault by fault, the raw template is refused,
every required field is missed when it alone is gone, and what cannot be parsed is refused and never guessed."""
import ast
import contextlib
import copy
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from kit import modelcard as M

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "modelcard"
FM, BLOCK = M._example()


def kinds(rep):
    return [(i["kind"], i["field"]) for i in rep["items"]]


def gaps(rep):
    return [x for x in kinds(rep) if x[0] in M.GAPS]


def report(fm=None, **changes):
    """The report of the made-up example with dotted block paths changed ('__' for '.')."""
    b = copy.deepcopy(BLOCK)
    for path, v in changes.items():
        M._set(b, path.replace("__", "."), v)
    return M.check_text(M.render({**FM, **(fm or {})}, b))


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = M.main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


class Fixtures(unittest.TestCase):
    def test_good_card_passes(self):
        code, out, _ = run("check", FIX / "good")
        self.assertEqual(code, 0, out)
        self.assertIn("COMPLETE", out)
        self.assertEqual(run("check", FIX / "good" / "README.md")[0], 0)

    def test_bad_card_names_each_planted_fault_and_no_other(self):
        rep = M.check(FIX / "bad")
        self.assertEqual(sorted(gaps(rep)), sorted([
            ("CHECK", "license"), ("CHECK", "license"),
            ("CONFLICT", "base_models"),
            ("WRONG", "training.volumes[0].voxel_um"),
            ("UNKNOWN", "training.label_source"),
            ("CONFLICT", "training.held_out[0]"),
            ("WRONG", "weights[0].sha256"),
            ("WRONG", "input.normalisation"), ("MISSING", "input.normalization"),
            ("CONFLICT", "input.layers"), ("CONFLICT", "input.depth_order"),
            ("CONFLICT", "input.value_range"), ("WRONG", "input.voxel_um"),
            ("PLACEHOLDER", "output.meaning"), ("WRONG", "output.is_a_reading"),
            ("MISSING", "run"), ("MISSING", "known_failures"), ("PLACEHOLDER", "line 9")]))
        self.assertEqual(run("check", FIX / "bad")[0], 1)

    def test_raw_template_is_refused_at_every_slot(self):
        self.assertEqual((FIX / "template.md").read_text(encoding="utf-8"), M.template())
        code, out, _ = run("check", FIX / "template.md")
        self.assertEqual(code, 1)
        found = {f for k, f in gaps(M.check_text(M.template())) if k == "PLACEHOLDER"}
        slots = {p.replace("[]", "[0]") for p in M.REQUIRED}
        self.assertEqual(slots - found, {"scroll_model_card", "weights", "base_models", "training.volumes",
                                         "training.held_out", "output.is_a_reading", "known_failures"})
        self.assertIn("known_failures[0]", found)

    def test_template_in_the_form_is_the_one_the_command_prints(self):
        doc = (ROOT / M.SPEC).read_text(encoding="utf-8")
        self.assertIn("````markdown\n" + M.template() + "````", doc)
        for path in M.REQUIRED:
            self.assertIn(f"`{path}`", doc)


class Required(unittest.TestCase):
    def test_each_field_removed_alone_is_caught_alone(self):
        self.assertEqual(gaps(report()), [])
        for path in M.REQUIRED:
            with self.subTest(path):
                if path == "license":
                    text = M.render({k: v for k, v in FM.items() if k != path}, BLOCK)
                else:
                    text = M.render(FM, M.without(BLOCK, path))
                self.assertEqual(gaps(M.check_text(text)), [("MISSING", path.replace("[]", "[0]"))])

    def test_unknown_is_a_gap_and_not_an_error(self):
        for path in M.REQUIRED:
            if path in ("scroll_model_card", "output.is_a_reading"):
                continue
            with self.subTest(path):
                b, fm = copy.deepcopy(BLOCK), dict(FM)
                if path == "license":
                    fm["license"] = "unknown"
                else:
                    M._set(b, path.replace("[]", ".0"), "unknown")
                self.assertEqual(gaps(M.check_text(M.render(fm, b))), [("UNKNOWN", path.replace("[]", "[0]"))])

    def test_empty_and_null_are_missing(self):
        for v in ("", "  ", None):
            self.assertEqual(gaps(report(run=v)), [("MISSING", "run")])
        self.assertEqual(gaps(report(weights=[])), [("MISSING", "weights")])
        self.assertEqual(gaps(report(training__volumes=[])), [("MISSING", "training.volumes")])

    def test_dashes_and_invisible_text_are_no_answers(self):
        for v, kind in (("-", "PLACEHOLDER"), ("--", "PLACEHOLDER"), ("\u200b", "MISSING"), (" \ufeff ", "MISSING"),
                        ("not known", "UNKNOWN"), ("Not known.", "UNKNOWN"), ("\u200bunknown", "UNKNOWN")):
            with self.subTest(v):
                self.assertEqual(gaps(report(run=v)), [(kind, "run")])
        self.assertEqual(gaps(report(known_failures=["-", "\u200b", "not known"])),
                         [("PLACEHOLDER", "known_failures[0]"), ("WRONG", "known_failures[1]"),
                          ("UNKNOWN", "known_failures[2]")])
        self.assertEqual(gaps(report(input__normalization="none", run="a - b")), [])

    def test_empty_bases_and_held_out_are_answers(self):
        rep = report(base_models=[], training__held_out=[])
        self.assertEqual(gaps(rep), [])
        self.assertIn(("NOTE", "training.held_out"), kinds(rep))

    def test_no_block_names_every_field(self):
        rep = M.check_text("---\nlicense: mit\n---\n# A card\n")
        got = {f for k, f in kinds(rep) if k == "MISSING"}
        self.assertIn("scroll-model-card", got)
        self.assertLessEqual({p for p in M.REQUIRED if "[]" not in p} - {"license", "scroll_model_card"}, got)

    def test_wrongly_marked_block_is_pointed_at(self):
        text = M.render(FM, BLOCK).replace("json scroll-model-card", "json")
        self.assertTrue(any("looks like it" in i["message"] for i in M.check_text(text)["items"]))

    def test_no_front_matter(self):
        self.assertEqual(gaps(M.check_text(M.render(FM, BLOCK).split("---\n", 2)[2])),
                         [("MISSING", "front matter"), ("MISSING", "license")])


class Contradictions(unittest.TestCase):
    def test_license_against_sources(self):
        for card, data, flagged in (("mit", "cc-by-nc-4.0", True), ("cc-by-4.0", "cc-by-nc-4.0", True),
                                    ("cc-by-nc-4.0", "cc-by-nc-4.0", False), ("cc-by-nc-sa-4.0", "cc-by-nc-4.0", False),
                                    ("cc-by-nc-4.0", "cc-by-nc-sa-4.0", True), ("mit", "apache-2.0", False),
                                    ("apache-2.0", "gpl-3.0", True), ("gpl-3.0", "gpl-3.0", False),
                                    ("cc-by-nc-nd-4.0", "cc-by-nc-nd-4.0", True), ("mit", "llama3", True)):
            with self.subTest(card=card, data=data):
                rep = report({"license": card}, training__data_license=data)
                self.assertEqual(gaps(rep), [("CHECK", "license")] if flagged else [])
        rep = report({"license": "mit"}, base_models__0__license="cc-by-nc-4.0", training__data_license="mit")
        self.assertEqual(gaps(rep), [("CHECK", "license")])
        self.assertIn("not legal advice", rep["items"][0]["message"])

    def test_license_list_and_explanation(self):
        self.assertEqual(gaps(report({"license": "mit"}, training__data_license=["mit", "cc-by-nc-4.0"])),
                         [("CHECK", "license")])
        rep = report({"license": "mit"}, explained={"license": "the made-up owners agreed in writing"})
        self.assertEqual(gaps(rep), [])
        self.assertTrue(any("owners agreed" in i["message"] for i in rep["items"]))
        self.assertEqual(gaps(report(explained={"training.held_out": "because"})),
                         [("WRONG", "explained.training.held_out")])
        for why in ("", "unknown", "TODO", "-", "\u200b", "not known"):
            with self.subTest(why):
                rep = report({"license": "mit"}, explained={"license": why})
                self.assertEqual(sorted(gaps(rep)), [("CHECK", "license"), ("WRONG", "explained")])

    def test_license_names(self):
        self.assertEqual(gaps(report({"license": "CC BY-NC 4.0"})), [("WRONG", "license")])
        self.assertEqual(gaps(report({"license": "cc-by-nc-4"})), [("WRONG", "license")])
        self.assertEqual(gaps(report(training__data_license="free to use")), [("WRONG", "training.data_license")])
        self.assertEqual(gaps(report(training__data_license="other: Toy Terms")), [("CHECK", "license")])
        self.assertEqual(gaps(report({"license": "other"})),
                         [("MISSING", "license_name"), ("MISSING", "license_link"), ("CHECK", "license")])

    def test_held_out_scroll_under_another_spelling(self):
        for a, b in (("PHerc. Paris 4", "Scroll 1"), ("PHerc0172", "PHerc 172"), ("Scroll 5", "PHerc. 0172")):
            with self.subTest(a):
                rep = report(training__volumes__0__scroll=a, training__held_out__0__scroll=b)
                self.assertEqual(gaps(rep), [("CONFLICT", "training.held_out[0]")])
        self.assertNotEqual(M.scroll_key("PHerc0332"), M.scroll_key("PHerc3320"))

    def test_parts_of_one_scroll(self):
        def rep(a, b):
            held = {"scroll": "Toy Scroll 9001", **({"part": b} if b else {})}
            vol = {**BLOCK["training"]["volumes"][0], **({"part": a} if a else {})}
            return report(training__volumes=[vol], training__held_out=[held])
        self.assertEqual(gaps(rep("segments a", "segment b")), [])
        for a, b in (("segment b", "Segment B"), (None, "segment b"), ("segment a", None)):
            self.assertEqual(gaps(rep(a, b)), [("CONFLICT", "training.held_out[0]")])
        r = report(training__volumes__0__scroll="PHerc9175A", training__held_out__0__scroll="PHerc9175B")
        self.assertEqual(gaps(r), [])
        self.assertIn(("NOTE", "training.held_out[0]"), kinds(r))

    def test_same_scan_under_two_names(self):
        rep = report(training__held_out=[{"scroll": "Toy Scroll 9002", "scan_id": "19990101000000"}])
        self.assertEqual(gaps(rep), [("CONFLICT", "training.held_out[0]")])

    def test_value_range_and_dtype(self):
        for dtype, rng, want in (("uint8", [0, 256], "CONFLICT"), ("uint8", [-1, 1], "CONFLICT"),
                                 ("uint8", [0, 1], "CONFLICT"), ("uint8", [0, 99.5], "CONFLICT"),
                                 ("uint8", [0, 200], None), ("uint16", [0, 65535], None), ("float32", [0, 1], None),
                                 ("float32", [-3.5, 3.5], None), ("float32", [1, 1], "WRONG"), ("uint8", [0], "WRONG"),
                                 ("uint8", ["0", "255"], "WRONG"), ("uint8", [False, True], "WRONG")):
            with self.subTest(dtype=dtype, rng=rng):
                self.assertEqual(gaps(report(input__dtype=dtype, input__value_range=rng)),
                                 [(want, "input.value_range")] if want else [])
        self.assertEqual(gaps(report(input__dtype="byte")), [("WRONG", "input.dtype")])

    def test_voxel_size_units(self):
        for v, unit in ((0.00791, "millimeters"), (7.91e-6, "meters"), (2399, "nanometers"), (9362.0, "nanometers"),
                        (1e-12, "outside"), (0, "not a voxel"), (-8, "not a voxel"), ("7.91", "not a number"),
                        (True, "not a number"), (float("inf"), "not a number")):
            with self.subTest(v):
                self.assertIn(unit, M.voxel_problem(v))
        for v in (1.1, 2.399, 7.91, 9.362, 32, 0.3, 200):
            self.assertIsNone(M.voxel_problem(v))
        self.assertEqual(gaps(report(input__voxel_um=[9.5, 7.5])), [("WRONG", "input.voxel_um")])

    def test_a_number_too_large_for_a_float_is_wrong_and_no_crash(self):
        big = 10 ** 400
        self.assertEqual(gaps(report(training__volumes__0__voxel_um=big)), [("WRONG", "training.volumes[0].voxel_um")])
        self.assertEqual(gaps(report(input__voxel_um=[7.5, big])), [("WRONG", "input.voxel_um")])
        self.assertEqual(gaps(report(input__value_range=[0, big])), [("WRONG", "input.value_range")])

    def test_inference_voxel_against_training(self):
        rep = report(input__voxel_um=[2.3, 2.5])
        self.assertEqual(gaps(rep), [("CHECK", "voxel_um")])
        self.assertEqual(gaps(report(input__voxel_um=[2.3, 2.5], explained={"voxel_um": "rescaled inside"})), [])
        self.assertEqual(gaps(report(input__voxel_um=[8.2, 9.0])), [])

    def test_layout(self):
        self.assertEqual(gaps(report(input__axes="CZYX")), [("CONFLICT", "input.axes")])
        self.assertEqual(gaps(report(input__axes="NNZYX")), [("WRONG", "input.axes")])
        self.assertEqual(gaps(report(input__axes="NCTYX")), [("CONFLICT", "input.axes")])
        self.assertEqual(gaps(report(input__layers=16)), [("CONFLICT", "input.layers")])
        self.assertEqual(gaps(report(input__layers=True)), [("WRONG", "input.layers")])
        self.assertEqual(gaps(report(input__shape=[1, 1, 0, 128, 128])), [("WRONG", "input.shape")])
        self.assertEqual(gaps(report(input__shape=["any", 1, "any", 128, 128], input__layers="any")), [])
        self.assertEqual(gaps(report(input__depth_order="sideways")), [("WRONG", "input.depth_order")])

    def test_raw_ct_needs_no_layers_and_no_order(self):
        b = M.without(BLOCK, "input.layers")
        b["input"].update(kind="ct-volume", depth_order="not-applicable")
        self.assertEqual(gaps(M.check_text(M.render(FM, b))), [])
        b["input"]["kind"] = "other"
        self.assertEqual(gaps(M.check_text(M.render(FM, b))), [])
        b["input"].update(kind="ct-volume", depth_order="forward")
        self.assertEqual(gaps(M.check_text(M.render(FM, b))), [("CONFLICT", "input.depth_order")])

    def test_front_matter_base_model(self):
        self.assertEqual(gaps(report({"base_model": "example/toy-base"})), [])
        self.assertEqual(gaps(report({"base_model": "example/other"})), [("CONFLICT", "base_models")])
        self.assertEqual(gaps(report({"base_model": "example/toy-base"}, base_models=[])), [("CONFLICT", "base_models")])

    def test_sha256(self):
        good = BLOCK["weights"][0]["sha256"]
        for sha in (good[:-1], good[:-1] + "g", "0" * 64, M._EMPTY_SHA):
            self.assertEqual(gaps(report(weights__0__sha256=sha)), [("WRONG", "weights[0].sha256")])
        self.assertEqual(gaps(report(weights__0__sha256=good.upper())), [])
        two = [{"file": "a.pt", "sha256": good}, {"file": "b.pt", "sha256": good}]
        self.assertEqual(gaps(report(weights=two)), [("CONFLICT", "weights[1].sha256")])
        for name in ("../a.pt", "/a.pt"):
            self.assertEqual(gaps(report(weights__0__file=name)), [("WRONG", "weights[0].file")])

    def test_weights_in_the_folder_are_hashed(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d) / "m"
            shutil.copytree(FIX / "good", d)
            self.assertTrue(M.check(d)["ok"])
            sha = M.file_sha256(d / "toyreader.bin")
            (d / "toyreader.bin").write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:"
                                              + sha.encode() + b"\nsize 39\n")
            self.assertTrue(M.check(d)["ok"])
            (d / "toyreader.bin").write_bytes(b"other bytes")
            self.assertEqual(gaps(M.check(d)), [("CONFLICT", "weights[0].sha256")])
            (d / "toyreader.bin").unlink()
            self.assertIn(("NOTE", "weights[0].file"), kinds(M.check(d)))

    def test_wrong_types_and_misspellings(self):
        self.assertEqual(gaps(report(training="later")), [("WRONG", "training")])
        self.assertEqual(gaps(report(weights="toy.pt")), [("WRONG", "weights")])
        self.assertEqual(gaps(report(weights=["toy.pt"])), [("WRONG", "weights[0]")])
        self.assertEqual(gaps(report(training__volumes__0__scan_id=19990101000000)),
                         [("WRONG", "training.volumes[0].scan_id")])
        self.assertEqual(gaps(report(licence="mit")), [("WRONG", "licence")])
        self.assertEqual(gaps(report(scroll_model_card="9")), [("WRONG", "scroll_model_card")])
        self.assertEqual(gaps(report(known_failures=["ok", "TODO", 3, "unknown"])),
                         [("PLACEHOLDER", "known_failures[1]"), ("WRONG", "known_failures[2]"),
                          ("UNKNOWN", "known_failures[3]")])


class Unreadable(unittest.TestCase):
    def refused(self, text, words):
        with self.assertRaises(M.ModelCardError) as cm:
            M.check_text(text)
        self.assertIn(words, str(cm.exception))

    def test_front_matter(self):
        for body, words in (("license: mit\nlicense: mit", "twice"), ("license mit", "expected 'key: value'"),
                            ("license: &a mit", "outside what the checker reads"), ("license: |\n  mit", "outside"),
                            ("license: no", "yes/no"), ("license:\tmit", "a tab"), ("- mit", "belongs to no key"),
                            ("license: mit\n  and more", "several lines"), ("base_model:\n  name: x", "expected '- item'"),
                            ("license: 'mit", "quoted"), ("base_model: [a, [b]]", "plain [a, b]"),
                            ("license: a: b", "outside")):
            with self.subTest(body):
                self.refused(f"---\n{body}\n---\n", words)
        self.refused("---\nlicense: mit\n", "never closes")

    def test_front_matter_read(self):
        fm, unread, first = M.front_matter('---\nlicense: "mit"   # why\nbase_model: [a/b, c/d]\ndatasets:\n- x/y\n'
                                           "widget:\n- text: {a: 1}\n---\nbody\n")
        self.assertEqual(fm, {"license": "mit", "base_model": ["a/b", "c/d"], "datasets": ["x/y"]})
        self.assertEqual((unread, first), (["widget"], 9))

    def test_block(self):
        good = M.render(FM, BLOCK)
        self.refused(good.replace('"weights"', '"run": "a", "weights"'), "'run' twice")
        self.refused(good.replace("8.0", "NaN"), "not JSON")
        self.refused(good.replace('"run":', '"run"'), "is not JSON")
        self.refused(good + good.split("# Card")[1], "two scroll-model-card blocks")
        self.refused("```json scroll-model-card\n[1]\n```\n", "must be a JSON object")
        self.refused("```json scroll-model-card\n{}\n", "never closes")
        self.refused("```json scroll-model-card\n" + "[" * 200000 + "\n```\n", "cannot be read")

    def test_a_block_quoted_in_a_longer_fence_is_not_the_card(self):
        text = M.render(FM, BLOCK)
        self.assertIsNone(M.find_block("````markdown\n" + text + "````\n")[0])

    def test_exit_2(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run("check", d)[0], 2)
            p = Path(d) / "README.md"
            p.write_bytes(b"\xff\xfe\x00")
            code, out, err = run("check", p, "--json")
            self.assertEqual((code, json.loads(out)["ok"]), (2, False))
            self.assertIn("not UTF-8", err)
            p.write_bytes(b"---\r\nlicense: mit\r\n---\r\n")
            self.assertEqual(run("check", p)[0], 1)
            p.write_bytes(b"x" * (M.MAX_BYTES + 1))
            self.assertEqual(run("check", p)[0], 2)


class Command(unittest.TestCase):
    def test_selftest_passes_and_can_fail(self):
        code, out, _ = run("selftest")
        self.assertEqual(code, 0, out)
        keep = M._limits
        try:
            M._limits = lambda lid: set()
            code, out, _ = run("selftest")
        finally:
            M._limits = keep
        self.assertEqual(code, 1)
        self.assertIn("open license over noncommercial data", out)

    def test_text_the_output_cannot_hold_is_escaped(self):
        b = copy.deepcopy(BLOCK)
        for path in ("training.volumes.0.scroll", "training.held_out.0.scroll"):      # its message prints the name
            M._set(b, path, "\ud800 \u03b1 9001")
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "README.md").write_text(M.render(FM, b), encoding="utf-8")
            for enc in ("utf-8", "ascii"):
                raw = io.BytesIO()
                out = io.TextIOWrapper(raw, encoding=enc)
                with contextlib.redirect_stdout(out):
                    code = M.main(["check", d])
                out.flush()
                self.assertEqual(code, 1)
                self.assertIn(b"\\ud800", raw.getvalue())
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="ascii")
        M._say("\ud800 \u03b1", out)
        out.flush()
        self.assertEqual(raw.getvalue().strip(), b"\\ud800 \\u03b1")

    def test_template_and_json(self):
        self.assertEqual(run("template")[:2], (0, M.template()))
        code, out, _ = run("check", FIX / "good", "--json")
        self.assertEqual((code, json.loads(out)["ok"], json.loads(out)["gaps"]), (0, True, 0))

    def test_standard_library_only(self):
        import sys
        tree = ast.parse((ROOT / "kit" / "modelcard.py").read_text(encoding="utf-8"))
        mods = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        mods |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertLessEqual(mods, set(sys.stdlib_module_names))


if __name__ == "__main__":
    unittest.main()
