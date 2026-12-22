#!/usr/bin/env python3
"""Fine-tune our letter classifier (letterclass O5 runs) toward ink maps: Hell-Char crops drawn in the ink-map look,
plus, optionally, real or pseudo-labelled map boxes from a maplook.py crop file (`--real`).

A Hell-Char crop becomes a map crop in four steps: the photograph augmentation of icdar_train.augment (box, affine,
stroke width, blur), its ink strength (1 - icdar_train.standardize, clipped), an ink-map look from maplook_looks.py
(to_blob_map, broken strokes on bright speckle, or to_mild_map), and the same rendering maplook.render gives a real
box (2nd to 98th percentile of a window around the letter, drawn dark on light at levels near P 151.5 and I 65). The
rest of each batch stays a plain Hell-Char photograph, so the photograph reader is not lost.

  python scripts/letters/maplook_train.py train --hellchar HC/data/hellchar --init RUN --out DIR \
      [--epochs 8] [--lr 1e-4] [--p-map 0.7] [--real CROPS.npz --hold-out SCROLL --real-repeat 20]
  python scripts/letters/maplook_train.py smoke --out DIR       # a few CPU steps on random crops

The run folder is an icdar_train run folder (model.pt, config.json, train.json), so maplook.py and the self-label
loop read it unchanged. Model output, not a reading.
"""
import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import icdar_train as it  # noqa: E402

DEFAULTS = {"epochs": 8, "batch": 128, "lr": 1e-4, "wd": 0.05, "smooth": 0.1, "ema": 0.998, "warmup": 1,
            "p_map": 0.7, "p_blob": 0.7, "real_repeat": 20}
P_LEVEL, I_LEVEL = 151.5, 65.0
INK_LO, INK_HI = 0.45, 0.75   # ink strength mapped to a clean stroke between these
LOOK_H = 0.5            # the look's blur and blob sizes scale with this share of the crop height
CONTEXT = 0.35          # window margin around a Hell-Char letter, in crop heights, for the percentile levels


def map_look(a, rng):
    """A raw gray Hell-Char crop (dark ink) to a gray crop drawn as maplook.render draws a real ink-map box."""
    import maplook_looks as T
    a = it.augment(a, rng)
    ink = 1.0 - it.standardize(a)                 # papyrus near 0, the ink core near 1
    clean = np.clip((ink - INK_LO) / (INK_HI - INK_LO), 0.0, 1.0)   # strokes only: fibres and shadow drop out
    h, w = clean.shape
    m = int(round(CONTEXT * h))
    pad = np.pad(clean, m)
    look = T.to_blob_map if rng.random() < DEFAULTS["p_blob"] else T.to_mild_map
    mp = look(pad.astype(np.float32), LOOK_H * h, rng)
    lo, hi = np.percentile(mp, [2, 98])
    v = np.clip((mp[m:m + h, m:m + w] - lo) / (hi - lo), 0, 1) if hi > lo else np.zeros((h, w))
    P = P_LEVEL + rng.uniform(-15, 15)
    I = I_LEVEL + rng.uniform(-15, 15)
    return np.round(P - (P - I) * v).clip(0, 255).astype(np.uint8)


class _Data:
    """items: (gray uint8, class, kind) with kind "hc" (Hell-Char, map look with p_map) or "real" (a map box)."""

    def __init__(self, items, size, seed, p_map):
        self.items, self.size, self.seed, self.p_map = items, size, seed, p_map

    def __len__(self):
        return len(self.items)

    def __getitem__(self, k):
        import torch
        rng = np.random.default_rng([self.seed, k, int(torch.randint(0, 2 ** 31, (1,)))])
        a, c, kind = self.items[k]
        g = map_look(a, rng) if kind == "hc" and rng.random() < self.p_map else it.augment(a, rng)
        x = it.to_square(it.standardize(g), self.size)
        return torch.from_numpy(np.repeat(((x - 0.5) / 0.5)[None], 3, axis=0).astype(np.float32)), int(c)


def real_items(dev_path, hold_out, repeat):
    import maplook
    dev = maplook.load_dev(dev_path)
    keep = [(c, L) for c, L, s in zip(dev["crops"], dev["letter"], dev["scroll"]) if s not in hold_out]
    return [(c, it.ALPHABET.index(L), "real") for c, L in keep for _ in range(repeat)], len(keep)


