import json
import os
import tempfile
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
except ImportError:                                     # the stdlib-only CI job: skip the module
    raise unittest.SkipTest("needs numpy and scipy")

from kit import ink3daug as A

try:
    import torch
except ImportError:          # the torch path is optional
    torch = None


def _vol(seed=0, n=32):
    """A small CT-like volume: two bright sheets on a dark ground with noise (uint8)."""
    rng = np.random.default_rng(seed)
    v = np.full((n, n, n), 60.0)
    v[:, 8:12, :] = 160
    v[:, 20:23, :] = 150
    v += rng.normal(0, 8, v.shape)
    return np.clip(v, 0, 255).astype(np.uint8)


def _all_on(cfg=None):
    c = A.config(cfg)
    for k in c:
        if k.startswith("p_"):
            c[k] = 1.0
    return c


class TestConfig(unittest.TestCase):
    def test_unknown_key_and_bad_range_are_refused(self):
        with self.assertRaises(A.AugError):
            A.config({"psf_sigma": [0, 1]})
        with self.assertRaises(A.AugError):
            A.config({"p_psf": 1.5})
        with self.assertRaises(A.AugError):
            A.config({"res": [0.5, 2.0]})
        with self.assertRaises(A.AugError):
            A.config({"white": [0.1, 0.0]})

    def test_shipped_default_is_the_generic_base(self):
        # the shipped default is BASE, the untuned hand-set ranges the tool page documents; no other default exists
        self.assertEqual(A.config(), A.BASE)
        self.assertFalse(hasattr(A, "TUNED"))
        self.assertEqual(A.BASE, {
            "p_psf": 0.8, "psf_xy": [0.0, 1.2], "psf_z": [0.0, 1.2],
            "p_res": 0.5, "res": [1.0, 2.5],
            "p_noise": 0.9, "white": [0.0, 0.08], "corr": [0.0, 0.06], "corr_sigma": [0.7, 2.0],
            "p_ring": 0.0, "ring": [0.0, 0.03],
            "p_gain": 0.5, "gain": [0.0, 0.15],
            "p_hist": 0.0, "hist": [0.0, 1.0],
            "p_window": 0.5, "win_lo": [-0.1, 0.05], "win_hi": [0.95, 1.1],
            "p_gamma": 0.8, "gamma": [0.7, 1.4],
            "p_quant": 0.5, "levels": [48, 255],
            "p_phase": 0.0, "phase_c": [0.5, 8.0], "phase_r": [0.3, 3.3]})

    def test_draw_is_seeded_and_json(self):
        cfg = A.config()
        a = A.draw(np.random.default_rng(3), cfg, 10)
        b = A.draw(np.random.default_rng(3), cfg, 10)
        self.assertEqual(a, b)
        self.assertEqual(json.loads(json.dumps(a)), a)
        self.assertNotEqual(a, A.draw(np.random.default_rng(4), cfg, 10))
        self.assertFalse(A.draw(np.random.default_rng(3), _all_on(), 0)["on"]["hist"])   # no reference, no mapping

    def test_probabilities_do_not_shift_other_draws(self):
        c1, c2 = A.config(), A.config()
        c2["p_psf"] = 0.0
        a, b = A.draw(np.random.default_rng(9), c1, 5), A.draw(np.random.default_rng(9), c2, 5)
        self.assertEqual(a["seed"], b["seed"])
        self.assertEqual(a["white"], b["white"])


