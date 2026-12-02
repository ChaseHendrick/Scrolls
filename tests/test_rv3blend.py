"""Tests for scripts/inkrender/rv3blend.py (round 6: villa's flat ink maps in one process, blended on the device) and
the comparison rules of rv3blend_check.py. The reference here is villa's flat inference written out independently in
numpy (its reader, nonempty skip, loader batches, robust normalization, ChunkAccumulator sums and
iter_probability_tiles encoding); the check against villa's own source is rv3blend_check.py harness. No villa, no GPU."""
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from contextlib import redirect_stdout

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "inkrender"))

try:
    import numpy as np
    import torch
    from torch import nn
    import rv3blend as R
    import rv3blend_check as C
    import rv3gpunorm
except ImportError:                                                     # pragma: no cover
    torch = None

try:
    import zarr
except ImportError:                                                     # pragma: no cover
    zarr = None
try:
    import tifffile
except ImportError:                                                     # pragma: no cover
    tifffile = None

P, D, STRIDE = 32, 5, 16


if torch is not None:
    class Tiny(nn.Module):
        """[B, 1, D, P, P] -> logits [B, 1, P / out_stride, P / out_stride]: a 3D stem, depth pooling, a 2D head."""

        def __init__(self, out_stride=1, seed=0):
            super().__init__()
            g = torch.Generator().manual_seed(seed)
            self.stem = nn.Conv3d(1, 3, 3, padding=1)
            self.norm = nn.InstanceNorm3d(3, affine=True)
            self.head = nn.Conv2d(6, 1, 3, padding=1)
            self.pool = nn.AvgPool2d(out_stride) if out_stride > 1 else nn.Identity()
            with torch.no_grad():
                for p in self.parameters():
                    p.copy_(torch.randn(p.shape, generator=g) * (1.5 if p.dim() > 1 else 0.3))

        def forward(self, x):
            f = torch.relu(self.norm(self.stem(x)))
            return self.pool(self.head(torch.cat([f.mean(dim=2), f.amax(dim=2)], dim=1)))

    def make_volume(z=9, h=70, w=90, seed=1):
        rng = np.random.default_rng(seed)
        v = rng.integers(0, 256, size=(z, h, w)).astype(np.uint8)
        v[:, 0:40, 0:40] = 0                          # whole tiles empty in every layer
        v[2:, 45:, 60:] = 0                           # values only in layers 0..1 there
        return v

    def ref_maps(model, vol, layer_sets, *, patch=P, depth=D, stride=STRIDE, batch=3, preprocessing=R.ROBUST,
                 mask=None, mode="hann"):
        """villa's flat inference on a numpy volume, written out in numpy: (maps, coverages)."""
        z, h, w = vol.shape
        blocks = R._iter_blocks_t((h, w), patch, stride, None if mask is None else mask, (1, 1))
        wmap = R._importance_map_t((patch, patch), mode).numpy()
        maps, covs = [], []
        for layers in layer_sets:
            n = len(layers)
            ds = (depth - n) // 2
            psum = np.zeros((h, w), np.float32)
            wsum = np.zeros((h, w), np.float32)
            items = []
            for (y0, x0, vh, vw) in blocks:
                patch_hwz = np.zeros((patch, patch, depth), np.float32)        # villa's reader: float32 for robust
                patch_hwz[:vh, :vw, ds:ds + n] = np.transpose(vol[np.asarray(layers), y0:y0 + vh, x0:x0 + vw], (1, 2, 0))
                nonempty = bool(patch_hwz.any())
                zyx = np.moveaxis(patch_hwz, -1, 0)
                if preprocessing == R.ROBUST:
                    zyx = np.ascontiguousarray(rv3gpunorm.numpy_reference(zyx))
                else:
                    zyx = np.ascontiguousarray(zyx, dtype=np.float32)
                    zyx *= 1.0 / 255.0
                items.append((zyx, (y0, x0, vh, vw), nonempty))
            for s in range(0, len(items), batch):
                part = [it for it in items[s:s + batch] if it[2]]
                if not part:
                    continue
                with torch.inference_mode():
                    x = torch.from_numpy(np.stack([it[0] for it in part]))[:, None]
                    pr = R._logits_to_probabilities_t(model(x), image_hw=(patch, patch)).numpy()[:, 0]
                for prob, (_, (y0, x0, vh, vw), _) in zip(pr, part):
                    wt = wmap[:vh, :vw]
                    if mask is not None:
                        wt = wt * mask.astype(np.float32)[y0:y0 + vh, x0:x0 + vw]
                    psum[y0:y0 + vh, x0:x0 + vw] += prob[:vh, :vw] * wt
                    wsum[y0:y0 + vh, x0:x0 + vw] += wt
            out = psum.copy()
            np.divide(out, wsum, out=out, where=wsum > 1e-6)
            np.clip(out, 0, 1, out=out)
            out *= 255
            maps.append(out.astype(np.uint8))
            covs.append(wsum > np.float32(1e-6))
        return maps, covs


