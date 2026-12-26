"""Lasagnetta Lite: the Lasagnetta preview in small, resumable units, for 8 GB GPUs, Apple Silicon (MPS) and CPUs.

    python scripts/lasagnetta/lite.py --ct CT --region Z0 Z1 Y0 Y1 X0 X1 --out DIR --name NAME
           [--build release|w24] [--device auto|cuda|mps|cpu] [--precision auto|fp32|bf16|fp16]
           [--unit 768] [--tile 256 | --tile 128] [--input-level 0] [--levels 4]

What changes against `preview.py` (same weights, same recipe, same tile lattice, same output layout):

- Units. The region is cut into cubes of `--unit` input voxels (default 768, four tile cores) on the same tile lattice
  as one whole-region run, so every output voxel comes from the same tile with the same input. Memory holds one
  unit's products and one tile slab, whatever the region's size.
- Resume. Each finished unit writes its finest-level chunks and then a marker, `DIR/NAME.lite/units/I.json`; a rerun
  with the same settings skips finished units, and refuses to continue a run made with other settings or to write into
  a field whose settings are gone.
- Empty tiles. A tile whose CT has no voxel above 0 (outside a masked scan) is skipped and left as fill, as
  `preview.py` and villa's predict3d skip them.
- Pyramid. The coarser levels are pooled at the end from the finest level on disk, in slabs of z rows, with the same
  pooling as `preview.py` (numpy), so memory stays bounded there too.
- Devices and precision. `--device auto` takes CUDA, then MPS, then CPU. `--precision auto` is bf16 on CUDA
  (Ampere or newer) and on CPU, fp16 on older CUDA cards and on MPS. fp32 is always available.
- Builds. `release` is the three-student release (the full model). `w24` is the w24 student alone, about 2.5 times
  less compute; its agreement with villa against the release's is in docs/tools/lasagnetta.md, section "Lite".

Model output, a preview of villa's lasagna field, not a reading of any text.
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lasnet as M  # noqa: E402
import lgcommon as C  # noqa: E402
import preview as P  # noqa: E402

BUILDS = {"release": ["lasagnetta-l32n.pt", "lasagnetta-xl.pt", "lasagnetta-w24.pt"], "w24": ["lasagnetta-w24.pt"]}
SHA256 = {"lasagnetta-l32n.pt": "ea9d7980d400338490cc936569ffbaca0043f4faae3a71999249b8eadb4e662b",
          "lasagnetta-xl.pt": "d521c052a4089443fce53cde0c0b356c53d2cab6ea15351853eff19d8fd05e2b",
          "lasagnetta-w24.pt": "ebb10e109b95e63a64a560c79f0c130b2b71bc81c43b651d8f3594e561d43b52"}
DTYPES = {"fp32": None, "bf16": torch.bfloat16, "fp16": torch.float16}
SLAB_ROWS = P.CHUNK  # output z rows pooled at a time in the pyramid pass: whole chunks, as each slab writes its own


def pick_device(name):
    if name != "auto":
        return torch.device(name)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if getattr(torch.backends, "mps", None) is not None and torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def pick_precision(name, device):
    if name != "auto":
        return name
    if device.type == "cuda":
        return "bf16" if torch.cuda.get_device_capability(device)[0] >= 8 else "fp16"
    return "fp16" if device.type == "mps" else "bf16"


class Cast(torch.nn.Module):
    """One student under autocast to `dtype` on its device (fp32: no autocast)."""

    def __init__(self, net, device, dtype):
        super().__init__()
        self.net, self.device_type, self.dtype = net, device.type, dtype

    def forward(self, x):
        if self.dtype is None:
            with torch.autocast(device_type=self.device_type, enabled=False):
                return self.net(x)
        with torch.autocast(device_type=self.device_type, dtype=self.dtype):
            return self.net(x)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load(build, device, precision, dest=Path.home() / ".cache" / "lasagnetta"):
    """The build's students, each cast to the precision, as one net (an Ensemble for the release)."""
    from huggingface_hub import hf_hub_download
    nets = []
    for name in BUILDS[build]:
        path = Path(hf_hub_download(P.RELEASE["repo"], name, local_dir=str(dest)))
        if sha256(path) != SHA256[name]:
            raise SystemExit(f"{path}: not the published {name}")
        ck = torch.load(path, map_location="cpu", weights_only=True)
        net = M.build(ck["config"])
        net.load_state_dict(ck["state_dict"])
        nets.append(Cast(net.to(device).eval(), device, DTYPES[precision]))
    return nets[0] if len(nets) == 1 else M.Ensemble(nets).eval()


