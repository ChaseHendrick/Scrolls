"""kit/villacompat.py: the villa code #2440 removed.

The golden numbers below came from villa's own code at e2254ebe0 (vesuvius.tifxyz and
vesuvius.image_proc.intensity.normalization, numba's kernels run as plain Python) on 4 Nov 2026. When villa's
modules are importable (a villa before baf5e60), the copy is also compared with them directly.
"""
import importlib
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import numpy as np
    import tifffile  # noqa: F401
except ImportError:  # pragma: no cover
    np = None

from kit import villacompat as C


def villa(name):
    try:
        return importlib.import_module(name)
    except Exception:  # noqa: BLE001  any failure means villa's copy is not here to compare with
        return None


def surface():
    h, w = 9, 11
    u, v = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    x = 10 + 20 * u + 0.5 * v * v
    y = 5 + 20 * v + 0.25 * u * u
    z = 300 + 2 * u * v
    for a in (x, y, z):
        a[4, 7] = -1
    return x, y, z


def test_image():
    img = ((np.arange(5 * 6 * 7).reshape(5, 6, 7) * 37) % 101).astype(np.uint8)
    img[0, 0, :3] = 255
    return img


@unittest.skipIf(np is None, "numpy and tifffile are not installed")
class NormalizeRobust(unittest.TestCase):
    PICK = [0, 1, 2, 3, 50, 100, 209]

    def test_golden(self):
        out = C.normalize_robust(test_image())
        self.assertEqual(out.dtype, np.float32)
        np.testing.assert_allclose(out.ravel()[self.PICK],
                                   [5.040165, 5.040165, 5.040165, -1.07125, -0.489336, 0.357083, 0.171929], atol=1e-5)
        self.assertAlmostEqual(float(out.sum()), 11.5893, places=3)

    def test_golden_masked(self):
        m = (np.arange(42).reshape(6, 7) % 3) == 0
        out = C.normalize_robust(test_image(), mask=m, use_mask=True)
        np.testing.assert_allclose(out.ravel()[self.PICK], [2.591394, 148.05, 148.05, -1.133144, 32.0, 64.0, 57.0],
                                   atol=1e-4)

    def test_constant_and_no_alias(self):
        img = np.full((3, 3), 9.0)
        self.assertEqual(C.normalize_robust(img).tolist(), [[0.0] * 3] * 3)
        self.assertEqual(img[0, 0], 9.0)                      # the input is never changed in place

    def test_same_as_villa_when_installed(self):
        mod = villa("vesuvius.image_proc.intensity.normalization")
        if mod is None:
            self.skipTest("villa's vesuvius.image_proc is not importable (not installed, or past baf5e60)")
        rng = np.random.default_rng(0)
        for img in (test_image(), rng.normal(100, 30, (17, 32, 32)), np.zeros((4, 4))):
            np.testing.assert_array_equal(C.normalize_robust(img), mod.normalize_robust(img))


