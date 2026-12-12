"""simink3dload: load the ScrollSim 3.1 synthetic 3D ink crops for training and scoring, and stage their dataset card.

ScrollSim 3.1 (`kit.simink3d`, docs/tools/simink3d.md) makes synthetic scroll crops with exact voxel ink truth: a fixed
test split (seeds 1001 to 1009 and 1101 to 1102, the benchmark) and a train split (seeds 50000 and up). This module
reads a folder that `python -m kit.simink3d make` wrote and gives a 3D ink model what it needs:

- `open_split(root)`: the crops of one folder with their split, tier and paths, checked against its manifest;
- `patches(root, n, size, seed, ink_frac)`: random training patches (CT as float32 0 to 1, ink 0 or 1, the five-way
  class map), a fixed share centred on ink; refused on the test split unless `allow_test=True`, because the
  benchmark's scores are only honest for models that never trained on its test crops;
- `TorchDataset`: the same patches as a PyTorch dataset (torch is imported only when used);
- `stage`: a dataset folder in the scroll dataset card standard (README.md card, provenance.json, SHA256SUMS), ready
  for `python -m kit.datacard check` and, with the owner's yes, an upload.

Everything here is synthetic: procedural geometry, textures, scan model and glyphs, no real scan. A model trained on
it has learned the simulator, not real ink.

CLI (python -m kit.simink3dload ...):

  info ROOT [--json]                                   the crops of a made folder
  sample ROOT --n N [--size 64] [--seed 0] [--ink-frac 0.5] [--out PATCHES.npz] [--allow-test]
  stage OUT --test TEST_DIR [--train TRAIN_DIR] [--repo OWNER/NAME] [--commit SHA] [--link]

numpy only (torch optional, for TorchDataset).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCHEMA = "simink3dload/1"
ROOT = Path(__file__).resolve().parent.parent
CLASSES = {0: "not sheet", 1: "ink", 2: "same sheet near ink", 3: "other sheet near ink", 4: "sheet elsewhere"}
FILES = ("ct.npy", "truth/ink.npy", "truth/labels.npy", "truth/classes.npy", "crop.json")
DATASET = "SharpMeow/scrollsim-ink3d"
TEST_SEEDS = ("1001-1009", "1101-1102")
TRAIN_SEED0 = 50000


class LoadError(ValueError):
    pass


def _np():
    import numpy
    return numpy


# ---------------------------------------------------------------- reading a made folder

def open_split(root):
    """The crops of a folder `python -m kit.simink3d make` wrote: a list of dicts with id, split, tier, seed, shape
    and the path of each file. LoadError when the manifest is missing, a crop is incomplete, or a test-split
    folder's seeds differ from the benchmark's."""
    root = Path(root)
    mpath = root / "manifest.json"
    if not mpath.exists():
        raise LoadError(f"{root}: no manifest.json; make the crops with python -m kit.simink3d make")
    man = json.loads(mpath.read_text())
    split = man.get("split")
    if split not in ("test", "train"):
        raise LoadError(f"{mpath}: split {split!r}, want test or train")
    out = []
    for cid, row in sorted(man.get("crops", {}).items()):
        d = root / cid
        missing = [f for f in FILES if not (d / f).exists()]
        if missing:
            raise LoadError(f"{d}: missing {missing}; run make again (it keeps finished crops)")
        seed = int(row["seed"])
        if split == "test" and not (1001 <= seed <= 1009 or 1101 <= seed <= 1102):
            raise LoadError(f"{cid}: seed {seed} is not a benchmark test seed")
        if split == "train" and seed < TRAIN_SEED0:
            raise LoadError(f"{cid}: seed {seed} is below the train seeds ({TRAIN_SEED0} and up)")
        out.append({"id": cid, "split": split, "tier": row.get("tier"), "seed": seed, "shape": row.get("shape"),
                    "dir": str(d), "ct": str(d / "ct.npy"), "ink": str(d / "truth" / "ink.npy"),
                    "labels": str(d / "truth" / "labels.npy"), "classes": str(d / "truth" / "classes.npy")})
    if not out:
        raise LoadError(f"{mpath}: no crops")
    return out


def load_crop(row, mmap=True):
    """(ct uint8, ink uint8, classes uint8) arrays of one crop, memory mapped by default."""
    np = _np()
    mode = "r" if mmap else None
    return (np.load(row["ct"], mmap_mode=mode), np.load(row["ink"], mmap_mode=mode),
            np.load(row["classes"], mmap_mode=mode))


def _guard(rows, allow_test):
    test = [r["id"] for r in rows if r["split"] == "test"]
    if test and not allow_test:
        raise LoadError(f"crops {test} are the benchmark's test split: train on the train split "
                        "(python -m kit.simink3d make OUT --split train), or pass allow_test=True to read them "
                        "for scoring only")


def patches(root, n, size=64, seed=0, ink_frac=0.5, allow_test=False, rows=None):
    """n random cubic patches of edge `size`: a dict of arrays ct (n, s, s, s) float32 in 0..1, ink (uint8 0/1),
    classes (uint8), plus crop ids and origins. A share `ink_frac` of patches is centred on an ink voxel, the rest
    anywhere. Deterministic for a seed."""
    np = _np()
    rows = rows if rows is not None else open_split(root)
    _guard(rows, allow_test)
    if not 0 <= ink_frac <= 1:
        raise LoadError("ink_frac is between 0 and 1")
    rng = np.random.default_rng(seed)
    s = int(size)
    ct = np.empty((n, s, s, s), np.float32)
    ink = np.empty((n, s, s, s), np.uint8)
    cls = np.empty((n, s, s, s), np.uint8)
    ids, origins = [], []
    cache = {}
    for i in range(n):
        r = rows[int(rng.integers(len(rows)))]
        if r["id"] not in cache:
            cache[r["id"]] = load_crop(r)
        c, k, m = cache[r["id"]]
        Z, Y, X = c.shape
        if min(Z, Y, X) < s:
            raise LoadError(f"patch edge {s} is larger than crop {r['id']} {c.shape}")
        if rng.random() < ink_frac:
            zz = int(rng.integers(Z))
            plane = np.nonzero(k[zz])
            while not len(plane[0]):
                zz = int(rng.integers(Z))
                plane = np.nonzero(k[zz])
            j = int(rng.integers(len(plane[0])))
            cz, cy, cx = zz, int(plane[0][j]), int(plane[1][j])
            o = [min(max(v - s // 2, 0), L - s) for v, L in zip((cz, cy, cx), (Z, Y, X))]
        else:
            o = [int(rng.integers(L - s + 1)) for L in (Z, Y, X)]
        sl = tuple(slice(a, a + s) for a in o)
        ct[i] = np.asarray(c[sl], np.float32) / 255.0
        ink[i] = np.asarray(k[sl]) > 0
        cls[i] = np.asarray(m[sl])
        ids.append(r["id"])
        origins.append(o)
    return {"ct": ct, "ink": ink, "classes": cls, "ids": np.array(ids), "origins": np.array(origins, np.int32)}


class TorchDataset:
    """A torch.utils.data.Dataset of random patches (one per index, seeded by seed and index): returns
    (ct (1, s, s, s) float32, ink (1, s, s, s) float32, classes (s, s, s) int64). Train split only unless
    allow_test=True."""

    def __new__(cls, root, length=1000, size=64, seed=0, ink_frac=0.5, allow_test=False):
        try:
            import torch
            from torch.utils.data import Dataset
        except ImportError as exc:
            raise LoadError("TorchDataset needs torch: pip install torch") from exc
        rows = open_split(root)
        _guard(rows, allow_test)

        class _DS(Dataset):
            def __len__(self):
                return int(length)

            def __getitem__(self, i):
                p = patches(root, 1, size, seed * 1_000_003 + int(i), ink_frac, allow_test, rows)
                return (torch.from_numpy(p["ct"][0][None]), torch.from_numpy(p["ink"][0][None].astype("float32")),
                        torch.from_numpy(p["classes"][0].astype("int64")))

        return _DS()


# ---------------------------------------------------------------- the dataset card

CARD = """---
license: cc-by-4.0
pretty_name: ScrollSim 3.1 synthetic 3D ink crops
tags:
- vesuvius-challenge
- herculaneum
- ct
- synthetic
- 3d-ink-detection
---

