"""scripts/vc3d/torchscript_infer.py --resume: a run stopped after some rows and resumed gives the same bytes as an
unbroken --resume run; without --resume the output matches within one uint8 step (batches then span rows); a rerun
with other settings is refused; empty patches stay skipped. A tiny traced model on a synthetic zarr, CPU."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "scripts" / "vc3d"
sys.path.insert(0, str(HERE))
try:
    import numpy as np
    import torch
    import zarr
    import torchscript_infer as T
    MISSING = None
except ImportError as e:            # skip in the class decorator: the CI shard runner cannot load a module-level skip
    MISSING = str(e)

if MISSING is None:
    class Tiny(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.c = torch.nn.Conv3d(1, 4, 3, padding=1)
            self.o = torch.nn.Conv3d(4, 1, 1)

        def forward(self, x):
            return self.o(torch.relu(self.c(x))).mean(2)        # (B, 1, H, W) logits


def make_zarr(path, layers=22, h=600, w=520, seed=0):
    rng = np.random.default_rng(seed)
    vol = rng.integers(20, 230, size=(layers, h, w), dtype=np.uint8)
    vol[:, :, 256:] = 0                                          # no surface here: its patches are skipped
    g = zarr.open_group(str(path), mode="w")
    a = g.create_array("0", shape=vol.shape, chunks=(layers, 128, 128), dtype="uint8")
    a[:] = vol
    return vol


@unittest.skipIf(MISSING is not None, f"needs numpy, torch and zarr: {MISSING}")
class ResumeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.manual_seed(0)
        cls.tmp = Path(tempfile.mkdtemp())
        cls.zarr = cls.tmp / "surf.zarr"
        make_zarr(cls.zarr)
        net = torch.jit.trace(Tiny().eval(), torch.zeros(2, 1, 17, 128, 128))
        cls.model = str(cls.tmp / "tiny.pt")
        torch.jit.save(net, cls.model, _extra_files={"meta.json": json.dumps({"input_depth": 17})})
        cls.box, cls.win = (0, 600, 0, 520), (1, 22)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def go(self, out, **kw):
        return T.run(str(self.zarr), self.model, str(out), self.box, self.win, "f", stride=96, batch=5,
                     threads=2, log_every=0, **kw)

    def test_resumed_equals_unbroken(self):
        a, b = self.tmp / "a.npy", self.tmp / "b.npy"
        self.go(a, resume=True)
        part = self.go(b, resume=True, stop_after_rows=2)
        self.assertTrue(part["partial"])
        self.assertTrue(os.path.isdir(str(b) + ".rows"))
        info = self.go(b, resume=True)
        self.assertEqual(np.load(a).tobytes(), np.load(b).tobytes())
        self.assertFalse(os.path.exists(str(b) + ".rows"), "the row files are removed once the map is written")
        self.assertGreater(info["patches_skipped_empty"], 0)
        self.assertEqual(info["rows_resumed"], 2)

    def test_kill_mid_row_then_resume(self):
        """A kill inside a row (a batch already run and added) must not count that row twice: a resumed run gives
        the same bytes as an unbroken one wherever the kill lands."""
        a = self.tmp / "ka.npy"
        ref = self.go(a, resume=True)
        for kill in (3, 7, 12, 16):                     # 18 patches, 3 a row, batch 5 or the row end: kills in rows 1 to 6
            b = self.tmp / f"kb{kill}.npy"
            with self.assertRaises(RuntimeError):
                self.go(b, resume=True, fail_after_patches=kill)
            info = self.go(b, resume=True)
            self.assertEqual(np.load(a).tobytes(), np.load(b).tobytes(), f"kill after {kill} patches")
            self.assertEqual(info["patches_run"], ref["patches_run"])
        c = self.tmp / "kc.npy"                          # two kills in a row of runs
        for kill in (4, 6):
            with self.assertRaises(RuntimeError):
                self.go(c, resume=True, fail_after_patches=kill)
        self.go(c, resume=True)
        self.assertEqual(np.load(a).tobytes(), np.load(c).tobytes())

    def test_plain_run_within_one_step(self):
        a, c = self.tmp / "a2.npy", self.tmp / "c.npy"
        self.go(a, resume=True)
        self.go(c)
        d = np.abs(np.load(a).astype(int) - np.load(c).astype(int))
        self.assertLessEqual(int(d.max()), 1)

    def test_other_settings_refused(self):
        out = self.tmp / "d.npy"
        self.go(out, resume=True, stop_after_rows=1)
        with self.assertRaises(SystemExit):
            T.run(str(self.zarr), self.model, str(out), self.box, self.win, "r", stride=96, batch=5,
                  threads=2, log_every=0, resume=True)

    def test_empty_region_left_zero(self):
        out = self.tmp / "e.npy"
        self.go(out)
        m = np.load(out)
        self.assertFalse(m[:, 320:].any(), "patches with no surface are skipped and stay 0")
        self.assertTrue(m[:, :192].any())


if __name__ == "__main__":
    unittest.main()