class Base(unittest.TestCase):
    def setUp(self):
        if torch is None:
            self.skipTest("needs numpy and torch")
        R.use_villa(False)                            # the transcriptions, never an installed villa
        torch.manual_seed(0)

    def tearDown(self):
        if torch is not None:
            R.use_villa(None)

    def engine(self, model=None, **kw):
        kw.setdefault("batch_size", 3)
        return R.Engine(model or Tiny(), patch_size=P, input_depth=D, device="cpu", **kw)


class ContractTest(Base):
    def test_positions_and_schedule(self):
        self.assertEqual(R._positions_t(100, 32, 16), [0, 16, 32, 48, 64, 68])
        self.assertEqual(R._positions_t(96, 32, 16), [0, 16, 32, 48, 64])
        self.assertEqual(R._positions_t(20, 32, 16), [0])
        self.assertEqual(R.patch_stride(384), 192)
        self.assertEqual(R.patch_stride(128), 64)
        self.assertEqual(R.blend_mode_for("auto", 192, 384), "hann")
        self.assertEqual(R.blend_mode_for("auto", 384, 384), "constant")
        blocks = R.schedule(20, 50, 32, 16)
        self.assertEqual(blocks, [(0, 0, 20, 32), (0, 16, 20, 32), (0, 18, 20, 32)])
        occ = np.zeros((3, 7), bool)
        occ[0, 6] = True                              # only the far right of a 20 x 50 image at scale 8
        self.assertEqual(R.schedule(20, 50, 32, 16, occ, (8, 8)), [(0, 18, 20, 32)])

    def test_floored_hann(self):
        w = R.importance_map(384, "hann")
        self.assertEqual(w.dtype, torch.float32)
        self.assertAlmostEqual(float(w.max()), 1.0, places=6)
        self.assertAlmostEqual(float(w.min()), 0.001, places=7)
        h = torch.hann_window(384, periodic=False, dtype=torch.float32)
        manual = torch.outer(h, h)
        manual = torch.clamp(manual / torch.clamp(manual.max(), min=torch.finfo(torch.float32).eps), min=0.001)
        self.assertTrue(torch.equal(w, manual))
        self.assertTrue(torch.equal(R.importance_map(8, "constant"), torch.ones(8, 8)))
        self.assertGreater(float(R.importance_map(64, "gaussian").min()), 0)

    def test_windows(self):
        self.assertEqual(R.window_layers((2, 1), 9, 5).tolist(), [2, 3, 4, 5, 6])
        self.assertEqual(R.window_layers((6, -1), 9, 5).tolist(), [6, 5, 4, 3, 2])
        self.assertEqual(R.window_layers([3, 4, 5], 9, 5).tolist(), [3, 4, 5])
        for bad in ((5, 1), (3, -1), (2, 2)):
            with self.assertRaises(ValueError):
                R.window_layers(bad, 9, 5)
        with self.assertRaises(ValueError):
            R.window_layers(list(range(6)), 9, 5)
        wins = R.villa_windows(9, 5, None, None, "both")
        self.assertEqual([d for d, _ in wins], ["forward", "reverse"])
        self.assertEqual(wins[0][1].tolist(), R.window_layers((2, 1), 9, 5).tolist())
        self.assertEqual(wins[1][1].tolist(), R.window_layers((6, -1), 9, 5).tolist())
        self.assertEqual(R.villa_windows(28, 17)[0][1].tolist(), list(range(6, 23)))   # Reader V3 on 28 layers
        self.assertEqual(R.villa_windows(9, 5, 1, 4, "forward")[0][1].tolist(), [1, 2, 3])

    def test_output_paths(self):
        self.assertEqual(R.output_path("a/m.tif", "forward", "both"), Path("a/m.tif"))
        self.assertEqual(R.output_path("a/m.tif", "reverse", "both"), Path("a/m_reverse.tif"))
        self.assertEqual(R.output_path("a/m.tif", "reverse", "reverse"), Path("a/m.tif"))
        self.assertEqual(R.tiff_tile_shape(384, (128, 128)), (384, 384))
        self.assertEqual(R.tiff_tile_shape(100, (128, 96)), (128, 96))


