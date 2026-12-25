"""kit.windstack on synthetic stacks: ordered, coincident, out of order and partial windings, and its command.
Nothing of any scroll is read."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

try:
    import tifffile
except ImportError:
    tifffile = None

from kit import windstack as ws


def ring(r, z0=0.0, z1=200.0, a0=0.0, a1=360.0, cx=500.0, cy=500.0, n=720, dz=10.0, wobble=0.0, seed=0):
    rng = np.random.default_rng(seed)
    th = np.radians(np.linspace(a0, a1, n, endpoint=False))
    pts = []
    for z in np.arange(z0, z1, dz):
        rr = r + wobble * rng.standard_normal(len(th))
        pts.append(np.stack([cx + rr * np.cos(th), cy + rr * np.sin(th), np.full(len(th), z)], axis=1))
    return np.concatenate(pts)


AXIS = [[0.0, 500.0, 500.0], [200.0, 500.0, 500.0]]
BANDS = [(0.0, 200.0)]


@unittest.skipIf(np is None, "needs numpy")
class WindStack(unittest.TestCase):
    def bins(self, radii, arcs=None):
        arcs = arcs or {}
        return {f"turn{i}": ws.radial_bins(ring(r, **arcs.get(i, {})), AXIS, BANDS) for i, r in enumerate(radii)}

    def test_ordered_stack_passes(self):
        b = self.bins([100, 118, 136, 154])
        rec = ws.audit(b, sorted(b))
        self.assertTrue(rec["ok"], rec)
        self.assertAlmostEqual(rec["pitch_vox"], 18.0, delta=0.5)
        self.assertEqual(rec["counts"]["ORDERED"], 3)
        self.assertEqual(rec["excluded"], [])

    def test_coincident_pair_fails_and_is_named(self):
        b = self.bins([100, 118, 136, 137, 155])            # turn3 lies on turn2
        rec = ws.audit(b, sorted(b))
        self.assertFalse(rec["ok"])
        cls = {(p["inner"], p["outer"]): p["class"] for p in rec["pairs"]}
        self.assertEqual(cls[("turn2", "turn3")], "COINCIDENT")
        self.assertEqual(rec["excluded"], ["turn2", "turn3"])

    def test_swapped_names_are_out_of_order(self):
        b = self.bins([100, 136, 118, 154])                 # names say turn1 inside turn2; geometry says outside
        rec = ws.audit(b, sorted(b), pitch=18.0)
        self.assertFalse(rec["ok"])
        self.assertIn("OUT_OF_ORDER", [p["class"] for p in rec["pairs"]])

    def test_skipped_winding_is_wide(self):
        b = self.bins([100, 118, 154, 172])                 # turn2 sits two pitches out: a winding is missing
        rec = ws.audit(b, sorted(b), pitch=18.0)
        self.assertEqual([p["class"] for p in rec["pairs"]], ["ORDERED", "WIDE", "ORDERED"])
        self.assertFalse(rec["ok"])

    def test_sheets_pressed_together_in_places_still_pass(self):
        b = self.bins([100, 118, 136])
        b["turn2"] = {k: (v - 15.0 if k[1] < 9 else v) for k, v in b["turn2"].items()}  # a quarter of bins touch
        rec = ws.audit(b, sorted(b), pitch=18.0)
        self.assertEqual(rec["pairs"][1]["class"], "CONTACT")
        self.assertTrue(rec["ok"], rec)

    def test_partial_windings_are_judged_where_they_overlap(self):
        # outer windings cover half the circle; still in order where they overlap
        b = self.bins([100, 118, 136, 154], {2: {"a0": 0, "a1": 180}, 3: {"a0": 90, "a1": 270}})
        rec = ws.audit(b, sorted(b), pitch=18.0)
        self.assertTrue(rec["ok"], rec)
        self.assertEqual(rec["bins"]["turn2"], 18)

    def test_no_overlap_is_not_a_failure(self):
        b = self.bins([100, 118, 136], {2: {"a0": 180, "a1": 360}})
        b["turn1"] = ws.radial_bins(ring(118, a0=0, a1=180), AXIS, BANDS)
        rec = ws.audit(b, sorted(b), pitch=18.0)
        cls = [p["class"] for p in rec["pairs"]]
        self.assertEqual(cls, ["ORDERED", "NO_OVERLAP"])
        self.assertTrue(rec["ok"], rec)

    def test_noise_within_a_pitch_keeps_order(self):
        b = {f"turn{i}": ws.radial_bins(ring(100 + 18 * i, wobble=3.0, seed=i), AXIS, BANDS) for i in range(5)}
        self.assertTrue(ws.audit(b, sorted(b))["ok"])

    def test_a_missing_winding_does_not_pass_without_a_pitch(self):
        b = self.bins([100, 118, 154])                      # steps 18 and 36: their median, 27, hides the gap
        rec = ws.audit(b, sorted(b))
        self.assertFalse(rec["ok"])
        self.assertIn("give --pitch", rec["reason"])
        rec = ws.audit(b, sorted(b), pitch=18.0)
        self.assertEqual([p["class"] for p in rec["pairs"]], ["ORDERED", "WIDE"])
        self.assertEqual(rec["reason"], "1 of 2 pairs fail")
        b = self.bins([100, 118, 136])
        self.assertFalse(ws.audit(b, sorted(b))["ok"])      # two good steps are too few as well
        self.assertTrue(ws.audit(b, sorted(b), pitch=18.0)["ok"])
        b = self.bins([100, 136, 172, 208])                 # every second winding missing: only a given pitch shows it
        self.assertTrue(ws.audit(b, sorted(b))["ok"])
        self.assertEqual(ws.audit(b, sorted(b), pitch=18.0)["counts"]["WIDE"], 3)
        self.assertTrue(ws.audit(b, sorted(b), pitch=30.0)["ok"])                       # and a wrong one hides it

    def test_uneven_steps_do_not_pass_without_a_pitch(self):
        for radii in ([100, 118, 136, 172, 208], [100, 118, 154, 190]):
            b = self.bins(radii)
            rec = ws.audit(b, sorted(b))
            self.assertFalse(rec["ok"], radii)
            self.assertIn("the steps run from 18.0 to 36.0 voxels, too uneven", rec["reason"])
            self.assertGreater(ws.audit(b, sorted(b), pitch=18.0)["counts"]["WIDE"], 0)
        b = self.bins([100, 118, 138, 156, 178])                                         # 18 to 22: uneven, but not a gap
        self.assertTrue(ws.audit(b, sorted(b))["ok"])

    def write(self, d, radii):
        for i, r in enumerate(radii):
            xyz = ring(r).reshape(20, 720, 3)
            f = Path(d) / "meshes" / f"turn{i}"
            f.mkdir(parents=True)
            for k, c in enumerate("xyz"):
                tifffile.imwrite(f / f"{c}.tif", xyz[..., k].astype(np.float32))
        axis = Path(d) / "axis.json"
        axis.write_text(json.dumps(AXIS))
        return Path(d) / "meshes", axis

    def run_cli(self, meshes, axis, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ws.main(["audit", "--meshes", str(meshes), "--axis", str(axis), *map(str, argv)])
        return code, out.getvalue(), err.getvalue()

    @unittest.skipIf(tifffile is None, "needs tifffile")
    def test_an_output_never_replaces_an_input(self):
        with tempfile.TemporaryDirectory() as d:
            meshes, axis = self.write(d, [100, 118])
            names, old = ["--names", "turn0,turn1", "--pitch", 18], Path(d) / "old.json"
            old.write_text("mine")
            before = {p: p.read_bytes() for p in [*meshes.rglob("*.tif"), axis, old]}
            for target in (axis, meshes / "turn1" / "x.tif", meshes / "turn0" / "mask.tif"):
                for extra in ([], ["--overwrite"]):
                    self.assertEqual(self.run_cli(meshes, axis, *names, "--out", target, *extra)[0], 2, target)
            self.assertEqual(self.run_cli(meshes, axis, *names, "--out", old)[0], 2)
            self.assertEqual({p: p.read_bytes() for p in before}, before)
            self.assertFalse((meshes / "turn0" / "mask.tif").exists())
            self.assertEqual(self.run_cli(meshes, axis, *names, "--out", old, "--overwrite")[0], 0)

    @unittest.skipIf(tifffile is None, "needs tifffile")
    def test_a_broken_grid_is_exit_2_not_a_failing_pair(self):
        for name, keep in (("cut", 0.6), ("empty", 0.0)):
            with tempfile.TemporaryDirectory() as d:
                meshes, axis = self.write(d, [100, 118])
                f = meshes / "turn1" / "x.tif"
                blob = f.read_bytes()
                f.write_bytes(blob[:int(len(blob) * keep)])
                code, _, err = self.run_cli(meshes, axis, "--names", "turn0,turn1", "--pitch", 18)
                self.assertEqual((code, err.count("\n")), (2, 1), (name, err))
        with tempfile.TemporaryDirectory() as d:
            meshes, axis = self.write(d, [100, 118])
            tifffile.imwrite(meshes / "turn1" / "x.tif", np.full((20, 720), -1, np.float32))
            code, _, err = self.run_cli(meshes, axis, "--names", "turn0,turn1", "--pitch", 18)
            self.assertEqual(code, 2, err)
            self.assertIn("no valid vertex", err)

    @unittest.skipIf(tifffile is None, "needs tifffile")
    def test_an_axis_of_one_point_judges_every_height(self):
        with tempfile.TemporaryDirectory() as d:
            meshes, axis = self.write(d, [100, 118])
            axis.write_text(json.dumps([AXIS[0]]))
            out = Path(d) / "a.json"
            self.assertEqual(self.run_cli(meshes, axis, "--names", "turn0,turn1", "--pitch", 18, "--out", out)[0], 0)
            self.assertEqual(json.loads(out.read_text())["bands"], [[10.0, 190.0]])     # z = 0 marks no vertex

    def test_nothing_judged_is_not_a_pass(self):
        b = {"turn0": ws.radial_bins(ring(100, a0=0, a1=90), AXIS, BANDS),
             "turn1": ws.radial_bins(ring(118, a0=180, a1=270), AXIS, BANDS)}
        rec = ws.audit(b, sorted(b), pitch=18.0)
        self.assertEqual([p["class"] for p in rec["pairs"]], ["NO_OVERLAP"])
        self.assertFalse(rec["ok"])

    @unittest.skipIf(tifffile is None, "needs tifffile")
    def test_command_reads_tifxyz_folders(self):
        with tempfile.TemporaryDirectory() as d:
            for i, r in enumerate([100, 118, 136, 137]):
                xyz = ring(r).reshape(20, 720, 3)
                f = Path(d) / "meshes" / f"turn{i}"
                f.mkdir(parents=True)
                for k, c in enumerate("xyz"):
                    tifffile.imwrite(f / f"{c}.tif", xyz[..., k].astype(np.float32))
            (Path(d) / "axis.json").write_text(json.dumps(AXIS))
            out = Path(d) / "a.json"
            rc = ws.main(["audit", "--meshes", str(Path(d) / "meshes"), "--axis", str(Path(d) / "axis.json"),
                          "--names", "turn0,turn1,turn2,turn3", "--out", str(out)])
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads(out.read_text())["excluded"], ["turn2", "turn3"])
            meshes, axis = str(Path(d) / "meshes"), str(Path(d) / "axis.json")
            (Path(d) / "bad.json").write_text('{"z": 1}')
            for argv in (["--axis", axis, "--names", "turn0,turn9"], ["--axis", axis, "--names", "turn0"],
                         ["--axis", axis, "--names", "turn0,turn1", "--bands", "9"],
                         ["--axis", axis, "--names", "turn0,turn1", "--pitch", "0"],
                         ["--axis", str(Path(d) / "bad.json"), "--names", "turn0,turn1"],
                         ["--axis", str(Path(d) / "none.json"), "--names", "turn0,turn1"]):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    self.assertEqual(ws.main(["audit", "--meshes", meshes, *argv]), 2, argv)
                self.assertTrue(err.getvalue().startswith("kit windstack: "), err.getvalue())


if __name__ == "__main__":
    unittest.main()