class TestApply(unittest.TestCase):
    def test_identity_returns_the_volume(self):
        v = _vol()
        np.testing.assert_array_equal(A.apply(v, A.identity()), v)

    def test_shape_dtype_and_label_positions_are_kept(self):
        v = _vol()
        ref = A.reference([_vol(1, 48)], n=16, size=16)
        for s in range(5):
            p = A.draw(np.random.default_rng(s), _all_on(), len(ref["q"]))
            out = A.apply(v, p, ref)
            self.assertEqual(out.shape, v.shape)
            self.assertEqual(out.dtype, np.uint8)
            # the sheets stay where they were: the brightest rows of the mean y profile do not move
            prof = out.astype(np.float32).mean((0, 2))
            top = set(np.argsort(prof)[-5:].tolist())
            self.assertTrue(top <= set(range(7, 13)) | set(range(19, 24)), (s, sorted(top)))

    def test_resample_and_blur_are_centred(self):
        v = np.zeros((32, 32, 32), np.float32)
        v[15:17, 15:17, 15:17] = 100.0
        p = A.identity()
        p["on"].update(psf=True, res=True)
        p.update(psf_xy=1.0, psf_z=1.5, res=2.0)
        out = A.apply(v, p, scale=(0.0, 100.0))
        c = [float((out.sum(axis=tuple(i for i in range(3) if i != ax)) * np.arange(32)).sum() / out.sum())
             for ax in range(3)]
        for x in c:
            self.assertAlmostEqual(x, 15.5, delta=0.05)

    def test_twin_pairing_is_kept(self):
        ct = _vol(2).astype(np.float32)
        twin = ct.copy()
        twin[13:19, 9:11, 13:19] -= 30            # ink only here
        p = A.identity()
        p["on"].update(noise=True, ring=True)
        p.update(white=0.1, corr=0.05, ring=0.02)
        a, b = A.apply_pair(ct, twin, p)
        np.testing.assert_allclose(a - b, ct - twin, atol=1e-3)   # additive noise identical on both
        ref = A.reference([_vol(1, 48)], n=16, size=16)
        p = A.draw(np.random.default_rng(1), _all_on(), len(ref["q"]))
        p["on"]["phase"] = False     # the Paganin filter's reach is longer than this box allows; PhaseTest covers it
        a, b = A.apply_pair(ct.astype(np.uint8), twin.astype(np.uint8), p, ref)
        d = (a.astype(int) - b.astype(int))
        outside = np.ones(ct.shape, bool)
        outside[5:27, 2:18, 5:27] = False             # beyond the reach of the widest blur and resample
        self.assertLessEqual(np.abs(d[outside]).max(), 1)   # away from the ink at most rounding differs
        self.assertGreater(np.abs(d[13:19, 9:11, 13:19]).mean(), 3)

    def test_noise_level_follows_the_draw(self):
        v = np.full((32, 32, 32), 100.0, np.float32)
        p = A.identity()
        p["on"]["noise"] = True
        p.update(white=0.1, corr=0.0)
        out = A.apply(v, p, scale=(0.0, 200.0))
        self.assertAlmostEqual(float(out.std()), 20.0, delta=1.0)

    def test_histogram_map_moves_quantiles_toward_the_reference(self):
        v = _vol(3).astype(np.float32)
        ref = {"q": np.linspace(0, 1, A.NQ)[None].astype(np.float32) ** 3}
        p = A.identity()
        p["on"]["hist"] = True
        p.update(hist=1.0, ref_row=0)
        out = A.apply(v, p, ref)
        lo, hi = np.percentile(out, [1, 99])
        u = (out - lo) / (hi - lo)
        self.assertLess(float(np.median(u)), 0.25)           # the cubic reference puts the median near 0.125
        ranks_in = np.argsort(v.ravel(), kind="stable")
        self.assertTrue(np.all(np.diff(out.ravel()[ranks_in]) >= -1e-4))   # rank preserving

    def test_reference_rows(self):
        ref = A.reference([_vol(4, 48)], n=8, size=16)
        self.assertEqual(ref["q"].shape, (8, A.NQ))
        self.assertTrue(np.all(np.diff(ref["q"], axis=1) >= 0))
        with tempfile.TemporaryDirectory() as d:
            A.save_reference(ref, os.path.join(d, "r.npz"), {"scroll": "synthetic"})
            r2 = A.load_reference(os.path.join(d, "r.npz"))
            np.testing.assert_array_equal(r2["q"], ref["q"])
            self.assertEqual(r2["source"]["scroll"], "synthetic")


class TestReferenceSource(unittest.TestCase):
    def test_reference_keeps_its_source_and_save_needs_one(self):
        v = [_vol(4, 48)]
        ref = A.reference(v, n=4, size=16, source={"scroll": "synthetic"})
        self.assertEqual(ref["source"], {"scroll": "synthetic"})
        with tempfile.TemporaryDirectory() as d:
            for bad in (None, {}, "boxes"):
                with self.assertRaises(A.AugError):
                    A.save_reference(ref, os.path.join(d, "r.npz"), bad)
            A.save_reference(ref, os.path.join(d, "r.npz"), {"scroll": "synthetic", "box": [[0, 48]] * 3})
            self.assertEqual(A.load_reference(os.path.join(d, "r.npz"))["source"]["box"], [[0, 48]] * 3)


@unittest.skipIf(torch is None, "torch not installed")
class TestTorch(unittest.TestCase):
    def test_torch_path_matches_numpy_without_noise(self):
        v = _vol(5)
        ref = A.reference([_vol(1, 48)], n=16, size=16)
        for s in range(4):
            p = A.draw(np.random.default_rng(s), _all_on(), len(ref["q"]))
            p["on"]["noise"] = False
            sc = A._scale(np, v)
            a = A.apply(v.astype(np.float32), p, ref, scale=sc)
            b = A.apply_torch(torch.from_numpy(v).float(), p, ref, scale=sc).numpy()
            self.assertLess(float(np.abs(a - b).mean()), 1.0, s)

    def test_torch_identity_and_noise_level(self):
        v = _vol(6)
        out = A.apply_torch(torch.from_numpy(v).float(), A.identity())
        np.testing.assert_allclose(out.numpy(), v.astype(np.float32), atol=1e-3)
        p = A.identity()
        p["on"]["noise"] = True
        p.update(white=0.1, corr=0.0)
        flat = torch.full((32, 32, 32), 100.0)
        self.assertAlmostEqual(float(A.apply_torch(flat, p, scale=(0.0, 200.0)).std()), 20.0, delta=1.0)


