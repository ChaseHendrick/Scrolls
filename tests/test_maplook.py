import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LETTERS = str(ROOT / "scripts" / "letters")

try:
    import numpy as np
    sys.path.insert(0, LETTERS)
    import maplook as M
except ImportError:  # these scripts need numpy; the core kit does not
    np = M = None
finally:
    while LETTERS in sys.path:
        sys.path.remove(LETTERS)

try:
    import cv2  # noqa: F401  (icdar_train.augment and trackb_ft need OpenCV)
    sys.path.insert(0, LETTERS)
    import maplook_train as T
except ImportError:
    T = None
finally:
    while LETTERS in sys.path:
        sys.path.remove(LETTERS)


def _dev(letters, scrolls, units):
    crops = [np.full((4, 5), 100 + k, np.uint8) for k in range(len(letters))]
    return {"ids": [f"b{k}" for k in range(len(letters))], "scroll": list(scrolls), "unit": list(units),
            "letter": list(letters), "crops": crops}


@unittest.skipIf(np is None, "needs numpy")
class MapLookTest(unittest.TestCase):
    def test_render_draws_ink_dark(self):
        win = np.zeros((20, 20))
        win[5:10, 5:10] = 1.0
        g = M.render(win, (0, 20, 0, 20))
        self.assertEqual(g.dtype, np.uint8)
        self.assertLess(g[7, 7], g[0, 0])
        self.assertEqual(int(g[0, 0]), 152)       # papyrus at P (151.5 rounds to even 152)
        self.assertEqual(int(g[7, 7]), 65)        # ink at I

    def test_flat_window_is_blank(self):
        g = M.render(np.ones((8, 8)), (0, 8, 0, 8))
        self.assertTrue((g == g[0, 0]).all())

    def test_sigma_forms_are_one_letter(self):
        self.assertEqual(M.canon("Ϲ"), "Σ")
        self.assertEqual(M.canon("Α"), "Α")

    def test_save_and_load_keep_every_crop(self):
        items = [("a", "S", "S:g0", "Α", np.arange(6, dtype=np.uint8).reshape(2, 3)),
                 ("b", "T", "T:g1", "Β", np.arange(20, dtype=np.uint8).reshape(4, 5))]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "dev.npz"
            M.save_dev(items, p)
            dev = M.load_dev(p)
        self.assertEqual(dev["ids"], ["a", "b"])
        self.assertEqual(dev["letter"], ["Α", "Β"])
        for (*_, c), got in zip(items, dev["crops"]):
            self.assertTrue((c == got).all())

    def test_paired_difference_has_the_right_sign(self):
        dev = _dev("ΑΒΓΔ" * 5, ["S"] * 20, [f"u{k % 5}" for k in range(20)])
        good = {i: L for i, L in zip(dev["ids"], dev["letter"])}
        bad = {i: "Ω" for i in dev["ids"]}
        d, (lo, hi) = M.boot(dev, M.errors(dev, good), M.errors(dev, bad), n=200)
        self.assertEqual(d, -1.0)
        self.assertLessEqual(hi, -1.0 + 1e-9)
        rep = M.report(dev, {"good": {"answers": good}}, vs={"answers": bad})
        self.assertEqual(rep["rows"]["good"]["all"][0], 0.0)


@unittest.skipIf(T is None, "needs numpy and OpenCV")
class MapLookTrainTest(unittest.TestCase):
    def test_real_items_leave_the_held_out_scroll_out(self):
        dev = _dev("ΑΒΓ", ["ScrollA", "ScrollB", "ScrollB"], ["a", "b", "c"])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "dev.npz"
            M.save_dev([(i, s, u, L, c) for i, s, u, L, c in zip(dev["ids"], dev["scroll"], dev["unit"],
                                                              dev["letter"], dev["crops"])], p)
            items, n = T.real_items(p, {"ScrollB"}, 3)
        self.assertEqual(n, 1)
        self.assertEqual(len(items), 3)
        self.assertTrue(all(k == "real" for *_, k in items))

    def test_map_look_gives_a_gray_crop(self):
        rng = np.random.default_rng(0)
        a = np.full((60, 50), 200, np.uint8)
        a[20:40, 20:30] = 40
        sys.path.insert(0, LETTERS)       # map_look imports maplook_looks lazily
        try:
            g = T.map_look(a, rng)
        finally:
            sys.path.remove(LETTERS)
        self.assertEqual(g.dtype, np.uint8)
        self.assertEqual(g.ndim, 2)


@unittest.skipIf(np is None, "needs numpy")
class MapLookLooksTest(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, LETTERS)
        try:
            import maplook_looks
        finally:
            while LETTERS in sys.path:
                sys.path.remove(LETTERS)
        self.looks = maplook_looks

    def test_both_looks_keep_the_shape_and_put_ink_high(self):
        clean = np.zeros((48, 40), np.float32)
        clean[12:36, 18:22] = 1.0                       # one vertical stroke
        for look in (self.looks.to_mild_map, self.looks.to_blob_map):
            img = look(clean, 24.0, np.random.default_rng(1))
            self.assertEqual(img.shape, clean.shape)
            self.assertEqual(img.dtype, np.float32)
            self.assertTrue(np.isfinite(img).all())
            self.assertGreater(float(img[14:34, 18:22].mean()), float(img[:, :6].mean()))

    def test_looks_are_reproducible_from_the_generator(self):
        clean = np.zeros((32, 32), np.float32)
        clean[8:24, 14:18] = 1.0
        a = self.looks.to_blob_map(clean, 16.0, np.random.default_rng(3))
        b = self.looks.to_blob_map(clean, 16.0, np.random.default_rng(3))
        np.testing.assert_array_equal(a, b)



@unittest.skipIf(np is None, "needs numpy")
class TooFewItemsTest(unittest.TestCase):
    def test_fewer_letters_than_a_batch_are_refused(self):
        """The loader drops a short last batch, so training would wait forever for a first step."""
        sys.path.insert(0, LETTERS)
        try:
            import maplook_train
        finally:
            while LETTERS in sys.path:
                sys.path.remove(LETTERS)
        items = [(np.zeros((4, 4), np.uint8), 0, "hc")] * 3
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(SystemExit, "3 letters.*batch of 4"):
                maplook_train.train(items, Path(d) / "init", Path(d) / "out", {"batch": 4}, 0, "cpu")

if __name__ == "__main__":
    unittest.main()
