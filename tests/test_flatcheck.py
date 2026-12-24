"""kit.flatcheck: per-triangle flattening distortion, fold-overs and the distortion map.

Synthetic fixtures only: a developable cylinder with its exact development, planes with a known shear, scale or
reflection, and small grids for the maps. No scroll data."""

import contextlib
import io
import json
import math
import struct
import tempfile
import time
import tracemalloc
import unittest
import zlib
from pathlib import Path
from unittest import mock

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)                       # sibling test helpers import by module name
sys.path.insert(0, os.path.dirname(_HERE))      # this folder's kit comes first

try:
    import numpy as np
except ImportError:  # the core kit is standard library only
    np = None

if np is not None:
    from kit import flatcheck as fc
    from kit import vc3d_io
    from kit.flatcheck import canvas_shape


def grid_to_obj(xyz, valid, step):
    """Test helper: the mesh vc_tifxyz2obj writes for a grid: quads of four valid vertices, triangles
    (c10, c00, c01) and (c10, c01, c11), vertices numbered in first-use order (quads in raster order, corners c00, c01, c10, c11).
    Returns (V (x, y, z), F, UV) with UV = (col * step, row * step)."""
    H, W = valid.shape
    if H < 2 or W < 2:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64), np.zeros((0, 2))
    Q = valid[:-1, :-1] & valid[:-1, 1:] & valid[1:, :-1] & valid[1:, 1:]
    big = np.iinfo(np.int64).max
    key = np.full((H, W), big, np.int64)
    q = np.arange((H - 1) * (W - 1), dtype=np.int64).reshape(H - 1, W - 1) * 4
    corners = ((slice(None, -1), slice(None, -1)), (slice(None, -1), slice(1, None)),
               (slice(1, None), slice(None, -1)), (slice(1, None), slice(1, None)))
    for rank, (rs, cs) in enumerate(corners):
        sub = key[rs, cs]
        np.minimum(sub, np.where(Q, q + rank, big), out=sub)
    on = np.flatnonzero(key.ravel() != big)
    order = on[np.argsort(key.ravel()[on], kind="stable")]
    cid = np.full(H * W, -1, np.int64)
    cid[order] = np.arange(order.size)
    cid = cid.reshape(H, W)
    c00, c01, c10, c11 = (cid[rs, cs][Q] for rs, cs in corners)
    F = np.stack([np.stack([c10, c00, c01], 1), np.stack([c10, c01, c11], 1)], 1).reshape(-1, 3)
    rows, cols = np.divmod(order, W)
    V = xyz.reshape(-1, 3)[order].astype(float)
    UV = np.stack([cols * float(step), rows * float(step)], 1)
    return V, F, UV


def write_tifxyz(folder, P, scale, invalid=None):
    """x/y/z.tif (float32, -1 where `invalid`) and meta.json of grid points P (H, W, 3)."""
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    P = np.array(P, np.float64)
    if invalid is not None:
        P[invalid] = -1.0
    for k, a in enumerate("xyz"):
        vc3d_io.write_tiff(d / f"{a}.tif", vc3d_io.raster_from_numpy(P[..., k]))
    (d / "meta.json").write_text(json.dumps({"format": "tifxyz", "scale": [scale, scale], "type": "seg"}))
    return d


def grid_faces(H, W):
    """vc_tifxyz2obj's split of a full H x W grid, vertex index r * W + c: (c10, c00, c01) and (c10, c01, c11)."""
    F = []
    for r in range(H - 1):
        for c in range(W - 1):
            c00, c01, c10, c11 = r * W + c, r * W + c + 1, (r + 1) * W + c, (r + 1) * W + c + 1
            F += [(c10, c00, c01), (c10, c01, c11)]
    return F


def write_obj(path, V, F, UV=None, corner_uv=None):
    """OBJ with vertex positions V, faces F (zero based) and either per-vertex UV (f a/a b/b c/c) or per-corner
    UV corner_uv (T, 3, 2), written as three vt lines per face."""
    lines = [f"v {x:.12g} {y:.12g} {z:.12g}" for x, y, z in np.asarray(V, float).tolist()]
    if corner_uv is not None:
        for t, (a, b, c) in enumerate(F):
            for u, v in corner_uv[t]:
                lines.append(f"vt {u:.12g} {v:.12g}")
        for t, (a, b, c) in enumerate(F):
            lines.append(f"f {a + 1}/{3 * t + 1} {b + 1}/{3 * t + 2} {c + 1}/{3 * t + 3}")
    else:
        lines += [f"vt {u:.12g} {v:.12g}" for u, v in np.asarray(UV, float).tolist()]
        lines += [f"f {a + 1}/{a + 1} {b + 1}/{b + 1} {c + 1}/{c + 1}" for a, b, c in F]
    Path(path).write_text("\n".join(lines) + "\n")
    return Path(path)


