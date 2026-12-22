"""Sampling a whole mesh keeps a bounded amount in memory: kit.vc3d_prep.sample_nearest reads its chunks in groups and
kit.snap.Sampler.trilinear its points in blocks. The values are unchanged."""
import unittest
import weakref

try:
    import numpy as np

    from kit import snap, vc3d_prep  # vc3d_prep imports numpy itself
except ImportError:  # the core kit is standard library only
    np = None


class FakeVol:
    def __init__(self, n=16, c=4):
        rng = np.random.default_rng(0)
        self.data = rng.integers(0, 255, (n, n, n), dtype=np.uint8)
        self.c, self.workers, self.refs, self.peak = c, 2, [], 0
        self.levels = [{"meta": {"zarr_format": 2, "dtype": "|u1", "shape": [n, n, n], "chunks": [c, c, c]}}]

    def _chunk(self, level, key):
        z, y, x = (k * self.c for k in key)
        arr = self.data[z:z + self.c, y:y + self.c, x:x + self.c].copy()
        self.refs.append(weakref.ref(arr))
        self.peak = max(self.peak, sum(r() is not None for r in self.refs))
        return arr


@unittest.skipIf(np is None, "numpy is needed")
class Bounded(unittest.TestCase):
    def setUp(self):
        self.vol = FakeVol()
        rng = np.random.default_rng(1)
        self.pts = rng.uniform(-1, 17, (5000, 3)).astype(np.float64)

    def test_nearest_in_groups_matches_and_bounds_chunks(self):
        want = self.vol.data
        old = vc3d_prep.NEAREST_GROUP
        try:
            vc3d_prep.NEAREST_GROUP = 3
            got = vc3d_prep.sample_nearest(self.vol, 0, self.pts)
        finally:
            vc3d_prep.NEAREST_GROUP = old
        zyx = np.rint(self.pts[:, ::-1]).astype(int)
        inside = np.all((zyx >= 0) & (zyx < 16), axis=1)
        exp = np.zeros(len(zyx), np.uint8)
        exp[inside] = want[zyx[inside, 0], zyx[inside, 1], zyx[inside, 2]]
        np.testing.assert_array_equal(exp, got)
        self.assertLessEqual(self.vol.peak, 3 + 2)          # one group (and a little slack), not all 64 chunks

    def test_trilinear_in_blocks_is_bit_identical(self):
        s = snap.Sampler(self.vol, 0)
        whole = s._trilinear(self.pts)
        old = snap.TRILINEAR_BLOCK
        try:
            snap.TRILINEAR_BLOCK = 97
            blocked = s.trilinear(self.pts)
        finally:
            snap.TRILINEAR_BLOCK = old
        np.testing.assert_array_equal(whole, blocked)

    def test_trilinear_working_memory_is_bounded(self):
        import tracemalloc
        s = snap.Sampler(self.vol, 0)
        pts = np.tile(self.pts, (120, 1))                    # 600,000 points
        tracemalloc.start()
        try:
            s.trilinear(pts)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 450e6)                         # all at once took about 573 MB


if __name__ == "__main__":
    unittest.main()
