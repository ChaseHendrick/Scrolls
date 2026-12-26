"""kit/mapscale.py: the scale of a map is read from its dtype, checked against its values, or refused."""

import unittest

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

from kit import mapscale as ms


@unittest.skipIf(np is None, "numpy not installed")
class MapScaleTest(unittest.TestCase):
    def refused(self, text, fn, *args, **kw):
        with self.assertRaises(ms.MapScaleError) as cm:
            fn(*args, **kw)
        self.assertIn(text, str(cm.exception))

    def test_auto_reads_the_dtype(self):
        self.assertEqual(ms.scale_of(np.array([[0, 255]], np.uint8)), "u8")
        self.assertEqual(ms.scale_of(np.array([[0, 300]], np.uint16)), "u16")
        self.assertEqual(ms.scale_of(np.array([[0, 300]], ">u2")), "u16")
        self.assertEqual(ms.scale_of(np.array([[0.0, 0.7]], np.float32)), "unit")
        # a uint16 map that only reaches 255 is still 0 to 65535: the dtype decides, not the values
        self.assertEqual(ms.scale_of(np.array([[0, 255]], np.uint16)), "u16")

    def test_auto_refuses_what_it_cannot_place(self):
        for a in (np.array([0.0, 200.0], np.float32), np.array([-3.0, 2.0], np.float32),
                  np.array([0.0, 40000.0], np.float64), np.array([0, 5], np.int32)):
            self.refused("give its scale", ms.scale_of, a)
        self.refused("not a map dtype", ms.scale_of, np.array([True, False]))
        self.refused("not a map dtype", ms.scale_of, np.array([1j]))
        self.refused("masked array", ms.scale_of, np.ma.array([1, 2], mask=[0, 1], dtype=np.uint8))

    def test_a_map_with_nothing_in_it_is_refused(self):
        for a in (np.zeros((0, 4), np.float32), np.zeros((0, 4), np.uint8)):
            for f in (ms.scale_of, ms.to_unit, ms.to_u8):
                self.refused("empty", f, a)
        blank = np.full((3, 3), np.nan, np.float32)
        for f in (ms.scale_of, ms.to_unit, ms.to_u8):
            self.refused("every value is NaN", f, blank)
        self.refused("every value is NaN", ms.require, blank, "u8")
        self.refused("every value is NaN", ms.same_scale, [("a", blank), ("b", blank)])
        self.refused("no maps", ms.same_scale, [])

    def test_infinite_values_are_refused(self):
        for bad in (np.inf, -np.inf):
            a = np.array([0.2, bad], np.float32)
            for scale in ms.SCALES:
                self.refused("infinite", ms.scale_of, a, scale)
        self.refused("infinite", ms.scale_of, np.array([np.inf, np.nan], np.float32))

    def test_small_overshoot_reads_as_unit_and_is_clipped(self):
        u, s = ms.to_unit(np.array([0.0, 0.5, 1.0004], np.float32))
        self.assertEqual(s, "unit")
        self.assertEqual(float(u.max()), 1.0)
        self.refused("give its scale", ms.scale_of, np.array([0.0, 1.01], np.float32))

    def test_named_scale_is_checked_against_the_values(self):
        self.assertEqual(ms.scale_of(np.array([0.0, 200.0], np.float32), "u8"), "u8")
        self.assertEqual(ms.scale_of(np.array([0, 200], np.int32), "u8"), "u8")
        self.refused("looks like 0 to 1", ms.scale_of, np.array([0.0, 0.9], np.float32), "u8")
        self.refused("does not fit", ms.scale_of, np.array([0.0, 300.0], np.float32), "u8")
        self.refused("a uint16 map is on u16", ms.scale_of, np.array([0, 9], np.uint16), "u8")
        self.assertEqual(ms.scale_of(np.zeros(4, np.float32), "u8"), "u8")   # a blank map fits any scale
        self.refused("scale must be one of", ms.scale_of, np.zeros(2, np.uint8), "bytes")

    def test_to_unit_and_to_u8_agree_across_scales(self):
        p = np.array([[0.0, 0.25, 0.5, 1.0]], np.float32)
        u8 = np.array([[0, 64, 128, 255]], np.uint8)
        u16 = np.array([[0, 16384, 32768, 65535]], np.uint16)
        for a in (p, u8, u16, u16.astype(">u2")):
            self.assertTrue(np.array_equal(ms.to_u8(a)[0], u8), a.dtype)
            self.assertTrue(np.allclose(ms.to_unit(a)[0], p, atol=1 / 255), a.dtype)
        f255, s = ms.to_unit(np.array([0.0, 127.5, 255.0], np.float32), "u8")
        self.assertEqual(s, "u8")
        self.assertTrue(np.allclose(f255, [0, 0.5, 1]))

    def test_every_uint8_value_survives_and_the_input_is_not_shared(self):
        a = np.arange(256, dtype=np.uint8)
        b, _ = ms.to_u8(a)
        self.assertTrue(np.array_equal(a, b))
        b[0] = 9
        self.assertEqual(int(a[0]), 0)
        self.assertTrue(np.array_equal(ms.to_u8(ms.to_unit(a)[0])[0], a))

    def test_nan_survives_to_unit_and_is_never_dropped_in_silence(self):
        a = np.array([np.nan, 0.5], np.float32)
        u, _ = ms.to_unit(a)
        self.assertTrue(np.isnan(u[0]))
        self.refused("1 of 2 values are NaN", ms.to_u8, a)
        self.assertEqual(ms.to_u8(a, nan=0)[0].tolist(), [0, 128])
        self.assertEqual(ms.to_u8(a, nan=7)[0].tolist(), [7, 128])
        self.refused("whole number", ms.to_u8, a, nan=300)

    def test_require_and_same_scale(self):
        ms.require(np.array([0, 200], np.uint8), "u8")
        self.refused("looks like", ms.require, np.array([0.0, 0.8], np.float32), "u8")
        self.refused("named scale", ms.require, np.array([0, 200], np.uint8), "auto")
        self.assertEqual(ms.same_scale([("a", np.zeros(2, np.uint8)), ("b", np.ones(2, np.uint8))]), "u8")
        self.refused("second", ms.same_scale,
                     [("first", np.zeros(2, np.uint8)), ("second", np.array([0.1, 0.9], np.float32))])


@unittest.skipIf(np is None, "numpy not installed")
class ToolsThatCutMapsTest(unittest.TestCase):
    """cubescore and predaudit cut at a fixed value; a map on another scale is refused by both."""

    def test_cubescore_refuses_an_unscaled_map(self):
        from kit import cubescore as cs
        fg, _ = cs.binarize_info(np.array([0.2, 0.7], np.float32), threshold=0.5)
        self.assertEqual(fg.tolist(), [False, True])
        for dtype in (np.float32, np.int32):
            with self.assertRaises(cs.CubeScoreError):
                cs.binarize_info(np.array([10, 200], dtype), threshold=0.5)
        fg, _ = cs.binarize_info(np.array([10.0, 200.0], np.float32), threshold=0.5, scale=255)
        self.assertEqual(fg.tolist(), [False, True])

    def test_predaudit_refuses_other_scales(self):
        from kit import predaudit
        ct = np.full((4, 4, 4), 100, np.uint8)
        for pred in (np.full((4, 4, 4), 0.9, np.float32), np.full((4, 4, 4), 200.0, np.float32),
                     np.full((4, 4, 4), 40000, np.uint16)):
            with self.assertRaises(predaudit.AuditError) as cm:
                predaudit.audit_block(ct, pred)
            self.assertIn("uint8", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
