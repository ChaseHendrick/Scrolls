"""kit.scrollinf: an infinite scroll rendered lazily. A chunk alone equals the same voxels of a larger box, borders
match, the same seed gives the same output, the character drifts along z, memory stays flat on a long walk, and the
patch stream never repeats across shards."""
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401  (pyflakes: needed only to skip)
    HAVE = True
except ImportError:
    HAVE = False

SMALL = {"section": [96, 96], "r0": 8.0, "pitch": 9.0, "thick": 4.0, "buckle": 2.0, "margin": 4.0}


def _eq(a, b):
    """Equal arrays, NaN equal to NaN."""
    return a.dtype == b.dtype and a.shape == b.shape and bool(np.array_equal(a, b, equal_nan=a.dtype.kind == "f"))


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class InfiniteScrollTest(unittest.TestCase):
    def setUp(self):
        from kit import scrollinf as I
        self.I = I
        self.sc = I.InfiniteScroll(3, SMALL)

    def test_chunk_alone_equals_inside_larger(self):
        big_ct, big = self.sc.block(990, 1030, 10, 90, 0, 96)
        ct, tr = self.I.InfiniteScroll(3, SMALL).block(1000, 1016, 30, 70, 20, 60)
        cut = (slice(10, 26), slice(20, 60), slice(20, 60))
        self.assertTrue(_eq(ct, big_ct[cut]))
        for k in ("labels", "contact", "u", "v", "w", "turn"):
            self.assertTrue(_eq(tr[k], big[k][cut]), k)
        self.assertGreater(int((tr["labels"] > 0).sum()), 50)       # the box holds sheet

    def test_borders_match_and_truth_is_continuous(self):
        a_ct, a = self.sc.block(-16, 0, 0, 96, 0, 96)                 # negative z works too
        b_ct, b = self.sc.block(0, 16, 0, 96, 0, 96)
        w_ct, w = self.sc.block(-16, 16, 0, 96, 0, 96)
        self.assertTrue(_eq(np.concatenate([a_ct, b_ct]), w_ct))
        self.assertTrue(_eq(np.concatenate([a["labels"], b["labels"]]), w["labels"]))
        both = (a["labels"][-1] > 0) & (a["labels"][-1] == b["labels"][0])
        self.assertGreater(int(both.sum()), 50)
        du = np.abs(a["u"][-1][both] - b["u"][0][both])
        self.assertLess(float(np.median(du)), 1.0)                     # u varies smoothly across the border
        self.assertLess(float(np.abs(a["turn"][-1][both] - b["turn"][0][both]).max()), 0.05)
        self.assertTrue(np.all(b["v"][0][b["labels"][0] > 0] == 0.0))

    def test_same_seed_same_output_other_seed_differs(self):
        a = self.I.InfiniteScroll(3, SMALL)[50:58, 0:96, 0:96]
        b = self.I.InfiniteScroll(3, SMALL)[50:58, :, :]
        c = self.I.InfiniteScroll(4, SMALL)[50:58, :, :]
        self.assertTrue(_eq(a, b))
        self.assertFalse(np.array_equal(a, c))
        self.assertEqual(self.sc[50, 10:20, 10:30].shape, (10, 20))

    def test_drifts_along_z(self):
        z = np.arange(0, 400000, 1000, dtype=np.float64)
        d = self.sc.drift(z)
        for k in ("pitch", "contact", "squash", "buckle"):
            self.assertGreater(float(np.ptp(d[k])), 0.0, k)
            self.assertGreater(len(np.unique(np.round(d[k], 6))), 300, k)   # no short period
        near = self.sc.drift(np.array([1000.0, 1001.0]))
        self.assertLess(abs(float(near["pitch"][1] - near["pitch"][0])), 0.01)  # and smooth
        a, _ = self.sc.block(0, 8, 0, 96, 0, 96)
        b, _ = self.sc.block(100000, 100008, 0, 96, 0, 96)
        self.assertGreater(float(np.mean(a != b)), 0.3)

    def test_sheets_and_truth_agree(self):
        _, tr = self.sc.block(200, 208, 0, 96, 0, 96)
        on = tr["labels"] > 0
        self.assertTrue(np.all(np.isfinite(tr["u"][on])) and np.all(np.isnan(tr["u"][~on])))
        self.assertLessEqual(float(np.nanmax(np.abs(tr["w"]))), SMALL["thick"] / 2 + 1e-6)
        self.assertTrue(np.all(np.floor(tr["turn"][on]) == tr["labels"][on] - 1))
        self.assertTrue(set(np.unique(tr["contact"])) <= {0, 1, 2})
        self.assertGreater(int((tr["contact"] == 2).sum()), 0)
        only = self.sc.truth(200, 208, 0, 96, 0, 96, kinds=("labels",))
        self.assertTrue(_eq(only["labels"], tr["labels"]))

    def test_peak_rss_bounded_on_a_long_walk(self):
        import resource
        sc = self.I.InfiniteScroll(5, SMALL)

        def walk(a, b):
            for c in range(a, b):
                sc.block(c * 64, c * 64 + 16, 0, 96, 0, 96)

        walk(0, 6)
        r0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        walk(6, 106)                                                    # 100 more chunks, 6,400 voxels of z
        r1 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        self.assertLessEqual(len(sc._nodes), self.I.NODE_CACHE)
        self.assertLess((r1 - r0) / 1024.0, 40.0)                      # MB on Linux (ru_maxrss in KB)

    def test_patch_stream_never_repeats(self):
        size = (8, 32, 32)
        a = list(self.I.patches(3, size, shard=0, shards=2, over=SMALL, count=4))
        b = list(self.I.patches(3, size, shard=1, shards=2, over=SMALL, count=4))
        idx = [p["index"] for p in a + b]
        self.assertEqual(sorted(idx), list(range(8)))
        zs = sorted(p["origin"][0] for p in a + b)
        self.assertEqual(zs, [8 * i for i in range(8)])                # disjoint z bands: no shared voxel
        again = next(self.I.patches(3, size, shard=1, shards=2, over=SMALL))
        self.assertTrue(_eq(again["ct"], b[0]["ct"]))
        self.assertEqual(a[0]["ct"].shape, size)

    def test_refusals(self):
        I = self.I
        cases = ((lambda: I.InfiniteScroll(0, {"nope": 1}), "unknown parameter nope"),
                 (lambda: I.InfiniteScroll(0, {"section": [16, 16]}), "section is two sizes"),
                 (lambda: I.InfiniteScroll(0, {"pitch": 3.0}), "pitch above thick"),
                 (lambda: I.InfiniteScroll(0, {"squash": 0.1}), "squash lies in 0.3 to 1"),
                 (lambda: I.InfiniteScroll(0, {"section": [40, 40], "pitch": 12.0}), "less than two windings"),
                 (lambda: self.sc[0:4, 0:10:2], "step 1"),
                 (lambda: self.sc[:4], "give both bounds"),
                 (lambda: self.sc.block(4, 4, 0, 8, 0, 8), "z0 < z1"),
                 (lambda: self.sc.block(0, 4, 0, 8, 0, 8, kinds=("ink",)), "unknown truth kind ink"),
                 (lambda: next(I.patches(0, (8, 200, 200), over=SMALL)), "no larger than the section"),
                 (lambda: next(I.patches(0, shard=2, shards=2, over=SMALL)), "shard lies in 0"))
        for fn, msg in cases:
            with self.assertRaises(I.SimError) as e:
                fn()
            self.assertIn(msg, str(e.exception))


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class TorchDatasetTest(unittest.TestCase):
    def test_workers_share_nothing(self):
        try:
            import torch
            from torch.utils.data import DataLoader
        except ImportError:
            self.skipTest("needs torch")
        from kit import scrollinf as I
        ds = I.torch_dataset(3, size=(4, 16, 16), over=SMALL)
        dl = DataLoader(ds, batch_size=None, num_workers=2)
        seen = []
        for i, it in enumerate(dl):
            seen.append(int(it["index"]))
            self.assertEqual(tuple(it["ct"].shape), (4, 16, 16))
            self.assertEqual(it["labels"].dtype, torch.int64)
            if i == 7:
                break
        self.assertEqual(len(set(seen)), 8)


if __name__ == "__main__":
    unittest.main()
