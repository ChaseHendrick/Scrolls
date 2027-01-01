"""villa's flat ink inference with the per-tile normalization on the GPU: a drop-in for safe_infer.py and multi_infer.py.

    gpunorm_infer.py INPUT CHECKPOINT OUTPUT [villa's flags]     as safe_infer.py beside it
    gpunorm_infer.py --jobs JOBS.json                            as multi_infer.py beside it

Round 5 of the renderer work (22 October 2026, one B300) found
that villa's robust normalization, run in numpy in the loader's workers, held Reader V3's real maps to villa eager's
speed; done on the GPU it made them 2.70 times faster with the same maps. This module brings that to every map made
through villa's own command: Reader V3, our own models trained on its recipe, ensembles, mirror TTA, both directions.
Everything but the normalization stays villa's (the command line, loader, model, blending and written map), and the
checkpoints load with safe_infer.py's weights-only loader.

How. Under `tifxyz_robust` preprocessing villa's reader hands each tile over as float32. When the volume itself is
uint8, the dataset casts the tile back, which loses nothing, and the model wrapper normalizes it on the model's device
with rv3gpunorm, which computes villa's normalize_robust exactly (bit for bit on CPU tests, 64 of 64 real tiles
identical on a B300). A volume of any other dtype, and any other preprocessing, keeps villa's own CPU normalization.

One volume, one path. torch.stack turns a batch that mixes uint8 and float32 tiles into float32, and the wrapper
cannot tell its raw grey values from normalized ones, so the two kinds must never meet in a batch. The path is
therefore chosen per volume, and the switch in villa's module is set once and read per thread, so it holds with
villa's --loader-threads. Until 1 January 2027 this file swapped villa's function for the length of each read and
chose per tile: with more than one tile in a batch, and --loader-threads above 1 on a uint8 volume, or a volume of
another dtype where only some tiles held nothing but whole numbers from 0 to 255, raw grey values could reach the
model and the map was wrong without an error (docs/tools/inkrender.md, History).

When. On by default when CUDA is present: on a CPU-only machine villa's workers normalize in parallel and the swap
would move that work onto the main process. INK_GPU_NORM=0 turns it off (villa's path, for an A/B check),
INK_GPU_NORM=1 turns it on even without CUDA (tests). A GPUNORM line at the end gives the tiles the model saw and how
many were normalized on the GPU; INK_GPUNORM_OUT=FILE also writes it there as JSON.

The swap patches villa's module by name (FlatBlockDataset, normalize_flat_patch and prepare_model_for_inference),
checked on villa 6723ad15 and on villa main of 22 October 2026; the dataset under villa's threaded loader, on villa
9ee16ebe (31 December 2026). If a later villa stops calling those names, or its reader no longer shows the volume's
dtype, tiles stay on villa's path (correct, only slower) and the GPUNORM line shows fewer normalized tiles than seen.
"""
import json
import os
from pathlib import Path
import sys
import threading

HERE = Path(__file__).resolve().parent
for _d in (HERE, HERE.parent / "ownink_ft"):             # the repository's layout; in a container, files sit side by side
    if _d.is_dir() and str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

import numpy as np  # noqa: E402
import torch  # noqa: E402

import safe_infer  # noqa: E402,F401  (installs villa's weights-only checkpoint loader)
from vesuvius.ink_detection.inference import infer  # noqa: E402

import rv3gpunorm  # noqa: E402

ROBUST = "tifxyz_robust"
WRAPPERS = []                                           # every model this process prepared, wrapped
_VILLA_NORMALIZE = infer.normalize_flat_patch


def wanted(env=None):
    """Whether to swap: INK_GPU_NORM=0 off, =1 on, unset on only with CUDA."""
    v = (os.environ if env is None else env).get("INK_GPU_NORM", "")
    if v in ("0", "1"):
        return v == "1"
    if v:
        raise SystemExit(f"INK_GPU_NORM={v!r}: give 0 or 1, or leave it unset")
    return torch.cuda.is_available()


def as_uint8(patch):
    """patch as uint8 when that loses nothing (every value a whole number 0..255), else None."""
    if patch.dtype == np.uint8:
        return np.ascontiguousarray(patch)
    with np.errstate(invalid="ignore", over="ignore"):
        u = patch.astype(np.uint8)
        same = np.array_equal(u, patch)
    return np.ascontiguousarray(u) if same else None


_READ = threading.local()                               # .raw: this thread is inside a read that goes on as uint8


def _normalize(patch_ZYX, preprocessing):
    """villa's normalize_flat_patch, except in a thread that is reading a tile for the GPU: the tile as uint8."""
    if not getattr(_READ, "raw", False):
        return _VILLA_NORMALIZE(patch_ZYX, preprocessing)
    u = as_uint8(patch_ZYX)
    if u is None:                                       # never a silent mix of raw and normalized tiles in a batch
        raise ValueError("a uint8 volume gave a tile that is not whole numbers from 0 to 255: villa's reader has "
                         "changed; run with INK_GPU_NORM=0")
    return u


def source_is_uint8(reader):
    """Whether villa's reader reads a uint8 volume (the tile's own dtype is float32 under robust preprocessing)."""
    try:
        return np.dtype(reader._ensure_array().dtype) == np.uint8
    except AttributeError:                              # a villa whose reader hides its array: villa's path
        return False


class RawFlatBlockDataset(infer.FlatBlockDataset):
    """villa's FlatBlockDataset and its own __getitem__; only the normalize step differs, and only for a uint8 volume
    under robust preprocessing, whose tiles go on as uint8 for the GPU. Loader workers unpickle this class from this
    module, so the swap holds in them too."""

    def __getitem__(self, index):
        infer.normalize_flat_patch = _normalize         # the same object every time and never taken out: thread safe
        _READ.raw = self.preprocessing == ROBUST and source_is_uint8(self.reader)
        try:
            return super().__getitem__(index)
        finally:
            _READ.raw = False


def install():
    """Patch villa's inference module in this process. Idempotent."""
    if getattr(infer, "_gpunorm_installed", False):
        return
    orig_prepare = infer.prepare_model_for_inference

    def prepare(model, *a, **kw):
        m, device = orig_prepare(model, *a, **kw)
        w = rv3gpunorm.make_gpu_norm(m)                 # outside any compiled model; float input passes through
        WRAPPERS.append(w)
        return w, device

    infer.prepare_model_for_inference = prepare
    infer.FlatBlockDataset = RawFlatBlockDataset
    infer._gpunorm_installed = True


def counts():
    return {"tiles": sum(w.tiles for w in WRAPPERS), "normalized": sum(w.normalized for w in WRAPPERS),
            "models": len(WRAPPERS), "cuda": torch.cuda.is_available()}


def report(on):
    rec = {"on": bool(on), **counts()}
    print("GPUNORM " + json.dumps(rec), flush=True)
    out = os.environ.get("INK_GPUNORM_OUT")
    if out:
        Path(out).write_text(json.dumps(rec, indent=1))
    return rec


def main(argv):
    on = wanted()
    if on:
        install()
    if argv[:1] == ["--jobs"]:
        if len(argv) != 2:
            raise SystemExit("usage: gpunorm_infer.py --jobs JOBS.json")
        import multi_infer
        rc = 1 if multi_infer.run(json.loads(Path(argv[1]).read_text()), main=infer.main) else 0
    else:
        rc = infer.main(argv)
    report(on)
    return rc


if __name__ == "__main__":
    import gpunorm_infer                                # by module name, so spawned loader workers unpickle
    sys.exit(gpunorm_infer.main(sys.argv[1:]))          # RawFlatBlockDataset without re-running this script