# ScrollSim 3.1 synthetic 3D ink crops

Synthetic data: every voxel here comes from a simulator, not from a scan of a real scroll. These are the crops of the
ScrollSim 3D ink benchmark (`scrollsim-ink3d-v1`): CT-like volumes of rolled, pressed papyrus with ink written on the
recto, and exact voxel truth for the ink, the winding of every sheet voxel and a five-way class map. They are for
building and comparing 3D ink models where the right answer is known. A score here ranks methods on the simulator; it
says nothing about whether a model finds ink in a real scroll.

## What is in it

| Part | What | Count | Size |
| --- | --- | ---: | ---: |
{parts}

Each crop folder holds `ct.npy` (uint8, z y x, 9 um voxels), `truth/ink.npy` (uint8, 1 = ink), `truth/labels.npy`
(uint16, the winding of each sheet voxel, 0 = not sheet), `truth/classes.npy` (uint8: 0 not sheet, 1 ink, 2 the same
sheet within 4 voxels of ink, 3 another sheet within 16 voxels of ink, 4 sheet elsewhere) and `crop.json` (seed,
tier, the box in its scroll, the scroll axis per slice, every parameter, counts and SHA-256 of each array). Each split
has a `manifest.json`.

The test split is the benchmark: score maps with `python -m kit.simink3d score` from the Scrolls repository. The
train split uses other seeds; train on it, never on the test split.