def plane(H, W, step=1.0):
    r, c = np.mgrid[0:H, 0:W].astype(float)
    return np.stack([c * step, r * step, np.zeros_like(r)], -1)


def cylinder(H, W, radius=200.0, step=20.0, a_over_b=1.0):
    """A cylinder of the given radius (an ellipse with semi-axes radius * a_over_b and radius if a_over_b != 1),
    nodes `step` voxels apart by angle * radius along its circumference and along z."""
    r, c = np.mgrid[0:H, 0:W].astype(float)
    th = c * step / radius
    return np.stack([600 + radius * a_over_b * np.cos(th), 600 + radius * np.sin(th), 100 + r * step], -1)


@unittest.skipIf(np is None, "numpy is needed")
class CylinderTest(unittest.TestCase):
    def test_isometric_cylinder_grid_scores_near_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = write_tifxyz(Path(tmp) / "cyl.tifxyz", cylinder(30, 40), 0.05)
            rec = fc.flatcheck(d)
        self.assertEqual(rec["triangles"], 2 * 29 * 39)
        self.assertEqual(rec["measured"], rec["triangles"])
        self.assertEqual(rec["flipped"], 0)
        # nodes 0.1 rad apart: a chord is 1 - 0.1^2 / 24 of its arc, so all three are about 4e-4
        self.assertLess(rec["area"]["abs_p99"], 1e-3)
        self.assertLess(rec["conformal"]["p99"], 1e-3)
        self.assertLess(rec["stretch"]["p99"], 1e-3)
        self.assertAlmostEqual(rec["global_scale"], 1.0, delta=1e-3)
        self.assertLess(rec["sander"]["l2"] - 1, 1e-6)
        self.assertGreaterEqual(rec["sander"]["l2"], 1 - 1e-9)

    def test_isometric_cylinder_obj_scores_near_zero_in_any_uv_units(self):
        P = cylinder(30, 40).reshape(-1, 3)
        r, c = np.mgrid[0:30, 0:40].astype(float)
        UV = np.stack([c.ravel() * 20.0, r.ravel() * 20.0], 1) * 0.001       # the development, in other units
        with tempfile.TemporaryDirectory() as tmp:
            rec = fc.flatcheck(write_obj(Path(tmp) / "cyl.obj", P, grid_faces(30, 40), UV))
        self.assertLess(rec["area"]["abs_p99"], 1e-3)
        self.assertLess(rec["conformal"]["p99"], 1e-3)
        self.assertAlmostEqual(rec["global_scale"], 0.001, delta=1e-6)
        self.assertEqual(rec["flipped"], 0)

    def test_the_check_can_fail_an_elliptic_cylinder_by_angle_is_not_isometric(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = write_tifxyz(Path(tmp) / "ell.tifxyz", cylinder(30, 40, a_over_b=1.5), 0.05)
            rec = fc.flatcheck(d)
        self.assertGreater(rec["conformal"]["p95"], 0.05)
        self.assertGreater(rec["area"]["abs_p95"], 0.05)


@unittest.skipIf(np is None, "numpy is needed")
class AnalyticTest(unittest.TestCase):
    def run_obj(self, V, F, UV):
        with tempfile.TemporaryDirectory() as tmp:
            return fc.flatcheck(write_obj(Path(tmp) / "m.obj", V, F, UV))

    def test_known_shear_gives_the_analytic_conformal_error(self):
        V = plane(6, 7).reshape(-1, 3)
        for k in (0.1, 0.5, 1.0):
            UV = np.stack([V[:, 0] + k * V[:, 1], V[:, 1]], 1)
            rec = self.run_obj(V, grid_faces(6, 7), UV)
            want = 2 * math.asinh(k / 2)       # log(s1 / s2) of [[1, k], [0, 1]]
            for q in ("median", "p95", "p99", "max"):
                self.assertAlmostEqual(rec["conformal"][q], want, places=6)
            self.assertAlmostEqual(rec["area"]["abs_p99"], 0.0, places=9)
            self.assertAlmostEqual(rec["global_scale"], 1.0, places=9)
            self.assertAlmostEqual(rec["stretch"]["median"], math.asinh(k / 2), places=6)
            self.assertAlmostEqual(rec["sander"]["l2"], math.sqrt(1 + k * k / 2), places=6)
            self.assertAlmostEqual(rec["symmetric_dirichlet_mean"], 4 + 2 * k * k, places=5)

    def test_sheared_trace_on_a_grid_gives_the_same_value(self):
        k = 0.5
        P = plane(6, 7, step=4.0)
        P[..., 0] += k * P[..., 1]           # the trace is sheared in 3D, the grid is not: J is the inverse shear
        with tempfile.TemporaryDirectory() as tmp:
            rec = fc.flatcheck(write_tifxyz(Path(tmp) / "s.tifxyz", P, 0.25))
        self.assertAlmostEqual(rec["conformal"]["median"], 2 * math.asinh(k / 2), places=6)
        self.assertAlmostEqual(rec["area"]["abs_p99"], 0.0, places=6)

    def test_anisotropic_scale(self):
        V = plane(5, 5).reshape(-1, 3)
        rec = self.run_obj(V, grid_faces(5, 5), np.stack([2 * V[:, 0], V[:, 1]], 1))
        self.assertAlmostEqual(rec["conformal"]["median"], math.log(2), places=6)
        self.assertAlmostEqual(rec["area"]["abs_p99"], 0.0, places=9)
        self.assertAlmostEqual(rec["global_scale"], math.sqrt(2), places=6)
        self.assertAlmostEqual(rec["stretch"]["median"], math.log(2) / 2, places=6)

    def test_area_change_against_the_global_scale(self):
        # two separate unit right triangles, one flattened at scale 1 and one at scale 2: g^2 = (0.5 + 2) / 1
        V = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (5, 0, 0), (6, 0, 0), (5, 1, 0)]
        UV = [(0, 0), (1, 0), (0, 1), (10, 0), (12, 0), (10, 2)]
        rec = self.run_obj(V, [(0, 1, 2), (3, 4, 5)], UV)
        self.assertAlmostEqual(rec["area"]["p1"], math.log(0.4), places=6)
        self.assertAlmostEqual(rec["area"]["p99"], math.log(1.6), places=6)
        self.assertAlmostEqual(rec["conformal"]["max"], 0.0, places=9)
        self.assertAlmostEqual(rec["global_scale"], math.sqrt(2.5), places=6)
        self.assertEqual(rec["share_over"]["area_25pct"], 1.0)

    def test_quantiles_are_weighted_by_3d_area(self):
        # a big triangle with no distortion and a small sheared one: the median follows the big one
        V = [(0, 0, 0), (10, 0, 0), (0, 10, 0), (20, 0, 0), (21, 0, 0), (20, 1, 0)]
        UV = [(0, 0), (10, 0), (0, 10), (20, 0), (21, 0), (20.5, 1)]
        rec = self.run_obj(V, [(0, 1, 2), (3, 4, 5)], UV)
        self.assertAlmostEqual(rec["conformal"]["median"], 0.0, places=9)
        self.assertAlmostEqual(rec["conformal"]["max"], 2 * math.asinh(0.25), places=6)


