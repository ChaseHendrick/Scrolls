"""A long-lived ink reader: one checkpoint loaded once per process, many windows, depths and orders mapped from a
queue, arrays in and arrays out (no window zarr, prep zarr, PNG or TIFF round trip).

Why. A reader harness that starts one process per map pays Python's start, the imports, the checkpoint load and the
first forward's warm-up (villa's torch.compile included) on every map, and writes and rereads its window and its map
on disk. On 640 px crops that was about 35 to 40 s of each 42 s run (a folder of the source repository
2026-10-08-first-letters-readers.md). This module keeps the reader loaded. It is opt-in: every harness's default path
is unchanged and still starts one process per map.

Readers
  villa  villa's flat ink inference (ink_9um and its drop-in checkpoints: Reader v2, d9v2, B1x and the like), engine
         "safe" (a script of the source repository's weights-only loader, imported unchanged, as entrant_run.py's safe
         engine runs it) or "villa" (villa's own loader). The model is villa's configure_model and
         prepare_model_for_inference, once. Each map is villa's infer_single_zarr step for step with villa's own
         functions (layer selection, centre crop and reversal, the occupancy block mask, FlatPatchReader's padding,
         FlatBlockDataset's normalization, run_block_inference, ChunkAccumulator's blend, iter_probability_tiles'
         clip, scale and truncation to uint8) on an in-memory window laid out as entrant_run.py's window zarr: a
         group whose only array "0" is (n, H, W) uint8 with chunks (n, 128, 128). The map is the uint8 image villa's
         TIFF holds. Patches are read and normalized in this process by one prefetch thread, never in loader worker
         processes: villa's --num-workers and --prefetch-factor change only speed, never a pixel.
  v8in   a snapshot of Youssef Nader's v8in (its ink8um package beside its weights): InkDetector loaded once
         (from_pretrained, as scripts/v8in_run.py does, or InkDetector(**config.json) with model.safetensors loaded
         strictly, as the title-ink adapter does), each map ink8um.inference.predict_stack on the window; float32
         probabilities, as v8in_run.py's .npy.

In one process: VillaReader(...).map(window, "forward"), V8inReader(...).map(window, reverse=True), or map_queue for
a list of requests. Across processes (a harness started once per map, as kit.inkbench's I1 starts entrant_run.py):

  python -m kit.inkworker serve villa --address SOCK --checkpoint CK [--engine safe] [-- villa's flags]
  python -m kit.inkworker serve v8in --address SOCK --model-dir SNAPSHOT [--loader from_pretrained] [--device cuda]
  python -m kit.inkworker hello --address SOCK [--json]     what the worker loaded, and the maps it has made
  python -m kit.inkworker stop --address SOCK

serve listens on a Unix socket (multiprocessing.connection, its HMAC handshake keyed by a random key written beside
the socket as SOCK.key, mode 0600), prints one INKWORKER READY line once the model is loaded, and maps requests one at
a time in arrival order (one reader per GPU; the listen backlog is the queue). Every request carries what its harness
expects (reader, engine, checkpoint, flags); the worker refuses a request whose reader is not the one it loaded, or
whose checkpoint file changed since the load, so a template can never get another reader's map. Clients:
entrant_run.py villa --worker SOCK (a folder of the source repository), or Client(address).map(window, expect=...).

Parity. a test of the source repository maps the same windows both ways, forward and reversed, and requires the same dtype
and a maximum absolute difference of 0 (villa with a small random network on villa's own inference code when villa
is importable; v8in with a stand-in snapshot). a script of the source repository is the same check on a real checkpoint and
a GPU, end to end through entrant_run.py, with the per-map times. Every map is model output, never a reading.

Standard library at import; numpy, torch, villa and the snapshot only when a reader is built, so the module imports
in any Python.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time

REPO = Path(__file__).resolve().parent.parent
SAFE_INFER = REPO / "scripts" / "ownink_ft" / "safe_infer.py"
PROTOCOL = 1
READERS = ("villa", "v8in")
VILLA_ENGINES = ("safe", "villa")
VILLA_PER_MAP = ("--direction",)                       # given per map
VILLA_REFUSED = ("--folder", "--output-prefix", "--checkpoint-path")   # one window in, one map out, one checkpoint
WINDOW_CHUNK_HW = (128, 128)                           # entrant_run.py's window zarr: chunks (n, 128, 128)
V8IN_LOADERS = ("from_pretrained", "state_dict")
SOCKET_MAX = 100                                       # AF_UNIX paths are limited to about 104 bytes
PREFETCH = 2
COMPILE_SHAPE_LIMIT = 8                                # torch._dynamo's default recompile limit per frame


class WorkerError(RuntimeError):
    """A refusal or a failed map, with the reason."""


def compiled_batch_sizes(batch_size, gpus=1, tta_variants=1, tta_batch_size=None):
    """The distinct batch sizes a villa map can send its model: run_block_inference batches 1 to batch_size x GPUs
    patches (images[keep] drops masked ones), and mirror TTA stacks them in chunks of tta_batch_size variants.
    villa compiles with dynamic=False, so each size is one compiled graph; past torch's recompile limit a long-lived
    worker would run new sizes eagerly."""
    per_batch = int(batch_size) * max(1, int(gpus))
    variants = max(1, int(tta_variants))
    if variants == 1:
        chunks = {1}
    else:
        per = variants if tta_batch_size is None else max(1, min(int(tta_batch_size), variants))
        chunks = {per, variants % per or per}
    return sorted({k * n for k in chunks for n in range(1, per_batch + 1)})


def compile_shape_limit():
    """torch's recompile limit (recompile_limit, or cache_size_limit in older torch), or COMPILE_SHAPE_LIMIT."""
    try:
        import torch._dynamo
        config = torch._dynamo.config
    except Exception:                                   # noqa: BLE001 (no dynamo: the default)
        return COMPILE_SHAPE_LIMIT
    for name in ("recompile_limit", "cache_size_limit"):
        value = getattr(config, name, None)
        if isinstance(value, int):
            return value
    return COMPILE_SHAPE_LIMIT


