"""Carbonization physics (kit.scrollcarb, opt-in carb_* keys on a kit.scrollsim2 subclass). Every array here is
synthetic."""
import hashlib
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    HAVE = True
except ImportError:
    HAVE = False

TINY = {"shape": [48, 160, 160], "pitch": 12.0, "thick": 5.0, "r0": 16.0, "warp": 3.0, "seed": 4,
        "squash": 0.7, "contact_share": 0.2, "noise": 6.0, "rings": 1.5, "noise_corr": 0.8, "edge": 0.3}
PHYS = dict(TINY, wave_amp=1.0, kolle_every=500.0, kolle_len=120.0, debris=0.08, strands=0.15, dust=0.08,
            cracks=2.0, bubbles=0.1, ply_var=0.25)
INK = {"ink_um": 8.0, "ink_depth_um": 8.0, "ink_rho": 0.3, "ink_tex": 0.5, "ink_letter": 14.0, "ink_line": 20.0,
       "ink_col": 200.0, "ink_gap": 40.0, "ink_margin": 4.0}
BOX = (16, 32, 20, 140, 20, 140)
# sha256 of the CT, labels and ink truth of scan_block(8, 16, 40, 100, 40, 100, with_ink=True) plus the contact and
# uvw truth of truth_block(8, 12, 40, 100, 40, 100) for PHYS with INK, made by the code BEFORE the carbonization
# keys existed (main at eeab147, numpy 2.5.3, scipy 1.18.1): defaults bit for bit
BEFORE = "649c242c862a342e0d0847a2ec8ac6611e9b8bd0908f3d2805fa7a37a3a32031"


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class CarbonizationTest(unittest.TestCase):
    def test_off_by_default_and_unchanged_bit_for_bit(self):
        from kit import scrollsim2 as s2
        from kit import scrollcarb as C
        p = C.params()
        for k in ("carb_thin", "carb_crust", "carb_fuse", "carb_ink_crack"):
            self.assertEqual(p[k], 0.0, k)
        self.assertFalse(any(k.startswith("carb_") for k in s2.DEFAULTS))   # scrollsim2 itself is not touched
        sc = C.make_scroll(dict(PHYS, **INK))
        self.assertIs(type(sc), s2.Scroll2)
        ct, lab, _, ink = sc.scan_block(8, 16, 40, 100, 40, 100, with_ink=True)
        tr = sc.truth_block(8, 12, 40, 100, 40, 100)
        h = hashlib.sha256()
        for a in (ct, lab, ink) + tuple(tr[k] for k in sorted(tr)):
            h.update(np.ascontiguousarray(a).tobytes())
        self.assertEqual(h.hexdigest(), BEFORE)
        # the non-switch keys alone change nothing either
        quiet = C.make_scroll(dict(PHYS, **INK, carb_grad=0.9, carb_mass=1.0, carb_skin_um=20.0, carb_fuse_gap=3.0,
                                carb_ink_cell=30.0, carb_ink_crack_w=2.0))
        self.assertIs(type(quiet), s2.Scroll2)
        self.assertTrue(np.array_equal(quiet.scan_block(8, 16, 40, 100, 40, 100)[0], ct))

    def test_refusals(self):
        from kit import scrollsim2 as s2
        from kit import scrollcarb as C
        for bad in ({"carb_thin": 0.7}, {"carb_thin": -0.1}, {"carb_grad": 1.5}, {"carb_mass": -1.0},
                    {"carb_crust": -0.95}, {"carb_skin_um": 0.1}, {"carb_fuse": 2.0}, {"carb_fuse_gap": 0.0},
                    {"carb_ink_crack": 1.5}, {"carb_ink_cell": 2.0}, {"carb_ink_crack_w": 5.0}):
            with self.assertRaises(s2.SimError, msg=str(bad)):
                C.params(bad)
        with self.assertRaises(s2.SimError):
            s2.params({"carb_thin": 0.1})                                   # unknown to scrollsim2 itself

    def test_compaction_thins_outer_windings_more_and_keeps_truth_exact(self):
        from kit import scrollsim2 as s2
        from kit import scrollcarb as C
        p = dict(TINY, contact_share=0.5)
        off, on = C.make_scroll(p), C.make_scroll(dict(p, carb_thin=0.4, carb_grad=1.0, carb_mass=1.0))
        r = on.thick[:on.n_end] / off.thick[:off.n_end]
        A = s2.ANG
        self.assertGreater(float(r[:A].mean()), 0.9)                    # the center barely heated
        self.assertLess(abs(float(r[on.n_end - 1].mean()) - 0.6), 1e-9)  # the outermost node loses 40 percent
        self.assertTrue((np.diff(r[:on.n_end, 0]) <= 1e-12).all())       # monotone outward
        self.assertLess(on.r_outer, off.r_outer)                         # pressed contacts closed up: the roll shrinks
        self.assertTrue((np.diff(on.R.reshape(-1, A, on.nz), axis=0) > 0).all())
        zz, yy, xx = np.mgrid[20:22, 0:160, 0:160]
        out = np.stack([xx.ravel(), yy.ravel(), zz.ravel()], 1).astype(float)
        _, l1, _ = on.voxels_all_turns(out)                              # the all-turns lookup agrees
        _, l2, _, _, _ = on.voxels(out)
        self.assertTrue((l1 == l2).all())
        surf = on.surface(step=4.0)
        self.assertLess(surf["residual"], 1e-6)
        P, ok = surf["P"][surf["valid"]], surf["winding"][surf["valid"]]
        _, lab, th, _, _ = on.voxels(P)
        wid = on.winding_id(th, P[:, :2], on.cl, P[:, 2])
        self.assertGreater(float(np.mean((lab >= 0) & (wid == ok))), 0.995)
        # carb_mass 1 keeps the areal mass: the peak density rises where the sheet thinned
        dn, ln, _, _ = on.density_block(*BOX)
        self.assertGreater(float(dn[ln > 0].max()), 1.1 * float(off.density_block(*BOX)[0].max()))

    def test_fusing_fills_the_dip_between_touching_windings_only(self):
        from kit import scrollsim2 as s2
        from kit import scrollcarb as C
        p = dict(TINY, contact_share=0.5)
        off, fu = C.make_scroll(p), C.make_scroll(dict(p, carb_fuse=1.0, carb_fuse_gap=2.0))
        db, lb, _, _ = off.density_block(*BOX)
        df, lf, _, _ = fu.density_block(*BOX)
        self.assertTrue(np.array_equal(lf, lb))
        ch = df != db
        self.assertGreater(int(ch.sum()), 50)
        self.assertTrue((df[ch] > db[ch]).all())
        self.assertLessEqual(float(df.max()), float(db.max()) + 1e-6)    # never above a ply peak
        self.assertLess(float(ch[lb == 0].mean()), float(ch[lb > 0].mean()))   # mostly inside the touching band
        open_ = C.make_scroll(dict(TINY, contact_share=0.0, carb_fuse=1.0, carb_fuse_gap=0.5))
        do, _, _, _ = open_.density_block(*BOX)
        dz, _, _, _ = C.make_scroll(dict(TINY, contact_share=0.0)).density_block(*BOX)
        self.assertLess(float((do != dz).mean()), float(ch.mean()))      # open windings fuse less

    def test_crust_scales_the_skin_and_keeps_labels(self):
        from kit import scrollsim2 as s2
        from kit import scrollcarb as C
        p = dict(TINY, contact_share=0.0)
        off = C.make_scroll(p)
        db, lb, _, _ = off.density_block(*BOX)
        for c, sign in ((-0.5, -1), (0.5, 1)):
            cr = C.make_scroll(dict(p, carb_crust=c, carb_skin_um=8.0))
            dc, lc, _, _ = cr.density_block(*BOX)
            self.assertTrue(np.array_equal(lc, lb))
            ratio = float(dc[lb > 0].sum() / db[lb > 0].sum())
            self.assertGreater(sign * (ratio - 1), 0.05)
            far = (lb == 0) & (db < 1e-4)                             # far from any sheet: still nothing
            self.assertLess(float(np.abs(dc[far] - db[far]).max()), 1e-4)

    def test_ink_crackle_cuts_the_deposit_and_keeps_the_truth(self):
        from kit import scrollsim2 as s2
        from kit import scrollcarb as C
        a = C.make_scroll(dict(TINY, **INK))
        b = C.make_scroll(dict(TINY, **INK, carb_ink_crack=0.9, carb_ink_cell=8.0, carb_ink_crack_w=0.6))
        da, la, _, ia = a.density_block(*BOX)
        db, lb, _, ib = b.density_block(*BOX)
        self.assertTrue(np.array_equal(ia, ib) and np.array_equal(la, lb))
        self.assertGreater(int(ia.sum()), 200)
        self.assertTrue((db <= da + 1e-7).all())                          # it only removes ink
        self.assertGreater(float((da - db)[ia].mean()), 0.02)
        S, Z = np.meshgrid(np.arange(0, 160, 0.5), np.arange(0, 160, 0.5))
        m = b.crackle(S, Z)
        self.assertTrue(0.05 < float((m > 0.5).mean()) < 0.5)
        self.assertTrue(np.allclose(m[:40, :40], b.crackle(S[:40, :40], Z[:40, :40])))   # position only
        # the noink twin carries no crackle: its CT is the plain twin's
        t1 = C.make_scroll(s2.noink(dict(TINY, **INK, carb_ink_crack=0.9)))
        t0 = C.make_scroll(s2.noink(dict(TINY, **INK)))
        self.assertTrue(np.array_equal(t1.density_block(*BOX)[0], t0.density_block(*BOX)[0]))

    def test_all_on_is_block_independent(self):
        from kit import scrollsim2 as s2
        from kit import scrollcarb as C
        p = dict(TINY, **INK, contact_share=0.5, carb_thin=0.3, carb_mass=0.5, carb_crust=0.3, carb_fuse=0.7,
                 carb_ink_crack=0.8, carb_ink_cell=8.0)
        sc = C.make_scroll(dict(p))
        whole, lw, _ = sc.scan_block(8, 24, 40, 120, 40, 120)
        parts, lp = np.zeros_like(whole), np.zeros_like(lw)
        for z0 in (8, 16):
            for y0 in (40, 80):
                c, lab, _ = C.make_scroll(dict(p)).scan_block(z0, z0 + 8, y0, y0 + 40, 40, 120)
                parts[z0 - 8:z0, y0 - 40:y0], lp[z0 - 8:z0, y0 - 40:y0] = c, lab
        self.assertTrue(np.array_equal(whole, parts) and np.array_equal(lw, lp))


if __name__ == "__main__":
    unittest.main()