class BlendTest(Base):
    def ref(self, probs, blocks, shape, wmap, mask=None):
        psum = np.zeros(shape, np.float32)
        wsum = np.zeros(shape, np.float32)
        for prob, (y0, x0, vh, vw) in zip(probs, blocks):
            wt = wmap[:vh, :vw]
            if mask is not None:
                wt = wt * mask.astype(np.float32)[y0:y0 + vh, x0:x0 + vw]
            psum[y0:y0 + vh, x0:x0 + vw] += prob[:vh, :vw] * wt
            wsum[y0:y0 + vh, x0:x0 + vw] += wt
        out = psum.copy()
        np.divide(out, wsum, out=out, where=wsum > 1e-6)
        np.clip(out, 0, 1, out=out)
        out *= 255
        return out.astype(np.uint8), wsum > np.float32(1e-6)

    def check(self, h, w, p, mode="hann", skip=0.0, mask=None, seed=0):
        rng = np.random.default_rng(seed)
        blocks = R.schedule(h, w, p, R.patch_stride(p))
        blocks = [b for b in blocks if rng.random() >= skip]
        probs = C.synthetic_probs(len(blocks), p, rng)
        wmap = R.importance_map(p, mode)
        old, cov_old = self.ref(probs, blocks, (h, w), wmap.numpy(), mask)
        blend = R.DeviceBlend(h, w, wmap, device="cpu", mask=mask)
        for s in range(0, len(blocks), 5):
            blend.add(torch.from_numpy(probs[s:s + 5]), blocks[s:s + 5])
        self.assertTrue(np.array_equal(old, blend.encode().numpy()))
        self.assertTrue(np.array_equal(cov_old, blend.coverage().numpy()))
        self.assertEqual(blend.tiles, len(blocks))

    def test_same_sums_as_villa_order(self):
        self.check(100, 121, 32)                      # last positions flush with the edges: 3 tiles a row in places
        self.check(150, 70, 32, mode="gaussian", skip=0.2, seed=1)
        self.check(20, 50, 32, seed=2)                # shorter than a tile: partial tiles only
        self.check(64, 64, 32, mode="constant", seed=3)
        m = np.random.default_rng(4).random((90, 77)) > 0.3
        self.check(90, 77, 32, skip=0.1, mask=m, seed=4)

    def test_encode_edges(self):
        psum = torch.tensor([[0.5, 0.0, 2.0, 0.999999 * 1.0, 0.25]], dtype=torch.float32)
        wsum = torch.tensor([[0.0, 0.0, 1.0, 1.0, 1e-7]], dtype=torch.float32)
        out = R.encode(psum, wsum).tolist()[0]
        # weight 0 keeps the sum (villa divides only where weight > 1e-6); clipped above 1; truncated, not rounded
        self.assertEqual(out, [127, 0, 255, 254, 63])

    def test_rejects_wrong_shapes(self):
        b = R.DeviceBlend(40, 40, R.importance_map(32, "hann"), device="cpu")
        with self.assertRaises(ValueError):
            b.add(torch.zeros(2, 32, 32), [(0, 0, 32, 32)])
        with self.assertRaises(ValueError):
            b.add(torch.zeros(1, 32, 32, dtype=torch.float64), [(0, 0, 32, 32)])


