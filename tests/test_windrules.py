"""Tests for kit.windrules: trace rules on planted spirals, labeled-point rules, the axis loader, the CLI."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    HAVE = True
except ImportError:  # pragma: no cover
    HAVE = False

from kit import windrules as R


def spiral(family="clean", dk=None, rows=None, cols=None, shape=(12, 1100), noise=0.3, seed=0):
    from kit import planted as PL
    sheets = PL.Sheets("spiral")
    base = PL.surface(sheets, shape)
    p = base if family == "clean" else PL.plant(base, family, rows=rows, cols=cols, dk=dk)
    xyz = np.where(p.valid[..., None], p.xyz, np.nan)
    xyz = xyz + noise * np.random.default_rng(seed).standard_normal(xyz.shape)
    return xyz, R.Axis([0.0], [sheets.centre[0]], [sheets.centre[1]])


def counter_points(pitch=20.0, w0=10.0, centre=(500.0, 400.0), turns=5, n_ang=360, seed=0):
    """Points on an Archimedean spiral with a counter's labels: turn index with the seam at angle 0."""
    rng = np.random.default_rng(seed)
    psi = np.linspace(0, 2 * np.pi, n_ang, endpoint=False)
    xs, ys, ws = [], [], []
    for n in range(turns):
        r = pitch * (w0 + n + psi / (2 * np.pi)) + 0.2 * rng.standard_normal(n_ang)
        xs.append(centre[0] + r * np.cos(psi))
        ys.append(centre[1] + r * np.sin(psi))
        ws.append(np.full(n_ang, n, float))
    x, y, w = (np.concatenate(a) for a in (xs, ys, ws))
    return x, y, np.zeros_like(x), w, R.Axis([0.0], [centre[0]], [centre[1]])


