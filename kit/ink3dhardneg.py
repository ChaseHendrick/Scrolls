"""ink3dhardneg: how often does a 3D ink model fire on non-ink look-alikes? A false-alarm check on a public hard-negative set.

The set is "Hard negatives for 9 um ink models" (https://huggingface.co/datasets/john6383/vesuvius-hard-negatives,
datasheet https://github.com/mg255/vesuvius-inclusion-test/tree/main/dataset, CC BY-NC 4.0, read 1 Dec 2026): places
where the public 2D ink model Reader v3 marked ink on scroll surfaces where its authors judged there is none (cracks
and gaps, plain papyrus, a neighbouring layer, bright inclusions), plus positive marks on published text. Each case
has its mesh nodes (a small tifxyz), the mark as a mask on the surface render, its volume and voxel size.

This tool turns those cases into 3D crops and scores a 3D model on them:

- `boxes`: for every negative and positive case, a CT box of 256 voxels a side centred on the mark (2.2 to 2.4 mm,
  inside the prize's 2.5 mm crop) in the case's open-data volume, each checked with kit.ink3dreserve; a case whose box
  is not OK is left out and listed. Cases the authors set aside are never used.
- `cut`: the CT of every box from the open-data bucket, so you can run your model on it.
- `score`: your model's prediction on each box, read in a thin slab along the case's surface; per case, the AUC of
  the slab map inside the mark against the rest of the case's crop (mark_auc: 0.5 means no special response there).
  The summary gives the false-alarm rate (negatives with mark_auc at or above 0.7), the hit rate on positives, and
  the AUC that separates positives from negatives by mark_auc, overall, by cause and by the set's own dev and test
  split.
- `baseline`: the same numbers from the Reader v3 maps shipped with the set (2D, on the render). They are biased:
  the negatives were chosen as Reader v3's strongest marks.

Not ground truth: the negatives are one team's judgement ("nobody reported text there"), and the positives are
published text that many public models trained on. A model's numbers here are model output, never a reading.

CLI (python -m kit.ink3dhardneg ...):

  boxes ROOT [--edge 256] [--margin-mm 3] [--out BOXES.json] [--json]
  cut ROOT OUT [--edge 256]                         CT boxes from the open-data bucket (network)
  score ROOT PREDS [--edge 256] [--half 2] [--out OUT.json] [--json]
  baseline ROOT [--out OUT.json] [--json]

ROOT is the unpacked `hard-negatives-v1` folder. Needs numpy and tifffile.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

SCHEMA = "ink3dhardneg/1"
DATASET = "https://huggingface.co/datasets/john6383/vesuvius-hard-negatives"
DATASHEET = "https://github.com/mg255/vesuvius-inclusion-test/tree/main/dataset"
OPEN_DATA = "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com"
EDGE = 256
RENDER_PX_PER_NODE = 20
FIRE = 0.7          # a case "fires" when its mark_auc is at or above this
HALF = 2.0
STEP = 0.5


class HardNegError(ValueError):
    pass


def _np():
    import numpy
    return numpy


def _tif(path):
    import tifffile
    return tifffile.imread(str(path))


# ---------------------------------------------------------------- cases

def check_sums(root):
    """Check the set's SHA256SUMS (in ROOT or its parent, paths relative to the parent). Returns the number of
    files checked; HardNegError on a mismatch or a missing file."""
    root = Path(root)
    for sums in (root / "SHA256SUMS", root.parent / "SHA256SUMS"):
        if sums.exists():
            break
    else:
        raise HardNegError(f"no SHA256SUMS in {root} or its parent; download it with the set")
    n = 0
    for line in sums.read_text().splitlines():
        if not line.strip():
            continue
        digest, rel = line.split(None, 1)
        rel = rel.lstrip("*").strip()
        p = sums.parent / rel
        if not p.exists():
            if rel.endswith(".tar"):
                continue
            raise HardNegError(f"{rel}: listed in SHA256SUMS but missing")
        if hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            raise HardNegError(f"{rel}: SHA-256 differs from SHA256SUMS")
        n += 1
    return n


def load_cases(root):
    """Every case of the set: a dict per case with its case.json fields and folder. Set-aside cases are kept here
    with kind 'set_aside' and dropped by boxes()."""
    root = Path(root)
    out = []
    for f in sorted(root.glob("*/case.json")):
        d = json.loads(f.read_text())
        d["_dir"] = str(f.parent)
        out.append(d)
    if not out:
        raise HardNegError(f"{root}: no */case.json; unpack hard-negatives-v1.tar and pass its folder")
    return out


def volume_id(case):
    """The 14-digit volume id from the case's volume path."""
    import re
    m = re.search(r"(\d{14})", str(case.get("volume", "")))
    if not m:
        raise HardNegError(f"{case.get('id')}: no volume id in {case.get('volume')!r}")
    return m.group(1)


