"""scripts/tracerspeed: decoding with kept keys and values against villa's own loop.

The comparison needs torch and VILLA_SRC, the vesuvius/src folder of a villa checkout, and skips without them; the
judge and the command's refusals need numpy only. Made-up inputs, random weights, CPU."""
import contextlib
import importlib.util
import io
import json
import os
import unittest
from pathlib import Path
from unittest import mock

try:
    import numpy as np
except ImportError:      # pragma: no cover
    raise unittest.SkipTest("needs numpy") from None
try:
    import torch
    torch.set_num_threads(1)
except ImportError:      # pragma: no cover
    torch = None

ROOT = Path(__file__).resolve().parents[1]
VILLA = os.environ.get("VILLA_SRC", "")
READY = torch is not None and Path(VILLA, "vesuvius/neural_tracing/autoreg_mesh/infer.py").is_file()
spec = importlib.util.spec_from_file_location("tracerspeed_check", ROOT / "scripts/tracerspeed/check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)
SMALL = {"decoder_depth": 2, "input_shape": [48, 48, 48], "crop_size": [48, 48, 48], "decoder_dim": 96}


def run_main(*args):
    """check.main with a small model, so that a test takes seconds."""
    real, out, err = check.run, io.StringIO(), io.StringIO()
    small = mock.patch.object(check, "run", lambda *a, **kw: real(*a, **kw, overrides=SMALL))
    with small, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = check.main(list(args))
    return code, out.getvalue(), err.getvalue()


class TestJudge(unittest.TestCase):
    def result(self, **change):
        r = dict(predicted_coarse_ids=np.arange(5), predicted_offset_bins=np.ones((5, 3), int),
                 predicted_continuation_vertices_local=np.ones((5, 3), np.float32),
                 stop_probabilities=np.full(5, 0.5, np.float32))
        return {**r, **change}

    def test_what_passes_and_what_does_not(self):
        ok = self.result()
        self.assertTrue(check.compare(ok, self.result())["pass"])
        xyz, nan = ok["predicted_continuation_vertices_local"], np.full((5, 3), np.nan, np.float32)
        near, far = xyz + 5e-4, xyz + 5e-3
        self.assertTrue(check.compare(ok, self.result(predicted_continuation_vertices_local=near))["pass"])
        for change in (dict(predicted_continuation_vertices_local=far), dict(predicted_continuation_vertices_local=nan),
                       dict(predicted_coarse_ids=np.arange(5)[::-1]), dict(predicted_offset_bins=np.zeros((5, 3), int)),
                       dict(stop_probabilities=np.full(5, 0.6, np.float32)), dict(predicted_coarse_ids=np.arange(4))):
            self.assertFalse(check.compare(ok, self.result(**change))["pass"], change)
        empty = {k: v[:0] for k, v in ok.items()}
        self.assertFalse(check.compare(empty, empty)["pass"])
        both_nan = self.result(predicted_continuation_vertices_local=nan)
        self.assertFalse(check.compare(both_nan, both_nan)["pass"])

    def test_refusals(self):
        code, out, err = run_main("--villa", "/no/such/folder")
        self.assertEqual((code, out), (2, ""))
        self.assertRegex(err, r"\Atracerspeed: [^\n]+\n\Z")
        for args in (("--grid", "0", "4"), ("--inputs", "0"), ("--prompt", "0"), ("--threads", "0"),
                     ("--direction", "in")):
            with self.assertRaises(SystemExit) as e, contextlib.redirect_stderr(io.StringIO()):
                check.main(["--villa", VILLA, *args])
            self.assertEqual(e.exception.code, 2)


@unittest.skipUnless(READY, "needs torch and VILLA_SRC")
class TestAgainstVilla(unittest.TestCase):
    def run_case(self, overrides=None, **kw):
        rec = check.run(VILLA, **{"grid": (3, 4), "prompt": 12, "inputs": 1, "overrides": {**SMALL, **(overrides or {})},
                                  **kw})
        self.assertTrue(rec["pass"], rec)
        self.assertEqual(rec["rows"][0]["vertices"], 12)
        return rec

    def test_each_direction_and_both_ways_to_predict(self):
        for direction, mode in (("left", "joint_pointer"), ("right", "axis_factorized"), ("up", "axis_factorized"),
                                ("down", "joint_pointer")):
            rec = self.run_case({"coarse_prediction_mode": mode}, direction=direction)
            self.assertEqual(rec["coarse_mode"], mode)

    def test_other_cross_attention_settings(self):
        self.run_case({"cross_attention_every_n_blocks": 2, "cross_attention_use_rope": False}, inputs=2)

    def model(self):
        check.villa_stub.install(VILLA)
        from vesuvius.neural_tracing.autoreg_mesh import config, model
        torch.manual_seed(7)
        return model.AutoregMeshModel(config.validate_autoreg_mesh_config(dict(SMALL)))

    def test_it_stops_where_villa_stops_and_gives_the_same_dict(self):
        m = self.model()
        torch.nn.init.normal_(m.stop_head.weight, std=0.5)
        from vesuvius.neural_tracing.autoreg_mesh import infer
        import autoreg_kv
        batch = check.made_up_batch(m, grid=(3, 6), prompt=12)
        m.train()                                               # both switch to eval and back
        stops = infer.infer_autoreg_mesh(m, batch, stop_probability_threshold=None)["stop_probabilities"]
        at = float(np.sort(stops)[-3])
        ref = infer.infer_autoreg_mesh(m, batch, stop_probability_threshold=at)
        new = autoreg_kv.infer_autoreg_mesh_cached(m, batch, stop_probability_threshold=at)
        self.assertTrue(m.training)
        self.assertLess(len(ref["predicted_coarse_ids"]), 18)
        self.assertEqual(sorted(ref), sorted(new))
        for k, v in ref.items():
            if isinstance(v, np.ndarray):
                self.assertEqual((v.dtype, v.shape), (new[k].dtype, new[k].shape), k)
                np.testing.assert_allclose(new[k], v, rtol=0, atol=1e-3, equal_nan=True, err_msg=k)
        self.assertIsNone(new["saved_tifxyz_path"])
        self.assertEqual(len(autoreg_kv.infer_autoreg_mesh_cached(m, batch, max_steps=4, stop_probability_threshold=None)
                             ["predicted_coarse_ids"]), 4)
        with self.assertRaisesRegex(ValueError, "max_steps must be positive"):
            autoreg_kv.infer_autoreg_mesh_cached(m, batch, max_steps=0)
        with self.assertRaisesRegex(ValueError, "model.eval"):
            autoreg_kv.CachedDecoder(m, None, None)
        two = {**batch, "volume": batch["volume"].repeat(2, 1, 1, 1, 1)}
        with self.assertRaisesRegex(ValueError, "batch size of 1"):
            autoreg_kv.infer_autoreg_mesh_cached(m, two)

    def test_a_decoder_that_forgets_fails_without_a_time(self):
        """The control: a cache that loses the first kept key gives other vertices."""
        check.villa_stub.install(VILLA)
        import autoreg_kv
        real = autoreg_kv.CachedDecoder.feed

        def forgets(self, emb, coords, valid, prefix=False):
            if not prefix:
                self.cache.key_valid[:, 0] = False
            return real(self, emb, coords, valid, prefix)

        with mock.patch.object(autoreg_kv.CachedDecoder, "feed", forgets):
            code, out, _ = run_main("--villa", VILLA, "--grid", "3", "4", "--prompt", "12", "--inputs", "1", "--json")
        rec = json.loads(out)
        self.assertEqual((code, rec["pass"]), (1, False))
        self.assertNotIn("villa_s", rec["rows"][0])

    def test_the_command(self):
        code, out, _ = run_main("--villa", VILLA, "--grid", "2", "3", "--prompt", "8", "--inputs", "1")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"6 vertices, same ids True, same bins True, .* pass; villa \d+\.\d+ s, cached \d")


if __name__ == "__main__":
    unittest.main()