@unittest.skipUnless(HAVE, "needs numpy")
class Trace(unittest.TestCase):
    def test_clean_passes_every_rule(self):
        res = R.check_trace(*spiral())
        self.assertEqual(res["verdict"], "PASS", res["rules"])
        self.assertAlmostEqual(res["pitch"], 20.0, delta=0.5)
        self.assertEqual(res["violations_total"], 0)

    def test_inward_switch_fails_nest_and_cross(self):
        res = R.check_trace(*spiral("switch", -1, (3, 8), (500, 1100)))
        self.assertEqual(res["rules"]["NEST"]["verdict"], "FAIL")
        self.assertEqual(res["rules"]["CROSS"]["verdict"], "FAIL")
        self.assertEqual(res["rules"]["AGREE"]["verdict"], "FAIL")
        self.assertEqual(res["verdict"], "FAIL")

    def test_outward_switch_fails_skip_and_agree(self):
        res = R.check_trace(*spiral("switch", 1, (3, 8), (500, 1100)))
        self.assertEqual(res["rules"]["SKIP"]["verdict"], "FAIL")
        self.assertEqual(res["rules"]["AGREE"]["verdict"], "FAIL")
        self.assertEqual(res["rules"]["NEST"]["verdict"], "PASS")
        rows = {v["row"] for v in res["violations"] if v["rule"] == "AGREE"}
        self.assertTrue(rows <= {2, 7}, rows)

    def test_hole_passes(self):
        res = R.check_trace(*spiral("hole", None, (3, 8), (400, 440)))
        self.assertEqual(res["verdict"], "PASS", res["rules"])

    def test_along_rows_matches_cols(self):
        xyz, ax = spiral("switch", 1, (3, 8), (500, 1100))
        a = R.check_trace(xyz, ax)
        b = R.check_trace(xyz.transpose(1, 0, 2), ax, along="rows")
        self.assertEqual({k: v["violations"] for k, v in a["rules"].items()},
                         {k: v["violations"] for k, v in b["rules"].items()})
        self.assertEqual((a["violations"][0]["row"], a["violations"][0]["col"]),
                         (b["violations"][0]["col"], b["violations"][0]["row"]))

    def test_short_trace_is_unchecked(self):
        xyz, ax = spiral(shape=(6, 100))
        res = R.check_trace(xyz, ax)
        self.assertEqual(res["rules"]["NEST"]["verdict"], "UNCHECKED")
        self.assertEqual(res["rules"]["NEST"]["violations"], 0)
        self.assertEqual(res["rules"]["SKIP"]["violations"], 0)
        self.assertNotEqual(res["verdict"], "FAIL")

    def test_not_a_grid(self):
        with self.assertRaises(R.RuleError):
            R.check_trace(np.zeros((4, 3)), R.Axis([0.0], [0.0], [0.0]))
        with self.assertRaises(R.RuleError):
            R.check_trace(np.zeros((4, 3, 2)), R.Axis([0.0], [0.0], [0.0]))

    def test_no_segments(self):
        xyz, ax = spiral(shape=(6, 100))
        xyz[:, 1::2] = np.nan                            # every run is a single vertex
        res = R.check_trace(xyz, ax)
        self.assertEqual(res["rules"]["CROSS"], {"verdict": "UNCHECKED", "violations": 0, "checked": 0})
        self.assertEqual(res["verdict"], "UNCHECKED")

    def test_violation_list_is_capped(self):
        xyz, ax = spiral("switch", -1, (3, 8), (500, 1100))
        res = R.check_trace(xyz, ax)
        self.assertGreater(res["violations_total"], 50)
        self.assertEqual(len(res["violations"]), 50)
        self.assertEqual(len(R.check_trace(xyz, ax, max_list=5)["violations"]), 5)

    def test_given_pitch_is_used(self):
        res = R.check_trace(*spiral(), pitch=60.0)       # every turn now looks like a third of a spacing
        self.assertEqual(res["rules"]["NEST"]["verdict"], "FAIL")

    def test_inward_run_is_direction_agnostic(self):
        xyz, ax = spiral()
        res = R.check_trace(xyz[:, ::-1], ax)
        self.assertEqual(res["verdict"], "PASS", res["rules"])
        self.assertGreater(res["directions"]["inward_runs"], 0)

    def test_short_bridge_fails_sag_only(self):
        # a 12 column chord sags about 3 voxels, under half a spacing: the four winding rules miss it, SAG does not
        xyz, ax = spiral("bridge", None, (4, 9), (500, 512), noise=0.5, seed=3)
        res = R.check_trace(xyz, ax)
        for k in ("NEST", "SKIP", "CROSS", "AGREE"):
            self.assertEqual(res["rules"][k]["verdict"], "PASS", k)
        self.assertEqual(res["rules"]["SAG"]["verdict"], "FAIL")
        sag = [v for v in res["violations"] if v["rule"] == "SAG"]
        self.assertTrue(all(2 <= v["row"] <= 8 and 490 <= v["col"] <= 522 for v in sag), sag[:3])
        self.assertTrue(all(v["value"] < 0 for v in sag))

    def test_holes_and_clean_pass_sag(self):
        for fam, rows, cols in (("clean", None, None), ("hole", (4, 9), (500, 512)), ("hole", (2, 11), (300, 340))):
            res = R.check_trace(*spiral(fam, None, rows, cols, noise=0.5, seed=4))
            self.assertEqual(res["rules"]["SAG"]["verdict"], "PASS", (fam, res["sag_scales"]))
            self.assertGreater(res["sag_noise"], 0.3)

    def test_wavy_sheet_passes_sag(self):
        # a natural dent curves: smooth random radial waviness of 2 voxels is not a flat chord
        from kit import planted as PL
        sheets = PL.Sheets("spiral")
        p = PL.surface(sheets, (12, 1100))
        rng = np.random.default_rng(7)
        k = np.exp(-0.5 * (np.arange(-120, 121) / 30.0) ** 2)
        w = np.convolve(rng.standard_normal(1100 + 240), k, "valid")
        dr = (w / w.std() * 2.0)[None, :]
        d = p.xyz[..., :2] - np.array(sheets.centre)
        rr = np.hypot(d[..., 0], d[..., 1])
        xyz = p.xyz.copy()
        xyz[..., :2] = np.array(sheets.centre) + d * ((rr + dr) / rr)[..., None]
        xyz = xyz + 0.5 * rng.standard_normal(xyz.shape)
        res = R.check_trace(xyz, R.Axis([0.0], [sheets.centre[0]], [sheets.centre[1]]))
        self.assertEqual(res["rules"]["SAG"]["verdict"], "PASS")
        # without the flatness gate the deepest dent would be flagged: the gate is what keeps it quiet
        const = dict(R.CONST, sag_flat=None)
        res2 = R.check_trace(xyz, R.Axis([0.0], [sheets.centre[0]], [sheets.centre[1]]), const=const)
        self.assertEqual(res2["rules"]["SAG"]["verdict"], "FAIL")

    def test_sag_off_without_its_constants(self):
        const = {k: v for k, v in R.CONST.items() if not k.startswith("sag_")}
        res = R.check_trace(*spiral("bridge", None, (4, 9), (500, 512), noise=0.5, seed=3), const=const)
        self.assertNotIn("SAG", res["rules"])

    def test_tilt_mode_passes_tilt_and_keeps_switches(self):
        from kit import planted as PL
        tilt = dict(R.CONST, agree_mode="tilt")
        centre = PL.Sheets("spiral").centre
        xyz, ax = spiral()
        tilted = R._tilt(xyz, centre, 0.7 * 20.0, 0.2, 0.3)
        self.assertEqual(R.check_trace(tilted, ax)["rules"]["AGREE"]["verdict"], "FAIL")      # level: tilt trips it
        res = R.check_trace(tilted, ax, const=tilt)
        self.assertEqual(res["verdict"], "PASS", res["rules"])
        self.assertEqual(res["rules"]["AGREE"]["too_steep"], 0)
        self.assertNotIn("too_steep", R.check_trace(tilted, ax)["rules"]["AGREE"])
        steep = R.check_trace(R._tilt(xyz, centre, 3.0 * 20.0, 0.0, 0.0), ax, const=tilt)
        self.assertEqual(steep["rules"]["AGREE"]["verdict"], "UNCHECKED")
        self.assertEqual(steep["rules"]["AGREE"]["too_steep"], 11 * 1100)
        # a switched band on a tilted surface still fails AGREE, at its two edges only
        bad, _ = spiral("switch", 1, (3, 8), (500, 1100))
        res = R.check_trace(R._tilt(bad, centre, 0.7 * 20.0, 0.2, 0.3), ax, const=tilt, max_list=5000)
        self.assertEqual(res["rules"]["AGREE"]["verdict"], "FAIL")
        rows = {v["row"] for v in res["violations"] if v["rule"] == "AGREE"}
        self.assertEqual(rows, {2, 7})
        # one-row band: both edges still fail (the neighbor closest to each edge step is the steady one)
        one, _ = spiral("switch", 1, (5, 6), (500, 1100))
        res = R.check_trace(R._tilt(one, centre, 0.5 * 20.0, 0.0, 0.0), ax, const=tilt, max_list=5000)
        rows = {v["row"] for v in res["violations"] if v["rule"] == "AGREE"}
        self.assertEqual(rows, {4, 5})

    def test_agree_step_of_exactly_the_bar_passes(self):
        # rows at radius 100, 110, 120 on exact Pythagorean points, so each row step is exactly 10.0, which is
        # agree (0.5) times the given spacing 20: AGREE flags a step only when it is over the bar, so none here;
        # at spacing 19.9 the same steps are over the bar and every one is flagged
        unit = [(5, 0), (4, 3), (3, 4), (0, 5), (-3, 4), (-4, 3), (-5, 0), (-4, -3), (-3, -4), (0, -5), (3, -4), (4, -3)]
        xyz = np.array([[[k * a, k * b, 20.0 * i] for a, b in unit] for i, k in enumerate((20, 22, 24))], float)
        ax = R.Axis([0.0], [0.0], [0.0])
        at = R.check_trace(xyz, ax, pitch=20.0)["rules"]["AGREE"]
        self.assertEqual((at["violations"], at["checked"], at["verdict"]), (0, 24, "PASS"))
        over = R.check_trace(xyz, ax, pitch=19.9)["rules"]["AGREE"]
        self.assertEqual((over["violations"], over["verdict"]), (24, "FAIL"))

    def test_tilt_mode_cap_and_level_default(self):
        xyz, ax = spiral()
        self.assertEqual(R.CONST["agree_mode"], "level")
        r = np.arange(4.0)[:, None] * np.array([[0.0, 12.0]])           # col 0 level, col 1 steps 12 per row
        valid = np.ones_like(r, bool)
        p_at = np.full_like(r, 20.0)
        lvl, j = R._agree_step(r, valid, p_at, R.CONST)
        self.assertTrue(np.allclose(lvl[:, 1], 12.0) and j.all())
        t, j = R._agree_step(r, valid, p_at, dict(R.CONST, agree_mode="tilt"))
        self.assertTrue(np.allclose(t, 0.0) and j.all())
        # a neighbor step at or over the cap is not taken as tilt, and a step at or over the cap with no usable
        # neighbor is not judged; a small step with no usable neighbor is judged as it is
        t, j = R._agree_step(r, valid, p_at, dict(R.CONST, agree_mode="tilt", agree_tilt=0.6))
        self.assertTrue(np.allclose(t[:, 1], 12.0))
        self.assertFalse(j[:, 1].any())
        self.assertTrue(j[:, 0].all())
        t, j = R._agree_step(r, valid, p_at, dict(R.CONST, agree_mode="tilt", agree_tilt=0.61))
        self.assertTrue(np.allclose(t[:, 1], 0.0) and j.all())
        # invalid neighbors are not used: the step stands as it is
        v2 = valid.copy()
        v2[0, 1] = v2[3, 1] = False
        t, j = R._agree_step(r, v2, p_at, dict(R.CONST, agree_mode="tilt"))
        self.assertAlmostEqual(float(t[1, 1]), 12.0)
        self.assertTrue(j[1, 1])
        # the closer of two neighbor steps wins
        r2 = np.array([[0.0], [3.0], [15.0], [30.0]])
        t, _ = R._agree_step(r2, np.ones_like(r2, bool), np.full_like(r2, 20.0), dict(R.CONST, agree_mode="tilt"))
        self.assertAlmostEqual(float(t[1, 0]), -3.0)          # step 12: neighbors 3 and 15, 15 is closer
        self.assertAlmostEqual(float(t[0, 0]), -9.0)          # step 3: one neighbor, 12
        with self.assertRaises(R.RuleError):
            R._agree_step(r, valid, p_at, dict(R.CONST, agree_mode="other"))
        with self.assertRaises(R.RuleError):
            R.check_trace(xyz, ax, const=dict(R.CONST, agree_mode="other"))

    def test_power_tilt_families(self):
        res = R.power(n=2, seed=1, tilt=True, const=dict(R.CONST, agree_mode="tilt"))
        self.assertEqual(res["tilt_wrong_flag"], 0.0)
        self.assertEqual(res["agree_mode"], "tilt")
        self.assertEqual(res["table"]["tilt"]["expected"], "CORRECT")
        for k in ("tiltswitch+1", "tiltswitch-1"):
            self.assertEqual(res["table"][k]["AGREE"], 1.0, k)
            self.assertEqual(res["table"][k]["expected"], "INCORRECT")
        # steep tilt (3 to 5 spacings a row): with the default cap those steps are too steep to judge, not breaks
        steep = R.power(n=2, seed=1, tilt=True, tilt_range=(3.0, 5.0), const=dict(R.CONST, agree_mode="tilt"))
        self.assertEqual(steep["tilt_wrong_flag"], 0.0)
        self.assertEqual(steep["tilt_range"], [3.0, 5.0])
        lvl = R.power(n=2, seed=1, tilt=True)
        self.assertEqual(lvl["tilt_wrong_flag"], 1.0)
        self.assertNotIn("tilt_wrong_flag", R.power(n=1, seed=1))

    def test_sag_violations_list_the_strongest_scale_rounded(self):
        # each listed SAG violation is the most negative z over the scales flagged at its (band, column), with D to
        # 3 decimals, z and threshold to 2 and the noise to 4, recomputed here from _sag on the same grid
        xyz, ax = spiral("bridge", None, (3, 10), (480, 492), noise=0.5, seed=4)
        res = R.check_trace(xyz, ax, max_list=100000)
        valid = np.isfinite(xyz).all(-1)
        cx, cy = ax.at(np.where(valid, xyz[..., 2], 0.0))
        dx, dy = xyz[..., 0] - cx, xyz[..., 1] - cy
        flags, _, sigma, _ = R._sag(valid, np.hypot(dx, dy), np.arctan2(dy, dx), R.CONST, xyz[..., :2])
        want = {}
        for i, c, w, d, z, t in flags:
            if (i, c) not in want or z < want[(i, c)][2]:
                want[(i, c)] = (w, d, z, t)
        scales = {}
        for i, c, w, d, z, t in flags:
            scales.setdefault((i, c), set()).add(w)
        self.assertTrue(any(len(s) > 1 for s in scales.values()), "no column flagged at two scales")
        got = {(v["row"], v["col"]): v for v in res["violations"] if v["rule"] == "SAG"}
        self.assertEqual(set(got), set(want))
        for key, (w, d, z, t) in want.items():
            v = got[key]
            self.assertEqual(v["scale"], w, key)
            self.assertEqual(v["value"], round(d, 3), key)
            self.assertEqual(v["z"], round(z, 2), key)
            self.assertEqual(v["threshold"], round(t, 2), key)
        self.assertEqual(res["sag_noise"], round(sigma, 4))
        # the strongest scale differs from the last flagged one somewhere, so keeping the last would be wrong
        last = {}
        for i, c, w, d, z, t in flags:
            last[(i, c)] = w
        self.assertTrue(any(last[k] != want[k][0] for k in want))
        # rounding is visible: some value, z, threshold and the noise carry more digits before rounding
        self.assertTrue(any(round(d, 4) != round(d, 3) for _, d, _, _ in want.values()))
        self.assertTrue(any(round(z, 3) != round(z, 2) for _, _, z, _ in want.values()))
        self.assertTrue(any(round(t, 3) != round(t, 2) for _, _, _, t in want.values()))
        self.assertNotEqual(round(sigma, 5), round(sigma, 4))

    def test_sag_tie_keeps_the_first_scale(self):
        # widths 12 and 13 share q = 3, so their z ties exactly at every column: the first scale listed is kept
        const = dict(R.CONST, sag_scales=[12, 13])
        xyz, ax = spiral("bridge", None, (3, 10), (480, 492), noise=0.5, seed=4)
        res = R.check_trace(xyz, ax, max_list=100000, const=const)
        sag = [v for v in res["violations"] if v["rule"] == "SAG"]
        self.assertTrue(sag)
        self.assertEqual({v["scale"] for v in sag}, {12})

    def test_power_small(self):
        res = R.power(n=2, seed=1)
        self.assertEqual(res["wrong_flag"], 0.0)
        for k in ("switch+1", "switch-1", "lens+1", "skip+2", "merger+1"):
            self.assertEqual(res["table"][k]["any"], 1.0, k)


