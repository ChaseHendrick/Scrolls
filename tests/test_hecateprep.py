"""Tests of kit/hecateprep.py on made-up volumes and maps: no scan data, no ink map, no model."""
import contextlib
import io
import json
import os
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path

from kit import auc, cli, hecateprep as hp, rowscore, vc3d_io

try:
    import numpy as np
except ImportError:  # the core kit is standard library only
    np = None
try:
    import tifffile
except ImportError:
    tifffile = None
try:
    import zarr
except ImportError:
    zarr = None
try:  # only to cross-check the bilinear pixel centers against an independent implementation
    from scipy import ndimage
except ImportError:
    ndimage = None

ROOT = Path(__file__).resolve().parents[1]


def write_zarr(path, vol, group=True):
    """A zarr v2 store of a uint8 volume in one zlib chunk (readable by kit's reader and by zarr)."""
    root = Path(path)
    arr = root / "0" if group else root
    arr.mkdir(parents=True)
    if group:
        (root / ".zgroup").write_text(json.dumps({"zarr_format": 2}))
    meta = {"chunks": list(vol.shape), "compressor": {"id": "zlib", "level": 1}, "dtype": "|u1", "fill_value": 0,
            "filters": None, "order": "C", "shape": list(vol.shape), "zarr_format": 2}
    (arr / ".zarray").write_text(json.dumps(meta))
    (arr / ".".join("0" * vol.ndim)).write_bytes(zlib.compress(np.ascontiguousarray(vol, np.uint8).tobytes()))
    return root


def store(path, **meta):
    """A zarr group whose array "0" has odd metadata and no chunks: `meta` over a good v2 array, or a v3 array."""
    a = Path(path) / "0"
    a.mkdir(parents=True)
    (a.parent / ".zgroup").write_text(json.dumps({"zarr_format": 2}))
    base = {} if meta.get("zarr_format") == 3 else {
        "chunks": [20, 12, 10], "compressor": None, "dtype": "|u1", "fill_value": 0, "filters": None, "order": "C",
        "shape": [20, 12, 10], "zarr_format": 2}
    (a / ("zarr.json" if meta.get("zarr_format") == 3 else ".zarray")).write_text(json.dumps(dict(base, **meta)))


def read_out(path):
    """The (nz, h, w) uint8 array of a prep output, with kit's standard-library reader."""
    za = vc3d_io.ZArray(Path(path) / "0")
    data, shape = za.read([(0, n) for n in za.shape])
    return np.frombuffer(bytes(data), np.uint8).reshape(shape)