def sha256_file(path, chunk=1 << 22):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def file_stamp(path):
    """The file a reader loaded: its resolved path, size and modification time (checked before every map)."""
    p = Path(path).resolve()
    st = p.stat()
    return {"path": str(p), "size": st.st_size, "mtime_ns": st.st_mtime_ns}


def same_file(stamp, path):
    try:
        now = file_stamp(path)
    except OSError:
        return False
    return now == stamp


# ---------------------------------------------------------------- villa's flat inference

def villa_infer(engine):
    """villa's inference module for one engine. "safe" imports a script of the source repository (unchanged), which
    swaps villa's checkpoint loader for torch's weights-only one; "villa" keeps villa's loader, and is refused in a
    process where safe_infer is already loaded (the swap is process-wide)."""
    if engine not in VILLA_ENGINES:
        raise WorkerError(f"villa engine must be one of {VILLA_ENGINES}, not {engine!r}")
    if engine == "safe":
        if "safe_infer" not in sys.modules:
            spec = importlib.util.spec_from_file_location("safe_infer", SAFE_INFER)
            mod = importlib.util.module_from_spec(spec)
            sys.modules["safe_infer"] = mod
            try:
                spec.loader.exec_module(mod)
            except BaseException:
                sys.modules.pop("safe_infer", None)
                raise
    elif "safe_infer" in sys.modules:
        raise WorkerError("the villa engine needs villa's own checkpoint loader, and safe_infer has already swapped it "
                          "in this process: run one engine per process")
    from vesuvius.ink_detection.inference import infer
    return infer


class ArrayVolume:
    """An (n, H, W) array as villa reads a zarr array: shape, chunks, dtype and slicing."""

    def __init__(self, data, chunks):
        self.data = data
        self.shape = tuple(int(s) for s in data.shape)
        self.dtype = data.dtype
        self.chunks = tuple(int(c) for c in chunks)
        self.ndim = data.ndim

    def __getitem__(self, key):
        return self.data[key]


class ArrayGroup:
    """A zarr group of named arrays, as villa opens entrant_run.py's window zarr (only array "0")."""

    def __init__(self, arrays):
        self._arrays = {str(k): v for k, v in arrays.items()}

    def array_keys(self):
        return iter(list(self._arrays))

    def keys(self):
        return iter(list(self._arrays))

    def __getitem__(self, key):
        return self._arrays[str(key)]                  # KeyError for a missing level, as zarr's group


_READER_CLASSES = {}


def array_patch_reader(infer, array, **kw):
    """villa's FlatPatchReader reading an in-memory array instead of opening a zarr path (its own read, padding,
    centring and preprocessing dtype, unchanged)."""
    cls = _READER_CLASSES.get(id(infer))
    if cls is None:
        class ArrayPatchReader(infer.FlatPatchReader):
            def __init__(self, *, array, **kwargs):
                super().__init__(**kwargs)
                self._array = array

            def _ensure_array(self):
                return self._array

        cls = _READER_CLASSES[id(infer)] = ArrayPatchReader
    return cls(array=array, input_path="<window>", **kw)


