#!/usr/bin/env python3
"""Our letter classifier (letterclass, O5) on ink-map letters: the map look, letter-crop files, reads and dev scores.

A letter box of an ink map is shown to a classifier the way a Hell-Char photograph is: the box's map values
stretched between its window's 2nd and 98th percentiles, then drawn dark on light at the levels P 151.5 and I 65
(`render`). Letter crops travel in one compressed file (`save_dev`, `load_dev`): ids, scroll, unit (a line or a
group), letter ("?" when blanked) and the gray crops. The self-label loop (scripts/letters/selflabel/) keeps its
blanked crops and pseudo-labels in this format.

  python scripts/letters/maplook.py read CROPS.npz --runs RUN[,RUN...] [--device cpu] --out reads/NAME.json
  python scripts/letters/maplook.py report CROPS.npz reads/A.json reads/B.json [--vs reads/OTHER.json]

Model output, not a reading.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

ALPHABET = "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ"
P_LEVEL, I_LEVEL = 151.5, 65.0       # calibrated on a development pool of map letters, 21 Oct 2026
N_BOOT = 20000


def canon(ch):
    return "Σ" if ch in "ϹΣ" else ch


def render(win, box, P=P_LEVEL, I=I_LEVEL):
    """A box of an ink map (bright ink) to a gray uint8 crop with dark ink on light papyrus."""
    lo, hi = np.percentile(win, [2, 98])
    y0, y1, x0, x1 = box
    m = win[y0:y1, x0:x1]
    v = np.clip((m - lo) / (hi - lo), 0, 1) if hi > lo else np.zeros_like(m, dtype=np.float64)
    return np.round(P - (P - I) * v).clip(0, 255).astype(np.uint8)


def save_dev(items, path):
    crops = [c for *_, c in items]
    np.savez_compressed(path, ids=np.array([i[0] for i in items]), scroll=np.array([i[1] for i in items]),
                        unit=np.array([i[2] for i in items]), letter=np.array([i[3] for i in items]),
                        shapes=np.array([c.shape for c in crops]), buf=np.concatenate([c.ravel() for c in crops]))


def load_dev(path):
    z = np.load(path)
    buf, shapes = z["buf"], z["shapes"]
    crops, o = [], 0
    for h, w in shapes:
        crops.append(buf[o:o + h * w].reshape(h, w))
        o += h * w
    return {"ids": [str(x) for x in z["ids"]], "scroll": [str(x) for x in z["scroll"]],
            "unit": [str(x) for x in z["unit"]], "letter": [str(x) for x in z["letter"]], "crops": crops}


def read_ours(dev, runs, device="cpu"):
    import icdar_train as it
    lp = it.predict_folder(runs, dev["crops"], device=device)
    return {"answers": {i: ALPHABET[int(v.argmax())] for i, v in zip(dev["ids"], lp)},
            "logp": {i: [round(float(x), 4) for x in v] for i, v in zip(dev["ids"], lp)}}


def errors(dev, answers):
    return np.array([answers.get(i, "") != L for i, L in zip(dev["ids"], dev["letter"])], float)


def boot(dev, wrong, other=None, n=N_BOOT, seed=0):
    """Error (or the paired difference with `other`) and its 95% interval, resampling units."""
    units = sorted(set(dev["unit"]))
    idx = {u: k for k, u in enumerate(units)}
    u = np.array([idx[x] for x in dev["unit"]])
    d = wrong if other is None else wrong - other
    num, den = np.bincount(u, d, len(units)), np.bincount(u, None, len(units))
    rng = np.random.default_rng(seed)
    pick = rng.integers(0, len(units), (n, len(units)))
    stat = num[pick].sum(1) / den[pick].sum(1)
    return round(float(d.mean()), 4), [round(float(v), 4) for v in np.percentile(stat, [2.5, 97.5])]


def report(dev, reads, vs=None):
    rows = {}
    scrolls = sorted(set(dev["scroll"]))
    rival = errors(dev, vs["answers"]) if vs else None
    for name, r in reads.items():
        w = errors(dev, r["answers"])
        row = {"all": boot(dev, w)}
        for s in scrolls:
            m = np.array([x == s for x in dev["scroll"]])
            row[s] = round(float(w[m].mean()), 4)
        if rival is not None:
            row["vs"] = boot(dev, w, rival)
        rows[name] = row
    return {"n": len(dev["ids"]), "per_scroll_n": {s: dev["scroll"].count(s) for s in scrolls}, "rows": rows,
            "note": "Development scores; not a test. Model output, not a reading."}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read", help="the classifier's answers on a crop file")
    r.add_argument("dev")
    r.add_argument("--runs", required=True, help="our run folders, comma-separated")
    r.add_argument("--device", default="cpu")
    r.add_argument("--out", required=True)
    p = sub.add_parser("report", help="error per scroll, with intervals over units")
    p.add_argument("dev")
    p.add_argument("reads", nargs="+")
    p.add_argument("--vs", help="a rival's read for paired differences")
    a = ap.parse_args(argv)
    if a.cmd == "read":
        dev = load_dev(a.dev)
        res = read_ours(dev, a.runs, a.device)
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False) + "\n", encoding="utf-8")
        print(a.out, round(float(errors(dev, res["answers"]).mean()), 4))
    else:
        dev = load_dev(a.dev)
        reads = {Path(p).stem: json.loads(Path(p).read_text(encoding="utf-8")) for p in a.reads}
        vs = json.loads(Path(a.vs).read_text(encoding="utf-8")) if a.vs else None
        print(json.dumps(report(dev, reads, vs), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
