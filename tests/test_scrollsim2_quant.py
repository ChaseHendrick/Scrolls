"""kit.scrollsim2 scanner-style quantization (quant 1): off by default and unchanged bit for bit when off; one window
per scroll, measured on a fixed probe; kit.scrollfast equal to kit.scrollsim2 bit for bit with it on."""
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    HAVE = True
except ImportError:
    HAVE = False

TINY = {"shape": [48, 160, 160], "pitch": 12.0, "thick": 5.0, "r0": 16.0, "warp": 3.0, "seed": 4,
        "squash": 0.7, "contact_share": 0.2, "noise": 6.0, "rings": 1.5, "noise_corr": 0.8, "edge": 0.3}
SCAN = dict(TINY, noise=0.0, phase_mm=220.0, db_object=2000.0, nps=[1.0, 2.0, 1.5, 1.0, 0.5, 0.3, 0.2],
            cupping=0.3, slab_z=16, slab_gain=0.05, axis_yx=[70.0, 90.0])
INK = {"ink_um": 8.0, "ink_depth_um": 8.0, "ink_rho": 0.3, "ink_tex": 0.5, "ink_letter": 14.0, "ink_line": 20.0,
       "ink_col": 200.0, "ink_gap": 40.0, "ink_margin": 4.0}
Q = {"quant": 1, "quant_lo8": 2.0, "quant_hi8": 99.0, "quant_gamma": 0.8, "quant_dither": 1.0, "quant_var": 0.3,
     "quant_probe": 16}
BOX = (8, 40, 20, 140, 20, 140)


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class QuantTest(unittest.TestCase):
    def test_off_is_the_old_rounding(self):
        from kit import scrollsim2 as s2
        sc = s2.Scroll2(dict(TINY))
        ct, _, _ = sc.scan_block(*BOX)
        v, _, _, _, _, h = sc._scan_float(*BOX)
        old = np.clip(np.rint(v), 0, 255).astype(np.uint8)[h:-h, h:-h, h:-h]
        self.assertTrue(np.array_equal(ct, old))
        self.assertFalse(hasattr(sc, "_quant"))                       # no probe rendered when off

    def test_on_changes_the_ct_not_the_labels(self):
        from kit import scrollsim2 as s2
        a = s2.Scroll2(dict(TINY)).scan_block(*BOX)
        b = s2.Scroll2(dict(TINY, **Q)).scan_block(*BOX)
        self.assertFalse(np.array_equal(a[0], b[0]))
        self.assertTrue(np.array_equal(a[1], b[1]))
        self.assertEqual(b[0].dtype, np.uint8)

    def test_fast_equals_reference_with_twin(self):
        from kit import scrollfast as F
        from kit import scrollsim2 as s2
        over = dict(SCAN, **INK, **Q)
        want = s2.Scroll2(dict(over)).scan_block(*BOX, with_ink=True)
        got = F.FastScroll2(dict(over)).scan_block(*BOX, with_ink=True, twin=True)
        for x, y in zip(got[:4], want):
            self.assertTrue(np.array_equal(np.asarray(x), np.asarray(y)))
        twin = s2.Scroll2(s2.noink(over)).scan_block(*BOX, air=want[2])[0]
        self.assertTrue(np.array_equal(got[4], twin))
        self.assertGreater(int(want[3].sum()), 0)
        self.assertFalse(np.array_equal(got[0], got[4]))

    def test_one_window_whatever_the_block(self):
        from kit import scrollsim2 as s2
        over = dict(TINY, **Q)
        a, b = s2.Scroll2(dict(over)), s2.Scroll2(dict(over))
        a.scan_block(0, 16, 0, 40, 0, 40)
        b.scan_block(30, 48, 100, 160, 100, 160)
        self.assertEqual(a.quant_window(), b.quant_window())
        whole = s2.Scroll2(dict(over)).scan_block(*BOX)[0]
        part = s2.Scroll2(dict(over)).scan_block(24, 40, 80, 140, 20, 80)[0]
        self.assertTrue(np.array_equal(whole[16:, 60:, :60], part))   # dither hashed by position: seamless

    def test_window_spans_the_range_on_the_probe(self):
        from kit import scrollsim2 as s2
        sc = s2.Scroll2(dict(TINY, quant=1, quant_probe=16))
        w = sc.quant_window()
        self.assertEqual((w["lo16"], w["hi16"], w["gamma"], w["dither"]), (0.0, 65535.0, 1.0, 0.0))
        cts = [sc.scan_block(*b)[0] for b in sc.quant_probe()]
        vals = np.concatenate([c.ravel() for c in cts])
        self.assertLessEqual(int(vals.min()), 1)
        self.assertGreaterEqual(int(vals.max()), 254)

    def test_seeded_variation(self):
        from kit import scrollsim2 as s2
        p = dict(TINY, **Q)
        w1 = s2.Scroll2(dict(p)).quant_window()
        self.assertEqual(w1, s2.Scroll2(dict(p)).quant_window())
        w2 = s2.Scroll2(dict(p, seed=5)).quant_window()
        self.assertNotEqual(w1["percentiles"], w2["percentiles"])
        w0 = s2.Scroll2(dict(p, quant_var=0.0)).quant_window()
        self.assertEqual(w0["percentiles"], [0.01, 99.99, 2.0, 99.0])
        self.assertEqual(w0["gamma"], 0.8)

    def test_dither_and_gamma(self):
        from kit import scrollsim2 as s2
        v = np.linspace(0, 100, 4000, dtype=np.float32).reshape(1, 40, 100)
        win = {"lo": 0.0, "hi": 100.0, "lo16": 0.0, "hi16": 65535.0, "gamma": 1.0, "dither": 0.0}
        box = (0, 1, 0, 40, 0, 100)
        plain = s2.quantize(v, win, 0, box).astype(float)
        self.assertLess(np.abs(plain - v.astype(float) * 2.55).max(), 0.51)
        dith = s2.quantize(v, dict(win, dither=1.0), 0, box).astype(float)
        self.assertFalse(np.array_equal(plain, dith))
        self.assertLess(abs(dith.mean() - plain.mean()), 0.1)
        dark = s2.quantize(v, dict(win, gamma=2.0), 0, box).astype(float)
        self.assertLess(dark.mean(), plain.mean() - 30)

    def test_refusals(self):
        from kit import scrollsim2 as s2
        for bad, msg in (({"quant": 2}, "quant is 0 or 1"),
                         ({"quant_lo": 50.0, "quant_hi": 40.0}, "quant_lo below quant_hi"),
                         ({"quant_gamma": 0.0}, "quant_gamma is above 0"),
                         ({"quant_dither": 3.0}, "quant_dither lies in 0 to 2"),
                         ({"quant_probe": 4}, "quant_probe is 8 voxels or more")):
            with self.assertRaises(s2.SimError) as e:
                s2.params(bad)
            self.assertIn(msg, str(e.exception))


if __name__ == "__main__":
    unittest.main()