@unittest.skipIf(np is None, "numpy is needed")
class FoldTest(unittest.TestCase):
    def corner_uv(self, H=5, W=6):
        V = plane(H, W).reshape(-1, 3)
        F = grid_faces(H, W)
        return V, F, np.array([[V[i, :2] for i in f] for f in F])

    def score(self, V, F, cuv):
        with tempfile.TemporaryDirectory() as tmp:
            return fc.flatcheck(write_obj(Path(tmp) / "m.obj", V, F, corner_uv=cuv))

    def test_a_flipped_triangle_is_counted(self):
        V, F, cuv = self.corner_uv()
        self.assertEqual(self.score(V, F, cuv)["flipped"], 0)
        cuv[7] = cuv[7][[0, 2, 1]]                       # swap two corners' UVs: that triangle's image is mirrored
        rec = self.score(V, F, cuv)
        self.assertEqual(rec["flipped"], 1)
        self.assertEqual(rec["measured"], len(F))
        self.assertAlmostEqual(rec["flipped_area_share"], 1 / len(F), places=6)
        self.assertEqual(rec["uv_orientation"], "as stored")
        cuv[11] = cuv[11][[1, 0, 2]]
        self.assertEqual(self.score(V, F, cuv)["flipped"], 2)

    def test_a_mirrored_flattening_folds_nothing(self):
        V, F, cuv = self.corner_uv()
        plain = self.score(V, F, cuv)
        cuv[..., 0] *= -1
        rec = self.score(V, F, cuv)
        self.assertEqual(rec["flipped"], 0)
        self.assertEqual(rec["uv_orientation"], "mirrored")
        for key in ("area", "conformal", "stretch"):
            self.assertEqual(rec[key], plain[key])
        cuv[3] = cuv[3][[0, 2, 1]]
        self.assertEqual(self.score(V, F, cuv)["flipped"], 1)

    def test_a_collapsed_triangle_is_degenerate_not_flipped(self):
        V, F, cuv = self.corner_uv()
        cuv[4] = cuv[4][[0, 0, 0]]
        rec = self.score(V, F, cuv)
        self.assertEqual(rec["degenerate_uv"], 1)
        self.assertEqual(rec["flipped"], 0)
        self.assertEqual(rec["measured"], len(F) - 1)


