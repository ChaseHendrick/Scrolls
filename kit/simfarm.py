#!/usr/bin/env python3
"""simfarm: ScrollSim datasets at scale. Plan thousands of seeded synthetic scenes from one spec, render them in
parallel on one machine or across many batch jobs, and get a sharded dataset with exact truth, a manifest, a
dataset card and a loader.

ScrollSim v2 (kit.scrollsim2) renders one scroll, block by block. simfarm runs many: a spec names the kind of item,
how many, the fixed parameters and the ones to vary (uniform, log-uniform, integer, normal or a list), and every
item's parameters and seed come from a hash of the spec's seed and the item's index. So any machine, shard split or
order renders the same dataset bit for bit, and a stopped run picks up where it left off.

Kinds of item:
- patches: one scroll's geometry per item, then PER_ITEM sheet-holding boxes rendered from it with the same code as
  `scrollsim2 make` (each box equals the same crop of a full make, bit for bit), stacked into one shard with the
  winding labels and any truth extras (contact, u, v, w, ink, the noink twin's CT). Building the geometry once per
  item and rendering only the boxes makes a patch dataset far cheaper than whole volumes.
- scrolls: one whole `scrollsim2 make` per item (OME-Zarr pyramid, labels, optional surfaces).
- hardcases: one shard of ScrollSim Hard Cases 2D tiles per item (kit.hardcases).

  python -m kit.simfarm plan SPEC.json OUT            write OUT/manifest.json: every item's parameters and seed
  python -m kit.simfarm estimate SPEC.json [--workers N] [--hours H]   time item 0, extrapolate, size the jobs
  python -m kit.simfarm run OUT [--shard I/N|auto] [--workers N] [--max-items K]   render this shard's items
  python -m kit.simfarm status OUT                    items done, patches written, core time, time left
  python -m kit.simfarm verify OUT                    every finished shard opens and matches its record
  python -m kit.simfarm index OUT                     dataset.jsonl (one row per patch or tile) and README.md card
  python -m kit.simfarm jobs OUT --jobs N [--flavor F] [--timeout 30m] [--volume SRC] [--repo URL]
                                                      one `hf jobs run` line per shard (printed, never run)

A score on simulated data is model output on synthetic data and says nothing about a real scroll (kit.scrollsim2's
tool page, "Realism: in progress"). numpy and scipy; zarr for the zarr shard format and the scrolls kind.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

SCHEMA = 1
KINDS = ("patches", "scrolls", "hardcases")
DISTS = ("uniform", "loguniform", "int", "normal", "choice")
FORMATS = ("zarr", "npz")
PLANS = ("list", "streamed")
PLAN_CHECK = 64          # a streamed plan checks this many items' parameters at plan time (first, last, spread)
INCOMPLETE = 75          # run's exit code when it stopped with items of its shard left: run it again
SHARD_ENVS = (("SLURM_ARRAY_TASK_ID", "SLURM_ARRAY_TASK_COUNT"), ("KIT_SHARD", "KIT_SHARDS"),
              ("JOB_COMPLETION_INDEX", "KIT_SHARDS"))
SPEC_DEFAULTS = {
    "name": "scrollsim-dataset",
    "kind": "patches",
    "items": 1,
    "seed": 0,
    "preset": "",
    "set": {},
    "vary": {},
    "format": "zarr",
    "pack": 1,               # items per shard file: 1 writes one file and record per item; K packs K items in one
    "plan": "list",          # list: manifest.json lists every item; streamed: it stores the spec only, items derive
    "license": "cc-by-4.0",
    "split": {},             # {"train": 0.8, "val": 0.1, "test": 0.1}: each item (a whole scroll) in one split
    "quant": {},             # storage quantization per array and the zarr layout (QUANT_HELP); {}: as rendered
    "patch": {"size": [64, 64, 64], "per_item": 16, "truth": [], "min_sheet": 0.05, "max_tries": 4,
              "noink_twin": False, "group": 1},
    "scroll": {"block": 128, "chunk": 64, "levels": 2, "surfaces": False, "truth": []},
    "hardcases": {"per_item": 200, "size": 256, "side": 0.3, "kinds": []},
    "off": [],               # ablation: scrollsim2 stages (STAGES) switched off in every item, after set and vary
}
# Ablation stages: what `off` (and `simfarm ablate --off`) sets in every item's scrollsim2 parameters, after `set` and
# `vary` (so the seeds and every other draw stay as they were). Each switches one part of the simulator to its
# neutral value; the stages are kit.scrollsim2's own parameter groups.
STAGES = {
    "crush": {"squash": 1.0, "flat": 0.0, "flat_core": 0.0, "buckle": 0.0, "overturn": 0.0},
    "folds": {"buckle": 0.0, "overturn": 0.0},
    "warp": {"warp": 0.0},
    "contact": {"contact_share": 0.0},
    "delam": {"delam": 0.0},
    "holes": {"holes": 0.0},
    "ends": {"ends": 0.0},
    "ripple": {"wave_amp": 0.0},
    "joins": {"kolle_every": 0.0, "kolle_glue": 0.0},
    "glue": {"kolle_glue": 0.0},
    "debris": {"debris": 0.0, "strands": 0.0, "dust": 0.0},
    "cracks": {"cracks": 0.0},
    "bubbles": {"bubbles": 0.0},
    "ply_var": {"ply_var": 0.0},
    "texture": {"fiber": 0.0, "library": ""},
    "ink": {"ink_um": 0.0, "ink_depth_um": 0.0},
    "phase": {"phase_mm": 0.0},
    "blur": {"blur": 0.0, "psf_z": 0.0, "psf_xy": 0.0},
    "edge": {"edge": 0.0},
    "noise": {"noise": 0.0, "nps": []},
    "cupping": {"cupping": 0.0},
    "rings": {"rings": 0.0},
    "slabs": {"slab_gain": 0.0},
    "bias": {"bias": 0.0},
    "quantization": {"quant": 0},
}
STAGE_NOTES = {
    "crush": "no crush: round windings (squash 1), no flat core, no folds",
    "folds": "no buckling or overturned folds",
    "warp": "no smooth displacement of the roll",
    "contact": "no pressed interfaces (windings lie apart)",
    "delam": "no ply separation",
    "holes": "no missing sheet",
    "ends": "no sheet ends (tears)",
    "ripple": "no short-scale radial ripple",
    "joins": "no kolleseis (sheet joins) and no glue",
    "glue": "no glue band in the joins",
    "debris": "no gap debris, strands or dust",
    "cracks": "no cracks",
    "bubbles": "no carbonization bubbles",
    "ply_var": "no density variation between plies",
    "texture": "no fiber texture and no texture library",
    "ink": "no ink (no ink truth either)",
    "phase": "no phase contrast",
    "blur": "no point spread (blur, psf_z, psf_xy 0)",
    "edge": "no phase-edge gain",
    "noise": "no noise (white and banded)",
    "cupping": "no beam-hardening cupping",
    "rings": "no ring artifacts",
    "slabs": "no acquisition slab gain steps",
    "bias": "no slow brightness drift",
    "quantization": "plain rounding instead of the scanner-style quantization",
}


class FarmError(ValueError):
    pass


def _np():
    import numpy
    return numpy


def _sim():
    from kit import scrollsim2
    return scrollsim2


def _canon(x):
    return json.loads(json.dumps(x, sort_keys=True))


def _sha(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()


# Spec fields added after the first public release, with their defaults. Left out of the spec hash while they hold
# their default, and filled into a manifest that lacks them, so a dataset planned by earlier code still resumes,
# indexes and loads.
LATER_FIELDS = {"split": {}, "quant": {}, "off": []}


def spec_sha(s):
    """SHA-256 of spec S, leaving out LATER_FIELDS that hold their default."""
    return _sha({k: v for k, v in s.items() if not (k in LATER_FIELDS and v == LATER_FIELDS[k])})


# ------------------------------------------------------------------------------------------------------------ spec
MERGE_FIELDS = ("set", "vary", "patch", "scroll", "hardcases")     # extends merges these key by key


def resolve_extends(spec, root=Path("."), seen=()):
    """SPEC with its `extends` chain applied: the base (a path relative to ROOT, itself possibly extending another)
    first, then SPEC's own fields; set, vary, patch, scroll and hardcases merge key by key, every other field replaces.
    Cycles are refused."""
    if "extends" not in spec:
        return _canon(spec)
    base_path = (Path(root) / spec["extends"]).resolve()
    if base_path in seen:
        raise FarmError(f"extends cycle through {base_path}")
    try:
        base = json.loads(base_path.read_text())
    except (OSError, ValueError) as e:
        raise FarmError(f"extends {spec['extends']}: {e}")
    if "specs" in base or "grid" in base:
        raise FarmError(f"extends {spec['extends']}: a base is one spec, without specs or grid")
    res = resolve_extends(base, base_path.parent, tuple(seen) + (base_path,))
    for k, v in _canon(spec).items():
        if k == "extends":
            continue
        if k in MERGE_FIELDS and isinstance(v, dict) and isinstance(res.get(k), dict):
            res[k] = dict(res[k], **v)
        else:
            res[k] = v
    return res


def load_spec(spec, root=None):
    """SPEC (a dict, or a path to a JSON file) with its `extends` chain resolved (paths relative to the spec's file,
    or ROOT, or the working folder), the defaults filled in and every field checked."""
    if not isinstance(spec, dict):
        try:
            root = Path(spec).parent if root is None else root
            spec = json.loads(Path(spec).read_text())
        except (OSError, ValueError) as e:
            raise FarmError(f"spec {spec}: {e}")
    if "grid" in spec:
        raise FarmError("a grid makes one group per combination: plan it with `simfarm plan SPEC OUT` (groups)")
    if "specs" in spec:
        raise FarmError("a specs file lists several specs: plan it with `simfarm plan SPECS OUT` (groups)")
    spec = resolve_extends(spec, root if root is not None else Path("."))
    unknown = sorted(set(spec) - set(SPEC_DEFAULTS))
    if unknown:
        raise FarmError(f"unknown spec field(s) {unknown}; known: {sorted(SPEC_DEFAULTS)}")
    s = _canon(SPEC_DEFAULTS)
    for k, v in _canon(spec).items():
        if isinstance(s.get(k), dict) and k not in ("set", "vary", "split", "quant"):
            bad = sorted(set(v) - set(s[k]))
            if bad:
                raise FarmError(f"unknown {k} field(s) {bad}; known: {sorted(s[k])}")
            s[k].update(v)
        else:
            s[k] = v
    if s["kind"] not in KINDS:
        raise FarmError(f"kind is one of {', '.join(KINDS)}")
    if s["format"] not in FORMATS:
        raise FarmError(f"format is one of {', '.join(FORMATS)}")
    if not isinstance(s["items"], int) or s["items"] < 1:
        raise FarmError("items is a whole number of 1 or more")
    if not isinstance(s["seed"], int) or s["seed"] < 0:
        raise FarmError("seed is a whole number of 0 or more")
    for k, d in s["vary"].items():
        _check_dist(k, d)
    pt = s["patch"]
    size = pt["size"]
    pt["size"] = [int(size)] * 3 if isinstance(size, (int, float)) else [int(v) for v in size]
    if len(pt["size"]) != 3 or min(pt["size"]) < 8:
        raise FarmError("patch size is one size or three sizes (z, y, x) of 8 voxels or more")
    if int(pt["per_item"]) < 1 or int(pt["max_tries"]) < 1 or int(pt["group"]) < 1:
        raise FarmError("patch per_item, max_tries and group are 1 or more")
    if not 0 <= float(pt["min_sheet"]) < 1:
        raise FarmError("patch min_sheet lies in 0 to 1")
    _check_split(s["split"])
    _check_quant(s["quant"], s["format"])
    if not isinstance(s["pack"], int) or s["pack"] < 1:
        raise FarmError("pack is a whole number of 1 or more")
    if s["plan"] not in PLANS:
        raise FarmError(f"plan is one of {', '.join(PLANS)}")
    if s["kind"] == "scrolls" and s["pack"] != 1:
        raise FarmError("the scrolls kind writes one folder per item; pack must be 1")
    if s["kind"] == "scrolls" and s["format"] != "zarr":
        raise FarmError("the scrolls kind writes OME-Zarr only")
    if not isinstance(s["off"], list) or any(st not in STAGES for st in s["off"]):
        raise FarmError(f"off lists stages from: {', '.join(STAGES)}")
    if s["off"] and s["kind"] == "hardcases":
        raise FarmError("off switches scrollsim2 stages; the hardcases kind draws its own layouts")
    if s["kind"] == "hardcases" and s["vary"]:
        raise FarmError("vary applies to scrollsim2 parameters; the hardcases kind draws its own layouts")
    lib = "library" in s["set"] or "library" in s["vary"]
    if lib and "nc" not in str(s["license"]).lower():
        raise FarmError("a texture library is cut from real CT; open-data scans are CC BY-NC 4.0, so set license "
                        "to cc-by-nc-4.0")
    if s["kind"] != "hardcases":
        draw(s, 0)                   # refuse a bad parameter now, not in a batch job hours later
    return s


# Storage quantization (spec `quant`). Float arrays: {"int16": STEP} or {"int32": STEP} store round(x / STEP), with
# the type's smallest value standing for NaN (worst-case error STEP / 2, plus float32 rounding of the value read
# back, for values within the type's range; values beyond it are clipped and counted; +inf and -inf are stored as NaN and
# counted), or "float16" (relative error at most 2^-11, half a unit in the last place, for magnitudes from 6.1e-5 to
# 65504; smaller nonzero values lose more and are counted, larger ones become inf and are counted).
# Integer arrays: "smallest" (the smallest unsigned type that holds the array's maximum) or "bitpack" (0/1 arrays,
# 8 voxels a byte along the last axis). "zarr": {"shard": true, "codec": "zstd", "level": 3, "bitshuffle": true}
# writes zarr v3 with one shard per array and that codec; without zarr v3 the shard is written as before.
QUANT_FLOAT = ("int16", "int32", "float16")
QUANT_INT = ("smallest", "bitpack")
QUANT_NAN = {"int16": -32768, "int32": -2147483648}


def _check_quant(q, fmt):
    if not isinstance(q, dict):
        raise FarmError("quant is {array: setting, ..., \"zarr\": {...}}")
    for k, v in q.items():
        if k == "zarr":
            if not isinstance(v, dict) or set(v) - {"shard", "codec", "level", "bitshuffle"}:
                raise FarmError("quant zarr takes shard, codec, level and bitshuffle")
            if fmt != "zarr":
                raise FarmError("quant zarr needs format zarr")
            if v.get("codec", "zstd") not in ("zstd", "lz4", "zlib"):
                raise FarmError("quant zarr codec is zstd, lz4 or zlib")
            continue
        if isinstance(v, dict):
            if len(v) != 1 or next(iter(v)) not in ("int16", "int32") or not float(next(iter(v.values()))) > 0:
                raise FarmError(f"quant {k}: {{\"int16\": STEP}} or {{\"int32\": STEP}} with STEP above 0")
        elif v not in ("float16", "float32") + QUANT_INT:
            raise FarmError(f"quant {k}: one of {{int16: STEP}}, {{int32: STEP}}, float16, float32, smallest, bitpack")


def quantize(arrays, q):
    """(stored arrays, info) for the spec's quant Q: info[name] says how to read each changed array back."""
    np = _np()
    out, info = {}, {}
    for k, a in arrays.items():
        how = q.get(k)
        if how is None or how == "float32":
            out[k] = a
            continue
        if isinstance(how, dict):
            (t, step), = how.items()
            if a.dtype.kind != "f":
                raise FarmError(f"quant {k}: {t} with a step is for float arrays; {k} is {a.dtype}")
            lim = np.iinfo(t)
            v = a.astype(np.float64) / float(step)
            nan = ~np.isfinite(v)
            infs = int(np.isinf(a).sum())                  # stored as NaN, like NaN itself
            clip = int(((np.abs(np.where(nan, 0, v)) > lim.max - 1)).sum())
            qv = np.clip(np.rint(np.where(nan, 0, v)), lim.min + 1, lim.max).astype(t)
            qv[nan] = QUANT_NAN[t]
            out[k] = qv
            info[k] = {"int": t, "step": float(step), "nan": QUANT_NAN[t], "clipped": clip, "inf_as_nan": infs,
                       "max_error": float(step) / 2}
        elif how == "float16":
            if a.dtype.kind != "f":
                raise FarmError(f"quant {k}: float16 is for float arrays; {k} is {a.dtype}")
            fin = np.abs(a[np.isfinite(a)].astype(np.float64))
            f16 = np.finfo(np.float16)
            out[k] = a.astype(np.float16)
            info[k] = {"float16": True, "max_rel_error": 2.0 ** -11, "normal_range": [float(f16.tiny), float(f16.max)],
                       "overflow": int((fin > float(f16.max)).sum()),
                       "below_normal": int(((fin > 0) & (fin < float(f16.tiny))).sum())}
        elif how == "smallest":
            if a.dtype.kind not in "uib":
                raise FarmError(f"quant {k}: smallest is for integer arrays; {k} is {a.dtype}")
            if a.size and int(a.min()) < 0:
                raise FarmError(f"quant {k}: smallest stores unsigned values; {k} has negative ones")
            m = int(a.max()) if a.size else 0
            t = np.uint8 if m < 2 ** 8 else np.uint16 if m < 2 ** 16 else np.uint32
            out[k] = a.astype(t)
            info[k] = {"from": str(a.dtype)}
        else:                                                  # bitpack
            if a.size and (int(a.min()) < 0 or int(a.max()) > 1):
                raise FarmError(f"quant {k}: bitpack is for 0/1 arrays")
            out[k] = np.packbits(a.astype(np.uint8), axis=-1)
            info[k] = {"bitpack": int(a.shape[-1]), "from": str(a.dtype)}
    return out, info