class Prefetch:
    """Iterate a loader in a background thread, PREFETCH batches ahead (patch reading and villa's normalization
    overlap the forward passes). The batches and their order are the loader's own."""

    _END = object()

    def __init__(self, iterable, depth=PREFETCH):
        self._q = queue.Queue(maxsize=max(1, int(depth)))
        self._error = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._fill, args=(iterable,), daemon=True)
        self._thread.start()

    def _fill(self, iterable):
        try:
            for item in iterable:
                while not self._stop.is_set():
                    try:
                        self._q.put(item, timeout=0.1)
                        break
                    except queue.Full:
                        continue
                if self._stop.is_set():
                    return
        except BaseException as exc:                   # handed to the consumer, raised there
            self._error = exc
        finally:
            while not self._stop.is_set():
                try:
                    self._q.put(self._END, timeout=0.1)
                    break
                except queue.Full:
                    continue

    def __iter__(self):
        try:
            while True:
                item = self._q.get()
                if item is self._END:
                    if self._error is not None:
                        raise self._error
                    return
                yield item
        finally:
            self._stop.set()


class VillaReader:
    """villa's flat ink inference with the model loaded once; map() is villa's per-map step on an in-memory window.

    checkpoint: the .pth (ensemble members come in flags, as --ensemble-checkpoint, as villa takes them); engine: safe
    or villa; flags: villa's own inference flags exactly as the per-call command gives them (parsed by villa's own
    parse_args, so its defaults and checks apply), never --direction (given per map), --folder, --output-prefix or
    --checkpoint-path."""

    kind = "villa"

    def __init__(self, checkpoint, *, engine="safe", flags=(), chunk_hw=WINDOW_CHUNK_HW, prefetch=PREFETCH):
        import torch
        flags = [str(f) for f in flags]
        bad = [f for f in flags if f.split("=")[0] in VILLA_PER_MAP + VILLA_REFUSED]
        if bad:
            raise WorkerError(f"{bad}: the direction is given per map, and a worker maps one window per request "
                              "with one checkpoint")
        started = time.time()
        self.infer = infer = villa_infer(engine)
        try:
            args = infer.normalize_inference_paths(infer.parse_args(["<window>", str(checkpoint), "<map>.tif",
                                                                     *flags]))
        except SystemExit as exc:
            raise WorkerError(f"villa refused the flags {flags}: exit {exc.code}") from None
        if getattr(args, "folder", None) is not None:
            raise WorkerError("--folder: a worker maps windows, not folders")
        self.args, self.engine, self.flags = args, engine, flags
        self.chunk_hw = tuple(int(c) for c in chunk_hw)
        self.prefetch = int(prefetch)
        self.checkpoints = [file_stamp(p) for p in infer.resolve_checkpoint_paths(args)]
        if hasattr(torch, "set_float32_matmul_precision"):  # as villa's main
            torch.set_float32_matmul_precision("high")
        configured = infer.configure_model(args)
        if args.compile_model and len(args.gpu_ids) <= 1:   # villa compiles on one device only
            variants = 1
            if args.tta_mirror:
                variants = len(infer.iter_mirror_axes(infer.compute_equal_length_mirror_axes(
                    (configured.input_depth, configured.patch_size, configured.patch_size))))
            sizes = compiled_batch_sizes(args.batch_size, len(args.gpu_ids), variants, args.tta_batch_size)
            limit = compile_shape_limit()
            if len(sizes) > limit:
                raise WorkerError(
                    f"torch.compile is on and a map can send {len(sizes)} batch sizes ({sizes[0]} to {sizes[-1]}); "
                    f"villa compiles each one (dynamic=False) and torch keeps {limit}, so a long-lived worker "
                    f"would run later sizes eagerly: add --no-compile, or keep --batch-size x GPUs (with mirror TTA, "
                    f"its batch sizes) at {limit} or under")
        model, device = infer.prepare_model_for_inference(configured.model, gpu_ids=args.gpu_ids,
                                                          compile_model=args.compile_model,
                                                          compile_mode=args.compile_mode)
        self.configured = dataclasses.replace(configured, model=model)
        self.compiled = getattr(model, "_compiled_model", None) is not None   # villa's _CompiledWithEagerFallback
        self.device = device
        self.load_s = round(time.time() - started, 3)
        self.maps = 0
        self.map_s = 0.0

    def fell_back(self):
        """True once villa's compiled model has dropped to eager for good (a backend failure in some map)."""
        return self.compiled and getattr(self.configured.model, "_compiled_model", None) is None

    def identity(self):
        cm = self.configured
        return {"protocol": PROTOCOL, "reader": "villa", "engine": self.engine, "checkpoint": self.checkpoints[0],
                "ensemble": self.checkpoints[1:], "flags": list(self.flags), "device": str(self.device),
                "compiled": self.compiled, "compile_fell_back": self.fell_back(),
                "patch_size": int(cm.patch_size), "input_depth": int(cm.input_depth),
                "preprocessing": cm.preprocessing, "amp_dtype": str(cm.amp_dtype),
                "window_chunks": ["n", *self.chunk_hw], "load_s": self.load_s, "maps": self.maps,
                "map_s": round(self.map_s, 3), "pid": os.getpid(), "python": sys.executable}

    def check(self, expect):
        """Why a request expecting `expect` must not get this reader's map, or None. The loaded files are checked
        on every request, with or without `expect`."""
        for stamp in self.checkpoints:
            if not same_file(stamp, stamp["path"]):
                return f"{stamp['path']} changed or went away since this worker loaded it"
        if not expect:
            return None
        for key in ("reader", "engine"):
            if key in expect and expect[key] != {"reader": "villa", "engine": self.engine}[key]:
                return f"{key} {expect[key]!r} asked, this worker is {key} " \
                       f"{({'reader': 'villa', 'engine': self.engine})[key]!r}"
        if "flags" in expect and [str(f) for f in expect["flags"]] != self.flags:
            return f"villa flags {expect['flags']} asked, this worker was started with {self.flags}"
        if "checkpoint" in expect:
            want = str(Path(expect["checkpoint"]).resolve())
            if want != self.checkpoints[0]["path"]:
                return f"checkpoint {want} asked, this worker loaded {self.checkpoints[0]['path']}"
        return None

    def map(self, window, direction="forward"):
        """villa's uint8 map of an (n, H, W) window, read in `direction` (forward or reverse), as villa's infer would
        write it from entrant_run.py's window zarr. Returns (map, info)."""
        import numpy as np
        import torch
        from torch.utils.data import DataLoader
        infer, args, cm = self.infer, self.args, self.configured
        if direction not in ("forward", "reverse"):
            raise WorkerError(f"direction must be forward or reverse, not {direction!r}")
        if self.fell_back():
            raise WorkerError("torch.compile failed in an earlier map and villa's model now runs eagerly for good, "
                              "unlike a fresh per-call run: restart the worker (or start it with --no-compile)")
        a = np.asarray(window)
        if a.ndim != 3:
            raise WorkerError(f"a window is (n, H, W), not {list(a.shape)}")
        started = time.time()
        root = ArrayGroup({"0": ArrayVolume(a, (a.shape[0], *self.chunk_hw))})
        resolution = "0" if hasattr(root, "shape") else str(args.resolution)
        volume = infer.select_volume_level(root, resolution, source="<window>")
        depth_first, depth, height, width, chunk_h, chunk_w = infer._volume_axes(volume)
        patch_size = cm.patch_size
        stride = infer.resolve_patch_stride(patch_size=patch_size, overlap=args.overlap, explicit_stride=args.stride)
        blend_mode = str(args.blend_mode)
        if blend_mode == "auto":
            blend_mode = "constant" if stride >= patch_size else "hann"
        tile_shape = (patch_size, patch_size)
        if patch_size % 16:
            tile_shape = (chunk_h, chunk_w)
        layer_indices = infer.select_layer_indices(depth, layer_start=args.layer_start, layer_end=args.layer_end,
                                                   output_depth=cm.input_depth, direction=direction)
        reader = array_patch_reader(infer, volume, resolution=resolution, depth_axis_first=depth_first,
                                    height=height, width=width, layer_indices=layer_indices,
                                    output_depth=cm.input_depth, preprocessing=cm.preprocessing)
        mask = None if args.mask_path is None else infer.load_grayscale_mask(args.mask_path, (height, width))
        occupancy, occupancy_scale, _ = infer.build_lowres_block_mask(root, height=height, width=width,
                                                                      user_mask=mask)
        blocks = infer.iter_blocks((height, width), patch_size, stride, occupancy, occupancy_scale)
        dataset = infer.FlatBlockDataset(reader=reader, blocks=blocks, patch_size=patch_size,
                                         preprocessing=cm.preprocessing)
        loader = DataLoader(dataset, batch_size=args.batch_size * max(1, len(args.gpu_ids)), shuffle=False,
                            num_workers=0, pin_memory=self.device.type == "cuda", drop_last=False)
        weight_map = infer.compute_importance_map_2d(patch_size=(patch_size, patch_size), mode=blend_mode).numpy()
        tta_axes = (infer.compute_equal_length_mirror_axes((cm.input_depth, patch_size, patch_size))
                    if args.tta_mirror else ())
        acc_chunks = (min(tile_shape[0], height), min(tile_shape[1], width))
        psum = np.zeros((height, width), np.float32)   # villa's temporary zarr arrays, float32, fill 0
        wsum = np.zeros((height, width), np.float32)
        accumulator = infer.ChunkAccumulator(shape=(height, width), chunk_shape=acc_chunks, prob_sum_store=psum,
                                             weight_sum_store=wsum,
                                             contribution_counts=infer.compute_chunk_contribution_counts(
                                                 blocks, chunk_shape=acc_chunks))
        if blocks:
            batches = Prefetch(loader, self.prefetch) if self.prefetch > 0 else loader
            infer.run_block_inference(loader=batches, model=cm.model, accumulator=accumulator, weight_map=weight_map,
                                      mask=mask, device=self.device, amp_dtype=cm.amp_dtype, tta_axes=tta_axes,
                                      tta_batch_size=args.tta_batch_size)
            accumulator.flush_remaining()
        out = np.empty((height, width), np.uint8)       # the TIFF's pixels, tile by tile in villa's order
        tiles = infer.iter_probability_tiles(psum, wsum, tile_shape)
        for y0 in range(0, height, tile_shape[0]):
            for x0 in range(0, width, tile_shape[1]):
                out[y0:min(height, y0 + tile_shape[0]), x0:min(width, x0 + tile_shape[1])] = next(tiles)
        if self.device.type == "cuda":
            torch.cuda.synchronize(self.device)
        seconds = time.time() - started
        self.maps += 1
        self.map_s += seconds
        info = {"direction": direction, "shape": [height, width], "layers": [int(i) for i in layer_indices],
                "blocks": len(blocks), "blend_mode": blend_mode, "stride": int(stride), "seconds": round(seconds, 3)}
        if self.fell_back():          # as a per-call run failing at the same batch would; later maps refused
            info["compile_fell_back"] = True
        return out, info


