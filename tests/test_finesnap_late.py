"""kit finesnap late placement (filled and unplaced vertices) and kit snapgate (the truth-free exact flag).

Analytic samplers only: papyrus sheets as blurred boxes along z on a flat mesh, so every face is known. Each
placement test has a known-bad twin that must fail: neighbors planted on the other sheet move the pick, neighbors
planted between the sheets leave the vertex unplaced, and a borrowed shift without enough anchors does not
reproduce the planted misregistration.
"""

import math
import unittest

try:
    import numpy as np
except ImportError:  # the core kit is standard library only
    np = None

if np is not None:
    from kit import finesnap as F
    from kit import snap
    from kit import snapgate as G


def _erf(x):
    return np.vectorize(math.erf)(x)


class Sheets:
    """trilinear(xyz): background 20 plus 180 per sheet [lo, hi) along z, blurred by sigma; sheet bounds move with
    offset(x, y) (content displaced by +offset along z); `dead(x, y)` True reads 0 (a masked scan)."""

    def __init__(self, sheets, sigma=0.7, offset=None, dead=None):
        self.sheets, self.sigma, self.offset, self.dead = sheets, sigma, offset, dead

    def trilinear(self, xyz):
        p = np.asarray(xyz, dtype=np.float64).reshape(-1, 3)
        z = p[:, 2] - (self.offset(p[:, 0], p[:, 1]) if self.offset else 0.0)
        s = self.sigma * math.sqrt(2.0)
        v = np.full(len(p), 20.0)
        for lo, hi in self.sheets:
            v += 180.0 * 0.5 * (_erf((z - lo) / s) - _erf((z - hi) / s))
        if self.dead is not None:
            v[self.dead(p[:, 0], p[:, 1])] = 0.0
        return v


# irregular sheets so a registration has one clear peak
LADDER = [(-40.0, -35.0), (-29.0, -25.0), (-18.0, -12.0), (-6.0, -2.0), (5.0, 10.0), (14.0, 20.0), (27.0, 31.0),
          (38.0, 44.0), (52.0, 56.0), (62.0, 68.0), (75.0, 80.0)]
I3 = np.array([[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0]]) if np is not None else None


def flat(H, W, z, step=2.0):
    r, c = np.meshgrid(np.arange(H), np.arange(W), indexing="ij")
    xs = (step * c).astype(np.float32)
    ys = (step * r).astype(np.float32)
    zs = np.full((H, W), z, np.float32)
    return xs, ys, zs, np.ones((H, W), bool)


@unittest.skipIf(np is None, "needs numpy")
class LatePlaceTest(unittest.TestCase):
    def setUp(self):
        self.mesh = flat(9, 9, 24.0)
        self.n, _ = snap.normals(*self.mesh)
        self.nz = float(self.n[4, 4, 2])          # +1 or -1: the sign of the normal along z

    def place(self, vol, known, todo, **opts):
        o = {"reg_window": 3, "borrow": False, "fill": False}
        o.update(opts)
        return F.late_place(*self.mesh, known, todo, vol, vol, vol, I3, recto_sign=1.0, opts=o)

    def test_the_bands_finder_places_a_clear_vertex_on_its_recto_face(self):
        vol = Sheets([(20.0, 26.0), (36.0, 42.0), (2.0, 8.0)])     # the label at z 24 sits inside [20, 26)
        known = np.full((9, 9), np.nan)
        todo = np.zeros((9, 9), bool)
        todo[4, 4] = True
        r = self.place(vol, known, todo)
        self.assertEqual(r["how"][4, 4], F.HOW_BANDS)
        face_z = 20.0 if self.nz > 0 else 26.0                     # recto: the band's face at negative offsets
        self.assertAlmostEqual(24.0 + r["D"][4, 4] * self.nz, face_z, delta=0.3)
        self.assertEqual(r["shift_kind"][4, 4], F.SHIFT_LOCAL)

    def _gap_case(self, plant):
        """The label at z 28, centered in the 4-voxel gap between [22, 26) and [30, 34): two bands about as near, so
        the bands finder abstains; every other vertex is known at offset `plant`."""
        vol = Sheets([(22.0, 26.0), (30.0, 34.0), (44.0, 50.0), (6.0, 12.0)])
        mesh = flat(9, 9, 28.0)
        known = np.full((9, 9), float(plant))
        known[4, 4] = np.nan
        todo = np.zeros((9, 9), bool)
        todo[4, 4] = True
        o = {"reg_window": 3, "borrow": False, "fill": False}
        return F.late_place(*mesh, known, todo, vol, vol, vol, I3, recto_sign=1.0, opts=o)

    def test_a_planted_one_sheet_ambiguity_follows_the_neighbors_plane(self):
        n, _ = snap.normals(*flat(9, 9, 28.0))
        nz = float(n[4, 4, 2])
        upper, lower = (30.0, 22.0) if nz > 0 else (34.0, 26.0)     # the two candidate recto faces
        for face in (upper, lower):                                   # known-bad twin: the other sheet moves the pick
            r = self._gap_case((face - 28.0) * nz)
            self.assertEqual(r["how"][4, 4], F.HOW_CONSENSUS, face)
            self.assertAlmostEqual(28.0 + r["D"][4, 4] * nz, face, delta=0.35)

    def test_neighbors_between_the_sheets_leave_the_vertex_unplaced(self):
        r = self._gap_case(0.0)                                       # 2 voxels from either candidate: over tol
        self.assertEqual(r["how"][4, 4], F.HOW_NONE)
        self.assertTrue(np.isnan(r["D"][4, 4]))
        np.testing.assert_allclose(r["zs"][4, 4], 28.0)

    def test_a_flat_profile_has_no_candidate_and_the_fill_is_flagged_as_fill(self):
        vol = Sheets([])
        known = np.full((9, 9), 1.5)
        known[4, 4] = np.nan
        todo = np.zeros((9, 9), bool)
        todo[4, 4] = True
        r = self.place(vol, known, todo)
        self.assertEqual(r["how"][4, 4], F.HOW_NONE)
        r = self.place(vol, known, todo, fill=True)
        self.assertEqual(r["how"][4, 4], F.HOW_FILL)
        self.assertAlmostEqual(r["D"][4, 4], 1.5, places=4)

    def test_a_borrowed_shift_reproduces_a_planted_smooth_misregistration(self):
        H, W = 9, 24
        mesh = flat(H, W, 24.0)
        n, _ = snap.normals(*mesh)
        nz = float(n[0, 0, 2])

        def off(x, y):
            return 1.0 + 0.4 * np.sin(np.asarray(x) / 30.0)

        fine = Sheets(LADDER, offset=off)                             # the fine scan's content sits off by off(x)
        dead = Sheets(LADDER, dead=lambda x, y: (np.asarray(x) >= 20) & (np.asarray(x) <= 26))
        known = np.full((H, W), 0.0)
        todo = np.zeros((H, W), bool)
        todo[3:6, 11:13] = True                                       # x 22 to 24: the coarse scan reads 0 there
        known[todo] = np.nan
        base = {"reg_window": 3, "anchor_window": 3, "borrow_step": 1, "borrow_radius": 8, "borrow_sigma": 3.0,
                "fill": False, "consensus": False}
        r = F.late_place(*mesh, known, todo, dead, fine, fine, I3, recto_sign=1.0, opts=base)
        self.assertTrue((r["shift_kind"][todo] == F.SHIFT_BORROWED).all())
        want = off(mesh[0][todo], 0) * nz                             # fine read at t + shift matches the coarse
        np.testing.assert_allclose(r["shift"][todo], want, atol=0.1)
        # known-bad twin: too few anchors allowed, so the matrix alone is used and the residual is not reproduced
        r = F.late_place(*mesh, known, todo, dead, fine, fine, I3, recto_sign=1.0, opts=dict(base, borrow_min=10**6))
        self.assertTrue((r["shift_kind"][todo] == F.SHIFT_MATRIX).all())
        self.assertGreater(float(np.abs(r["shift"][todo] - want).min()), 0.5)

    def test_known_vertices_never_move_and_defaults_of_snap_fine_are_untouched(self):
        vol = Sheets([(20.0, 26.0), (36.0, 42.0)])
        known = np.full((9, 9), -3.0)
        todo = np.ones((9, 9), bool)
        r = self.place(vol, known, todo)
        self.assertEqual(r["report"]["todo"], 0)
        np.testing.assert_allclose(r["zs"], self.mesh[2])
        self.assertEqual(F.DEFAULTS["band_t"], 16.0)
        self.assertEqual(F.DEFAULTS["reg_window"], 3)