`SHA256SUMS` covers every file except this card. Check a download with:

```bash
hf download {repo} --repo-type dataset --local-dir scrollsim-ink3d
cd scrollsim-ink3d && sha256sum -c SHA256SUMS
```

Load patches for training (numpy; `TorchDataset` for PyTorch):

```python
from kit import simink3dload as L
p = L.patches("scrollsim-ink3d/train", n=256, size=64, seed=0, ink_frac=0.5)
p["ct"].shape, p["ink"].mean()
```

## How it was made

`python -m kit.simink3d make OUT --split test` and `make OUT --split train --count {ntrain}` from
https://github.com/ChaseHendrick/Scrolls at commit {commit} (module `kit/simink3d.py`, code SHA-256 {code_sha}).
Each crop renders one procedural scroll with `kit.scrollsim2`: a rolled sheet pressed and crushed, procedural
fibre texture, a filtered back-projection noise model and 9 um voxels, with procedural Greek-capital-like strokes as
ink: a thin deposit on the recto face plus a zone inside it where the density changes. Three tiers set the ink's
density change: easy (0.25), medium (0.12), hard (0.05). `check_spec` in the module refuses a texture library, a scan
preset, phase-contrast settings, font glyphs or any parameter outside its list, so nothing in a crop comes from a
real scan. The same seed gives the same bytes; the test split's hashes are in the repository's
`docs/benchmarks/scrollsim-ink3d/manifest.json`.

## Limits

- Synthetic only: the CT's look is not calibrated against real scans, so a model's score here does not transfer to
  real scrolls.
- The ink is a model of ink (a thin deposit plus a density change), not measured carbon ink.
- Strokes are procedural, not real Greek letters; a model may learn their shapes.
- The test split's truth is public, so a test score is honest only for a model that never trained or tuned on it.
- Crops are 256 voxels on a side (two test crops are 256 x 512 x 512), at one voxel size, 9 um.

## Spent seeds and truth