# ---------------------------------------------------------------- v8in

def v8in_stack(window, depth, clip_max):
    """An (n, H, W) window as ink8um.inference.read_stack returns the same layers read from files: the centred
    `depth` layers (start max(0, (n - depth) // 2)), uint16 reduced to 8 bit (>> 8), clipped to [0, clip_max],
    stacked (H, W, depth) uint8."""
    import numpy as np
    a = np.asarray(window)
    if a.ndim != 3:
        raise WorkerError(f"a window is (n, H, W), not {list(a.shape)}")
    start = max(0, (a.shape[0] - int(depth)) // 2)
    sel = a[start:start + int(depth)]
    if sel.shape[0] != int(depth):
        raise WorkerError(f"need {depth} layers starting at index {start}, the window has {a.shape[0]}")
    layers = []
    for image in sel:
        if image.dtype == np.uint16:
            image = (image >> 8).astype(np.uint8)
        elif image.dtype != np.uint8:
            raise WorkerError(f"unsupported layer dtype {image.dtype} (expected uint8 or uint16)")
        layers.append(np.clip(image, 0, int(clip_max)).astype(np.uint8, copy=False))
    return np.stack(layers, axis=2)


class V8inReader:
    """v8in's InkDetector loaded once from a snapshot folder; each map is the snapshot's predict_stack.

    loader: from_pretrained (scripts/v8in_run.py) or state_dict (InkDetector(**config.json) with model.safetensors
    loaded strictly, the title-ink adapter's); device, fp16 (MPS autocast, as v8in_run.py --fp16) and threads (CPU
    threads, set once, as the per-call harness's OMP_NUM_THREADS) apply to every map."""

    kind = "v8in"

    def __init__(self, model_dir, *, loader="from_pretrained", device="cpu", fp16=False, threads=None):
        import torch
        if loader not in V8IN_LOADERS:
            raise WorkerError(f"loader must be one of {V8IN_LOADERS}, not {loader!r}")
        if fp16 and not str(device).startswith("mps"):
            raise WorkerError("fp16 is for MPS; CUDA already runs fp16 and the CPU stays fp32 (as v8in_run.py)")
        started = time.time()
        self.model_dir = Path(model_dir).resolve()
        if str(self.model_dir) not in sys.path:
            sys.path.insert(0, str(self.model_dir))
        import ink8um
        from ink8um import inference
        if threads:
            torch.set_num_threads(int(threads))
        if loader == "from_pretrained":
            model = ink8um.InkDetector.from_pretrained(str(self.model_dir))
            weights = self.model_dir / "model.safetensors"
        else:
            from safetensors.torch import load_file
            cfg = json.loads((self.model_dir / "config.json").read_text())
            model = ink8um.InkDetector(**cfg)
            weights = self.model_dir / "model.safetensors"
            model.load_state_dict(load_file(str(weights)), strict=True)
            model = model.eval()
        self.model, self.inference, self.loader = model, inference, loader
        self.device, self.fp16, self.threads = str(device), bool(fp16), threads
        self.weights = file_stamp(weights) if weights.is_file() else None
        self.depth = int(getattr(model, "in_depth", 24))
        self.clip_max = int(getattr(model, "clip_max", 200))
        self.load_s = round(time.time() - started, 3)
        self.maps = 0
        self.map_s = 0.0

    def identity(self):
        return {"protocol": PROTOCOL, "reader": "v8in", "model_dir": str(self.model_dir), "loader": self.loader,
                "weights": self.weights, "device": self.device, "fp16": self.fp16, "threads": self.threads,
                "in_depth": self.depth, "clip_max": self.clip_max, "load_s": self.load_s, "maps": self.maps,
                "map_s": round(self.map_s, 3), "pid": os.getpid(), "python": sys.executable}

    def check(self, expect):
        if self.weights is not None and not same_file(self.weights, self.weights["path"]):
            return f"{self.weights['path']} changed or went away since this worker loaded it"
        if not expect:
            return None
        if expect.get("reader", "v8in") != "v8in":
            return f"reader {expect['reader']!r} asked, this worker is v8in"
        if "model_dir" in expect and str(Path(expect["model_dir"]).resolve()) != str(self.model_dir):
            return f"snapshot {expect['model_dir']} asked, this worker loaded {self.model_dir}"
        if "loader" in expect and expect["loader"] != self.loader:
            return f"loader {expect['loader']!r} asked, this worker used {self.loader!r}"
        return None

    def predict(self, stack, *, reverse=False, stride=None, batch_size=16, workers=4, device=None):
        """predict_stack on an (H, W, depth) uint8 stack, under v8in_run.py's autocast. Returns float32 (H, W)."""
        import contextlib
        import torch
        started = time.time()
        autocast = (torch.autocast(device_type="mps", dtype=torch.float16) if self.fp16 else contextlib.nullcontext())
        with autocast:
            pred = self.inference.predict_stack(self.model, stack, reverse=reverse, stride=stride,
                                                batch_size=batch_size, num_workers=workers,
                                                device=device or self.device)
        self.maps += 1
        self.map_s += time.time() - started
        return pred

    def map(self, window, *, reverse=False, stride=None, batch_size=16, workers=4, device=None):
        """v8in_run.py's map of an (n, H, W) window: float32 (H, W), the .npy it would save. Returns (map, info)."""
        import numpy as np
        started = time.time()
        stack = v8in_stack(window, self.depth, self.clip_max)
        pred = self.predict(stack, reverse=reverse, stride=stride, batch_size=batch_size, workers=workers,
                            device=device)
        out = np.asarray(pred).astype(np.float32)     # save_prediction's .npy
        return out, {"reverse": bool(reverse), "stride": stride, "shape": list(out.shape),
                     "seconds": round(time.time() - started, 3)}

    def map_layers(self, folder, *, reverse=False, stride=None, batch_size=16, workers=4, device=None):
        """v8in_run.py's map of a layer folder (00.tif ...): the snapshot's read_stack, then predict_stack."""
        import numpy as np
        stack = self.inference.read_stack(Path(folder), depth=self.depth, clip_max=self.clip_max)
        pred = self.predict(stack, reverse=reverse, stride=stride, batch_size=batch_size, workers=workers,
                            device=device)
        return np.asarray(pred).astype(np.float32)


# ---------------------------------------------------------------- queue, server and client

def map_queue(reader, requests):
    """Map every request in order with one loaded reader: a dict with "window" and the reader's map options
    (villa: direction; v8in: reverse, stride, batch_size, workers, device). Yields (index, map, info)."""
    for i, req in enumerate(requests):
        req = dict(req)
        window = req.pop("window")
        req.pop("expect", None)
        m, info = reader.map(window, **req)
        yield i, m, info


def key_path(address):
    return Path(str(address) + ".key")


def check_address(address):
    if len(str(address)) > SOCKET_MAX:
        raise WorkerError(f"socket path {address} is {len(str(address))} bytes; Unix sockets take about {SOCKET_MAX}: "
                          "use a shorter one, such as /tmp/inkw-NAME.sock")
    return str(address)


def handle(reader, req, served):
    """One request's reply and whether to stop. Never raises: a bad request, a refusal or a failure gets a reply
    that says why, and the worker keeps serving."""
    if not isinstance(req, dict) or req.get("protocol", PROTOCOL) != PROTOCOL:
        return {"ok": False, "error": f"not a protocol {PROTOCOL} request"}, False
    op = req.get("op")
    try:
        if op == "hello":
            return {"ok": True, "identity": {**reader.identity(), "served": served}}, False
        if op == "stop":
            return {"ok": True, "identity": {**reader.identity(), "served": served}}, True
        if op != "map":
            return {"ok": False, "error": f"unknown op {op!r}"}, False
        expect = req.get("expect") or {}
        if not isinstance(expect, dict):
            return {"ok": False, "error": f"expect must be a dict, not {type(expect).__name__}"}, False
        why = reader.check(expect)
        if why:
            return {"ok": False, "error": "refused: " + why, "refused": True}, False
        m, info = reader.map(req["window"], **(req.get("options") or {}))
        return {"ok": True, "map": m, "info": info, "identity": reader.identity()}, False
    except Exception as exc:                            # noqa: BLE001 (the harness gets the reason and exits 2)
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}, False


