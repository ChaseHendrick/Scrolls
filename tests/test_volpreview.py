"""kit.volpreview: slices, sweeps, projections, orbits, overlays and comparisons of a volume.

Ported from the pytest tests of vesuvius.preview (villa fork branch qol-oct24), on small local OME-Zarrs.
"""

import math
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    import zarr
    from PIL import Image
    from kit import volpreview as pv
except ImportError:  # pragma: no cover
    np = None


def _ome(tmp, data, name="vol.zarr", levels=2):
    """A small OME-Zarr group with a 2x pyramid, like the published volumes."""
    path = str(Path(tmp) / name)
    root = zarr.open_group(path, mode="w")
    level = data
    for i in range(levels):
        arr = root.create_array(str(i), shape=level.shape, chunks=(8, 8, 8), dtype=level.dtype)
        arr[...] = level
        level = level[::2, ::2, ::2]
    root.attrs["multiscales"] = [{
        "version": "0.4",
        "axes": [{"name": a, "type": "space"} for a in "zyx"],
        "datasets": [{"path": str(i), "coordinateTransformations": [
            {"type": "scale", "scale": [2.0 ** i] * 3}]} for i in range(levels)],
    }]
    return path


def _ramp(shape=(16, 32, 24)):
    z, y, x = np.indices(shape)
    return (z * 8 + y * 2 + x).astype(np.uint8)