def load(path):
    """A written map: PNG with kit's own standard-library decoder of unfiltered rows, TIFF with tifffile."""
    if Path(path).suffix == ".png":
        blob = Path(path).read_bytes()
        w, h, depth = struct.unpack(">IIB", blob[16:25])
        at = blob.index(b"IDAT")
        raw = zlib.decompress(blob[at + 4:at + 4 + struct.unpack(">I", blob[at - 4:at])[0]])
        rows = np.frombuffer(raw, np.uint8).reshape(h, 1 + w * depth // 8)
        assert not rows[:, 0].any()
        body = rows[:, 1:].copy()
        return body if depth == 8 else body.view(">u2").astype(np.uint16)
    return tifffile.imread(str(path))


def png(rows, w, depth=8, color=0, interlace=0, tail=b""):
    """A PNG from filtered rows given as bytes (the filter type first), for the reader's tests."""
    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    return (hp.PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", w, len(rows), depth, color, 0, 0, interlace)) +
            chunk(b"tEXt", b"made up") + chunk(b"IDAT", zlib.compress(b"".join(rows) + tail)) + chunk(b"IEND", b""))


def attrs(path):
    return json.loads((Path(path) / ".zattrs").read_text())


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


def hecate_input(stack, reverse, d=16):
    """The planes hecate.py's predict feeds the model (scrollprize/hecate hecate.py, read 2026-10-08):
    z0 = depth // 2 - d // 2; forward planes z0 .. z0 + d - 1, --reverse planes depth - z0 - d .. depth - z0 - 1
    in reverse order. A stack of fewer than d planes is refused there."""
    depth = stack.shape[0]
    if depth < d:
        raise ValueError("Insufficient depth")
    z0 = depth // 2 - d // 2
    return stack[depth - z0 - d:depth - z0][::-1] if reverse else stack[z0:z0 + d]


class GridAndLayersTest(unittest.TestCase):
    """Standard library only: the checks back and prep make before reading any data."""

    def test_every_prep_grid_passes(self):
        for s in (8.7 / 9.6, 9.3 / 9.6, 9.9 / 9.6, 12 / 9.6, 0.5, 2.0):
            for H in (1, 2, 3, 7, 10, 61, 500, 733, 3000):
                for W in (1, 2, 5, 47, 500, 811, 3700):
                    hp._check_grid((max(1, round(H * s)), max(1, round(W * s))), (H, W), "m")

    def test_a_forgotten_crop_is_refused(self):
        # a map of a 400 x 300 crop at 9.3 um set on a whole 500 x 420 surface
        with self.assertRaisesRegex(hp.HecatePrepError, "not one scale"):
            hp._check_grid((388, 291), (500, 420), "m")
        with self.assertRaisesRegex(hp.HecatePrepError, "not one scale"):
            hp._check_grid((484, 484), (3000, 3700), "m")
        hp._check_grid((484, 484), (500, 500), "m")

    def test_layers_must_be_the_sources(self):
        hp._check_layers(None, 34, "s")
        hp._check_layers(34, 34, "s")
        for wrong in (33, 36, 50):
            with self.assertRaisesRegex(hp.HecatePrepError, "has 34 layers"):
                hp._check_layers(wrong, 34, "s")


class ConventionTest(unittest.TestCase):
    """Standard library only: the depth convention needs no numpy."""

    def test_z_center_for_both_orders(self):
        self.assertEqual(hp.z_center_for(0, "noflip", 50), 24.5)
        self.assertEqual(hp.z_center_for(1, "noflip", 50), 25.5)
        self.assertEqual(hp.z_center_for(-3, "noflip", 50), 21.5)
        self.assertEqual(hp.z_center_for(1, "team", 50), 23.5)          # the same window counted from the other end
        self.assertEqual(hp.z_center_for(-3, "team", 50), 27.5)
        self.assertEqual(hp.z_center_for(4, "team", 34), 12.5)
        for d in (-11, 0, 5):   # the two orders are mirror images: k_team = (N - 1) - k_noflip
            self.assertEqual(hp.z_center_for(d, "team", 50), 49 - hp.z_center_for(d, "noflip", 50))

    def test_sides(self):
        noflip, team = hp.convention(order="noflip"), hp.convention(order="team")
        self.assertEqual(noflip["reading_side"], "hecate.py --reverse")
        self.assertEqual(noflip["blind_side"], "hecate.py forward")
        self.assertEqual(team["reading_side"], "hecate.py forward")
        self.assertEqual(team["blind_side"], "hecate.py --reverse")
        c = hp.convention(depth=1, order="team", layers=50)
        self.assertEqual(c["z_center"], 23.5)
        self.assertIn("central 16 planes", c["note"])

    def test_refusals(self):
        with self.assertRaises(hp.HecatePrepError):
            hp.z_center_for(0, "flipped", 50)
        with self.assertRaises(hp.HecatePrepError):
            hp.z_center_for(0, "team", 0)
        with self.assertRaises(hp.HecatePrepError):
            hp.convention(depth=1)                      # the sign of d needs an order
        with self.assertRaises(hp.HecatePrepError):
            hp.convention(depth=1, order="team")        # and a layer count

    def test_help_runs_without_numpy(self):
        # the system python may lack numpy; --help must not import it
        r = subprocess.run([sys.executable, "-c", "import sys; sys.modules['numpy'] = None; "
                            "from kit import cli; cli.main(['hecateprep', 'prep', '--help'])"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--native-um", r.stdout)


@unittest.skipIf(np is None, "numpy is needed for kit hecateprep's resizes")
class ResizeTest(unittest.TestCase):
    def test_area_3x3_to_2x2_hand_computed(self):
        idx, w = hp._area_taps(np, 3, 2, 1.5)
        self.assertEqual(idx.tolist(), [[0, 1], [1, 2]])
        np.testing.assert_allclose(w, [[2 / 3, 1 / 3], [1 / 3, 2 / 3]], rtol=1e-6)
        a = np.array([[0, 3, 6], [9, 12, 15], [18, 21, 24]], np.float32)
        out = hp.resize(a, (2, 2), hp.INTER_AREA)
        # (2/3, 1/3) weights each way: row 0 cell = (2/3)(0*2/3 + 3/3) + (1/3)(9*2/3 + 12/3) = 4, and so on
        np.testing.assert_allclose(out, [[4, 8], [16, 20]], atol=1e-5)
        self.assertEqual(hp.Resize(3, 3, 2, 2, hp.INTER_AREA).mode, "area")

    def test_area_preserves_a_constant_and_the_mean(self):
        flat = np.full((61, 47), 100, np.float32)
        out = hp.resize(flat, (55, 42), hp.INTER_AREA)
        np.testing.assert_allclose(out, 100, atol=1e-4)
        rng = np.random.default_rng(0)
        a = (rng.random((30, 45)) * 255).astype(np.float32)
        out = hp.resize(a, (20, 30), hp.INTER_AREA)           # scale 1.5: the cells tile the input
        self.assertAlmostEqual(float(out.mean()), float(a.astype(np.float64).mean()), places=3)

    def test_area_weights_agree_with_rowscore(self):
        # kit/rowscore.py's matrix form of INTER_AREA, where no fraction falls under OpenCV's 1e-3 cut
        for n_in, n_out in ((10, 9), (64, 57), (7, 3), (100, 90)):
            idx, w = hp._area_taps(np, n_in, n_out, n_in / n_out)
            dense = np.zeros((n_out, n_in), np.float64)
            for d in range(n_out):
                for s, a in zip(idx[d], w[d]):
                    dense[d, s] += a
            np.testing.assert_allclose(dense, rowscore._area_weights(np, n_in, n_out), atol=1e-6)

    def test_area_drops_fractions_under_a_thousandth(self):
        # OpenCV's computeResizeAreaTab: output 1 of 2001 -> 2000 ends 0.001 past pixel 2, under the cut
        idx, w = hp._area_taps(np, 2001, 2000, 2001 / 2000)
        self.assertEqual(int((w[1] > 0).sum()), 1)
        self.assertEqual(int(idx[1, 0]), 1)
        self.assertEqual(w[1, 0], np.float32((2 - 2001 / 2000) / (2001 / 2000)))

    def test_bilinear_hand_computed(self):
        a = np.array([[0, 4], [8, 12]], np.float32)
        want = [[0, 1, 3, 4], [2, 3, 5, 6], [6, 7, 9, 10], [8, 9, 11, 12]]
        for linear in hp.LINEAR_MODES:
            np.testing.assert_allclose(hp.resize(a, (4, 4), hp.INTER_LINEAR, linear), want, atol=1e-5)

    def test_bilinear_pixel_centres_and_corners(self):
        row = np.array([[0, 10, 20]], np.float32)
        for linear in hp.LINEAR_MODES:
            out = hp.resize(row, (1, 9), hp.INTER_LINEAR, linear)[0]
            # center i maps to (i + 0.5) / 3 - 0.5: 4 -> 1.0, 7 -> 2.0, 2 -> 1/3; past the edges it is clamped
            self.assertAlmostEqual(float(out[4]), 10.0, places=5)
            self.assertAlmostEqual(float(out[7]), 20.0, places=5)
            self.assertAlmostEqual(float(out[2]), 10 / 3, places=4)
            self.assertEqual(float(out[0]), 0.0)
            self.assertEqual(float(out[1]), 0.0)
            self.assertEqual(float(out[8]), 20.0)
        ramp = np.tile(np.arange(20, dtype=np.float32), (3, 1))
        out = hp.resize(ramp, (3, 19), hp.INTER_LINEAR)     # a slight shrink stays linear (s >= 0.95)
        np.testing.assert_allclose(out[1], np.clip((np.arange(19) + 0.5) * 20 / 19 - 0.5, 0, 19), atol=1e-4)

    @unittest.skipIf(ndimage is None, "scipy is only an optional cross-check")
    def test_bilinear_matches_scipy_grid_mode(self):
        rng = np.random.default_rng(1)
        a = (rng.random((37, 53)) * 255).astype(np.float32)
        for shape in ((41, 60), (33, 50), (74, 106)):
            ref = ndimage.zoom(a.astype(np.float64), (shape[0] / 37, shape[1] / 53), order=1, mode="nearest",
                               grid_mode=True)
            np.testing.assert_allclose(hp.resize(a, shape, hp.INTER_LINEAR, "float64"), ref, atol=1e-4)
            np.testing.assert_allclose(hp.resize(a, shape, hp.INTER_LINEAR, "opencv"), ref, atol=2e-3)

    def test_paths(self):
        self.assertEqual(hp.Resize(5, 6, 5, 6, hp.INTER_AREA).mode, "copy")
        self.assertEqual(hp.Resize(8, 8, 4, 4, hp.INTER_AREA).mode, "area-fast")
        self.assertEqual(hp.Resize(8, 8, 4, 4, hp.INTER_LINEAR, "opencv").mode, "area-fast")   # OpenCV's switch
        self.assertEqual(hp.Resize(8, 8, 4, 4, hp.INTER_LINEAR, "float64").mode, "linear-float64")
        self.assertEqual(hp.Resize(9, 9, 10, 10, hp.INTER_LINEAR, "opencv").mode, "linear")
        rng = np.random.default_rng(2)
        a = (rng.random((8, 12)) * 255).astype(np.float32)
        np.testing.assert_array_equal(hp.resize(a, (8, 12)), a)
        v = a.reshape(4, 2, 6, 2)
        box = ((v[:, 0, :, 0] + v[:, 0, :, 1]) + (v[:, 1, :, 0] + v[:, 1, :, 1])) * np.float32(0.25)
        tail = (((v[:, 0, :, 0] + v[:, 0, :, 1]) + v[:, 1, :, 0]) + v[:, 1, :, 1]) * np.float32(0.25)
        box[:, 4:] = tail[:, 4:]                       # OpenCV sums the last w mod 4 columns another way
        np.testing.assert_array_equal(hp.resize(a, (4, 6), hp.INTER_AREA), box)
        np.testing.assert_allclose(hp.resize(a, (4, 6), hp.INTER_LINEAR, "float64"), box, atol=1e-4)
        with self.assertRaises(hp.HecatePrepError):
            hp.Resize(4, 4, 2, 2, hp.INTER_LINEAR, "cubic")

    def test_one_pixel_sources_take_the_opencv_arithmetic(self):
        for shape_in, shape_out in (((733, 1), (710, 1)), ((1, 811), (1, 786)), ((1, 9), (2, 10))):
            self.assertEqual(hp.Resize(*shape_in, *shape_out, hp.INTER_LINEAR, "float64").mode, "linear")
            a = (np.random.default_rng(9).random(shape_in) * 255).astype(np.float32)
            np.testing.assert_array_equal(hp.resize(a, shape_out, hp.INTER_LINEAR, "float64"),
                                          hp.resize(a, shape_out, hp.INTER_LINEAR, "opencv"))
        self.assertEqual(hp.Resize(733, 2, 710, 2, hp.INTER_LINEAR, "float64").mode, "linear-float64")
        a = (np.random.default_rng(10).random((1, 500)) * 255).astype(np.float32)
        x = np.clip((np.arange(488) + 0.5) * 500 / 488 - 0.5, 0, 499)
        x0, f = np.floor(x).astype(int), x % 1
        f64 = a[0, x0] * (1 - f) + a[0, np.minimum(x0 + 1, 499)] * f
        self.assertGreater(float(np.abs(hp.resize(a, (1, 488))[0] - f64).max()), 1e-4)   # not the float64 result

    def test_bands_equal_the_whole_plane(self):
        rng = np.random.default_rng(3)
        a = (rng.random((300, 41)) * 255).astype(np.float32)
        for shape, interp in (((270, 37), hp.INTER_AREA), ((292, 40), hp.INTER_LINEAR), ((150, 41), hp.INTER_AREA),
                              ((331, 45), hp.INTER_LINEAR)):
            for linear in hp.LINEAR_MODES:
                r = hp.Resize(300, 41, shape[0], shape[1], interp, linear)
                whole = r.apply(a, 0, 0, shape[0])
                parts = []
                for o0 in range(0, shape[0], 64):
                    o1 = min(o0 + 64, shape[0])
                    i0, i1 = r.rows_for(o0, o1)
                    parts.append(r.apply(a[i0:i1], i0, o0, o1))
                np.testing.assert_array_equal(np.concatenate(parts), whole)


@unittest.skipIf(np is None, "numpy is needed for kit hecateprep prep")
class PrepTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def layered(self, D=8, H=4, W=5):
        vol = np.empty((D, H, W), np.uint8)
        for k in range(D):
            vol[k] = 10 * k
        return vol

    def test_z_positions_and_interpolation_hand_computed(self):
        src = write_zarr(self.dir / "s.zarr", self.layered())
        # in-plane copy (9.6 -> 9.6), depth 4.8 um: two layers per 9.6 um plane
        r = hp.prep(src, self.dir / "a.zarr", 9.6, native_um_z=4.8, z_center=3.5, nz=4)
        self.assertEqual(r["z_positions"], [0.5, 2.5, 4.5, 6.5])
        self.assertEqual(r["resize"], "copy")
        out = read_out(self.dir / "a.zarr")
        self.assertEqual(out.shape, (4, 4, 5))
        self.assertEqual(out[:, 0, 0].tolist(), [5, 25, 45, 65])
        hp.prep(src, self.dir / "b.zarr", 9.6, native_um_z=4.8, z_center=3.25, nz=4)
        out = read_out(self.dir / "b.zarr")
        # 2.5, 22.5, 42.5, 62.5 truncate (as in the ported script), they do not round
        self.assertEqual(out[:, 2, 3].tolist(), [2, 22, 42, 62])
        self.assertEqual(attrs(self.dir / "b.zarr")["hecate_prep"]["z_positions"], [0.25, 2.25, 4.25, 6.25])

    def test_truncation_after_clip(self):
        vol = np.zeros((2, 3, 3), np.uint8)
        vol[1] = 255
        src = write_zarr(self.dir / "s.zarr", vol)
        hp.prep(src, self.dir / "o.zarr", 9.6, z_center=0.999, nz=1)
        out = read_out(self.dir / "o.zarr")
        self.assertEqual(int(out[0, 1, 1]), 254)          # 254.745: rounding would give 255

    def test_window_outside_the_volume(self):
        src = write_zarr(self.dir / "s.zarr", self.layered())
        for zc in (2.0, 6.0):
            with self.assertRaisesRegex(hp.HecatePrepError, "lies outside 0..7"):
                hp.prep(src, self.dir / f"o{zc}.zarr", 9.6, native_um_z=4.8, z_center=zc, nz=4)
        hp.prep(src, self.dir / "edge.zarr", 9.6, native_um_z=4.8, z_center=3.0, nz=4)   # 0..6 fits exactly
        self.assertEqual(read_out(self.dir / "edge.zarr")[:, 0, 0].tolist(), [0, 20, 40, 60])

    def test_area_resample_and_its_lost_grey_level(self):
        vol = np.full((20, 100, 77), 100, np.uint8)
        src = write_zarr(self.dir / "s.zarr", vol)
        r = hp.prep(src, self.dir / "o.zarr", 8.5, z_center=9.5)
        self.assertEqual(r["interp"], hp.INTER_AREA)
        self.assertEqual(r["shape"], [16, 89, 68])
        out = read_out(self.dir / "o.zarr")
        # float32 area weights need not sum to 1, and truncation turns 99.99999 into 99
        self.assertEqual(sorted(np.unique(out).tolist()), [99, 100])

    def test_crop_equals_a_precropped_volume(self):
        rng = np.random.default_rng(4)
        vol = rng.integers(1, 256, (20, 50, 60)).astype(np.uint8)
        whole = write_zarr(self.dir / "w.zarr", vol)
        part = write_zarr(self.dir / "p.zarr", vol[:, 5:35, 7:47])
        for native in (8.7, 9.3):
            a = self.dir / f"a{native}.zarr"
            b = self.dir / f"b{native}.zarr"
            hp.prep(whole, a, native, z_center=9.5, crop=[5, 7, 30, 40])
            hp.prep(part, b, native, z_center=9.5)
            np.testing.assert_array_equal(read_out(a), read_out(b))
            self.assertEqual(attrs(a)["hecate_prep"]["crop"], [5, 7, 30, 40])
        with self.assertRaisesRegex(hp.HecatePrepError, "leaves"):
            hp.prep(whole, self.dir / "x.zarr", 8.7, z_center=9.5, crop=[40, 0, 20, 10])

    def test_zarr_layout_and_attrs(self):
        rng = np.random.default_rng(5)
        vol = rng.integers(0, 256, (30, 300, 290)).astype(np.uint8)
        src = write_zarr(self.dir / "s.zarr", vol)
        out = self.dir / "o.zarr"
        hp.prep(src, out, 8.7, z_center=14.5)
        meta = json.loads((out / "0" / ".zarray").read_text())
        self.assertEqual(meta["chunks"], [16, 256, 256])
        self.assertEqual(meta["shape"], [16, 272, 263])
        self.assertEqual((meta["dtype"], meta["zarr_format"], meta["compressor"]["id"]), ("|u1", 2, "zlib"))
        self.assertEqual(json.loads((out / ".zgroup").read_text()), {"zarr_format": 2})
        self.assertEqual(sorted(p.name for p in (out / "0").iterdir() if not p.name.startswith(".")),
                         ["0.0.0", "0.0.1", "0.1.0", "0.1.1"])
        h = attrs(out)["hecate_prep"]
        self.assertEqual(sorted(h), sorted(["src", "native_um", "native_um_z", "target_um", "z_center", "nz",
                                            "z_positions", "crop", "xy_scale", "interp", "shape"]))
        self.assertEqual((h["native_um"], h["native_um_z"], h["target_um"], h["nz"]), (8.7, 8.7, 9.6, 16))
        self.assertEqual((h["interp"], h["shape"], h["crop"], h["src"]), (3, [16, 272, 263], None, str(src)))
        self.assertAlmostEqual(h["xy_scale"], 0.90625)
        step = 9.6 / 8.7
        np.testing.assert_allclose(h["z_positions"], 14.5 + (np.arange(16) - 7.5) * step)
        k = attrs(out)["kit_hecateprep"]
        self.assertEqual((k["resize"], k["source_kind"], k["commit"]), ("area", "zarr", hp.SOURCE_COMMIT))
        if zarr is not None:
            g = zarr.open_group(str(out), mode="r")
            np.testing.assert_array_equal(np.asarray(g["0"][:]), read_out(out))
            self.assertEqual(dict(g.attrs)["hecate_prep"]["shape"], [16, 272, 263])

    def test_banded_prep_equals_a_whole_plane_reference(self):
        rng = np.random.default_rng(6)
        vol = rng.integers(0, 256, (12, 600, 31)).astype(np.uint8)
        src = write_zarr(self.dir / "s.zarr", vol)
        for native, linear in ((8.7, "float64"), (9.3, "float64"), (9.3, "opencv")):
            out = self.dir / f"o{native}{linear}.zarr"
            r = hp.prep(src, out, native, z_center=5.5, nz=4, linear=linear)
            pos = 5.5 + (np.arange(4) - 1.5) * (9.6 / native)
            lo = np.floor(pos).astype(int)
            f = (pos - lo).astype(np.float32)
            hi = np.minimum(lo + 1, 11)
            planes = vol[lo].astype(np.float32) * (1 - f)[:, None, None] + vol[hi].astype(np.float32) * f[:, None, None]
            interp = hp.INTER_AREA if native / 9.6 < 0.95 else hp.INTER_LINEAR
            want = np.stack([np.clip(hp.resize(p, r["shape"][1:], interp, linear), 0, 255).astype(np.uint8)
                             for p in planes])
            self.assertGreater(r["shape"][1], 2 * hp.CHUNK)     # three row bands
            np.testing.assert_array_equal(read_out(out), want)

    @unittest.skipIf(tifffile is None, "tifffile writes the layer folder")
    def test_layer_folder_equals_zarr(self):
        rng = np.random.default_rng(7)
        vol = rng.integers(0, 256, (12, 40, 45)).astype(np.uint8)
        folder = self.dir / "layers"
        folder.mkdir()
        for k in range(12):
            tifffile.imwrite(folder / f"{k:02d}.tif", vol[k])
        (folder / "notes.tif").write_bytes(b"")     # not a numbered layer: ignored
        src = write_zarr(self.dir / "s.zarr", vol)
        a = hp.prep(folder, self.dir / "a.zarr", 8.7, z_center=5.5, nz=4, crop=[3, 4, 30, 33])
        hp.prep(src, self.dir / "b.zarr", 8.7, z_center=5.5, nz=4, crop=[3, 4, 30, 33])
        self.assertEqual(a["source_kind"], "tiff")
        np.testing.assert_array_equal(read_out(self.dir / "a.zarr"), read_out(self.dir / "b.zarr"))

    def test_bare_array_source_and_overwrite_rules(self):
        src = write_zarr(self.dir / "bare.zarr", self.layered(), group=False)
        out = self.dir / "o.zarr"
        hp.prep(src, out, 9.6, z_center=3.5, nz=1)
        with self.assertRaisesRegex(hp.HecatePrepError, "--force"):
            hp.prep(src, out, 9.6, z_center=3.5, nz=1)
        hp.prep(src, out, 9.6, z_center=4.0, nz=1, force=True)
        self.assertEqual(int(read_out(out)[0, 0, 0]), 40)
        other = self.dir / "notes"
        other.mkdir()
        (other / "keep.txt").write_text("x")
        with self.assertRaisesRegex(hp.HecatePrepError, "not a zarr store"):
            hp.prep(src, other, 9.6, z_center=3.5, nz=1, force=True)
        self.assertTrue((other / "keep.txt").is_file())

    def test_depth_convenience(self):
        src = write_zarr(self.dir / "s.zarr", np.zeros((20, 4, 4), np.uint8) + 1)
        r = hp.prep(src, self.dir / "t.zarr", 8.7, depth=1, order="team")
        self.assertEqual(r["z_center"], 8.5)                      # (20 - 1) / 2 - 1
        self.assertEqual(r["convention"]["reading_side"], "hecate.py forward")
        r = hp.prep(src, self.dir / "n.zarr", 8.7, depth=1, order="noflip")
        self.assertEqual(r["z_center"], 10.5)
        self.assertEqual(attrs(self.dir / "n.zarr")["kit_hecateprep"]["convention"]["order"], "noflip")
        with self.assertRaises(hp.HecatePrepError):
            hp.prep(src, self.dir / "x.zarr", 8.7, z_center=9.5, depth=1, order="team")
        with self.assertRaises(hp.HecatePrepError):
            hp.prep(src, self.dir / "y.zarr", 8.7, depth=1)
        with self.assertRaisesRegex(hp.HecatePrepError, "has 20 layers"):   # z_center would be off by a layer
            hp.prep(src, self.dir / "z.zarr", 8.7, depth=1, order="team", layers=22)
        self.assertFalse((self.dir / "z.zarr").exists())
        self.assertEqual(hp.prep(src, self.dir / "w.zarr", 8.7, depth=1, order="team", layers=20)["z_center"], 8.5)

    def test_the_two_orders_give_one_window(self):
        # one physical column of CT, rendered both ways: on a no-flip render layer k sits k - (N - 1) / 2
        # voxels outward, on a team-order render (N - 1) / 2 - k (the outermost layer first)
        N, d = 34, 4
        offset = np.arange(N) - (N - 1) / 2
        ct = lambda x: 90 + 4 * x + 3 * np.sin(x)                    # noqa: E731
        noflip = np.broadcast_to(ct(offset)[:, None, None], (N, 3, 4)).round().astype(np.uint8)
        team = noflip[::-1].copy()
        np.testing.assert_array_equal(team[:, 0, 0], np.round(ct(-offset)).astype(np.uint8))
        for native in (9.6, 8.7):
            hp.prep(write_zarr(self.dir / f"t{native}.zarr", team), self.dir / "a.zarr", native, depth=d,
                    order="team", force=True)
            hp.prep(write_zarr(self.dir / f"n{native}.zarr", noflip), self.dir / "b.zarr", native, depth=d,
                    order="noflip", force=True)
            a, b = read_out(self.dir / "a.zarr"), read_out(self.dir / "b.zarr")
            team_fwd, team_rev = hecate_input(a, False), hecate_input(a, True)
            reading = hecate_input(b, True)                          # --reverse is the reading side there
            diff = np.abs(team_fwd.astype(int) - reading.astype(int))
            self.assertLessEqual(int(diff.max()), 0 if native == 9.6 else 1)   # 9.6 um: whole layers, exact
            self.assertGreater(int(np.abs(team_rev.astype(int) - reading.astype(int)).max()), 10)
            self.assertGreater(int(team_fwd[0, 0, 0]), int(team_fwd[-1, 0, 0]))   # outermost plane first
        stack = np.arange(17)[:, None, None]
        self.assertEqual(hecate_input(stack, False)[:, 0, 0].tolist(), list(range(16)))
        self.assertEqual(hecate_input(stack, True)[:, 0, 0].tolist(), list(range(16, 0, -1)))   # one plane apart

    def test_window_leaving_the_stack_by_depth(self):
        # 34 team-order layers at 9.3 um: 16 planes span 15.48 layers
        src = write_zarr(self.dir / "s.zarr", np.full((34, 8, 8), 7, np.uint8))
        for d in (-8, 8, 8.7):
            hp.prep(src, self.dir / f"ok{d}.zarr", 9.3, depth=d, order="team")
        for d in (-9, 9, 8.8):
            with self.assertRaisesRegex(hp.HecatePrepError, f"lies outside 0..33 \\(depth {d:g} on this 34-layer"):
                hp.prep(src, self.dir / f"x{d}.zarr", 9.3, depth=d, order="team")
            self.assertFalse((self.dir / f"x{d}.zarr").exists())

    @unittest.skipIf(tifffile is None, "tifffile writes the layer folder")
    def test_a_failed_run_leaves_no_store(self):
        folder = self.dir / "layers"
        folder.mkdir()
        for k in range(12):
            tifffile.imwrite(folder / f"{k:02d}.tif", np.full((300, 20), 10 + k, np.uint8))
        out = self.dir / "o.zarr"
        hp.prep(folder, out, 8.7, z_center=5.5, nz=4)
        good = read_out(out)
        tifffile.imwrite(folder / "06.tif", np.zeros((10, 10), np.uint8))   # a layer the window needs, unreadable
        for target, force in ((out, True), (self.dir / "new.zarr", False)):
            with self.assertRaises(hp.HecatePrepError):
                hp.prep(folder, target, 8.7, z_center=5.5, nz=4, force=force)
        np.testing.assert_array_equal(read_out(out), good)          # the old store survives a failed --force
        self.assertFalse((self.dir / "new.zarr").exists())
        self.assertEqual([p.name for p in self.dir.iterdir() if "partial" in p.name], [])

    def test_one_pixel_crops(self):
        rng = np.random.default_rng(11)
        vol = rng.integers(0, 256, (34, 40, 30)).astype(np.uint8)
        src = write_zarr(self.dir / "s.zarr", vol)
        for crop, shape in (([3, 4, 30, 1], [16, 29, 1]), ([3, 4, 1, 25], [16, 1, 24]), ([0, 0, 1, 1], [16, 1, 1])):
            r = hp.prep(src, self.dir / "o.zarr", 9.3, depth=0, order="team", crop=crop, force=True)
            self.assertEqual(r["shape"], shape)
            self.assertNotEqual(r["resize"], "linear-float64")
            self.assertEqual(read_out(self.dir / "o.zarr").shape, tuple(shape))

    def test_cli_round_trip(self):
        rng = np.random.default_rng(8)
        src = write_zarr(self.dir / "s.zarr", rng.integers(0, 256, (50, 40, 50)).astype(np.uint8))
        code, out, err = run(["hecateprep", "prep", str(src), str(self.dir / "o.zarr"), "--native-um", "8.7",
                              "--depth", "0", "--order", "noflip", "--json"])
        self.assertEqual(code, 0, err)
        r = json.loads(out)
        self.assertEqual((r["z_center"], r["shape"]), (24.5, [16, 36, 45]))
        code, out, err = run(["hecateprep", "prep", str(src), str(self.dir / "c.zarr"), "--native-um", "8.7",
                              "--z-center", "24.5", "--crop", "2", "3", "20", "30"])
        self.assertEqual(code, 0, err)
        self.assertIn("written", out)
        self.assertIn("central 16 planes", out)
        code, out, err = run(["hecateprep", "prep", str(src), str(self.dir / "x.zarr"), "--native-um", "8.7",
                              "--z-center", "45"])
        self.assertEqual(code, 2)
        self.assertIn("lies outside 0..49", err)


@unittest.skipIf(np is None, "numpy is needed for kit hecateprep back")
class BackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        # a 9 x 9 Hecate map: p = 0 on the left half, p = 1 on the right (8-bit PNG, round(255 p))
        self.m = np.zeros((9, 9), np.uint8)
        self.m[:, 5:] = 255
        self.png = self.dir / "hecate.png"
        self.png.write_bytes(vc3d_io.png_bytes(9, 9, self.m.tobytes()))
        # its surface: 10 x 10, three layers, one of them 0 in the top rows (off the surface there)
        vol = np.full((3, 10, 10), 50, np.uint8)
        vol[1, :2] = 0
        self.surface = write_zarr(self.dir / "s.zarr", vol)

    def tearDown(self):
        self.tmp.cleanup()

    def test_zeros_stay_scorable_inside_the_mask(self):
        out = self.dir / "back.png"
        r = hp.back(self.png, out, valid_from=self.surface)
        a = load(out)
        self.assertEqual((a.dtype, a.shape), (np.uint16, (10, 10)))
        self.assertTrue((a[:2] == 0).all())                       # outside the mask
        self.assertTrue((a[2:] > 0).all())                        # every valid pixel scorable
        # column i samples (i + 0.5) * 0.9 - 0.5 of the map: columns 0 to 4 fall between p = 0 pixels
        self.assertTrue((a[2:, :5] == 1).all())                   # p = 0 kept as 1, not 0
        self.assertTrue((a[2:, 7:] == 65535).all())               # p = 1
        self.assertEqual((r["valid_px"], r["px"]), (80, 100))
        self.assertEqual(r["valid_px_p0"], 40)
        p = hp.resize(self.m.astype(np.float32) / 255., (10, 10))
        want = (1 + np.rint(np.clip(p, 0, 1).astype(np.float64) * 65534)).astype(np.uint16)
        np.testing.assert_array_equal(a[2:], want[2:])
        # kit auc's rule leaves out exactly-zero pixels; here none in the mask is zero
        ink = np.zeros((10, 10), bool)
        ink[:, 6:] = True
        s = auc.score_array(a, ink, a > 0)
        self.assertEqual(s["zero_px_in_mask"], 0)
        self.assertEqual(s["auc"], 1.0)

    def test_mask_shape_and_16_bit_input(self):
        m16 = (self.m.astype(np.uint16) * 257)
        png16 = self.dir / "h16.png"
        png16.write_bytes(hp._png16_bytes(np, m16))
        np.testing.assert_array_equal(load(png16), m16)
        mask = np.zeros((10, 10), np.uint8)
        mask[3:7, 3:7] = 255
        mask_png = self.dir / "mask.png"
        mask_png.write_bytes(vc3d_io.png_bytes(10, 10, mask.tobytes()))
        a8, a16 = self.dir / "a8.png", self.dir / "a16.png"
        hp.back(self.png, a8, mask=mask_png)
        hp.back(png16, a16, mask=mask_png)
        np.testing.assert_array_equal(load(a8), load(a16))   # v / 255 and v / 65535 agree
        self.assertEqual(int((load(a8) > 0).sum()), 16)
        r = hp.back(self.png, self.dir / "all.png", all_valid=True, shape=(18, 18))
        self.assertEqual((r["shape"], r["valid_px"]), ([18, 18], 324))
        with self.assertRaisesRegex(hp.HecatePrepError, "differs"):
            hp.back(self.png, self.dir / "bad.png", mask=mask_png, shape=(12, 12))
        with self.assertRaises(hp.HecatePrepError):
            hp.back(self.png, self.dir / "none.png")
        with self.assertRaises(hp.HecatePrepError):
            hp.back(self.png, self.dir / "x.jpg", all_valid=True, shape=(10, 10))

    def test_crop_window(self):
        r = hp.back(self.png, self.dir / "c.png", valid_from=self.surface, crop=[1, 0, 9, 9])
        a = load(self.dir / "c.png")
        self.assertEqual(a.shape, (9, 9))
        self.assertTrue((a[0] == 0).all() and (a[1:] > 0).all())  # surface row 1 is off the surface
        self.assertEqual(r["resize"], "copy")

    def test_tiff_output_reads_back(self):
        out = self.dir / "back.tif"
        hp.back(self.png, out, valid_from=self.surface)
        hp.back(self.png, self.dir / "back.png", valid_from=self.surface)
        r = vc3d_io.read_tiff(out)                # kit's own reader: works with or without tifffile
        a = np.array(r.data, np.uint16).reshape(r.h, r.w)
        np.testing.assert_array_equal(a, load(self.dir / "back.png"))
        self.assertEqual((r.kind, int(a[:2].max()), int(a[2:].min()), int(a.max())), ("u16", 0, 1, 65535))

    @unittest.skipIf(tifffile is None, "tifffile reads the TIFF output")
    def test_round_trip_through_prep(self):
        # render crop H x W -> prep at 9.3 um -> a stand-in Hecate PNG on that grid -> back to H x W
        rng = np.random.default_rng(12)
        vol = rng.integers(1, 256, (34, 70, 65)).astype(np.uint8)
        vol[5, 40:, :10] = 0                                       # off the surface in one layer
        src = write_zarr(self.dir / "r.zarr", vol)
        crop = [4, 3, 61, 59]
        r = hp.prep(src, self.dir / "p.zarr", 9.3, depth=0, order="team", crop=crop)
        h, w = r["shape"][1:]
        self.assertEqual((h, w), (round(61 * 9.3 / 9.6), round(59 * 9.3 / 9.6)))
        plane = read_out(self.dir / "p.zarr")[8]
        png = self.dir / "hec.png"
        png.write_bytes(vc3d_io.png_bytes(h, w, plane.tobytes()))
        b = hp.back(png, self.dir / "b.tif", valid_from=src, crop=crop)
        a = load(self.dir / "b.tif")
        self.assertEqual(a.shape, (61, 59))
        valid = (vol[:, 4:65, 3:62] > 0).all(0)
        np.testing.assert_array_equal(a > 0, valid)
        self.assertEqual(b["valid_px"], int(valid.sum()))
        with self.assertRaisesRegex(hp.HecatePrepError, "not one scale"):   # the crop forgotten
            hp.back(png, self.dir / "c.tif", valid_from=src)
        with self.assertRaisesRegex(hp.HecatePrepError, "has 34 layers"):
            hp.back(png, self.dir / "d.tif", valid_from=src, crop=crop, depth=0, order="team", layers=30)

    def test_one_pixel_maps_and_masks_stay_2d(self):
        col = (np.arange(9, dtype=np.uint8) * 30).reshape(9, 1)
        p = self.dir / "col.png"
        p.write_bytes(vc3d_io.png_bytes(9, 1, col.tobytes()))
        r = hp.back(p, self.dir / "col_back.png", all_valid=True, shape=(10, 1))
        self.assertEqual((r["map_shape"], r["shape"]), ([9, 1], [10, 1]))
        self.assertEqual(load(self.dir / "col_back.png").shape, (10, 1))
        mask = self.dir / "m.png"
        mask.write_bytes(vc3d_io.png_bytes(10, 1, bytes([255] * 10)))
        self.assertEqual(hp.back(p, self.dir / "col_m.png", mask=mask)["shape"], [10, 1])
        row = self.dir / "row.png"
        row.write_bytes(vc3d_io.png_bytes(1, 9, col.tobytes()))
        self.assertEqual(hp.back(row, self.dir / "row_back.png", valid_from=self.surface, crop=[4, 0, 1, 10])["shape"],
                         [1, 10])
        if tifffile is not None:
            tifffile.imwrite(self.dir / "col.tif", col)
            r = hp.back(self.dir / "col.tif", self.dir / "col_t.png", all_valid=True, shape=(10, 1))
            np.testing.assert_array_equal(load(self.dir / "col_t.png"),
                                          load(self.dir / "col_back.png"))

    @unittest.skipIf(tifffile is None, "tifffile writes the float map")
    def test_a_float_map_with_nan_is_refused(self):
        a = np.full((9, 9), 0.5, np.float32)
        tifffile.imwrite(self.dir / "f.tif", a)
        hp.back(self.dir / "f.tif", self.dir / "f_back.tif", all_valid=True, shape=(10, 10))
        a[4, 4] = np.nan
        tifffile.imwrite(self.dir / "nan.tif", a)
        with self.assertRaisesRegex(hp.HecatePrepError, "NaN"):
            hp.back(self.dir / "nan.tif", self.dir / "nan_back.tif", all_valid=True, shape=(10, 10))

    @unittest.skipIf(tifffile is None, "tifffile reads the TIFF output")
    def test_cli_round_trip_tiff(self):
        out = self.dir / "back.tif"
        code, text, err = run(["hecateprep", "back", str(self.png), str(out), "--valid-from", str(self.surface),
                               "--depth", "0", "--order", "team"])
        self.assertEqual(code, 0, err)
        self.assertIn("z_center 1.00", text)                      # (3 - 1) / 2 - 0, from the surface's 3 layers
        self.assertIn("the reading side is hecate.py forward", text)
        a = tifffile.imread(str(out))
        self.assertEqual((a.dtype, a.shape, int(a[2:].min())), (np.uint16, (10, 10), 1))
        code, text, err = run(["hecateprep", "back", str(self.png), str(out), "--all-valid"])
        self.assertEqual(code, 2)
        self.assertIn("--shape", err)


@unittest.skipIf(np is None, "numpy is needed to decode a picture")
class PngTest(unittest.TestCase):
    """The small PNG reader inside kit/hecateprep.py."""

    def test_every_row_filter_hand_computed(self):
        # five rows of four gray pixels, each row stored with another filter, worked out by hand
        rows = [bytes([0, 10, 20, 30, 40]),
                bytes([1, 5, 5, 5, 250]),       # Sub: 5, 10, 15, 265 - 256 = 9
                bytes([2, 1, 1, 1, 255]),       # Up: 6, 11, 16, 264 - 256 = 8
                bytes([3, 1, 1, 1, 1]),         # Average: 0 + 6 // 2 + 1 = 4, (4 + 11) // 2 + 1 = 8, 13, 11
                bytes([4, 1, 1, 1, 1])]         # Paeth: 5, then nearest of left, up and up-left: 9, 14, 12
        want = [[10, 20, 30, 40], [5, 10, 15, 9], [6, 11, 16, 8], [4, 8, 13, 11], [5, 9, 14, 12]]
        a = hp._png_gray(np, png(rows, 4))
        self.assertEqual((a.dtype, a.tolist()), (np.uint8, want))

    def test_sub_rows_as_hecate_writes_them(self):
        a = np.random.default_rng(13).integers(0, 256, (40, 31)).astype(np.uint8)
        rows = []
        for line in a:                          # hecate.py's write_png: the difference to the left pixel, filter 1
            d = line.copy()
            d[1:] = line[1:] - line[:-1]
            rows.append(b"\x01" + d.tobytes())
        np.testing.assert_array_equal(hp._png_gray(np, png(rows, 31)), a)

    def test_sixteen_bit_color_and_alpha(self):
        a = hp._png_gray(np, png([b"\x01" + bytes([1, 2, 0, 1])], 2, depth=16))
        self.assertEqual((a.dtype, a.tolist()), (np.uint16, [[258, 259]]))
        self.assertEqual(hp._png_gray(np, png([bytes([0, 7, 7, 7, 9, 9, 9])], 2, color=2)).tolist(), [[7, 9]])
        self.assertEqual(hp._png_gray(np, png([bytes([0, 7, 255, 9, 255])], 2, color=4)).tolist(), [[7, 9]])
        for blob, why in ((png([bytes([0, 7, 7, 8])], 1, color=2), "channels differ"),
                          (png([bytes([0, 7, 254])], 1, color=4), "transparent"),
                          (png([bytes([0, 1])], 1, color=3), "color type 3"),
                          (png([bytes([0, 1])], 8, depth=1), "bit depth 1"),
                          (png([bytes([0, 1])], 1, interlace=1), "interlace 1"),
                          (png([], 5), "5 x 0"),
                          (png([bytes([9, 1])], 1), "unknown filter type 9")):
            with self.assertRaisesRegex(hp.HecatePrepError, why):
                hp._png_gray(np, blob)

    def test_damaged_files_are_refused(self):
        good = png([bytes([0, 1, 2]), bytes([0, 3, 4])], 2)
        self.assertEqual(hp._png_gray(np, good).tolist(), [[1, 2], [3, 4]])
        for cut in (len(good) - 1, len(good) - 13, 30, 8):
            with self.assertRaisesRegex(hp.HecatePrepError, "cut short"):
                hp._png_gray(np, good[:cut])
        at = good.index(b"IDAT") + 6
        with self.assertRaisesRegex(hp.HecatePrepError, "checksum"):
            hp._png_gray(np, good[:at] + bytes([good[at] ^ 1]) + good[at + 1:])
        for blob in (png([bytes([0, 1])], 2), png([bytes([0, 1, 2])], 2, tail=bytes(10 ** 6))):   # too little, too much
            with self.assertRaisesRegex(hp.HecatePrepError, "does not fill"):
                hp._png_gray(np, blob)


@unittest.skipIf(np is None, "numpy is needed for kit hecateprep")
class SafetyTest(unittest.TestCase):
    """Odd input is refused with a message, and no input or older output is lost."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.vol = np.random.default_rng(14).integers(1, 256, (20, 12, 10)).astype(np.uint8)
        self.src = write_zarr(self.dir / "s.zarr", self.vol)
        self.map = self.dir / "map.png"
        self.map.write_bytes(vc3d_io.png_bytes(12, 10, bytes(range(120))))

    def tearDown(self):
        self.tmp.cleanup()

    def test_out_may_not_overlap_an_input(self):
        link = self.dir / "link.zarr"
        link.symlink_to(self.src)
        for out in (self.src, link, self.src / "0", self.src / "new.zarr", self.dir):
            with self.assertRaisesRegex(hp.HecatePrepError, "overlaps the input"):
                hp.prep(self.src, out, 9.6, z_center=9.5, force=True)
        with self.assertRaisesRegex(hp.HecatePrepError, "overlaps the input"):      # a bare array inside a group
            hp.prep(self.src / "0", self.src, 9.6, z_center=9.5, force=True)
        np.testing.assert_array_equal(read_out(self.src), self.vol)
        before = self.map.read_bytes()
        for out in (self.map, self.src / "back.png"):
            with self.assertRaisesRegex(hp.HecatePrepError, "overlaps the input"):
                hp.back(self.map, out, valid_from=self.src)
        mask = self.dir / "mask.png"
        mask.write_bytes(before)
        with self.assertRaisesRegex(hp.HecatePrepError, "overlaps the input"):
            hp.back(self.map, mask, mask=mask)
        self.assertEqual((self.map.read_bytes(), mask.read_bytes()), (before, before))

    def test_links_inside_a_source_are_followed(self):
        other = write_zarr(self.dir / "other.zarr", self.vol)
        outer = self.dir / "outer.zarr"                         # its level 0 is a link into other.zarr
        outer.mkdir()
        (outer / ".zgroup").write_text((other / ".zgroup").read_text())
        (outer / "0").symlink_to(other / "0")
        chunk = write_zarr(self.dir / "chunk.zarr", self.vol)   # only its one chunk is a link
        (chunk / "0" / "0.0.0").unlink()
        (chunk / "0" / "0.0.0").symlink_to(other / "0" / "0.0.0")
        layers = self.dir / "layers"
        layers.mkdir()
        real = self.dir / "real.tif"
        vc3d_io.write_tiff(real, vc3d_io.Raster(12, 10, "u8", bytes([5] * 120)))
        (layers / "00.tif").symlink_to(real)
        kept = real.read_bytes()
        for src in (outer, chunk):
            for out in (other, other / "0"):
                with self.assertRaisesRegex(hp.HecatePrepError, "overlaps the input"):
                    hp.prep(src, out, 9.6, z_center=9.5, force=True)
        for src, out in ((outer, other / "0" / "b.png"), (outer, other / "b.png"), (layers, real)):
            if out.parent == other:                             # beside the linked array, not in it: harmless
                hp.back(self.map, out, valid_from=src)
                out.unlink()
                continue
            with self.assertRaisesRegex(hp.HecatePrepError, "overlaps the input"):
                hp.back(self.map, out, valid_from=src)
        linked = self.dir / "linked.png"                        # a map given through a link
        linked.symlink_to(self.map)
        before = self.map.read_bytes()
        for kw in (dict(mask=self.map), dict(all_valid=True, shape=(12, 10))):
            with self.assertRaisesRegex(hp.HecatePrepError, "overlaps the input"):
                hp.back(linked, self.map, **kw)
        self.assertEqual((self.map.read_bytes(), real.read_bytes()), (before, kept))
        np.testing.assert_array_equal(read_out(other), self.vol)
        # the control: the same links with OUT somewhere else, even over an unrelated store
        free = write_zarr(self.dir / "free.zarr", self.vol)
        for src in (outer, chunk):
            hp.prep(src, free, 9.6, z_center=9.5, force=True)
            hp.prep(other, self.dir / "direct.zarr", 9.6, z_center=9.5, force=True)
            np.testing.assert_array_equal(read_out(free), read_out(self.dir / "direct.zarr"))
        self.assertEqual(hp.back(self.map, self.dir / "b.png", valid_from=layers)["valid_px"], 120)
        np.testing.assert_array_equal(read_out(other), self.vol)

    def test_the_store_credits_the_port_without_an_address(self):
        hp.prep(self.src, self.dir / "o.zarr", 9.6, z_center=9.5)
        text = (self.dir / "o.zarr" / ".zattrs").read_text()
        self.assertIn('"port_of": "hecate_prep.py by Erwin Nieuwlaar, commit e8370f1f, MIT License"', text)
        self.assertNotIn("http", text)

    def test_numbers_that_are_not_finite(self):
        nan, inf = float("nan"), float("inf")
        out = self.dir / "o.zarr"
        for kw in (dict(native_um=nan), dict(native_um=inf), dict(native_um=0), dict(native_um=-1),
                   dict(native_um=9.6, native_um_z=nan), dict(native_um=9.6, target_um=inf),
                   dict(native_um=1e9), dict(native_um=9.6, target_um=1e-300), dict(native_um=9.6, native_um_z=1e-300)):
            with self.assertRaisesRegex(hp.HecatePrepError, "must be from 0.05 to 1000 um"):
                hp.prep(self.src, out, z_center=9.5, **kw)
        for kw in (dict(z_center=nan), dict(depth=nan, order="team"), dict(depth=inf, order="noflip")):
            with self.assertRaisesRegex(hp.HecatePrepError, "must be a finite number"):
                hp.prep(self.src, out, 9.6, **kw)
        for nz in (0, 257, 10 ** 400):
            with self.assertRaisesRegex(hp.HecatePrepError, "--nz must be from 1 to 256"):
                hp.prep(self.src, out, 9.6, z_center=9.5, nz=nz)
        self.assertFalse(out.exists())

    @unittest.skipIf(os.name != "posix", "permission bits")
    def test_a_store_gets_the_usual_permissions(self):
        out, plain = self.dir / "o.zarr", self.dir / "plain"
        hp.prep(self.src, out, 9.6, z_center=9.5)
        plain.mkdir()
        self.assertEqual(stat.S_IMODE(out.stat().st_mode), stat.S_IMODE(plain.stat().st_mode))

    def test_force_on_a_link_keeps_what_it_points_at(self):
        kept = write_zarr(self.dir / "kept.zarr", self.vol)
        link = self.dir / "o.zarr"
        link.symlink_to(kept)
        with self.assertRaisesRegex(hp.HecatePrepError, "--force"):
            hp.prep(self.src, link, 9.6, z_center=9.5)
        hp.prep(self.src, link, 9.6, z_center=9.5, force=True)
        self.assertFalse(link.is_symlink())
        self.assertEqual(read_out(link).shape, (16, 12, 10))
        np.testing.assert_array_equal(read_out(kept), self.vol)
        self.assertEqual([p.name for p in self.dir.iterdir() if p.name.startswith(".")], [])

    def test_empty_volumes_and_groups(self):
        empty = self.dir / "e.zarr" / "0"
        empty.mkdir(parents=True)
        (empty.parent / ".zgroup").write_text(json.dumps({"zarr_format": 2}))
        meta = json.loads((self.src / "0" / ".zarray").read_text())
        (empty / ".zarray").write_text(json.dumps(dict(meta, shape=[0, 12, 10], chunks=[1, 12, 10])))
        with self.assertRaisesRegex(hp.HecatePrepError, "empty"):       # else every pixel would count as valid
            hp.back(self.map, self.dir / "b.png", valid_from=empty.parent)
        nested = self.dir / "n.zarr"
        (nested / "0").mkdir(parents=True)
        for d in (nested, nested / "0"):
            (d / ".zgroup").write_text(json.dumps({"zarr_format": 2}))
        with self.assertRaises(hp.HecatePrepError):
            hp.prep(nested, self.dir / "o.zarr", 9.6, z_center=9.5)
        (self.dir / "nothing").mkdir()
        with self.assertRaisesRegex(hp.HecatePrepError, "neither a zarr store"):
            hp.prep(self.dir / "nothing", self.dir / "o.zarr", 9.6, z_center=9.5)

    def test_a_damaged_chunk_is_an_error_not_a_traceback(self):
        (self.src / "0" / "0.0.0").write_bytes(b"not zlib")
        code, _, err = run(["hecateprep", "prep", str(self.src), str(self.dir / "o.zarr"), "--native-um", "9.6",
                            "--z-center", "9.5"])
        self.assertEqual(code, 2)
        self.assertIn("error: cannot read", err)
        self.assertEqual([p.name for p in self.dir.iterdir() if "partial" in p.name or p.name == "o.zarr"], [])

    def test_layer_files_must_be_consecutive(self):
        for names, bad in ((("00", "01", "03"), "01.tif is followed by 03.tif"), (("1", "01"), "is followed by")):
            folder = self.dir / f"layers{len(names)}"
            folder.mkdir()
            for n in names:
                vc3d_io.write_tiff(folder / f"{n}.tif", vc3d_io.Raster(4, 5, "u8", bytes(20)))
            with self.assertRaisesRegex(hp.HecatePrepError, bad):
                hp.prep(folder, self.dir / "o.zarr", 9.6, z_center=0, nz=1)

    def test_one_pixel_wide_layer_folder(self):
        folder = self.dir / "thin"
        folder.mkdir()
        for k in range(3):
            vc3d_io.write_tiff(folder / f"{k:02d}.tif", vc3d_io.Raster(4, 1, "u8", bytes([k + 1] * 4)))
        self.assertEqual(hp.prep(folder, self.dir / "o.zarr", 9.6, z_center=1, nz=1)["shape"], [1, 4, 1])

    def test_urls_are_refused(self):
        for call in (lambda: hp.prep("s3://bucket/x.zarr", self.dir / "o.zarr", 9.6, z_center=1),
                     lambda: hp.prep(self.src, "s3://bucket/x.zarr", 9.6, z_center=9.5),
                     lambda: hp.back("https://example.org/m.png", self.dir / "b.png", all_valid=True, shape=(4, 4)),
                     lambda: hp.back(self.map, "s3://bucket/b.png", all_valid=True, shape=(12, 10))):
            with self.assertRaisesRegex(hp.HecatePrepError, "local"):
                call()

    def test_back_refuses_a_bad_name_before_the_work_and_keeps_an_older_map(self):
        with self.assertRaisesRegex(hp.HecatePrepError, "write .tif, .tiff or .png"):
            hp.back(self.dir / "missing.png", self.dir / "new" / "b.jpg", all_valid=True, shape=(12, 10))
        self.assertFalse((self.dir / "new").exists())
        (self.dir / "folder.png").mkdir()
        with self.assertRaisesRegex(hp.HecatePrepError, "is a folder"):
            hp.back(self.map, self.dir / "folder.png", all_valid=True, shape=(12, 10))
        out = self.dir / "b.png"
        hp.back(self.map, out, all_valid=True, shape=(12, 10))
        good, keep = out.read_bytes(), hp._png16_bytes
        hp._png16_bytes = lambda *a: (_ for _ in ()).throw(OSError("no space left"))
        try:
            code, _, err = run(["hecateprep", "back", str(self.map), str(out), "--all-valid", "--shape", "12", "10"])
        finally:
            hp._png16_bytes = keep
        self.assertEqual((code, err.strip()), (2, "error: no space left"))
        self.assertEqual(out.read_bytes(), good)
        self.assertEqual([p.name for p in self.dir.iterdir() if "partial" in p.name], [])

    @unittest.skipIf(tifffile is None, "tifffile writes the float map")
    def test_a_float_map_that_is_not_a_probability(self):
        f = self.dir / "f.tif"
        for top, fine in ((1.0, True), (1.0005, True), (255.0, False)):
            a = np.zeros((12, 10), np.float32)
            a[3, 3] = top
            tifffile.imwrite(f, a)
            if fine:
                hp.back(f, self.dir / "b.png", all_valid=True, shape=(12, 10))
            else:                                   # clipping would turn every value above 1 into certain ink
                with self.assertRaisesRegex(hp.HecatePrepError, "runs from 0 to 255"):
                    hp.back(f, self.dir / "b.png", all_valid=True, shape=(12, 10))

    # ------------------------------------------------ sizes

    def test_giant_sizes_are_refused_at_once(self):
        start = time.monotonic()
        one = self.dir / "one.png"
        one.write_bytes(vc3d_io.png_bytes(1, 1, b"\x07"))
        for shape in ((10 ** 9, 10 ** 9), (10 ** 400, 2), (1, 10 ** 9), (40000, 40000)):
            with self.assertRaisesRegex(hp.HecatePrepError, "over the limit"):
                hp.back(one, self.dir / "b.png", all_valid=True, shape=shape)
        with self.assertRaisesRegex(hp.HecatePrepError, "more than 16 times apart"):
            hp.back(one, self.dir / "b.png", all_valid=True, shape=(1000, 1000))
        with self.assertRaisesRegex(hp.HecatePrepError, "more than 16 times apart"):
            hp.prep(self.src, self.dir / "o.zarr", 1000, target_um=9.6, z_center=9.5, nz=1)
        with self.assertRaisesRegex(hp.HecatePrepError, "whole number from 1 to"):
            hp.back(self.map, self.dir / "b.png", all_valid=True, shape=(12, 10), depth=0, order="team",
                    layers=10 ** 400)
        with self.assertRaisesRegex(hp.HecatePrepError, "over the limit"):          # a header alone claims the size
            hp._png_gray(np, png([bytes(2)], 2 ** 31))
        for shape, call in (([20, 10 ** 6, 10 ** 6], "mask"), ([20, 10 ** 6, 10 ** 6], "prep"), ([10 ** 9, 4, 4], "mask"),
                            ([9000, 30000, 30000], "mask")):
            big = self.dir / f"big{shape[0]}{shape[1]}{call}.zarr"              # chunks missing: it would read as zeros
            store(big, shape=shape, chunks=[20, 256, 256])
            with self.assertRaisesRegex(hp.HecatePrepError, "over the limit|too many to read"):
                if call == "mask":
                    hp.back(self.map, self.dir / "b.png", valid_from=big)
                else:
                    hp.prep(big, self.dir / "o.zarr", 9.6, z_center=9.5)
        self.assertLess(time.monotonic() - start, 20)
        self.assertFalse((self.dir / "o.zarr").exists() or (self.dir / "b.png").exists())

    @unittest.skipIf(tifffile is None, "tifffile reads the header")
    def test_a_tiff_header_that_claims_a_giant_image(self):
        f = self.dir / "g.tif"
        vc3d_io.write_tiff(f, vc3d_io.Raster(2, 2, "u8", bytes(4)))
        raw = bytearray(f.read_bytes())
        for i in range(2):                                      # width and height, the first two entries
            struct.pack_into("<I", raw, 10 + 12 * i + 8, 10 ** 6)
        f.write_bytes(raw)
        with self.assertRaisesRegex(hp.HecatePrepError, "too large"):
            hp.back(f, self.dir / "b.png", all_valid=True, shape=(12, 10))

    def test_a_layer_name_in_other_digits_is_not_a_layer(self):
        folder = self.dir / "sup"
        folder.mkdir()
        for n in ("00", "01", "\u00b2", "\u0663"):               # superscript two, Arabic-Indic three
            vc3d_io.write_tiff(folder / f"{n}.tif", vc3d_io.Raster(4, 5, "u8", bytes(20)))
        self.assertEqual(hp.prep(folder, self.dir / "o.zarr", 9.6, z_center=0.5, nz=1)["source_shape"], [2, 4, 5])

    def test_memory_and_value_errors_exit_2(self):
        keep = hp.prep
        for exc, text in ((MemoryError("x"), "not enough memory"), (ValueError("odd value"), "odd value"),
                          (OverflowError("too big"), "too big")):
            hp.prep = lambda *a, exc=exc: (_ for _ in ()).throw(exc)
            try:
                code, out, err = run(["hecateprep", "prep", "a", "b", "--native-um", "9"])
            finally:
                hp.prep = keep
            self.assertEqual((code, out), (2, ""))
            self.assertIn("error: ", err)
            self.assertIn(text, err)

    # ------------------------------------------------ zarr metadata

    def assert_exit_2(self, src, why, *more):
        code, out, err = run(["hecateprep", "prep", str(src), str(self.dir / "o.zarr"), "--native-um", "9.6",
                              "--z-center", "9.5", *more])
        self.assertEqual((code, out), (2, ""))
        self.assertRegex(err, "^error: .*" + why)
        self.assertFalse((self.dir / "o.zarr").exists())

    def test_level_stays_inside_the_store(self):
        write_zarr(self.dir / "other.zarr", self.vol)
        for level in ("../other.zarr/0", "..", ".", "", "/etc", "0/../../other.zarr/0", "a\\b", "0/"):
            self.assert_exit_2(self.src, "is not the name of an array inside the store", "--level", level)
        self.assert_exit_2(self.src, "has no array '1'; it has \\['0'\\]", "--level", "1")

    def test_only_known_codecs_are_read(self):
        def v3(codecs, **more):
            return dict(zarr_format=3, node_type="array", shape=[20, 12, 10], data_type="uint8", fill_value=0,
                        chunk_grid={"name": "regular", "configuration": {"chunk_shape": [20, 12, 10]}},
                        chunk_key_encoding={"name": "default"}, attributes={}, codecs=codecs, **more)
        raw = {"name": "bytes"}
        shard = {"name": "sharding_indexed", "configuration": {"chunk_shape": [20, 12, 10], "codecs": [raw, {"name": "pickle"}],
                                                               "index_codecs": [raw, {"name": "crc32c"}]}}
        bad = [dict(compressor={"id": "pickle"}), dict(compressor={"id": "made_up"}), dict(filters=[{"id": "pickle"}]),
               v3([raw, {"name": "numcodecs.pickle"}]), v3([raw, "made_up"]), v3([shard]),
               v3([raw], storage_transformers=[{"name": "made_up"}])]
        opened = []
        real = zarr.open if zarr is not None else None
        if zarr is not None:
            zarr.open = lambda *a, **k: opened.append(a) or real(*a, **k)
        try:
            for i, meta in enumerate(bad):
                s = self.dir / f"c{i}.zarr"
                store(s, **meta)
                self.assert_exit_2(s, "codec '[a-z_.]+' is not read here")
        finally:
            if zarr is not None:
                zarr.open = real
        self.assertEqual(opened, [])                            # refused before zarr sees the store
        ok = [v3([raw, {"name": c}]) for c in hp.CODECS] + [v3([raw, {"name": "numcodecs." + c}]) for c in hp.CODECS]
        ok += [dict(compressor={"id": c}) for c in hp.CODECS] + [dict(compressor=None)]
        for i, meta in enumerate(ok):
            s = self.dir / f"k{i}.zarr"
            store(s, **meta)
            self.assertEqual(hp._zarr_array(s, "0"), (s / "0", (20, 12, 10)))

    def test_odd_metadata_is_an_error_not_a_traceback(self):
        for i, meta in enumerate((dict(shape=[-20, 12, 10]), dict(shape=[20, 12]), dict(shape="x"), dict(shape=[20, 12, 1.5]),
                                  dict(chunks=[0, 12, 10]), dict(chunks=[20, 12]), dict(chunks=[20, 10 ** 6, 10 ** 6]),
                                  dict(dtype="|O"), dict(dtype="<u2"), dict(dtype=[["a", "|u1"]]), dict(compressor=5),
                                  dict(zarr_format=3, node_type="array"), dict(zarr_format=3, node_type="odd"))):
            s = self.dir / f"m{i}.zarr"
            store(s, **meta)
            self.assert_exit_2(s, "(cannot use|cannot read|expected|codec)")
        s = self.dir / "text.zarr"
        store(s)
        for text in ("[1]", "{", "[" * 100000, "\udcff"):
            (s / "0" / ".zarray").write_text(text, encoding="utf-8", errors="surrogateescape")
            self.assert_exit_2(s, "cannot read the zarr metadata")
        store(self.dir / "both.zarr")
        (self.dir / "both.zarr" / "0" / "zarr.json").write_text("{}")
        self.assert_exit_2(self.dir / "both.zarr", "both zarr v2 and v3")

    # ------------------------------------------------ --force

    def test_force_removes_a_zarr_store_and_nothing_else(self):
        def fresh(name):
            root = write_zarr(self.dir / name, self.vol)
            (root / ".zattrs").write_text("{}")
            nested = root / "1" / "0" / "0"                     # a level with "/" between the chunk numbers
            nested.mkdir(parents=True)
            (nested / "0").write_bytes(b"")
            (root / "1" / ".zarray").write_text((root / "0" / ".zarray").read_text())
            return root
        for i, extra in enumerate(("notes.txt", "0/notes.txt", "1/0/notes.txt", "2024", ".git/config", "0/0.0.0.bak",
                                   "photos/a.png", "0/\u00b2")):
            root = fresh(f"f{i}.zarr")
            f = root / extra
            f.parent.mkdir(exist_ok=True)
            f.write_text("keep")
            with self.assertRaisesRegex(hp.HecatePrepError, "not part of a zarr store; not replacing it"):
                hp.prep(self.src, root, 9.6, z_center=9.5, force=True)
            self.assertEqual(f.read_text(), "keep")
        root = fresh("link.zarr")
        (root / "0" / "7").symlink_to(self.map)
        with self.assertRaisesRegex(hp.HecatePrepError, "not part of a zarr store"):
            hp.prep(self.src, root, 9.6, z_center=9.5, force=True)
        root = fresh("plain.zarr")
        hp.prep(self.src, root, 9.6, z_center=9.5, force=True)
        self.assertEqual(sorted(p.name for p in root.iterdir()), [".zattrs", ".zgroup", "0"])       # level 1 went too
        v3 = self.dir / "v3.zarr"
        store(v3, zarr_format=3, node_type="array")
        (v3 / "0" / "c" / "0" / "0").mkdir(parents=True)
        (v3 / "0" / "c" / "0" / "0" / "0").write_bytes(b"")
        self.assertIsNone(hp._not_zarr(v3))
        (v3 / "0" / "c" / "readme").write_text("keep")
        self.assertEqual(hp._not_zarr(v3), v3 / "0" / "c" / "readme")

    def test_a_file_added_during_the_run_is_kept(self):
        out = write_zarr(self.dir / "o.zarr", self.vol)
        w = hp._ZarrV2Writer(out, (1, 2, 2), (1, 256, 256), {}, force=True)
        (out / "late.txt").write_text("keep")
        with self.assertRaisesRegex(hp.HecatePrepError, "late.txt"):
            w.commit()
        w.abort()
        self.assertEqual((out / "late.txt").read_text(), "keep")
        np.testing.assert_array_equal(read_out(out), self.vol)


if __name__ == "__main__":
    unittest.main()