def claim_address(address):
    """Refuse an address a live worker answers on; clear a dead worker's socket and key. A key file is created
    fresh with O_EXCL and O_NOFOLLOW, so a planted file or link at ADDRESS.key is never written through."""
    import socket
    if os.path.lexists(address):
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        probe.settimeout(2)
        try:
            probe.connect(address)
            live = True
        except OSError:
            live = False
        finally:
            probe.close()
        if live:
            raise WorkerError(f"a worker already serves {address}: stop it (python -m kit.inkworker stop --address "
                              f"{address}) or pick another address")
        os.unlink(address)
    kp = key_path(address)
    try:
        os.unlink(kp)                                   # a link is removed, never followed
    except FileNotFoundError:
        pass
    return kp


def _write_key(kp, key):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(kp), flags, 0o600)
    except FileExistsError:
        raise WorkerError(f"{kp} appeared while this worker was starting: another worker on the same address?") \
            from None
    with os.fdopen(fd, "wb") as fh:
        fh.write(key)


def serve(reader, address, *, authkey=None, out=None, ready=None):
    """Serve `reader` on a Unix socket until a stop request. Writes the handshake key to ADDRESS.key (0600) and one
    INKWORKER READY line (JSON identity) to `out`; `ready` (a threading.Event) is set once listening."""
    from multiprocessing.connection import Listener
    from multiprocessing import AuthenticationError
    out = out or sys.stdout
    address = check_address(address)
    key = authkey or os.urandom(32)
    kp = claim_address(address)
    _write_key(kp, key)
    served = 0
    try:
        with Listener(address, family="AF_UNIX", authkey=key) as listener:
            print("INKWORKER READY " + json.dumps(reader.identity(), default=str), file=out, flush=True)
            if ready is not None:
                ready.set()
            while True:
                try:
                    conn = listener.accept()
                except AuthenticationError:
                    print("INKWORKER refused a connection: wrong key", file=out, flush=True)
                    continue
                except (EOFError, OSError) as exc:      # a client that left during the handshake
                    print(f"INKWORKER dropped a connection during the handshake: {type(exc).__name__}", file=out,
                          flush=True)
                    continue
                with conn:
                    while True:
                        try:
                            req = conn.recv()
                        except (EOFError, OSError):
                            break
                        except Exception as exc:        # noqa: BLE001 (a message that will not unpickle)
                            req = None
                            reply, stop = {"ok": False, "error": f"unreadable request: {type(exc).__name__}: "
                                                                 f"{exc}"}, False
                        else:
                            reply, stop = handle(reader, req, served)
                        op = req.get("op") if isinstance(req, dict) else None
                        if reply.get("ok") and op == "map":
                            served += 1
                            info = reply.get("info") or {}
                            print("INKWORKER MAP " + json.dumps({"n": served, **{k: info.get(k) for k in (
                                "direction", "reverse", "shape", "blocks", "seconds")}}, default=str), file=out,
                                  flush=True)
                        elif not reply.get("ok"):
                            print("INKWORKER " + reply["error"], file=out, flush=True)
                        try:
                            conn.send(reply)
                        except OSError as exc:          # the client left before its reply
                            print(f"INKWORKER client left before its reply: {type(exc).__name__}", file=out,
                                  flush=True)
                            gone = True
                        except Exception as exc:        # noqa: BLE001 (a reply that will not pickle)
                            gone = not _send_quietly(conn, {"ok": False, "error": f"reply not sendable: "
                                                                                 f"{type(exc).__name__}: {exc}"})
                        else:
                            gone = False
                        if stop:
                            print("INKWORKER STOP " + json.dumps({"served": served}), file=out, flush=True)
                            return served
                        if gone:
                            break
    finally:
        for p in (address, str(kp)):
            try:
                os.unlink(p)
            except OSError:
                pass