class EngineTest(Base):
    def test_maps_match_villa_both_directions(self):
        vol = make_volume()
        model = Tiny()
        eng = self.engine(model)
        wins = [(2, 1), (6, -1)]
        maps, covs = eng.run(vol, wins, coverage=True)
        ref, rcov = ref_maps(model, vol, [R.window_layers(w, 9, D) for w in wins])
        for m, r, c, rc in zip(maps, ref, covs, rcov):
            self.assertEqual(m.dtype, np.uint8)
            self.assertTrue(np.array_equal(m, r))
            self.assertTrue(np.array_equal(c, rc))
        self.assertFalse(np.array_equal(maps[0], maps[1]))          # the reverse-depth control is a different map
        self.assertFalse(covs[0][:16, :16].any())                    # only skipped tiles there
        self.assertLess(eng.stats["model_tiles"], 2 * eng.stats["scheduled"])

    def test_short_window_upsampled_logits_and_mask(self):
        vol = make_volume(seed=3)
        model = Tiny(out_stride=2, seed=1)
        mask = np.zeros(vol.shape[1:], bool)
        mask[10:60, 5:80] = True
        eng = self.engine(model)
        maps = eng.run(vol, [[3, 4, 5], (8, -1)], mask=mask)
        sched_mask = R._lowres_mask_t(vol, 70, 90, mask)[0]
        ref, _ = ref_maps(model, vol, [np.array([3, 4, 5]), R.window_layers((8, -1), 9, D)], mask=sched_mask)
        for m, r in zip(maps, ref):
            self.assertTrue(np.array_equal(m, r))

    def test_divide_255_and_packed(self):
        vol = make_volume(seed=5)
        model = Tiny(seed=2)
        maps = self.engine(model, preprocessing=R.DIVIDE).run(vol, [(0, 1)])
        ref, _ = ref_maps(model, vol, [R.window_layers((0, 1), 9, D)], preprocessing=R.DIVIDE)
        self.assertTrue(np.array_equal(maps[0], ref[0]))
        villa_b = self.engine(model).run(vol, [(4, 1)])[0]
        packed = self.engine(model, batching="packed").run(vol, [(4, 1)])[0]
        rec = C.compare(villa_b, packed)
        self.assertTrue(rec["pass"], rec)

    def test_sink_runs_on_the_writer_thread_in_order(self):
        vol = make_volume()
        eng = self.engine()
        seen = []

        def sink(i, window, image, cov):
            seen.append((i, window, image.copy(), threading.current_thread().name))

        self.assertIsNone(eng.run(vol, [(0, 1), (4, -1), (3, 1)], sink=sink))   # nothing kept once the sink has it
        maps = eng.run(vol, [(0, 1), (4, -1), (3, 1)])
        self.assertEqual([s[0] for s in seen], [0, 1, 2])
        self.assertEqual([s[1] for s in seen], [(0, 1), (4, -1), (3, 1)])
        self.assertTrue(all(np.array_equal(s[2], m) for s, m in zip(seen, maps)))
        self.assertTrue(all(s[3].startswith("rv3blend-write") for s in seen))

    def test_submit_with_sink_releases_maps(self):
        eng = self.engine()
        futs = eng.submit(eng.prepare(make_volume(), [(0, 1), (2, 1)]), sink=lambda *a: None)
        self.assertEqual([f.result() for f in futs], [None, None])

    def test_size_guard(self):
        self.assertGreater(R.check_size((17, 1024, 1024)), 17 * 1024 * 1024)
        with self.assertRaises(ValueError):
            R.check_size((17, 40000, 40000))
        with self.assertRaises(ValueError):
            R.check_size((17, 1024, 1024), free_bytes=1 << 20)
        R.check_size((17, 1024, 1024), free_bytes=1 << 30)

    def test_refuses_other_volumes(self):
        with self.assertRaises(TypeError):
            self.engine().run(make_volume().astype(np.uint16), [(0, 1)])
        with self.assertRaises(ValueError):
            R.Engine(Tiny(), patch_size=P, input_depth=D, device="cpu", batching="other")

    @unittest.skipIf(zarr is None, "needs zarr")
    def test_zarr_group_path_and_depth_last(self):
        vol = make_volume(seed=7)
        model = Tiny(seed=3)
        eng = self.engine(model)
        want = eng.run(vol, [(1, 1), (7, -1)])
        with tempfile.TemporaryDirectory() as td:
            g = zarr.open_group(str(Path(td) / "v.zarr"), mode="w")
            (g.create_array if hasattr(g, "create_array") else g.create_dataset)("0", data=vol, chunks=(9, 32, 32))
            got = eng.run(str(Path(td) / "v.zarr"), [(1, 1), (7, -1)])
            hwz = np.ascontiguousarray(np.moveaxis(vol, 0, -1))
            last = eng.run(hwz, [(1, 1), (7, -1)])
        for a, b, c in zip(want, got, last):
            self.assertTrue(np.array_equal(a, b))
            self.assertTrue(np.array_equal(a, c))