def units(region, unit):
    """The unit cubes of the region, in order: ((z0, z1), (y0, y1), (x0, x1)) in input voxels."""
    axes = [[(a + k, min(b, a + k + unit)) for k in range(0, b - a, unit)] for a, b in region]
    return [(z, y, x) for z in axes[0] for y in axes[1] for x in axes[2]]


def check_unit(unit, tile, margin=P.MARGIN):
    core = tuple(t - 2 * margin for t in tile)
    for c in core:
        if unit % c:
            raise SystemExit(f"--unit {unit} must be a multiple of the tile core {c}, so units share one tile lattice")
    if unit % (4 * P.CHUNK):
        raise SystemExit(f"--unit {unit} must be a multiple of {4 * P.CHUNK}, so units own whole output chunks")


def settings_of(a, region, device, precision):
    return {"build": a.build, "files": {n: SHA256[n] for n in BUILDS[a.build]}, "ct": a.ct, "region": region,
            "input_level": a.input_level, "tile": list(a.tile), "unit": a.unit, "precision": precision,
            "recipe": {"cos_blur": list(P.RELEASE["cos_blur"]), "cos_offset": P.RELEASE["cos_offset"]},
            "device_type": device.type}


def write_unit(out, name, ureg, res, input_level, base_shape):
    """The unit's finest-level chunks into the shared arrays (cos at input_level + 1, the rest at + 2)."""
    for g in P.GROUPS:
        lvl = input_level + (1 if g == "cos" else 2)
        s = 2 ** lvl // 2 ** input_level
        reg = [(a // s, b // s) for a, b in ureg]
        lw = P.LevelWriter(Path(out) / f"{name}_{g}.ome.zarr", lvl, reg, [-(-n // 2 ** lvl) for n in base_shape])
        for i in range(0, res[g].shape[0], P.CHUNK):
            for j in range(0, res[g].shape[1], P.CHUNK):
                for k in range(0, res[g].shape[2], P.CHUNK):
                    lw.chunk(res[g], i, j, k)


def pyramid(out, name, region, input_level, base_shape, levels):
    """The coarser levels, pooled from the finest level on disk in slabs; the metadata as preview.FieldWriter writes
    it. Returns the levels written per product."""
    fw = P.FieldWriter(out, name, region, input_level, base_shape, levels, workers=4)
    for kind, groups in (("scalar", ("cos",)), ("scalar", ("grad_mag",)), ("normal", ("nx", "ny"))):
        plan = fw.plans[groups[0]]
        for (lvl, reg), (nlvl, nreg) in zip(plan, plan[1:]):
            srcs = [C.local_zarr(Path(out) / f"{name}_{g}.ome.zarr" / str(lvl)) for g in groups]
            for z0 in range(nreg[0][0], nreg[0][1], SLAB_ROWS):
                z1 = min(nreg[0][1], z0 + SLAB_ROWS)
                box = ((2 * z0, 2 * z1), reg[1], reg[2])
                arrs = [C.read_box_from(m, get, box)[0] for m, get in srcs]
                cur = P.pool2(arrs[0] if kind == "scalar" else np.stack(arrs), kind)
                sub = ((z0, z1), nreg[1], nreg[2])
                for gi, g in enumerate(groups):
                    lw = P.LevelWriter(Path(out) / f"{name}_{g}.ome.zarr", nlvl, sub,
                                       [-(-n // 2 ** nlvl) for n in base_shape])
                    arr = cur if kind == "scalar" else cur[gi]
                    for i in range(0, arr.shape[0], P.CHUNK):
                        for j in range(0, arr.shape[1], P.CHUNK):
                            for k in range(0, arr.shape[2], P.CHUNK):
                                lw.chunk(arr, i, j, k)
    fw.rows = lambda res, z: None             # every chunk is written above: finish() writes only the metadata
    fw.pyramid = lambda arr, kind, n: []
    fw.finish({g: np.zeros((0, 0, 0), np.uint8) for g in P.GROUPS})
    return {g: [lvl for lvl, _ in fw.plans[g]] for g in P.GROUPS}


def run(a, log=print, net=None):
    """The preview of a's region in units; net, when given, replaces the build's weights (tests)."""
    device = pick_device(a.device)
    precision = pick_precision(a.precision, device)
    a.tile = tuple(a.tile) * (3 // len(a.tile)) if len(a.tile) in (1, 3) else None
    if a.tile is None:
        raise SystemExit("--tile takes one size or three")
    check_unit(a.unit, a.tile)
    meta, get = P.source(a.ct)
    base_shape = a.base_shape or [n * 2 ** a.input_level for n in meta["shape"]]
    region = [list(r) for r in P.round_region(list(zip(a.region[::2], a.region[1::2])), meta["shape"])]
    state = Path(a.out) / f"{a.name}.lite"
    settings = settings_of(a, region, device, precision)
    sf = state / "settings.json"
    old = [str(p) for g in P.GROUPS if (p := Path(a.out) / f"{a.name}_{g}.ome.zarr").exists()]
    if sf.exists() and json.loads(sf.read_text()) != settings:
        raise SystemExit(f"{sf} holds other settings: use another --out or --name, or remove {' '.join([str(state), *old])}")
    if not sf.exists() and old:
        raise SystemExit(f"{' '.join(old)}: a field of an earlier run, which would mix with this one; use another --out or "
                         "--name, or remove it")
    if len(old) < len(P.GROUPS) and any((state / "units").glob("*.json")):
        raise SystemExit(f"{state} says units are finished, but their field is not all there; remove "
                         f"{' '.join([str(state), *old])} to start over")
    (state / "units").mkdir(parents=True, exist_ok=True)
    part = sf.with_name("settings.json.part")                       # whole or not at all: a kill here must not stop a resume
    part.write_text(json.dumps(settings, indent=1) + "\n")
    os.replace(part, sf)
    net = net if net is not None else load(a.build, device, precision)
    us = units(region, a.unit)
    t0, done, skipped = time.perf_counter(), 0, 0
    for i, ureg in enumerate(us):
        marker = state / "units" / f"{i}.json"
        if marker.exists():
            skipped += 1
            continue
        tu = time.perf_counter()
        res, tiles = P.run(net, meta, get, ureg, device, batch=a.batch or 1, log=lambda s: None,
                           cos_blur=tuple(P.RELEASE["cos_blur"]), cos_offset=P.RELEASE["cos_offset"], tile=a.tile)
        write_unit(a.out, a.name, ureg, res, a.input_level, base_shape)
        marker.write_text(json.dumps({"unit": ureg, "tiles": tiles, "seconds": round(time.perf_counter() - tu, 2)}))
        done += 1
        log(f"PROGRESS {i + 1}/{len(us)} unit {ureg}: {tiles} tiles, {time.perf_counter() - tu:.1f} s")
        if a.stop_after and done >= a.stop_after:
            log(f"stopped after {done} units; rerun the same command to resume")
            return {"partial": True, "units": len(us), "done": done + skipped}
    levels = pyramid(a.out, a.name, region, a.input_level, base_shape, a.levels)
    rec = {"settings": settings, "units": len(us), "resumed_units": skipped, "levels": levels,
           "seconds": round(time.perf_counter() - t0, 2), "device": str(device), "torch": torch.__version__}
    if device.type == "cuda":
        rec["peak_gpu_gb"] = round(torch.cuda.max_memory_allocated(device) / 1e9, 2)
    elif device.type == "mps":
        rec["mps_driver_gb"] = round(torch.mps.driver_allocated_memory() / 1e9, 2)
    (Path(a.out) / "lite.json").write_text(json.dumps(rec, indent=1) + "\n")
    return rec


def parser():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ct", required=True)
    ap.add_argument("--region", type=int, nargs=6, required=True, metavar=("Z0", "Z1", "Y0", "Y1", "X0", "X1"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--build", choices=sorted(BUILDS), default="release")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--precision", choices=("auto", *DTYPES), default="auto")
    ap.add_argument("--unit", type=int, default=768)
    ap.add_argument("--tile", type=int, nargs="+", default=[P.TILE])
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--input-level", type=int, default=0)
    ap.add_argument("--base-shape", type=int, nargs=3)
    ap.add_argument("--levels", type=int, default=4)
    ap.add_argument("--stop-after", type=int, default=0, help="stop after this many units (to test resume)")
    return ap


def main(argv=None):
    print(json.dumps(run(parser().parse_args(argv)), indent=1))


if __name__ == "__main__":
    main()
