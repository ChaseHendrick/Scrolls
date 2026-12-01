import json
import unittest

try:
    import numpy as np
    import scipy  # noqa: F401
    from kit import cropsurf as C
    HAVE = True
except ImportError:  # the core kit is standard library only
    HAVE = False


@unittest.skipUnless(HAVE, "needs numpy and scipy")
class TestCropSurf(unittest.TestCase):
    def test_crop_limit(self):
        C.check_crop((256, 256, 256), 9.0)
        with self.assertRaises(ValueError):
            C.check_crop((300, 64, 64), 9.0)                         # 2.7 mm

    def test_flat_sheet_normal_and_patch(self):
        z, y, x = np.meshgrid(np.arange(48), np.arange(48), np.arange(48), indexing="ij")
        ct = (25 + 140 * np.exp(-((y - 24.0) / 1.3) ** 2)).astype(np.uint8)
        p = C.Params(box=0)
        prob, nrm = C.surface_hessian(ct, p)
        self.assertGreater(abs(float(nrm[1, 24, 24, 24])), 0.99)    # normal along y
        rm = C.ridge(prob, nrm, p)
        self.assertTrue(rm[10:38, 24, 10:38].all())
        self.assertFalse(rm[:, 20].any())
        P = C.crop_patches(ct, 9.0, p)
        self.assertEqual(len(P), 1)
        np.testing.assert_allclose(P[0]["zyx"][P[0]["ok"]][:, 1], 24.0, atol=0.3)

    def test_touching_sheets_with_crossing_normals_stay_apart(self):
        rm = np.zeros((20, 20, 20), bool)
        rm[:, 10, :] = True                                          # sheet 1, normal y
        rm[:, :, 10] = True                                          # sheet 2, normal x, crossing it
        nrm = np.zeros((3, 20, 20, 20), np.float32)
        nrm[1][:, 10, :] = 1
        nrm[2][:, :, 10] = 1
        nrm[2][:, 10, 10] = 0                                        # the crossing line belongs to sheet 1
        lab, k = C.sheets(rm, nrm, C.Params(min_comp=50))
        self.assertEqual(k, 3)                                       # sheet 1, and sheet 2 cut in two by it
        self.assertEqual(np.unique(lab[:, 10, :]).tolist(), [lab[0, 10, 0]])  # sheet 1 is one label
        self.assertNotIn(lab[0, 10, 0], (lab[0, 5, 10], lab[0, 15, 10], 0))

    def test_starts_cover(self):
        self.assertEqual(C.starts(0, 600, 256, 192), [0, 192, 344])
        self.assertEqual(C.starts(0, 256, 256, 192), [0])

    def test_synthetic_normals_follow_the_sheets(self):
        ct, truth, ev, radial, pitch = C.synth(64, 0)
        self.assertTrue(truth.any() and (truth <= ev).all())
        P = C.crop_patches(ct, 9.0)
        s = C.summary(P, radial)
        self.assertGreater(s["patches"], 2)
        self.assertGreater(s["normal_radial_agreement"], 0.95)

    def test_cli(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(C.main(["synth", "--edge", "48"]), 0)
        self.assertIn("patches", json.loads(buf.getvalue()))


if __name__ == "__main__":
    unittest.main()
