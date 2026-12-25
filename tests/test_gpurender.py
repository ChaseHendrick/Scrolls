"""kit.fastrender and kit.gpurender on made-up tiles.

render_plain is compared with a trilinear sampler written out here in numpy; render must give render_plain's bytes;
render_chunks (torch, device "cpu") must meet the bar of gpurender.parity, and in float64 differ nowhere. The controls:
a chunk left out, a render off by 2 and an all-zero reference do not pass. No GPU is used."""
import contextlib
import io
import json
import re
import unittest
from unittest import mock

try:
    import numpy as np
    import scipy  # noqa: F401
except ImportError:      # pragma: no cover
    raise unittest.SkipTest("needs numpy and scipy") from None
try:
    import torch
    torch.set_num_threads(1)
except ImportError:      # pragma: no cover
    torch = None

from kit import fastrender as fr
from kit import gpurender as gr

CS = 32


def tile(seed=0, layers=65):
    return fr.made_up_tile(48, 64, layers, CS, seed)


def by_hand(box, origin, pts, nrm, ok, offs):
    """Trilinear samples with zero outside the box, from the definition."""
    q = pts[None] + offs[:, None, None, None] * nrm[None]
    c = q[..., ::-1] - np.asarray(origin, np.float64)
    inside = ((c >= 0) & (c <= np.array(box.shape) - 1)).all(-1) & ok[None]
    out = np.zeros(inside.shape)
    c = c[inside]
    f = np.minimum(np.floor(c), np.array(box.shape) - 2).astype(int)
    w = c - f
    v = np.zeros(len(c))
    for d in np.ndindex(2, 2, 2):
        weight = np.prod(np.where(np.array(d), w, 1 - w), axis=1)
        v += weight * box[tuple((f + np.array(d)).T)]
    out[inside] = v
    return out


