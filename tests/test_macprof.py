"""kit.macprof: core split, thread counts by mode, the saved profile, the probes and the CLI."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from kit import macprof as P

M1PRO = {"hw.nperflevels": "2", "hw.perflevel0.name": "Performance", "hw.perflevel0.physicalcpu": "8",
         "hw.perflevel0.l2cachesize": str(12 * 2 ** 20), "hw.perflevel1.name": "Efficiency",
         "hw.perflevel1.physicalcpu": "2", "hw.perflevel1.l2cachesize": str(4 * 2 ** 20),
         "hw.memsize": str(16 * 2 ** 30), "machdep.cpu.brand_string": "Apple M1 Pro", "hw.model": "MacBookPro18,3",
         "hw.physicalcpu": "10"}
# A made-up chip with two kinds of core that are both fast, and no efficiency cores.
TWO_FAST = {"hw.nperflevels": "2", "hw.perflevel0.name": "Super", "hw.perflevel0.physicalcpu": "6",
         "hw.perflevel1.name": "Performance", "hw.perflevel1.physicalcpu": "12", "hw.memsize": str(48 * 2 ** 30),
         "machdep.cpu.brand_string": "Made-up chip", "hw.physicalcpu": "18"}
IOREG = '| |   "gpu-core-count" = 16\n'


def mac(sysctl, ioreg=IOREG):
    return P.hardware(sysctl=sysctl, ioreg_text=ioreg, system="Darwin")


class Hardware(unittest.TestCase):
    def test_m1_pro(self):
        hw = mac(M1PRO)
        self.assertEqual((hw["chip"], hw["p_cores"], hw["e_cores"], hw["top_cores"]), ("Apple M1 Pro", 8, 2, 8))
        self.assertEqual((hw["memory_gb"], hw["gpu_cores"]), (16, 16))
        self.assertEqual([l["l2_mb"] for l in hw["levels"]], [12.0, 4.0])

    def test_a_chip_with_two_fast_kinds_has_no_efficiency_cores(self):
        hw = mac(TWO_FAST, ioreg="")
        self.assertEqual((hw["p_cores"], hw["e_cores"], hw["top_cores"], hw["gpu_cores"]), (18, 0, 6, None))

    def test_the_names_decide_which_kind_is_efficiency(self):
        hw = mac(dict(TWO_FAST, **{"hw.perflevel0.name": "Performance", "hw.perflevel1.name": "Efficiency"}))
        self.assertEqual((hw["p_cores"], hw["e_cores"]), (6, 12))

    def test_unnamed_levels_take_the_last_as_efficiency(self):
        self.assertEqual(P.split_cores([{"cores": 8}, {"cores": 2}]), {"p_cores": 8, "e_cores": 2, "top_cores": 8})
        self.assertEqual(P.split_cores([], 4), {"p_cores": 4, "e_cores": 0, "top_cores": 4})

    def test_gpu_core_parser(self):
        self.assertEqual(P.parse_gpu_cores('"gpu-core-count" = 20'), 20)
        self.assertIsNone(P.parse_gpu_cores("nothing"))


class Threads(unittest.TestCase):
    def test_m1_pro_counts(self):
        hw = mac(M1PRO)
        self.assertEqual([P.formula_threads(hw, m) for m in P.MODES], [8, 6, 2])
        self.assertEqual(P.sweep_counts(hw), [1, 2, 6, 8, 10])

    def test_counts_with_two_fast_kinds(self):
        hw = mac(TWO_FAST)
        self.assertEqual([P.formula_threads(hw, m) for m in P.MODES], [18, 14, 12])
        self.assertEqual(P.sweep_counts(hw), [1, 6, 14, 18])

    def test_small_machine_floors(self):
        hw = {"p_cores": 2, "e_cores": 0, "levels": []}
        self.assertEqual([P.formula_threads(hw, m) for m in P.MODES], [2, 2, 1])
        with self.assertRaises(ValueError):
            P.formula_threads(hw, "turbo")

    def test_heavy_takes_the_measured_profile_for_this_chip_only(self):
        hw = mac(M1PRO)
        self.assertEqual(P.threads_for("heavy", hw, {"best_threads": 7}), (7, "measured"))
        self.assertEqual(P.threads_for("light", hw, {"best_threads": 7}), (6, "cores"))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "profile.json")
            with open(path, "w") as f:
                json.dump({"kind": P.PROFILE_KIND, "chip": "Made-up chip", "p_cores": 18, "best_threads": 16}, f)
            self.assertIsNone(P.load_profile(hw, path))
            with open(path, "w") as f:
                json.dump({"kind": P.PROFILE_KIND, "chip": "Apple M1 Pro", "p_cores": 8, "best_threads": 8}, f)
            self.assertEqual(P.load_profile(hw, path)["best_threads"], 8)
            with mock.patch.dict(os.environ, {P.HOME_VAR: d}):
                self.assertEqual(P.threads_for("heavy", hw), (8, "measured"))

    def test_env_never_sets_mps_fallback(self):
        hw = mac(M1PRO)
        env, meta = P.env_for("light", hw, {})
        self.assertEqual(env["OMP_NUM_THREADS"], "6")
        self.assertEqual(env["VECLIB_MAXIMUM_THREADS"], "6")
        self.assertEqual(env["PYTORCH_MPS_HIGH_WATERMARK_RATIO"], "0.8")
        self.assertLessEqual(float(env["PYTORCH_MPS_LOW_WATERMARK_RATIO"]),          # torch refuses to start otherwise
                             float(env["PYTORCH_MPS_HIGH_WATERMARK_RATIO"]))
        self.assertNotIn("PYTORCH_ENABLE_MPS_FALLBACK", env)
        heavy, _ = P.env_for("heavy", hw, {})
        self.assertFalse([k for k in heavy if "WATERMARK" in k])
        self.assertEqual(meta["threads"], 6)


class Bench(unittest.TestCase):
    def test_pick_best_prefers_fewer_threads_within_tolerance(self):
        rows = [{"threads": 1, "g": 50}, {"threads": 6, "g": 196}, {"threads": 8, "g": 200}, {"threads": 10, "g": 150},
                {"threads": 2, "error": "x"}]
        self.assertEqual(P.pick_best(rows, "g"), 6)
        self.assertEqual(P.pick_best(rows, "g", tolerance=0.0), 8)
        self.assertIsNone(P.pick_best([{"threads": 1}], "g"))

    def test_probe_sizes_are_prepended(self):
        src = P._probe_src("print(N, K)", "quick")
        self.assertIn("N = 1024\n", src)
        self.assertTrue(src.endswith("print(N, K)"))
        self.assertIn("N = 2048\n", P._probe_src("", "quick", mps=True))

    def test_run_probe_sets_threads_and_reports_errors(self):
        r = P.run_probe("import os, json; print(json.dumps({'t': os.environ['VECLIB_MAXIMUM_THREADS']}))", 3)
        self.assertEqual(r, {"t": "3"})
        self.assertIn("error", P.run_probe("raise SystemExit('boom')", 1))
        self.assertIn("error", P.run_probe("print('not json')", 1))

    def test_quick_bench_off_a_mac(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("numpy not installed")
        hw = {"system": "Linux", "chip": "test", "p_cores": 1, "e_cores": 0, "levels": []}
        rec = P.bench("quick", hw=hw)
        self.assertEqual([r["threads"] for r in rec["numpy"]], [1])
        self.assertGreater(rec["numpy"][0]["matmul_float32_gflops"], 0)
        self.assertIsNone(rec["mps"])
        self.assertEqual(rec["best_threads"]["numpy_matmul_float32"], 1)
        prof = P.profile_from(rec)
        self.assertEqual((prof["chip"], prof["best_threads"]), ("test", 1))


class Cli(unittest.TestCase):
    def test_env_and_show(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = P.main(["env", "light", "--json"])
        self.assertEqual(code or 0, 0)
        got = json.loads(out.getvalue())
        self.assertEqual(got["mode"], "light")
        self.assertEqual(got["env"]["OMP_NUM_THREADS"], str(got["threads"]))
        out = io.StringIO()
        with redirect_stdout(out):
            P.main(["show", "--json", "--python", sys.executable])
        self.assertIn("hardware", json.loads(out.getvalue()))


class Saving(unittest.TestCase):
    """bench with made-up timings, on a made-up Mac."""

    def bench(self, d, *argv, best=6):
        rec = {"schema": 1, "kind": P.KIND, "at": "2026-12-25T00:00:00+00:00", "hardware": mac(M1PRO), "numpy": [],
               "torch_cpu": [], "qos": [], "mps": None, "best_threads": {"numpy": best}, "load1_before": 0,
               "load1_after": 0, "failed": [] if best else ["numpy@1: x"]}
        with mock.patch.dict(os.environ, {P.HOME_VAR: os.path.join(d, "home")}), \
                mock.patch.object(P, "bench", return_value=rec) as ran, \
                mock.patch.object(P.platform, "system", return_value="Darwin"), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return P.main(["bench", *argv]), ran.called

    def read(self, *parts):
        with open(os.path.join(*parts)) as f:
            return f.read()

    def test_a_second_bench_replaces_its_own_files_only(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.bench(d, "--out", os.path.join(d, "out")), (0, True))
            self.assertEqual(self.bench(d, "--out", os.path.join(d, "out"), "--quick")[0], 0)
            self.assertEqual(json.loads(self.read(d, "home", "profile.json"))["best_threads"], 6)
            self.assertEqual(self.bench(d, best=None)[0], 4)              # failed probes keep the good profile
            self.assertEqual(json.loads(self.read(d, "home", "profile.json"))["best_threads"], 6)

    def test_somebody_elses_file_stops_the_bench_before_it_runs(self):
        for where, name in (("out", "macprof-bench.json"), ("home", "macprof-bench.json"), ("home", "profile.json")):
            for text in ("my notes", '{"name": "my profile"}'):
                with self.subTest(where=where, name=name, text=text), tempfile.TemporaryDirectory() as d:
                    os.makedirs(os.path.join(d, where))
                    with open(os.path.join(d, where, name), "w") as f:
                        f.write(text)
                    self.assertEqual(self.bench(d, "--out", os.path.join(d, "out")), (2, False))
                    self.assertEqual(self.read(d, where, name), text)
                    self.assertEqual(os.listdir(os.path.join(d, where)), [name])

    def test_a_folder_that_cannot_be_made_stops_the_bench_before_it_runs(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("out", "home"):
                with open(os.path.join(d, name), "w") as f:
                    f.write("a file, not a folder")
                self.assertEqual(self.bench(d, "--out", os.path.join(d, "out")), (2, False))
                self.assertEqual(self.read(d, name), "a file, not a folder")
                os.remove(os.path.join(d, name))

    def test_show_says_when_the_python_does_not_answer(self):
        for extra in ([], ["--json"]):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(P.main(["show", "--python", "/no/such/python", *extra]), 4)
            self.assertIn("could not ask /no/such/python", out.getvalue())

    def test_the_default_folder_is_a_cache(self):
        with mock.patch.dict(os.environ, {"HOME": "/h"}):
            os.environ.pop(P.HOME_VAR, None)
            self.assertEqual(P.home(), "/h/.cache/macprof")

    def test_the_record_names_neither_the_machine_nor_the_user(self):
        self.assertNotIn("host", mac(M1PRO))


class SandboxWarning(unittest.TestCase):
    def test_show_warns_when_apple_silicon_has_no_mps(self):
        s = {"hardware": dict(mac(M1PRO), machine="arm64"), "python": "py", "profile": None,
             "libraries": {"numpy": "2.5.3", "blas": "accelerate", "torch": "2.14.1", "mps": False},
             "env": {m: {"threads": 1, "source": "cores"} for m in P.MODES}}
        self.assertTrue(any("sandbox" in line for line in P._lines_show(s)))
        s["libraries"]["mps"] = True
        self.assertFalse(any("sandbox" in line for line in P._lines_show(s)))


if __name__ == "__main__":
    unittest.main()
