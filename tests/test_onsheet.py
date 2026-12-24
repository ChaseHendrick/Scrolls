import email.message
import gzip
import io
import json
import shutil
import urllib.error
import urllib.request
import urllib.response
import tempfile
import tracemalloc
import unittest
import zlib
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)                       # sibling test helpers import by module name
sys.path.insert(0, os.path.dirname(_HERE))      # this folder's kit comes first

try:
    import numpy as np
    import tifffile
except ImportError:          # the map tools' numerical dependencies
    np = None

from kit import onsheet as os_


def make_volume(root, n=128, radii=(20, 40, 60), chunk=32):
    """Level 0 of a zarr v2 uint8 array: cylinders about the z axis at (64, 64), one voxel either side of each
    radius, chunks uncompressed under '/' keys."""
    z, y, x = np.mgrid[0:n, 0:n, 0:n]
    r = np.hypot(x - 64, y - 64)
    vol = np.zeros((n, n, n), np.uint8)
    for R in radii:
        vol[np.abs(r - R) <= 1.0] = 255
    lv = Path(root) / "0"
    lv.mkdir(parents=True)
    (lv / ".zarray").write_text(json.dumps({"shape": [n] * 3, "chunks": [chunk] * 3, "dtype": "|u1",
                                            "compressor": None, "dimension_separator": "/", "zarr_format": 2,
                                            "order": "C", "fill_value": 0, "filters": None}))
    for a in range(n // chunk):
        for b in range(n // chunk):
            for c in range(n // chunk):
                block = vol[a * chunk:(a + 1) * chunk, b * chunk:(b + 1) * chunk, c * chunk:(c + 1) * chunk]
                if block.any():
                    p = lv / str(a) / str(b)
                    p.mkdir(parents=True, exist_ok=True)
                    (p / str(c)).write_bytes(block.tobytes())
    return Path(root)


def make_mesh(folder, radii=(40, 50), rows=40, cols=90):
    """A tifxyz of one winding per radius: rows along z (20 to 100), columns around the axis."""
    xs, ys, zs, ranges = [], [], [], []
    for R in radii:
        th = np.linspace(0, 2 * np.pi, cols, endpoint=False)
        zz = np.linspace(20, 100, rows)
        Z, T = np.meshgrid(zz, th, indexing="ij")
        xs.append(64 + R * np.cos(T))
        ys.append(64 + R * np.sin(T))
        zs.append(Z)
        ranges.append([len(ranges) * cols, (len(ranges) + 1) * cols])
    folder = Path(folder)
    folder.mkdir(parents=True)
    for name, arr in zip("xyz", (np.hstack(xs), np.hstack(ys), np.hstack(zs))):
        tifffile.imwrite(str(folder / f"{name}.tif"), arr.astype(np.float32))
    (folder / "meta.json").write_text(json.dumps({"winding_column_ranges": ranges,
                                                  "component_winding_ids": [10, 11][:len(radii)]}))
    return folder


@unittest.skipIf(np is None, "numpy and tifffile are needed")
class OnSheetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.vol = make_volume(Path(cls.tmp.name) / "pred.zarr")
        cls.mesh = make_mesh(Path(cls.tmp.name) / "fit.tifxyz")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_on_sheet_passes_and_between_sheets_fails(self):
        rec = os_.check(self.mesh, str(self.vol), level=0, per_winding=300)
        by = {r["winding"]: r for r in rec["windings"]}
        self.assertAlmostEqual(rec["spacing_l0"], 20, delta=2)
        self.assertEqual(by[10]["verdict"], "PASS")
        self.assertGreater(by[10]["seated"], 0.95)
        self.assertLess(max(by[10]["displaced_plus"], by[10]["displaced_minus"]), 0.05)
        self.assertEqual(by[11]["verdict"], "FAIL")       # half a spacing off: the check can fail
        self.assertEqual(rec["passing"], [10])

    def test_outside_the_volume_is_void(self):
        rec = {"inside_share": 0.1, "spacing_l0": 20, "seated": 1.0, "displaced_plus": 0, "displaced_minus": 0}
        self.assertEqual(os_.verdict(rec)[0], "VOID")
        rec.update(inside_share=1.0, spacing_l0=None)
        self.assertEqual(os_.verdict(rec)[0], "VOID")

    def test_a_seated_winding_with_seated_controls_fails(self):
        rec = {"inside_share": 1.0, "spacing_l0": 4, "seated": 0.9, "displaced_plus": 0.8, "displaced_minus": 0.1}
        self.assertEqual(os_.verdict(rec)[0], "FAIL")    # a solid block, not sheets

    def test_normals_are_radial(self):
        x, y, z, _ = os_.read_tifxyz(self.mesh)
        x, y, z = x[:, :90], y[:, :90], z[:, :90]       # winding 10's columns
        n, ok = os_.grid_normals(x, y, z)
        r = np.stack([x - 64, y - 64, np.zeros_like(x)], -1)
        r /= np.linalg.norm(r, axis=-1, keepdims=True)
        dots = np.abs((n[ok] * r[ok]).sum(-1))
        self.assertGreater(dots.min(), 0.99)
        self.assertFalse(ok[0].any() or ok[:, 0].any())

    def test_one_read_seated_matches_the_per_offset_rule_and_cache_is_speed_only(self):
        vol = os_.Volume(str(self.vol), 0)
        rng = np.random.default_rng(3)
        pts = rng.uniform(0, 128, size=(400, 3))
        hit, inside = os_.seated(vol, pts)
        zyx = np.rint(pts[:, ::-1]).astype(np.int64)
        ref = np.zeros(len(zyx), bool)
        for o in os_.offsets(max(1, int(round(os_.TOL_L0)))):
            ref |= vol.values(zyx + o)[0] > 0                 # the rule as first written: one read per offset
        self.assertTrue(np.array_equal(hit, ref))
        self.assertTrue(np.array_equal(inside, vol.values(zyx)[1]))
        small = os_.check(self.mesh, str(self.vol), level=0, per_winding=300, cache=1, workers=1)
        big = os_.check(self.mesh, str(self.vol), level=0, per_winding=300, cache=4096, workers=16)
        self.assertEqual(small["windings"], big["windings"])
        self.assertLessEqual(big["chunks_read"], small["chunks_read"])

    def test_cli(self):
        out = Path(self.tmp.name) / "rec.json"
        with redirect_stdout(io.StringIO()):
            code = os_.main(["check", str(self.mesh), "--volume", str(self.vol), "--level", "0", "--out", str(out)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.read_text())["passing"], [10])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(os_.main(["check", str(self.mesh), "--volume", str(self.vol), "--level", "0",
                                       "--windings", "11"]), 1)
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()):
            os_.main(["check", str(self.mesh)])                       # no --volume: refused

    def run_cli(self, *args, mesh=None, vol=None):
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = os_.main(["check", str(mesh or self.mesh), "--volume", str(vol or self.vol), "--level", "0", *args])
        return code, err.getvalue()

    def test_bad_arguments_are_refused_with_exit_2_not_1(self):
        # exit 1 means "no winding passed", so nothing else may end with it, a traceback included
        for args, words in ((("--windings", "ten"), "whole numbers"), (("--windings", ""), "whole numbers"),
                            (("--windings", "10,999"), "no winding 999"),
                            (("--per-winding", "0"), "1 or more"), (("--cache", "0"), "1 or more"),
                            (("--center", "nan,1"), "finite"),
                            (("--center", "64,64", "--sectors", "361"), "1 to 360"),
                            (("--center", "1,1", "--umbilicus", "x.txt"), "not both"),
                            (("--out", str(Path(self.tmp.name) / "no" / "r.json")), "existing folder")):
            code, err = self.run_cli(*args)
            self.assertEqual(code, 2, args)
            self.assertIn(words, err)
            self.assertNotIn("Traceback", err)

    def test_bad_surfaces_are_refused(self):
        for n, meta in enumerate(({"winding_column_ranges": [[0, 500]], "component_winding_ids": [1]},
                                  {"winding_column_ranges": [[-90, 90]], "component_winding_ids": [1]},
                                  {"winding_column_ranges": [[0, 90], [90, 180]], "component_winding_ids": [1, 1]},
                                  {"winding_column_ranges": [5], "component_winding_ids": [1]}, [])):
            d = Path(self.tmp.name) / f"bad{n}"
            shutil.copytree(self.mesh, d)
            (d / "meta.json").write_text(json.dumps(meta))
            self.assertEqual(self.run_cli(mesh=d)[0], 2, meta)
        d = Path(self.tmp.name) / "sizes"
        shutil.copytree(self.mesh, d)
        tifffile.imwrite(str(d / "z.tif"), np.zeros((3, 3), np.float32))
        self.assertIn("one size", self.run_cli(mesh=d)[1])
        d = Path(self.tmp.name) / "cut"
        shutil.copytree(self.mesh, d)
        (d / "x.tif").write_bytes((d / "x.tif").read_bytes()[:-50])
        self.assertEqual(self.run_cli(mesh=d)[0], 2)

    def test_an_all_empty_surface_is_refused(self):
        d = Path(self.tmp.name) / "empty.tifxyz"
        shutil.copytree(self.mesh, d)
        for c in "xyz":
            tifffile.imwrite(str(d / f"{c}.tif"), np.full((40, 180), -1, np.float32))
        code, err = self.run_cli(mesh=d)
        self.assertEqual(code, 2)
        self.assertIn("no valid vertex", err)

    def test_the_record_names_the_sample_it_used(self):
        rec = os_.check(self.mesh, str(self.vol), level=0, per_winding=50, seed=7)
        self.assertEqual((rec["rule"]["per_winding"], rec["rule"]["seed"]), (50, 7))
        self.assertEqual(os_.RULE["per_winding"], os_.PER_WINDING)

    def test_out_leaves_a_neighbour_part_file_alone(self):
        other = Path(self.tmp.name) / "keep.part"
        other.write_text("mine")
        self.assertEqual(self.run_cli("--out", str(Path(self.tmp.name) / "keep.json"))[0], 0)
        self.assertEqual(other.read_text(), "mine")

    def test_out_may_not_be_a_file_of_the_input(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            mesh, vol = t / "m", t / "v"
            shutil.copytree(self.mesh, mesh)
            shutil.copytree(self.vol, vol)
            line = t / "line.txt"
            line.write_text("64 64 0\n64 64 100\n")
            chunk = next(p for p in (vol / "0").glob("*/*/*"))
            (t / "soft").symlink_to(mesh / "x.tif")
            os.link(mesh / "y.tif", t / "hard")
            (t / "softchunk").symlink_to(chunk)
            os.link(chunk, t / "hardchunk")
            (t / "volume").symlink_to(vol)
            before = {p: p.read_bytes() for p in t.rglob("*") if p.is_file()}
            outs = [mesh / n for n in ("x.tif", "y.tif", "z.tif", "meta.json")]
            outs += [t / "soft", t / "hard", line, vol / "0" / ".zarray", vol / "new.json", chunk, t / "softchunk",
                     t / "hardchunk", t / "volume" / "0" / "new", t / "m" / ".." / "m" / "z.tif"]
            with mock.patch.object(os_, "check", side_effect=AssertionError("no work may be done")):
                for out in outs:
                    code, err = self.run_cli("--umbilicus", str(line), "--out", str(out), mesh=mesh, vol=vol)
                    self.assertEqual(code, 2, out)
                    self.assertIn("may not replace a file of the input", err, out)
            self.assertEqual({p: p.read_bytes() for p in t.rglob("*") if p.is_file()}, before)
            other = t / "other"
            other.write_text("old")
            os.link(other, t / "other2")                    # a second name of its own does not make it an input
            for _ in range(2):                              # beside the mesh, and again over the first record
                self.assertEqual(self.run_cli("--out", str(mesh / "onsheet.json"), mesh=mesh, vol=vol)[0], 0)
            self.assertEqual(self.run_cli("--out", str(other), mesh=mesh, vol=vol)[0], 0)
            self.assertEqual(json.loads(other.read_text())["passing"], [10])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs named pipes")
    def test_a_mesh_file_that_is_not_regular_is_refused(self):
        for name in ("x.tif", "y.tif", "z.tif", "meta.json"):
            for make in (os.mkfifo, os.mkdir, lambda p: None):
                with tempfile.TemporaryDirectory() as t:
                    d = Path(t) / "m"
                    shutil.copytree(self.mesh, d)
                    (d / name).unlink()
                    make(d / name)
                    code, err = self.run_cli(mesh=d)
                    self.assertEqual(code, 2, name)
                    self.assertIn(f"{name}: missing, or not a regular file", err)

    def test_out_never_writes_through_a_link(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            victim, target = t / "victim", t / "out" / "r.json"
            victim.write_text("mine")
            target.parent.mkdir()
            for planted in (target, Path(f"{target}.part"), target.with_suffix(".part")):
                planted.symlink_to(victim)
            os_.write_record({"a": 1}, target)
            self.assertEqual(victim.read_text(), "mine")
            self.assertFalse(target.is_symlink())
            self.assertEqual(json.loads(target.read_text()), {"a": 1})
            names = sorted(p.name for p in target.parent.iterdir())
            with mock.patch("os.replace", side_effect=OSError("full")), self.assertRaises(OSError):
                os_.write_record({"a": 2}, target)
            self.assertEqual(sorted(p.name for p in target.parent.iterdir()), names)      # nothing left behind
            self.assertEqual(json.loads(target.read_text()), {"a": 1})


@unittest.skipIf(np is None, "numpy and tifffile are needed")
class VolumeTest(unittest.TestCase):
    META = {"shape": [4, 4, 4], "chunks": [2, 2, 2], "dtype": "|u1", "compressor": None,
            "dimension_separator": "/", "zarr_format": 2, "order": "C", "fill_value": 0, "filters": None}

    def folder(self, tmp, **change):
        lv = Path(tmp) / "0"
        lv.mkdir(exist_ok=True)
        (lv / ".zarray").write_text(json.dumps(dict(self.META, **change)))
        return tmp

    def test_layouts_that_would_be_misread_are_refused(self):
        with tempfile.TemporaryDirectory() as t:
            os_.Volume(self.folder(t), 0)
            for change in ({"order": "F"}, {"filters": [{"id": "delta"}]}, {"fill_value": 255}, {"zarr_format": 3},
                           {"dtype": "<u2"}, {"shape": [4, 4]}, {"chunks": [0, 2, 2]}, {"chunks": [4096] * 3}):
                with self.assertRaises(os_.OnSheetError, msg=str(change)):
                    os_.Volume(self.folder(t, **change), 0)

    def test_missing_volume_and_plain_http_are_refused(self):
        with tempfile.TemporaryDirectory() as t, self.assertRaises(os_.OnSheetError):
            os_.Volume(t, 0)
        with mock.patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("no request may be made")):
            with self.assertRaisesRegex(os_.OnSheetError, "https"):
                os_.Volume("http://example.invalid/p.zarr", 0)

    def remote(self, answers):
        """A Volume whose https requests get `answers` in turn: bytes, a status, (status, address) or an exception."""
        answers = [json.dumps(self.META).encode()] + list(answers)

        def https_open(handler, req):
            self.assertEqual(handler._context.verify_mode.name, "CERT_REQUIRED")
            self.assertIsNotNone(req.timeout)
            self.asked.append(req.full_url)
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            head = email.message.Message()
            if isinstance(a, tuple):
                a, head["Location"] = a
            code, body = (200, a) if isinstance(a, bytes) else (a, b"")
            r = urllib.response.addinfourl(io.BytesIO(body), head, req.full_url, code)
            r.msg = "made up"
            return r

        self.asked = []
        for p in (mock.patch("urllib.request.HTTPSHandler.https_open", https_open), mock.patch("time.sleep"),
                  mock.patch("urllib.request.HTTPHandler.http_open", side_effect=AssertionError("plain http"))):
            p.start()
            self.addCleanup(p.stop)
        return os_.Volume("https://example.invalid/p.zarr", 0)

    def test_remote_chunks_retries_and_missing_chunks(self):
        vol = self.remote([503, 429, ConnectionResetError(), b"\x01" * 8, 404])
        self.assertEqual(vol.values([[0, 0, 0]])[0].tolist(), [1])
        self.assertEqual(vol.values([[3, 3, 3]])[0].tolist(), [0])

    def test_a_refused_request_is_not_retried_and_a_long_answer_is_cut(self):
        with self.assertRaises(urllib.error.HTTPError):
            self.remote([400]).values([[0, 0, 0]])
        vol = self.remote([b"x" * 100])
        vol.limit = 50
        with self.assertRaisesRegex(os_.OnSheetError, "over 50 bytes"):
            vol.values([[0, 0, 0]])

    def test_a_redirect_is_followed_to_https_only(self):
        vol = self.remote([(302, "https://other.invalid/c"), b"\x01" * 8])
        self.assertEqual(vol.values([[0, 0, 0]])[0].tolist(), [1])
        self.assertEqual(self.asked[-1], "https://other.invalid/c")
        for to in ("http://example.invalid/c", "ftp://example.invalid/c"):
            vol = self.remote([(302, to)])
            with self.assertRaisesRegex(os_.OnSheetError, "not https"):
                vol.values([[0, 0, 0]])

    def test_only_plain_data_codecs_are_read(self):
        ran = []
        codecs = mock.MagicMock()
        codecs.get_codec.side_effect = lambda c: ran.append(c)
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(sys.modules, {"numcodecs": codecs}):
            for bad in ({"id": "pickle"}, {"id": "json2"}, {"id": ["blosc"]}, {}, {"level": 1}, "pickle", ["pickle"]):
                with self.assertRaisesRegex(os_.OnSheetError, "compressor", msg=str(bad)):
                    os_.Volume(self.folder(t, compressor=bad), 0)
            for good in os_.CODECS:
                os_.Volume(self.folder(t, compressor={"id": good}), 0)
        self.assertEqual(ran, [])                   # refused on the metadata, before numcodecs is asked

    def encoders(self):
        """(compressor metadata, encode) of every codec family that can be made here."""
        out = [({"id": "gzip", "level": 1}, gzip.compress), ({"id": "zlib", "level": 1}, zlib.compress)]
        try:
            import numcodecs
        except ImportError:
            return out
        for c in (numcodecs.Blosc(cname="zstd", clevel=1), numcodecs.Blosc(cname="lz4", clevel=1), numcodecs.Zstd(),
                  numcodecs.LZ4()):
            out.append((c.get_config(), lambda b, c=c: bytes(c.encode(b))))
        return out

    def test_compressed_chunks_read_as_written(self):
        # a last byte of 165 is the reader's own mark for "not written", so it must read back too
        for conf, enc in self.encoders():
            for last in (7, 0, 90, 165, 255):
                with self.subTest(conf, last=last), tempfile.TemporaryDirectory() as t:
                    self.folder(t, compressor=conf)
                    chunk = Path(t) / "0" / "0" / "0" / "1"
                    chunk.parent.mkdir(parents=True)
                    chunk.write_bytes(enc(bytes([0, 1, 2, 3, 4, 5, 6, last])))
                    v = os_.Volume(t, 0).values([[1, 1, 3], [0, 1, 2], [0, 0, 0]])[0]
                    self.assertEqual(v.tolist(), [last, 2, 0])

    def test_a_chunk_of_the_wrong_size_is_refused_at_the_chunk_size(self):
        big = bytes(5_000_000)
        for conf, enc in self.encoders():
            for body in (enc(big), enc(bytes(9)), enc(bytes(7)), enc(bytes(8))[:-3], b"", b"junk"):
                with self.subTest(conf, size=len(body)), self.assertRaisesRegex(os_.OnSheetError, "chunk"):
                    os_._decompress(conf, body, 8)
            packed = enc(big)
            tracemalloc.start()
            try:
                with self.assertRaises(os_.OnSheetError):
                    os_._decompress(conf, packed, 8)
                self.assertLess(tracemalloc.get_traced_memory()[1], 1_000_000)
            finally:
                tracemalloc.stop()

    def test_numcodecs_always_gets_a_buffer_of_the_chunk_size(self):
        sizes = []

        class Codec:
            def decode(self, raw, out=None):
                sizes.append(None if out is None else out.size)
                out[:] = 1
                return out

        codecs = mock.MagicMock()
        codecs.get_codec.return_value = Codec()
        raw = bytes(12) + b"\x10\0\0\0"             # 16 bytes, as a blosc header says
        with mock.patch.dict(sys.modules, {"numcodecs": codecs}):
            for name in ("blosc", "zstd", "lz4"):
                self.assertEqual(bytes(os_._decompress({"id": name}, raw, 8)), b"\x01" * 8)
        self.assertEqual(sizes, [8, 8, 8])

    def test_an_oversized_chunk_exits_2(self):
        for conf, enc in self.encoders():
            with self.subTest(conf), tempfile.TemporaryDirectory() as t:
                vol, mesh = make_volume(Path(t) / "v"), make_mesh(Path(t) / "m")
                meta = json.loads((vol / "0" / ".zarray").read_text())
                (vol / "0" / ".zarray").write_text(json.dumps(dict(meta, compressor=conf)))
                for p in (vol / "0").glob("*/*/*"):
                    p.write_bytes(enc(bytes(10 * 32 ** 3)))
                err = io.StringIO()
                with redirect_stderr(err), redirect_stdout(io.StringIO()):
                    self.assertEqual(os_.main(["check", str(mesh), "--volume", str(vol), "--level", "0"]), 2)
                self.assertIn(f"a {conf['id']} chunk", err.getvalue())

    def test_a_cut_chunk_is_an_error_not_blank(self):
        with self.assertRaises(ValueError):
            self.remote([b"x" * 5]).values([[0, 0, 0]])


@unittest.skipIf(np is None, "numpy and tifffile are needed")
class SectorTest(unittest.TestCase):
    """Per-sector report: a winding off its sheet in one sector shows there, and nothing else moves."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.vol = make_volume(Path(cls.tmp.name) / "pred.zarr")
        folder = make_mesh(Path(cls.tmp.name) / "fit.tifxyz", radii=(40,))
        x, y, z, meta = os_.read_tifxyz(folder)
        th = np.arctan2(y - 64, x - 64) % (2 * np.pi)
        off = th < np.pi / 2                              # sectors 0 and 1 of 8: 10 voxels out, between sheets
        r = np.hypot(x - 64, y - 64) + np.where(off, 10.0, 0.0)
        bent = Path(cls.tmp.name) / "bent.tifxyz"
        bent.mkdir()
        for name, arr in zip("xyz", (64 + r * np.cos(th), 64 + r * np.sin(th), z)):
            tifffile.imwrite(str(bent / f"{name}.tif"), arr.astype(np.float32))
        (bent / "meta.json").write_text(json.dumps(meta))
        cls.mesh, cls.bent = folder, bent
        from kit.onsheet import Center
        cls.center = Center(xy=(64.0, 64.0))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_sector_off_sheet_shows_in_its_sectors_only(self):
        rec = os_.check(self.bent, str(self.vol), level=0, per_winding=600, center=self.center)
        sec = rec["windings"][0]["sectors"]["by_sector"]
        self.assertEqual(len(sec), os_.SECTORS)
        for row in sec[:2]:
            self.assertLess(row["seated"], 0.2)
            self.assertLess(row["margin"], 0.0)
        for row in sec[2:]:
            self.assertGreater(row["seated"], 0.95)
            self.assertGreater(row["margin"], 0.8)
        self.assertIn(rec["windings"][0]["sectors"]["worst_sector"]["sector"], (0, 1))
        self.assertEqual(sum(r["vertices"] for r in sec), rec["windings"][0]["vertices"])
        self.assertEqual(rec["by_sector_all"]["by_sector"][0]["seated"], sec[0]["seated"])   # one winding pooled

    def test_cylinder_normals_face_the_centre_and_shares_do_not_change(self):
        plain = os_.check(self.mesh, str(self.vol), level=0, per_winding=300)
        rec = os_.check(self.mesh, str(self.vol), level=0, per_winding=300, center=self.center, sectors=4)
        self.assertNotIn("by_sector_all", plain)
        w = rec["windings"][0]
        for k in ("seated", "displaced_plus", "displaced_minus", "verdict"):
            self.assertEqual(w[k], plain["windings"][0][k])
        self.assertEqual(len(w["sectors"]["by_sector"]), 4)
        for row in w["sectors"]["by_sector"]:
            self.assertGreater(row["slant_median"], 0.99)
        slant = {tuple(r["slant"]): r["vertices"] for r in w["sectors"]["by_slant"]}
        self.assertEqual(slant[(0.75, 1.0)], w["vertices"])

    def test_breakdown_without_controls_and_cli(self):
        b = os_.breakdown(np.array([0.1, 4.0]), np.array([0.2, np.nan]), np.array([True, False]),
                          np.array([True, True]), None, None, None, None, sectors=2)
        self.assertEqual(b["by_sector"][0]["seated"], 1.0)
        self.assertIsNone(b["by_sector"][0]["margin"])
        self.assertIsNone(b["by_sector"][1]["slant_median"])
        self.assertIsNone(b["worst_sector"])
        out = Path(self.tmp.name) / "rec.json"
        with redirect_stdout(io.StringIO()) as buf:
            code = os_.main(["check", str(self.bent), "--volume", str(self.vol), "--level", "0", "--center",
                             "64,64", "--out", str(out)])
        self.assertIn("sector 0", buf.getvalue())
        self.assertIn(code, (0, 1))
        self.assertIn("by_sector_all", json.loads(out.read_text()))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(os_.main(["check", str(self.bent), "--volume", str(self.vol), "--center", "64"]), 2)
            self.assertEqual(os_.main(["check", str(self.bent), "--volume", str(self.vol), "--center", "64,64",
                                       "--sectors", "0"]), 2)


@unittest.skipIf(np is None, "numpy and tifffile are needed")
class CenterFileTest(unittest.TestCase):
    def test_a_centre_line_file_has_three_columns(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "c.txt"
            p.write_text("1 2 0\n3 4 10\n")
            self.assertEqual([float(v) for v in os_.Center.from_file(p).at(5)], [2.0, 3.0])
            p.write_text("1 2 0 9\n3 4 10 9\n5 6 20 9\n")       # 12 numbers would also fill four rows of three
            with self.assertRaisesRegex(os_.OnSheetError, "three numbers"):
                os_.Center.from_file(p)


class WindingsOfTest(unittest.TestCase):
    def test_json_text_ranges_as_villa_writes_them(self):
        want = [(7, (0, 4)), (5, (4, 8))]
        self.assertEqual(os_.windings_of({"winding_column_ranges": [[0, 4], [4, 8]],
                                          "component_winding_ids": [7, 5]}), want)
        self.assertEqual(os_.windings_of({"winding_column_ranges": "[[0, 4], [4, 8]]",
                                          "component_winding_ids": "[7, 5]"}), want)
        for bad in ({"winding_column_ranges": "[[0, 4]", "component_winding_ids": "[7]"},
                    {"winding_column_ranges": "[[0, 4], [4, 8]]", "component_winding_ids": "[7]"}):
            with self.assertRaises(os_.OnSheetError):
                os_.windings_of(bad)


if __name__ == "__main__":
    unittest.main()