def boxes(root, edge=EDGE, margin_mm=3.0):
    """(kept, dropped): kept is a list of {id, kind, split, cause, volume, voxel_um, origin, edge, reserve}; dropped
    lists set-aside cases and boxes that kit.ink3dreserve does not pass, with the reason."""
    from kit import ink3dreserve
    kept, dropped = [], []
    for c in load_cases(root):
        if c.get("kind") not in ("negative", "positive"):
            dropped.append({"id": c.get("id"), "why": f"kind {c.get('kind')!r} (set aside by the authors)"})
            continue
        x, y, z = (int(round(v)) for v in c["mark_centre_xyz_voxel"])
        o = [z - edge // 2, y - edge // 2, x - edge // 2]
        box = tuple((a, a + edge) for a in o)
        v = ink3dreserve.check(c["volume"], box, voxel_um=c.get("voxel_um"), margin_mm=margin_mm)
        row = {"id": c["id"], "kind": c["kind"], "split": c.get("split"),
               "cause": (c.get("cause") or {}).get("code"), "scroll": c.get("scroll"), "volume": volume_id(c),
               "voxel_um": c.get("voxel_um"), "origin": o, "edge": edge, "reserve": v["verdict"]}
        if v["verdict"] != ink3dreserve.OK or min(o) < 0:
            dropped.append({"id": c["id"], "why": f"{v['verdict']}: {v['reason']}" if v["verdict"] != "OK"
                            else "box starts below 0"})
            continue
        kept.append(row)
    return kept, dropped


def case_mesh_and_mark(case):
    """The case's mesh nodes (xyz, valid) and, on the mesh's render grid (20 px per node), the mark and the crop
    (the render area the case covers)."""
    np = _np()
    d = Path(case["_dir"])
    xyz = np.stack([_tif(d / "surface.tifxyz" / f"{c}.tif") for c in "xyz"], -1).astype(np.float64)
    valid = np.isfinite(xyz).all(-1) & (xyz > 0).all(-1)
    r0, c0 = case["surface"]["node_window_rc"][:2]
    k = int(case["surface"].get("render_px_per_node", RENDER_PX_PER_NODE))
    H, W = valid.shape
    mark = np.zeros((H * k, W * k), np.uint8)
    crop = np.zeros_like(mark)
    y, x, h, w = case["crop_render_px_yxhw"]
    oy, ox = y - r0 * k, x - c0 * k
    m = _tif(d / "mark.tif") > 0
    ys, xs = slice(max(oy, 0), min(oy + h, H * k)), slice(max(ox, 0), min(ox + w, W * k))
    my, mx = slice(ys.start - oy, ys.stop - oy), slice(xs.start - ox, xs.stop - ox)
    mark[ys, xs] = m[my, mx]
    crop[ys, xs] = 1
    return xyz, valid, mark, crop, k


def mark_auc(pred, origin, case, half=HALF, step=STEP):
    """AUC of the slab-max map inside the case's mark against the rest of its crop, read along the case's surface;
    plus how many pixels were read. None when the box misses the mark or the crop."""
    np = _np()
    from kit import ink3dcrop as C
    xyz, valid, mark, crop, k = case_mesh_and_mark(case)
    win = (0, valid.shape[0], 0, valid.shape[1])
    g = C.scoring_grid(xyz, valid, win, mark.shape, k)
    ok = g["ok"]
    reader = C.Reader(pred, origin)
    vals = C.reduce_rows(C.depth_stack(reader, g["zyx"][ok], g["nrm"][ok], np.arange(-half, half + 1e-9, step)))
    lr, lc = g["lr"][ok], g["lc"][ok]
    inmark = mark[lr, lc] > 0
    incrop = crop[lr, lc] > 0
    read = np.isfinite(vals) & incrop
    a = C._auc(vals[read & inmark], vals[read & ~inmark])
    return {"mark_auc": a, "mark_px": int((read & inmark).sum()), "rest_px": int((read & ~inmark).sum()),
            "mark_cover": round(float((read & inmark).sum() / max(int((incrop & inmark).sum()), 1)), 4)}


def summarize(rows, fire=FIRE):
    """The false-alarm summary over per-case rows with kind, split, cause and mark_auc."""
    from kit import ink3dcrop as C

    def block(rs):
        neg = [r["mark_auc"] for r in rs if r["kind"] == "negative" and r.get("mark_auc") is not None]
        pos = [r["mark_auc"] for r in rs if r["kind"] == "positive" and r.get("mark_auc") is not None]
        return {"negatives": len(neg), "positives": len(pos),
                "false_alarm_rate": round(sum(v >= fire for v in neg) / len(neg), 4) if neg else None,
                "hit_rate": round(sum(v >= fire for v in pos) / len(pos), 4) if pos else None,
                "mean_mark_auc_neg": round(sum(neg) / len(neg), 4) if neg else None,
                "mean_mark_auc_pos": round(sum(pos) / len(pos), 4) if pos else None,
                "separation_auc": C._auc(pos, neg) if pos and neg else None}

    out = {"fire": fire, "all": block(rows), "by_split": {}, "by_cause": {}}
    for s in sorted({r.get("split") for r in rows if r.get("split")}):
        out["by_split"][s] = block([r for r in rows if r.get("split") == s])
    for cz in sorted({r.get("cause") for r in rows if r["kind"] == "negative" and r.get("cause")}):
        out["by_cause"][cz] = block([r for r in rows if r["kind"] == "negative" and r.get("cause") == cz])
    out["unscored"] = [r["id"] for r in rows if r.get("mark_auc") is None]
    return out


def score(root, preds, edge=EDGE, half=HALF):
    """Per-case rows and the summary for a folder of predictions PREDS/<case id>.npy (z, y, x) over each box."""
    np = _np()
    cases = {c["id"]: c for c in load_cases(root)}
    kept, dropped = boxes(root, edge)
    rows = []
    for b in kept:
        p = Path(preds) / f"{b['id']}.npy"
        row = dict(b)
        if not p.exists():
            row.update(mark_auc=None, why="no prediction file")
            rows.append(row)
            continue
        pred = np.load(p, mmap_mode="r")
        if tuple(pred.shape) != (edge,) * 3:
            raise HardNegError(f"{p}: shape {tuple(pred.shape)}, want {(edge,) * 3}")
        row.update(mark_auc(pred, b["origin"], cases[b["id"]], half=half))
        rows.append(row)
    return {"schema": SCHEMA, "dataset": DATASET, "cases": rows, "dropped": dropped, "summary": summarize(rows),
            "claim": "Model output on a judged look-alike set; the negatives are not ground truth"}


def baseline(root):
    """The summary from the set's own Reader v3 maps (2D, on the render), the side of each case: mark against the
    rest of the crop. Biased: the negatives were picked as Reader v3's strongest marks."""
    np = _np()
    from kit import ink3dcrop as C
    kept, dropped = boxes(root)
    cases = {c["id"]: c for c in load_cases(root)}
    rows = []
    for b in kept:
        c = cases[b["id"]]
        d = Path(c["_dir"])
        side = c.get("side_of_case", "f")
        m = _tif(d / f"v3_{side}.tif").astype(np.float64)
        mk = _tif(d / "mark.tif") > 0
        rows.append(dict(b, mark_auc=C._auc(m[mk], m[~mk])))
    return {"schema": SCHEMA, "model": "Reader v3 (domenicor046/reader-v3), 2D maps shipped with the set",
            "cases": rows, "dropped": dropped, "summary": summarize(rows),
            "claim": "Model output; selection-biased (negatives were chosen as this model's strongest marks)"}


def cut(root, out, edge=EDGE):
    """Read every kept box's CT from the open-data bucket into OUT/<case id>.npy (uint8). Returns the ids."""
    np = _np()
    from kit.vc3d_region import Volume
    cases = {c["id"]: c for c in load_cases(root)}
    kept, _ = boxes(root, edge)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    vols = {}
    done = []
    for b in kept:
        dst = out / f"{b['id']}.npy"
        if dst.exists():
            done.append(b["id"])
            continue
        url = f"{OPEN_DATA}/{cases[b['id']]['volume']}"
        if url not in vols:
            vols[url] = Volume(url)
        a = vols[url].read(0, [[o, o + edge] for o in b["origin"]])
        tmp = out / f"{b['id']}.partial.npy"
        np.save(tmp, a)
        tmp.replace(dst)
        done.append(b["id"])
        print(f"PROGRESS {len(done)}/{len(kept)} {b['id']}", flush=True)
    return done


# ---------------------------------------------------------------- CLI

def _emit(doc, out, as_json):
    if out:
        Path(out).write_text(json.dumps(doc, indent=1) + "\n")
    if as_json:
        print(json.dumps(doc, indent=1))
    elif "summary" in doc:
        s = doc["summary"]
        a = s["all"]
        print(f"false alarms {a['false_alarm_rate']} of {a['negatives']} negatives, hits {a['hit_rate']} of "
              f"{a['positives']} positives, separation AUC {a['separation_auc']} (mark_auc >= {s['fire']} fires)")
        for k, b in s["by_cause"].items():
            print(f"  cause {k}: false alarms {b['false_alarm_rate']} of {b['negatives']}")
        for k, b in s["by_split"].items():
            print(f"  split {k}: false alarms {b['false_alarm_rate']}, hits {b['hit_rate']}, "
                  f"separation {b['separation_auc']}")
        if s["unscored"]:
            print(f"  unscored: {len(s['unscored'])} cases")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.ink3dhardneg", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("boxes", help="a CT box per case, checked against the prize's reserved regions")
    p.add_argument("root", help="the unpacked hard-negatives-v1 folder")
    p.add_argument("--edge", type=int, default=EDGE)
    p.add_argument("--margin-mm", type=float, default=3.0)
    p.add_argument("--out", help="write the boxes as a kit.ink3dreserve manifest")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("cut", help="read each box's CT from the open-data bucket")
    p.add_argument("root")
    p.add_argument("out")
    p.add_argument("--edge", type=int, default=EDGE)
    p = sub.add_parser("score", help="score a folder of predictions, one per case")
    p.add_argument("root")
    p.add_argument("preds", help="folder of <case id>.npy predictions over each box")
    p.add_argument("--edge", type=int, default=EDGE)
    p.add_argument("--half", type=float, default=HALF)
    p.add_argument("--out")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("baseline", help="the same numbers from the set's Reader v3 maps")
    p.add_argument("root")
    p.add_argument("--out")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "boxes":
            kept, dropped = boxes(a.root, a.edge, a.margin_mm)
            man = {"schema": SCHEMA, "dataset": DATASET,
                   "crops": [{"id": b["id"], "volume": b["volume"], "voxel_um": b["voxel_um"],
                              "z": [b["origin"][0], b["origin"][0] + b["edge"]],
                              "y": [b["origin"][1], b["origin"][1] + b["edge"]],
                              "x": [b["origin"][2], b["origin"][2] + b["edge"]],
                              "kind": b["kind"], "split": b["split"], "cause": b["cause"]} for b in kept],
                   "dropped": dropped}
            if a.out:
                Path(a.out).write_text(json.dumps(man, indent=1) + "\n")
            if a.json:
                print(json.dumps(man, indent=1))
            else:
                print(f"{len(kept)} boxes kept ({sum(b['kind'] == 'negative' for b in kept)} negatives, "
                      f"{sum(b['kind'] == 'positive' for b in kept)} positives), {len(dropped)} dropped")
                for d in dropped:
                    print(f"  dropped {d['id']}: {d['why']}")
            return 0
        if a.cmd == "cut":
            ids = cut(a.root, a.out, a.edge)
            print(f"{len(ids)} CT boxes in {a.out}")
            return 0
        if a.cmd == "score":
            _emit(score(a.root, a.preds, a.edge, a.half), a.out, a.json)
            return 0
        if a.cmd == "baseline":
            _emit(baseline(a.root), a.out, a.json)
            return 0
    except HardNegError as exc:
        print(f"ink3dhardneg: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