def dequantize(name, a, info):
    """Array A (one row or more, as stored) read back to the rendered dtype by its INFO entry; unchanged without one."""
    np = _np()
    i = (info or {}).get(name)
    if not i:
        return a
    a = np.asarray(a)
    if "int" in i:
        v = (a.astype(np.float64) * float(i["step"])).astype(np.float32)
        v[a == i["nan"]] = np.nan
        return v
    if i.get("float16"):
        return a.astype(np.float32)
    if "bitpack" in i:
        return np.unpackbits(a, axis=-1, count=int(i["bitpack"])).astype(i["from"])
    return a.astype(i["from"])


def zarr_v3():
    try:
        import zarr
        return int(str(zarr.__version__).split(".")[0]) >= 3
    except ImportError:
        return False


SPLIT_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")


def _check_split(sp):
    if not isinstance(sp, dict):
        raise FarmError("split is {name: share, ...}, such as {\"train\": 0.8, \"val\": 0.1, \"test\": 0.1}")
    if not sp:
        return
    for k, v in sp.items():
        if not SPLIT_NAME.match(str(k)):
            raise FarmError(f"split name {k!r}: a letter, then letters, digits, _ or -")
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0:
            raise FarmError(f"split {k}: a share of 0 or more")
    if abs(sum(float(v) for v in sp.values()) - 1.0) > 1e-9:
        raise FarmError("split shares add up to 1")


def split_of(spec, i):
    """The split of item I (a whole scroll, so its patches never straddle splits), or None without a split: a uniform
    draw from a hash of the spec's seed and I, cut at the shares' running sum in name order. It is independent of
    the item's parameters and patches, so adding a split changes no data; shares hold on average, not exactly."""
    sp = spec.get("split") or {}
    if not sp:
        return None
    h = hashlib.sha256(f"simfarm-split/{spec['seed']}/{int(i)}".encode()).digest()
    u = int.from_bytes(h[:8], "little") / 2.0 ** 64
    acc = 0.0
    names = sorted(sp)
    for k in names:
        acc += float(sp[k])
        if u < acc:
            return k
    return names[-1]


def _check_dist(k, d):
    if not isinstance(d, dict) or len(d) != 1 or next(iter(d)) not in DISTS:
        raise FarmError(f"vary {k}: one of {{{', '.join(DISTS)}: ...}}")
    (t, a), = d.items()
    if t == "choice":
        if not isinstance(a, list) or not a:
            raise FarmError(f"vary {k}: choice takes a list of values")
        return
    if not isinstance(a, list) or len(a) not in (2, 4) or not all(isinstance(x, (int, float)) for x in a):
        raise FarmError(f"vary {k}: {t} takes [low, high] (normal: [mean, sd] or [mean, sd, low, high])")
    if t != "normal" and (len(a) != 2 or a[0] > a[1]):
        raise FarmError(f"vary {k}: {t} takes [low, high] with low <= high")
    if t == "loguniform" and a[0] <= 0:
        raise FarmError(f"vary {k}: loguniform needs low above 0")
    if t == "normal" and a[1] < 0:
        raise FarmError(f"vary {k}: normal needs sd 0 or more")


def _sample(rng, d):
    np = _np()
    (t, a), = d.items()
    if t == "uniform":
        return round(float(rng.uniform(a[0], a[1])), 6)
    if t == "loguniform":
        return round(float(math.exp(rng.uniform(math.log(a[0]), math.log(a[1])))), 6)
    if t == "int":
        return int(rng.integers(int(a[0]), int(a[1]) + 1))
    if t == "normal":
        v = float(rng.normal(a[0], a[1]))
        if len(a) == 4:
            v = float(np.clip(v, a[2], a[3]))
        return round(v, 6)
    return _canon(a[int(rng.integers(len(a)))])


def item_seed(spec_seed, i):
    """The scroll seed of item I: a hash of the spec's seed and the index, so items never share a scroll."""
    h = hashlib.sha256(f"simfarm/{spec_seed}/{i}".encode()).digest()
    return int.from_bytes(h[:4], "little") & 0x7FFFFFFF


def draw(spec, i):
    """Item I's scrollsim2 parameters (the OVER of scrollsim2.params): SET, then VARY drawn from the item's own
    random stream (keys in sorted order), and the seed from item_seed unless SET or VARY fixes it."""
    np = _np()
    over = _canon(spec["set"])
    rng = np.random.default_rng([int(spec["seed"]), int(i), 11])
    for k in sorted(spec["vary"]):
        over[k] = _sample(rng, spec["vary"][k])
    over.setdefault("seed", item_seed(spec["seed"], i))
    for st in spec.get("off") or ():                # ablation: after every draw, so the draws stay matched
        over.update(_canon(STAGES[st]))
    if spec["kind"] != "hardcases":
        try:
            _sim().params(over, spec["preset"] or None)
        except Exception as e:  # scrollsim2.SimError, or a type error from a bad value
            raise FarmError(f"item {i}: {e}")
    return over


def item_id(i):
    return f"i{i:06d}"


