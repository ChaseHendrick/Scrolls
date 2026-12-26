"""winddir.py: a whole run on small synthetic predictions, the checks that withdraw a call, and the shipped table."""
import contextlib
import csv
import http.client
import importlib.util
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "scripts" / "spiralsense"
HAVE = all(importlib.util.find_spec(m) for m in ("numpy", "scipy", "skimage", "numcodecs"))


@unittest.skipUnless(HAVE, "needs numpy, scipy, scikit-image and numcodecs")
class WindDir(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(FOLDER))
        cls.addClassCleanup(sys.path.remove, str(FOLDER))
        import winddir
        cls.w = winddir

    def store(self, folder, sense, rings=False, blank=False, name="20250101000000-surface-m7-L0-th0.2.zarr", level=1):
        """A 16-plane prediction holding one synthetic spiral in every plane, and its center line."""
        import numpy as np
        w = self.w
        img, cx, cy, _ = w.sc.synthetic(sense, rings)
        img = (img > 0).astype("uint8") * (0 if blank else 1)
        scale = 2 if level == 1 else 4
        root = Path(folder) / name / str(level)
        root.mkdir(parents=True)
        ch, codec = 256, w.sc.numcodecs.Blosc()
        h, wd = img.shape
        (root / ".zarray").write_text(json.dumps({"shape": [16, h, wd], "chunks": [16, ch, ch], "dtype": "|u1",
                                                  "compressor": codec.get_config(), "dimension_separator": "/"}))
        pad = np.zeros((-(-h // ch) * ch, -(-wd // ch) * ch), "uint8")
        pad[:h, :wd] = img
        for j in range(pad.shape[0] // ch):
            for i in range(pad.shape[1] // ch):
                p = root / "0" / str(j)
                p.mkdir(parents=True, exist_ok=True)
                block = np.repeat(pad[None, j * ch:(j + 1) * ch, i * ch:(i + 1) * ch], 16, 0)
                (p / str(i)).write_bytes(codec.encode(block.tobytes()))
        line = Path(folder) / "line.json"
        line.write_text(json.dumps({"control_points": [{"z": z, "y": cy * scale, "x": cx * scale}
                                                       for z in (0, 16 * scale - 1)]}))
        return root.parent, line

    def go(self, folder, m7, line, *extra):
        out = Path(folder) / "out.json"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.w.main(["--m7", str(m7), "--line", str(line), "--planes", "3", "--workers", "1",
                                          "--out", str(out), *extra]), 0)
        return json.loads(out.read_text())

    def test_each_direction_is_called_end_to_end(self):
        for sense in ("CW", "ACW"):
            for level, name in ((1, "20250101000000-surface-m7-L0-th0.2.zarr"),
                                (0, "20250101000000-surface-m7-L2-th0.2.zarr")):
                with self.subTest(sense=sense, level=level), tempfile.TemporaryDirectory() as d:
                    m7, line = self.store(d, sense, name=name, level=level)
                    r = self.go(d, m7, line)
                    self.assertEqual(r["call"], sense)
                    self.assertTrue(r["mirror_flips"])
                    self.assertEqual(r["volume"], "20250101000000")

    def test_rings_and_blank_planes_abstain_and_write_no_spec(self):
        for kw in ({"rings": True}, {"blank": True}):
            with self.subTest(**kw), tempfile.TemporaryDirectory() as d:
                m7, line = self.store(d, "CW", **kw)
                spec = Path(d) / "spiral-inputs.json"
                r = self.go(d, m7, line, "--spec", str(spec), "--name", "Toy", "--voxel-um", "9.6")
                self.assertEqual(r["call"], "abstain")
                self.assertIn("fewer than 5", r["reason"])
                self.assertFalse(spec.exists())

    def test_spec_holds_villas_required_fields_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            m7, line = self.store(d, "ACW")
            spec = Path(d) / "spiral-inputs.json"
            extra = ("--spec", str(spec), "--name", "Toy", "--voxel-um", "9.6", "--no-control")
            self.assertEqual(self.go(d, m7, line, *extra)["shuffled"], "not run")
            got = json.loads(spec.read_text())
            self.assertEqual(got, {"schema_version": 1, "volume_uuid": "20250101000000",
                                   "scroll": {"name": "Toy", "voxel_size_um": 9.6, "spiral_outward_sense": "ACW"},
                                   "umbilicus": {"path": "umbilicus.json"}})
            self.assertEqual(set(json.loads((Path(d) / "umbilicus.json").read_text())["control_points"][0]),
                             {"z", "y", "x"})
            with self.assertRaises(SystemExit):
                self.go(d, m7, line, *extra)

    def test_the_checks_withdraw_a_call(self):
        v = self.w.verdict
        good = {"votes": [10, 0, 0, 10], "shuffled": [0, 0, 0, 0]}
        self.assertEqual(v([good])["call"], "CW")
        same = v([{"votes": [30, 0, 5, 0], "shuffled": [0, 0, 0, 0]}])  # mirrored planes also say CW
        self.assertEqual(same["call"], "abstain")
        self.assertIn("mirrored", same["reason"])
        shuffled = v([{"votes": [10, 0, 0, 10], "shuffled": [6, 0, 0, 6]}])
        self.assertEqual(shuffled["call"], "abstain")
        self.assertIn("shuffled", shuffled["reason"])
        self.assertIn("under 0.8", v([{"votes": [4, 2, 2, 3], "shuffled": [0] * 4}])["reason"])
        self.assertEqual(v([])["call"], "abstain")

    def test_shuffling_the_wedges_removes_the_full_turns(self):
        w = self.w
        img, cx, cy, pitch = w.sc.synthetic("CW", False)
        img = (img > 0).astype("uint8")
        self.assertGreater(sum(w.votes(img, cx, cy, pitch, img.shape[0])), 0)
        self.assertEqual(sum(w.votes(w.shuffle_wedges(img, cx, cy, 7), cx, cy, pitch, img.shape[0])), 0)

    def test_every_table_row_follows_the_rule(self):
        with open(self.w.TABLE, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 27)
        self.assertEqual(len({r["volume"] for r in rows}), 27)
        for r in rows:
            with self.subTest(scroll=r["scroll"]):
                self.assertEqual(self.w.decide(int(r["votes_cw"]), int(r["votes_acw"])) or "abstain", r["call"])
                self.assertIn(r["volume"], r["m7"])
                self.assertIn(r["volume"], r["center_line"])
                if r["catalog"] and r["call"] != "abstain":
                    self.assertEqual(r["call"], r["catalog"])
        self.assertEqual(self.w.lookup("pherc0343")["volume"], "20250521140437")
        with self.assertRaises(SystemExit):
            self.w.lookup("PHerc9999")

    def test_a_cut_off_download_is_read_again_and_a_missing_chunk_is_not(self):
        from unittest import mock
        w, body = self.w, mock.MagicMock()
        body.__enter__.return_value.read.side_effect = [http.client.IncompleteRead(b"ab", 5), b"whole"]
        with mock.patch.object(w.sc.time, "sleep"), mock.patch.object(w.sc.urllib.request, "urlopen", return_value=body):
            self.assertEqual(w.read("https://example.org/0/1"), b"whole")
        gone = urllib.error.HTTPError("https://example.org/0/1", 404, "gone", {}, None)
        with mock.patch.object(w.sc.urllib.request, "urlopen", side_effect=gone) as u:
            self.assertIsNone(w.read("https://example.org/0/1", missing_ok=True))
            self.assertEqual(u.call_count, 1)
        with mock.patch.object(w.sc.time, "sleep"), mock.patch.object(w.sc.urllib.request, "urlopen", side_effect=OSError("x")):
            with self.assertRaisesRegex(RuntimeError, "could not read"):
                w.read("https://example.org/0/1")

    def test_a_refused_chunk_is_not_an_empty_one(self):
        from unittest import mock
        w = self.w
        no = urllib.error.HTTPError("https://example.org/0/1", 403, "Forbidden", {}, None)
        with mock.patch.object(w.sc.time, "sleep"), mock.patch.object(w.sc.urllib.request, "urlopen", side_effect=no) as u:
            with self.assertRaisesRegex(RuntimeError, "403"):
                w.read("https://example.org/0/1", missing_ok=True)
            self.assertEqual(u.call_count, 5)

    def test_missing_chunks_are_counted_and_a_store_without_any_is_no_abstention(self):
        import shutil
        with tempfile.TemporaryDirectory() as d:
            m7, line = self.store(d, "CW")
            (m7 / "1" / "0" / "0" / "0").unlink()
            r = self.go(d, m7, line)
            self.assertEqual((r["call"], r["chunks_missing"]), ("CW", 3))       # one chunk, read for three planes
            shutil.rmtree(m7 / "1" / "0")
            with self.assertRaisesRegex(SystemExit, "no chunk"):
                self.go(d, m7, line)

    def test_wrong_arguments_are_refused(self):
        for argv in ([], ["--scroll", "PHerc0343", "--m7", "a", "--line", "b"], ["--m7", "a"],
                     ["--scroll", "PHerc0343", "--planes", "0"], ["--m7", "a", "--line", "b", "--spec", "s.json"],
                     ["--scroll", "PHerc0343", "--out", "/no/such/folder/out.json"]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e:
                self.w.main(argv)
            self.assertEqual(e.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
