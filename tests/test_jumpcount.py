"""scripts/jumpcount/jumpcount.py: made-up cases with known counts, and every refusal can fail. Made-up data only."""
import ast
import contextlib
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import numpy as np
    import scipy  # noqa: F401
except ImportError:
    np = None

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "scripts/jumpcount/jumpcount.py"
PAGE = ROOT / "docs/tools/jumpcount.md"
TESTED = "cda790f4d3929bb510a80d8f996575781a1b440a8db92e7b3d74082975545c77"


def load(path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("jc_" + path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cases(C):
    """{name: (points, mask, V, N, side)}: loose pieces on a made-up roll, in shuffled order."""
    side, out = 128, {}
    H = C.roll(side, seed=3)
    exact, N = C.grid(H)
    ref = [k for k in range(len(H)) if H[k].min() >= 8 and H[k].max() <= side - 9]
    V, N = exact[ref][:, ::4, ::4], N[ref][:, ::4, ::4]
    z, x = np.mgrid[:side, :side]
    block = (abs(z - 64) < 24) & (abs(x - 60) < 24)
    core = (abs(z - 64) < 18) & (abs(x - 60) < 18)

    def put(name, found, extra=(), lost=(), V=V):
        M = (found >= 0) & (found <= side - 1)
        for k, m in lost:
            M[k] &= ~m
        P = C.grid(np.concatenate([found, *[h[None] for h, _ in extra]]))[0]
        P[..., 1] += np.random.default_rng(5).normal(0, 0.2, P.shape[:3])
        M = np.concatenate([M, *[m[None] for _, m in extra]])
        o = np.random.default_rng(6).permutation(len(P))
        out[name] = (P[o], M[o], V, N, side)

    a, b = ref[3], ref[4]
    put("clean", H)
    put("moved by one voxel", H + 1)
    put("hole", H, lost=[(a, (z - 64) ** 2 + (x - 64) ** 2 < 400)])
    put("jump", H, [(H[b], core)], [(a, block)])
    put("two jumps", H, [(H[b], core), (H[ref[0]], core)], [(a, block), (ref[1], block)])
    put("jump out of the reference", H, [(H[ref[0] - 1], core)], [(ref[0], block)])
    put("traded pieces", H, [(H[b], core), (H[a], core)], [(a, block), (b, block)])
    ramp = np.clip((40 - np.maximum(abs(z - 64), abs(x - 60))) / 20, 0, 1)
    slope = H.copy()
    slope[a] += ramp * (H[b] - H[a])
    put("sloped jump", slope)
    swap = slope.copy()
    swap[b] += ramp * (H[a] - H[b])
    put("sloped trade", swap)
    put("stray copy over a narrow break", H, [(H[b] + 1, core)], [(a, abs(x - 60) < 3)])
    for share in (0.5, 1.0):
        Hm = H[ref].copy()
        Hm[3][block] += (share * (H[b] - H[a]))[block]
        put(f"reference moved by {share}", H, V=C.grid(Hm)[0][:, ::4, ::4])
    return out


@unittest.skipIf(np is None, "needs numpy and scipy")
class Rule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.C = load(FILE)
        cls.cases = cases(cls.C)
        cls.cls = {k: cls.run_case(k) for k in cls.cases}

    @classmethod
    def run_case(cls, name):
        v = cls.cases[name]
        return cls.C.follow(*v[:4], side=v[4])[0]

    def test_each_made_up_case_gives_its_count(self):
        n = {k: len(self.C.events(c == self.C.JUMP)) for k, c in self.cls.items()}
        one = ("clean", "moved by one voxel", "hole", "jump", "two jumps", "traded pieces", "jump out of the reference",
               "stray copy over a narrow break", "reference moved by 1.0")
        self.assertEqual({k: n[k] for k in one}, {"clean": 0, "moved by one voxel": 0, "hole": 0, "jump": 1, "two jumps": 2,
                                                  "traded pieces": 0, "jump out of the reference": 0,
                                                  "stray copy over a narrow break": 0, "reference moved by 1.0": 0})
        self.assertGreaterEqual(n["sloped jump"], 1)
        self.assertGreaterEqual(n["sloped trade"], 2)
        self.assertEqual({int(c) for v in self.cls.values() for c in np.unique(v)}, {-1, 0, 1, 2, 3})
        self.assertTrue((self.cls["reference moved by 0.5"] == self.C.DOUBT).any())

    def test_a_changed_rule_is_noticed(self):
        for name, value, case in (("BAND", 0, "jump"), ("NEAR", 0.05, "moved by one voxel"), ("FIT", 1.1, "jump"),
                                  ("RIM", 1.1, "jump"), ("MARGIN", 9, "clean"), ("LATERAL", 4.0, "hole")):
            with self.subTest(name), mock.patch.object(self.C, name, value):
                self.assertFalse(np.array_equal(self.run_case(case), self.cls[case]))

    def test_the_rule_is_the_one_that_was_tested(self):
        """0.84 and 0.03 belong to exactly this text. Whoever changes it needs a new test on made-up crops first."""
        text = FILE.read_text(encoding="utf-8")
        part = text[text.index("# ------------------------------------------------------------------ the tested counter"):
                    text.index("# ------------------------------------------------------------------ refusals")]
        self.assertEqual(hashlib.sha256(part.encode()).hexdigest(), TESTED)


@unittest.skipIf(np is None, "needs numpy and scipy")
class Refusals(unittest.TestCase):
    """One wrong input for each check. Without its check none of them is refused for that reason."""
    @classmethod
    def setUpClass(cls):
        cls.C = load(FILE)
        cls.good = cls.C.example()[0]

    def wrong(self):
        g = self.good
        nan = g["points"].copy()
        nan[tuple(np.argwhere(g["mask"])[0])] = np.nan
        Vn = g["V"].copy()
        Vn[1, 2, 3, 0] = np.nan
        few = np.zeros_like(g["mask"])
        few[:, :20, :20] = g["mask"][:, :20, :20]
        part = g["V"].copy()                               # over two fifths of each sheet, half a spacing off
        part[:-1, :, :13] = (g["V"][1:] + g["V"][:-1])[:, :, :13] / 2
        xyz = lambda a: a[..., ::-1]
        return [
            ("types", "words", {"points": g["points"].astype(str)}), ("types", "mask of sevens", {"mask": g["mask"] * 7}),
            ("shapes", "points channels first", {"points": np.moveaxis(g["points"], -1, 0)}),
            ("shapes", "mask of another grid", {"mask": g["mask"][:, 1:]}),
            ("shapes", "V as one list", {"V": g["V"].reshape(-1, 3)}), ("shapes", "N of fewer sheets", {"N": g["N"][1:]}),
            ("sheets", "one sheet", {"V": g["V"][:1], "N": g["N"][:1]}),
            ("empty", "empty mask", {"mask": np.zeros_like(g["mask"])}),
            ("finite", "one NaN point", {"points": nan}), ("finite", "no finite point", {"points": g["points"] * np.nan}),
            ("finite", "NaN vertex", {"V": Vn}), ("finite", "NaN normal", {"N": g["N"] * np.nan}),
            ("units", "long normals", {"N": g["N"] * 2}),
            ("frame", "scan coordinates", {"V": g["V"] + 5000, "points": g["points"] + 5000}),
            ("step", "a vertex every 8 voxels", {"V": g["V"][:, ::2, ::2], "N": g["N"][:, ::2, ::2]}),
            ("density", "a point every 2 voxels", {"points": g["points"][:, ::2, ::2], "mask": g["mask"][:, ::2, ::2]}),
            ("axes", "normals as x, y, z", {"N": xyz(g["N"][..., [1, 0, 2]])}),
            ("order", "sheets shuffled", {"V": g["V"][[0, 2, 1, 3]], "N": g["N"][[0, 2, 1, 3]]}),
            ("order", "a sheet twice", {"V": g["V"][[0, 1, 1, 2]], "N": g["N"][[0, 1, 1, 2]]}),
            ("seen", "points in another axis order", {"points": g["points"][..., [1, 0, 2]]}),
            ("seen", "almost nothing found", {"mask": few}),
            ("doubt", "reference half a spacing off in places", {"V": part}),
        ]

    def code(self, change):
        try:
            self.C.count(**{**self.good, **change})
        except self.C.Refused as err:
            self.assertTrue(str(err))
            return err.code
        except Exception as err:                           # a crash is not a refusal
            return type(err).__name__
        return None

    def test_the_right_input_is_counted(self):
        self.assertIsNone(self.code({}))

    def test_each_wrong_input_is_refused_for_its_reason(self):
        for code, name, change in self.wrong():
            with self.subTest(name):
                self.assertEqual(self.code(change), code)

    def test_each_refusal_hangs_on_its_own_check(self):
        seen = set()
        for code, name, change in self.wrong():
            seen.add("check_" + code)
            with self.subTest(name):
                less = {k: [c for c in getattr(self.C, k) if c.__name__ != "check_" + code] for k in ("BEFORE", "AFTER")}
                with mock.patch.multiple(self.C, **less), np.errstate(all="ignore"):
                    self.assertNotEqual(self.code(change), code)
        self.assertEqual(seen, {c.__name__ for c in self.C.BEFORE + self.C.AFTER})

    def test_points_as_x_y_z_are_refused(self):
        """The rolls on which a reviewer got 46 and more jumps for one; without the bar for doubt they are counted."""
        for seed in (2, 4):
            g = self.C.example(side=192, seed=seed)[0]
            with self.subTest(seed):
                with self.assertRaisesRegex(self.C.Refused, "axis order") as e:
                    self.C.count(**{**g, "points": g["points"][..., ::-1]})
                self.assertEqual(e.exception.code, "doubt")
                with mock.patch.object(self.C, "AFTER", [self.C.check_seen]):
                    self.assertGreater(self.C.count(**{**g, "points": g["points"][..., ::-1]})["jumps"], 20)
                self.assertEqual(self.C.count(**g)["jumps"], 1)

    def test_ragged_lists_are_refused(self):
        self.assertEqual(self.code({"points": [[[0, 1, 2]], [[0, 1, 2], [3, 4, 5]]]}), "shapes")

    def test_a_slide_of_more_than_half_a_piece_counts_as_none(self):
        """The limit that the page and the printed line name; the frozen rule is not changed for it."""
        H = self.C.roll(128)
        P, N = self.C.grid(H)
        ref = [k for k in range(len(H)) if H[k].min() >= 8 and H[k].max() <= 119]
        a, x = ref[len(ref) // 2], np.arange(128)
        for share, want in ((0.3, 1), (0.7, 0)):
            slid = H.copy()
            slid[a] += np.clip((x - 128 * (1 - share)) / 10 + 0.5, 0, 1) * (H[a + 1] - H[a])
            r = self.C.count(self.C.grid(slid)[0], (slid >= 0) & (slid <= 127), P[ref][:, ::4, ::4], N[ref][:, ::4, ::4], 128)
            with self.subTest(share):
                self.assertEqual(r["jumps"], want)

    def test_a_missing_reference_sheet_is_noted(self):
        g, k = self.good, len(self.good["V"]) // 2
        said = lambda r: any("may be missing" in n for n in r["notes"])
        self.assertFalse(said(self.C.count(**g)))
        r = self.C.count(**{**g, "V": np.delete(g["V"], k, 0), "N": np.delete(g["N"], k, 0)})
        self.assertTrue(any(f"missing after sheet {k - 1}:" in n for n in r["notes"]))

    def test_unsigned_whole_numbers_are_read_as_numbers(self):
        g, far = self.good, 30
        self.assertGreater(g["V"].min() + far, 0)
        d = {**g, "points": g["points"] + far, "side": g["side"] + 2 * far}
        got = [self.C.count(**{**d, "V": np.rint(g["V"] + far).astype(t)}) for t in (float, np.uint16)]
        self.assertEqual(got[0], got[1])
        self.assertEqual(got[0]["jumps"], 1)

    def test_side(self):
        for side in (0, -1, 12.5, True, float("nan"), float("inf"), None, "128"):
            self.assertEqual(self.code({"side": side}), "side")


@unittest.skipIf(np is None, "needs numpy and scipy")
class CommandLine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.C = load(FILE)

    def call(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.C.main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def test_the_file_runs_alone_and_finds_what_it_planted(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "jumpcount.py").write_bytes(FILE.read_bytes())
            p = subprocess.run([sys.executable, "-I", "jumpcount.py", "example", "--out", "roll.npz"], cwd=d, text=True,
                               capture_output=True, timeout=300)
            self.assertEqual((p.returncode, p.stderr), (0, ""))
            page = PAGE.read_text(encoding="utf-8")
            self.assertIn(p.stdout.strip(), page)          # the page shows the real output
            code, out, _ = self.call("count", Path(d) / "roll.npz", "--json")
            self.assertEqual((code, json.loads(out)["jumps"]), (0, 1))

    def test_both_numbers_always_stand_with_the_count(self):
        d, _ = self.C.example()
        for change in ({}, {"points": d["points"][..., :]}):
            r = self.C.count(**{**d, **change})
            self.assertEqual((r["test"]["found"], r["test"]["invented_per_crop"]), (0.84, 0.03))
            for word in ("0.84", "0.03", "made-up", "three sets that had a bar", "two places", "wrong reference", "count as none"):
                self.assertIn(word, self.C.text(r))

    def test_the_example_says_when_it_went_wrong(self):
        with mock.patch.object(self.C, "FIT", 1.1):
            code, out, _ = self.call("example")
        self.assertEqual(code, 1)
        self.assertIn("NOT as planted", out)

    def test_unreadable_files_are_refused_without_a_count(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "text.npz").write_text("no archive")
            np.savez(d / "part.npz", points=np.zeros(3))
            np.savez(d / "objects.npz", **{k: np.array([{}], dtype=object) for k in ("points", "mask", "V", "N")})
            np.save(d / "one.npy", np.zeros(3))
            whole = io.BytesIO()
            np.savez_compressed(whole, **self.C.example()[0])
            bad = bytearray(whole.getvalue())
            bad[2000:2600] = bytes(600)
            (d / "damaged.npz").write_bytes(bad)
            self.assertEqual(self.call("example", "--out", d / "no folder" / "a.npz")[0], 2)
            np.savez(d / "side.npz", **{**self.C.example()[0], "side": np.array([1, 2])})
            for name in ("missing.npz", "text.npz", "part.npz", "objects.npz", "one.npy", "side.npz", "damaged.npz"):
                with self.subTest(name):
                    code, out, err = self.call("count", d / name, "--json")
                    self.assertEqual((code, json.loads(out)["jumps"]), (2, None))
                    self.assertIn("refused, no count", err)

    def test_what_was_not_seen_is_said(self):
        d, _ = self.C.example()
        cls = self.C.follow(d["points"], d["mask"], d["V"], d["N"], side=128)[0]
        cls[2][cls[2] >= 0] = self.C.HOLE
        r = self.C.report(cls, d["mask"], d["V"], d["N"], 128)
        self.assertEqual(r["sheets_not_seen"], [2])
        self.assertIn("[2]", self.C.text(r))

    def test_only_numpy_scipy_and_the_standard_library(self):
        names = {(n.module or "").split(".")[0] if isinstance(n, ast.ImportFrom) else a.name.split(".")[0]
                 for n in ast.walk(ast.parse(FILE.read_text(encoding="utf-8"))) if isinstance(n, (ast.Import, ast.ImportFrom))
                 for a in n.names}
        self.assertLessEqual(names - {"numpy", "scipy"}, set(sys.stdlib_module_names))


if __name__ == "__main__":
    unittest.main()