@unittest.skipIf(zarr is None or tifffile is None, "needs zarr and tifffile")
class CommandTest(Base):
    """main() through a stand-in villa module: its model loader and device, the transcriptions for the rest."""

    def fake_villa(self, model_seed=4):
        fake = types.SimpleNamespace()
        fake.compute_importance_map_2d = R._importance_map_t
        fake.resolve_patch_stride = R._stride_t
        fake.iter_blocks = lambda shape, p, s, m=None, sc=(1, 1): [
            types.SimpleNamespace(y0=a, x0=b, valid_h=c, valid_w=d) for a, b, c, d in R._iter_blocks_t(shape, p, s, m, sc)]
        fake.build_lowres_block_mask = lambda root, height, width, user_mask: R._lowres_mask_t(
            root, height, width, user_mask) + (None,)
        fake.select_layer_indices = lambda depth, layer_start, layer_end, output_depth, direction: R._select_layers_t(
            depth, layer_start, layer_end, output_depth, direction)
        fake.compute_equal_length_mirror_axes = R._mirror_axes_t
        fake.logits_to_probabilities = R._logits_to_probabilities_t
        fake.predict_with_mirror_tta = R._predict_tta_t
        fake.open_volume_root = lambda path: zarr.open(str(path), mode="r")
        fake.select_volume_level = lambda root, res, source: root if hasattr(root, "shape") else root[str(res)]
        fake.parse_gpu_ids = lambda v: tuple(int(x) for x in v.split(",")) if v else ()

        def configure_model(args):
            payload = fake.load_checkpoint(args.checkpoint)
            m = Tiny(seed=model_seed)
            m.load_state_dict(payload["state_dict"])
            return types.SimpleNamespace(model=m.eval(), patch_size=P, input_depth=D, preprocessing=R.ROBUST,
                                         amp_dtype=None)

        fake.configure_model = configure_model
        fake.prepare_model_for_inference = lambda model, gpu_ids, compile_model, compile_mode: (model, torch.device("cpu"))
        return fake

    def test_command_writes_villas_maps(self):
        vol = make_volume(seed=9)
        model = Tiny(seed=4)
        R.use_villa(self.fake_villa())
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            torch.save({"state_dict": model.state_dict()}, td / "ck.pth")
            for name, v in (("a", vol), ("b", vol[:, :50, :60])):
                g = zarr.open_group(str(td / f"{name}.zarr"), mode="w")
                (g.create_array if hasattr(g, "create_array") else g.create_dataset)("0", data=v, chunks=(9, 32, 32))
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = R.main([str(td / "a.zarr"), str(td / "ck.pth"), str(td / "out" / "a.tif"), "--direction", "both",
                             "--batch-size", "3", "--no-compile", "--json"])
            self.assertEqual(rc, 0)
            rec = json.loads(buf.getvalue().strip().splitlines()[-1])
            self.assertEqual(rec["maps"], 2)
            fwd, rev = tifffile.imread(td / "out" / "a.tif"), tifffile.imread(td / "out" / "a_reverse.tif")
            ref, _ = ref_maps(model, vol, [w for _, w in R.villa_windows(9, D, None, None, "both")])
            self.assertTrue(np.array_equal(fwd, ref[0]))
            self.assertTrue(np.array_equal(rev, ref[1]))
            jobs = [{"input": str(td / "a.zarr"), "output": str(td / "j" / "a.tif"), "direction": "reverse"},
                    {"input": str(td / "b.zarr"), "output": str(td / "j" / "b.tif"), "layer_start": 1, "layer_end": 4}]
            (td / "jobs.json").write_text(json.dumps(jobs))
            with redirect_stdout(io.StringIO()):
                rc = R.main(["--jobs", str(td / "jobs.json"), "--checkpoint-path", str(td / "ck.pth"), "--no-compile",
                             "--batch-size", "2", "--json"])
            self.assertEqual(rc, 0)
            self.assertTrue(np.array_equal(tifffile.imread(td / "j" / "a.tif"), ref[1]))
            refb, _ = ref_maps(model, vol[:, :50, :60], [np.array([1, 2, 3])], batch=2)
            self.assertTrue(np.array_equal(tifffile.imread(td / "j" / "b.tif"), refb[0]))
            buf = io.StringIO()
            with redirect_stdout(buf):
                R.main(["--jobs", str(td / "jobs.json"), "--checkpoint-path", str(td / "ck.pth"), "--no-compile",
                        "--json"])
            summary = json.loads(buf.getvalue().strip().splitlines()[-1])
            self.assertEqual([len(j["outputs"]) for j in summary["jobs"]], [1, 1])
            self.assertTrue(all(0 < j["done_s"] <= summary["total_s"] for j in summary["jobs"]))
            real = R.write_tiff

            def broken(path, image, tile):
                raise OSError("disk full")

            R.write_tiff = broken
            try:
                with redirect_stdout(io.StringIO()), self.assertRaises(OSError):
                    R.main(["--jobs", str(td / "jobs.json"), "--checkpoint-path", str(td / "ck.pth"), "--no-compile",
                            "--json"])
            finally:
                R.write_tiff = real


class CompareTest(Base):
    def test_bar_can_fail(self):
        a = np.random.default_rng(0).integers(0, 255, size=(100, 100)).astype(np.uint8)
        self.assertTrue(C.compare(a, a)["pass"])
        b = a.copy()
        b.flat[:5] += 1                                # 0.05 % differ by 1: passes
        self.assertTrue(C.compare(a, b)["pass"])
        c = a.copy()
        c.flat[:20] += 1                               # 0.2 % differ: fails the 99.9 % bar
        self.assertFalse(C.compare(a, c)["pass"])
        d = a.copy()
        d.flat[0] = (int(d.flat[0]) + 2) % 256         # one pixel 2 levels off: fails the 1-level bar
        self.assertFalse(C.compare(a, d)["pass"])
        self.assertFalse(C.compare(a, a[:50])["pass"])
        r = C.compare(a, b)
        self.assertAlmostEqual(r["pearson_r"], float(np.corrcoef(a.ravel(), b.ravel())[0, 1]), places=9)


if __name__ == "__main__":
    unittest.main()
