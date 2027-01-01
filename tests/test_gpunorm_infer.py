"""scripts/inkrender/gpunorm_infer.py on a stand-in of villa's flat inference module: the map is villa's, the tiles of
a uint8 volume are normalized on the model's device, any other volume keeps villa's CPU path, raw and normalized tiles
never meet in a batch (villa's --loader-threads, volumes with some whole-number tiles), the swap holds in spawned
loader workers, and the --jobs mode is multi_infer.py's. No villa, no GPU."""
import importlib
import json
from pathlib import Path
import pickle
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "inkrender"))

try:
    import numpy as np
    import torch
except ImportError:
    np = torch = None

NAMES = ("gpunorm_infer", "safe_infer", "multi_infer", "fake_net")


FAKE_INFER = '''
"""A stand-in of villa's vesuvius.ink_detection.inference.infer (6723ad15): the names gpunorm_infer patches, a
loader over an .npy volume (Z, Y, X) in 16 px tiles at stride 8, the model's sigmoid averaged into the map, written as
uint8. ThreadedBatchLoader is villa's, as of 9ee16ebe (--loader-threads), cut to what the tests need."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import time
import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset

import rv3gpunorm
import fake_net


def load_checkpoint(path, *a, **k):
    raise AssertionError("safe_infer replaces this")


def normalize_flat_patch(patch, preprocessing):
    if preprocessing == "tifxyz_robust":
        return np.ascontiguousarray(rv3gpunorm.numpy_reference(patch))
    return np.ascontiguousarray(patch, dtype=np.float32) / 255.0


@dataclass
class Block:
    y0: int
    x0: int
    valid_h: int
    valid_w: int


class Reader:
    """As villa's FlatPatchReader: a float32 tile under robust preprocessing (the volume's values cast, zero
    padding around them), the volume's own uint8 otherwise; the volume opened by _ensure_array."""

    def __init__(self, vol, preprocessing="tifxyz_robust"):
        self.vol, self.preprocessing = vol, preprocessing

    def _ensure_array(self):
        return self.vol

    def read(self, y0, x0, h, w):
        dtype = np.float32 if self.preprocessing == "tifxyz_robust" else np.uint8
        out = np.zeros((h, w, self.vol.shape[0]), dtype)
        part = self.vol[:, y0:y0 + h, x0:x0 + w]
        time.sleep(0.001 * ((y0 + 2 * x0) // 8 % 4))         # other threads run during a read, as with zarr's
        out[:part.shape[1], :part.shape[2]] = np.moveaxis(part, 0, -1)
        return out


class FlatBlockDataset(Dataset):
    def __init__(self, *, reader, blocks, patch_size, preprocessing):
        self.reader, self.blocks, self.patch_size, self.preprocessing = reader, tuple(blocks), patch_size, preprocessing

    def __len__(self):
        return len(self.blocks)

    def __getitem__(self, index):
        block = self.blocks[index]
        patch_HWZ = self.reader.read(block.y0, block.x0, self.patch_size, self.patch_size)
        nonempty = int(patch_HWZ.any())
        patch_ZYX = normalize_flat_patch(np.moveaxis(patch_HWZ, -1, 0), self.preprocessing)
        image = torch.from_numpy(patch_ZYX).unsqueeze(0)
        return image, torch.tensor([block.y0, block.x0, block.valid_h, block.valid_w, nonempty])


class ThreadedBatchLoader:
    def __init__(self, dataset, batch_size, num_threads):
        self.dataset, self.batch_size, self.num_threads = dataset, batch_size, num_threads

    def _load(self, start):
        items = [self.dataset[i] for i in range(start, min(len(self.dataset), start + self.batch_size))]
        images, metadata = zip(*items)
        return torch.stack(images), torch.stack(metadata)

    def __iter__(self):
        with ThreadPoolExecutor(max_workers=self.num_threads) as pool:
            yield from pool.map(self._load, range(0, len(self.dataset), self.batch_size))


@dataclass
class ConfiguredModel:
    model: object
    patch_size: int
    preprocessing: str


def configure_model(args):
    torch.manual_seed(0)
    load_checkpoint(args["checkpoint"])
    return ConfiguredModel(model=fake_net.Net(4).eval(), patch_size=16, preprocessing="tifxyz_robust")


def prepare_model_for_inference(model, *, gpu_ids, compile_model, compile_mode):
    return model, torch.device("cpu")


def main(argv):
    vol_path, ckpt, out = argv[0], argv[1], argv[2]
    batch = int(argv[argv.index("--batch-size") + 1]) if "--batch-size" in argv else 1
    args = {"checkpoint": ckpt}
    c = configure_model(args)
    model, device = prepare_model_for_inference(c.model, gpu_ids=(), compile_model=False, compile_mode="x")
    vol = np.load(vol_path)
    blocks = [Block(y, x, 16, 16) for y in range(0, vol.shape[1] - 15, 8) for x in range(0, vol.shape[2] - 15, 8)]
    data = FlatBlockDataset(reader=Reader(vol, c.preprocessing), blocks=blocks, patch_size=c.patch_size,
                            preprocessing=c.preprocessing)
    threads = int(argv[argv.index("--loader-threads") + 1]) if "--loader-threads" in argv else 0
    loader = ThreadedBatchLoader(data, batch, threads) if threads else DataLoader(data, batch_size=batch)
    acc = np.zeros(vol.shape[1:], np.float64)
    cnt = np.zeros(vol.shape[1:], np.float64)
    with torch.inference_mode():
        for images, meta in loader:
            keep = meta[:, 4] > 0
            if not bool(keep.any()):
                continue
            p = torch.sigmoid(model(images[keep].to(device))["ink"].float())[:, 0].numpy()
            for prob, m in zip(p, meta[keep].numpy()):
                y, x = int(m[0]), int(m[1])
                acc[y:y + 16, x:x + 16] += prob
                cnt[y:y + 16, x:x + 16] += 1
    np.save(out, (255 * acc / np.maximum(cnt, 1)).astype(np.uint8))
    return 0
'''

