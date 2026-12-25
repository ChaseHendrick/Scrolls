"""kit seamjoin: join two winding meshes across the seam (port of Nieuwlaar's build_concat.py).

Synthetic fixtures only: a spiral sheet sampled on two rigid grids with a known integer offset, a small linear
drift of the true offset along the seam, ragged edges and a gap of a few columns. No scroll data."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kit import cli, seamjoin

try:
    import numpy as np
except ImportError:  # the core kit is standard library only
    np = None
try:
    import tifffile
except ImportError:
    tifffile = None
try:  # only to cross-check the numpy re-implementations
    from scipy.ndimage import gaussian_filter1d as scipy_gaussian1d, median_filter as scipy_median
except ImportError:
    scipy_gaussian1d = scipy_median = None

R0, PITCH, STEP = 600.0, 40.0, 20.0     # spiral radius and pitch (voxels), node spacing (voxels)
K_TRUE, DELTA_TRUE = 5, 60              # B row = A row + K, B column = A column - DELTA


def spiral(r, c):
    """Sheet position at A grid coordinates (row, column): columns along the spiral, rows along z."""
    th = c * STEP / R0
    rad = R0 + PITCH * th / (2 * np.pi)
    return np.stack([2000 + rad * np.cos(th), 2000 + rad * np.sin(th), 1000 + r * STEP], -1)


def drift(rb):
    """True residual offset of B row rb (rows, columns): a small linear drift along the seam."""
    return 0.2 + 0.006 * rb, -0.3 + 0.01 * rb


def grids(P, valid):
    P = P.astype(np.float32)
    P[~valid] = -1
    return [np.ascontiguousarray(P[..., i]) for i in range(3)]


def make_pair(hole_row=None, ragged="alternate"):
    """A 40 x 70 and B 45 x 50. The A edge is ragged: one node longer every other row ("alternate", which sends
    some edge nodes through the extrapolation and keep-original rules) or every other block of 8 rows."""
    rr, cc = np.mgrid[0:40, 0:70].astype(float)
    valid_a = cc <= 59 - (rr % 2 if ragged == "alternate" else (rr // 8) % 2)
    if hole_row is not None:
        valid_a[hole_row] = False
    rb, cb = np.mgrid[0:45, 0:50].astype(float)
    dr, dc = drift(rb)
    A = seamjoin.Mesh(*grids(spiral(rr, cc), valid_a), name="A")
    B = seamjoin.Mesh(*grids(spiral(rb - K_TRUE - dr, cb + DELTA_TRUE + dc), cb >= 2 + rb % 2), name="B")
    return A, B


def write_tifxyz(folder, mesh, scale=0.05):
    folder = Path(folder)
    folder.mkdir(parents=True)
    for a, arr in zip("xyz", (mesh.X, mesh.Y, mesh.Z)):
        seamjoin.write_tiff_f32(folder / f"{a}.tif", arr)
    (folder / "meta.json").write_text(json.dumps({"format": "tifxyz", "scale": [scale, scale]}))
    return folder


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = cli.main(argv)
    return rc, out.getvalue(), err.getvalue()


class ParsingTest(unittest.TestCase):
    """Standard library only."""

    def test_ids(self):
        self.assertEqual(seamjoin.parse_ids("1-5"), {1, 2, 3, 4, 5})
        self.assertEqual(seamjoin.parse_ids("1-3, 7"), {1, 2, 3, 7})
        self.assertEqual(seamjoin.parse_ids(""), set())
        with self.assertRaises(seamjoin.SeamJoinError):
            seamjoin.parse_ids("one")

    def test_boxes_formats(self):
        doc = {"note": "x", "letters": [{"id": 3, "label": "3", "box": [1, 2, 3, 4]}]}
        self.assertEqual(seamjoin.load_boxes(doc), [{"id": 3, "box": [1.0, 2.0, 3.0, 4.0]}])
        self.assertEqual(seamjoin.load_boxes("[[0, 0, 10, 10]]"), [{"id": None, "box": [0.0, 0.0, 10.0, 10.0]}])
        with self.assertRaises(seamjoin.SeamJoinError):
            seamjoin.load_boxes("[[0, 0, 10]]")
        with self.assertRaises(seamjoin.SeamJoinError):
            seamjoin.load_boxes("{not json")
        # a reversed or non-finite box would give an empty check region, so the strip check could not fail
        for bad in ([[10, 0, 0, 10]], [[0, 10, 10, 0]], [[0, 0, float("nan"), 10]]):
            with self.assertRaises(seamjoin.SeamJoinError, msg=bad):
                seamjoin.load_boxes(bad)
        self.assertEqual(seamjoin.load_boxes([[5, 5, 5, 5]]), [{"id": None, "box": [5.0, 5.0, 5.0, 5.0]}])

    def test_round_half_up(self):
        self.assertEqual(seamjoin._round(0.49999999999999994), 0)   # floor(x + 0.5) gives 1 here
        self.assertEqual(seamjoin._round(0.5), 1)
        self.assertEqual(seamjoin._round(2.5), 3)                   # np.round gives 2
        self.assertEqual(seamjoin._round(-2.5), -2)
        self.assertEqual(seamjoin._round(29.27), 29)
        self.assertEqual(seamjoin._round(249.5), 250)
        with self.assertRaises(seamjoin.SeamJoinError):
            seamjoin._round(float("nan"))

    def test_strip_table(self):
        self.assertEqual(seamjoin.load_strip_table("[[0, 100], [28, 8]]"), [(0.0, 100.0), (28.0, 8.0)])
        with self.assertRaises(seamjoin.SeamJoinError):
            seamjoin.load_strip_table("[[28, 100], [0, 8]]")
        with self.assertRaises(seamjoin.SeamJoinError):
            seamjoin.load_strip_table("[[0, 0]]")

    def test_layout_phase(self):
        # the crops and offsets of the source script: B at (-32, +160), A at (-2, -90), grid 128 x 336 at phase 16
        lay = seamjoin.layout((3, 120, 96, 266), (32, 123, 11, 176), 30, 250, phase_nodes=16)
        self.assertEqual((lay["row_b"], lay["col_b"], lay["row_a"], lay["col_a"]), (-32, 160, -2, -90))
        self.assertEqual(lay["grid"], [128, 336])
        tight = seamjoin.layout((3, 120, 96, 266), (32, 123, 11, 176), 30, 250)
        self.assertEqual((tight["row_b"], tight["col_b"], tight["grid"]), (-32, 154, [118, 330]))
        with self.assertRaises(seamjoin.SeamJoinError):
            seamjoin.layout((3, 120, 96, 266), (32, 123, 11, 176), 30, 250, place_b=(-32, 150), phase_nodes=16)
        with self.assertRaises(seamjoin.SeamJoinError):
            seamjoin.layout((3, 120, 96, 266), (32, 123, 11, 176), 30, 250, place_b=(-32, 160), grid=(128, 300))

    def test_help(self):
        rc = None
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as cm:
            rc = cli.main(["seamjoin", "build", "--help"])
        self.assertEqual(cm.exception.code, 0)
        self.assertIsNone(rc)


@unittest.skipIf(np is None, "numpy is needed for kit seamjoin")
class FilterTest(unittest.TestCase):
    @unittest.skipIf(scipy_gaussian1d is None, "scipy is only used to cross-check the numpy filters")
    def test_gaussian_and_median_match_scipy_bit_for_bit(self):
        rng = np.random.default_rng(1)
        for sigma in (1.5, 4.0, 0.7, 3.3):
            for n in (1, 2, 5, 17, 89, 300):
                y = rng.normal(size=n) * 30 + 250
                got = seamjoin.gaussian_filter1d(y, sigma)
                want = scipy_gaussian1d(y, sigma, mode="nearest")
                self.assertTrue((got.view(np.uint64) == want.view(np.uint64)).all(), (sigma, n))
                for size in (3, 5):
                    want = scipy_median(y, size=size, mode="nearest")
                    self.assertTrue((seamjoin.median_filter1d(y, size) == want).all(), (size, n))

    def test_filters_basic(self):
        y = np.array([0.0, 0, 10, 0, 0])
        self.assertEqual(seamjoin.median_filter1d(y, 3).tolist(), [0, 0, 0, 0, 0])
        const = np.full(9, 3.25)
        np.testing.assert_allclose(seamjoin.gaussian_filter1d(const, 1.5), const, rtol=0, atol=1e-12)
        w, r = seamjoin.gaussian_kernel(1.5)
        self.assertEqual(r, 6)
        self.assertAlmostEqual(float(w.sum()), 1.0, places=12)


@unittest.skipIf(np is None, "numpy is needed for kit seamjoin")
class TiffTest(unittest.TestCase):
    def test_writer_round_trips(self):
        from kit import vc3d_io
        a = np.arange(35, dtype=np.float32).reshape(5, 7) - 1.5
        a[2, 3] = -1
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.tif"
            seamjoin.write_tiff_f32(p, a)
            r = vc3d_io.read_tiff(p)
            back = np.frombuffer(r.data.tobytes(), dtype=np.float32).reshape(r.h, r.w)
            self.assertTrue((back.view(np.uint32) == a.view(np.uint32)).all())
            if tifffile is not None:
                self.assertTrue((tifffile.imread(p).view(np.uint32) == a.view(np.uint32)).all())

    @unittest.skipIf(tifffile is None, "tifffile is only used to cross-check the byte layout")
    def test_writer_matches_tifffile_bytes(self):
        rng = np.random.default_rng(2)
        with tempfile.TemporaryDirectory() as d:
            for shape in ((8, 12), (128, 336), (1, 1), (37, 5), (300, 1001)):
                a = rng.normal(size=shape).astype(np.float32)
                mine, theirs = Path(d) / "a.tif", Path(d) / "b.tif"
                seamjoin.write_tiff_f32(mine, a)
                tifffile.imwrite(theirs, a)
                if mine.read_bytes() != theirs.read_bytes():
                    if tifffile.__version__ != "2026.9.20":
                        self.skipTest(f"tifffile {tifffile.__version__} writes another layout; the writer follows "
                                      "2026.9.20")
                    self.fail(f"byte layout differs from tifffile for {shape}")


@unittest.skipIf(np is None, "numpy is needed for kit seamjoin")
class MeasureTest(unittest.TestCase):
    def test_recovers_offsets_and_drift(self):
        A, B = make_pair()
        m = seamjoin.measure_offsets(A, B)
        self.assertEqual((m["K"], m["DELTA"]), (K_TRUE, DELTA_TRUE))
        self.assertEqual(m["rows_used"], 40)
        for row in m["per_row"]:
            dr, dc = drift(row["r_b"])
            self.assertAlmostEqual(row["Kc"], K_TRUE + dr, delta=0.02)
            self.assertAlmostEqual(row["Dc"], DELTA_TRUE + dc, delta=0.08)

    def test_converges_from_a_wrong_start(self):
        A, B = make_pair()
        for k0 in (0, 2, 9, 12):
            m = seamjoin.measure_offsets(A, B, k_init=k0)
            self.assertEqual(m["K"], K_TRUE, k0)
            self.assertTrue(m["converged"], k0)
            self.assertIsNone(m["K_cycle"])

    def test_cycle_is_resolved_whatever_the_start(self):
        # Pairing at K = 5 measures 5.55 (rounds to 6) and at K = 6 measures 5.40 (rounds to 5): no K is its own
        # rounded median. The answer must not depend on the start, and the record must say so.
        A, B = make_pair()
        real = seamjoin.edge_offsets

        def fake(A_, B_, okcA, okcB, pa, pb, K):
            rows, skipped = real(A_, B_, okcA, okcB, pa, pb, K)
            kc = {5: 5.55, 6: 5.40}.get(K, 5.55)
            return [dict(r, Kc=kc) for r in rows], skipped

        with mock.patch.object(seamjoin, "edge_offsets", fake):
            got = [seamjoin.measure_offsets(A, B, k_init=k0) for k0 in (5, 6, 9)]
        self.assertEqual([m["K"] for m in got], [5, 5, 5])          # |5.55 - 5| < |5.40 - 6|
        self.assertEqual([m["converged"] for m in got], [False, False, False])
        self.assertEqual([m["K_cycle"] for m in got], [[5, 6]] * 3)
        self.assertEqual(got[0]["K_median"], 5.55)

    def test_measure_rows_and_parts(self):
        A, B = make_pair()
        m = seamjoin.measure_offsets(A, B, part_a=(0, 40, 0, 70), part_b=(0, 45, 0, 50), measure_rows=(30, 40))
        self.assertEqual(m["rows_used"], 10)
        self.assertEqual((m["K"], m["DELTA"]), (K_TRUE, DELTA_TRUE))
        with self.assertRaises(seamjoin.SeamJoinError):
            seamjoin.measure_offsets(A, B, part_a=(0, 40, 0, 99))


@unittest.skipIf(np is None, "numpy is needed for kit seamjoin")
class JoinTest(unittest.TestCase):
    def setUp(self):
        self.A, self.B = make_pair()

    def join(self, **kw):
        kw.setdefault("px", 20)
        kw.setdefault("strip_nodes", 20)
        return seamjoin.join(self.A, self.B, **kw)

    def test_untouched_nodes_are_bit_identical(self):
        res = self.join()
        lay, Cg, src = res["layout"], res["xyz"], res["source"]
        self.assertEqual((res["K"], res["DELTA"]), (K_TRUE, DELTA_TRUE))
        bits = Cg.view(np.uint32)
        for mesh, code, r0, c0 in ((self.A, seamjoin.FROM_A, lay["row_a"], lay["col_a"]),
                                   (self.B, seamjoin.FROM_B, lay["row_b"], lay["col_b"])):
            RR, CC = np.nonzero(src == code)
            org = np.stack([mesh.X, mesh.Y, mesh.Z], -1)[RR - r0, CC - c0]
            self.assertTrue((bits[RR, CC] == org.view(np.uint32)).all())
        # every valid B node is there, at its rigid place
        rb, cb = np.nonzero(self.B.ok)
        self.assertTrue((src[rb + lay["row_b"], cb + lay["col_b"]] == seamjoin.FROM_B).all())
        # A nodes well left of the strip are original
        ra, ca = np.nonzero(self.A.ok & (np.arange(70)[None, :] < 30))
        self.assertTrue((src[ra + lay["row_a"], ca + lay["col_a"]] == seamjoin.FROM_A).all())
        # no valid A node is lost: every one is original or resampled
        self.assertEqual(res["nodes"]["a_original"] + res["nodes"]["a_resampled_in_transition_strip"],
                         int(self.A.ok.sum()))
        self.assertGreater(res["strip_count"]["extrapolated"], 0)    # the ragged edge rules ran
        self.assertGreater(res["strip_count"]["kept_original"], 0)
        valid = res["valid"]
        self.assertTrue((Cg[~valid] == -1).all())

    def test_seam_is_continuous(self):
        self.A, self.B = make_pair(ragged="blocks")
        res = self.join()
        self.assertEqual(res["strip_count"]["kept_original"], 0)
        lay, Cg = res["layout"], res["xyz"].astype(np.float64)
        bridged = [s for s in res["seam_rows"] if s["bridged"]]
        self.assertEqual(len(bridged), 40)
        self.assertGreater(res["nodes"]["bridge"], 0)
        fixed_z, naive_z, fixed_step, naive_step = [], [], [], []
        for s in bridged:
            R, cL, cR = s["R"], s["C_L"], s["C_R"]
            ref = np.mean([np.linalg.norm(Cg[R, c + 1] - Cg[R, c]) for c in range(cR, cR + 3)])
            steps = [np.linalg.norm(Cg[R, c + 1] - Cg[R, c]) for c in range(cL, cR)]
            fixed_step.append(max(abs(v - ref) for v in steps))
            fixed_z.append(abs(Cg[R, cL, 2] - Cg[R, cR, 2]))
            ra, rb = R - lay["row_a"], R - lay["row_b"]
            L = int(np.nonzero(self.A.ok[ra])[0].max())
            F = int(np.nonzero(self.B.ok[rb])[0].min())
            gap = (F + lay["col_b"]) - (L + lay["col_a"])
            naive_step.append(abs(np.linalg.norm(self.B.P[rb, F] - self.A.P[ra, L]) / gap - ref))
            naive_z.append(abs(self.B.P[rb, F, 2] - self.A.P[ra, L, 2]))
        # without the strip the edge rows are 4 to 9 voxels apart in z; with it they line up
        self.assertGreater(min(naive_z), 3.5)
        self.assertLess(max(fixed_z), 0.5)
        # every 3D step across the bridge stays within 2 percent of the grid spacing next to it
        self.assertLess(max(fixed_step), 0.4)
        self.assertLess(np.median(fixed_step), np.median(naive_step))
        sp = res["seam_vox_per_step"]
        self.assertLess(abs(sp["med"] - STEP), 1.0)

    def test_exclusion_box_is_respected(self):
        base = self.join()
        lay = base["layout"]
        # a box on A just left of the seam, output rows 10 to 15, 12 to 8 nodes left of the A edge
        edge = 58 + lay["col_a"]
        box = [(edge - 12) * 20.0, 10 * 20.0, (edge - 8) * 20.0, 15 * 20.0]
        res = self.join(exclude=[{"id": 7, "box": box}])
        src = res["source"]
        r0, r1, c0, c1 = 10 - 1, 15 + 1, edge - 12 - 1, edge - 8 + 1
        sub = src[r0:r1 + 1, c0:c1 + 1]
        self.assertFalse(((sub == seamjoin.A_RESAMPLED) | (sub == seamjoin.BRIDGE)).any())
        self.assertTrue((base["source"][r0:r1 + 1, c0:c1 + 1] == seamjoin.A_RESAMPLED).any())   # it would have
        limit = edge - 8 + 1   # ceil(x1 / px + 0.5)
        for R in range(8, 18):
            cols = np.nonzero(src[R] == seamjoin.A_RESAMPLED)[0]
            self.assertTrue(len(cols) and cols.min() > limit, R)
        self.assertEqual(res["exclusion"]["boxes_used"], 1)
        # a box over the B side blocks the strip unless its id is skipped
        on_b = [{"id": 1, "box": [(edge + 10) * 20.0, 10 * 20.0, (edge + 14) * 20.0, 15 * 20.0]}]
        with self.assertRaises(seamjoin.SeamJoinError):
            self.join(exclude=on_b)
        ok = self.join(exclude=on_b, skip_ids={1})
        self.assertTrue((ok["xyz"].view(np.uint32) == base["xyz"].view(np.uint32)).all())

    def test_phase_aligned_placement(self):
        res = self.join(phase_nodes=16)
        lay = res["layout"]
        self.assertEqual(lay["row_b"] % 16, 0)
        self.assertEqual(lay["col_b"] % 16, 0)
        self.assertEqual([v % 16 for v in lay["grid"]], [0, 0])
        self.assertEqual((lay["row_a"] - lay["row_b"], lay["col_b"] - lay["col_a"]), (K_TRUE, DELTA_TRUE))
        rb, cb = np.nonzero(self.B.ok)
        got = res["xyz"][rb + lay["row_b"], cb + lay["col_b"]]
        org = np.stack([self.B.X, self.B.Y, self.B.Z], -1)[rb, cb]
        self.assertTrue((got.view(np.uint32) == org.view(np.uint32)).all())
        given = self.join(offset=(K_TRUE, DELTA_TRUE), place_b=(32, 64), phase_nodes=16, grid=(96, 192))
        self.assertEqual(given["layout"]["grid"], [96, 192])
        self.assertEqual((given["layout"]["row_a"], given["layout"]["col_a"]), (32 + K_TRUE, 64 - DELTA_TRUE))

    def test_strip_table_and_bridge_limits(self):
        res = self.join(strip_table=[[0, 30], [20, 6], [45, 6]])
        w = res["strip"]["width_used"]
        self.assertEqual(w[0], 30.0)
        self.assertEqual(w[30], 6.0)
        none = self.join(rand_max=2)
        self.assertEqual(none["nodes"]["bridge"], 0)
        self.assertEqual(none["bridged_rows"], 0)

    def test_gap_in_seam_rows_is_filled(self):
        A, B = make_pair(hole_row=20)
        res = seamjoin.join(A, B, px=20, strip_nodes=20)
        self.assertEqual(res["seam"]["row_gaps_filled"], 1)
        self.assertEqual(res["nodes"]["a_original"] + res["nodes"]["a_resampled_in_transition_strip"], int(A.ok.sum()))

    def test_offset_mismatch_is_caught(self):
        with self.assertRaises(seamjoin.SeamJoinError):
            self.join(offset=(K_TRUE, DELTA_TRUE), place_b=(0, 0))   # A would land at column -60

    def test_source_note_follows_the_parameters(self):
        self.assertIn("up to one node of extrapolation", seamjoin._source_note(self.A, self.B, self.join()))
        note = seamjoin._source_note(self.A, self.B, self.join(extrapolate_max=2.0))
        self.assertIn("up to 2 nodes of extrapolation", note)
        self.assertNotIn("one node", note)
        self.assertIn("no extrapolation", seamjoin._source_note(self.A, self.B, self.join(extrapolate_max=0.0)))

    def test_scale_must_be_two_positive_numbers(self):
        for bad in ([0.0, 0.05], [0.05], "0.05"):
            A = seamjoin.Mesh(self.A.X, self.A.Y, self.A.Z, name="A", scale=bad)
            with self.assertRaises(seamjoin.SeamJoinError, msg=bad):
                seamjoin.join(A, self.B, strip_nodes=20)
        A = seamjoin.Mesh(self.A.X, self.A.Y, self.A.Z, name="A", scale=[0.05, 0.05])
        B = seamjoin.Mesh(self.B.X, self.B.Y, self.B.Z, name="B", scale=[0.1, 0.1])
        with self.assertRaises(seamjoin.SeamJoinError):       # rigid grids need one node spacing, --px or not
            seamjoin.join(A, B, strip_nodes=20, px=20)


@unittest.skipIf(np is None, "numpy is needed for kit seamjoin")
class CliTest(unittest.TestCase):
    def test_measure_and_build_round_trip(self):
        A, B = make_pair()
        with tempfile.TemporaryDirectory() as d:
            pa = write_tifxyz(Path(d) / "wA.tifxyz", A)
            pb = write_tifxyz(Path(d) / "wB.tifxyz", B)
            rc, out, err = run_cli(["seamjoin", "measure", str(pa), str(pb), "--phase-nodes", "16", "--json"])
            self.assertEqual(rc, 0, err)
            m = json.loads(out)
            self.assertEqual((m["K"], m["DELTA"]), (K_TRUE, DELTA_TRUE))
            self.assertEqual(m["layout"]["col_b"] % 16, 0)
            out_dir = Path(d) / "out"
            argv = ["seamjoin", "build", str(pa), str(pb), "--out-dir", str(out_dir), "--strip-nodes", "20",
                    "--phase-nodes", "16", "--json"]
            rc, out, err = run_cli(argv)
            self.assertEqual(rc, 0, err)
            rec = json.loads(out)
            name = "seamjoin_wA-wB"
            seg = out_dir / f"{name}.tifxyz"
            self.assertEqual(rec["name"], name)
            self.assertTrue(all(rec["checks"].values()))
            for f in ("x.tif", "y.tif", "z.tif", "meta.json"):
                self.assertEqual(rec["output_sha256"][f], seamjoin._sha(seg / f))
            X = seamjoin._read_f32(seg / "x.tif")
            ns = np.load(out_dir / f"{name}_node_source.npz")
            self.assertEqual(sorted(ns.files), ["source", "valid"])
            self.assertEqual(X.shape, tuple(rec["nodes_hw"]))
            self.assertEqual(int(ns["valid"].sum()), rec["valid_nodes"])
            self.assertTrue((X[~ns["valid"]] == -1).all())
            meta = json.loads((seg / "meta.json").read_text())
            self.assertEqual(meta["scale"], [0.05, 0.05])
            self.assertEqual(meta["concat"]["row_offset_b_minus_a"], K_TRUE)
            self.assertEqual(meta["concat"]["parts"][0]["sha256"]["x.tif"], seamjoin._sha(pa / "x.tif"))
            V = X[ns["valid"]]
            self.assertEqual(meta["bbox"][0][0], float(V.min()))
            self.assertTrue((json.loads((out_dir / "build.json").read_text())["nodes"] == rec["nodes"]))
            # an existing output is kept without --force, replaced bit for bit with it
            rc, out, err = run_cli(argv)
            self.assertEqual(rc, 1)
            self.assertIn("--force", err)
            before = (seg / "x.tif").read_bytes()
            rc, out, err = run_cli(argv + ["--force"])
            self.assertEqual(rc, 0, err)
            self.assertEqual((seg / "x.tif").read_bytes(), before)
            # given offsets, an exclusion file and skip ids through the command line
            boxes = Path(d) / "boxes.json"
            boxes.write_text(json.dumps({"letters": [{"id": 2, "box": [0, 0, 40, 40]}]}))
            rc, out, err = run_cli(["seamjoin", "build", str(pa), str(pb), "--out-dir", str(Path(d) / "o2"),
                                    "--offset", str(K_TRUE), str(DELTA_TRUE), "--strip-nodes", "20",
                                    "--exclude", str(boxes), "--exclude-skip-ids", "2"])
            self.assertEqual(rc, 0, err)
            self.assertIn("integrity checks passed (they do not test the offsets)", out)
            rc, out, err = run_cli(["seamjoin", "build", str(pa), str(pb), "--out-dir", str(Path(d) / "o3"),
                                    "--strip-nodes", "20"])
            self.assertEqual(rc, 0, err)
            for f in ("x.tif", "y.tif", "z.tif"):   # given = measured offsets, skipped box = no box
                self.assertEqual((Path(d) / "o2" / f"{name}.tifxyz" / f).read_bytes(),
                                 (Path(d) / "o3" / f"{name}.tifxyz" / f).read_bytes())
            # a placement off the phase is refused
            rc, out, err = run_cli(["seamjoin", "measure", str(pa), str(pb), "--phase-nodes", "16",
                                    "--place-b", "3", "64"])
            self.assertEqual(rc, 1)
            self.assertIn("phase", err)

    def pair(self, folder):
        A, B = make_pair()
        return write_tifxyz(Path(folder) / "wA.tifxyz", A), write_tifxyz(Path(folder) / "wB.tifxyz", B)

    def test_an_input_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = self.pair(d)
            links = Path(d) / "links" / "joined.tifxyz"          # an output folder whose y.tif is a link to A's
            links.mkdir(parents=True)
            (links / "y.tif").symlink_to(a / "y.tif")
            (Path(d) / "other").symlink_to(d)
            os.link(b / "x.tif", Path(d) / "build.json")         # and an output file that is B's x.tif by another name
            (Path(d) / "sub").mkdir()
            (Path(d) / "sub" / "build.json").write_text("[[0, 0, 1, 1]]")
            before = {p: p.read_bytes() for p in Path(d).rglob("*") if p.is_file()}
            cases = [(["--out-dir", d, "--name", "wA"]), (["--out-dir", d, "--name", "wB"]),
                     (["--out-dir", str(Path(d) / "other"), "--name", "wA"]), (["--out-dir", d, "--name", "new"]),
                     (["--out-dir", str(Path(d) / "links"), "--name", "joined"]),
                     (["--out-dir", str(Path(d) / "sub"), "--exclude", str(Path(d) / "sub" / "build.json")])]
            for case in cases:
                rc, _, err = run_cli(["seamjoin", "build", str(a), str(b), "--strip-nodes", "20", "--force", *case])
                self.assertEqual(rc, 1, case)
                self.assertIn(" is the input ", err)
                self.assertEqual({p: p.read_bytes() for p in Path(d).rglob("*") if p.is_file()}, before, case)

    def test_a_link_among_the_outputs_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = self.pair(d)
            mine = Path(d) / "mine"
            mine.mkdir()
            for f in ("x.tif", "build.json"):
                (mine / f).write_text("mine")
            links = {"folder": ("j.tifxyz", mine), "file": ("j.tifxyz/x.tif", mine / "x.tif"),
                     "record": ("build.json", mine / "build.json"), "map": ("j_node_source.npz", mine / "x.tif"),
                     "dangling": ("j.tifxyz/meta.json", mine / "new.json")}
            for case, (name, target) in links.items():
                out = Path(d) / case
                (out / name).parent.mkdir(parents=True, exist_ok=True)
                (out / name).symlink_to(target)
                for force in ([], ["--force"]):
                    rc, _, err = run_cli(["seamjoin", "build", str(a), str(b), "--out-dir", str(out), "--name", "j", *force])
                    self.assertEqual((rc, err.count("\n")), (1, 1), (case, force, err))
                    self.assertIn(" is a link; ", err)
                self.assertEqual({p.name: p.read_text() for p in mine.iterdir()}, {"x.tif": "mine", "build.json": "mine"})
            out = Path(d) / "hard"
            out.mkdir()
            os.link(mine / "build.json", out / "build.json")         # --force replaces the name, not the other file
            argv = ["seamjoin", "build", str(a), str(b), "--out-dir", str(out), "--name", "j"]
            self.assertEqual(run_cli(argv)[0], 1)
            self.assertEqual(run_cli(argv + ["--force"])[0], 0)
            self.assertEqual((mine / "build.json").read_text(), "mine")
            self.assertIn("offsets", json.loads((out / "build.json").read_text()))

    def test_a_folder_named_like_an_output_costs_no_file(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = self.pair(d)
            out = Path(d) / "out"
            argv = ["seamjoin", "build", str(a), str(b), "--out-dir", str(out), "--name", "j"]
            self.assertEqual(run_cli(argv)[0], 0)
            (out / "build.json").unlink()
            (out / "build.json").mkdir()
            before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
            rc, _, err = run_cli(argv + ["--force"])
            self.assertEqual((rc, err.count("\n")), (1, 1), err)
            self.assertIn("build.json exists and is not a file", err)
            self.assertEqual({p: p.read_bytes() for p in out.rglob("*") if p.is_file()}, before)

    def test_a_cut_off_grid_is_refused_with_and_without_tifffile(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = self.pair(d)
            raw = (a / "x.tif").read_bytes()
            for data in (raw[:-2000], raw[:100], b""):
                (a / "x.tif").write_bytes(data)
                for modules in ({}, {"tifffile": None}):
                    with mock.patch.dict("sys.modules", modules):
                        rc, out, err = run_cli(["seamjoin", "build", str(a), str(b), "--out-dir", str(Path(d) / "o")])
                    self.assertEqual((rc, out), (1, ""), (len(data), modules))
                    self.assertIn("cannot read it as a TIFF", err)
                    self.assertFalse((Path(d) / "o").exists())

    def test_wrong_inputs_give_a_warning_and_right_ones_none(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = self.pair(d)
            cases = [((a, b), [], []), ((b, a), [], ["times the node spacing", "are not bridged"]),
                     ((a, b), ["--offset", "8", "60"], ["-2.65 rows"]),
                     ((a, b), ["--rand-max", "2"], ["are not bridged"])]
            for i, (pair, extra, words) in enumerate(cases):
                out_dir = Path(d) / f"o{i}"
                rc, _, err = run_cli(["seamjoin", "build", *map(str, pair), "--out-dir", str(out_dir), *extra])
                self.assertEqual(rc, 0, err)
                record = json.loads((out_dir / "build.json").read_text())
                self.assertEqual(err.count("kit seamjoin: warning: "), len(record["warnings"]))
                self.assertEqual(bool(record["warnings"]), bool(words), (i, err))
                for w in words:
                    self.assertIn(w, err)

    def test_numbers_that_are_not_finite_are_refused_in_one_line(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = self.pair(d)
            for flag in ("--sigma", "--seam-sigma", "--taper-rows", "--extrapolate-max", "--margin", "--min-strip",
                         "--strip-nodes", "--d-max", "--px"):
                rc, _, err = run_cli(["seamjoin", "build", str(a), str(b), "--out-dir", str(Path(d) / "o"), flag, "nan"])
                self.assertEqual((rc, err.count("\n")), (1, 1), (flag, err))
                self.assertIn(flag, err)

    def test_px_is_only_the_box_frame_and_outputs_are_kept(self):
        A, B = make_pair()
        with tempfile.TemporaryDirectory() as d:
            pa = write_tifxyz(Path(d) / "wA.tifxyz", A)       # meta.json scale 0.05: 20 voxels per node
            pb = write_tifxyz(Path(d) / "wB.tifxyz", B)
            base = ["seamjoin", "build", str(pa), str(pb), "--strip-nodes", "20"]
            metas = {}
            for tag, extra in (("scale", []), ("px10", ["--px", "10"])):
                rc, out, err = run_cli(base + ["--out-dir", str(Path(d) / tag)] + extra)
                self.assertEqual(rc, 0, err)
                metas[tag] = json.loads((Path(d) / tag / "seamjoin_wA-wB.tifxyz" / "meta.json").read_text())
            # --px moves only the exclusion frame (no boxes here): the grid keeps 20 voxels per node
            self.assertEqual(metas["px10"]["scale"], [0.05, 0.05])
            self.assertEqual(metas["px10"]["area_vx2"], metas["scale"]["area_vx2"])
            ns = np.load(Path(d) / "scale" / "seamjoin_wA-wB_node_source.npz")["valid"]
            quads = int((ns[:-1, :-1] & ns[1:, :-1] & ns[:-1, 1:] & ns[1:, 1:]).sum())
            self.assertEqual(metas["scale"]["area_vx2"], quads * 400.0)
            # a second name in the same folder would replace build.json: refused without --force
            shared = Path(d) / "shared"
            rc, out, err = run_cli(base + ["--out-dir", str(shared), "--name", "one"])
            self.assertEqual(rc, 0, err)
            rc, out, err = run_cli(base + ["--out-dir", str(shared), "--name", "two"])
            self.assertEqual(rc, 1)
            self.assertIn("build.json", err)
            self.assertFalse((shared / "two.tifxyz").exists())
            self.assertEqual(json.loads((shared / "build.json").read_text())["name"], "one")
            rc, out, err = run_cli(base + ["--out-dir", str(shared), "--name", "two", "--force"])
            self.assertEqual(rc, 0, err)
            self.assertEqual(json.loads((shared / "build.json").read_text())["name"], "two")


if __name__ == "__main__":
    unittest.main()
