"""Lasagnetta Lite (scripts/lasagnetta/lite.py): units give the same bytes as one whole-region preview run, a resumed
run the same bytes as an unbroken one, empty tiles stay fill, and a rerun with other settings is refused. A small
random student on a synthetic local zarr, CPU, float32, batch 1."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "lasagnetta"))

try:
    import numpy as np
    import torch
    import lasnet as M
    import lite as L
    import preview as P
    MISSING = None
except ImportError as e:            # numpy, torch or numcodecs missing: skip, as the other lasagnetta tests do
    MISSING = str(e)

TILE, UNIT = (96, 96, 96), 128          # core 32: units of 128 sit on the tile lattice and own whole chunks
SHAPE = (256, 320, 320)


def synthetic_zarr(path, seed=0):
    """A masked-scan-like uint8 volume: layered papyrus inside a cylinder, zero outside, as a local zarr v2."""
    from numcodecs import get_codec
    rng = np.random.default_rng(seed)
    z, y, x = np.mgrid[0:SHAPE[0], 0:SHAPE[1], 0:SHAPE[2]].astype(np.float32)
    r = np.hypot(y - 150, x - 140)
    vol = (90 + 80 * np.cos(r / 3.0) + rng.normal(0, 10, SHAPE)).clip(1, 255).astype(np.uint8)
    vol[r > 120] = 0
    vol[:, :, 160:] = 0                                              # a slab of air: its tiles are skipped
    codec, ch = get_codec(P.BLOSC), 64
    path.mkdir(parents=True)
    (path / ".zarray").write_text(json.dumps({"shape": list(SHAPE), "chunks": [ch] * 3, "dtype": "|u1",
                                              "fill_value": 0, "order": "C", "filters": None,
                                              "dimension_separator": "/", "compressor": P.BLOSC, "zarr_format": 2}))
    for i in range(0, SHAPE[0], ch):
        for j in range(0, SHAPE[1], ch):
            for k in range(0, SHAPE[2], ch):
                f = path / f"{i // ch}/{j // ch}/{k // ch}"
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(codec.encode(np.ascontiguousarray(vol[i:i + ch, j:j + ch, k:k + ch])))
    return vol


def args(ct, out, **kw):
    a = L.parser().parse_args(["--ct", str(ct), "--region", "0", "256", "0", "256", "0", "256", "--out", str(out),
                               "--name", "syn", "--device", "cpu", "--precision", "fp32", "--unit", str(UNIT),
                               "--tile", *map(str, TILE), "--levels", "3"])
    for k, v in kw.items():
        setattr(a, k, v)
    return a


def tree(root):
    """Every file under root with its bytes, except the run's own bookkeeping."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(Path(root).rglob("*"))
            if p.is_file() and not any(x.endswith(".lite") for x in p.parts) and p.name != "lite.json"}