FAKE_CHECKPOINT = '''
def resolve_checkpoint_path(p):
    return p
'''

FAKE_NET = '''
import torch
from torch import nn


class Net(nn.Module):
    """[B, 1, D, P, P] -> {"ink": [B, 1, P, P]}. No instance norm: raw grey values must show in the map."""

    def __init__(self, channels=4):
        super().__init__()
        self.stem = nn.Conv3d(1, channels, 3, padding=1)
        self.head = nn.Conv2d(2 * channels, 1, 3, padding=1)

    def forward(self, x):
        f = torch.tanh(self.stem(x))
        return {"ink": self.head(torch.cat([f.mean(dim=2), f.amax(dim=2)], dim=1))}
'''


def write_fake_villa(root):
    pkg = Path(root) / "vesuvius"
    for d in ("", "ink_detection", "ink_detection/inference", "ink_detection/models"):
        (pkg / d).mkdir(parents=True, exist_ok=True)
        (pkg / d / "__init__.py").write_text("")
    (pkg / "ink_detection" / "inference" / "infer.py").write_text(FAKE_INFER)
    (pkg / "ink_detection" / "models" / "checkpoint.py").write_text(FAKE_CHECKPOINT)
    (Path(root) / "fake_net.py").write_text(FAKE_NET)


def purge():
    for name in [n for n in sys.modules if n == "vesuvius" or n.startswith("vesuvius.") or n in NAMES]:
        del sys.modules[name]


