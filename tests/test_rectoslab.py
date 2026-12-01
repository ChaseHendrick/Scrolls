import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    import scipy  # noqa: F401
    from PIL import Image  # noqa: F401
    from kit import rectoslab as S
    from kit import cropsurf as C
    HAVE = True
except ImportError:  # the core kit is standard library only
    HAVE = False


def ring_samples(R=60.0, center=(-40.0, 30.0), z=(0, 40), arcs=((0.0, 0.3), (0.29, 0.6)), value=None):
    """Patches on one cylinder (axis parallel to z) with outward normals: one per arc range, touching."""
    out = []
    for a0, a1 in arcs:
        zz, th = np.meshgrid(np.arange(*z, 0.5), np.arange(a0, a1, 0.25 / R), indexing="ij")
        y = center[0] + R * np.cos(th)
        x = center[1] + R * np.sin(th)
        pts = np.stack([zz, y, x], -1).reshape(-1, 3)
        nrm = np.stack([np.zeros_like(th), np.cos(th), np.sin(th)], -1).reshape(-1, 3)
        val = (value(zz, th) if value else np.full(zz.shape, 0.5)).reshape(-1).astype(np.float32)
        n = nrm.mean(0)
        out.append({"pts": pts, "nrm": nrm, "val": val, "n": n / np.linalg.norm(n)})
    return out


@unittest.skipUnless(HAVE, "needs numpy, scipy and Pillow")
class TestStitch(unittest.TestCase):
    def test_axis_center(self):
        s = ring_samples(arcs=((0.0, 0.8),))
        c, zshare = S.axis_center(s)
        np.testing.assert_allclose(c, (-40.0, 30.0), atol=0.5)
        self.assertLess(zshare, 0.05)

    def test_touching_patches_join_and_sheets_stay_apart(self):
        a = ring_samples(R=60.0)
        b = ring_samples(R=72.0)
        allp = a + b
        for s in allp:
            s["r"] = float(np.median(np.hypot(s["pts"][:, 1] + 40, s["pts"][:, 2] - 30)))
        g = S.join(allp, pitch=12.0)
        self.assertEqual(sorted(sorted(x) for x in g), [[0, 1], [2, 3]])

    def test_unwrap_keeps_arc_length(self):
        s = ring_samples(R=60.0, arcs=((0.0, 0.5),), value=lambda zz, th: (th > 0.25).astype(float))
        img, rec = S.unwrap(s, [0], np.array([-40.0, 30.0]), px_vox=1.0)
        self.assertEqual(rec["layout"], "cylinder")
        self.assertAlmostEqual(rec["radius_vox"], 60.0, places=3)
        self.assertAlmostEqual(img.shape[1], 30, delta=2)        # 0.5 rad x 60 voxels
        self.assertEqual(img.shape[0], 40)
        self.assertGreater(np.nanmean(img[:, -5:]), 0.9)          # ink on the far half, left to right
        self.assertLess(np.nanmean(img[:, :5]), 0.1)
        m, _ = S.unwrap(s, [0], np.array([-40.0, 30.0]), px_vox=1.0, mirror=True)
        self.assertGreater(np.nanmean(m[:, :5]), 0.9)

    def test_plane_layout_without_center(self):
        s = ring_samples(arcs=((0.0, 0.3),))
        img, rec = S.unwrap(s, [0], None, px_vox=1.0)
        self.assertEqual(rec["layout"], "plane")
        self.assertTrue(np.isfinite(img).any())

    def test_slab_values_max_and_nan(self):
        class Src:
            def values(self, zyx):
                v = np.where(zyx[..., 0] > 1.5, 0.8, 0.1).astype(np.float32)
                v[zyx[..., 1] > 5] = np.nan
                return v
        pts = np.array([[0.0, 0, 0], [0.0, 9, 0]])
        nrm = np.array([[1.0, 0, 0], [1.0, 0, 0]])
        v = S.slab_values(Src(), pts, nrm, face=0.0, half=2.0)
        self.assertAlmostEqual(float(v[0]), 0.8, places=5)
        self.assertTrue(np.isnan(v[1]))

    def test_infinite_volume_refused(self):
        class Src:
            def values(self, zyx):
                return np.full(zyx.shape[:-1], np.inf, np.float32)
        with self.assertRaises(ValueError):
            S.slab_values(Src(), np.zeros((2, 3)), np.ones((2, 3)))


@unittest.skipUnless(HAVE, "needs numpy, scipy and Pillow")
class TestSynth(unittest.TestCase):
    def test_synthetic_crop_ink_on_inked_sheets_only(self):
        ct, truth, _ev, _rad, pitch = C.synth(96, 0)
        P = S.crop_patches(ct, 8.64)
        self.assertGreater(len(P), 4)
        samples = S.patch_samples(P, (0, 0, 0), S.ArraySource(truth.astype(np.float32)))
        with tempfile.TemporaryDirectory() as d:
            idx = S.render_window(samples, d, 8.64, pitch=pitch, crop_edge=96)
            self.assertTrue((Path(d) / "contact.png").exists())
            self.assertEqual(json.loads((Path(d) / "index.json").read_text())["schema"], S.SCHEMA)
            c = idx["axis"]["center_yx"]
            self.assertIsNotNone(c)
            self.assertLess(abs(c[1] - 48.0), 10.0)               # synth's axis sits at x = edge / 2
            big = [t for t in idx["tiles"] if t["points"] > 3000]
            self.assertGreater(len(big), 3)
            means = sorted(t["mean"] for t in big)
            self.assertEqual(means[0], 0.0)                         # sheets with no ink stay dark
            self.assertGreater(means[-1], 0.02)                     # inked sheets show strokes
            radii = sorted(t["radius_vox"] for t in big)
            gaps = np.diff(radii)
            self.assertTrue(((gaps > pitch * 0.6) | (gaps < 1.0)).all())


