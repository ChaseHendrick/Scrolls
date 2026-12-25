"""Tests for kit.vc3d_prep on small made-up volumes and surfaces: is a seed on the prediction and on papyrus, the
growth-horizon triage, prediction over empty CT, which frame a mesh sits on a sheet in, and trimming over empty CT.

The volumes come from tests/vc3d_fakes.py: 64 voxels a side, sheets three voxels thick at z = 20, 32 and 44, so
every expected number follows by hand.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import vc3d_fakes as fakes  # noqa: E402

from kit import vc3d_io  # noqa: E402

try:
    import numpy as np
    from kit import vc3d_prep, vc3d_region
except ImportError:  # pragma: no cover
    np = None

SHAPE = [64, 64, 64]


def ct_half(z, y, x):
    """CT with papyrus (180) on a sheet at z 30 to 34 over air (40), and nothing (0) where x >= 24."""
    if x >= 24:
        return 0
    return 180 if 30 <= z <= 34 else 40


@unittest.skipIf(np is None, "needs numpy")
class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.made = 0

    def volume(self, value, shape=SHAPE, **kw):
        self.made += 1
        return vc3d_region.Volume(str(fakes.write_group(self.d / f"v{self.made}.zarr", shape, value, **kw)))

    def surface(self, z=32, name="s.tifxyz"):
        """9 x 9 vertices at x, y = 8 + 4 * index, flat at height z."""
        return fakes.write_tifxyz(self.d / name, fakes.plane(z))


class TestSeedCheck(Base):
    def test_on_off_and_nearest(self):
        pred = self.volume(fakes.sheet)
        on = vc3d_prep.seed_check(pred, [24, 24, 32])
        self.assertTrue(on["ok"] and on["on_prediction"])
        self.assertEqual(on["value"], 200.0)
        off = vc3d_prep.seed_check(pred, [24, 24, 28])
        self.assertFalse(off["ok"] or off["on_prediction"])
        self.assertEqual((off["nearest_on"], off["nearest_distance"]), ([24, 24, 31], 3.0))
        self.assertIsNone(vc3d_prep.seed_check(pred, [24, 24, 8], radius=4)["nearest_on"])
        with self.assertRaisesRegex(vc3d_prep.PrepError, "outside the prediction volume"):
            vc3d_prep.seed_check(pred, [24, 24, 400])

    def test_ct_papyrus_air_outside_and_unclear(self):
        pred, ct = self.volume(fakes.sheet), self.volume(ct_half)
        on = vc3d_prep.seed_check(pred, [12, 24, 32], ct=ct)
        self.assertEqual((on["ct"]["verdict"], on["ok"]), ("papyrus", True))
        outside = vc3d_prep.seed_check(pred, [40, 24, 32], ct=ct)
        self.assertEqual((outside["ct"]["verdict"], outside["on_prediction"], outside["ok"]), ("air", True, False))
        self.assertIn("reads 0", outside["ct"]["why"])
        self.assertEqual(vc3d_prep.ct_check(ct, [12, 24, 26])["verdict"], "air")     # between the sheets
        flat = vc3d_prep.seed_check(pred, [12, 24, 32], ct=self.volume(lambda z, y, x: 100))
        self.assertEqual((flat["ct"]["verdict"], flat["ok"]), ("unclear", True))     # unclear leaves ok alone

    def horizon(self, value, seed=(32, 32, 32)):
        return vc3d_prep.seed_check(self.volume(value), seed, horizon=True)

    def test_horizon_classes_are_a_report_only(self):
        layered = self.horizon(lambda z, y, x: 200 if z % 4 < 2 else 0)["horizon"]
        self.assertEqual((layered["class"], layered["edge"]), ("HEALTHY", False))
        blob = self.horizon(lambda z, y, x: 200 if (z - 32) ** 2 + (y - 32) ** 2 + (x - 32) ** 2 < 81 else 0)
        self.assertEqual((blob["horizon"]["class"], blob["ok"]), ("TRAPPED", True))
        self.assertEqual(self.horizon(lambda z, y, x: 200 if z == 32 else 0)["horizon"]["class"], "SPARSE_REGION")
        void = self.horizon(lambda z, y, x: 0)
        self.assertEqual((void["horizon"]["class"], void["ok"]), ("SEED_VOID", False))
        # a slab 15 voxels thick: the last shell runs to the cube's corners, which gives 0.38, under the 0.40 cut
        slab = self.horizon(lambda z, y, x: 200 if 25 <= x < 40 else 0)["horizon"]
        self.assertEqual(slab["class"], "TRAPPED")
        self.assertAlmostEqual(slab["outer"], 0.38, delta=0.01)

    def test_horizon_near_a_face_and_off_by_default(self):
        near = self.horizon(lambda z, y, x: 200 if z % 4 < 2 else 0, (32, 32, 10))["horizon"]
        # the shells count only voxels inside the volume, so the class stays HEALTHY
        self.assertEqual((near["class"], near["edge"], near["distance_to_face"]), ("HEALTHY", True, 10))
        self.assertNotIn("horizon", vc3d_prep.seed_check(self.volume(fakes.sheet), [24, 24, 32]))


class TestPhantomScan(Base):
    CHUNK = (16, 16, 16)

    def test_edge_halo_and_beyond(self):
        pred, ct = self.volume(fakes.sheet, chunk=self.CHUNK), self.volume(ct_half, chunk=self.CHUNK)
        res = vc3d_prep.phantom_scan(pred, ct)
        # 9 planes of 64 x 64 at or above 128; x 24 to 63 (40 columns) have no CT
        self.assertEqual((res["prediction_voxels"], res["phantom_voxels"]), (9 * 64 * 64, 9 * 64 * 40))
        self.assertEqual(res["phantom_fraction"], 0.625)
        # x chunk 1 holds the mask edge, chunk 2 touches it, chunk 3 is two chunks from any CT
        self.assertEqual(res["phantom_cells"], {"edge": 8, "halo": 8, "beyond": 8})
        self.assertEqual({tuple(c[2]) for c in res["halo_cells"]}, {(32, 48)})
        self.assertEqual({tuple(c[2]) for c in res["beyond_cells"]}, {(48, 64)})
        self.assertIn("share a frame", res["warning"])
        boxed = vc3d_prep.phantom_scan(pred, ct, box=[[0, 64], [0, 64], [32, 48]])
        self.assertEqual(boxed["phantom_cells"], {"edge": 0, "halo": 8, "beyond": 0})      # reads CT past the box

    def test_cells_are_level_0_chunks_at_any_level(self):
        kw = {"chunk": self.CHUNK, "levels": 2, "binned": "zyx"}
        res = vc3d_prep.phantom_scan(self.volume(fakes.sheet, **kw), self.volume(ct_half, **kw), level=1)
        self.assertEqual((res["cell_zyx"], res["ct_level"]), ([8, 8, 8], 1))
        self.assertEqual(res["phantom_cells"], {"edge": 8, "halo": 8, "beyond": 8})

    def test_a_full_ct_has_none_and_the_refusals(self):
        pred, full = self.volume(fakes.sheet, chunk=self.CHUNK), self.volume(fakes.ramp)
        res = vc3d_prep.phantom_scan(pred, full)
        self.assertEqual((res["phantom_voxels"], res["phantom_cells"]), (0, {"edge": 0, "halo": 0, "beyond": 0}))
        self.assertNotIn("warning", res)
        for bad, message in (({"ct": self.volume(fakes.ramp, shape=[32, 64, 64])}, "one voxel grid"),
                             ({"max_chunks": 8}, "over max_chunks 8"),
                             ({"box": [[70, 80], [0, 64], [0, 64]]}, "holds no voxels")):
            with self.subTest(message=message), self.assertRaisesRegex(vc3d_prep.PrepError, message):
                vc3d_prep.phantom_scan(**{"pred": pred, "ct": full, **bad})


class TestFrame(Base):
    """frame_score needs kit/vc3d_seat.py, which was missing from this repository until 25 December 2026."""

    def score(self, ct, surf, half=8, **kw):
        pts, normals, _ = vc3d_prep.surface_points(surf)
        return vc3d_prep.frame_score(ct, 0, pts, normals, half=half, **kw)

    def test_the_mesh_seats_in_its_own_frame_only(self):
        ct, surf = self.volume(fakes.sheet), self.surface()        # sheet at z 32, neighbors at 20 and 44
        up6 = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 6]]
        rows = [self.score(ct, surf, affine=up6), self.score(ct, surf), self.score(ct, surf, scale=0.5),
                self.score(ct, surf, scale=2.0)]
        self.assertEqual([r["verdict"] for r in rows],
                         ["not seated", "seated", "not seated", "outside the volume"])
        self.assertEqual((rows[1]["contrast"], rows[1]["coverage"]), (180.0, 1.0))
        self.assertLess(rows[0]["score"], 0)
        order, best = vc3d_prep.rank_frames(rows)
        self.assertEqual((order[0], best["best"], best["clear"]), (1, 1, True))

    def test_a_frame_mostly_over_ct_zero_is_not_scored(self):
        res = self.score(self.volume(lambda z, y, x: fakes.sheet(z, y, x) if x < 20 else 0), self.surface())
        self.assertEqual((res["verdict"], res["relative_score"], res["score"]), ("mostly off the CT", -1.0, -1.0))

    def test_a_surface_between_sheets_seats_nowhere(self):
        ct, surf = self.volume(fakes.sheet), self.surface(z=26)
        _, best = vc3d_prep.rank_frames([self.score(ct, surf, half=4), self.score(ct, surf, half=4, scale=0.5)])
        self.assertFalse(best["clear"])
        self.assertEqual(best["why"], "no candidate seats on a sheet")

    def test_two_close_frames_are_unclear(self):
        _, best = vc3d_prep.rank_frames([{"relative_score": 1.0}, {"relative_score": 0.9}])
        self.assertFalse(best["clear"])
        self.assertIn("so unclear", best["why"])

    def test_surface_points_and_their_normals(self):
        pts, normals, centre = vc3d_prep.surface_points(self.surface())
        self.assertEqual((pts.shape, centre), ((49, 3), [4, 4]))                   # the rim has no full neighborhood
        self.assertTrue(np.allclose(normals, [0, 0, 1]))
        self.assertEqual(len(vc3d_prep.surface_points(self.surface(), points=10)[0]), 10)
        lone = fakes.write_tifxyz(self.d / "lone.tifxyz", lambda r, c: (9.0, 9.0, 9.0) if (r, c) == (4, 4) else None)
        with self.assertRaisesRegex(vc3d_prep.PrepError, "no valid vertex"):
            vc3d_prep.surface_points(lone)


class TestTrim(Base):
    def test_trims_over_zero_and_keeps_the_original(self):
        surf, ct = self.surface(), self.volume(ct_half)       # CT is zero where x >= 24, so grid columns 4 to 8
        before = (surf / "x.tif").read_bytes()
        out = self.d / "trimmed"
        res = vc3d_prep.trim_over_zero(surf, ct, out)
        self.assertEqual((res["valid_vertices"], res["trimmed_vertices"], res["kept_vertices"]), (81, 45, 36))
        self.assertEqual((surf / "x.tif").read_bytes(), before)
        kept = [v for v in vc3d_io.read_tiff(out / "x.tif").floats() if v != -1]
        self.assertEqual((len(kept), max(kept)), (36, 20.0))
        self.assertEqual(json.loads((out / "meta.json").read_text())["bbox"][1][0], 20.0)
        # an earlier trimmed copy in out is replaced; one more column goes with dilate 1
        self.assertEqual(vc3d_prep.trim_over_zero(surf, ct, out, dilate=1)["trimmed_vertices"], 54)
        none = vc3d_prep.trim_over_zero(surf, self.volume(fakes.sheet), self.d / "none")
        self.assertEqual(none["trimmed_vertices"], 0)

    def test_refuses_to_replace_anything_but_a_trimmed_copy(self):
        surf, ct = self.surface(name="paths/plane.tifxyz"), self.volume(ct_half)
        other = self.d / "other"
        other.mkdir()
        (other / "notes.txt").write_text("keep me")
        for out, message in ((surf, "other than the surface"), (surf.parent, "holding it"),
                             (other, "did not write there")):
            with self.subTest(message=message), self.assertRaisesRegex(vc3d_prep.PrepError, message):
                vc3d_prep.trim_over_zero(surf, ct, out)
        self.assertEqual((other / "notes.txt").read_text(), "keep me")
        self.assertTrue((surf / "x.tif").is_file())

    def test_never_deletes_a_surface_it_did_not_write(self):
        surf, ct = self.surface(), self.volume(ct_half)
        hand = self.surface(name="hand.tifxyz")                       # somebody's own trace, in the way
        (hand / "notes.txt").write_text("hours of work")
        before = (hand / "x.tif").read_bytes()
        with self.assertRaisesRegex(vc3d_prep.PrepError, "did not write there"):
            vc3d_prep.trim_over_zero(surf, ct, hand)
        self.assertEqual(((hand / "x.tif").read_bytes(), (hand / "notes.txt").read_text()), (before, "hours of work"))
        out = self.d / "trimmed"
        vc3d_prep.trim_over_zero(surf, ct, out)
        vc3d_prep.trim_over_zero(surf, ct, out)                       # its own copy may be replaced
        (out / "notes.txt").write_text("added later")
        with self.assertRaisesRegex(vc3d_prep.PrepError, "did not write there"):
            vc3d_prep.trim_over_zero(surf, ct, out)
        self.assertEqual((out / "notes.txt").read_text(), "added later")
        with self.assertRaisesRegex(vc3d_prep.PrepError, "is a file"):
            vc3d_prep.trim_over_zero(surf, ct, out / "notes.txt")


if __name__ == "__main__":
    unittest.main()
