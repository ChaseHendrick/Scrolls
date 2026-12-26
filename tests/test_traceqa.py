"""kit/traceqa.py on a made-up piece of a spiral wrap: clean growth passes, each planted fault is named, a step with
nothing to judge never passes, and no file is lost or replaced."""

import contextlib
import io
import json
import math
import os
import tempfile
import unittest
from unittest import mock
from pathlib import Path

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

from kit import traceqa

QUIET = dict(say=lambda *_: None, sleep=lambda *_: None)


def patch(h=12, w=12, r0=200.0, pitch=40.0, step=10.0):
    """A piece of a spiral wrap: rows along z, columns along the arc."""
    i, j = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
    th = j * step / r0
    r = r0 + pitch * th / (2 * math.pi)
    return np.stack([10 + i * step, 500 + r * np.sin(th), 500 + r * np.cos(th)], axis=-1)


def wraps(pitch, turns=2.5, h=12, r0=400.0, step=20.0, noise=0.0, seed=0):
    """A whole spiral of several turns: neighboring wraps lie `pitch` apart, on a grid of `step`."""
    b, th = pitch / (2 * math.pi), [0.0]
    while th[-1] < turns * 2 * math.pi:
        th.append(th[-1] + step / (r0 + b * th[-1]))
    th = np.array(th)
    r, one = r0 + b * th, np.ones((h, 1))
    g = np.stack([np.arange(h)[:, None] * step * np.ones(len(th)), 3000 + one * r * np.sin(th), 3000 + one * r * np.cos(th)], -1)
    return g + np.random.default_rng(seed).normal(0, noise, g.shape) if noise else g


def grown():
    full = patch()
    good = full.copy()
    good[:, 8:] = np.nan
    return good, full


