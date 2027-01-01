"""The TorchScript calls of scripts/vc3d/torchscript_infer.py and scripts/ane/ on a torch with the public torch.jit names
(2.15 and older) and on one that keeps only the hidden code (2.16)."""
import contextlib
import importlib.util
import inspect
import io
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
FILES = ("scripts/vc3d/torchscript_infer.py", "scripts/ane/inkpreview.py", "scripts/ane/convert.py",
         "scripts/ane/export_ckpt.py")
try:
    import numpy as np
except ImportError:
    np = None
try:
    import torch
except ImportError:
    torch = None


def load(rel):
    spec = importlib.util.spec_from_file_location("ts_" + Path(rel).stem, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@unittest.skipIf(np is None, "needs numpy")
class Names(unittest.TestCase):
    def test_the_four_scripts_carry_the_same_helper(self):
        src = [inspect.getsource(load(f).jit_part) for f in FILES]
        self.assertEqual(len(set(src)), 1)
        for f in FILES:                                      # and nothing calls the public names past it
            self.assertNotRegex((ROOT / f).read_text(encoding="utf-8"), r"torch\.jit\.(load|save|trace|script)\(")

    def test_public_name_first_and_a_plain_stop_when_torch_has_neither(self):
        part = load(FILES[0]).jit_part
        fake = types.SimpleNamespace(__version__="9.9", jit=types.SimpleNamespace(load="public"))
        self.assertEqual(part(fake, "load", "_serialization"), "public")
        del fake.jit.load
        with self.assertRaisesRegex(SystemExit, "torch 9.9 has no TorchScript load: install torch 2.15.0"):
            part(fake, "load", "_no_such_module")

    @unittest.skipIf(torch is None, "needs torch")
    def test_export_then_run(self):
        """export_ckpt.py on a stand-in for villa's configure_model; the trace then runs in inkpreview's backend."""
        torch.manual_seed(0)
        net = torch.nn.Sequential(torch.nn.Conv3d(1, 2, (5, 3, 3), padding=(0, 1, 1)),
                                  torch.nn.InstanceNorm3d(2, affine=True), torch.nn.Conv3d(2, 1, 1))
        names = ["vesuvius", "vesuvius.ink_detection", "vesuvius.ink_detection.inference",
                 "vesuvius.ink_detection.inference.infer"]
        mods = {n: types.ModuleType(n) for n in names}
        mods[names[-1]].configure_model = lambda a: types.SimpleNamespace(model=net, patch_size=32, input_depth=5)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules, mods), \
                mock.patch.dict(os.environ, {"SPLIT": "0"}):
            out, said = os.path.join(tmp, "t.pt"), io.StringIO()
            with contextlib.redirect_stdout(said):
                self.assertEqual(load("scripts/ane/export_ckpt.py").main(["ck", out, "2"]), 0)
            self.assertLess(json.loads(said.getvalue().splitlines()[-1])["swap_maxdiff"], 1e-4)
            b = load("scripts/ane/inkpreview.py").TorchScriptBackend(out, device="cpu", input_shape=(2, 1, 5, 32, 32))
        x = np.random.default_rng(1).normal(size=(2, 1, 5, 32, 32)).astype(np.float32)
        with torch.no_grad():
            np.testing.assert_allclose(b.run(x), net.eval()(torch.from_numpy(x)).numpy(), atol=1e-4)


if __name__ == "__main__":
    unittest.main()