Seeds 1001 to 1009 and 1101 to 1102 built the test split (released, the benchmark's test). Seeds {train_seeds} built
the train split (released). Do not use any of them as fresh test seeds.

## License and credit

CC BY 4.0. Every file is synthetic and made by the code above (Apache 2.0); no scan, label or other third-party data
went in, so nothing requires a stricter license. Credit: ScrollSim, Chase Hendrick (Scrolls repository).

## Citation

```bibtex
@misc{{scrollsim_ink3d_2026,
  author = {{Chase Hendrick}}, title = {{ScrollSim 3.1 synthetic 3D ink crops}}, year = {{2026}},
  howpublished = {{\\url{{https://huggingface.co/datasets/{repo}}}}}
}}
```

## Changelog

- **{date}**: first release: test split (11 crops) and train split ({ntrain} crops).
"""


def _git_commit():
    try:
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short=10", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def _size(path):
    total = sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file())
    return f"{total / 1e9:.2f} GB" if total > 1e9 else f"{total / 1e6:.1f} MB"


def stage(out, test_dir, train_dir=None, repo=DATASET, commit=None, link=False, date=None):
    """Stage a dataset folder OUT with test/ (and train/) copied (or hard-linked with link=True) from made folders,
    the card README.md, provenance.json and SHA256SUMS. Returns the kit.datacard verdict dict."""
    import datetime
    from kit import datacard, simink3d
    out = Path(out)
    commit = commit or _git_commit()
    if not commit:
        raise LoadError("no git commit found; pass --commit")
    date = date or datetime.date.today().isoformat()
    parts, splits = [], {}
    for name, src in (("test", test_dir), ("train", train_dir)):
        if not src:
            continue
        rows = open_split(src)
        if rows[0]["split"] != name:
            raise LoadError(f"{src} holds the {rows[0]['split']} split, not {name}")
        if name == "test":
            ref = simink3d.published_manifest()
            res = simink3d.verify(src, ref) if ref else None
            if res is not None and not res.get("ok"):
                raise LoadError(f"{src}: the test crops do not match the published manifest: {res}")
        dst = out / name
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst, copy_function=os.link if link else shutil.copy2)
        splits[name] = rows
        parts.append(f"| `{name}/` | {len(rows)} crops, seeds {rows[0]['seed']} to {rows[-1]['seed']}, "
                     f"tiers {', '.join(sorted({r['tier'] for r in rows}))} | {len(rows)} | {_size(dst)} |")
    if "test" not in splits:
        raise LoadError("the test split is required")
    ntrain = len(splits.get("train", []))
    tseeds = sorted(r["seed"] for r in splits.get("train", []))
    train_seeds = f"{tseeds[0]} to {tseeds[-1]}" if tseeds else "none"
    card = CARD.format(parts="\n".join(parts), repo=repo, ntrain=ntrain, commit=commit,
                       code_sha=simink3d.code_sha256()[:16], train_seeds=train_seeds, date=date)
    (out / "README.md").write_text(card)
    seeds = list(TEST_SEEDS) + ([f"{tseeds[0]}-{tseeds[-1]}"] if tseeds else [])
    prov = {
        "standard": datacard.STANDARD, "dataset": repo, "version": "1.0.0", "updated": date,
        "kind": ["synthetic", "volumes", "labels"], "license": "cc-by-4.0",
        "sources": [{"name": "ScrollSim 3.1 (kit.simink3d, kit.scrollsim2), procedural only", "license": "apache-2.0",
                     "url": "https://github.com/ChaseHendrick/Scrolls", "ref": f"commit {commit}", "revision": commit}],
        "code": {"repo": "https://github.com/ChaseHendrick/Scrolls", "commit": commit,
                 "command": f"python -m kit.simink3d make OUT --split test; python -m kit.simink3d make OUT "
                            f"--split train --count {ntrain}"},
        "model_output": False,
        "caveats": ["Synthetic only: the CT's look is not calibrated against real scans.",
                    "The ink is a model of ink, not measured carbon ink.",
                    "Strokes are procedural, not real Greek letters.",
                    "The test split's truth is public: score only models that never trained or tuned on it."],
        "spent": {"seeds": seeds,
                  "truth": [{"what": "voxel ink truth", "scope": "test split, seeds 1001-1009 and 1101-1102",
                             "use": "released", "note": "the benchmark's test split"}],
                  "held_back": [], "none_reason": ""},
    }
    (out / "provenance.json").write_text(json.dumps(prov, indent=1) + "\n")
    datacard.main(["sums", str(out), "--write"])
    return datacard_check(out)


def datacard_check(path):
    from kit import datacard
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = datacard.main(["check", str(path), "--json"])
    try:
        rec = json.loads(buf.getvalue())
    except ValueError:
        rec = {"raw": buf.getvalue()}
    rec["exit"] = code
    return rec


# ---------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.simink3dload", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("info", help="the crops of a made folder")
    p.add_argument("root")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("sample", help="random training patches")
    p.add_argument("root")
    p.add_argument("--n", type=int, required=True, help="number of patches")
    p.add_argument("--size", type=int, default=64, help="patch edge, voxels")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--ink-frac", type=float, default=0.5, help="share of patches centred on ink")
    p.add_argument("--out", help="write the patches to this .npz")
    p.add_argument("--allow-test", action="store_true", help="read the test split (for scoring, never training)")
    p = sub.add_parser("stage", help="stage a dataset folder with its card")
    p.add_argument("out")
    p.add_argument("--test", required=True, help="the made test split")
    p.add_argument("--train", help="the made train split")
    p.add_argument("--repo", default=DATASET, help="the dataset's Hugging Face id, written in the card")
    p.add_argument("--commit", help="the Scrolls commit that made the crops (default: this checkout's)")
    p.add_argument("--link", action="store_true", help="hard-link the crop files instead of copying")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "info":
            rows = open_split(a.root)
            if a.json:
                print(json.dumps({"schema": SCHEMA, "crops": rows}, indent=1))
            else:
                for r in rows:
                    print(f"{r['id']}  {r['split']}  {r['tier']}  seed {r['seed']}  shape {r['shape']}")
            return 0
        if a.cmd == "sample":
            p = patches(a.root, a.n, a.size, a.seed, a.ink_frac, a.allow_test)
            np = _np()
            if a.out:
                np.savez_compressed(a.out, **p)
            print(json.dumps({"n": a.n, "size": a.size, "ink_share": round(float(p["ink"].mean()), 4),
                              "crops": sorted(set(p["ids"].tolist())), "out": a.out}))
            return 0
        if a.cmd == "stage":
            rec = stage(a.out, a.test, a.train, a.repo, a.commit, a.link)
            print(json.dumps({k: rec.get(k) for k in ("verdict", "exit", "fails", "warnings") if k in rec} or rec))
            return 0 if rec.get("exit") == 0 else 1
    except LoadError as exc:
        print(f"simink3dload: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
