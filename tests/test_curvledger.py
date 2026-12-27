"""Tests for kit.curvledger on made-up meshes only."""
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401
except ImportError:
    np = None

if np is not None:
    from kit import curvledger as cl


@unittest.skipIf(np is None, "numpy and scipy needed")
class CurvLedgerTest(unittest.TestCase):
    def test_controls_pass(self):
        for r in cl.controls():
            self.assertTrue(r["ok"], r)

    def test_plane_and_cylinder_have_zero_defect(self):
        P, v = cl.cylinder()
        d, A, q = cl.angle_defects(P, v)
        self.assertLess(np.nanmax(np.abs(d)), 1e-9)

    def test_floor_is_a_theorem_and_can_be_broken(self):
        P, v = cl.sphere_cap(21, 21, 20.0, 120.0)
        rep, arr = cl.ledger(P, v)
        self.assertTrue(rep["floor_check"]["ok"])
        # a floor computed with too few triangles per vertex (1 instead of 6) is too strong and must be violated
        wrong = cl.kappa_floor(arr["delta"], n_tri=1)
        m = np.isfinite(arr["kappa_ring"]) & np.isfinite(wrong)
        self.assertTrue((arr["kappa_ring"][m] < wrong[m]).any())

    def test_straight_full_step_is_developable(self):
        # a step that runs straight across the whole mesh is two creases: no angle defect away from the mesh edge
        P, v = cl.cylinder(H=30, W=60)
        P = P.copy()
        P[:, 30:, 0] += 7.0
        d, A, q = cl.angle_defects(P, v)
        self.assertLess(np.nanmax(np.abs(d[2:-2, :])), 1e-6)

    def test_auc(self):
        self.assertEqual(cl.auc([2, 3], [0, 1]), 1.0)
        self.assertEqual(cl.auc([1], [1]), 0.5)
        self.assertIsNone(cl.auc([], [1]))

    def test_gauss_bonnet_refuses_holes(self):
        P, v = cl.cylinder(10, 10)
        v = v.copy()
        v[5, 5] = False
        with self.assertRaises(ValueError):
            cl.gauss_bonnet_patch(P, v)

    def test_floor_is_never_above_the_best_of_many_flattenings(self):
        # one cone vertex: try many positions of its six neighbors in the plane, none may beat the floor
        P, v = cl.sphere_cap(3, 3, 20.0, 60.0)
        d, _, q = cl.angle_defects(P, v)
        floor = cl.kappa_floor(d)[1, 1]
        self.assertGreater(floor, 1.001)
        rng = np.random.default_rng(0)
        best = np.inf
        for _ in range(2000):
            uv = cl.grid_uv((3, 3), 20.0, 20.0) + rng.normal(0, 1.0, (3, 3, 2))
            if (cl.uv_sign(uv) > 0).all() or (cl.uv_sign(uv) < 0).all():
                best = min(best, cl.ring_max(cl.triangle_kappa(P, q, uv), (3, 3))[1, 1])
        self.assertTrue(np.isfinite(best))
        self.assertGreaterEqual(best, floor)

    def test_a_check_of_nothing_is_not_ok(self):
        P, v = cl.cylinder(2, 10)          # one row of quads: no interior vertex
        rep, _ = cl.ledger(P, v)
        self.assertEqual(rep["floor_check"]["vertices"], 0)
        self.assertFalse(rep["floor_check"]["ok"])

    def test_folded_flattening_is_left_out_and_counted(self):
        P, v = cl.cylinder(12, 12)
        uv = cl.grid_uv(v.shape, 20.0, 20.0)
        self.assertEqual(cl.ledger(P, v, uv=uv)[0]["floor_check"]["folded_triangles"], 0)
        self.assertEqual(cl.ledger(P, v, uv=uv * [-1, 1])[0]["floor_check"]["folded_triangles"], 0)  # mirrored is fine
        uv[5, 5] += 50.0
        fc = cl.ledger(P, v, uv=uv)[0]["floor_check"]
        self.assertGreater(fc["folded_triangles"], 0)
        self.assertGreater(fc["left_out"], 0)
        self.assertEqual(fc["vertices"] + fc["left_out"], 100)


if __name__ == "__main__":
    unittest.main()