def _send_quietly(conn, reply):
    try:
        conn.send(reply)
        return True
    except Exception:                                   # noqa: BLE001 (the client is gone)
        return False


class Client:
    """A connection to a serving worker. map() returns (map, info, identity); a refusal or failure raises
    WorkerError with the worker's reason."""

    def __init__(self, address, authkey=None):
        from multiprocessing.connection import Client as _Client
        address = check_address(address)
        if authkey is None:
            try:
                authkey = key_path(address).read_bytes()
            except OSError as exc:
                raise WorkerError(f"no worker key at {key_path(address)}: is a worker serving {address}?") from exc
        try:
            self.conn = _Client(address, family="AF_UNIX", authkey=authkey)
        except (OSError, EOFError) as exc:
            raise WorkerError(f"cannot reach a worker at {address}: {exc}") from exc

    def call(self, req):
        self.conn.send({"protocol": PROTOCOL, **req})
        rep = self.conn.recv()
        if not rep.get("ok"):
            raise WorkerError(rep.get("error") or "the worker failed")
        return rep

    def hello(self):
        return self.call({"op": "hello"})["identity"]

    def map(self, window, *, expect=None, **options):
        rep = self.call({"op": "map", "window": window, "expect": expect or {}, "options": options})
        return rep["map"], rep["info"], rep["identity"]

    def stop(self):
        return self.call({"op": "stop"})["identity"]

    def close(self):
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