@unittest.skipIf(np is None, "numpy and tifffile are not installed")
class TifxyzSubset(unittest.TestCase):
    def test_full_resolution_golden(self):
        t = C.Tifxyz(*surface(), _scale=(0.25, 0.25), uuid="g").use_full_resolution()
        self.assertEqual(t.shape, (36, 44))
        X, Y, Z, V = t[0:36, 0:44]
        want = {(0, 0): (1, 10.0, 5.0, 300.0), (5, 6): (1, 40.7812, 30.5625, 303.75),
                (13, 9): (1, 60.2812, 71.2656, 314.625), (17, 30): (0, -1, -1, -1), (20, 21): (0, -1, -1, -1),
                (31, 41): (1, 242.0352, 186.7402, 457.506), (35, 43): (1, 242.6445, 190.5801, 460.8448)}
        for (r, c), (ok, x, y, z) in want.items():
            self.assertEqual(int(V[r, c]), ok, (r, c))
            np.testing.assert_allclose([X[r, c], Y[r, c], Z[r, c]], [x, y, z], atol=1e-3)
        self.assertEqual(int(V.sum()), 1328)
        nx, ny, nz = t.get_normals(0, 36, 0, 44)
        self.assertEqual(int(np.isfinite(nz).sum()), 1108)
        np.testing.assert_allclose([np.nansum(nx), np.nansum(ny), np.nansum(nz)], [286.4644, 265.0976, -814.117],
                                   atol=2e-3)

    def test_stored_normals_golden(self):
        nx, ny, nz = C.Tifxyz(*surface(), _scale=(0.25, 0.25)).compute_normals()
        self.assertEqual(int(np.isfinite(nz).sum()), 58)
        np.testing.assert_allclose([nx[3, 3], ny[3, 3], nz[3, 3]], [0.262253, 0.240989, -0.934424], atol=1e-6)

    def test_catmull_rom_is_exact_on_a_plane_and_needs_a_valid_kernel(self):
        u, v = np.meshgrid(np.arange(8, dtype=np.float32), np.arange(6, dtype=np.float32))
        data, mask = 3 * u - 2 * v + 1, np.ones((6, 8), bool)
        qy, qx = np.array([1.5, 2.25, 3.0]), np.array([1.5, 4.75, 2.0])
        np.testing.assert_allclose(C.catmull_rom(data, qy, qx, mask), 3 * qx - 2 * qy + 1, atol=1e-5)
        mask[3, 5] = False
        out = C.catmull_rom(data, np.array([2.5, 2.5, -0.1, 6.0]), np.array([4.5, 1.5, 1.0, 1.0]), mask)
        self.assertEqual(out[0], -1.0)                         # (3, 5) is in the 4 x 4 kernel
        self.assertNotEqual(out[1], -1.0)
        self.assertEqual(list(out[2:]), [-1.0, -1.0])          # off the grid

    def test_write_then_read(self):
        x, y, z = surface()
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "mesh"
            t = C.Tifxyz(x.copy(), y.copy(), z.copy(), _scale=(0.05, 0.05), uuid="m")
            C.write_tifxyz(out, t, compression=None)
            meta = json.loads((out / "meta.json").read_text())
            self.assertEqual(list(meta), ["uuid", "scale", "type", "format", "bbox"])
            self.assertEqual((meta["uuid"], meta["scale"], meta["format"]), ("m", [0.05, 0.05], "tifxyz"))
            self.assertEqual(meta["bbox"][0], [10.0, 5.0, 300.0])
            back = C.read_tifxyz(out)
            self.assertEqual((back.uuid, back._scale), ("m", (0.05, 0.05)))
            np.testing.assert_array_equal(back._z, z)
            self.assertFalse(back._valid_mask[4, 7])
            with self.assertRaises(FileExistsError):
                C.write_tifxyz(out, t, compression=None)
            out.chmod(0o755)
            t._x[0, 0] = 77
            C.write_tifxyz(out, t, compression=None, overwrite=True)      # replaced through a sibling folder
            self.assertEqual((C.read_tifxyz(out)._x[0, 0], out.stat().st_mode & 0o777), (77, 0o755))
            self.assertEqual([p.name for p in Path(d).iterdir()], ["mesh"])

    def test_overwrite_deletes_nobody_elses_files(self):
        x, y, z = surface()
        t = C.Tifxyz(x, y, z, _scale=(0.05, 0.05), uuid="m")
        with tempfile.TemporaryDirectory() as d:
            out = C.write_tifxyz(Path(d) / "mesh", t, compression=None)
            (out / "generations.tif").write_text("mine")                  # a channel VC3D wrote, or a person's notes
            before = {p.name: p.read_bytes() for p in out.iterdir()}
            with self.assertRaisesRegex(FileExistsError, "also holds generations.tif"):
                C.write_tifxyz(out, t, compression=None, overwrite=True)
            self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, before)
            (Path(d) / "file").write_text("mine")
            (Path(d) / "link").symlink_to(out)
            for name in ("file", "link"):
                with self.assertRaisesRegex(FileExistsError, "not a plain folder"):
                    C.write_tifxyz(Path(d) / name, t, compression=None, overwrite=True)
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["file", "link", "mesh"])

    def test_overwrite_wants_an_empty_folder_or_a_complete_surface(self):
        t = C.Tifxyz(*surface(), _scale=(0.05, 0.05), uuid="m")
        with tempfile.TemporaryDirectory() as d:
            mine = Path(d) / "mine"
            mine.mkdir()
            for files in ({"x.tif": "mine", "meta.json": "{}"}, {"meta.json": '{"format": "tifxyz"}'},
                          {"x.tif": "m", "y.tif": "m", "z.tif": "m", "meta.json": '{"format": "other"}'},
                          {"x.tif": "m", "y.tif": "m", "z.tif": "m"}):
                for p in mine.iterdir():
                    p.unlink()
                for name, text in files.items():
                    (mine / name).write_text(text)
                with self.assertRaisesRegex(FileExistsError, "not a complete tifxyz surface"):
                    C.write_tifxyz(mine, t, compression=None, overwrite=True)
                self.assertEqual({p.name: p.read_text() for p in mine.iterdir()}, files)
            empty = Path(d) / "empty"
            empty.mkdir()
            C.write_tifxyz(empty, t, compression=None, overwrite=True)
            self.assertEqual(sorted(p.name for p in empty.iterdir()), sorted(C.TIFXYZ_FILES))

    def test_a_first_write_that_fails_leaves_nothing(self):
        t = C.Tifxyz(*surface(), _scale=(0.05, 0.05), uuid="m")
        real, done = C._write_tiff, []

        def third_fails(path, *rest):
            done.append(path)
            if len(done) == 3:
                raise OSError("disk full")
            real(path, *rest)
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(C, "_write_tiff", third_fails), self.assertRaisesRegex(OSError, "disk full"):
                C.write_tifxyz(Path(d) / "mesh", t, compression=None)
            self.assertEqual(list(Path(d).iterdir()), [])
            here = os.getcwd()
            (Path(d) / "in").mkdir()
            os.chdir(Path(d) / "in")
            try:
                with self.assertRaisesRegex(FileExistsError, "the folder you are in"):
                    C.write_tifxyz(".", t, compression=None, overwrite=True)
            finally:
                os.chdir(here)
            self.assertEqual([p.name for p in Path(d).rglob("*")], ["in"])

    def test_a_file_that_was_cut_is_refused(self):
        big = [np.tile(np.arange(1, 257, dtype=np.float32), (256, 1)) + 10 * k for k in range(3)]
        t = C.Tifxyz(*big, _scale=(0.05, 0.05), uuid="m")
        with tempfile.TemporaryDirectory() as d:
            out = C.write_tifxyz(Path(d) / "mesh", t, compression=None, tile_size=64)
            np.testing.assert_array_equal(C.read_tifxyz(out)._y, big[1])                # control: whole
            for name in ("x.tif", "mask.tif"):
                raw = (out / name).read_bytes()
                (out / name).write_bytes(raw[:len(raw) * 6 // 10])
                with self.assertRaisesRegex(ValueError, f"{name} is cut short"):
                    C.read_tifxyz(out)
                (out / name).write_bytes(raw)

    def test_a_file_cut_before_its_index_is_refused(self):
        t = C.Tifxyz(*surface(), _scale=(0.05, 0.05), uuid="m")
        with tempfile.TemporaryDirectory() as d:
            out = C.write_tifxyz(Path(d) / "mesh", t, compression=None)
            for name in ("x.tif", "mask.tif"):
                raw = (out / name).read_bytes()
                at = struct.unpack("<I", raw[4:8])[0]                       # move the index to the end of the file
                size = 2 + 12 * struct.unpack("<H", raw[at:at + 2])[0]
                moved = raw[:4] + struct.pack("<I", len(raw)) + raw[8:] + raw[at:at + size] + bytes(4)
                (out / name).write_bytes(moved)
                np.testing.assert_array_equal(C.read_tifxyz(out)._z, t._z)  # control: whole
                (out / name).write_bytes(moved[:len(moved) // 2])
                with self.assertRaisesRegex(ValueError, f"{name} is cut short: it holds no image"):
                    C.read_tifxyz(out)
                (out / name).write_bytes(raw)

    def test_a_path_through_a_link_names_the_folder_the_system_names(self):
        t = C.Tifxyz(*surface(), _scale=(0.05, 0.05), uuid="m")
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "there" / "deep").mkdir(parents=True)
            (Path(d) / "jump").symlink_to(Path(d) / "there" / "deep")
            unnamed = C.write_tifxyz(Path(d) / "s", t, compression=None)
            named = C.write_tifxyz(Path(d) / "there" / "s", t, compression=None)
            t._x[0, 0] = 77
            C.write_tifxyz(Path(d) / "jump" / ".." / "s", t, compression=None, overwrite=True)      # there/s, not s
            self.assertEqual((C.read_tifxyz(unnamed)._x[0, 0], C.read_tifxyz(named)._x[0, 0]), (10, 77))

    def test_a_failed_overwrite_keeps_the_old_surface(self):
        t = C.Tifxyz(*surface(), _scale=(0.05, 0.05), uuid="m")
        with tempfile.TemporaryDirectory() as d:
            out = C.write_tifxyz(Path(d) / "mesh", t, compression=None)
            before = {p.name: p.read_bytes() for p in out.iterdir()}
            real = C.os.rename

            def second_fails(a, b, calls=[]):
                calls.append(1)
                if len(calls) == 2:
                    raise OSError("disk full")
                real(a, b)
            for broken in (mock.patch.object(C, "_write_tiff", side_effect=OSError("disk full")),
                           mock.patch.object(C.os, "rename", side_effect=second_fails)):
                with broken, self.assertRaisesRegex(OSError, "disk full"):
                    C.write_tifxyz(out, t, compression=None, overwrite=True)
                self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, before)
                self.assertEqual([p.name for p in Path(d).iterdir()], ["mesh"])

    def test_same_as_villa_when_installed(self):
        mod = villa("vesuvius.tifxyz")
        if mod is None:
            self.skipTest("villa's vesuvius.tifxyz is not importable (not installed, or past baf5e60)")
        x, y, z = surface()
        a = mod.Tifxyz(_x=x.copy(), _y=y.copy(), _z=z.copy(), _scale=(0.25, 0.25)).use_full_resolution()
        b = C.Tifxyz(x.copy(), y.copy(), z.copy(), _scale=(0.25, 0.25)).use_full_resolution()
        self.assertEqual(a.shape, b.shape)
        for p, q in zip(a[0:36, 0:44], b[0:36, 0:44]):
            np.testing.assert_allclose(p, q, rtol=1e-6, atol=1e-4)
        for p, q in zip(a.get_normals(0, 36, 0, 44), b.get_normals(0, 36, 0, 44)):
            np.testing.assert_allclose(p, q, rtol=1e-5, atol=1e-5)


if __name__ == "__main__":
    unittest.main()