@unittest.skipIf(np is None, "needs numpy, zarr and Pillow")
class VolPreviewTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_parse_crop_fills_missing_bounds_and_checks_ranges(self):
        self.assertEqual(pv.parse_crop(None, (10, 20, 30)), [(0, 10), (0, 20), (0, 30)])
        self.assertEqual(pv.parse_crop("2:4,:,5:", (10, 20, 30)), [(2, 4), (0, 20), (5, 30)])
        with self.assertRaisesRegex(SystemExit, "three ranges"):
            pv.parse_crop("1:2,3:4", (10, 20, 30))
        with self.assertRaisesRegex(SystemExit, "outside"):
            pv.parse_crop("0:11,:,:", (10, 20, 30))

    def test_pick_level_takes_the_finest_level_that_fits(self):
        source = pv.Source("s", [np.zeros((64, 512, 512)), np.zeros((32, 256, 256)), np.zeros((16, 128, 128))])
        crop = [(0, 64), (0, 512), (0, 512)]
        self.assertEqual(pv.pick_level(source, crop, 1024), 0)
        self.assertEqual(pv.pick_level(source, crop, 256), 1)
        self.assertEqual(pv.pick_level(source, crop, 10), 2)
        # A thin crop drawn along z only counts its y and x sides.
        self.assertEqual(pv.pick_level(source, [(0, 64), (0, 200), (0, 200)], 256, axis=0), 0)

    def test_contrast_leaves_the_zero_background_out(self):
        img = np.zeros((100, 100), dtype=np.uint8)
        img[:, 50:] = np.linspace(100, 200, 50, dtype=np.uint8)
        lo, hi = pv.contrast([img])
        self.assertTrue(lo >= 100 and hi <= 200)
        self.assertEqual(pv.contrast([img], (0, 10)), (0.0, 10.0))

    def test_orbit_keeps_a_central_voxel_in_the_middle_at_every_angle(self):
        block = np.zeros((4, 21, 21), dtype=np.uint8)
        block[:, 10, 10] = 255
        for angle in np.linspace(0, math.pi, 7):
            out = pv.orbit_projection(block, angle, "max")
            self.assertEqual(out.shape[0], 4)
            self.assertLessEqual(abs(int(out[0].argmax()) - (out.shape[1] - 1) / 2), 1)
            self.assertTrue((pv.orbit_projection(block, angle, "mean") <= out).all())

    def test_slice_png_matches_the_volume(self):
        data = _ramp()
        src = _ome(self.tmp, data)
        out = self.tmp / "z.png"
        self.assertEqual(pv.main([src, "-o", str(out), "--at", "5", "--range", "0", "255", "--no-labels"]), 0)
        img = np.asarray(Image.open(out))
        np.testing.assert_array_equal(img, pv.to_u8(data[5], 0, 255))

    def test_views_sweep_and_compare(self):
        src = _ome(self.tmp, _ramp())
        three = self.tmp / "three.png"
        pv.main([src, "-o", str(three), "--views", "zyx", "--no-labels"])
        # z (32x24), y (16x24) and x (16x32) panels side by side with 6 px gaps.
        self.assertEqual(Image.open(three).size, (24 + 6 + 24 + 6 + 32, 32))
        sweep = self.tmp / "sweep.gif"
        pv.main([src, "-o", str(sweep), "--sweep", "5"])
        self.assertEqual(Image.open(sweep).n_frames, 5)
        other = _ome(self.tmp, 255 - _ramp(), name="other.zarr")
        both = self.tmp / "both.png"
        pv.main([src, other, "-o", str(both), "--no-labels"])
        self.assertEqual(Image.open(both).size, (24 + 6 + 24, 32))

    def test_mip_and_orbit(self):
        data = np.zeros((8, 16, 16), dtype=np.uint8)
        data[3, 4, 5] = 200
        src = _ome(self.tmp, data, levels=1)
        mip = self.tmp / "mip.png"
        pv.main([src, "-o", str(mip), "--mip", "--range", "0", "200", "--no-labels"])
        img = np.asarray(Image.open(mip))
        self.assertTrue(img[4, 5] == 255 and img.sum() == 255)
        orbit = self.tmp / "orbit.gif"
        pv.main([src, "-o", str(orbit), "--orbit", "6", "--project", "mean"])
        self.assertEqual(Image.open(orbit).n_frames, 6)

    def test_overlay_draws_the_mask_in_red(self):
        data = np.full((8, 16, 16), 100, dtype=np.uint8)
        mask = np.zeros_like(data)
        mask[:, :8] = 1
        src = _ome(self.tmp, data, levels=1)
        msk = _ome(self.tmp, mask, name="mask.zarr", levels=1)
        out = self.tmp / "overlay.png"
        pv.main([src, "-o", str(out), "--overlay", msk, "--no-labels"])
        img = np.asarray(Image.open(out).convert("RGB")).astype(int)
        self.assertGreater(img[2, 2, 0], img[2, 2, 1])  # masked: red
        self.assertEqual(img[12, 2, 0], img[12, 2, 1])  # unmasked: gray

    def test_overlay_of_another_shape_is_refused(self):
        src = _ome(self.tmp, _ramp(), levels=1)
        msk = _ome(self.tmp, np.zeros((4, 4, 4), np.uint8), name="mask.zarr", levels=1)
        with self.assertRaisesRegex(SystemExit, "unlike every input"):
            pv.main([src, "-o", str(self.tmp / "x.png"), "--overlay", msk])

    def test_several_frames_need_a_gif(self):
        src = _ome(self.tmp, _ramp(), levels=1)
        with self.assertRaisesRegex(SystemExit, "gif"):
            pv.main([src, "-o", str(self.tmp / "x.png"), "--sweep", "3"])

    def test_options_reject_unknown_names(self):
        with self.assertRaisesRegex(TypeError, "colour"):
            pv.options(colour="red")

    def test_a_missing_input_is_refused(self):
        with self.assertRaises(SystemExit):
            pv.main([str(self.tmp / "nothing.zarr"), "-o", str(self.tmp / "x.png")])

    def test_kit_cli_runs_it(self):
        from kit import cli
        src = _ome(self.tmp, _ramp(), levels=1)
        out = self.tmp / "cli.png"
        args = cli.build_parser().parse_args(["volpreview", src, "-o", str(out), "--no-labels"])
        self.assertEqual(args.func(args), 0)
        self.assertEqual(Image.open(out).size, (24, 32))


if __name__ == "__main__":
    unittest.main()