class TestCpu(unittest.TestCase):
    def test_plain_render_is_trilinear(self):
        chunks, where, *t = tile(layers=9)
        box, origin = fr.dense_box(chunks, where, CS)
        ref = fr.render_plain(box, origin, *t)
        hand = by_hand(box, origin, *t)
        self.assertGreater(int((ref > 0).sum()), ref.size // 2)
        self.assertLessEqual(float(np.abs(ref - hand).max()), 0.5 + 1e-4)       # rounding to whole gray levels

    def test_render_gives_the_same_bytes(self):
        for seed in range(3):
            chunks, where, pts, nrm, ok, offs = tile(seed)
            box, origin = fr.dense_box(chunks, where, CS)
            for flip in (False, True):
                ref = fr.render_plain(box, origin, pts, nrm, ok, offs, flip)
                for threads in (1, 4, None):
                    new = fr.render(box, origin, pts, nrm, ok, offs, flip, threads=threads)
                    self.assertEqual((new.dtype, new.tobytes()), (np.uint8, ref.tobytes()))
            up = fr.render(box, origin, pts, nrm, ok, offs)
            self.assertEqual(up[::-1].tobytes(), ref.tobytes())                 # offsets() is symmetric about 0

    def test_samples_outside_the_box_match_too(self):
        chunks, where, pts, nrm, ok, offs = tile()
        box, origin = fr.dense_box(chunks, where, CS)
        pts = pts.copy()
        pts[..., 2] = np.random.default_rng(5).uniform(origin[0] - 4, origin[0] + box.shape[0] + 4, ok.shape)
        self.assertEqual(fr.render(box, origin, pts, nrm, ok, offs).tobytes(),
                         fr.render_plain(box, origin, pts, nrm, ok, offs).tobytes())

    def test_a_missing_chunk_shows(self):
        chunks, where, *t = tile()
        box, origin = fr.dense_box(chunks, where, CS)
        gone = [c for c in where if chunks[c] is not None][len(where) // 2]
        box2, _ = fr.dense_box({**chunks, gone: None}, where, CS)
        self.assertFalse(gr.parity(fr.render_plain(box, origin, *t), fr.render(box2, origin, *t))["pass"])

    def test_chunks_for_holds_every_voxel_the_render_reads(self):
        """A volume much larger than the tile: the render from chunks_for's box equals the render from all of it."""
        rng = np.random.default_rng(3)
        shape = (160, 160, 160)
        vol = rng.integers(0, 256, shape, dtype=np.uint8)
        _, _, pts, nrm, ok, offs = tile(layers=21)
        pts = pts + np.array([20.3, 10.7, 5.1])
        chunks = {c: vol[tuple(slice(v * CS, (v + 1) * CS) for v in c)] for c in np.ndindex(5, 5, 5)}
        where = fr.chunks_for(pts, nrm, ok, offs, shape, CS)
        self.assertLess(len(where), 80)
        box, origin = fr.dense_box(chunks, where, CS)
        self.assertEqual(fr.render(box, origin, pts, nrm, ok, offs).tobytes(),
                         fr.render_plain(vol, (0, 0, 0), pts, nrm, ok, offs).tobytes())
        self.assertEqual(fr.chunks_for(pts, nrm, np.zeros_like(ok), offs, shape, CS), [])
        self.assertEqual(fr.chunks_for(pts + 1e4, nrm, ok, offs, shape, CS), [])

    def one_sided(self):
        """One pixel at z 10 in 8^3 chunks of value 50, 100 and 150 along z, sampled at offsets 0, 2, 4 and 6."""
        pts, nrm = np.array([[[4.0, 4.0, 10.0]]]), np.array([[[0.0, 0.0, 1.0]]])
        chunks = {(z, 0, 0): np.full((8, 8, 8), v, np.uint8) for z, v in enumerate((50, 100, 150))}
        return chunks, (pts, nrm, np.ones((1, 1), bool), np.array([0.0, 2.0, 4.0, 6.0])), (24, 8, 8)

    def test_chunks_for_with_flip_and_offsets_on_one_side(self):
        chunks, t, shape = self.one_sided()
        full = np.concatenate([chunks[(z, 0, 0)] for z in range(3)])
        for flip, want, where in ((False, [100, 100, 100, 150], [(1, 0, 0), (2, 0, 0)]),
                                  (True, [100, 100, 50, 50], [(0, 0, 0), (1, 0, 0)])):
            self.assertEqual(fr.chunks_for(*t, shape, 8, flip=flip), where)
            self.assertEqual(fr.render_plain(full, (0, 0, 0), *t, flip=flip).ravel().tolist(), want)
            box, origin = fr.dense_box(chunks, where, 8)
            for f in (fr.render, fr.render_plain):
                self.assertEqual(f(box, origin, *t, flip=flip).ravel().tolist(), want)
            if torch is not None:
                new = gr.render_chunks(chunks, where, *t, flip=flip, cs=8, device="cpu")
                self.assertEqual(new.ravel().tolist(), want)

    def test_offsets(self):
        self.assertEqual(fr.offsets(4, 2).tolist(), [-3, -1, 1, 3])
        for bad in ((0, 1), (3, 0), (3, float("nan")), (3, float("inf"))):
            with self.assertRaises(fr.RenderError):
                fr.offsets(*bad)

    def test_refusals(self):
        chunks, where, pts, nrm, ok, offs = tile(layers=3)
        box, origin = fr.dense_box(chunks, where, CS)
        nan = pts.copy()
        nan[ok.nonzero()[0][0], ok.nonzero()[1][0], 1] = np.nan
        bad = pts.copy()
        bad[~ok] = np.nan                                   # NaN where nothing is rendered is fine
        self.assertEqual(fr.render(box, origin, bad, nrm, ok, offs).tobytes(),
                         fr.render(box, origin, pts, nrm, ok, offs).tobytes())
        for f in (fr.render, fr.render_plain):
            for args in ((box, origin, nan, nrm, ok, offs), (box, origin, pts, nrm, ok, [0, np.inf]),
                         (box, origin, pts[:-1], nrm, ok, offs), (box.astype(np.uint16), origin, pts, nrm, ok, offs),
                         (box[:0], origin, pts, nrm, ok, offs), (box[0], origin, pts, nrm, ok, offs)):
                with self.assertRaises(fr.RenderError):
                    f(*args)

    def test_a_cut_off_or_absent_chunk_is_not_zeros(self):
        chunks, where, *_ = tile(layers=3)
        c = next(c for c in where if chunks[c] is not None)
        for v in (chunks[c][:-1], chunks[c][:0], chunks[c].astype(np.int16), np.zeros((1, 1, 1), np.uint8)):
            with self.assertRaisesRegex(fr.RenderError, "cut off, or another type"):
                fr.dense_box({**chunks, c: v}, where, CS)
        with self.assertRaisesRegex(fr.RenderError, "was not given"):
            fr.dense_box({k: v for k, v in chunks.items() if k != c}, where, CS)
        with self.assertRaisesRegex(fr.RenderError, "no chunks were given"):
            fr.dense_box(chunks, [], CS)

    def test_parity(self):
        a = np.full((4, 10, 100), 100, np.uint8)
        self.assertTrue(gr.parity(a, a.copy())["pass"])
        b = a.copy()
        b[0, 0, 0] = 101                                    # 1 of 4,000 voxels off by 1 passes
        self.assertTrue(gr.parity(a, b)["pass"])
        b[0, 0, :5] = 101                                   # 5 of 4,000 do not
        self.assertFalse(gr.parity(a, b)["pass"])
        c = a.copy()
        c[1, 2, 3] = 102                                    # nor does one voxel off by 2
        self.assertFalse(gr.parity(a, c)["pass"])
        for ref, new in ((a, a[:3]), (a[:0], a[:0]), (a * 0, a * 0), (a, a.astype(np.int16))):
            self.assertFalse(gr.parity(ref, new)["pass"])   # another shape, nothing compared, nothing rendered

    def test_the_bar(self):
        self.assertEqual((gr.BAR_IDENTICAL, gr.BAR_MAX_ABS), (0.999, 1))


@unittest.skipIf(torch is None, "torch")
class TestTorch(unittest.TestCase):
    def both(self, chunks, where, *t, **kw):
        box, origin = fr.dense_box(chunks, where, CS)
        flip = kw.get("flip", False)
        return fr.render(box, origin, *t, flip=flip), gr.render_chunks(chunks, where, *t, cs=CS, device="cpu", **kw)

    def test_float64_differs_nowhere(self):
        for seed in range(3):
            for flip in (False, True):
                rec = gr.parity(*self.both(*tile(seed), flip=flip))
                self.assertEqual((rec["pass"], rec["differ"]), (True, 0), rec)

    def test_float32_meets_the_bar(self):
        rec = gr.parity(*self.both(*tile(), precision="float32"))
        self.assertTrue(rec["pass"], rec)

    def test_batches_change_nothing(self):
        ref, new = self.both(*tile(), batch=1000)
        self.assertEqual(ref.tobytes(), new.tobytes())

    def test_box_edges_and_outside(self):
        chunks, where, pts, nrm, ok, offs = tile()
        chunks = {c: np.maximum(np.zeros((CS,) * 3, np.uint8) if v is None else v, 2) for c, v in chunks.items()}
        a = np.array(where)
        where = [tuple(int(v) for v in c + a.min(0)) for c in np.ndindex(*(a.max(0) - a.min(0) + 1))]
        chunks.update({c: np.full((CS,) * 3, 9, np.uint8) for c in where if c not in chunks})
        box, origin = fr.dense_box(chunks, where, CS)
        hi, lo = [origin[k] + box.shape[k] - 1.0 for k in range(3)], [float(v) for v in origin]
        rng = np.random.default_rng(2)
        pts, ok = pts.copy(), ok.copy()
        ok[:7] = True
        pts[20:, :, 2] = rng.uniform(lo[0] - 5, hi[0] + 5, pts[20:, :, 2].shape)
        pts[0, :, 2], pts[1, :, 1], pts[2, :, 0], pts[3] = hi[0], hi[1], hi[2], hi[::-1]
        pts[4, :, 2], pts[5, :, 1], pts[6, :, 0] = lo[0], lo[1], lo[2]
        ref, new = self.both(chunks, where, pts, nrm, ok, offs)
        self.assertEqual(float(offs[32]), 0.0)
        self.assertTrue((ref[32, :7] > 1).all())            # the first and last voxel of the box are read, not 0
        self.assertEqual(ref.tobytes(), new.tobytes())

    def test_a_missing_chunk_fails_the_bar(self):
        chunks, where, *t = tile()
        ref, _ = self.both(chunks, where, *t)
        gone = [c for c in where if chunks[c] is not None][len(where) // 2]
        self.assertFalse(gr.parity(ref, gr.render_chunks({**chunks, gone: None}, where, *t, cs=CS))["pass"])

    def test_pool_across_tiles(self):
        pool = gr.ChunkPool(CS, "cpu")
        chunks, where, pts, nrm, ok, offs = tile()
        stored = {c for c in where if chunks[c] is not None}
        for shift in (0, 3):                                # the second tile reads mostly the same chunks
            moved = pts + np.array([shift, 0, 0])
            use = [c for c in fr.chunks_for(moved, nrm, ok, offs, (10 ** 4,) * 3, CS) if c in chunks]
            ref, new = self.both(chunks, use, moved, nrm, ok, offs, pool=pool)
            self.assertEqual(ref.tobytes(), new.tobytes())
        self.assertLessEqual(pool.uploaded, len(stored))
        self.assertGreater(pool.reused, 0)

    def test_pool_reuses_slots_and_grows_for_a_large_tile(self):
        rng = np.random.default_rng(0)
        chunks = {(0, 0, i): rng.integers(0, 256, (4,) * 3, dtype=np.uint8) for i in range(30)}
        keys = list(chunks)
        pool = gr.ChunkPool(4, "cpu", max_chunks=8)
        pool.slots(chunks, keys[:6])
        pool.slots(chunks, keys[6:12])                      # over 8: the first six give up their slots
        self.assertEqual(set(pool.slot), set(keys[6:12]))
        s = pool.slots(chunks, keys[:20])                   # one tile that needs 20
        self.assertEqual(len(set(s)), 20)
        for c, v in zip(keys[:20], s):
            np.testing.assert_array_equal(pool.data[v].numpy(), chunks[c])
        self.assertFalse(pool.data[0].any())

    def test_refusals(self):
        chunks, where, *t = tile(layers=3)
        c = next(c for c in where if chunks[c] is not None)
        for kw, use, why in (({"precision": "half"}, chunks, "not float64 or float32"),
                             ({"pool": gr.ChunkPool(16, "cpu")}, chunks, "the pool holds"),
                             ({}, {**chunks, c: chunks[c][:-1]}, "cut off, or another type"),
                             ({}, {k: v for k, v in chunks.items() if k != c}, "was not given")):
            with self.assertRaisesRegex(fr.RenderError, why):
                gr.render_chunks(use, where, *t, cs=CS, device="cpu", **kw)
        with self.assertRaisesRegex(fr.RenderError, "no chunks were given"):
            gr.render_chunks(chunks, [], *t, cs=CS, device="cpu")

    def test_devices(self):
        self.assertIn(gr.pick_device("auto"), ("cpu", "cuda"))
        self.assertEqual([gr.default_precision(d) for d in ("mps", "cpu", "cuda:0")], ["float32", "float64", "float64"])


class TestCheck(unittest.TestCase):
    ARGS = ["check", "--size", "24", "32", "--layers", "5", "--repeats", "1"]

    def run_main(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = gr.main([*self.ARGS, *extra])
        return code, out.getvalue(), err.getvalue()

    def test_cpu_renders_alone(self):
        code, out, _ = self.run_main("--device", "none", "--json")
        rec = json.loads(out)
        self.assertEqual((code, rec["pass"], sorted(rec["renders"])), (0, True, ["render", "render_plain"]))
        self.assertEqual(rec["renders"]["render"]["differ"], 0)
        self.assertEqual(len(rec["renders"]["render"]["seconds"]), 1)

    @unittest.skipIf(torch is None, "torch")
    def test_with_torch(self):
        code, out, _ = self.run_main("--device", "cpu")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"render_chunks: 0 of 3840 voxels differ, at most by 0: pass; seconds \d")

    def test_a_wrong_render_fails_without_a_speed(self):
        real = fr.render

        def off(*a, **kw):
            out = real(*a, **kw)
            out[0, 0, 0] ^= 1
            return out

        with mock.patch.object(fr, "render", off):
            code, out, _ = self.run_main("--device", "none")
        self.assertEqual(code, 1)
        self.assertIn("FAIL", out)
        self.assertNotIn("seconds", out)

    def test_nothing_rendered_is_no_pass(self):
        real = fr.made_up_tile

        def empty(*a):
            chunks, where, *t = real(*a)
            return ({c: None for c in chunks}, where, *t)

        with mock.patch.object(fr, "made_up_tile", empty):
            code, out, _ = self.run_main("--device", "none")
        self.assertEqual(code, 1)
        self.assertNotIn("seconds", out)

    def test_bad_input_is_one_line_and_exit_2(self):
        cases = [("--layers", "0", "--device", "none")]
        if torch is None or not torch.cuda.is_available():
            cases.append(("--device", "cuda"))
        if torch is not None:
            cases.append(("--device", "no-such-device"))
        for extra in cases:
            code, out, err = self.run_main(*extra)
            self.assertEqual((code, out), (2, ""))
            self.assertRegex(err, r"\Agpurender: [^\n]+\n\Z")
        for extra in (("--size", "0", "5"), ("--threads", "0"), ("--batch", "0"), ("--precision", "half")):
            with self.assertRaises(SystemExit) as e, contextlib.redirect_stderr(io.StringIO()):
                gr.main([*self.ARGS, *extra])
            self.assertEqual(e.exception.code, 2)

    def test_without_torch(self):
        with mock.patch.dict("sys.modules", {"torch": None}):
            code, _, err = self.run_main()
        self.assertEqual(code, 2)
        self.assertTrue(re.search("needs torch", err))


if __name__ == "__main__":
    unittest.main()