@unittest.skipIf(np is None, "needs numpy")
class SnapGateTest(unittest.TestCase):
    T = np.arange(-24, 24.001, 0.25) if np is not None else None

    def prof(self, sheets):
        return Sheets(sheets).trilinear(np.stack([np.zeros_like(self.T), np.zeros_like(self.T), self.T], -1))

    def good(self):
        f = G.profile_features(self.T, self.prof([(-2.0, 4.0), (10.0, 16.0), (-16.0, -10.0)]), 1.0, -2.0)
        return dict(f, peak=0.95, edge=False, shift_kind="local", anchors=0, resid=0.3, width_median=6.0)

    def test_a_clean_vertex_is_flagged_exact(self):
        ok, failed = G.flag(self.good())
        self.assertTrue(ok, failed)

    def test_each_check_flips_the_flag_on_its_own_bad_case(self):
        cases = {
            "agree": dict(self.good(), agree=0.9),
            "alone": dict(self.good(), **{"second": G.profile_features(
                self.T, self.prof([(-2.0, 4.0), (-10.5, -4.5)]), 1.0, -2.0)["second"]}),
            "registered": dict(self.good(), peak=0.85),
            "smooth": dict(self.good(), resid=1.4),
            "single": dict(self.good(), width=11.0),
        }
        for check, feat in cases.items():
            ok, failed = G.flag(feat)
            self.assertFalse(ok, check)
            self.assertEqual(failed, [check], check)
        ok, failed = G.flag(dict(self.good(), shift_kind="borrowed", anchors=3))
        self.assertEqual(failed, ["registered"])
        self.assertTrue(G.flag(dict(self.good(), shift_kind="borrowed", anchors=4, peak=None))[0])
        self.assertIn("registered", G.flag(dict(self.good(), shift_kind="matrix"))[1])
        self.assertIn("registered", G.flag(dict(self.good(), edge=True))[1])

    def test_missing_features_fail_and_the_residual_needs_two_neighbors(self):
        ok, failed = G.flag({})
        self.assertEqual(failed, list(G.CHECKS))
        D = np.full((3, 3), np.nan)
        D[1, 1] = 2.0
        D[0, 1] = 1.0
        self.assertTrue(math.isnan(G.neighbor_residual(D, 1, 1)))
        D[1, 0] = 1.0
        self.assertAlmostEqual(G.neighbor_residual(D, 1, 1), 1.0)

    def test_the_half_level_and_steepest_edge_faces_agree_on_a_clean_band(self):
        f = self.good()
        self.assertTrue(f["ok"])
        self.assertLess(f["agree"], 0.5)
        self.assertAlmostEqual(f["face_half"], -2.0, delta=0.3)
        self.assertAlmostEqual(f["width"], 6.0, delta=0.4)
        self.assertGreaterEqual(f["second"], 3.0)


if __name__ == "__main__":
    unittest.main()