@unittest.skipIf(MISSING is not None, f"lasagnetta lite needs numpy, torch and numcodecs: {MISSING}")
class LiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.manual_seed(0)
        torch.set_num_threads(2)
        cls.net = M.Ensemble([M.build("s16").eval(), M.build("s16").eval()]).eval()
        for m in cls.net.members:                               # non-trivial BatchNorm statistics
            for b in m.modules():
                if isinstance(b, torch.nn.BatchNorm3d):
                    b.running_mean.uniform_(-0.1, 0.1)
                    b.running_var.uniform_(0.5, 1.5)
        cls.tmp = Path(tempfile.mkdtemp())
        cls.ct = cls.tmp / "ct.zarr"
        cls.vol = synthetic_zarr(cls.ct)
        # the reference: one whole-region preview run, written by preview's own writer
        meta, get = P.source(str(cls.ct))
        region = P.round_region([(0, 256), (0, 256), (0, 256)], meta["shape"])
        res, _ = P.run(cls.net, meta, get, region, torch.device("cpu"), batch=1, log=lambda s: None,
                       cos_blur=tuple(P.RELEASE["cos_blur"]), cos_offset=P.RELEASE["cos_offset"], tile=TILE)
        cls.ref = cls.tmp / "ref"
        P.write_field(cls.ref, "syn", res, region, 0, list(SHAPE), levels=3)
        cls.res = res

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def lite(self, out, **kw):
        return L.run(args(self.ct, out, **kw), log=lambda s: None, net=self.net)

    def test_units_match_whole_region_run(self):
        out = self.tmp / "units"
        rec = self.lite(out)
        self.assertEqual(rec["units"], 2 * 2 * 2)
        self.assertEqual(rec["levels"]["cos"], [1, 2, 3])          # the pyramid pass ran: coarser levels written
        self.assertEqual(rec["levels"]["nx"], [2, 3])
        ref, got = tree(self.ref), tree(out)
        self.assertEqual(sorted(ref), sorted(got))
        diff = [k for k in ref if ref[k] != got[k]]
        self.assertEqual(diff, [], f"files that differ: {diff[:5]}")

    def test_resume_matches_unbroken(self):
        out = self.tmp / "resume"
        part = self.lite(out, stop_after=5)
        self.assertTrue(part["partial"])
        rec = self.lite(out)
        self.assertEqual(rec["resumed_units"], 5)
        self.assertEqual(tree(out), tree(self.ref))

    def test_other_settings_refused(self):
        out = self.tmp / "refuse"
        self.lite(out, stop_after=1)
        with self.assertRaises(SystemExit):
            self.lite(out, unit=256)

    def test_starting_over_leaves_nothing_of_the_old_field(self):
        out = self.tmp / "over"
        self.lite(out)
        with self.assertRaises(SystemExit) as e:
            self.lite(out, unit=256)
        for g in P.GROUPS:                                   # the message names all there is to remove
            self.assertIn(f"syn_{g}.ome.zarr", str(e.exception))
        shutil.rmtree(out / "syn.lite")
        with self.assertRaises(SystemExit) as e:             # only the state folder removed: the old field would mix in
            self.lite(out)
        self.assertIn("syn_cos.ome.zarr", str(e.exception))
        self.assertFalse((out / "syn.lite").exists())
        for g in P.GROUPS:
            shutil.rmtree(out / f"syn_{g}.ome.zarr")
        self.lite(out)
        self.assertEqual(tree(out), tree(self.ref))

    def test_a_finished_unit_without_its_field_is_refused(self):
        out = self.tmp / "half"
        self.lite(out, stop_after=1)
        shutil.rmtree(out / "syn_nx.ome.zarr")
        with self.assertRaises(SystemExit) as e:
            self.lite(out)
        self.assertIn("not all there", str(e.exception))

    def test_a_chunk_that_became_empty_is_removed(self):
        full = {g: np.full_like(v, 200) for g, v in self.res.items()}
        region = [(0, 256)] * 3
        out = self.tmp / "emptier"
        for res in (full, self.res):                         # preview.py twice under one name, the second one emptier
            P.write_field(out, "syn", res, region, 0, list(SHAPE), levels=3)
        self.assertEqual(tree(out), tree(self.ref))

    def test_air_left_as_fill(self):
        cos = self.res["cos"]                           # tiles whose whole input lies in x >= 160 are skipped: cos x >= 96
        self.assertFalse(cos[:, :, 96:].any(), "tiles with no CT must be skipped and left as fill")
        self.assertTrue(cos[:, :, :64].any())

    def test_unit_rule(self):
        with self.assertRaises(SystemExit):
            L.check_unit(100, TILE)
        with self.assertRaises(SystemExit):
            L.check_unit(96, TILE)                      # a multiple of the core 32, not of 128
        L.check_unit(128, TILE)
        L.check_unit(768, (256, 256, 256))

    def test_precision_choice(self):
        self.assertEqual(L.pick_precision("auto", torch.device("cpu")), "bf16")
        self.assertEqual(L.pick_precision("auto", torch.device("mps")), "fp16")
        self.assertEqual(L.pick_precision("fp32", torch.device("cpu")), "fp32")


if __name__ == "__main__":
    unittest.main()