@unittest.skipIf(torch is None, "needs numpy and torch")
class GpuNormInferTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        write_fake_villa(self.tmp)
        sys.path.insert(0, str(self.tmp))
        rng = np.random.default_rng(8)
        vol = np.clip(rng.normal(110, 30, (6, 40, 40)), 0, 255).astype(np.uint8)
        vol[:, :, 30:] = 0                              # an empty edge, as at a segment's border
        self.vol = vol
        np.save(self.tmp / "vol.npy", vol)
        torch.save({"w": torch.zeros(1)}, self.tmp / "ck.pth")
        purge()

    def tearDown(self):
        purge()
        sys.path.remove(str(self.tmp))
        shutil.rmtree(self.tmp, ignore_errors=True)

    def load(self, env):
        purge()
        with mock.patch.dict("os.environ", env, clear=False):
            return importlib.import_module("gpunorm_infer")

    def run_map(self, gpu, vol="vol.npy", out="map.npy", more=()):
        mod = self.load({})
        rec_path = self.tmp / f"{out}.json"
        with mock.patch.dict("os.environ", {"INK_GPU_NORM": "1" if gpu else "0", "INK_GPUNORM_OUT": str(rec_path)}):
            rc = mod.main([str(self.tmp / vol), str(self.tmp / "ck.pth"), str(self.tmp / out), "--batch-size", "3",
                           *more])
        self.assertEqual(rc, 0)
        return np.load(self.tmp / out), json.loads(rec_path.read_text())

    def test_map_is_villas_with_every_tile_on_the_gpu(self):
        ref, off = self.run_map(False, out="villa.npy")
        got, on = self.run_map(True, out="gpu.npy")
        self.assertEqual((off["on"], off["normalized"]), (False, 0))
        self.assertTrue(on["on"])
        self.assertGreater(on["tiles"], 0)
        self.assertEqual(on["normalized"], on["tiles"])
        # identical but for tiles whose MAD is 0 (scale from the std, float64 here, float32 in numpy: 1 float32 step)
        self.assertLessEqual(int(np.abs(got.astype(int) - ref.astype(int)).max()), 1)

    def test_tiles_that_are_not_whole_grey_levels_keep_villas_path(self):
        np.save(self.tmp / "f.npy", self.vol.astype(np.float32) + 0.25)
        ref, _ = self.run_map(False, vol="f.npy", out="villa.npy")
        got, on = self.run_map(True, vol="f.npy", out="gpu.npy")
        self.assertGreater(on["tiles"], 0)
        self.assertEqual(on["normalized"], 0)
        np.testing.assert_array_equal(got, ref)

    def test_as_uint8_only_when_lossless(self):
        mod = self.load({})
        a = np.array([0, 3, 255], np.float32)
        self.assertEqual(mod.as_uint8(a).dtype, np.uint8)
        np.testing.assert_array_equal(mod.as_uint8(a), [0, 3, 255])
        u = np.array([1, 2], np.uint8)
        self.assertIs(mod.as_uint8(u).dtype, u.dtype)
        for bad in (0.5, 256.0, -1.0, float("nan"), float("inf")):
            self.assertIsNone(mod.as_uint8(np.array([1.0, bad], np.float32)), bad)

    def dataset(self, mod, vol, n=1, reader=None):
        infer = sys.modules["vesuvius.ink_detection.inference.infer"]
        return mod.RawFlatBlockDataset(reader=reader or infer.Reader(vol), blocks=[infer.Block(0, 0, 16, 16)] * n,
                                       patch_size=16, preprocessing="tifxyz_robust")

    def test_dataset_hands_over_uint8_only_inside_its_own_read_and_pickles_by_name(self):
        mod = self.load({})
        infer = sys.modules["vesuvius.ink_detection.inference.infer"]
        ds = self.dataset(mod, self.vol)
        tile = np.moveaxis(infer.Reader(self.vol).read(0, 0, 16, 16), -1, 0)
        x, meta = ds[0]
        self.assertEqual(x.dtype, torch.uint8)
        self.assertEqual(int(meta[4]), 1)
        np.testing.assert_array_equal(x[0].numpy(), tile)
        self.assertEqual(infer.normalize_flat_patch(tile, "tifxyz_robust").dtype, np.float32)   # other callers: villa's
        self.assertEqual(type(pickle.loads(pickle.dumps(ds))).__module__, "gpunorm_infer")
        ds.reader, ds.preprocessing = infer.Reader(self.vol, "divide_255"), "divide_255"
        self.assertEqual(ds[0][0].dtype, torch.float32)            # other preprocessing: villa's
        ds.reader = None                                            # a failing read leaves villa's rule to others
        ds.preprocessing = "tifxyz_robust"
        with self.assertRaises(AttributeError):
            ds[0]
        self.assertEqual(infer.normalize_flat_patch(tile, "tifxyz_robust").dtype, np.float32)

    def test_a_read_that_ends_does_not_change_one_still_running(self):
        """Two threads: the first is held inside its read until the second has finished. Both tiles must be raw."""
        mod = self.load({})
        infer = sys.modules["vesuvius.ink_detection.inference.infer"]
        inside, second_done = threading.Event(), threading.Event()

        class Held(infer.Reader):
            def read(self, *a):
                inside.set()
                self.waited = second_done.wait(20)
                return super().read(*a)

        slow = self.dataset(mod, self.vol, reader=Held(self.vol))
        got = []
        first = threading.Thread(target=lambda: got.append(slow[0][0].dtype))
        first.start()
        self.assertTrue(inside.wait(20))
        second = self.dataset(mod, self.vol)[0][0].dtype
        second_done.set()
        first.join(20)
        self.assertTrue(slow.reader.waited)
        self.assertEqual((got, second), ([torch.uint8], torch.uint8))

    def test_loader_threads_give_villas_map(self):
        ref, _ = self.run_map(False, out="villa.npy")
        for n in (1, 4, 8):
            with self.subTest(threads=n):
                got, on = self.run_map(True, out=f"t{n}.npy", more=("--loader-threads", str(n)))
                self.assertEqual(on["normalized"], on["tiles"])
                self.assertLessEqual(int(np.abs(got.astype(int) - ref.astype(int)).max()), 1)

    def test_volume_with_some_whole_grey_tiles_keeps_villas_path_throughout(self):
        """Dark on top, bright below: the dark tiles alone would fit uint8, and must not go raw into a float batch."""
        vol = self.vol.astype(np.uint16)
        vol[:, 20:] += 300
        for dtype in (np.uint16, np.float32):
            with self.subTest(dtype=dtype.__name__):
                np.save(self.tmp / "d.npy", vol.astype(dtype))
                ref, _ = self.run_map(False, vol="d.npy", out="villa.npy")
                got, on = self.run_map(True, vol="d.npy", out="gpu.npy")
                self.assertEqual(on["normalized"], 0)
                np.testing.assert_array_equal(got, ref)

    def test_a_reader_that_changes_a_uint8_volume_stops_the_run(self):
        mod = self.load({})
        infer = sys.modules["vesuvius.ink_detection.inference.infer"]

        class Scaled(infer.Reader):
            def read(self, *a):
                return super().read(*a) / 255

        with self.assertRaisesRegex(ValueError, "INK_GPU_NORM=0"):
            self.dataset(mod, self.vol, reader=Scaled(self.vol))[0]

        class Hidden(infer.Reader):                                 # no array to ask: villa's path
            _ensure_array = property(lambda self: self.missing)

        self.assertEqual(self.dataset(mod, self.vol, reader=Hidden(self.vol))[0][0].dtype, torch.float32)

    def test_spawned_loader_workers_keep_the_swap(self):
        mod = self.load({})
        ds = self.dataset(mod, self.vol, n=2)
        loader = torch.utils.data.DataLoader(ds, batch_size=2, num_workers=1, multiprocessing_context="spawn")
        x, _ = next(iter(loader))
        self.assertEqual(x.dtype, torch.uint8)

    def test_switch_and_install(self):
        mod = self.load({})
        self.assertTrue(mod.wanted({"INK_GPU_NORM": "1"}))
        self.assertFalse(mod.wanted({"INK_GPU_NORM": "0"}))
        self.assertEqual(mod.wanted({}), torch.cuda.is_available())
        with self.assertRaises(SystemExit):
            mod.wanted({"INK_GPU_NORM": "yes"})
        infer = sys.modules["vesuvius.ink_detection.inference.infer"]
        mod.install()
        prepare = infer.prepare_model_for_inference
        mod.install()
        self.assertIs(infer.prepare_model_for_inference, prepare)  # idempotent: one wrapper per model
        self.assertIs(infer.FlatBlockDataset, mod.RawFlatBlockDataset)

    def test_jobs_mode_runs_multi_infer_and_moves_maps(self):
        mod = self.load({})
        jobs = [{"argv": [str(self.tmp / "vol.npy"), str(self.tmp / "ck.pth"), str(self.tmp / f"m{i}.npy")],
                 "moves": [[str(self.tmp / f"m{i}.npy"), str(self.tmp / "done" / f"m{i}.npy")]]} for i in range(2)]
        (self.tmp / "jobs.json").write_text(json.dumps(jobs))
        rec = self.tmp / "rec.json"
        with mock.patch.dict("os.environ", {"INK_GPU_NORM": "1", "INK_GPUNORM_OUT": str(rec)}):
            self.assertEqual(mod.main(["--jobs", str(self.tmp / "jobs.json")]), 0)
        self.assertTrue((self.tmp / "done" / "m1.npy").exists())
        r = json.loads(rec.read_text())
        self.assertEqual(r["models"], 2)
        self.assertEqual(r["normalized"], r["tiles"])
        with self.assertRaises(SystemExit):
            mod.main(["--jobs"])


if __name__ == "__main__":
    unittest.main()
