#!/usr/bin/env python3
"""simpaint: paint kit.hardcases's exact layouts with Synthetic-Slices' learned CT texture.

Synthetic-Slices v0.2 (vincentl065; code MIT, weights CC BY-NC 4.0, https://github.com/vincentl065/Synthetic-Slices,
https://huggingface.co/vincentl065/Synthetic-Slices, read 24 Nov 2026 and 2 Dec 2026) trains a diffusion model (EDM U-Net, about
36 M parameters) on real 9.4 um scroll CT conditioned on sheet lines, the distance to the nearest line and a
scan style. simpaint feeds it our lines instead of its own 2D layouts, so the papyrus texture is learned while the
geometry (spiral centres, 3D folds, delamination, cracks, frayed edges, contact) stays exact and ours. Their code is
installed at a pinned commit and their weights are fetched at run time and checked by sha256; neither is copied
into this repository. Their post-painting steps (crushed look, crack opening, inclusions, debris) are applied as in
their benchmark recipe.

Two modes:

- tiles: each 2D tile painted independently (their sampler, 32 Heun steps, churn 30, guidance 1.6 for folds and
  hard cases);
- volume: a z stack painted with the same starting noise on every slice and churn 0, so the sampler is a
  deterministic ODE of the condition and neighbouring slices, whose lines move little, get nearly the same texture.
  Synthetic-Slices paints 2D slices only; this gives 3D-coherent learned texture over our 3D geometry.

    python -m kit.simpaint tiles IN.npz OUT.npz [--steps 32] [--device cuda] [--seed 1] [--style random]
    python -m kit.simpaint volume OUT.npz --kind hairpin --seed 3 [--shape 32,256,256] [--device cuda]
    python -m kit.simpaint check     (package commit and weight hashes)

Needs torch, safetensors, huggingface_hub and the synthetic_slices package at PIN_COMMIT
(pip install --no-deps git+https://github.com/vincentl065/Synthetic-Slices@PIN_COMMIT). Network: huggingface.co once
per weight file. A GPU is about 30 times faster than a CPU (their table: 34 s per 256 px tile on 8 CPU threads).

It is a simulator: the texture is model output and the painted tiles are synthetic data.
"""

import argparse
import hashlib
import json
import os
import sys
import time

PIN_REPO = "https://github.com/vincentl065/Synthetic-Slices"
PIN_COMMIT = "bf8d26f502ed38c188c409d7f3011a7a11c4cf89"
HF_REPO = "vincentl065/Synthetic-Slices"
WEIGHTS = {
    "generator_v02_noP4_ema_5492.safetensors": "3f1520cc92b524ef0ac1ada3a37a7ef887c31eb2aacda81f68c419b2c758c3d0",
    "detector_v02_S5_seed1.safetensors": "b898b508ebfa8070e5d51e89d38d3b9d77aeaf9a4cb81a55368f48500491a665",
    "detector_v02_S5_seed2.safetensors": "432a78a8564b10c8643e51054a1f23064ed1341c7273af626bb9ee6e7a263999",
    "detector_v02_S5_seed3.safetensors": "d5641a939c68c56dd7297ace14ed883eb625878ca09a8ccc4e3396ada317f9c4",
}
GENERATOR = "generator_v02_noP4_ema_5492.safetensors"
CREDIT = ("Texture: Synthetic-Slices v0.2 generator by vincentl065 (weights CC BY-NC 4.0, trained without Paris 4), "
          "painting kit.hardcases layouts.")


class PaintError(RuntimeError):
    pass


def weight(name):
    """Local path of a pinned weight file, downloaded once, refused when its sha256 differs from the pin."""
    if name not in WEIGHTS:
        raise PaintError(f"{name} is not a pinned weight file")
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as e:
        raise PaintError("needs huggingface_hub") from e
    path = hf_hub_download(HF_REPO, name)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    if h.hexdigest() != WEIGHTS[name]:
        raise PaintError(f"{name}: sha256 {h.hexdigest()} differs from the pin {WEIGHTS[name]}")
    return path


def package():
    try:
        import synthetic_slices as S
    except ImportError as e:
        raise PaintError(f"needs the synthetic_slices package: pip install --no-deps git+{PIN_REPO}@{PIN_COMMIT}") from e
    return S


def _device(dev):
    import torch
    if dev == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    return dev


def _styles(S):
    """Their scan styles minus Paris4: the pinned generator was trained without Paris 4 (their held-out real test
    scroll), so its Paris4 style is never drawn."""
    return [s for s in S.STYLES if s != "Paris4"]


def load(device="auto"):
    S = package()
    dev = _device(device)
    return S, S.load(weight(GENERATOR), dev), dev


def condition_arrays(lines):
    """Their condition inputs from a line image: lines (0/1) and the distance to the nearest line at quarter-pixel
    precision, as their training used."""
    import numpy as np
    from scipy import ndimage as nd
    ln = np.asarray(lines) > 0
    d = nd.distance_transform_edt(~ln)
    return ln.astype(np.uint8), (np.clip(np.round(d * 4), 0, 255) / 4).astype(np.float32)


def paint(net, S, lines, styles, guidance, gen, device, steps=32, churn=30.0, dtype="auto"):
    """Images (B, H, W) uint8 for line images LINES (B, H, W), one style id each."""
    import numpy as np
    import torch
    L, D = zip(*[condition_arrays(x) for x in lines])
    Lt = torch.tensor(np.stack(L), device=device)
    Dt = torch.tensor(np.stack(D), device=device)
    dt = S.pick_dtype(device) if dtype == "auto" else dtype
    H, W = Lt.shape[1:]
    out = S.sample(net, S.condition(Lt, Dt), torch.tensor(styles, device=device).long(), H, W, gen, device, dt,
                   steps=steps, churn=churn, guidance=guidance)
    return S.to_uint8(out)[:, 0].cpu().numpy()