def train(items, init, out, cfg, seed, device, max_steps=None, workers=None):
    if len(items) < cfg["batch"]:     # drop_last leaves no batch, so the loop below would never take a step
        raise SystemExit(f"{len(items)} letters are too few for a batch of {cfg['batch']}: lower --batch or give more")
    import torch
    import torch.nn.functional as F
    torch.manual_seed(seed)
    base = json.loads((Path(init) / "config.json").read_text(encoding="utf-8"))
    arch, size = base["arch"], base["size"]
    model = it.make_model(arch, pretrained=False)
    model.load_state_dict(torch.load(Path(init) / "model.pt", map_location="cpu"))
    model.to(device)
    ema = it.make_model(arch, pretrained=False).to(device)
    ema.load_state_dict(model.state_dict())
    for p in ema.parameters():
        p.requires_grad_(False)
    opt = torch.optim.AdamW(model.parameters(), lr=cfg["lr"], weight_decay=cfg["wd"])
    spe = max(1, len(items) // cfg["batch"])
    total = spe * cfg["epochs"] if max_steps is None else max_steps
    warm = spe * cfg["warmup"] if max_steps is None else 1
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: (s + 1) / warm if s < warm else 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, total - warm))))
    workers = min(8, max(0, (os.cpu_count() or 2) - 1)) if workers is None else workers
    dl = torch.utils.data.DataLoader(_Data(items, size, seed, cfg["p_map"]), batch_size=cfg["batch"], shuffle=True,
                                     drop_last=True, num_workers=workers, persistent_workers=workers > 0,
                                     generator=torch.Generator().manual_seed(seed))
    amp = device.startswith("cuda")
    pairs = list(zip(ema.state_dict().values(), model.state_dict().values()))
    log, t0, step = [], time.time(), 0
    while step < total:
        for x, y in dl:
            if step >= total:
                break
            x, y = x.to(device, non_blocking=True), y.to(device, non_blocking=True)
            with torch.autocast("cuda", dtype=torch.bfloat16, enabled=amp):
                loss = F.cross_entropy(model(x), y, label_smoothing=cfg["smooth"])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            sched.step()
            with torch.no_grad():
                d = min(cfg["ema"], (1 + step) / (10 + step))
                for pe, pm in pairs:
                    if pe.dtype.is_floating_point:
                        pe.mul_(d).add_(pm.detach(), alpha=1 - d)
                    else:
                        pe.copy_(pm)
            if step % 50 == 0:
                log.append({"step": step, "loss": round(float(loss), 4), "s": round(time.time() - t0, 1)})
                print(f"PROGRESS {step}/{total} loss {float(loss):.4f} {time.time() - t0:.0f}s", flush=True)
            step += 1
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    torch.save(ema.state_dict(), out / "model.pt")
    kinds = {k: sum(1 for *_, kk in items if kk == k) for k in ("hc", "real")}
    fit = [0] * len(base.get("classes", it.ALPHABET))
    for _, c, _ in items:
        fit[int(c)] += 1
    conf = dict(base, maplook=cfg, init=str(init), init_sha256=it.sha256_file(Path(init) / "model.pt"), seed=seed,
                train_items=len(items), item_kinds=kinds, fit_counts=fit)   # train_counts stay the base run's
    (out / "config.json").write_text(json.dumps(conf, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "train.json").write_text(json.dumps({"log": log, "seconds": round(time.time() - t0, 1),
                                                "model_sha256": it.sha256_file(out / "model.pt")}, indent=1) + "\n")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("train")
    t.add_argument("--hellchar", required=True)
    t.add_argument("--init", required=True, help="an icdar_train run folder")
    t.add_argument("--out", required=True)
    t.add_argument("--seed", type=int, default=0)
    t.add_argument("--real", help="maplook.py crop file whose boxes join training")
    t.add_argument("--hold-out", nargs="*", default=[], help="scrolls of --real left out of training")
    for k, v in DEFAULTS.items():
        t.add_argument("--" + k.replace("_", "-"), type=type(v), default=v)
    t.add_argument("--max-steps", type=int)
    t.add_argument("--workers", type=int, help="data loader workers (default: up to 8)")
    s = sub.add_parser("smoke")
    s.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    import torch
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if a.cmd == "smoke":
        rng = np.random.default_rng(0)
        crops = [(rng.integers(60, 230, (int(rng.integers(30, 90)), int(rng.integers(30, 90)))).astype(np.uint8),
                  int(rng.integers(0, 24)), "hc") for _ in range(64)]
        g = map_look(crops[0][0], rng)
        assert g.dtype == np.uint8 and g.ndim == 2
        init = Path(a.out) / "init"
        init.mkdir(parents=True, exist_ok=True)
        cfg0 = {"arch": "convnext_atto.d2_in1k", "size": 32}
        torch.save(it.make_model(cfg0["arch"], pretrained=False).state_dict(), init / "model.pt")
        (init / "config.json").write_text(json.dumps(cfg0))
        cfg = dict(DEFAULTS, batch=8, epochs=1)
        train(crops, init, Path(a.out) / "run", cfg, 0, device, max_steps=3, workers=0)
        print("smoke ok", device)
        return
    cfg = {k: getattr(a, k) for k in DEFAULTS}
    items = [(c, k, "hc") for c, k, _ in it.hellchar_items(a.hellchar)]
    n_real = 0
    if a.real:
        extra, n_real = real_items(a.real, set(a.hold_out), cfg["real_repeat"])
        items += extra
    print(f"{len(items)} items ({n_real} real map boxes x {cfg['real_repeat']}), held out {a.hold_out}", flush=True)
    cfg["hold_out"], cfg["real_boxes"] = list(a.hold_out), n_real
    train(items, a.init, a.out, cfg, a.seed, device, max_steps=a.max_steps, workers=a.workers)


if __name__ == "__main__":
    main()