@unittest.skipUnless(HAVE, "needs numpy")
class Points(unittest.TestCase):
    def test_clean_counter_passes(self):
        x, y, z, w, ax = counter_points()
        res = R.check_points(x, y, z, w, ax)
        self.assertEqual(res["verdict"], "PASS", res["rules"])
        self.assertAlmostEqual(res["pitch"], 20.0, delta=1.0)

    def test_swapped_labels_fail_order(self):
        x, y, z, w, ax = counter_points()
        w = w.copy()
        m1, m2 = w == 1, w == 2
        w[m1], w[m2] = 2, 1
        res = R.check_points(x, y, z, w, ax)
        self.assertEqual(res["rules"]["ORDER"]["verdict"], "FAIL")

    def test_skipped_label_fails_step(self):
        x, y, z, w, ax = counter_points()
        w = np.where(w >= 3, w + 1, w)
        res = R.check_points(x, y, z, w, ax)
        self.assertEqual(res["rules"]["STEP"]["verdict"], "FAIL")
        self.assertEqual(res["rules"]["ORDER"]["verdict"], "PASS")

    def test_merged_labels_fail_step(self):
        x, y, z, w, ax = counter_points()
        w = np.where(w == 3, 2, w)
        res = R.check_points(x, y, z, w, ax)
        self.assertEqual(res["rules"]["STEP"]["verdict"], "FAIL")

    def test_split_sheet_fails_split(self):
        x, y, z, w, ax = counter_points()
        w = w.copy()
        idx = np.where(w == 2)[0][::7]
        w[idx] = 7
        res = R.check_points(x, y, z, w, ax)
        self.assertEqual(res["rules"]["SPLIT"]["verdict"], "FAIL")

    def test_wrong_seam_is_caught(self):
        x, y, z, w, ax = counter_points()
        res = R.check_points(x, y, z, w, ax, seam=0.04)   # a bin now straddles the true seam
        self.assertEqual(res["verdict"], "FAIL")

    def test_too_few_points(self):
        with self.assertRaises(R.RuleError):
            R.check_points([1.0], [1.0], [0.0], [0.0], R.Axis([0.0], [0.0], [0.0]))