# ---------------------------------------------------------------- command line

def build_reader(a):
    if a.reader == "villa":
        return VillaReader(a.checkpoint, engine=a.engine, flags=a.flags, prefetch=a.prefetch)
    return V8inReader(a.model_dir, loader=a.loader, device=a.device, fp16=a.fp16, threads=a.threads)


def build_parser():
    p = argparse.ArgumentParser(prog="python -m kit.inkworker", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="load one reader and map requests from a Unix socket until stopped")
    rs = s.add_subparsers(dest="reader", required=True)
    v = rs.add_parser("villa", help="villa's flat inference (ink_9um family)")
    v.add_argument("--address", required=True, help="Unix socket path (short: /tmp/inkw-NAME.sock)")
    v.add_argument("--checkpoint", required=True, help="the .pth the per-call command loads (ensemble members as "
                   "villa's --ensemble-checkpoint flag)")
    v.add_argument("--engine", default="safe", choices=VILLA_ENGINES, help="safe: safe_infer.py's weights-only "
                   "loader (entrant_run.py's safe engine); villa: villa's own loader")
    v.add_argument("--prefetch", type=int, default=PREFETCH, help="batches read ahead by one thread (0: none)")
    v.add_argument("flags", nargs="*", help="after --: villa's own inference flags, as the per-call command gives "
                   "them")
    w = rs.add_parser("v8in", help="a v8in snapshot")
    w.add_argument("--address", required=True, help="Unix socket path (short: /tmp/inkw-NAME.sock)")
    w.add_argument("--model-dir", required=True, help="the v8in snapshot folder (ink8um, config.json, weights)")
    w.add_argument("--loader", default="from_pretrained", choices=V8IN_LOADERS, help="from_pretrained as "
                   "v8in_run.py; state_dict as the title-ink adapter")
    w.add_argument("--device", default="cpu", help="torch device for every map (cpu, cuda, cuda:N, mps)")
    w.add_argument("--fp16", action="store_true", help="MPS fp16 autocast, as v8in_run.py --fp16")
    w.add_argument("--threads", type=int, help="CPU threads (torch.set_num_threads), as the per-call OMP_NUM_THREADS")
    for name, text in (("hello", "what a serving worker loaded and how many maps it made"),
                       ("stop", "stop a serving worker")):
        c = sub.add_parser(name, help=text)
        c.add_argument("--address", required=True, help="the serving worker's socket")
        c.add_argument("--json", action="store_true", help="the worker's identity as JSON")
    return p


def main(argv=None):
    if sys.stdout.isatty() and "--json" not in (argv if argv is not None else sys.argv[1:]):
        from kit import termstyle                      # the Scrolls look (AGENTS.md rule 16)
        termstyle.script()
    a = build_parser().parse_args(argv)
    try:
        if a.cmd == "serve":
            import logging
            logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(levelname)s %(message)s")  # villa's
            serve(build_reader(a), a.address)
            return 0
        with Client(a.address) as c:
            ident = c.hello() if a.cmd == "hello" else c.stop()
    except WorkerError as exc:
        print(f"inkworker: {exc}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(ident, default=str))
    else:
        print(f"{'stopped' if a.cmd == 'stop' else 'serving'}: {ident['reader']} pid {ident['pid']}, "
              f"{ident.get('served', ident['maps'])} maps, loaded in {ident['load_s']} s, "
              f"{ident['map_s']} s mapping")
        for k in ("engine", "checkpoint", "model_dir", "flags", "device"):
            if k in ident:
                val = ident[k]["path"] if isinstance(ident[k], dict) else ident[k]
                print(f"  {k}: {val}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