@unittest.skipIf(np is None, "numpy missing")
class StepTest(unittest.TestCase):
    AXIS = dict(pitch=40, umbilicus=(500, 500))

    def faults(self, good, new, **kw):
        r = traceqa.check_step(good, new, **kw)
        self.assertEqual(r["ok"], r["verdict"] == "OK")
        json.dumps(r, allow_nan=False)
        return r

    def test_clean_growth_passes(self):
        good, new = grown()
        for g in (good, None):
            r = self.faults(g, new, **self.AXIS)
            self.assertEqual((r["verdict"], r["faults"]), ("OK", []), r)
            self.assertTrue(r["winding_judged"])
        self.assertEqual(self.faults(good, new)["new"], 48)
        self.assertFalse(self.faults(good, new)["winding_judged"])

    def test_jump_named(self):
        good, new = grown()
        new[5, 9] += (0, 0, 80)
        r = self.faults(good, new)
        self.assertEqual((r["faults"][0], r["n_jump"]), ("jump", 4))       # its four edges, each once

    def test_winding_named(self):
        for first in (False, True):                # also inside a first snapshot
            good, new = grown()
            v = new[:, 8:, 1:] - 500               # the new columns sit one wrap out
            new[:, 8:, 1:] = 500 + v * (1 + 40 / np.linalg.norm(v, axis=-1, keepdims=True))
            r = self.faults(None if first else good, new, cfg={"jump": 99}, **self.AXIS)
            self.assertEqual((r["faults"], r["n_winding"]), (["winding"], 12))

    def test_a_shift_between_two_new_columns_is_seen(self):
        good, new = grown()
        v = new[:, 10:, 1:] - 500                  # column 9 is good, 10 and 11 sit one wrap out
        new[:, 10:, 1:] = 500 + v * (1 + 40 / np.linalg.norm(v, axis=-1, keepdims=True))
        self.assertEqual(self.faults(good, new, cfg={"jump": 99}, **self.AXIS)["faults"], ["winding"])

    def test_a_renumbered_grid_is_still_judged(self):
        good, new = grown()
        new[5, 9] += (0, 0, 80)
        shifted = np.full((14, 15, 3), np.nan)
        shifted[2:, 3:] = new                      # the tracer grew to the left: every vertex has a new index
        r = self.faults(good, shifted, cfg={"lost_max": 1}, **self.AXIS)
        self.assertEqual(r["new"], 144)
        self.assertIn("jump", r["faults"])
        self.assertIn("winding", r["faults"])

    def test_wraps_that_touch_are_not_a_crossing(self):
        for pitch in (15.0, 9.5, 8.2, 5.0):        # published meshes: wraps about 8 voxels apart on a grid of 20
            g = wraps(pitch)
            half = g.copy()
            half[:, g.shape[1] // 2:] = np.nan
            for good in (None, half):
                r = self.faults(good, g)
                self.assertEqual((r["verdict"], r["n_cross"]), ("OK", 0), (pitch, traceqa.summary(r)))
                self.assertEqual(r["n_near"] > 0, pitch < 10)            # counted, and no fault
            guard = traceqa.Guard()
            guard.offer(half)
            self.assertIs(guard.offer(g), g)
        self.assertIn("near", traceqa.summary(r))
        self.assertEqual(self.faults(None, wraps(8.2, noise=1.0))["n_cross"], 0)

    def test_a_wrap_that_passes_through_another_is_a_crossing(self):
        g = wraps(8.2)
        turn = int(np.argmin(np.abs(np.linalg.norm(g[0, 60:] - g[0, 10], axis=-1)))) + 60      # one turn after column 10
        bad = g.copy()
        c = bad[:, turn - 3:turn + 4, 1:] - 3000
        bad[:, turn - 3:turn + 4, 1:] = 3000 + c * (1 - 14 / np.linalg.norm(c, axis=-1, keepdims=True))   # 14 in: past it
        half = bad.copy()
        half[:, turn - 6:] = np.nan
        for good in (None, half):
            r = self.faults(good, bad, cfg={"jump": 99, "fold_max": 1})
            self.assertEqual(r["faults"], ["cross"])
            for i, j, a, b in r["cross"]:
                self.assertGreater(abs(j - b), 60)
        old = bad.copy()                            # the new part is good, the old part passes through it: still seen
        old[:, :30] = np.nan
        self.assertIn("cross", self.faults(old, bad, cfg={"jump": 99, "fold_max": 1})["faults"])
        self.assertGreater(self.faults(None, wraps(5.0, noise=2.0))["n_cross"], 100)
        self.assertNotIn("cross", self.faults(None, bad, cfg={"cross": 0})["faults"])

    def test_passes_match_a_plain_search(self):
        rng = np.random.default_rng(1)
        g = rng.random((9, 10, 3)) * 40
        g[rng.random((9, 10)) < 0.1] = np.nan
        v = np.isfinite(g).all(-1)
        moved = v & (rng.random((9, 10)) < 0.5)

        def meets(p, q, a, b, c):                   # the ends lie on both sides, and the line passes inside the triangle
            n = np.cross(b - a, c - a)
            s, t = np.dot(p - a, n), np.dot(q - a, n)
            if s * t >= 0:
                return False
            x = p + (q - p) * s / (s - t)
            return len({np.dot(np.cross(k - m, x - m), n) > 0 for m, k in ((a, b), (b, c), (c, a))}) == 1

        want = set()
        for i, j in np.argwhere(v):
            for di, dj in ((1, 0), (0, 1)):
                k, m = i + di, j + dj
                if k >= 9 or m >= 10 or not v[k, m]:
                    continue
                for a in range(8):
                    for b in range(9):
                        whole = v[a:a + 2, b:b + 2]
                        if whole.sum() < 3 or max(a - k, i - a - 1, b - m, j - b - 1) <= 3:
                            continue
                        if not (moved[i, j] or moved[k, m] or moved[a:a + 2, b:b + 2].any()):
                            continue
                        c = [g[a, b], g[a, b + 1], g[a + 1, b], g[a + 1, b + 1]]
                        tris = (c[:3], c[:0:-1]) if whole.all() else ([p for p in c if np.isfinite(p).all()],)
                        if any(meets(g[i, j], g[k, m], *tri) for tri in tris):
                            want.add((i, j, a, b))
        self.assertGreater(len(want), 10)
        self.assertEqual({tuple(int(x) for x in row) for row in traceqa._passes(np, g, v, moved, 1e9)}, want)

    def test_a_vertex_on_top_of_another_part_is_a_crossing(self):
        good, new = grown()
        new[2, 11] = new[2, 2]
        r = self.faults(good, new, cfg={"jump": 99, "fold_max": 1})
        self.assertEqual(r["faults"], ["cross"])
        self.assertIn([2, 11, 2, 2], r["cross"])

    def test_small_wrinkles_are_not_a_fold(self):
        g = patch(40, 60, r0=2000.0)
        good = g.copy()
        good[:, 40:] = np.nan
        for i in range(6, 38, 10):                 # four short wrinkles: they turned a published mesh's step to BAD
            g[i:i + 3, 46:49, 2] += [0, 25, 0]
        r = self.faults(good, g, cfg={"jump": 99})
        self.assertEqual(r["faults"], [])
        self.assertLess(r["fold"], 0.01)

    def test_a_fold_across_the_surface_is_seen_in_a_large_step(self):
        def back(rows, half=False):                 # 200 new columns; the last 100 run back 6 above the others
            i, j = np.meshgrid(np.arange(rows) * 10.0, np.arange(240) * 10.0, indexing="ij")
            g = np.stack([i, 0 * i, j], -1)
            part = g[:rows // 3 if half else rows, 140:]
            part[..., 2] = 1390 - (part[..., 2] - 1396.3)
            part[..., 1] = 6
            good = g.copy()
            good[:, 40:] = np.nan
            return good, g
        good, g = back(40)
        for a, b in ((good, g), (good.swapaxes(0, 1), g.swapaxes(0, 1))):
            r = self.faults(a, b)
            self.assertEqual((r["faults"], r["fold_line"]), (["fold"], 1.0))
            self.assertLess(r["fold"], 0.05)
        good, g = back(40, half=True)               # a third of the rows: torn free at its lower rim, which `jump` names
        self.assertEqual(self.faults(good, g)["faults"], ["jump"])

    def test_a_crushed_patch_is_bad_and_quickly_so(self):
        i, j = np.meshgrid(np.arange(200) * 10.0, np.arange(300) * 10.0, indexing="ij")
        g = np.stack([i, 0 * i, j], -1)
        good = g.copy()
        good[:, 150:] = np.nan
        g[:120, 150:270] = g[0, 149] + np.random.default_rng(0).random((120, 120, 3)) * 3
        with mock.patch("kit.certify.MAX_PAIRS", 10_000_000):                # over the limit of one search
            r = self.faults(good, g)
        self.assertIn("cross", r["faults"])
        self.assertIn("jump", r["faults"])
        self.assertGreaterEqual(r["n_cross"], traceqa.MANY)

    def test_a_crossing_beside_holes_is_seen(self):
        s = np.arange(60) * 10.0                    # a flat sheet, and one that comes back down through it
        x = np.where(s < 300, s, 603.0 - s)
        y = np.where(s < 300, 0.0, 60 - (s - 300) * 0.4)
        g = np.stack([np.arange(20)[:, None] * 10.0 + 0 * s, y + np.zeros((20, 1)), x + np.zeros((20, 1))], -1)
        g[::2, ::2] = np.nan                        # every square has lost one vertex
        good = g.copy()
        good[:, 30:] = np.nan
        self.assertIn("cross", self.faults(good, g, cfg={"jump": 99, "fold_max": 1})["faults"])

    def test_cross_matches_a_plain_search(self):
        rng = np.random.default_rng(0)
        g = rng.random((14, 15, 3)) * 60
        g[rng.random((14, 15)) < 0.2] = np.nan
        valid = np.isfinite(g).all(-1)
        at = np.argwhere(valid)
        for lim in (3.0, 9.0, 40.0):
            want = {tuple(a) for a in at if any(
                max(abs(a - b)) > 3 and np.linalg.norm(g[tuple(a)] - g[tuple(b)]) < lim for b in at)}
            got = traceqa._contacts(np, g, valid, valid, lim)
            self.assertEqual({tuple(x[:2]) for x in got}, want)
            for i, j, a, b in got:
                self.assertGreater(max(abs(i - a), abs(j - b)), 3)
                self.assertLess(np.linalg.norm(g[i, j] - g[a, b]), lim)

    def test_fold_named(self):
        good, new = grown()
        new[:, 8:, 1:] = 2 * new[:, 7:8, 1:] - new[:, 8:, 1:]     # the new columns run back over the old ones
        r = self.faults(good, new, cfg={"jump": 99, "cross": 0.0})
        self.assertEqual(r["faults"], ["fold"])
        self.assertGreater(r["fold"], 0.02)

    def test_a_fold_after_clean_new_columns_is_seen(self):
        step, rows, old = 10.0, 30, 20
        for ahead in (1, 3, 6):                    # new columns that run on straight before the surface folds back
            for gap in (6.0, 15.0):
                x = [i * step for i in range(old + ahead)]
                y = [0.0] * len(x) + [gap] * 10
                x += [x[-1] - i * step for i in range(10)]
                new = np.array([[(r * step, b, a) for a, b in zip(x, y)] for r in range(rows)])
                good = new.copy()
                good[:, old:] = np.nan
                for g, n in ((good, new), (None, new), (good.swapaxes(0, 1), new.swapaxes(0, 1))):
                    self.assertEqual(self.faults(g, n)["faults"], ["fold"], (ahead, gap))

    def test_rough_and_curved_surfaces_are_not_called_folds(self):
        rng = np.random.default_rng(0)
        for r0 in (40.0, 80.0, 200.0):             # edge 10: down to a quarter turn over about 6 grid steps
            g = patch(40, 40, r0=r0, pitch=20.0)
            for noise in (0.0, 1.0, 2.0):
                self.assertNotIn("fold", self.faults(None, g + rng.normal(0, noise, g.shape))["faults"], (r0, noise))

    def test_small_fold_share_is_named_in_the_summary(self):
        good, new = grown()
        new[:, 8:, 1:] = 2 * new[:, 7:8, 1:] - new[:, 8:, 1:]
        for limit, verdict in ((0.0, "BAD"), (1.0, "OK")):
            r = self.faults(good, new, cfg={"jump": 99, "cross": 0.0, "fold_max": limit})
            self.assertEqual(r["verdict"], verdict)
        self.assertIn("vertices", traceqa.summary(r))

    def test_lost_surface_named(self):
        good, new = grown()
        gone = new.copy()
        gone[:9] = np.nan
        self.assertEqual(self.faults(new, gone)["faults"], ["lost"])
        blank = np.full_like(new, np.nan)
        r = self.faults(good, blank)
        self.assertEqual((r["verdict"], r["faults"]), ("BAD", ["lost"]))

    def test_nothing_to_judge_is_not_a_pass(self):
        good, new = grown()
        blank = np.full_like(new, np.nan)
        dots = blank.copy()
        dots[::3, ::3] = new[::3, ::3]             # no two vertices are neighbors
        less = new.copy()
        less[0] = np.nan
        for g, n in ((None, blank), (new, new), (new, less), (None, dots), (None, np.zeros((0, 0, 3))),
                     (None, np.zeros((5, 5, 3)))):
            r = self.faults(g, n)
            self.assertEqual(r["verdict"], "NOTHING", r)
            self.assertIn("NOTHING", traceqa.summary(r))
        far = good.copy()
        far[0, 11] = new[0, 11]                    # one new vertex, with no neighbor to compare it with
        self.assertEqual(self.faults(good, far)["verdict"], "NOTHING")

    def test_bad_input_is_refused(self):
        good, new = grown()
        inf = new.copy()
        inf[3, 3, 0] = np.inf
        blank = np.full_like(new, np.nan)
        for text, g, n, kw in (
                ("infinite", good, inf, {}), ("(H, W, 3)", good, new[..., :2], {}), ("(H, W, 3)", good, new[0], {}),
                ("no vertex", blank, new, {}), ("both a pitch", good, new, {"pitch": 40}),
                ("both a pitch", good, new, {"umbilicus": (500, 500)}),
                ("positive", good, new, {"pitch": 0, "umbilicus": (500, 500)}),
                ("positive", good, new, {"pitch": math.nan, "umbilicus": (500, 500)}),
                ("center line", good, new, {"pitch": 40, "umbilicus": (1, 2, 3)}),
                ("center line", good, new, {"pitch": 40, "umbilicus": (1, math.nan)}),
                ("center line", good, new, {"pitch": 40, "umbilicus": []}),
                ("two points at one z", good, new, {"pitch": 40, "umbilicus": [[1, 2, 3], [1, 4, 5]]}),
                ("jump must be", good, new, {"cfg": {"jump": math.nan}}),
                ("share", good, new, {"cfg": {"fold_max": 2}}), ("unknown", good, new, {"cfg": {"jmp": 2}})):
            with self.assertRaises(traceqa.TraceError, msg=text) as cm:
                traceqa.check_step(g, n, **kw)
            self.assertIn(text, str(cm.exception))

    def test_a_vertex_with_one_nan_counts_as_a_hole(self):
        _, new = grown()
        new[4, 4, 1] = np.nan
        self.assertEqual(self.faults(None, new)["vertices"], 143)

    def test_a_curved_center_line(self):
        good, new = grown()
        lean = np.array([[0, 500, 500], [130, 760, 500]], float)       # the center moves two voxels per voxel of z
        tilt = lambda g: g + np.stack([np.zeros(g.shape[:2]), 2 * g[..., 0], np.zeros(g.shape[:2])], -1)  # noqa: E731
        self.assertEqual(self.faults(tilt(good), tilt(new), pitch=40, umbilicus=lean)["verdict"], "OK")

    def test_guard_goes_back_to_the_last_good_grid(self):
        good, new = grown()
        bad = new.copy()
        bad[5, 9] += (0, 0, 80)
        said = []
        g = traceqa.Guard(log=said.append)
        self.assertIsNone(g.offer(bad))            # nothing good yet: there is no grid to continue from
        self.assertIs(g.offer(good), good)
        out = g.offer(bad)
        self.assertTrue(np.array_equal(out, good, equal_nan=True))
        out[:] = 0                                 # the caller may change what it gets
        self.assertTrue(np.array_equal(g.offer(good), good, equal_nan=True))
        self.assertEqual((g.rejected, g.last["verdict"]), (2, "NOTHING"))
        self.assertEqual([s["verdict"] for s in said], ["BAD", "OK", "BAD", "NOTHING"])
        with self.assertRaises(traceqa.TraceError):
            traceqa.Guard(pitch=40)


@unittest.skipIf(np is None, "numpy missing")
class FolderTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name) / "trace"
        self.d.mkdir()
        self.good, self.new = grown()
        self.bad = self.new.copy()
        self.bad[5, 9] += (0, 0, 80)

    def save(self, **grids):
        for name, g in grids.items():
            np.save(self.d / f"{name}.npy", g)

    def tifxyz(self, name, g, drop=(), folder=None):
        try:
            import tifffile
        except ImportError:  # pragma: no cover
            self.skipTest("tifffile missing")
        p = (folder or self.d) / name
        p.mkdir()
        g = np.where(np.isfinite(g), g, -1).astype("float32")
        for k, axis in enumerate("zyx"):
            if axis not in drop:
                tifffile.imwrite(p / f"{axis}.tif", g[..., k])
        return p

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = traceqa.main([str(a) for a in argv])
        return code, out.getvalue(), err.getvalue()

    def watch(self, *extra):
        return self.cli("watch", self.d, "--max-min", 0, *extra)

    def test_scan_judges_in_number_order(self):
        self.save(s2=self.good, s10=self.bad, s11=self.new)
        rows = traceqa.scan(self.d)
        self.assertEqual([(r["snapshot"], r["against"], r["verdict"]) for r in rows],
                         [("s2.npy", None, "OK"), ("s10.npy", "s2.npy", "BAD"), ("s11.npy", "s2.npy", "OK")])
        self.assertEqual(self.cli("scan", self.d)[0], 1)
        (self.d / "s10.npy").unlink()
        self.assertEqual(self.cli("scan", self.d)[0], 0)
        self.assertEqual(len(json.loads(self.cli("scan", self.d, "--json")[1])), 2)

    def test_a_folder_with_nothing_to_judge_does_not_pass(self):
        code, _, err = self.cli("scan", self.d)
        self.assertEqual(code, 3)
        self.assertIn("no snapshot", err)
        self.assertEqual(self.watch()[0], 3)
        self.save(s1=np.full((4, 4, 3), np.nan))
        self.assertEqual(self.cli("scan", self.d)[0], 3)
        self.assertEqual(self.watch()[0], 3)
        self.assertEqual(self.cli("scan", self.d / "none")[0], 2)

    def test_check_exit_codes(self):
        self.save(a=self.good, b=self.new, c=self.bad)
        a, b, c = (self.d / f"{n}.npy" for n in "abc")
        self.assertEqual(self.cli("check", a, b, "--pitch", 40, "--umbilicus", "500,500")[0], 0)
        self.assertEqual(self.cli("check", a, c)[0], 1)
        self.assertEqual(self.cli("check", a, a)[0], 3)
        self.assertEqual(json.loads(self.cli("check", a, c, "--json")[1])["n_jump"], 4)
        (self.d / "cut.npy").write_bytes(b.read_bytes()[:-40])
        (self.d / "none.npy").write_bytes(b"")
        (self.d / "note.txt").write_text("x")
        for bad in ("cut.npy", "none.npy", "missing.npy", "note.txt", "missing"):
            code, _, err = self.cli("check", a, self.d / bad)
            self.assertEqual(code, 2, bad)
            self.assertIn(bad, err)
        for extra in (["--pitch", 40], ["--umbilicus", "500,500"], ["--pitch", 40, "--umbilicus", "500"],
                      ["--pitch", 40, "--umbilicus", "a,b"], ["--jump", "nan"],
                      ["--pitch", 40, "--umbilicus-file", self.d / "note.txt"]):
            self.assertEqual(self.cli("check", a, b, *extra)[0], 2, extra)
        (self.d / "axis.json").write_text("[[0, 500, 500], [200, 500, 500]]")
        self.assertEqual(self.cli("check", a, b, "--pitch", 40, "--umbilicus-file", self.d / "axis.json")[0], 0)

    def test_tifxyz_folders(self):
        a, c = self.tifxyz("s1", self.good), self.tifxyz("s2", self.bad)
        self.assertEqual([r["verdict"] for r in traceqa.scan(self.d)], ["OK", "BAD"])
        self.assertEqual(traceqa.check_step(traceqa.load(a), traceqa.load(c))["n_jump"], 4)
        import tifffile
        mask = np.full((12, 12), 255, np.uint8)
        mask[5, 9] = 0                             # masked off, as VC3D would: the thrown vertex is gone
        tifffile.imwrite(c / "mask.tif", mask)
        self.assertEqual([r["verdict"] for r in traceqa.scan(self.d)], ["OK", "OK"])
        part = self.tifxyz("s3", self.new, drop="x")
        code, _, err = self.cli("scan", self.d)    # a folder that lacks x.tif is an error, not skipped
        self.assertEqual(code, 2)
        self.assertIn("x.tif", err)
        tifffile.imwrite(part / "x.tif", np.zeros((3, 3), "float32"))
        self.assertIn("differ in shape", self.cli("scan", self.d)[2])
        raw = (a / "x.tif").read_bytes()
        (a / "x.tif").write_bytes(raw[:-60])
        self.assertIn("x.tif", self.cli("scan", self.d)[2])

    def test_watch_quarantines_and_names_the_last_good_one(self):
        self.save(g001=self.good, g002=self.bad, g003=self.new)
        code, out, _ = self.watch("--quarantine", "--events", self.d.parent / "ev.jsonl")
        self.assertEqual(code, 1)
        self.assertIn("last good g003.npy", out)
        self.assertEqual(sorted(p.name for p in self.d.iterdir()),
                         ["_rejected", "g001.npy", "g003.npy", "rollback.json"])
        self.assertTrue(np.array_equal(np.load(self.d / "_rejected" / "g002.npy"), self.bad, equal_nan=True))
        rb = json.loads((self.d / "rollback.json").read_text())
        self.assertEqual((rb["bad"], rb["rollback_to"], rb["moved_to"]),
                         ("g002.npy", "g001.npy", os.path.join("_rejected", "g002.npy")))
        ev = [json.loads(s) for s in (self.d.parent / "ev.jsonl").read_text().splitlines()]
        self.assertEqual([(e["snapshot"], e["verdict"]) for e in ev],
                         [("g001.npy", "OK"), ("g002.npy", "BAD"), ("g003.npy", "OK")])

    def test_quarantine_never_replaces_or_follows_links(self):
        self.save(g1=self.good, g2=self.bad)
        box = self.d / "_rejected"
        box.mkdir()
        (box / "g2.npy").write_text("first")
        (box / "g2-2.npy").write_text("second")
        self.assertEqual(self.watch("--quarantine")[0], 1)
        self.assertEqual((box / "g2.npy").read_text() + (box / "g2-2.npy").read_text(), "firstsecond")
        self.assertTrue((box / "g2-3.npy").is_file())
        # a linked snapshot stays where it is, and so does its target
        outside = self.d.parent / "outside.npy"
        np.save(outside, self.bad)
        (self.d / "g4.npy").symlink_to(outside)
        code, out, _ = self.watch("--quarantine", "--overwrite")
        self.assertEqual(code, 1)
        self.assertIn("is a link; not moved", out)
        self.assertTrue((self.d / "g4.npy").is_symlink() and outside.is_file())
        with self.assertRaises(traceqa.TraceError):
            traceqa.quarantine(outside, self.d)
        self.assertTrue(outside.is_file())

    def test_quarantine_refuses_a_linked_box(self):
        self.save(g1=self.good, g2=self.bad)
        other = self.d.parent / "other"
        other.mkdir()
        (self.d / "_rejected").symlink_to(other)
        self.assertEqual(self.watch("--quarantine")[0], 2)
        self.assertEqual((list(other.iterdir()), (self.d / "g2.npy").is_file()), ([], True))
        with self.assertRaises(traceqa.TraceError):
            traceqa.quarantine(self.d / "g2.npy", self.d)

    def test_watch_replaces_no_file_unless_told(self):
        self.save(g1=self.good, g2=self.bad)
        rb, ev = self.d / "rollback.json", self.d.parent / "ev.jsonl"
        for f in (rb, ev):
            f.write_text("mine")
            code, _, err = self.watch("--events", ev)
            self.assertEqual((code, f.read_text()), (2, "mine"))
            self.assertIn("exists", err)
            f.unlink()
        self.assertEqual(self.watch("--events", self.d / "g1.npy", "--overwrite")[0], 2)
        self.assertEqual(self.watch("--events", ev)[0], 1)
        (self.d / "g2.npy").unlink()
        self.assertEqual(self.watch("--events", ev, "--overwrite")[0], 0)
        self.assertFalse(rb.exists())              # the earlier run's answer does not stand for this one
        rb.symlink_to(ev)
        self.assertEqual(self.watch("--overwrite")[0], 2)

    def test_watch_reads_late_and_rewritten_snapshots(self):
        self.save(g1=self.good)
        whole = self.d.parent / "whole.npy"
        np.save(whole, self.new)
        (self.d / "g2.npy").write_bytes(whole.read_bytes()[:-40])         # still being written
        looks = []

        def sleep(_):
            looks.append(1)
            if len(looks) == 1:
                (self.d / "g2.npy").write_bytes(whole.read_bytes())
            else:
                np.save(self.d / "g2.npy", self.bad * [1, 1, 1.0001])     # the same name, written again
                (self.d / "stop").write_text("")
        res = traceqa.watch(self.d, every=1, stop_file=self.d / "stop", say=lambda *_: None, sleep=sleep)
        self.assertEqual((res["judged"], res["bad"], res["good"], res["unreadable"]), (3, ["g2.npy"], "g1.npy", []))

    def test_rollback_never_names_a_file_that_was_written_over(self):
        for before, move in (({"a1": self.good}, True), ({"a1": self.good}, False), ({}, True), ({}, False)):
            with tempfile.TemporaryDirectory() as t:
                d = Path(t)
                for k, g in before.items():
                    np.save(d / f"{k}.npy", g)
                np.save(d / "auto.npy", self.new)

                def sleep(_, d=d):
                    np.save(d / "auto.npy", self.bad * [1, 1, 1.0001])
                    (d / "stop").write_text("")
                res = traceqa.watch(d, every=1, stop_file=d / "stop", move_bad=move, say=lambda *_: None, sleep=sleep)
                rb = json.loads((d / "rollback.json").read_text())
                want = "a1.npy" if before else None
                self.assertEqual((rb["bad"], rb["rollback_to"], res["good"]), ("auto.npy", want, want))
                self.assertTrue(want is None or (d / want).exists())

    def test_the_last_line_never_names_a_lost_file(self):
        fewer = self.good.copy()
        fewer[-1] = np.nan                         # nothing new: NOTHING, so no bad step follows
        for change in ("remove", "rewrite"):
            with tempfile.TemporaryDirectory() as t:
                d = Path(t)
                np.save(d / "a.npy", self.good)

                def sleep(_, d=d, change=change):
                    (d / "a.npy").unlink() if change == "remove" else np.save(d / "a.npy", fewer)
                    (d / "stop").write_text("")
                res = traceqa.watch(d, every=1, stop_file=d / "stop", say=lambda *_: None, sleep=sleep)
                self.assertEqual((res["bad"], res["good"]), ([], None), change)

    def test_a_snapshot_never_readable_is_not_a_pass(self):
        self.save(g1=self.good)
        (self.d / "g2.npy").write_bytes(b"")
        code, out, _ = self.watch()
        self.assertEqual(code, 3)
        self.assertIn("never readable: g2.npy", out)

    def test_events_to_stdout_are_json_lines_only(self):
        self.save(g1=self.good, g2=self.new)
        code, out, err = self.watch("--events", "-")
        self.assertEqual(code, 0)
        self.assertEqual([json.loads(s)["verdict"] for s in out.splitlines()], ["OK", "OK"])
        self.assertIn("last good g2.npy", err)

    def test_the_stop_file_and_times_are_checked(self):
        self.save(g1=self.good)
        (self.d / "stop").write_text("")
        self.assertEqual(self.watch("--stop-file", self.d / "stop")[0], 2)
        self.assertEqual(self.watch("--every", 0)[0], 2)

    def test_kit_command(self):
        from kit import cli
        self.save(a=self.good, b=self.bad)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["traceqa", "scan", str(self.d)]), 1)
        self.assertIn("b.npy: BAD: jump 4", out.getvalue())


if __name__ == "__main__":
    unittest.main()