@unittest.skipUnless(HAVE, "needs numpy")
class Axis(unittest.TestCase):
    def test_loaders(self):
        a = R.Axis.load("500,400")
        self.assertEqual([float(v) for v in a.at([10.0])[0]], [500.0])
        with tempfile.TemporaryDirectory() as d:
            j = Path(d) / "u.json"
            j.write_text(json.dumps({"control_points": [{"x": 1, "y": 2, "z": 0}, {"x": 3, "y": 6, "z": 10}]}))
            a = R.Axis.load(j)
            x, y = a.at([5.0])
            self.assertAlmostEqual(float(x[0]), 2.0)
            self.assertAlmostEqual(float(y[0]), 4.0)
            t = Path(d) / "u.txt"
            t.write_text("# z y x\n0 2 1\n10 6 3\n")
            x, y = R.Axis.load(t).at([5.0])
            self.assertAlmostEqual(float(x[0]), 2.0)
            self.assertAlmostEqual(float(y[0]), 4.0)
            bad = Path(d) / "bad.txt"
            bad.write_text("1 2\n")
            with self.assertRaises(R.RuleError):
                R.Axis.load(bad)
        with self.assertRaises(R.RuleError):
            R.Axis.load("/no/such/file")


@unittest.skipUnless(HAVE, "needs numpy")
class Cli(unittest.TestCase):
    def test_trace_and_points_exit_codes(self):
        import tifffile
        with tempfile.TemporaryDirectory() as d:
            for name, fam, dk in (("clean", "clean", None), ("bad", "switch", -1)):
                xyz, _ = spiral(fam, dk, (3, 8), (500, 1100))
                f = Path(d) / name
                f.mkdir()
                g = np.where(np.isfinite(xyz), xyz, -1.0).astype(np.float32)
                for i, a in enumerate("xyz"):
                    tifffile.imwrite(str(f / f"{a}.tif"), g[..., i])
            self.assertEqual(R.main(["trace", str(Path(d) / "clean"), "--umbilicus", "500,400"]), R.EXIT_OK)
            self.assertEqual(R.main(["trace", str(Path(d) / "bad"), "--umbilicus", "500,400", "--json"]),
                             R.EXIT_FAIL)
            x, y, z, w, _ = counter_points()
            np.savez(Path(d) / "p.npz", x=x, y=y, z=z, w=w)
            self.assertEqual(R.main(["points", str(Path(d) / "p.npz"), "--umbilicus", "500,400"]), R.EXIT_OK)
            np.save(Path(d) / "p.npy", np.stack([x, y, z, np.where(w == 3, 2, w)], 1))
            self.assertEqual(R.main(["points", str(Path(d) / "p.npy"), "--umbilicus", "500,400"]), R.EXIT_FAIL)
            self.assertEqual(R.main(["trace", str(Path(d) / "bad"), "--umbilicus", "500,400",
                                     "--agree-mode", "tilt", "--agree-tilt", "0.8"]), R.EXIT_FAIL)
        for bad in ("1", "x,2", "2,1", "-1,1"):
            self.assertEqual(R.main(["power", "--n", "1", "--tilt", f"--tilt-range={bad}"]), R.EXIT_ARGS, bad)
        self.assertEqual(R.main(["rules", "--json"]), R.EXIT_OK)
        self.assertEqual(R.main(["points", "x.txt", "--umbilicus", "1,2"]), R.EXIT_ARGS)