@unittest.skipUnless(HAVE, "needs numpy, scipy and Pillow")
class TestSources(unittest.TestCase):
    def test_array_source_origin_scale_and_outside(self):
        a = np.zeros((4, 4, 4), np.uint8)
        a[1, 2, 3] = 255
        src = S.ArraySource(a, origin=(10, 0, 0))
        v = src.values(np.array([[11.2, 2.0, 2.9], [0.0, 0.0, 0.0], [10.0, 0.0, 0.0]]))
        self.assertAlmostEqual(float(v[0]), 1.0)
        self.assertTrue(np.isnan(v[1]))                             # outside the array
        self.assertEqual(float(v[2]), 0.0)

    def test_unit_range(self):
        a = np.arange(1000, dtype=np.float32).reshape(10, 10, 10)
        u = S.unit_range(a)
        self.assertEqual(float(u.min()), 0.0)
        self.assertEqual(float(u.max()), 1.0)


@unittest.skipUnless(HAVE, "needs numpy, scipy and Pillow")
class TestReserveGate(unittest.TestCase):
    BOX = ((0, 64), (0, 64), (0, 64))

    def test_refused_before_any_read(self):
        opened = []
        for verdict in ("REFUSED", "MARGIN", "UNKNOWN"):
            with tempfile.TemporaryDirectory() as d, self.assertRaises(S.Refused):
                S.run_window("https://example.org/x.zarr/0", np.zeros((64, 64, 64)), self.BOX, 9.0, d, edge=64,
                             check=lambda url, box, v=verdict: {"verdict": v, "reason": "test"},
                             opener=lambda url: opened.append(url))
        self.assertEqual(opened, [])

    def test_unknown_url_is_refused_by_the_real_check(self):
        with self.assertRaises(S.Refused):
            S.cleared("https://example.org/no-id.zarr/0", self.BOX)

    def test_reserved_third_is_refused_by_the_real_check(self):
        from kit import ink3dreserve as R
        vid = R.LISTED["PHerc1447"]
        url = f"https://vesuvius-challenge-open-data.s3.amazonaws.com/PHerc1447/volumes/{vid}.zarr/0"
        v = R.check(url, ((10 ** 6, 10 ** 6 + 64), (0, 64), (0, 64)))
        self.assertNotEqual(v["verdict"], "OK")
        with self.assertRaises(S.Refused):
            S.cleared(url, ((10 ** 6, 10 ** 6 + 64), (0, 64), (0, 64)))

    def test_cleared_window_reads_and_writes(self):
        ct, truth, _ev, _rad, _pitch = C.synth(64, 1)
        with tempfile.TemporaryDirectory() as d:
            idx = S.run_window("local", truth.astype(np.float32), self.BOX, 9.0, d, edge=64,
                               check=lambda url, box: {"verdict": "OK", "reason": "test"}, opener=lambda url: ct)
            self.assertEqual(idx["reserve_check"], "OK")
            self.assertEqual(len(idx["crops"]), 1)
            self.assertTrue((Path(d) / "index.json").exists())


@unittest.skipUnless(HAVE, "needs numpy, scipy and Pillow")
class TestCli(unittest.TestCase):
    def test_crop_command_and_rerun(self):
        ct, truth, _ev, _rad, _pitch = C.synth(64, 2)
        with tempfile.TemporaryDirectory() as d:
            np.save(Path(d) / "ct.npy", ct)
            np.save(Path(d) / "ink.npy", truth.astype(np.uint8))
            args = ["crop", "--ct", f"{d}/ct.npy", "--ink", f"{d}/ink.npy", "--voxel-um", "9", "--out", f"{d}/o"]
            self.assertEqual(S.main(args), 0)
            self.assertEqual(S.main(args), 0)
            idx = json.loads((Path(d) / "o" / "index.json").read_text())
            self.assertEqual(len(list((Path(d) / "o" / "tiles").glob("sheet???.png"))), idx["sheets"])
            self.assertIn("Not a reading", idx["note"])

    def test_inf_ink_exits_1(self):
        with tempfile.TemporaryDirectory() as d:
            np.save(Path(d) / "ct.npy", np.zeros((32, 32, 32), np.uint8))
            np.save(Path(d) / "ink.npy", np.full((32, 32, 32), np.inf, np.float32))
            self.assertEqual(S.main(["crop", "--ct", f"{d}/ct.npy", "--ink", f"{d}/ink.npy", "--voxel-um", "9",
                                     "--out", f"{d}/o"]), 1)


if __name__ == "__main__":
    unittest.main()