@unittest.skipIf(np is None, "numpy is needed")
class InputTest(unittest.TestCase):
    def test_invalid_nodes_drop_their_quads(self):
        with tempfile.TemporaryDirectory() as tmp:
            inv = np.zeros((6, 7), bool)
            inv[2, 3] = True
            rec = fc.flatcheck(write_tifxyz(Path(tmp) / "h.tifxyz", plane(6, 7, 4.0), 0.25, invalid=inv))
        self.assertEqual(rec["triangles"], 2 * (5 * 6 - 4))
        self.assertEqual(rec["valid_nodes"], 41)

    def test_grid_and_its_vc_tifxyz2obj_obj_agree(self):
        # the OBJ that vc_tifxyz2obj writes for a grid (grid_to_obj above) measures as the grid does
        P = cylinder(12, 15, radius=90.0)
        P[4, 5, 2] += 7.0                                # one bump, so the numbers are not all zero
        inv = np.zeros((12, 15), bool)
        inv[0, :3] = True
        with tempfile.TemporaryDirectory() as tmp:
            grid = fc.flatcheck(write_tifxyz(Path(tmp) / "g.tifxyz", P, 0.05, invalid=inv))
            V, F, UV = grid_to_obj(P, ~inv, 20.0)
            obj = fc.flatcheck(write_obj(Path(tmp) / "g.obj", V, F.tolist(), UV))
        self.assertEqual(grid["triangles"], obj["triangles"])
        for key in ("area", "conformal", "stretch", "sander", "share_over"):
            for q, v in grid[key].items():
                self.assertAlmostEqual(v, obj[key][q], places=5, msg=f"{key} {q}")

    def test_grids_are_read_without_tifffile_codecs(self):
        # a tifffile without imagecodecs raises on LZW grids, which must not stop flatcheck, since kit's own reader
        # is tried first
        import types

        def imread(*a, **k):
            raise ValueError("<COMPRESSION.LZW: 5> requires the 'imagecodecs' package")

        with tempfile.TemporaryDirectory() as tmp:
            d = write_tifxyz(Path(tmp) / "c.tifxyz", cylinder(8, 9), 0.05)
            with mock.patch.dict(sys.modules, {"tifffile": types.SimpleNamespace(imread=imread)}):
                rec = fc.flatcheck(d)
        self.assertEqual(rec["triangles"], 2 * 7 * 8)

    def test_every_samples_the_grid(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = fc.flatcheck(write_tifxyz(Path(tmp) / "c.tifxyz", cylinder(21, 31), 0.05), every=2)
        self.assertEqual(rec["triangles"], 2 * 10 * 15)
        self.assertAlmostEqual(rec["global_scale"], 1.0, delta=3e-3)

    def test_obj_without_uv_and_bad_input_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "nouv.obj"
            p.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
            with self.assertRaisesRegex(fc.FlatError, "no texture index"):
                fc.flatcheck(p)
            q = Path(tmp) / "x.ply"
            q.write_text("")
            with self.assertRaisesRegex(fc.FlatError, "not a tifxyz"):
                fc.flatcheck(q)
            d = write_tifxyz(Path(tmp) / "n.tifxyz", plane(3, 3), 1.0)
            (d / "meta.json").write_text("{}")
            with self.assertRaisesRegex(fc.FlatError, "scale"):
                fc.flatcheck(d)

    def test_polygons_are_split_into_fans_and_negative_indices_resolve(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "quad.obj"
            p.write_text("v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nvt 0 0\nvt 2 0\nvt 2 1\nvt 0 1\n"
                         "f -4/-4 -3/-3 -2/-2 -1/-1\n")
            rec = fc.flatcheck(p)
        self.assertEqual((rec["faces"], rec["triangles"]), (1, 2))
        self.assertAlmostEqual(rec["conformal"]["median"], math.log(2), places=6)


@unittest.skipIf(np is None, "numpy is needed")
class MapTest(unittest.TestCase):
    def test_tifxyz_map_is_the_render_canvas_and_shows_the_stretched_part(self):
        H, W, step = 8, 10, 4.0
        P = plane(H, W, step)
        P[:, 5:, 0] += (np.arange(W - 5) + 1) * step * 0.5      # columns 5 to 9 are 1.5 times as far apart in 3D
        with tempfile.TemporaryDirectory() as tmp:
            d = write_tifxyz(Path(tmp) / "m.tifxyz", P, 1 / step)
            out = Path(tmp) / "m.tif"
            png = Path(tmp) / "m.png"
            rec = fc.flatcheck(d, map_path=out, png_path=png)
            r = vc3d_io.read_tiff(out)
            img = np.asarray(r.floats(), np.float32).reshape(r.h, r.w)
            self.assertTrue(png.read_bytes().startswith(b"\x89PNG"))
            half = fc.flatcheck(d, map_path=out, render_scale=0.5)
        geo = {"shape": [H, W], "scale": [1 / step, 1 / step]}
        self.assertEqual(list(img.shape), list(canvas_shape(geo)))
        self.assertEqual(rec["map"]["shape"], list(canvas_shape(geo)))
        self.assertEqual(half["map"]["shape"], list(canvas_shape(geo, 0.5)))
        # the 3D-stretched part is squeezed in the grid's plane (area below 0), the rest above 0
        left, right = img[:, : 4 * int(step)], img[:, 6 * int(step):]
        self.assertTrue(np.all(left[np.isfinite(left)] > 0.1))
        self.assertTrue(np.all(right[np.isfinite(right)] < -0.1))
        # the canvas reaches half a grid step past the first and last nodes, where no triangle is
        self.assertGreaterEqual(rec["map"]["finite_pixels"], (H - 1) * (W - 1) * step * step)

    def test_obj_map_rasterises_each_triangle_and_counts_overlaps(self):
        V = [(0, 0, 0), (40, 0, 0), (0, 40, 0), (40, 40, 0)]
        F = [(0, 1, 2), (1, 3, 2)]
        UV = [(0, 0), (40, 0), (0, 40), (40, 40)]
        with tempfile.TemporaryDirectory() as tmp:
            p = write_obj(Path(tmp) / "sq.obj", V, F, UV)
            mesh = fc.load(p)
            owner, overlap, mrec = fc.uv_owner(mesh, 1.0)
        self.assertEqual(mrec["shape"], [40, 40])
        self.assertEqual(int(overlap.sum()), 0)
        self.assertTrue((owner >= 0).all())
        counts = np.bincount(owner.ravel(), minlength=2)
        self.assertLess(abs(counts[0] - counts[1]), 60)
        # a second copy of the first triangle, shifted a little, overlaps it
        cuv = np.array([[UV[i] for i in f] for f in F] + [[(2, 2), (42, 2), (2, 42)]], float)
        with tempfile.TemporaryDirectory() as tmp:
            p = write_obj(Path(tmp) / "fold.obj", V, F + [(0, 1, 2)], corner_uv=cuv)
            mesh = fc.load(p)
            owner, overlap, mrec = fc.uv_owner(mesh, 1.0)
        self.assertGreater(mrec["overlap_pixels"], 500)

    def test_colour_scale_is_fixed(self):
        img = np.array([[-1.0, 0.0, 1.0, np.nan]])
        rgb = fc.colour(img, "area", limit=1.0)
        self.assertEqual(rgb[0].tolist(), [[0, 0, 255], [255, 255, 255], [255, 0, 0], [200, 200, 200]])
        self.assertEqual(fc.colour(img, "conformal", limit=1.0)[0, 0].tolist(), [255, 255, 255])


def tiff(w, h, comp, block, tags=()):
    """A made-up one-strip 32-bit float TIFF; `tags` replaces (tag, type, count, value) entries."""
    ent = {t: (t, 4, 1, v) for t, v in ((256, w), (257, h), (258, 32), (259, comp), (273, 8), (277, 1), (278, h),
                                        (279, len(block)), (339, 3))}
    ent.update({t[0]: t for t in tags})
    ifd = struct.pack("<H", len(ent)) + b"".join(struct.pack("<HHII", *ent[k]) for k in sorted(ent)) + bytes(4)
    return b"II*\0" + struct.pack("<I", 8 + len(block)) + block + ifd


@unittest.skipIf(np is None, "numpy is needed")
class TiffLimitTest(unittest.TestCase):
    """A small file may not use up memory or time, and no other reader is tried on it."""

    def read(self, blob):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.tif"
            p.write_bytes(blob)
            return vc3d_io.read_tiff(p)

    def packed(self, size):
        """(compression, block) of `size` zero bytes: deflate, PackBits and LZW."""
        run = b"\x81\0" * (size // 128) + (bytes([size % 128 - 1]) + bytes(size % 128) if size % 128 else b"")
        codes, n = [256], 0                              # LZW, 9-bit codes: a clear every 200 keeps the width at 9
        while n < size:
            if len(codes) % 200 == 0:
                codes.append(256)
            codes.append(0)
            n += 1
        bits = "".join(f"{c:09b}" for c in [*codes, 257])
        bits += "0" * (-len(bits) % 8)
        return (8, zlib.compress(bytes(size))), (32773, run), (5, int(bits, 2).to_bytes(len(bits) // 8, "big"))

    def test_a_strip_unpacks_to_its_own_size_and_no_more(self):
        for comp, block in self.packed(24):
            self.assertEqual(list(self.read(tiff(3, 2, comp, block)).floats()), [0.0] * 6, comp)
        for size in (25, 20_000):
            for comp, block in self.packed(size):
                with self.assertRaisesRegex(vc3d_io.DamagedError, "more than its 24 bytes", msg=str(comp)):
                    self.read(tiff(3, 2, comp, block))
        blob = tiff(3, 2, 8, zlib.compress(bytes(50_000_000)))
        tracemalloc.start()
        try:
            with self.assertRaises(vc3d_io.DamagedError):
                self.read(blob)
            self.assertLess(tracemalloc.get_traced_memory()[1], 2_000_000)
        finally:
            tracemalloc.stop()

    def test_absurd_counts_and_sizes_are_refused_quickly(self):
        start = time.monotonic()
        for tag in ((273, 4, 4_000_000_000, 8), (279, 3, 4_000_000_000, 8), (700, 1, 4_000_000_000, 8)):
            with self.assertRaisesRegex(vc3d_io.DamagedError, "more than the file holds"):
                self.read(tiff(3, 2, 1, bytes(24), [tag]))
        for w, h in ((4_000_000_000, 4_000_000_000), (0, 2)):
            with self.assertRaisesRegex(vc3d_io.DamagedError, "not read"):
                self.read(tiff(w, h, 1, bytes(24)))
        with self.assertRaisesRegex(vc3d_io.DamagedError, "at most"):         # a codec this reader lacks: still refused
            self.read(tiff(30_000, 20_000, 50_000, bytes(24)))
        with self.assertRaisesRegex(vc3d_io.DamagedError, "strips or tiles"):
            self.read(tiff(3, 2, 1, bytes(24), [(278, 4, 1, 1)]))             # two strips needed, one given
        self.assertLess(time.monotonic() - start, 5)

    def test_flatcheck_does_not_hand_a_damaged_file_to_another_reader(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = write_tifxyz(Path(tmp) / "c.tifxyz", cylinder(5, 6), 0.05)
            (d / "x.tif").write_bytes(tiff(6, 5, 8, zlib.compress(bytes(1_000_000))))
            other = mock.MagicMock()
            with mock.patch.dict(sys.modules, {"tifffile": other}), self.assertRaises(vc3d_io.DamagedError):
                fc.flatcheck(d)
            other.imread.assert_not_called()


@unittest.skipIf(np is None, "numpy is needed")
class CliTest(unittest.TestCase):
    def test_kit_flatcheck_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = write_tifxyz(Path(tmp) / "c.tifxyz", cylinder(10, 12, a_over_b=1.2), 0.05)
            outs = []
            for n in range(2):
                out = Path(tmp) / f"r{n}.json"
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(fc.main([str(d), "--json", str(out), "--metric", "conformal"]), 0)
                outs.append(out.read_text())
            self.assertEqual(outs[0], outs[1])
            rec = json.loads(outs[0])
            self.assertEqual(rec["kind"], "tifxyz")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(fc.main([str(Path(tmp) / "missing.obj")]), 2)

    def refuse(self, *args):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(fc.main([str(a) for a in args]), 2, args)
        self.assertTrue(err.getvalue().startswith("flatcheck: "))

    def test_bad_input_and_bad_options_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for n, data in enumerate((b"", b"v 1 2 x\n", b"v 0 0 0\nvt 0 0\nf a/1 1/1 1/1\n", b"v \xff\n",
                                      b"v 0 0 0\nvt 0 0\nf 1/1 1/1 9/1\n", b"v 0 0 0\nvt 0 0\nf 1/1 1/1 1/1\n")):
                p = tmp / f"b{n}.obj"
                p.write_bytes(data)
                self.refuse(p)
            d = write_tifxyz(tmp / "c.tifxyz", cylinder(5, 6), 0.05)
            png = tmp / "o.png"
            self.refuse(d, "--png", png, "--limit", "0")
            self.refuse(d, "--png", png, "--render-scale", "inf")
            self.refuse(d, "--png", png, "--render-scale", "nan")
            self.refuse(d, "--every", "0")
            self.refuse(d, "--json", tmp / "no" / "r.json")
            whole = (d / "x.tif").read_bytes()
            for keep in (40, len(whole) - 20):          # cut in the header, and in the samples
                (d / "x.tif").write_bytes(whole[:keep])
                self.refuse(d)
            empty = write_tifxyz(tmp / "e.tifxyz", cylinder(5, 6), 0.05, invalid=np.ones((5, 6), bool))
            self.refuse(empty)

    def test_an_output_may_not_be_an_input_or_given_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            d = write_tifxyz(tmp / "c.tifxyz", cylinder(5, 6), 0.05)
            obj = write_obj(tmp / "t.obj", [(0, 0, 0), (9, 0, 0), (0, 9, 0)], [(0, 1, 2)], [(0, 0), (9, 0), (0, 9)])
            (tmp / "link").symlink_to(d / "x.tif")
            os.link(obj, tmp / "hard")
            before = {p: p.read_bytes() for p in [*d.iterdir(), obj]}
            for flag in ("--json", "--map", "--png"):
                for out in (d / "x.tif", d / "z.tif", d / "meta.json", d / ".." / d.name / "y.tif", tmp / "link"):
                    self.refuse(d, flag, out)
                for out in (obj, tmp / "hard"):
                    self.refuse(obj, flag, out)
            new = tmp / "new"
            for a, b in (("--json", "--map"), ("--map", "--png"), ("--json", "--png")):
                self.refuse(d, a, new, b, tmp / "." / "c.tifxyz" / ".." / "new")
            self.assertFalse(new.exists())
            self.assertEqual({p: p.read_bytes() for p in before}, before)
            new.write_text("old")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(fc.main([str(d), "--json", str(new)]), 0)       # any other file is overwritten
            self.assertEqual(json.loads(new.read_text())["kind"], "tifxyz")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs named pipes")
    def test_a_pipe_is_refused_not_waited_on(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.mkfifo(Path(tmp) / "p.obj")
            self.refuse(Path(tmp) / "p.obj")
            d = write_tifxyz(Path(tmp) / "c.tifxyz", cylinder(5, 6), 0.05)
            (d / "meta.json").unlink()
            os.mkfifo(d / "meta.json")
            self.refuse(d)

    def test_a_map_too_big_for_memory_is_refused_before_it_is_made(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = write_tifxyz(Path(tmp) / "c.tifxyz", cylinder(5, 6), 0.05)
            self.refuse(d, "--png", Path(tmp) / "o.png", "--render-scale", "1000")
            p = write_obj(Path(tmp) / "t.obj", [(0, 0, 0), (9000, 0, 0), (0, 9, 0)], [(0, 1, 2)],
                          [(0, 0), (9000, 0), (0, 9)])
            self.refuse(p, "--png", Path(tmp) / "o.png")          # a thin triangle: small map, huge square
            self.assertEqual(fc.flatcheck(p)["triangles"], 1)      # with no map it is measured
            self.assertEqual(fc.validity(p)[0], [])


if __name__ == "__main__":
    unittest.main()