def paint_shard(shard, seed=1, device="auto", steps=32, style="random", batch=16, progress=print):
    """Paint every tile of a kit.hardcases shard dict; returns a new shard with image replaced by the painted one,
    the physics image kept as image_phys, and style added."""
    import numpy as np
    import torch
    from synthetic_slices import v3
    S, net, dev = load(device)
    rng = np.random.default_rng([int(seed), 2718])
    gen = torch.Generator(device=dev).manual_seed(int(seed))
    names = _styles(S)
    n = len(shard["lines"])
    sty = np.array([S.STYLES.index(names[int(rng.integers(len(names)))]) if style == "random" else S.NS
                    for _ in range(n)])
    img = np.zeros(shard["lines"].shape, np.uint8)
    t0 = time.time()
    for g in sorted(set(float(v) for v in shard["guidance"])):
        idx = [j for j in range(n) if float(shard["guidance"][j]) == g]
        for k in range(0, len(idx), batch):
            part = idx[k:k + batch]
            img[part] = paint(net, S, shard["lines"][part], sty[part].tolist(), g, gen, dev, steps)
            if progress:
                progress(f"PROGRESS guidance {g}: {k + len(part)}/{len(idx)} tiles, {time.time() - t0:.0f} s")
    extra = []
    for j in range(n):
        lay = {"lines": shard["lines"][j], "crushed": int(shard["crushed"][j]), "crack": shard["crack"][j],
               "air": shard["air"][j]}
        img[j], e = v3.paint_after(img[j], lay, int(seed), j, v3.RECIPE_S5)
        extra.append(e)
    out = dict(shard)
    out["image_phys"] = shard["image"]
    out["image"] = img
    out["style"] = sty
    out["credit"] = np.array(CREDIT)
    return out


def paint_volume(lines_zyx, seed=1, device="auto", steps=32, style=None, guidance=1.6, progress=print):
    """Paint a z stack of line images with one starting noise and churn 0 (z-coherent). Returns uint8 (Z, H, W)."""
    import numpy as np
    import torch
    S, net, dev = load(device)
    rng = np.random.default_rng([int(seed), 2718])
    names = _styles(S)
    sid = S.STYLES.index(names[int(rng.integers(len(names)))]) if style is None else int(style)
    out = np.zeros(np.asarray(lines_zyx).shape, np.uint8)
    t0 = time.time()
    for z in range(out.shape[0]):
        gen = torch.Generator(device=dev).manual_seed(int(seed))      # the same starting noise for every slice
        out[z] = paint(net, S, lines_zyx[z:z + 1], [sid], guidance, gen, dev, steps, churn=0.0)[0]
        if progress and (z + 1) % 8 == 0:
            progress(f"PROGRESS {z + 1}/{out.shape[0]} slices, {time.time() - t0:.0f} s")
    return out


def coherence(vol):
    """Mean Pearson correlation of neighbouring z slices of a uint8 volume (1 = identical slices)."""
    import numpy as np
    v = np.asarray(vol, np.float64)
    c = []
    for z in range(len(v) - 1):
        a, b = v[z].ravel() - v[z].mean(), v[z + 1].ravel() - v[z + 1].mean()
        c.append(float((a * b).sum() / max(1e-9, np.sqrt((a * a).sum() * (b * b).sum()))))
    return float(np.mean(c)) if c else float("nan")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.simpaint", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tiles", help="paint a kit.hardcases shard")
    t.add_argument("inp")
    t.add_argument("out")
    t.add_argument("--seed", type=int, default=1)
    t.add_argument("--steps", type=int, default=32)
    t.add_argument("--device", default="auto")
    t.add_argument("--style", default="random", choices=("random", "unknown"))
    t.add_argument("--batch", type=int, default=16)
    v = sub.add_parser("volume", help="paint one kit.hardcases 3D layout, z-coherent")
    v.add_argument("out")
    v.add_argument("--kind", default="hairpin")
    v.add_argument("--seed", type=int, default=1)
    v.add_argument("--shape", default="32,256,256")
    v.add_argument("--steps", type=int, default=32)
    v.add_argument("--device", default="auto")
    sub.add_parser("check", help="package commit and weight pins")
    a = ap.parse_args(argv)
    import numpy as np
    try:
        if a.cmd == "check":
            package()
            print(json.dumps({"pin": PIN_COMMIT, "weights": {k: weight(k) for k in WEIGHTS}}, indent=1))
            return 0
        if a.cmd == "tiles":
            sh = dict(np.load(a.inp, allow_pickle=False))
            out = paint_shard(sh, a.seed, a.device, a.steps, a.style, a.batch)
            np.savez_compressed(a.out, **out)
            print(json.dumps({"out": a.out, "n": int(len(out["image"]))}))
            return 0
        if a.cmd == "volume":
            from kit import hardcases
            shape = tuple(int(s) for s in a.shape.split(","))
            lay = hardcases.Layout(a.kind, a.seed, size=shape)
            r = hardcases.raster(lay, "vol", (0, 0, 0), shape)
            # per-slice median lines of the 3D layout, in the axial plane
            lines = np.stack([hardcases.raster(lay, "z", (z, 0, 0), shape[1:])["lines"] > 0 for z in range(shape[0])])
            g = 1.0 if a.kind in ("plain", "spiral") else 1.6
            ct = paint_volume(lines, a.seed, a.device, a.steps, guidance=g)
            np.savez_compressed(a.out, ct=ct, sheet=r["sheet"], lines=lines.astype(np.uint8))
            print(json.dumps({"out": a.out, "coherence": coherence(ct), "layout": lay.describe()}))
            return 0
    except PaintError as e:
        print(f"kit simpaint: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
