"""kit.tifxyzrescale: meta.json scale from the measured per-axis grid step."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

try:
    import numpy as np
    import tifffile
except ImportError:  # pragma: no cover - the map tools' optional dependencies
    np = None

from kit import tifxyzrescale as R


def grid(H=9, W=13, step_c=17.8, step_r=22.5, x0=100.0):
    """A flat anisotropic grid: columns step_c voxels apart along y, rows step_r apart along z."""
    i, j = np.meshgrid(np.arange(H, dtype=float), np.arange(W, dtype=float), indexing="ij")
    return np.full((H, W), x0), 50.0 + step_c * j, 30.0 + step_r * i


def write_mesh(folder, x, y, z, meta):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for c, a in zip("xyz", (x, y, z)):
        tifffile.imwrite(str(folder / f"{c}.tif"), np.asarray(a, np.float32))
    (folder / "meta.json").write_text(json.dumps(meta, indent=1))
    return folder


@unittest.skipIf(np is None, "numpy and tifffile are needed")
class RescaleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_anisotropic_grid_gets_per_axis_scale(self):
        x, y, z = grid()
        new, rec = R.rescaled_meta({"scale": [0.05, 0.05], "format": "tifxyz"}, x, y, z)
        self.assertEqual(rec["status"], "rescaled")
        self.assertAlmostEqual(new["scale"][0], 1 / 17.8, places=6)      # columns
        self.assertAlmostEqual(new["scale"][1], 1 / 22.5, places=6)      # rows
        self.assertEqual(new["scale_nominal"], [0.05, 0.05])
        self.assertEqual(new["scale_rescaled"]["declared"], [0.05, 0.05])
        self.assertEqual(new["scale_rescaled"]["measured_step_voxels"], [17.8, 22.5])
        self.assertEqual(new["format"], "tifxyz")
        self.assertEqual(rec["deviation"], [round(17.8 * 0.05 - 1, 4), round(22.5 * 0.05 - 1, 4)])

    def test_invalid_vertices_are_ignored(self):
        x, y, z = grid()
        y[2, 3] = 1e6                                    # a far outlier, then marked invalid in three ways
        x[2, 3] = y[2, 3] = z[2, 3] = -1.0
        x[5, :4] = -1.0
        z[7, 9] = np.nan
        st = R.median_steps(x, y, z)
        self.assertAlmostEqual(st["cols"]["step_vox"], 17.8, places=6)
        self.assertAlmostEqual(st["rows"]["step_vox"], 22.5, places=6)
        self.assertLess(st["cols"]["pairs"], 9 * 12)
        self.assertLess(st["rows"]["pairs"], 8 * 13)

    def test_nominal_view_restores_the_built_scale(self):
        T = R
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "src" / "w10" / "mesh"
            write_mesh(src, *grid(), {"scale": [0.05, 0.05], "type": "seg"})
            T.rescale_folder(src)
            measured = json.loads((src / "meta.json").read_text())["scale"]
            self.assertNotAlmostEqual(measured[0], 0.05)
            out = Path(d) / "view"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(T.main([str(Path(d) / "src"), "--nominal-view", str(out)]), 0)
            view = json.loads((out / "w10" / "mesh" / "meta.json").read_text())
            self.assertEqual(view["scale"], [0.05, 0.05])
            self.assertEqual(json.loads((src / "meta.json").read_text())["scale"], measured)
            self.assertTrue((out / "w10" / "mesh" / "x.tif").is_file())

    def test_negative_coordinates_at_the_cutoff_are_holes(self):
        import numpy as np
        from kit import tifxyzrescale as T
        x = np.array([[0.0, -0.5, -0.6, 3.0]])
        y = np.zeros_like(x)
        z = np.zeros_like(x)
        self.assertEqual(T.valid_of(x, y, z).tolist(), [[True, False, False, True]])

    def test_column_edges_between_windings_are_not_counted(self):
        x, y, z = grid(W=12)
        y[:, 6:] += 400.0                                # the next winding, far away
        meta = {"winding_column_ranges": [[0, 6], [6, 12]]}
        self.assertEqual(R.median_steps(x, y, z, meta)["cols"]["pairs"], 9 * 10)
        self.assertEqual(R.median_steps(x, y, z)["cols"]["pairs"], 9 * 11)

    def test_folder_rescale_is_idempotent_and_keeps_vertices(self):
        x, y, z = grid()
        f = write_mesh(self.root / "w10" / "mesh", x, y, z, {"scale": [0.05, 0.05], "voxel_size_um": 7.91})
        tifs = {c: (f / f"{c}.tif").read_bytes() for c in "xyz"}
        r1 = R.rescale_folder(f)
        self.assertEqual(r1["status"], "rescaled")
        m1 = (f / "meta.json").read_text()
        r2 = R.rescale_folder(f)
        self.assertEqual(r2["status"], "unchanged")
        self.assertEqual((f / "meta.json").read_text(), m1)
        meta = json.loads(m1)
        self.assertEqual(meta["scale_nominal"], [0.05, 0.05])
        self.assertEqual(meta["scale_rescaled"]["declared"], [0.05, 0.05])
        self.assertEqual(meta["scale_rescaled"]["by"], R.BY)
        self.assertEqual(meta["voxel_size_um"], 7.91)
        self.assertEqual({c: (f / f"{c}.tif").read_bytes() for c in "xyz"}, tifs)
        self.assertEqual(R.nominal_scale(meta), [0.05, 0.05])
        self.assertEqual(sorted(p.name for p in f.iterdir()), ["meta.json", "x.tif", "y.tif", "z.tif"])

    def test_without_declared_scale_is_idempotent(self):
        x, y, z = grid()
        f = write_mesh(self.root / "m", x, y, z, {})
        self.assertEqual(R.rescale_folder(f)["status"], "rescaled")
        self.assertNotIn("scale_nominal", json.loads((f / "meta.json").read_text()))
        self.assertEqual(R.rescale_folder(f)["status"], "unchanged")

    def test_rescale_record_counts_as_nominal(self):
        meta = {"scale": [0.06, 0.04], "scale_rescaled": {"declared": [0.05, 0.05]}}
        self.assertEqual(R.nominal_scale(meta), [0.05, 0.05])
        self.assertEqual(R.nominal_scale({"scale": [0.05, 0.05]}), [0.05, 0.05])
        self.assertIsNone(R.nominal_scale({}))

    def test_dry_run_writes_nothing(self):
        x, y, z = grid()
        f = write_mesh(self.root / "a" / "w1" / "mesh", x, y, z, {"scale": [0.05, 0.05]})
        write_mesh(self.root / "a" / "w2" / "mesh", *grid(step_c=20.0, step_r=20.0), {"scale": [0.05, 0.05]})
        before = (f / "meta.json").read_bytes()
        out = io.StringIO()
        with redirect_stdout(out):
            code = R.main([str(self.root / "a"), "--dry-run", "--json"])
        self.assertEqual(code, 0)
        rec = json.loads(out.getvalue())
        self.assertEqual(rec["counts"], {"would-rescale": 1, "unchanged": 1})
        self.assertEqual((f / "meta.json").read_bytes(), before)
        self.assertEqual(sorted(p.name for p in f.iterdir()), ["meta.json", "x.tif", "y.tif", "z.tif"])

    def test_all_invalid_mesh_is_left_alone(self):
        x, y, z = (np.full((4, 5), -1.0) for _ in range(3))
        f = write_mesh(self.root / "empty", x, y, z, {"scale": [0.05, 0.05]})
        before = (f / "meta.json").read_bytes()
        self.assertEqual(R.rescale_folder(f)["status"], "unmeasured")
        self.assertEqual((f / "meta.json").read_bytes(), before)

    def test_cli_through_kit_and_missing_path(self):
        from kit import cli
        x, y, z = grid()
        f = write_mesh(self.root / "m", x, y, z, {"scale": [0.05, 0.05]})
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["tifxyzrescale", str(f), "--json"]), 0)
        self.assertEqual(json.loads(out.getvalue())["counts"], {"rescaled": 1})
        with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(R.main([str(self.root / "nothing-here")]), 2)

    def test_broken_meta_is_one_error_row(self):
        good = write_mesh(self.root / "a", *grid(), {"scale": [0.05, 0.05]})
        write_mesh(self.root / "b", *grid(), {"scale": 0.05})            # not a pair
        write_mesh(self.root / "c", *grid(), [1, 2])                     # not an object
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(R.main([str(self.root), "--json"]), 1)
        self.assertEqual(json.loads(out.getvalue())["counts"], {"rescaled": 1, "error": 2})
        self.assertIn("scale_nominal", json.loads((good / "meta.json").read_text()))

    def test_a_scale_that_is_not_two_numbers_is_an_error_row(self):
        # one number used to end in an IndexError that stopped the whole batch
        good = write_mesh(self.root / "z", *grid(), {"scale": [0.05, 0.05]})
        bad = ([0.05], [0.05, 0.05, 1.0], [0, 0], [float("nan"), 0.05], "ab", [True, 0.05])
        for i, s in enumerate(bad):
            write_mesh(self.root / f"b{i}", *grid(), {"scale": s})
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(R.main([str(self.root), "--json"]), 1)
        rec = json.loads(out.getvalue())
        self.assertEqual(rec["counts"], {"rescaled": 1, "error": len(bad)})
        self.assertIn("is not two positive numbers", rec["meshes"][0]["error"])
        self.assertIn("scale_nominal", json.loads((good / "meta.json").read_text()))

    def test_nominal_view_never_writes_into_a_folder_in_use(self):
        src = write_mesh(self.root / "src" / "a", *grid(), {"scale": [0.05, 0.05]})
        write_mesh(self.root / "src" / "b", *grid(), {"scale": [0.05, 0.05]})
        other = write_mesh(self.root / "mine" / "b", *grid(x0=7.0), {"scale": [0.1, 0.1], "note": "mine"})
        (self.root / "link").symlink_to(other)
        (self.root / "file").write_text("text")
        (self.root / "dangling").symlink_to(self.root / "nowhere")

        def state():
            return {str(p): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        before = state()
        cases = [(src, other), (src, self.root / "link"), (self.root / "src", self.root / "mine"),
                 (src, self.root / "src"), (src, self.root / "file"), (src, self.root / "dangling")]
        for path, out in cases:
            with mock.patch("sys.stderr", io.StringIO()) as err:
                self.assertEqual(R.main([str(path), "--nominal-view", str(out)]), 1, out)
            self.assertIn("exists and is not an empty folder", err.getvalue())
            self.assertEqual(state(), before, out)
        # a broken mesh is found before the good one is copied
        write_mesh(self.root / "src" / "c", *grid(), {"scale": [0.05]})
        with mock.patch("sys.stderr", io.StringIO()) as err:
            self.assertEqual(R.main([str(self.root / "src"), "--nominal-view", str(self.root / "new")]), 1)
        self.assertIn(f"{self.root / 'src' / 'c'}: meta.json scale [0.05] is not two", err.getvalue())
        self.assertFalse((self.root / "new").exists())

    def test_nominal_view_inside_its_source_is_refused(self):
        f = write_mesh(self.root / "m", *grid(), {"scale": [0.05, 0.05]})
        before = (f / "meta.json").read_bytes()
        with mock.patch("sys.stderr", io.StringIO()) as err:
            self.assertEqual(R.main([str(f), "--nominal-view", str(f)]), 1)
            self.assertEqual(R.main([str(self.root), "--nominal-view", str(self.root / "view")]), 1)
        self.assertIn("must lie outside", err.getvalue())
        self.assertEqual((f / "meta.json").read_bytes(), before)
        self.assertFalse((self.root / "view").exists())


if __name__ == "__main__":
    unittest.main()