class TestShardOption(unittest.TestCase):
    def test_augment_shard_keeps_labels_and_records_draws(self):
        from kit import ink3dsynth as S
        with tempfile.TemporaryDirectory() as d:
            src, dst = os.path.join(d, "a"), os.path.join(d, "b")
            S.shard(src, first=3, scrolls=1, crops=1, crop=32, twin_share=1.0, workers=1, progress=lambda *_: 0)
            man = A.augment_shard(src, dst, _all_on(), None, seed=1, progress=lambda *_: 0)
            c = man["scroll_rows"][0]["crops"][0]
            z0, z1 = np.load(os.path.join(src, c["file"])), np.load(os.path.join(dst, c["file"]))
            for k in z0.files:
                if k in ("ct", "ct_noink"):
                    self.assertEqual(z0[k].shape, z1[k].shape)
                    self.assertFalse(np.array_equal(z0[k], z1[k]))
                else:
                    np.testing.assert_array_equal(z0[k], z1[k])
            self.assertIn("domainrand", c)
            self.assertNotEqual(c["sha256"], c["source_sha256"])
            self.assertEqual(S.check(dst), {"ok": True, "checked": 1, "bad": []})



class PhaseTest(unittest.TestCase):
    """The Paganin-mismatch family (step 0), added 4 Dec 2026."""

    def test_off_by_default_and_shifts_no_other_draw(self):
        import numpy as np
        from kit import ink3daug as a
        self.assertEqual(a.config()["p_phase"], 0.0)
        self.assertFalse(a.draw(np.random.default_rng(3), a.config())["on"]["phase"])
        p = a.draw(np.random.default_rng(3), a.config({"p_phase": 1.0}))
        q = a.draw(np.random.default_rng(3), a.config())
        self.assertTrue(p["on"]["phase"])
        self.assertEqual({k: v for k, v in p["on"].items() if k != "phase"},
                         {k: v for k, v in q["on"].items() if k != "phase"})
        for k in q:
            if k != "on":
                self.assertEqual(p[k], q[k], k)
        with self.assertRaises(a.AugError):
            a.config({"phase_c": [0.0, 1.0]})

    def test_off_by_default(self):
        import numpy as np
        from kit import ink3daug as a
        self.assertEqual(a.config()["p_phase"], 0.0)
        for s in range(20):
            self.assertFalse(a.draw(np.random.default_rng(s), a.config())["on"]["phase"])

    def test_phase_family_does_not_move_the_callers_stream(self):
        # the phase family draws from its own stream: with it on or off, the caller's generator moves the same way
        import numpy as np
        from kit import ink3daug as a
        got = []
        for p in (0.0, 1.0):
            rng = np.random.default_rng(3)
            a.draw(rng, a.config({"p_phase": p}), n_ref=5)
            d2 = a.draw(rng, a.config({"p_phase": p}), n_ref=5)
            got.append((d2["seed"], d2["psf_xy"], float(rng.random())))
        self.assertEqual(got[0], got[1])

    def test_rims_when_under_retrieved_blur_when_over(self):
        import numpy as np
        from kit import ink3daug as a
        v = np.zeros((32, 32, 32), np.float32)
        v[:, :, 16:] = 1
        hi = a._phase_np(np, v, 4.0, 3.0)[16, 16]
        lo = a._phase_np(np, v, 4.0, 0.3)[16, 16]
        self.assertGreater(hi.max(), 1.2)          # overshoot: the bright rim
        self.assertLess(hi.min(), -0.2)
        self.assertTrue(0 <= lo.min() and lo.max() <= 1.0)
        self.assertGreater(lo[15], 0.1)             # the edge is spread
        same = a._phase_np(np, v, 4.0, 1.0)
        self.assertLess(float(abs(same - v).max()), 1e-4)
        self.assertAlmostEqual(float(hi.mean()), float(v[16, 16].mean()), places=2)   # H(0) = 1: mean kept

    def test_old_draws_without_phase_keys_still_apply(self):
        import numpy as np
        from kit import ink3daug as a
        p = a.identity()
        p["on"].pop("phase")
        for k in ("phase_c", "phase_r"):
            p.pop(k)
        x = np.random.default_rng(0).integers(0, 255, (16, 16, 16)).astype(np.uint8)
        self.assertTrue(np.array_equal(a.apply(x, p), a.apply(x, a.identity())))

    def test_torch_matches_numpy(self):
        try:
            import torch
        except Exception:  # noqa: BLE001
            self.skipTest("torch")
        import numpy as np
        from kit import ink3daug as a
        p = a.identity()
        p["on"]["phase"], p["phase_c"], p["phase_r"] = True, 3.0, 2.5
        x = np.random.default_rng(1).random((20, 24, 28)).astype(np.float32) * 100
        n = a.apply(x, p, scale=(0, 100))
        t = a.apply_torch(torch.from_numpy(x), p, scale=(0, 100)).numpy()
        self.assertLess(float(abs(n - t).max()), 1e-2)

if __name__ == "__main__":
    unittest.main()