# ------------------------------------------------------------------------------------------------------------ plan
def plan(spec, out):
    """Write OUT/manifest.json. A second plan of the same spec is a no-op; another spec into the same OUT is refused."""
    s = load_spec(spec)
    out = Path(out)
    man = {"tool": "kit.simfarm", "schema": SCHEMA, "spec": s, "spec_sha256": spec_sha(s),
           "scrollsim2_code_sha256": _sim().code_sha256(), "simfarm_code_sha256": code_sha256()}
    if s["plan"] == "streamed":                 # items derive from the spec on the fly: a few KB at any size
        man["items"] = None
        if s["kind"] != "hardcases":
            n = s["items"]
            for i in sorted(set(range(min(n, PLAN_CHECK // 2))) | {n - 1} |
                            {int(k * n / (PLAN_CHECK // 2)) for k in range(PLAN_CHECK // 2)}):
                draw(s, i)                      # refuse a bad parameter now; draw checks every item when rendered
    else:
        man["items"] = [{"id": item_id(i), "index": i, "over": draw(s, i) if s["kind"] != "hardcases" else {}}
                        for i in range(s["items"])]
    path = out / "manifest.json"
    if path.exists():
        old = json.loads(path.read_text())
        if old.get("spec_sha256") != man["spec_sha256"]:
            raise FarmError(f"{out} holds another spec; plan into a new folder")
        if old.get("scrollsim2_code_sha256") != man["scrollsim2_code_sha256"]:
            raise FarmError(f"{out} was planned with other scrollsim2 code; its items would not match")
        return {"out": str(out), "items": s["items"], "kind": s["kind"], "planned": "already"}
    out.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(man, indent=1) + "\n")
    os.replace(tmp, path)
    return {"out": str(out), "items": s["items"], "kind": s["kind"], "planned": "new", "plan": s["plan"],
            "units": n_units(man), "spec_sha256": man["spec_sha256"]}


def load_manifest(out):
    try:
        man = json.loads((Path(out) / "manifest.json").read_text())
    except (OSError, ValueError) as e:
        raise FarmError(f"{out}: no manifest ({e}); run plan first")
    if man.get("schema") != SCHEMA:
        raise FarmError(f"{out}: manifest schema {man.get('schema')}, this code reads {SCHEMA}")
    for k, v in LATER_FIELDS.items():                   # a manifest planned before the field existed
        man["spec"].setdefault(k, json.loads(json.dumps(v)))
    return man


def code_sha256():
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


# ------------------------------------------------------------------------------------------------------------ groups
# A grouped dataset holds several specs at once, each a named group with its own manifest, seed stream and shards in
# OUT/groups/NAME/; OUT/groups.json lists the groups. Adding a spec appends a group and never changes another
# group's items; a changed spec under an existing name is refused, as plan refuses one in a single dataset.
GROUP_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.=,+-]{0,119}$")


def is_grouped(out):
    return (Path(out) / "groups.json").is_file()


def load_groups(out):
    try:
        g = json.loads((Path(out) / "groups.json").read_text())
    except (OSError, ValueError) as e:
        raise FarmError(f"{out}: no groups.json ({e})")
    if g.get("schema") != SCHEMA:
        raise FarmError(f"{out}: groups.json schema {g.get('schema')}, this code reads {SCHEMA}")
    return g


def group_dir(out, name):
    return Path(out) / "groups" / name


def group_names(out):
    return [g["name"] for g in load_groups(out)["groups"]]


def _read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError) as e:
        raise FarmError(f"spec {path}: {e}")


def expand_specs(specs):
    """[(group name, spec dict)] from SPECS (paths or dicts). A file's group is named after its stem, a dict after its
    `name`; a file or dict holding a `specs` list expands to its entries (paths relative to the file, or dicts named
    by their `name` or STEM-K). Names are checked and must be unique."""
    res = []
    for sp in specs:
        if isinstance(sp, dict):
            d, stem, root = sp, None, Path(".")
        else:
            d, stem, root = _read_json(sp), Path(sp).stem, Path(sp).parent
        if "specs" in d:
            if set(d) - {"specs", "name"} or not isinstance(d["specs"], list) or not d["specs"]:
                raise FarmError("a specs file holds `specs`, a non-empty list (and optionally `name`), nothing else")
            for k, e in enumerate(d["specs"]):
                if isinstance(e, dict):
                    res += _grid(e.get("name") or f"{stem or d.get('name') or 'group'}-{k}", e, root)
                else:
                    res += expand_specs([root / e])
        else:
            res += _grid(stem or d.get("name") or SPEC_DEFAULTS["name"], d, root)
    seen = set()
    for name, _ in res:
        if not GROUP_NAME.match(name):
            raise FarmError(f"group name {name!r}: letters, digits and _ . = , + - only, starting with a letter or digit")
        if name in seen:
            raise FarmError(f"two specs share the group name {name!r}; give them different file names or `name`s")
        seen.add(name)
    return res


def _fmt_value(v):
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, (list, tuple)):
        return "x".join(_fmt_value(x) for x in v)
    return re.sub(r"[^A-Za-z0-9_.+-]", "_", str(v)) or "none"


def _grid(name, d, root):
    """[(name, resolved spec)] for spec D: itself, or with a `grid` ({key: [values]} over scrollsim2 parameters, or
    `preset`) one spec per combination, named NAME-key=value,key=value. Every combination keeps D's seed, so the
    groups share their scrolls' seeds and differ only in the gridded values."""
    d = resolve_extends(d, root)
    if "grid" not in d:
        return [(name, d)]
    grid = d.pop("grid")
    if not isinstance(grid, dict) or not grid or not all(isinstance(v, list) and v for v in grid.values()):
        raise FarmError("grid is {key: [value, ...], ...} with at least one key and one value each")
    keys = sorted(grid)
    combos = [[]]
    for k in keys:
        combos = [c + [(k, v)] for c in combos for v in grid[k]]
    out = []
    for c in combos:
        e = _canon(d)
        e.setdefault("set", {})
        for k, v in c:
            if k == "preset":
                e["preset"] = v
            else:
                e["set"][k] = v
                e.get("vary", {}).pop(k, None)
        out.append((name + "-" + ",".join(f"{k}={_fmt_value(v)}" for k, v in c), e))
    return out


def plan_groups(specs, out):
    """Plan SPECS as named groups of one dataset in OUT (see expand_specs). Replanning the same set is a no-op, a new
    name appends its group, a changed spec under a known name is refused."""
    out = Path(out)
    groups = expand_specs(specs)
    if (out / "manifest.json").exists():
        raise FarmError(f"{out} holds a single-spec dataset; plan the groups into a new folder")
    old = load_groups(out)["groups"] if is_grouped(out) else []
    known = {g["name"]: g for g in old}
    checked = []
    for name, sp in groups:
        s = load_spec(sp)
        sha = spec_sha(s)
        if name in known and known[name]["spec_sha256"] != sha:
            raise FarmError(f"group {name!r} in {out} holds another spec; give the new spec another name")
        checked.append((name, s, sha))
    res = []
    for name, s, sha in checked:
        r = plan(s, group_dir(out, name))
        res.append({"group": name, "items": s["items"], "kind": s["kind"], "planned": r["planned"]})
        if name not in known:
            known[name] = {"name": name, "spec_sha256": sha, "kind": s["kind"], "items": s["items"]}
            old.append(known[name])
    out.mkdir(parents=True, exist_ok=True)
    doc = {"tool": "kit.simfarm groups", "schema": SCHEMA, "groups": old}
    tmp = out / "groups.json.tmp"
    tmp.write_text(json.dumps(doc, indent=1) + "\n")
    os.replace(tmp, out / "groups.json")
    return {"out": str(out), "groups": res, "planned": "new" if any(r["planned"] == "new" for r in res) else "already"}


def merge(srcs, out, link=False):
    """Join finished datasets SRCS into a new grouped dataset OUT. Each source's groups keep their names (a dataset
    without groups becomes one group named after its folder); every group must be finished and made with the same
    scrollsim2 code, and a group name may appear once. LINK hard-links the shard files instead of copying them (same
    file system only)."""
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise FarmError(f"{out} exists and is not empty; merge into a new folder")
    parts = []
    for src in srcs:
        src = Path(src)
        if is_grouped(src):
            parts += [(g, group_dir(src, g)) for g in group_names(src)]
        elif (src / "manifest.json").is_file():
            parts.append((src.resolve().name, src))
        else:
            raise FarmError(f"{src}: no manifest.json or groups.json; not a simfarm dataset")
    names = [n for n, _ in parts]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise FarmError(f"group names {dup} appear in more than one source; rename a source folder or group first")
    bad = [n for n in names if not GROUP_NAME.match(n)]
    if bad:
        raise FarmError(f"group names {bad}: letters, digits and _ . = , + - only")
    mans = {n: load_manifest(d) for n, d in parts}
    codes = {m["scrollsim2_code_sha256"] for m in mans.values()}
    if len(codes) != 1:
        raise FarmError("the sources were made with different scrollsim2 code; their items would not match a rebuild")
    left = {n: status(d)["left"] for n, d in parts}
    todo = sorted(n for n, k in left.items() if k)
    if todo:
        raise FarmError(f"groups {todo} are not finished; run them first")
    groups = []
    for n, d in parts:
        dst = group_dir(out, n)
        shutil.copytree(d, dst, copy_function=os.link if link else shutil.copy2,
                        ignore=shutil.ignore_patterns("dataset.jsonl", "README.md", "stats.png", "*.tmp"))
        m = mans[n]
        groups.append({"name": n, "spec_sha256": m["spec_sha256"], "kind": m["spec"]["kind"],
                       "items": m["spec"]["items"], "from": Path(d).name})      # the folder name only, never a path
    doc = {"tool": "kit.simfarm groups", "schema": SCHEMA, "groups": groups,
           "merged_from": [Path(x).name for x in srcs]}
    (out / "groups.json").write_text(json.dumps(doc, indent=1) + "\n")
    return {"tool": "kit.simfarm merge", "out": str(out), "groups": names, "linked": bool(link),
            "scrollsim2_code_sha256": next(iter(codes))}


def plan_any(specs, out):
    """One spec into a folder without groups: plan (as before). Several specs, a `specs` list, or a folder that already
    has groups: plan_groups."""
    specs = list(specs)
    single = len(specs) == 1 and not is_grouped(out)
    if single:
        d = specs[0] if isinstance(specs[0], dict) else _read_json(specs[0])
        single = "specs" not in d and "grid" not in d
    return plan(specs[0], out) if single else plan_groups(specs, out)


# ------------------------------------------------------------------------------------------------------------ items
def get_item(man, i):
    """Item I: from the listed manifest, or drawn from the spec (a streamed plan); the same dict either way."""
    s = man["spec"]
    if not 0 <= int(i) < s["items"]:
        raise FarmError(f"item {i} is outside 0 to {s['items'] - 1}")
    if man.get("items") is not None:
        return man["items"][int(i)]
    return {"id": item_id(i), "index": int(i), "over": draw(s, i) if s["kind"] != "hardcases" else {}}


def pack_size(man):
    return int(man["spec"].get("pack", 1))


def n_units(man):
    """Shard files of the dataset: one per item, or one per PACK items."""
    return -(-int(man["spec"]["items"]) // pack_size(man))


def unit_id(man, u):
    return item_id(u) if pack_size(man) == 1 else f"p{int(u):06d}"


def unit_items(man, u):
    K = pack_size(man)
    return [get_item(man, i) for i in range(int(u) * K, min(int(man["spec"]["items"]), (int(u) + 1) * K))]


def shard_units(man, i, n):
    """The units (items, or packs of items) of shard I of N: every Nth unit from I."""
    return range(int(i), n_units(man), int(n))


def is_unit_done(out, man, u):
    if pack_size(man) == 1:
        return is_done(out, man, get_item(man, u))
    uid = unit_id(man, u)
    return _rec_path(out, uid).is_file() and _data_path(out, uid, man["spec"]["format"]).exists()


# ------------------------------------------------------------------------------------------------------------ shards
def parse_shard(text, environ=None):
    """'I/N' (0-based I), or 'auto': the batch system's array index (SLURM_ARRAY_TASK_ID and _COUNT, KIT_SHARD and
    KIT_SHARDS, or an indexed Kubernetes Job's JOB_COMPLETION_INDEX with KIT_SHARDS); 1 shard when none is set."""
    env = os.environ if environ is None else environ
    if text in (None, "", "auto"):
        for ki, kn in SHARD_ENVS:
            if env.get(ki) not in (None, "") and env.get(kn) not in (None, ""):
                return int(env[ki]), int(env[kn])
        return 0, 1
    try:
        i, n = (int(x) for x in str(text).split("/"))
    except ValueError:
        raise FarmError("--shard is I/N (0-based I) or auto")
    if not 0 <= i < n:
        raise FarmError("--shard I/N needs 0 <= I < N")
    return i, n


def shard_items(man, i, n):
    """The items of shard I of N: every Nth item from I, so shards stay balanced whatever N is."""
    if man.get("items") is not None:
        return [it for it in man["items"] if it["index"] % n == i]
    return [get_item(man, k) for k in range(int(i), int(man["spec"]["items"]), int(n))]


def _rec_path(out, iid):
    return Path(out) / "shards" / f"{iid}.json"


def _data_path(out, iid, fmt):
    return Path(out) / "shards" / (f"{iid}.zarr" if fmt == "zarr" else f"{iid}.npz")


def is_done(out, man, it):
    s = man["spec"]
    if s["kind"] == "scrolls":
        try:
            return bool(json.loads((Path(out) / "scrolls" / it["id"] / "truth.json").read_text()).get("complete"))
        except (OSError, ValueError):
            return False
    return _rec_path(out, it["id"]).is_file() and _data_path(out, it["id"], s["format"]).exists()


# ------------------------------------------------------------------------------------------------------------ patches
def _box_origins(rng, shape, size):
    return [int(rng.integers(0, max(1, shape[a] - size[a] + 1))) for a in range(3)]


PROBES = 64        # cheap draws per render: a box no sheet reaches, or whose coarse labels show too little sheet


def _coarse_share(sc, b, step):
    """The labeled share of box B from its exact labels on a grid of every STEP voxels: a probe that costs about
    1/STEP^3 of a render, so a box with too little sheet is redrawn before anything is rendered."""
    np = _np()
    axes = [np.arange(b[2 * a] + step // 2, b[2 * a + 1], step, dtype=np.float64) for a in range(3)]
    zz, yy, xx = np.meshgrid(*axes, indexing="ij")
    pts = np.stack([xx.ravel(), yy.ravel(), zz.ravel()], 1)
    return float((sc.truth_points(pts, kinds=())["labels"] > 0).mean())


def _box(rng, sc, shape, span, h, min_sheet, step):
    """A box of SPAN voxels: the first of PROBES draws that sheet can reach and whose coarse share reaches
    MIN_SHEET, else the draw with the largest coarse share. Returns the box and the probes it took."""
    best = None
    for k in range(PROBES):
        z, y, x = _box_origins(rng, shape, span)
        b = (z, z + span[0], y, y + span[1], x, x + span[2])
        if sc.block_is_air(b[0] - h, b[1] + h, b[2] - h, b[3] + h, b[4] - h, b[5] + h):
            continue
        sh = _coarse_share(sc, b, step) if min_sheet > 0 else 1.0
        if best is None or sh > best[1]:
            best = (b, sh)
        if sh >= min_sheet:
            return b, k + 1
    if best is None:
        raise FarmError(f"no box of {list(span)} voxels reaches the sheet in {PROBES} draws; shrink the patch or "
                        "raise the scroll's shape")
    return best[0], PROBES


def render_patches(spec, it, progress=None):
    """Item IT's patches: arrays stacked along a first axis, and one record per patch. Each render's origin comes
    from the item's own random stream; a box no sheet can reach, or whose labels on a coarse grid hold less than
    min_sheet, is drawn again before rendering, and a rendered box below min_sheet is drawn again up to max_tries
    renders. With group G, each render is a box of G patches per axis cut into G^3 adjacent patches, so the margin
    every render needs for its filters (scrollsim2's halo) is shared; a patch is still the same crop of a full
    make, bit for bit."""
    np = _np()
    sim = _sim()
    pt = spec["patch"]
    size = pt["size"]
    G = int(pt["group"])
    span = [G * v for v in size]
    t0 = time.time()
    over = it["over"]
    p = sim.params(over, spec["preset"] or None)
    if any(p["shape"][a] < span[a] for a in range(3)):
        raise FarmError(f"{it['id']}: patch size {size} times group {G} exceeds the scroll shape {p['shape']}")
    from kit.scrollfast import FastScroll2          # scrollsim2's renderer, same output bit for bit, faster
    sc = FastScroll2(dict(p))
    sc.prepare()
    sc.textures()
    twin = bool(pt["noink_twin"])     # the twin's CT comes from the scroll's own geometry pass (scan_block twin)
    if twin and not sc.ink_on:
        raise FarmError("noink_twin needs the ink writer on (ink_um or ink_depth_um above 0)")
    kinds = sim.truth_kinds(pt["truth"])
    t_init = time.time() - t0
    rng = np.random.default_rng([int(spec["seed"]), int(it["index"]), 23])
    h = sc.halo()
    shape = (sc.Z, sc.Y, sc.X)
    min_sheet = float(pt["min_sheet"])
    step = max(2, min(span) // 8)
    arrays = {k: [] for k in ["ct", "labels"]}       # then every truth array truth_block returns, ink, the twin
    recs = []
    renders = probes = 0
    want = int(pt["per_item"])
    while len(recs) < want:
        best = None
        for _ in range(int(pt["max_tries"])):
            b, k = _box(rng, sc, shape, span, h, min_sheet, step)
            probes += k
            t = time.time()
            twin_ct = None
            if twin:
                ct, labels, air, ink, twin_ct = sc.scan_block(*b, with_ink=True, twin=True)
            elif sc.ink_on:
                ct, labels, air, ink = sc.scan_block(*b, with_ink=True)
            else:
                ct, labels, air = sc.scan_block(*b)
                ink = None
            renders += 1
            share = float((labels > 0).mean())
            got = {"b": b, "ct": ct, "labels": labels, "ink": ink, "air": air, "share": share, "s": time.time() - t,
                   "twin_ct": twin_ct}
            if best is None or share > best["share"]:
                best = got
            if share >= min_sheet:
                break
        g = best
        b = g["b"]
        t = time.time()
        tr = sc.truth_block(*b, kinds=kinds, air=g["air"]) if kinds else {}
        twin_ct = g["twin_ct"]
        cut_s = (g["s"] + time.time() - t) / G ** 3
        for dz in range(G):
            for dy in range(G):
                for dx in range(G):
                    if len(recs) >= want:
                        break
                    sl = (slice(dz * size[0], (dz + 1) * size[0]), slice(dy * size[1], (dy + 1) * size[1]),
                          slice(dx * size[2], (dx + 1) * size[2]))
                    lab = g["labels"][sl]
                    arrays["ct"].append(g["ct"][sl])
                    arrays["labels"].append(lab)
                    for key, val in tr.items():             # contact, u, v, w and any later truth kind
                        if key != "labels":
                            arrays.setdefault(key, []).append(val[sl])
                    if g["ink"] is not None:
                        arrays.setdefault("ink", []).append(g["ink"][sl])
                    if twin_ct is not None:
                        arrays.setdefault("ct_noink", []).append(twin_ct[sl])
                    share = float((lab > 0).mean())
                    rec = {"row": len(recs), "origin": [b[0] + dz * size[0], b[2] + dy * size[1], b[4] + dx * size[2]],
                           "size": list(size), "sheet_share": round(share, 4),
                           "windings": int(len(np.unique(lab[lab > 0]))), "seconds": round(cut_s, 3)}
                    if "contact" in tr:
                        c = tr["contact"][sl]
                        rec["pressed_share"] = round(float((c == 2).sum() / max(1, (c > 0).sum())), 4)
                    if share < min_sheet:
                        rec["below_min_sheet"] = True
                    recs.append(rec)
        if progress:
            progress(f"PROGRESS {it['id']} {len(recs)}/{want} patches")
    stacked = {key: np.stack(v) for key, v in arrays.items() if v}
    info = {"seconds_init": round(t_init, 2), "seconds": round(time.time() - t0, 2), "renders": renders,
            "probes": probes, "halo": int(h), "turns": round(sc.theta_end / (2 * math.pi), 2), "shape": list(shape),
            "voxel_um": float(p["voxel_um"]), "seam_fix": int(p["seam_fix"]), "ink_on": bool(sc.ink_on)}
    return stacked, recs, info


ARRAY_NOTES = {
    "ct": "uint8 CT, as scrollsim2 make's ct.zarr level 0",
    "labels": "uint16 winding number plus 1 (0 air), as truth/labels.zarr level 0",
    "contact": "uint8: 0 air, 1 sheet apart from its neighbor, 2 sheet in a pressed contact zone",
    "u": "float32 arc length along the sheet from its inner end, voxels (NaN off the sheet)",
    "v": "float32 height in the rolled frame, voxels (NaN off the sheet)",
    "w": "float32 signed offset from the winding's center surface, recto side positive, voxels (NaN off the sheet)",
    "ink": "uint8 3D ink truth, 1 inside the ink",
    "turn": "float32 the sheet's turn position, theta / 2 pi from its inner end (NaN off the sheet)",
    "wind": "float32 continuous turn coordinate everywhere between windings (NaN inside the first and beyond the last)",
    "kolle": "uint8: 0 air, 1 sheet, 2 sheet inside a glued join (kollesis), 3 its glue band",
    "ct_noink": "uint8 CT of the noink twin: same scroll and noise, no ink painted",
    "image": "uint8 2D hard-case tile (kit.hardcases)",
}


def _store(out, uid, s, arrays, rec):
    """Quantize ARRAYS by the spec's `quant` (the record keeps how to read them back), then write the shard."""
    q = s.get("quant") or {}
    if q:
        arrays, info = quantize(arrays, {k: v for k, v in q.items() if k != "zarr"})
        rec["quant"] = info
        rec["arrays"] = {k: [str(v.dtype), list(v.shape)] for k, v in arrays.items()}
    zopt = q.get("zarr") if s["format"] == "zarr" else None
    if zopt and not zarr_v3():
        rec["zarr_note"] = "zarr v3 is not installed: written as zarr v2 without sharding"
        zopt = None
    _write_shard(out, uid, s["format"], arrays, rec, zopt)


def _write_shard(out, iid, fmt, arrays, rec, zopt=None):
    """Write the shard's data in a local temp folder, copy it into OUT/shards with plain writes, check every file's
    size, then write the record last: a shard counts as done only once its record is on disk. ZOPT (the spec's quant
    zarr) writes zarr v3 with one shard per array and its codec."""
    np = _np()
    shards = Path(out) / "shards"
    shards.mkdir(parents=True, exist_ok=True)
    final = _data_path(out, iid, fmt)
    tmpd = Path(tempfile.mkdtemp(prefix=f"simfarm-{iid}-", dir=os.environ.get("KIT_SIMFARM_TMP") or None))
    try:
        if fmt == "npz":
            src = tmpd / final.name
            np.savez_compressed(src, **arrays)
        else:
            import zarr
            src = tmpd / final.name
            g = zarr.open_group(str(src), mode="w", zarr_format=3 if zopt else 2)
            for k, a in arrays.items():
                ch = (1,) + a.shape[1:] if a.ndim >= 3 else a.shape
                kw = {}
                if zopt:
                    from zarr.codecs import BloscCodec
                    kw = {"compressors": [BloscCodec(cname=zopt.get("codec", "zstd"), clevel=int(zopt.get("level", 3)),
                                                     shuffle="bitshuffle" if zopt.get("bitshuffle", True) else "shuffle")]}
                    if zopt.get("shard", True):
                        kw["shards"] = a.shape
                z = g.create_array(k, shape=a.shape, chunks=ch, dtype=a.dtype,
                                   fill_value=float("nan") if a.dtype.kind == "f" else 0, **kw)
                z[...] = a
            g.attrs["simfarm"] = {"item": iid, "arrays": {k: ARRAY_NOTES.get(k, "") for k in arrays}}
        if final.exists():
            shutil.rmtree(final) if final.is_dir() else final.unlink()
        if src.is_dir():
            shutil.copytree(src, final)
        else:
            shutil.copyfile(src, final)
        for f in ([src] if src.is_file() else [q for q in src.rglob("*") if q.is_file()]):
            dst = final if src.is_file() else final / f.relative_to(src)
            if not dst.is_file() or dst.stat().st_size != f.stat().st_size:
                raise FarmError(f"{dst}: copy did not land")
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)
    rp = _rec_path(out, iid)
    tmp = rp.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(rec, indent=1) + "\n")
    os.replace(tmp, rp)


def do_item(out, man, it, workers=1, environ=None, progress=None):
    """Render one item into OUT and return its record."""
    s = man["spec"]
    t0 = time.time()
    if s["kind"] == "scrolls":
        sim = _sim()
        sc = s["scroll"]
        dst = Path(out) / "scrolls" / it["id"]
        resume = dst.exists() and any(dst.iterdir())
        doc = sim.make(dst, over=it["over"], preset=s["preset"] or None, workers=workers, block=int(sc["block"]),
                       levels=int(sc["levels"]), chunk=int(sc["chunk"]), surfaces=bool(sc["surfaces"]),
                       progress=progress, resume=resume, environ=environ, truth=sc["truth"])
        return {"id": it["id"], "complete": bool(doc.get("complete")), "seconds": round(time.time() - t0, 2),
                "turns": doc.get("turns")}
    arrays, rec = render_item(s, it, progress)
    rec["seconds"] = round(time.time() - t0, 2)
    _store(out, it["id"], s, arrays, rec)
    return rec


def render_item(s, it, progress=None):
    """A patches or hardcases item's arrays (rows along the first axis) and its record, not yet written."""
    t0 = time.time()
    if s["kind"] == "hardcases":
        from kit import hardcases
        hc = s["hardcases"]
        rec_kinds = {k: 1.0 for k in hc["kinds"]} or None
        n = int(hc["per_item"])
        sh = hardcases.tiles(n, int(s["seed"]), int(hc["size"]), rec_kinds, float(hc["side"]),
                             k0=int(it["index"]) * n)
        layout = sh.pop("layout")
        kinds, planes = sh.pop("kind"), sh.pop("plane")
        rows = [{"row": r, "kind": str(kinds[r]), "plane": str(planes[r]), "layout": json.loads(str(layout[r]))}
                for r in range(n)]
        rec = {"id": it["id"], "index": it["index"], "kind": "hardcases", "count": n, "rows": rows,
               "arrays": {k: [str(v.dtype), list(v.shape)] for k, v in sh.items()},
               "seconds": round(time.time() - t0, 2), "tile0": int(it["index"]) * n}
        return sh, rec
    arrays, rows, info = render_patches(s, it, progress)
    rec = {"id": it["id"], "index": it["index"], "kind": "patches", "count": len(rows), "over": it["over"],
           "rows": rows, "arrays": {k: [str(v.dtype), list(v.shape)] for k, v in arrays.items()}, **info}
    return arrays, rec


def do_unit(out, man, u, workers=1, environ=None, progress=None):
    """Render unit U: one item (pack 1, written as before), or a pack of items rendered one after another, each from
    its own seed and stream, their rows concatenated in item order into one shard file whose record lists every
    item. A packed row equals the same row of the unpacked item bit for bit."""
    np = _np()
    if pack_size(man) == 1:
        return do_item(out, man, get_item(man, u), workers=workers, environ=environ, progress=progress)
    s = man["spec"]
    t0 = time.time()
    parts, rows, per = [], [], []
    for it in unit_items(man, u):
        t = time.time()
        arrays, rec = render_item(s, it, progress)
        if parts and sorted(arrays) != sorted(parts[0]):
            raise FarmError(f"{it['id']}: arrays {sorted(arrays)} differ from the pack's {sorted(parts[0])}; items "
                            "that vary the ink writer or the twin cannot share a pack")
        parts.append(arrays)
        for r in rec.pop("rows"):
            rows.append(dict(r, row=len(rows), item=it["id"], item_index=int(it["index"]), item_row=r["row"]))
        rec.pop("arrays", None)
        rec["seconds"] = round(time.time() - t, 2)
        per.append(rec)
    arrays = {k: np.concatenate([a[k] for a in parts]) for k in parts[0]}
    uid = unit_id(man, u)
    rec = {"id": uid, "pack": int(u), "kind": s["kind"], "items": [r["id"] for r in per], "count": len(rows),
           "rows": rows, "arrays": {k: [str(v.dtype), list(v.shape)] for k, v in arrays.items()}, "per_item": per,
           "seconds": round(time.time() - t0, 2)}
    _store(out, uid, s, arrays, rec)
    return rec


def _work(out, u):
    """One unit in a worker process (spawned, so no thread or open file of the parent is inherited)."""
    return do_unit(out, load_manifest(out), u)


def run(out, shard="auto", workers=1, max_items=None, environ=None, progress=print):
    """Render the items of SHARD not yet done. Patches and hardcases items run WORKERS at a time, one spawned process each;
    a scrolls item runs alone with WORKERS block workers. A job deadline (scrollsim2's KIT_JOB_DEADLINE, the epoch
    second the job's timeout ends, less KIT_JOB_SPARE_S) stops new items once the slowest item so far would not
    finish in time; MAX_ITEMS stops after that many. Returns a summary; 'complete' is false while items are left."""
    progress = progress or (lambda m: None)
    if is_grouped(out):
        return _run_groups(out, shard, workers, max_items, environ, progress)
    man = load_manifest(out)
    s = man["spec"]
    i, n = parse_shard(shard, environ)
    mine = shard_units(man, i, n)
    todo = [u for u in mine if not is_unit_done(out, man, u)]
    deadline, spare = _sim()._deadline(environ)
    t0 = time.time()
    done, failed, slow = [], [], 0.0
    stopped = None
    limit = len(todo) if max_items is None else min(len(todo), int(max_items))

    def room():
        return deadline is None or time.time() + 1.2 * slow + spare < deadline

    if s["kind"] == "scrolls" or int(workers) <= 1:
        for u in todo[:limit]:
            if not room():
                stopped = "deadline"
                break
            t = time.time()
            try:
                rec = do_unit(out, man, u, workers=workers if s["kind"] == "scrolls" else 1, environ=environ,
                              progress=progress)
            except Exception as e:
                failed.append({"id": unit_id(man, u), "error": f"{type(e).__name__}: {e}"})
                continue
            slow = max(slow, time.time() - t)
            if rec.get("complete", True):
                done.append(unit_id(man, u))
            else:                                  # a scrolls item stopped at the deadline: resume it next run
                stopped = "deadline"
                break
            progress(f"PROGRESS {len(done)}/{len(todo)} items")
    else:
        import concurrent.futures as cf
        import multiprocessing as mp
        _sim().single_thread_blas()          # each worker one BLAS thread; the spawned workers inherit it
        ctx = mp.get_context("spawn")
        queue = list(todo[:limit])
        live = {}
        with cf.ProcessPoolExecutor(max_workers=int(workers), mp_context=ctx) as ex:
            while queue or live:
                while queue and len(live) < int(workers):
                    if not room():
                        stopped = "deadline"
                        queue = []
                        break
                    u = queue.pop(0)
                    live[ex.submit(_work, str(out), int(u))] = (u, time.time())
                if not live:
                    break
                fin, _ = cf.wait(list(live), return_when=cf.FIRST_COMPLETED)
                for f in fin:
                    u, t = live.pop(f)
                    try:
                        f.result()
                        done.append(unit_id(man, u))
                        slow = max(slow, time.time() - t)
                    except Exception as e:
                        failed.append({"id": unit_id(man, u), "error": f"{type(e).__name__}: {e}"})
                    progress(f"PROGRESS {len(done)}/{len(todo)} items")
    if stopped is None and max_items is not None and limit < len(todo):
        stopped = "max_items"
    left = sum(1 for u in mine if not is_unit_done(out, man, u))
    return {"tool": "kit.simfarm run", "out": str(out), "shard": f"{i}/{n}", "items_in_shard": len(mine),
            "rendered": len(done), "failed": failed, "left": left, "stopped": stopped, "complete": left == 0,
            "seconds": round(time.time() - t0, 1), "workers": int(workers)}


def _run_groups(out, shard, workers, max_items, environ, progress):
    """run on every group of OUT in order, the same shard of each; MAX_ITEMS and the deadline count across groups."""
    t0 = time.time()
    per, left_max = [], max_items
    for name in group_names(out):
        r = run(group_dir(out, name), shard, workers, left_max, environ, progress)
        per.append(dict(r, group=name))
        if left_max is not None:
            left_max = max(0, int(left_max) - r["rendered"])
        if r["stopped"]:
            break
    names = group_names(out)
    left = sum(r["left"] for r in per) + sum(n_units(load_manifest(group_dir(out, g))) for g in names[len(per):])
    return {"tool": "kit.simfarm run", "out": str(out), "shard": per[0]["shard"] if per else shard,
            "groups": [{k: r[k] for k in ("group", "rendered", "left", "stopped", "complete")} for r in per],
            "rendered": sum(r["rendered"] for r in per), "failed": [dict(f, group=r["group"]) for r in per
                                                                  for f in r["failed"]],
            "left": left, "stopped": next((r["stopped"] for r in per if r["stopped"]), None),
            "complete": left == 0, "seconds": round(time.time() - t0, 1), "workers": int(workers)}


# ------------------------------------------------------------------------------------------------------------ status
def _records(out, man):
    """Every finished unit's record, by unit id, from one listing of OUT/shards (no lookup per item)."""
    recs = {}
    d = Path(out) / "shards"
    if not d.is_dir():
        return recs
    ext = ".zarr" if man["spec"]["format"] == "zarr" else ".npz"
    with os.scandir(d) as it:
        names = {e.name for e in it}
    for name in names:
        if name.endswith(".json") and name[:-5] + ext in names:
            try:
                recs[name[:-5]] = json.loads((d / name).read_text())
            except ValueError:
                pass
    return recs


def _items_of(rec):
    return len(rec["items"]) if "items" in rec else 1


def status(out, workers=1):
    if is_grouped(out):
        per = [dict(status(group_dir(out, g), workers), group=g) for g in group_names(out)]
        tot = {k: sum(r[k] or 0 for r in per) for k in ("items", "done", "left", "units", "rows", "core_seconds")}
        return dict({"tool": "kit.simfarm status", "out": str(out), "groups": per}, **tot)
    man = load_manifest(out)
    s = man["spec"]
    recs = _records(out, man)
    if s["kind"] == "scrolls":
        ndone = sum(1 for i in range(s["items"]) if is_done(out, man, get_item(man, i)))
    else:
        ndone = sum(_items_of(r) for r in recs.values())
    secs = [r["seconds"] for r in recs.values() if "seconds" in r]
    per = sum(secs) / max(1, sum(_items_of(r) for r in recs.values())) if secs else None
    left = s["items"] - ndone
    return {"tool": "kit.simfarm status", "out": str(out), "name": s["name"], "kind": s["kind"],
            "items": s["items"], "done": ndone, "left": left, "units": n_units(man),
            "rows": sum(r.get("count", 0) for r in recs.values()),
            "core_seconds": round(sum(secs), 1), "seconds_per_item": None if per is None else round(per, 2),
            "core_seconds_left": None if per is None else round(per * left, 0),
            "wall_seconds_left_at_workers": None if per is None else round(per * left / max(1, int(workers)), 0)}


def verify(out):
    """Every finished shard opens, holds the arrays and row count its record names, with labels only where its
    CT is defined; uvw finite on labeled voxels. Read-only."""
    np = _np()
    if is_grouped(out):
        per = {g: verify(group_dir(out, g)) for g in group_names(out)}
        return {"tool": "kit.simfarm verify", "checked": sum(r["checked"] for r in per.values()),
                "bad": [dict(b, group=g) for g, r in per.items() for b in r["bad"]],
                "ok": all(r["ok"] for r in per.values()), "groups": {g: r["ok"] for g, r in per.items()}}
    man = load_manifest(out)
    s = man["spec"]
    bad, checked = [], 0
    if s["kind"] == "scrolls":
        for it in (get_item(man, i) for i in range(s["items"])):
            if is_done(out, man, it):
                checked += 1
                r = _sim().verify(Path(out) / "scrolls" / it["id"])
                if not r.get("ok"):
                    bad.append({"id": it["id"], "problem": r})
        return {"tool": "kit.simfarm verify", "checked": checked, "bad": bad, "ok": not bad}
    for iid, rec in _records(out, man).items():
        checked += 1
        try:
            arrs = open_shard(out, iid, s["format"])
            for k, (dt, shp) in rec["arrays"].items():
                a = arrs[k]
                if str(a.dtype) != dt or list(a.shape) != shp:
                    bad.append({"id": iid, "problem": f"{k}: {a.dtype} {list(a.shape)}, record {dt} {shp}"})
                    continue
            if shp[0] != rec["count"]:
                bad.append({"id": iid, "problem": "row count differs from the record"})
            if "labels" in arrs and "u" in arrs:
                lab = np.asarray(arrs["labels"][:])
                u = np.asarray(arrs["u"][:])
                if not np.isfinite(u[lab > 0]).all():
                    bad.append({"id": iid, "problem": "u not finite on a labeled voxel"})
        except Exception as e:
            bad.append({"id": iid, "problem": f"{type(e).__name__}: {e}"})
    return {"tool": "kit.simfarm verify", "checked": checked, "bad": bad, "ok": not bad}


# ------------------------------------------------------------------------------------------------------------ data
def open_shard(out, iid, fmt):
    """A shard's arrays: a dict of zarr arrays (read on slicing) or of numpy arrays (npz)."""
    p = _data_path(out, iid, fmt)
    if fmt == "npz":
        np = _np()
        with np.load(p) as z:
            return {k: z[k] for k in z.files}
    import zarr
    g = zarr.open_group(str(p), mode="r")
    return {k: g[k] for k in g.array_keys()}


class Patches:
    """The finished rows of a simfarm dataset as one indexable sequence, for any training loop (a torch DataLoader
    takes it as is): ds[i] is a dict of numpy arrays (the shard's arrays at that row) plus 'item' (the item id),
    'row' (the row in its shard file) and 'origin'. ARRAYS limits which arrays are read. The index is held as numpy
    arrays (about 20 bytes a row), so a million rows cost about 20 MB; shards open lazily, once per process. A grouped
    dataset reads every group in groups.json order, or only GROUP (a name or a list of names); its rows carry 'group'
    and an item id of GROUP/ID, unique across groups. SPLIT (a name or a list) keeps the rows of items in those splits
    (the spec's `split`); rows then carry 'split'. `sampler()` mixes groups by weight for a DataLoader. Quantized
    arrays (the spec's `quant`) are read back to their rendered dtypes; RAW gives the stored values."""

    def __init__(self, out, arrays=None, group=None, split=None, raw=False):
        np = _np()
        self.out = str(out)
        self._subs = None
        self._sel = None
        self.raw = bool(raw)
        if is_grouped(out):
            names = group_names(out)
            want = names if group is None else ([group] if isinstance(group, str) else list(group))
            bad = [g for g in want if g not in names]
            if bad:
                raise FarmError(f"no group {bad} in {out}; groups: {names}")
            self._subs = [(g, Patches(group_dir(out, g), arrays, split=split, raw=raw)) for g in names if g in want]
            self._sub_start = np.concatenate([[0], np.cumsum([len(p) for _, p in self._subs])]).astype(np.int64)
            self.start = self._sub_start
            return
        if group is not None:
            raise FarmError(f"{out} has no groups; drop group=")
        man = load_manifest(out)
        self.fmt = man["spec"]["format"]
        self.kind = man["spec"]["kind"]
        if self.kind == "scrolls":
            raise FarmError("Patches reads the patches and hardcases kinds; open a scroll with zarr")
        self.arrays = None if arrays is None else list(arrays)
        self.units, counts, items, origins = [], [], [], []
        self._quant = {}
        for uid, rec in sorted(_records(out, man).items()):
            rows = rec["rows"]
            self.units.append(uid)
            if rec.get("quant"):
                self._quant[uid] = rec["quant"]
            counts.append(len(rows))
            base = int(rec.get("index", 0))
            items.append(np.array([r.get("item_index", base) for r in rows], np.int64))
            origins.append(np.array([r.get("origin") or [-1, -1, -1] for r in rows], np.int32).reshape(-1, 3))
        self.start = np.concatenate([[0], np.cumsum(counts)]).astype(np.int64)
        self.item_index = np.concatenate(items) if items else np.zeros(0, np.int64)
        self.origins = np.concatenate(origins) if origins else np.zeros((0, 3), np.int32)
        self._open = {}
        self._pid = None
        self.spec = man["spec"]
        if split is not None:
            sp = self.spec.get("split") or {}
            if not sp:
                raise FarmError(f"{out} has no split; drop split=")
            want = [split] if isinstance(split, str) else list(split)
            bad = [w for w in want if w not in sp]
            if bad:
                raise FarmError(f"no split {bad} in {out}; splits: {sorted(sp)}")
            uniq = np.unique(self.item_index)
            keep = np.array([split_of(self.spec, int(u)) in want for u in uniq], bool)
            self._sel = np.nonzero(np.isin(self.item_index, uniq[keep]))[0].astype(np.int64)

    def __len__(self):
        return int(self.start[-1]) if self._sel is None else int(len(self._sel))

    def sampler(self, weights=None, num_samples=None, seed=0):
        """A MixSampler over this dataset: DataLoader(ds, sampler=ds.sampler({"crushed": 3, "round": 1}))."""
        return MixSampler(self, weights, num_samples, seed)

    def _sub(self, i):
        np = _np()
        n = len(self)
        if i < 0:
            i += n
        if not 0 <= i < n:
            raise IndexError(i)
        k = int(np.searchsorted(self._sub_start, i, side="right")) - 1
        g, sub = self._subs[k]
        return g, sub, int(i - self._sub_start[k])

    def _shard(self, uid):
        if self._pid != os.getpid():
            self._open, self._pid = {}, os.getpid()
        if uid not in self._open:
            self._open[uid] = open_shard(self.out, uid, self.fmt)
        return self._open[uid]

    def locate(self, i):
        """(unit id, row in its shard file, item id, origin) of row I (a grouped dataset: GROUP/ID for both ids)."""
        np = _np()
        if self._subs is not None:
            g, sub, j = self._sub(i)
            uid, row, iid, origin = sub.locate(j)
            return f"{g}/{uid}", row, f"{g}/{iid}", origin
        n = len(self)
        if i < 0:
            i += n
        if not 0 <= i < n:
            raise IndexError(i)
        if self._sel is not None:
            i = int(self._sel[i])
        k = int(np.searchsorted(self.start, i, side="right")) - 1
        o = self.origins[i]
        return self.units[k], int(i - self.start[k]), item_id(int(self.item_index[i])), \
            (None if o[0] < 0 else [int(v) for v in o])

    def __getitem__(self, i):
        np = _np()
        if self._subs is not None:
            g, sub, j = self._sub(i)
            res = sub[j]
            res.update(item=f"{g}/{res['item']}", group=g)
            return res
        uid, row, iid, origin = self.locate(i)
        sh = self._shard(uid)
        keys = [k for k in sh if self.arrays is None or k in self.arrays]
        res = {k: np.asarray(sh[k][row]) for k in keys}
        if not self.raw and uid in self._quant:
            res = {k: dequantize(k, v, self._quant[uid]) for k, v in res.items()}
        res.update(item=iid, row=row, origin=origin)
        if self.spec.get("split"):
            res["split"] = split_of(self.spec, int(iid[1:]))
        return res


class MixSampler:
    """Row indices of a Patches dataset drawn with replacement: a group by WEIGHTS ({group: weight}; groups left out
    get 0; None: every row equally likely), then a row of that group uniformly. NUM_SAMPLES indices per pass (default
    the dataset's length), seeded by SEED and the epoch (`set_epoch`), so proportions change without replanning and
    every pass is reproducible. A torch DataLoader takes it as `sampler=`."""

    def __init__(self, ds, weights=None, num_samples=None, seed=0):
        np = _np()
        self.ds, self.seed, self.epoch = ds, int(seed), 0
        self.num_samples = int(num_samples) if num_samples is not None else len(ds)
        if self.num_samples < 1 or len(ds) == 0:
            raise FarmError("the sampler needs rows and num_samples of 1 or more")
        if ds._subs is None:
            if weights:
                raise FarmError("weights name groups; this dataset has none")
            self.blocks, self.p = [(0, len(ds))], np.array([1.0])
            return
        names = [g for g, _ in ds._subs]
        st = ds._sub_start
        blocks = [(int(st[k]), int(st[k + 1])) for k in range(len(names))]
        if weights is None:
            w = np.array([b - a for a, b in blocks], np.float64)
        else:
            bad = [g for g in weights if g not in names]
            if bad:
                raise FarmError(f"weights name groups {bad} not in this dataset; groups: {names}")
            if any(float(v) < 0 for v in weights.values()):
                raise FarmError("weights are 0 or more")
            w = np.array([float(weights.get(g, 0.0)) for g in names])
            empty = [g for g, (a, b), x in zip(names, blocks, w) if x > 0 and b == a]
            if empty:
                raise FarmError(f"groups {empty} have weight but no rows")
        if w.sum() <= 0:
            raise FarmError("at least one weight above 0")
        self.blocks, self.p = blocks, w / w.sum()

    def set_epoch(self, epoch):
        self.epoch = int(epoch)

    def __len__(self):
        return self.num_samples

    def __iter__(self):
        np = _np()
        rng = np.random.default_rng([self.seed, self.epoch, 31])
        k = rng.choice(len(self.blocks), size=self.num_samples, p=self.p)
        lo = np.array([a for a, _ in self.blocks])[k]
        hi = np.array([b for _, b in self.blocks])[k]
        for i in (lo + np.floor(rng.random(self.num_samples) * (hi - lo)).astype(np.int64)):
            yield int(i)


# ------------------------------------------------------------------------------------------------------------ index
CARD_NOTE = ("These volumes are synthetic. They were made by ScrollSim v2 (kit.scrollsim2) through kit.simfarm and "
             "are not real CT. The simulator is not yet calibrated against real scans: a score on this data is model "
             "output on synthetic data and says nothing about a real scroll, and an ink map on it is never a reading.")


def index(out):
    """Write OUT/dataset.jsonl (one row per patch or tile, finished shards only) and OUT/README.md, a dataset card."""
    if is_grouped(out):
        return _index_groups(out)
    man = load_manifest(out)
    s = man["spec"]
    recs = _records(out, man)
    n = 0
    path = Path(out) / "dataset.jsonl"
    tmp = path.with_suffix(".jsonl.tmp")
    with open(tmp, "w") as f:                       # streamed: a million rows never sit in memory as text
        for iid in sorted(recs):
            shard = f"shards/{_data_path(out, iid, s['format']).name}"
            for row in recs[iid]["rows"]:
                line = dict({"shard": shard, "item": row.get("item", iid)}, **row)
                if s["split"]:
                    line["split"] = split_of(s, row.get("item_index", recs[iid].get("index", 0)))
                f.write(json.dumps(line, sort_keys=True) + "\n")
                n += 1
        if s["kind"] == "scrolls":
            for it in (get_item(man, i) for i in range(s["items"])):
                if is_done(out, man, it):
                    line = {"scroll": f"scrolls/{it['id']}", "item": it["id"]}
                    if s["split"]:
                        line["split"] = split_of(s, it["index"])
                    f.write(json.dumps(line) + "\n")
                    n += 1
    os.replace(tmp, path)
    arrays = sorted({k for r in recs.values() for k in r.get("arrays", {})})
    card = [
        "---",
        f"license: {s['license']}",
        "tags:",
        "- synthetic",
        "- vesuvius-challenge",
        "- scrollsim",
        "pretty_name: " + s["name"],
        "---",
        "",
        f"# {s['name']}",
        "",
        CARD_NOTE,
        "",
        f"- Kind: {s['kind']}. Items: {s['items']}, finished: {sum(_items_of(r) for r in recs.values()) if s['kind'] != 'scrolls' else n}. "
        f"Rows: {n}.",
        f"- Made with `python -m kit.simfarm` from [Scrolls](https://github.com/ChaseHendrick/Scrolls); "
        f"scrollsim2 code SHA-256 `{man['scrollsim2_code_sha256'][:16]}`, spec SHA-256 `{man['spec_sha256'][:16]}`.",
        *([f"- Split per item (a whole scroll; shares hold on average): " + ", ".join(
            f"{k} {v} planned" for k, v in sorted(_split_counts(s).items()))] if s["split"] else []),
        "- Rebuild: `python -m kit.simfarm plan spec.json OUT` with the spec below, then `run OUT`. The same spec and "
        "code give the same data bit for bit.",
        *([f"- Ablation variant, switched off: " + "; ".join(f"{st} ({STAGE_NOTES[st]}; sets " + ", ".join(
            f"{k} {json.dumps(v)}" for k, v in STAGES[st].items()) + ")" for st in s["off"]) +
           ". Every other parameter, seed and draw is as in the matched full dataset."] if s.get("off") else []),
        "",
    ]
    if arrays:
        card += ["## Arrays", "", "Each shard holds these arrays, rows along the first axis:", ""]
        card += [f"- `{k}`: {ARRAY_NOTES.get(k, '')}".rstrip(": ") for k in arrays]
        card += ["", "`dataset.jsonl` has one line per row: its shard, item, row, origin in the item's scroll (z, y, x) "
                 "and the sheet share. `manifest.json` has the spec and, for a listed plan, every item's parameters (a streamed "
                 "plan derives them from the spec: `kit.simfarm.get_item`).", ""]
    card += _card_quant(s, recs)
    card += _card_stats(out, s["kind"])
    card += ["## Load it", "", "```python", "from kit.simfarm import Patches", "ds = Patches('.')", "x = ds[0]['ct']",
             "```", "", "## Spec", "", "```json", json.dumps(s, indent=1), "```", ""]
    (Path(out) / "README.md").write_text("\n".join(card))
    return {"tool": "kit.simfarm index", "out": str(out), "rows": n, "arrays": arrays}


def _card_quant(s, recs):
    """The card's Storage section: each quantized array's setting and worst-case error, and clipped values."""
    q = s.get("quant") or {}
    if not q:
        return []
    lines = ["## Storage", "", "Arrays are stored quantized (spec `quant`); `Patches` reads them back to their rendered "
             "dtypes, `Patches(..., raw=True)` gives the stored values.", ""]
    for k, v in sorted(q.items()):
        if k == "zarr":
            note = next((r["zarr_note"] for r in recs.values() if "zarr_note" in r), None)
            lines.append(f"- zarr layout: {json.dumps(v, sort_keys=True)}" + (f" ({note})" if note else ""))
        elif isinstance(v, dict):
            (t, step), = v.items()
            clipped = sum(r.get("quant", {}).get(k, {}).get("clipped", 0) for r in recs.values())
            lines.append(f"- `{k}`: {t} in steps of {step:g} voxels, worst-case error {float(step) / 2:g} (half a "
                         f"step, plus float32 rounding of the value read back) for values within the type's range; NaN "
                         f"kept; {clipped} values clipped")
        elif v == "float16":
            lines.append(f"- `{k}`: float16, relative error at most 2^-11 (half a unit in the last place)")
        elif v == "smallest":
            lines.append(f"- `{k}`: the smallest unsigned integer type that holds it, exact")
        elif v == "bitpack":
            lines.append(f"- `{k}`: bit-packed along the last axis (8 voxels a byte), exact")
    return lines + [""]


def _dir_bytes(p):
    p = Path(p)
    return p.stat().st_size if p.is_file() else sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def _card_stats(out, kind):
    """The card's Stats section: a table per group and split from the records, and stats.png beside it."""
    if kind == "scrolls":
        return []
    from . import simfarm_viz as viz
    st = viz.stats(out)
    if not st["rows"]:
        return []
    png = viz.stats_png(out, Path(out) / "stats.png")
    lines = ["## Stats", "", "From the shard records (per patch or tile; voxel size per item):", ""] + viz.stats_table(st)
    if png:
        lines += ["", "![Histograms of sheet share, windings and pressed share per group and split](stats.png)"]
    gpng, glines = viz.gray_panel(out, Path(out) / "gray.png")
    if glines:
        lines += ["", "### Gray values", "", "CT gray values of a seeded sample of rows per group and split, as "
                  "`simfarm hist` draws them (synthetic data; not a realism test):", ""] + glines
        if gpng:
            lines += ["", "![CT gray-value histogram per group and split](gray.png)"]
    return lines + [""]


def _split_counts(s):
    c = {}
    for i in range(int(s["items"])):
        k = split_of(s, i)
        c[k] = c.get(k, 0) + 1
    return c


def _index_groups(out):
    """dataset.jsonl over every group (each row with its group, an item id GROUP/ID and the shard path from OUT) and a
    card with one line per group; each group's own folder gets its index too."""
    out = Path(out)
    names = group_names(out)
    per, n = [], 0
    path = out / "dataset.jsonl"
    tmp = path.with_suffix(".jsonl.tmp")
    with open(tmp, "w") as f:
        for g in names:
            r = index(group_dir(out, g))
            per.append(dict(r, group=g))
            with open(group_dir(out, g) / "dataset.jsonl") as src:
                for line in src:
                    row = json.loads(line)
                    for k in ("shard", "scroll"):
                        if k in row:
                            row[k] = f"groups/{g}/{row[k]}"
                    row["item"] = f"{g}/{row['item']}"
                    row["group"] = g
                    f.write(json.dumps(row, sort_keys=True) + "\n")
                    n += 1
    os.replace(tmp, path)
    mans = {g: load_manifest(group_dir(out, g)) for g in names}
    lic = sorted({m["spec"]["license"] for m in mans.values()})
    card = ["---", f"license: {lic[0] if len(lic) == 1 else 'other'}", "tags:", "- synthetic", "- vesuvius-challenge",
            "- scrollsim", f"pretty_name: {out.name}", "---", "", f"# {out.name}", "", CARD_NOTE, "",
            f"A grouped dataset: {len(names)} groups, {n} rows. Each group is one spec with its own seed stream, in "
            "`groups/NAME/` (its own manifest, shards and card). Licenses: " + ", ".join(lic) + ".", "",
            "| Group | Kind | Items | Rows | Switched off | Spec SHA-256 |", "| --- | --- | --- | --- | --- | --- |"]
    for r in per:
        m = mans[r["group"]]
        off = m["spec"].get("off") or []
        card.append(f"| {r['group']} | {m['spec']['kind']} | {m['spec']['items']} | {r['rows']} | "
                    f"{'; '.join(f'{st}: {STAGE_NOTES[st]}' for st in off) or 'nothing'} | "
                    f"`{m['spec_sha256'][:16]}` |")
    card += [""] + _card_stats(out, "patches")
    card += ["Rebuild: save each group's spec (in `groups/NAME/manifest.json`) as NAME.json, then `python -m "
             "kit.simfarm plan " + " ".join(f"{g}.json" for g in names) + " OUT` and `run OUT`.",
             "", "## Load it", "", "```python", "from kit.simfarm import Patches",
             f"ds = Patches('.')                       # every group; or Patches('.', group='{names[0]}')",
             "x = ds[0]['ct'], ds[0]['group']", "```", ""]
    (out / "README.md").write_text("\n".join(card))
    return {"tool": "kit.simfarm index", "out": str(out), "rows": n, "groups": per}


# ------------------------------------------------------------------------------------------------------------ ablation
def ablation_specs(spec, off, root=None):
    """[(group name, spec)] for an ablation of SPEC: `full` (as given) and `off-STAGE` for each stage in OFF, each the
    same spec with that one stage switched off (spec `off`), so every variant has the same items, seeds and draws."""
    s = load_spec(spec, root)
    off = [o.strip() for o in (off.split(",") if isinstance(off, str) else off) if o.strip()]
    if not off:
        raise FarmError("ablate needs at least one stage: --off noise,blur,...")
    bad = [o for o in off if o not in STAGES]
    if bad:
        raise FarmError(f"unknown stage {bad[0]}; stages: {', '.join(STAGES)}")
    if len(set(off)) != len(off):
        raise FarmError("a stage is named twice in --off")
    if s["kind"] == "hardcases":
        raise FarmError("off switches scrollsim2 stages; the hardcases kind draws its own layouts")
    if s["off"]:
        raise FarmError("the spec already switches stages off (off); ablate starts from a full spec")
    if "ink" in off and s["patch"]["noink_twin"]:
        raise FarmError("the ink stage cannot be switched off with noink_twin on (the twin needs ink)")
    res = [("full", s)]
    for st in off:
        v = _canon(s)
        v["off"] = [st]
        v["name"] = f"{s['name']}-off-{st}"
        load_spec(v)                                        # refuse a stage that leaves invalid parameters now
        res.append((f"off-{st}", v))
    return res


def ablate(spec, out, off, root=None):
    """Plan an ablation in OUT: a grouped dataset (see plan_groups) of `full` and one `off-STAGE` group per stage in
    OFF, matched item for item. `run OUT` renders them all; `index OUT` writes a card that names each variant's
    switched-off stage."""
    groups = ablation_specs(spec, off, root)
    r = plan_groups([dict(sp, name=name) for name, sp in groups], out)
    r["tool"] = "kit.simfarm ablate"
    r["variants"] = [{"group": name, "off": sp["off"], "note": "; ".join(STAGE_NOTES[o] for o in sp["off"]) or "full"}
                     for name, sp in groups]
    return r


# ------------------------------------------------------------------------------------------------------------ sizing
def _jit_on():
    """True when patches render with kit.simjit's compiled lookups (numba installed, KIT_SIM_JIT not 0)."""
    from . import simjit
    return simjit.enabled()


def estimate(spec, workers=1, hours=None, progress=print):
    """Render item 0 in a temp folder and extrapolate the whole dataset: core seconds, wall time at WORKERS, the
    peak memory of one item's process, and (with HOURS) the number of jobs of WORKERS cores that finish in that time.
    A probe for the run's caps, not a measurement of the run."""
    s = load_spec(spec)
    probe = dict(s)
    if s["kind"] == "patches":
        probe["patch"] = dict(s["patch"], per_item=min(4, int(s["patch"]["per_item"])))
    if s["kind"] == "hardcases":
        probe["hardcases"] = dict(s["hardcases"], per_item=min(20, int(s["hardcases"]["per_item"])))
    with tempfile.TemporaryDirectory(prefix="simfarm-est-") as d:
        probe["items"] = 1
        plan(probe, d)
        man = load_manifest(d)
        t = time.time()
        rec = do_item(d, man, get_item(man, 0), workers=workers, progress=progress)
        wall = time.time() - t
        sizes = None
        if s["kind"] != "scrolls" and rec.get("count"):
            uid = item_id(0)
            stored = _dir_bytes(_data_path(d, uid, s["format"]))
            sizes = {"as_spec": stored}
            if s.get("quant"):                 # the same rows written as rendered, for comparison
                arrs = {k: dequantize(k, v, rec.get("quant")) for k, v in open_shard(d, uid, s["format"]).items()}
                plain = dict(s, quant={})
                _write_shard(Path(d) / "plain", uid, s["format"], {k: _np().asarray(v) for k, v in arrs.items()},
                             dict(rec, quant={}))
                sizes["unquantized"] = _dir_bytes(_data_path(Path(d) / "plain", uid, plain["format"]))
            per = int(s["patch"]["per_item"]) if s["kind"] == "patches" else int(s["hardcases"]["per_item"])
            sizes = {k: int(v * per / rec["count"]) for k, v in sizes.items()}
    if s["kind"] == "patches":
        per_row = max(0.0, (rec["seconds"] - rec["seconds_init"]) / max(1, rec["count"]))
        per_item = rec["seconds_init"] + per_row * int(s["patch"]["per_item"])
    elif s["kind"] == "hardcases":
        per_item = rec["seconds"] / rec["count"] * int(s["hardcases"]["per_item"])
    else:
        per_item = wall * max(1, int(workers))
    core = per_item * s["items"]
    w = max(1, int(workers))
    res = {"tool": "kit.simfarm estimate", "kind": s["kind"], "items": s["items"],
           "seconds_per_item_one_core": round(per_item, 2), "core_seconds": round(core, 0),
           "wall_seconds_at_workers": round(core / w, 0), "workers": w, "peak_rss_mb": _sim()._peak_rss_mb(),
           "jit": s["kind"] == "patches" and _jit_on(),
           "note": "Interpretation: item 0's time on this machine times the item count, over the workers"}
    if sizes:
        res["bytes_per_item"] = sizes
        res["bytes_total"] = {k: v * s["items"] for k, v in sizes.items()}
    if s["kind"] == "patches":
        res["seconds_init"] = rec["seconds_init"]
        res["seconds_per_patch"] = round(per_row, 3)
        res["patches"] = s["items"] * int(s["patch"]["per_item"])
    if hours:
        res["jobs_for_hours"] = max(1, math.ceil(core / w / (float(hours) * 3600)))
    return res


def estimate_many(specs, workers=1, hours=None, progress=print):
    """estimate for each group of SPECS (as plan takes them) and the total."""
    per = []
    for name, sp in expand_specs(specs):
        per.append(dict(estimate(sp, workers, None, progress), group=name))
    core = sum(r["core_seconds"] for r in per)
    w = max(1, int(workers))
    res = {"tool": "kit.simfarm estimate", "groups": per, "items": sum(r["items"] for r in per),
           "core_seconds": round(core, 0), "wall_seconds_at_workers": round(core / w, 0), "workers": w,
           "note": "Interpretation: each group's item 0 on this machine times its item count, summed"}
    if hours:
        res["jobs_for_hours"] = max(1, math.ceil(core / w / (float(hours) * 3600)))
    return res


def jobs(out, n, flavor="cpu-upgrade", timeout="30m", workers=None, image="python:3.12",
         repo="https://github.com/ChaseHendrick/Scrolls", ref="main", volume=None, mount="/out"):
    """One `hf jobs run` command per shard (printed, never run). With VOLUME (any storage `hf jobs run -v` takes,
    such as your own Hugging Face bucket) each Job mounts it read-write at MOUNT and writes its shards there; OUT is
    then the dataset's folder inside it. Each Job sets KIT_JOB_DEADLINE from its own start and timeout, so it stops cleanly and a rerun of the same
    line finishes the shard. The deadline counts from the Job's start, so setup time is inside it."""
    secs = _timeout_s(timeout)
    w = workers or {"cpu-basic": 2, "cpu-upgrade": 8, "cpu-performance": 32, "cpu-xl": 16}.get(flavor, 4)
    dst = f"{mount}/{str(out).strip('/')}" if volume else str(out)
    vol = f" -v {volume}:{mount}" if volume else ""
    lines = []
    for i in range(int(n)):
        inner = (f"T0=$(date +%s) && pip install -q numpy scipy zarr pillow && "
                 f"git clone -q --depth 1 -b {ref} {repo} /s && cd /s && "
                 f"export KIT_JOB_DEADLINE=$(( T0 + {secs} )) KIT_SIMFARM_TMP=/tmp && "
                 f"python -m kit.simfarm run {dst} --shard {i}/{n} --workers {w}")
        lines.append(f"hf jobs run --detach --flavor {flavor} --timeout {timeout}{vol} --label simfarm-shard={i} "
                     f"{image} bash -c '{inner}'")
    return lines


def _timeout_s(t):
    t = str(t).strip()
    mult = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    try:
        return int(float(t[:-1]) * mult[t[-1]]) if t[-1] in mult else int(float(t))
    except (ValueError, IndexError):
        raise FarmError("--timeout is a number with s, m, h or d")


# ------------------------------------------------------------------------------------------------------------ cli
def build_parser(ap):
    sub = ap.add_subparsers(dest="farm_cmd", required=True)
    a = sub.add_parser("plan", help="write OUT/manifest.json from a spec, or one group per spec (several specs)")
    a.add_argument("spec", nargs="+", help="one or more spec files, then OUT")
    a = sub.add_parser("ablate", help="plan matched variants of a spec, each with one scrollsim2 stage switched off")
    a.add_argument("spec")
    a.add_argument("out")
    a.add_argument("--off", required=True, help="comma-separated stages (STAGES), for example noise,blur,crush")
    a = sub.add_parser("estimate", help="time item 0 and extrapolate the dataset (per group with several specs)")
    a.add_argument("spec", nargs="+")
    a.add_argument("--workers", type=int)
    a.add_argument("--hours", type=float)
    a = sub.add_parser("run", help="render this shard's items that are not done")
    a.add_argument("out")
    a.add_argument("--shard", default="auto")
    a.add_argument("--workers", type=int)
    a.add_argument("--max-items", type=int)
    a = sub.add_parser("status", help="items done and time left")
    a.add_argument("out")
    a.add_argument("--workers", type=int, default=1)
    a = sub.add_parser("verify", help="check every finished shard")
    a.add_argument("out")
    a = sub.add_parser("index", help="write dataset.jsonl and the README.md dataset card")
    a.add_argument("out")
    a = sub.add_parser("merge", help="join finished datasets into one grouped dataset")
    a.add_argument("src", nargs="+", help="one or more finished datasets, then OUT (a new folder)")
    a.add_argument("--link", action="store_true", help="hard-link the shard files instead of copying them")
    a = sub.add_parser("preview", help="render a few small items per spec and draw a contact sheet (PNG)")
    a.add_argument("spec", nargs="+", help="one or more spec files, then OUT, the folder for preview.png")
    a.add_argument("--n", type=int, default=4)
    a.add_argument("--size", type=int, default=64)
    a = sub.add_parser("hist", help="histograms per group and split (JSON and PNG), optionally against a volume")
    a.add_argument("out")
    a.add_argument("--group")
    a.add_argument("--split")
    a.add_argument("--ref", help="a zarr volume whose gray-value histogram is overlaid and compared")
    a.add_argument("--path", help="where to write the JSON (default OUT/hist.json; the PNG goes beside it)")
    a.add_argument("--rows", type=int, default=2000)
    a.add_argument("--seed", type=int, default=0)
    a = sub.add_parser("stats", help="per group and split distributions from the records (JSON)")
    a.add_argument("out")
    a.add_argument("--group")
    a.add_argument("--split")
    a = sub.add_parser("jobs", help="print one hf jobs run line per shard")
    a.add_argument("out")
    a.add_argument("--jobs", type=int, required=True)
    a.add_argument("--flavor", default="cpu-upgrade")
    a.add_argument("--timeout", default="30m")
    a.add_argument("--workers", type=int)
    a.add_argument("--image", default="python:3.12")
    a.add_argument("--repo", default="https://github.com/ChaseHendrick/Scrolls")
    a.add_argument("--ref", default="main")
    a.add_argument("--volume", help="storage to mount read-write for the output (as hf jobs run -v takes)")
    a.add_argument("--mount", default="/out")
    return ap


def _sim_default_workers():
    return max(1, min(os.cpu_count() or 1, 16))


def cmd(a):
    """Run one parsed command; exit 0 done, 75 a run with items left, 2 refused, 1 failed items."""
    try:
        if a.farm_cmd == "plan":
            if len(a.spec) < 2:
                raise FarmError("plan takes one or more spec files, then OUT")
            r = plan_any(a.spec[:-1], a.spec[-1])
        elif a.farm_cmd == "ablate":
            r = ablate(a.spec, a.out, a.off)
        elif a.farm_cmd == "estimate":
            w, pr = a.workers or _sim_default_workers(), (lambda m: print(m, file=sys.stderr))
            many = len(a.spec) > 1 or bool({"specs", "grid"} & set(_read_json(a.spec[0])))
            r = estimate_many(a.spec, w, a.hours, progress=pr) if many else estimate(a.spec[0], w, a.hours, progress=pr)
        elif a.farm_cmd == "run":
            r = run(a.out, a.shard, a.workers or _sim_default_workers(), a.max_items, progress=lambda m: print(m, file=sys.stderr))
            print(json.dumps(r))
            return 1 if r["failed"] else (0 if r["complete"] else INCOMPLETE)
        elif a.farm_cmd == "status":
            r = status(a.out, a.workers)
        elif a.farm_cmd == "verify":
            r = verify(a.out)
            print(json.dumps(r))
            return 0 if r["ok"] else 1
        elif a.farm_cmd == "index":
            r = index(a.out)
        elif a.farm_cmd == "merge":
            if len(a.src) < 2:
                raise FarmError("merge takes one or more datasets, then OUT")
            r = merge(a.src[:-1], a.src[-1], a.link)
        elif a.farm_cmd in ("preview", "hist", "stats"):
            from . import simfarm_viz as viz
            if a.farm_cmd == "preview":
                if len(a.spec) < 2:
                    raise FarmError("preview takes one or more spec files, then OUT")
                r = viz.preview(a.spec[:-1], a.spec[-1], a.n, a.size)
            elif a.farm_cmd == "hist":
                r = viz.hist(a.out, a.group, a.split, a.ref, a.path, a.rows, a.seed)
            else:
                r = viz.stats(a.out, a.group, a.split)
        else:
            for line in jobs(a.out, a.jobs, a.flavor, a.timeout, a.workers, a.image, a.repo, a.ref, a.volume,
                             a.mount):
                print(line)
            return 0
    except Exception as e:
        if not isinstance(e, (FarmError, ValueError)):
            raise
        print(f"kit.simfarm: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r))
    return 0


def main(argv=None):
    _sim().single_thread_blas()
    ap = argparse.ArgumentParser(prog="python -m kit.simfarm", description=__doc__.split("\n")[0])
    build_parser(ap)
    return cmd(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
