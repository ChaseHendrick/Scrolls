"""Tests for kit.scrollproj (ScrollSim physics model 1, projection-domain CT)."""
import json
import math
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from kit import scrollproj as sp


def disk(n, frac=0.3):
    yy, xx = np.mgrid[0:n, 0:n] - (n - 1) / 2.0
    return (np.hypot(yy, xx) < n * frac).astype(float)


def centre(g, half=6):
    n = g.shape[0] // 2
    return g[n - half:n + half, n - half:n + half]


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class Params(unittest.TestCase):
    def test_unknown_and_bad(self):
        with self.assertRaises(sp.ProjError):
            sp.params({"nope": 1})
        with self.assertRaises(sp.ProjError):
            sp.params({"photons": 0})
        with self.assertRaises(sp.ProjError):
            sp.params({"pool_z": 80, "nz": 64})
        with self.assertRaises(sp.ProjError):
            sp.params(preset="nope")

    def test_a_count_is_not_cut_to_a_whole_number(self):
        """--set hands every value over as a float; a fraction for a whole-number parameter is refused."""
        self.assertEqual(sp.params({"pool_z": 2.0})["pool_z"], 2)
        for key, bad in (("pool_z", 2.7), ("angles", 0.5), ("n_flats", float("inf"))):
            with self.subTest(key=key), self.assertRaisesRegex(sp.ProjError, key + " must be a whole number"):
                sp.params({key: bad})

    def test_from_frame(self):
        rec = {"catalogue": {"voxel_um": 2.215, "energy_keV": 111.0, "detector_distance_mm": 400.0},
               "volume": {"phase": [{"method": "Paganin", "delta_beta": 1000.0, "unsharp_coeff": 4.0,
                                     "unsharp_sigma": 1.2}]}}
        p = sp.from_frame(rec)
        q = sp.params(preset="pherc0343p")
        for k in ("voxel_um", "energy_kev", "prop_mm", "db_recon", "unsharp_coeff", "unsharp_sigma"):
            self.assertAlmostEqual(p[k], q[k])
        rec["volume"]["phase"] = []
        self.assertEqual(sp.from_frame(rec)["db_recon"], 0.0)
        rec["volume"]["phase"] = [{"method": "Paganin", "delta_beta": 1000.0}, {"method": "Paganin", "delta_beta": 500.0}]
        with self.assertRaises(sp.ProjError):
            sp.from_frame(rec)

    def test_derived(self):
        p = sp.params(preset="pherc0343p")
        lam = 1.239842e-3 / 111.0
        self.assertAlmostEqual(sp.fresnel_number(p), lam * 400e3 / 2.215 ** 2, places=6)
        self.assertAlmostEqual(sp.paganin_length(p), math.sqrt(math.pi * sp.fresnel_number(p) * 1000), places=6)
        self.assertEqual(sp.fresnel_number(sp.params(preset="absorption")), 0.0)
        self.assertEqual(sp.n_angles(p, 100), math.ceil(math.pi / 2 * 100 * math.sqrt(2)))
        json.dumps(sp.report(p))


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class Physics(unittest.TestCase):
    N = 64
    QUIET = {"photons": 1e12, "n_flats": 1e6}

    def test_absorption_reconstructs_density(self):
        p = sp.params(self.QUIET, "absorption")
        g = sp.render(disk(self.N), p, self.N, edge=0)
        self.assertAlmostEqual(float(centre(g).mean()), p["bright"], delta=1.5)
        self.assertAlmostEqual(float(g[1:4, 1:4].mean()), p["air"], delta=1.5)

    def test_paganin_matched_reconstructs_density(self):
        p = sp.params(dict(self.QUIET, db_object=1000.0, unsharp_coeff=0.0), "pherc0343p")
        g = sp.render(disk(self.N), p, self.N, edge=0)
        self.assertAlmostEqual(float(centre(g).mean()), p["bright"], delta=3.0)

    def test_raw_phase_has_fringes_paganin_removes_them(self):
        # a failable check: without retrieval the propagation fringes at the disk's edge dwarf the absorption
        # contrast; with matched retrieval they are gone
        d = disk(self.N)
        raw = sp.render(d, sp.params(self.QUIET, "pherc0343p-raw"), self.N, edge=0)
        pag = sp.render(d, sp.params(dict(self.QUIET, db_object=1000.0, unsharp_coeff=0.0), "pherc0343p"),
                        self.N, edge=0)
        ab = sp.render(d, sp.params(self.QUIET, "absorption"), self.N, edge=0)
        self.assertGreater(np.abs(raw - ab).max(), 10 * max(1.0, np.abs(pag - ab).max() / 5))
        self.assertLess(np.abs(pag - ab)[8:-8, 8:-8].mean(), 5.0)

    def test_noise_scales_with_photons(self):
        z = np.zeros((self.N, self.N))
        sds = []
        for ph in (1e4, 4e4):
            p = sp.params({"photons": ph, "n_flats": 1e9}, "absorption")
            sds.append(sp.render(z, p, self.N, seed=3).std())
        self.assertAlmostEqual(sds[0] / sds[1], 2.0, delta=0.25)

    def test_flat_errors_make_rings_about_the_axis(self):
        # static detector errors put arcs about the rotation axis: the azimuthal mean about the axis keeps their
        # variance, while white photon noise averages out of it
        n = 96
        z = np.zeros((n, n))
        c = (n - 1) / 2.0
        yy, xx = np.mgrid[0:n, 0:n] - c
        r = np.rint(np.hypot(yy, xx)).astype(int)

        def ring_share(g):
            prof = np.bincount(r.ravel(), g.ravel()) / np.maximum(np.bincount(r.ravel()), 1)
            return prof[r][r < n // 2 - 2].var() / g[r < n // 2 - 2].var()
        quiet = sp.params({"photons": 1e4, "n_flats": 1e9, "det_sigma": 0.0}, "absorption")
        rings = sp.params({"photons": 1e4, "n_flats": 1e9, "det_sigma": 0.0, "gain_sd": 0.01}, "absorption")
        self.assertGreater(ring_share(sp.render(z, rings, n, seed=5)),
                           3 * ring_share(sp.render(z, quiet, n, seed=5)))

    def test_detector_blur_lowers_noise(self):
        z = np.zeros((self.N, self.N))
        a = sp.render(z, sp.params({"det_sigma": 0.0}, "absorption"), self.N, seed=1).std()
        b = sp.render(z, sp.params({"det_sigma": 2.0}, "absorption"), self.N, seed=1).std()
        self.assertLess(b, 0.7 * a)

    def test_deterministic_and_finite(self):
        p = sp.params({}, "pherc0343p")
        a = sp.render(disk(48), p, 32, cx=500.0, cy=-300.0, seed=7)
        b = sp.render(disk(48), p, 32, cx=500.0, cy=-300.0, seed=7)
        self.assertTrue(np.array_equal(a, b))
        self.assertTrue(np.isfinite(a).all())
        self.assertEqual(a.shape, (32, 32))

    def test_db_map_uniform_matches_db_object(self):
        p = sp.params(self.QUIET, "pherc0343p-raw")
        d = disk(48)
        a = sp.render(d, p, 48, edge=0, seed=1)
        b = sp.render(d, p, 48, edge=0, seed=1, db=np.full(d.shape, p["db_object"]))
        self.assertTrue(np.allclose(a, b, atol=1e-6))
        c = sp.render(d, p, 48, edge=0, seed=1, db=np.full(d.shape, 0.5 * p["db_object"]))
        self.assertGreater(np.abs(c - a).max(), 1.0)      # a different material shows a different fringe

    def test_zingers_and_beam_run(self):
        p = sp.params({"zinger_rate": 1e-3, "beam_sd": 0.01}, "pherc0343p")
        g = sp.render(disk(48), p, 48, seed=2)
        self.assertTrue(np.isfinite(g).all())


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class Helpers(unittest.TestCase):
    def test_pool_quantize_taper(self):
        a = np.arange(16, dtype=float).reshape(4, 4)
        self.assertTrue(np.allclose(sp.pool(a, 2), [[2.5, 4.5], [10.5, 12.5]]))
        self.assertEqual(sp.quantize(np.array([-3.0, 3.4, 300.0])).tolist(), [0, 3, 255])
        t = sp.taper(10, 3)
        self.assertEqual(t.shape, (10, 10))
        self.assertAlmostEqual(t[5, 5], 1.0)
        self.assertLess(t[0, 5], 0.1)

    def test_project_mass(self):
        # every pixel's mass lands on the detector at every angle
        m = disk(32)
        th = np.array([0.0, 0.7, 2.0])
        P = sp.project(m, th, 0.0, 0.0, np.full(3, -40.0), 80)
        self.assertTrue(np.allclose(P.sum(1), m.sum()))

    def test_scroll_slice_smoke(self):
        from kit import scrollsim2 as s2
        S = s2.Scroll2(s2.params(preset="smoke"))
        d = sp.scroll_slice(S, 32, 80, 80, 32)
        self.assertEqual(d.shape, (32, 32))
        self.assertTrue(np.isfinite(d).all())

    def test_cli_params(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(sp.main(["params", "--preset", "pherc0343p"]), 0)
        self.assertIn("paganin_length_px", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
