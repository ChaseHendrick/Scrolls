"""Tests for kit.mesh2tifxyz: triangle meshes with no UVs to tifxyz grids."""

import io
import json
import math
import os
import sys
import tempfile
import unittest
import warnings
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

try:
    import numpy as np
    import scipy  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

sys.path.insert(0, str(Path(__file__).resolve().parent))

QUIET = dict(log=lambda *a: None)


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class MeshToTifxyzTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        import kit.mesh2tifxyz as m
        import mesh2tifxyz_fixtures as fx
        cls.m, cls.fx = m, fx

    def _grid_quad(self, w=30, h=20, step=4.0):
        """A flat sheet as a regular quad grid split into triangles, in the xz plane at y = 100."""
        xs, zs = np.meshgrid(np.arange(w) * step, np.arange(h) * step)
        V = np.stack([xs + 50, np.full(xs.shape, 100.0), zs], -1).reshape(-1, 3)
        idx = np.arange(w * h).reshape(h, w)
        a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
        F = np.concatenate([np.stack([a, b, d], -1).reshape(-1, 3), np.stack([a, d, c], -1).reshape(-1, 3)])
        return V, F

    def test_obj_round_trip_with_polygons_and_uv(self):
        m = self.m
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "q.obj")
            Path(p).write_text("v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nvt 0 0\nvt 1 0\nvt 1 1\nvt 0 1\n"
                               "vn 0 0 1\nf 1/1/1 2/2/1 3/3/1 4/4/1\n")
            V, F, UV = m.read_obj(p)
            self.assertEqual(V.shape, (4, 3))
            self.assertEqual(F.tolist(), [[0, 1, 2], [0, 2, 3]])
            self.assertEqual(UV.tolist(), [[0, 0], [1, 0], [1, 1], [0, 1]])
            q = os.path.join(td, "o.obj")
            m.write_obj(q, V, F, UV)
            V2, F2, UV2 = m.read_obj(q)
            self.assertTrue(np.allclose(V, V2) and (F == F2).all() and np.allclose(UV, UV2))

    def test_clean_merges_drops_and_orients(self):
        m = self.m
        V, F = self._grid_quad(6, 5)
        F = F.copy()
        F[3] = F[3][[0, 2, 1]]                                   # one face the wrong way
        V2 = np.concatenate([V, V[:1]])                          # a duplicate vertex
        F2 = np.concatenate([F, [[0, 0, 1]], F[:1], [[len(V), 1, 7]]])   # degenerate, duplicate, uses the copy
        Vc, Fc, _, rec = m.clean(V2, F2)
        self.assertEqual(rec["merged_vertices"], 1)
        self.assertGreaterEqual(rec["degenerate_faces"], 1)
        self.assertGreaterEqual(rec["duplicate_faces"], 1)
        N, _ = m.face_normals(Vc, Fc)
        self.assertTrue((np.abs(N @ N[0] - 1) < 1e-9).all(), "faces must agree after orienting")

    def test_flat_sheet_is_exact(self):
        m = self.m
        V, F = self._grid_quad(31, 21, 4.0)                      # 120 x 80 voxels
        xyz, valid, rec, _ = m.convert_mesh(V, F, step=20.0, **QUIET)
        g = rec["grid"]
        self.assertEqual(rec["raster"]["contested"], 0)
        self.assertEqual(valid.shape, (5, 7))
        self.assertTrue(valid.all())
        self.assertEqual(g["edges_within_10pct"], 1.0)
        self.assertEqual(g["singular_cells"], 0)
        # the nodes lie on the sheet (y = 100) and rows follow z
        self.assertTrue(np.allclose(xyz[..., 1], 100.0))
        self.assertTrue((np.diff(xyz[:, 0, 2]) > 0).all())

    def test_spiral_with_fold_has_no_singularities_but_plane_does(self):
        m, fx = self.m, self.fx
        V, F, P = fx.spiral_mesh(n=2500, fold=True)
        xyz, valid, rec, (Vr, Fr, UVr) = m.convert_mesh(V, F, step=20.0, **QUIET)
        self.assertEqual(rec["raster"]["contested"], 0)
        self.assertEqual(rec["param"]["flipped_after"], 0)
        self.assertEqual(rec["grid"]["jump_edges"], 0)
        self.assertGreater(rec["grid"]["edges_within_10pct"], 0.95)
        # unrolled length matches the true one within 2 percent
        L_true = float(np.ptp(P[:, 0]))
        self.assertAlmostEqual(float(np.ptp(UVr[:, 0])) / L_true, 1.0, delta=0.02)
        # the plane projection of the same mesh contests many nodes and jumps between layers
        UV = m.plain_uv(V, F, "plane")
        _x, _v, info = m.rasterize(V, F, UV, 20.0, mode="first")
        self.assertGreater(info["contested"], 20)
        self.assertGreater(m.grid_metrics(_x, _v, 20.0)["jump_edges"], 20)

    def test_center_estimate_on_spiral(self):
        m, fx = self.m, self.fx
        V, F, _ = fx.spiral_mesh(n=2000, center=(700.0, 300.0))
        c = m.estimate_center(V, F)
        self.assertIsNotNone(c)
        self.assertLess(np.abs(c.at(np.array([100.0]))[0] - [700.0, 300.0]).max(), 10.0)

    def test_flat_patch_has_no_center(self):
        m = self.m
        V, F = self._grid_quad(20, 20, 4.0)
        self.assertIsNone(m.estimate_center(V, F))

    def test_ring_is_cut_along_one_seam(self):
        m, fx = self.m, self.fx
        V, F = fx.ring_mesh(radius=150.0, height=120.0, nt=90, nz=12)
        xyz, valid, rec, (Vr, Fr, UVr) = m.convert_mesh(V, F, step=20.0, **QUIET)
        self.assertIn("seam_angle_deg", rec["disk"])
        self.assertEqual(rec["raster"]["contested"], 0)
        self.assertEqual(rec["grid"]["singular_cells"], 0)
        # the unrolled width is the circumference, within 3 percent
        self.assertAlmostEqual(float(np.ptp(UVr[:, 0])) / (2 * math.pi * 150.0), 1.0, delta=0.03)

    def test_hole_stays_a_hole(self):
        m, fx = self.m, self.fx
        V, F, _ = fx.spiral_mesh(n=3000, fold=False, hole=((0.5, 0.5), 40.0))
        xyz, valid, rec, _ = m.convert_mesh(V, F, step=10.0, **QUIET)
        self.assertEqual(rec["disk"]["holes_filled"], 1)
        self.assertEqual(rec["raster"]["contested"], 0)
        H, W = valid.shape
        self.assertFalse(valid[H // 2, W // 2], "the middle of the hole must not be filled")
        # no grid node lies off the real faces: every node is within a voxel of the mesh
        from scipy.spatial import cKDTree
        P = V[F].mean(1)
        d, _i = cKDTree(np.concatenate([V, P])).query(xyz[valid])
        self.assertLess(float(d.max()), 12.0)

    def test_two_sided_shell_keeps_one_side(self):
        m, fx = self.m, self.fx
        V, F, _ = fx.spiral_mesh(n=1500, fold=False, t0=0.0, t1=5.0)
        Vs, Fs = fx.shell_from_sheet(V, F, thickness=4.0)
        self.assertGreater(m.shell_test(Vs, Fs), 0.5)
        self.assertLess(m.shell_test(V, F), 0.2)
        xyz, valid, rec, (Vr, Fr, UVr) = m.convert_mesh(Vs, Fs, step=20.0, **QUIET)
        self.assertEqual(rec["side"]["side"], "outer")
        self.assertEqual(rec["raster"]["contested"], 0)
        _, A0 = m.face_normals(V, F)
        _, A1 = m.face_normals(Vr, Fr)
        self.assertAlmostEqual(A1.sum() / A0.sum(), 1.0, delta=0.1)

    def test_flat_shell_keeps_one_face(self):
        m, fx = self.m, self.fx
        V, F = self._grid_quad(12, 12, 4.0)
        Vs, Fs = fx.shell_from_sheet(V, F, thickness=3.0)
        xyz, valid, rec, _ = m.convert_mesh(Vs, Fs, step=8.0, **QUIET)
        self.assertNotEqual(rec["side"]["side"], "keep")
        self.assertAlmostEqual(rec["side"]["kept_share_area"], 0.5, delta=0.05)
        self.assertEqual(rec["raster"]["contested"], 0)

    def test_closed_shell_with_side_keep_is_refused(self):
        m, fx = self.m, self.fx
        V, F = self._grid_quad(12, 12, 4.0)
        Vs, Fs = fx.shell_from_sheet(V, F, thickness=3.0)
        with self.assertRaises(m.MeshError):
            m.convert_mesh(Vs, Fs, side="keep", **QUIET)

    def _pick(self, results):
        """the start parameterize keeps when each start's refinement ends as RESULTS says: (flipped, energy)"""
        from unittest import mock
        m = self.m
        V, F = self._grid_quad(41, 41, 4.0)           # 3,200 faces: TINY_FLIPS allows 3 flipped
        runs = iter(results)

        def fake(ops, UV, iters=0, tol=0, log=None):
            flipped, energy = next(runs)
            return UV, {"flipped_end": flipped, "energy_end": energy}
        with mock.patch.object(m, "arap", fake):
            _, rec = m.parameterize(V, F, len(F), None, log=lambda *_: None)
        ran = [r["start"] for r in rec["arap_runs"]]
        return ran, rec["start"]

    def test_a_few_flips_beat_a_badly_stretched_map(self):
        # winding w1 of PHercMANBp: 79 flipped faces at energy 0.013 lost to none flipped at 3.3
        ran, kept = self._pick([(3, 0.013), (0, 3.3)])
        self.assertEqual(kept, ran[0])
        ran, kept = self._pick([(4, 0.013), (0, 3.3)])          # over TINY_FLIPS: the flip-free map
        self.assertEqual(kept, ran[1])

    def test_a_stretched_flip_free_map_does_not_end_the_search(self):
        ran, kept = self._pick([(0, 1.26), (2, 0.0096)])        # its winding w4
        self.assertEqual((len(ran), kept), (2, ran[1]))
        ran, _ = self._pick([(0, 0.004), (0, 0.001)])
        self.assertEqual(len(ran), 1)

    def test_a_map_that_covers_itself_loses(self):
        """A strip with a strongly ruffled edge, unwrapped for real: LSCM ends with 7 flipped faces and little stretch,
        but it lies over itself and its grid keeps an eighth of the sheet. The correct step share alone would pick it."""
        m = self.m
        s, v = np.meshgrid(np.arange(161) * 8.0, np.arange(33) * 8.0)
        V, F = self._grid_quad(161, 33, 8.0)
        V[:, 1] = (500 + 150 * (v / v.max()) ** 2 * np.sin(2 * np.pi * 16 * s / s.max())).ravel()
        _, _, rec, _ = m.convert_mesh(V, F, step=8.0, side="keep", **QUIET)
        runs = {r["start"]: r for r in rec["param"]["arap_runs"]}
        self.assertLessEqual(runs["lscm"]["flipped_end"], m.TINY_FLIPS * len(F))
        self.assertGreater(runs["lscm"]["overlap"], 0.5)
        self.assertLess(runs["lscm"]["energy_end"], runs["tutte"]["energy_end"])
        self.assertEqual(rec["param"]["start"], "tutte")
        self.assertGreater(rec["grid"]["mesh_covered_share"], 0.85)

    def test_check_numbers_at_its_edges(self):
        m = self.m
        m.check_numbers(1e-3, 0, 0)
        for step in (0, -1, float("inf"), float("nan")):
            self.assertRaisesRegex(m.MeshError, "--step must be", m.check_numbers, step)
        self.assertRaisesRegex(m.MeshError, "--iters must be", m.check_numbers, 20, -1)
        for tol in (-0.5, float("nan")):
            self.assertRaisesRegex(m.MeshError, "--contested-tol must be", m.check_numbers, 20, 1, tol)

    def test_max_step_stops_before_a_flip(self):
        m = self.m
        V = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float)
        F = np.array([[0, 1, 2]])
        ops = m.Ops(V, F)
        UV = V[:, :2].copy()
        D = np.zeros_like(UV)
        D[2] = [0, -2.0]                  # moving the apex down by 2 flips it at t = 0.5
        self.assertAlmostEqual(m.max_step(ops, UV, D), 0.5, places=9)

    def test_cli_convert_writes_tifxyz(self):
        m = self.m
        V, F = self._grid_quad(21, 11, 4.0)
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "sheet.obj")
            m.write_obj(src, V, F)
            out = os.path.join(td, "out.tifxyz")
            with redirect_stdout(io.StringIO()):
                rc = m.main(["convert", src, out, "--step", "20", "--json", "--obj-out", os.path.join(td, "uv.obj")])
            self.assertEqual(rc, 0)
            meta = json.loads(Path(out, "meta.json").read_text())
            self.assertEqual(meta["format"], "tifxyz")
            self.assertAlmostEqual(meta["scale"][0], 0.05)
            for c in "xyz":
                self.assertTrue(Path(out, c + ".tif").is_file())
            _, _, UV = m.read_obj(os.path.join(td, "uv.obj"))
            self.assertIsNotNone(UV)
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(m.main(["convert", src, out, "--json"]), 2)     # not empty, no --force

    def test_all_pieces_reports_a_piece_it_could_not_convert(self):
        m, fx = self.m, self.fx
        V, F = self._grid_quad(12, 12, 4.0)
        Vs, Fs = fx.shell_from_sheet(V, F, thickness=3.0)        # a closed piece: --side keep refuses it
        V2, F2 = np.concatenate([Vs, V + [0.0, 500.0, 0.0]]), np.concatenate([Fs, F + len(Vs)])
        with tempfile.TemporaryDirectory() as td:
            src, out = os.path.join(td, "two.obj"), os.path.join(td, "p")
            m.write_obj(src, V2, F2)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = m.main(["convert", src, out, "--all-pieces", "--side", "keep", "--json"])
            self.assertEqual(rc, 1)
            pieces = json.loads(buf.getvalue())["pieces"]
            self.assertEqual(sorted("error" in p for p in pieces), [False, True])
            good = [p["out"] for p in pieces if "error" not in p][0]
            self.assertTrue(Path(good, "meta.json").is_file())

    def refused(self, argv, *words):
        """The command ends with exit 2 and one line that holds WORDS."""
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            rc = self.m.main([str(a) for a in argv] + ["--json"])
        self.assertEqual((rc, err.getvalue().count("\n")), (2, 1), (argv, err.getvalue()))
        self.assertTrue(err.getvalue().startswith("mesh2tifxyz: "))
        for w in words:
            self.assertIn(w, err.getvalue())

    def flat_obj(self, folder, name="flat.obj"):
        p = Path(folder) / name
        self.m.write_obj(p, *self._grid_quad(12, 12, 4.0))
        return p

    def test_bad_input_is_one_line_and_exit_2(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            texts = {"text": ("v a b c\nf 1 2 3\n", "line 1"), "short": ("v 1 2\nf 1 1 1\n", "line 1"),
                     "word": ("v 1 2 3\nv 2 2 3\nv 1 3 3\nf a b c\n", "line 4"), "empty": ("", "no vertices"),
                     "two": ("v 1 2 3\nv 2 2 3\nf 1 2\n", "line 3"),
                     "zero": ("v 1 1 1\nv 1 1 1\nv 1 1 1\nf 1 2 3\n", "no usable face"),
                     "line": ("v 0 0 0\nv 1 0 0\nv 2 0 0\nf 1 2 3\n", "no usable face"),
                     "nan": ("v nan 0 0\nv 1 0 0\nv 0 0 1\nf 1 2 3\n", "no usable face"),
                     "tiny": ("v 0 0 0\nv 1 0 0\nv 0 0 1\nf 1 2 3\n", "no complete cell at step 20"),
                     "sliver": ("v 0 0 0\nv 50 0 1\nv 25 0 0\nf 1 2 3\n", "no complete cell")}
            for name, (text, word) in texts.items():
                (td / name).write_text(text)
                self.refused(["convert", td / name, td / "out"], word)
            for cmd in (["convert", td / "gone.obj", td / "out"], ["info", td / "gone.obj"], ["bench", td / "gone.obj"]):
                self.refused(cmd, "cannot read", "gone.obj")
            flat = self.flat_obj(td)
            for v in ("0", "-5", "nan", "inf"):
                self.refused(["convert", flat, td / "out", "--step", v], "--step must be")
                self.refused(["bench", flat, "--step", v], "--step must be")
            self.refused(["convert", flat, td / "out", "--step", "1e9"], "no complete cell")
            self.refused(["convert", flat, td / "out", "--contested-tol", "nan"], "--contested-tol")
            self.refused(["convert", flat, td / "out", "--center", "nan", "0"], "--center")
            for name, text, word in (("c0", "{", "is not JSON"), ("c1", "{}", "holds no list"), ("c2", "[]", "holds no list"),
                                     ("c3", "[[1, 2]]", "holds no list"), ("c4", "[[1, 2, NaN]]", "holds no list")):
                (td / name).write_text(text)
                self.refused(["convert", flat, td / "out", "--centerline", td / name], word)
            self.refused(["convert", flat, td / "out", "--centerline", td / "nowhere"], "cannot read")
            self.assertFalse((td / "out").exists())

    def test_a_vertex_that_is_not_finite_is_left_out(self):
        V, F = self._grid_quad(12, 12, 4.0)
        V[40] = np.nan
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            _, valid, rec, _ = self.m.convert_mesh(V, F, step=8.0, **QUIET)
        self.assertGreater(int(valid.sum()), 10)

    def test_no_file_is_overwritten_unasked_and_an_input_never(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            flat = self.flat_obj(td)
            (td / "line.json").write_text("[[0, 0, 0]]")
            (td / "notes").write_text("mine")
            (td / "link.obj").symlink_to(flat)
            (td / "full").mkdir()
            (td / "full" / "a").write_text("mine")
            in_out = self.flat_obj(td / "full", "x.tif")                     # a mesh with the name of an output
            before = {p: p.read_bytes() for p in td.rglob("*") if p.is_file()}
            slow = mock.patch.object(self.m, "read_obj", side_effect=AssertionError("the outputs are checked first"))
            conv = ["convert", flat, td / "out"]
            with slow:
                for name in (flat, td / "link.obj", td / "line.json"):
                    for argv in (conv + ["--obj-out", name], ["bench", flat, "--out", name]):
                        self.refused(argv + ["--centerline", td / "line.json", "--force"], "is the input")
                self.refused(conv + ["--obj-out", td / "notes"], "exists (--force to overwrite)")
                self.refused(["bench", flat, "--out", td / "notes"], "exists (--force to overwrite)")
                self.refused(["bench", flat, "--out", td / "gone" / "b.json"], "no such folder")
                self.refused(["bench", flat, "--out", td / "full", "--force"], "exists and is not a file")
                self.refused(conv + ["--obj-out", td / "out" / "x.tif"], "is part of OUT")
                self.refused(conv + ["--obj-out", td / "gone" / "uv.obj"], "no such folder")
                self.refused(conv + ["--obj-out", td / "out"], "is part of OUT")
                self.refused(["convert", flat, td / "notes", "--force"], "is not a folder")
                self.refused(["convert", flat, td / "full"], "is not empty")
                self.refused(["convert", in_out, td / "full", "--force"], "is the input")
            self.assertEqual({p: p.read_bytes() for p in td.rglob("*") if p.is_file()}, before)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(self.m.main([str(a) for a in conv + ["--obj-out", td / "notes", "--force", "--json"]]), 0)
                self.assertEqual(self.m.main(["bench", str(flat), "--out", str(td / "notes"), "--force", "--json"]), 0)
                self.assertEqual(self.m.main([str(a) for a in ["convert", flat, td / "o2", "--obj-out",
                                                               td / "o2" / "uv.obj", "--json"]]), 0)
            self.assertIn("meshes", json.loads((td / "notes").read_text()))
            self.assertIsNotNone(self.m.read_obj(td / "o2" / "uv.obj")[2])


if __name__ == "__main__":
    unittest.main()