@unittest.skipUnless(HAVE, "needs numpy")
class BadInput(unittest.TestCase):
    """Input that cannot be judged is refused with one line and exit 2, never passed."""

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = R.main([str(a) for a in argv])
        return code, err.getvalue()

    def refused(self, *argv):
        code, err = self.cli(*argv)
        self.assertEqual((code, err.count("\n")), (2, 1), (argv, err))
        self.assertTrue(err.startswith("kit windrules: "), err)

    def test_numbers_that_judge_nothing_are_refused(self):
        xyz, ax = spiral(shape=(6, 1100))
        for bad in (float("nan"), float("inf"), 0, -5):
            with self.assertRaises(R.RuleError):
                R.check_trace(xyz, ax, pitch=bad)
        for zs, xs, ys in (([0], [float("nan")], [400]), ([float("nan")], [500], [400]), ([], [], []), ([0, 1], [5], [4])):
            with self.assertRaises(R.RuleError):
                R.Axis(zs, xs, ys)
        with self.assertRaises(R.RuleError):
            R.check_trace(np.full((4, 40, 3), np.nan), ax)
        x, y, z, w, ax = counter_points()
        self.assertEqual(R.check_points(x, y, z, w, ax)["verdict"], "PASS")
        for kw in ({"pitch": 0}, {"pitch": -5}, {"pitch": 5}, {"pitch": float("nan")}, {"bins": 0}, {"bins": -3},
                   {"seam": float("nan")}, {"zband": 0}, {"zband": float("nan")}):
            with self.assertRaises(R.RuleError, msg=str(kw)):
                R.check_points(x, y, z, w, ax, **kw)
        with self.assertRaises(R.RuleError):
            R.check_points(x, y, z, w[:-1], ax)
        a = np.radians(np.arange(0, 360, 5.0))               # one point per sheet and bin, 20 voxels apart
        x, y, w = (np.concatenate([f(r) for r in range(5)]) for f in
                   (lambda k: 500 + (200 + 20 * k) * np.cos(a + 0.01), lambda k: 400 + (200 + 20 * k) * np.sin(a + 0.01),
                    lambda k: np.full(a.size, float(k))))
        self.assertEqual(R.check_points(x, y, 0 * x, w, ax)["verdict"], "PASS")
        with self.assertRaisesRegex(R.RuleError, "does not fit these points"):
            R.check_points(x, y, 0 * x, w, ax, pitch=1)

    def test_no_numpy_warning_on_a_trace_without_a_full_turn(self):
        import warnings
        xyz, ax = spiral(shape=(4, 60))
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            R.check_trace(xyz, ax)

    def test_bad_files_exit_2_with_one_line(self):
        x, y, z, w, _ = counter_points()
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            np.savez(d / "good.npz", x=x, y=y, z=z, w=w)
            np.save(d / "good.npy", np.stack([x, y, z, w], 1))
            self.assertEqual(self.cli("points", d / "good.npy", "--umbilicus", "500,400")[0], 0)
            for name, text in (("list.json", "[]"), ("none.json", '{"control_points": []}'), ("words.txt", "no axis here"),
                               ("numbers.json", "[1, 2, 3]"), ("nan.txt", "0 nan 500")):
                (d / name).write_text(text)
                self.refused("points", d / "good.npy", "--umbilicus", d / name)
            self.refused("points", d / "good.npy", "--umbilicus", "nan,nan")
            for ext in ("npz", "npy"):
                (d / f"cut.{ext}").write_bytes((d / f"good.{ext}").read_bytes()[:900])
                (d / f"empty.{ext}").write_bytes(b"")
            np.savez(d / "noW.npz", x=x, y=y, z=z)
            np.savez(d / "short.npz", x=x, y=y, z=z, w=w[:-1])
            np.save(d / "three.npy", np.stack([x, y, z], 1))
            np.save(d / "flat.npy", x)
            (d / "columns.csv").write_text("x,y,z\n1,2,3\n")
            (d / "words.csv").write_text("x,y,z,w\n1,2,3,four\n")
            (d / "short.csv").write_text("x,y,z,w\n1,2,3\n")
            (d / "broken.json").write_text('[{"x": 1')
            (d / "keys.json").write_text('[{"x": 1}]')
            for name in ("cut.npz", "cut.npy", "empty.npz", "empty.npy", "noW.npz", "short.npz", "three.npy", "flat.npy",
                         "columns.csv", "words.csv", "short.csv", "broken.json", "keys.json"):
                self.refused("points", d / name, "--umbilicus", "500,400")
        self.refused("power", "--n", 0)
        self.refused("power", "--n", -1)
        self.refused("power", "--n", 1, "--noise", "nan")

    def test_a_grid_with_rows_and_columns_swapped_is_refused(self):
        for family, dk, rows, cols in (("clean", None, None, None), ("switch", 1, (3, 8), (500, 1100))):
            xyz, ax = spiral(family, dk, rows, cols)
            swapped = xyz.transpose(1, 0, 2)
            with self.assertRaisesRegex(R.RuleError, "give --along rows"):
                R.check_trace(swapped, ax)
            with self.assertRaisesRegex(R.RuleError, "give --along cols"):
                R.check_trace(xyz, ax, along="rows")
            self.assertEqual(R.check_trace(swapped, ax, along="rows")["verdict"], "PASS" if family == "clean" else "FAIL")
        xyz, ax = spiral(shape=(12, 150))                        # a short trace the right way round is still judged
        self.assertEqual(R.check_trace(xyz, ax)["rules"]["NEST"]["verdict"], "UNCHECKED")

    def test_a_trace_with_nothing_to_judge_exits_4(self):
        try:
            import tifffile
        except ImportError:
            self.skipTest("needs tifffile")
        xyz, _ = spiral(shape=(6, 1100))
        with tempfile.TemporaryDirectory() as d:
            for k, c in enumerate("xyz"):
                tifffile.imwrite(Path(d) / f"{c}.tif", xyz[:, :1, k].astype(np.float32))
            self.assertEqual(self.cli("trace", d, "--umbilicus", "500,400")[0], 4)

    def test_a_cut_or_empty_grid_exits_2_with_one_line(self):
        try:
            import tifffile
        except ImportError:
            self.skipTest("needs tifffile")
        xyz, _ = spiral(shape=(6, 1100))
        for keep in (0.6, 0.0):
            with tempfile.TemporaryDirectory() as d:
                for k, c in enumerate("xyz"):
                    tifffile.imwrite(Path(d) / f"{c}.tif", xyz[..., k].astype(np.float32))
                blob = (Path(d) / "z.tif").read_bytes()
                (Path(d) / "z.tif").write_bytes(blob[:int(len(blob) * keep)])
                self.refused("trace", d, "--umbilicus", "500,400")


if __name__ == "__main__":
    unittest.main()
