"""simfarm_viz: look at a simfarm dataset before and after a big run. Synthetic data only.

- preview: render a few small items of each spec (group) and draw a contact sheet: one CT slice per item with its
  exact labels outlined, and the group's CT gray-value histogram.
- stats: distributions of sheet share, windings, pressed share and voxel size per group and split, read from the
  shard records (no array is opened), for the dataset card.
- hist: histograms of CT gray values (read from a seeded sample of rows), sheet share, windings, pressed share and the
  turn coordinate per group and split, as JSON and a PNG; with a reference volume (zarr) its gray-value histogram is
  overlaid and compared by the 1D Wasserstein distance and the Kolmogorov-Smirnov statistic.

  python -m kit simfarm preview SPEC [SPEC ...] OUT [--n 4] [--size 64]
  python -m kit simfarm hist DATASET [--group G] [--split S] [--ref VOLUME.zarr] [--path PATH] [--rows 2000]

A histogram distance to a real volume compares gray-value distributions only; it is not a realism test (no simulated
set passes the realism judge, kit.simcritic, yet) and says nothing about whether a model trained on the data reads a real scroll. Drawing needs numpy and Pillow.
"""
import json
import math
import time
from pathlib import Path

from . import simfarm as sf

FIELDS = ("sheet_share", "windings", "pressed_share")
BINS = {"sheet_share": (20, 0.0, 1.0), "pressed_share": (20, 0.0, 1.0), "turn": (40, None, None)}
COLORS = [(59, 111, 182), (224, 138, 46), (138, 85, 176), (200, 69, 60), (46, 156, 154), (201, 162, 39)]
BG, FG, GRID = (250, 248, 244), (36, 40, 43), (210, 206, 198)


def _np():
    import numpy as np
    return np


def _datasets(out, group=None):
    """[(group name or None, folder)] of a dataset, all groups or GROUP (a name or a list)."""
    if not sf.is_grouped(out):
        if group is not None:
            raise sf.FarmError(f"{out} has no groups; drop --group")
        return [(None, Path(out))]
    names = sf.group_names(out)
    want = names if group is None else ([group] if isinstance(group, str) else list(group))
    bad = [g for g in want if g not in names]
    if bad:
        raise sf.FarmError(f"no group {bad} in {out}; groups: {names}")
    return [(g, sf.group_dir(out, g)) for g in names if g in want]


def collect(out, group=None, split=None):
    """{(group, split): {field: [values]}} from the shard records: one value per row for sheet_share, windings and
    pressed_share (where the record has them), one per item for voxel_um. SPLIT keeps that split only."""
    res = {}
    for g, d in _datasets(out, group):
        man = sf.load_manifest(d)
        s = man["spec"]
        if s["kind"] == "scrolls":
            continue
        for rec in sf._records(d, man).values():
            per = {r["id"]: r for r in rec.get("per_item", [])}
            for r in rec["rows"]:
                ii = int(r.get("item_index", rec.get("index", 0)))
                sp = sf.split_of(s, ii) or "all"
                if split is not None and sp != split:
                    continue
                bucket = res.setdefault((g, sp), {})
                for k in FIELDS:
                    if k in r:
                        bucket.setdefault(k, []).append(float(r[k]))
            for iid, info in ([(rec["id"], rec)] if not per else per.items()):
                if "voxel_um" in info:
                    ii = int(info.get("index", rec.get("index", 0)))
                    sp = sf.split_of(s, ii) or "all"
                    if split is None or sp == split:
                        res.setdefault((g, sp), {}).setdefault("voxel_um", []).append(float(info["voxel_um"]))
    return res


def summarize(vals):
    np = _np()
    a = np.asarray(vals, np.float64)
    if not len(a):
        return {"n": 0}
    q = np.percentile(a, [5, 50, 95])
    return {"n": int(len(a)), "mean": round(float(a.mean()), 4), "p5": round(float(q[0]), 4),
            "p50": round(float(q[1]), 4), "p95": round(float(q[2]), 4)}


def stats(out, group=None, split=None):
    """Per group and split, the n, mean and 5th, 50th and 95th percentiles of sheet share, windings, pressed share and
    voxel size (from the records; no array is read)."""
    col = collect(out, group, split)
    rows = []
    for (g, sp), fields in sorted(col.items(), key=lambda x: (str(x[0][0]), x[0][1])):
        for k in FIELDS + ("voxel_um",):
            if k in fields:
                rows.append(dict({"group": g, "split": sp, "field": k}, **summarize(fields[k])))
    return {"tool": "kit.simfarm stats", "rows": rows}


def stats_table(st):
    """Markdown lines of a stats() result."""
    lines = ["| Group | Split | Field | n | Mean | 5th pct | Median | 95th pct |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in st["rows"]:
        lines.append(f"| {r['group'] or '-'} | {r['split']} | {r['field']} | {r['n']} | {r.get('mean', '')} | "
                     f"{r.get('p5', '')} | {r.get('p50', '')} | {r.get('p95', '')} |")
    return lines


# ------------------------------------------------------------------------------------------------------------ drawing
def _font(size):
    from PIL import ImageFont
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def hist_counts(vals, bins, lo=None, hi=None):
    np = _np()
    a = np.asarray(vals, np.float64)
    a = a[np.isfinite(a)]
    if lo is None:
        lo = float(a.min()) if len(a) else 0.0
    if hi is None:
        hi = float(a.max()) if len(a) else 1.0
    if hi <= lo:
        hi = lo + 1.0
    c, e = np.histogram(a, bins=int(bins), range=(lo, hi))
    return {"edges": [round(float(x), 6) for x in e], "counts": [int(x) for x in c], "n": int(len(a))}


def draw_panel(series, title, w=360, h=200):
    """A PIL image: each series {"label", "edges", "counts"} drawn as a normalized step outline in its own color."""
    from PIL import Image, ImageDraw
    np = _np()
    im = Image.new("RGB", (w, h), BG)
    dr = ImageDraw.Draw(im)
    f = _font(13)
    dr.text((8, 4), title, fill=FG, font=f)
    x0, y0, x1, y1 = 34, 24, w - 8, h - 22
    dr.rectangle([x0, y0, x1, y1], outline=GRID)
    los = [s["edges"][0] for s in series if s["counts"]]
    his = [s["edges"][-1] for s in series if s["counts"]]
    if not los:
        dr.text((x0 + 8, y0 + 8), "no data", fill=FG, font=f)
        return im
    lo, hi = min(los), max(his)
    dr.text((x0, y1 + 4), f"{lo:g}", fill=FG, font=f)
    dr.text((x1 - 40, y1 + 4), f"{hi:g}", fill=FG, font=f)
    for k, s in enumerate(series):
        c = np.asarray(s["counts"], np.float64)
        if c.sum() <= 0:
            continue
        p = c / c.max()
        e = np.asarray(s["edges"], np.float64)
        pts = []
        for i in range(len(c)):
            xa = x0 + (e[i] - lo) / (hi - lo) * (x1 - x0)
            xb = x0 + (e[i + 1] - lo) / (hi - lo) * (x1 - x0)
            y = y1 - p[i] * (y1 - y0 - 4)
            pts += [(xa, y), (xb, y)]
        color = COLORS[k % len(COLORS)]
        dr.line([(pts[0][0], y1)] + pts + [(pts[-1][0], y1)], fill=color, width=2)
        dr.text((x1 - 150, y0 + 4 + 15 * k), str(s.get("label", ""))[:22], fill=color, font=f)
    return im


def grid_image(panels, cols, title=None):
    from PIL import Image, ImageDraw
    if not panels:
        panels = [Image.new("RGB", (200, 80), BG)]
    w = max(p.width for p in panels)
    h = max(p.height for p in panels)
    rows = math.ceil(len(panels) / cols)
    head = 30 if title else 0
    im = Image.new("RGB", (cols * w + (cols + 1) * 8, rows * h + (rows + 1) * 8 + head), BG)
    if title:
        ImageDraw.Draw(im).text((10, 8), title, fill=FG, font=_font(16))
    for i, p in enumerate(panels):
        r, c = divmod(i, cols)
        im.paste(p, (8 + c * (w + 8), head + 8 + r * (h + 8)))
    return im


def stats_png(out, path, group=None, split=None):
    """A small PNG of the stats fields' histograms, one series per group and split. Returns the path, or None
    without Pillow."""
    try:
        import PIL  # noqa: F401
    except ImportError:
        return None
    col = collect(out, group, split)
    panels = []
    for k in FIELDS:
        series = []
        for (g, sp), fields in sorted(col.items(), key=lambda x: (str(x[0][0]), x[0][1])):
            if k in fields:
                b = BINS.get(k, (20, None, None))
                lo, hi = (b[1], b[2]) if k != "windings" else (-0.5, max(fields[k]) + 0.5)
                n = b[0] if k != "windings" else int(max(fields[k])) + 1
                series.append(dict(hist_counts(fields[k], n, lo, hi), label=f"{g or 'all'} {sp}"))
        panels.append(draw_panel(series, k))
    grid_image(panels, 3).save(path, optimize=True)
    return str(path)


# ------------------------------------------------------------------------------------------------------------ hist
def _gray_values(ds, rows, key, seed):
    """Gray values of up to ROWS rows of a Patches dataset, chosen by a seeded draw."""
    np = _np()
    n = len(ds)
    if n == 0:
        return np.zeros(0, np.uint8)
    pick = np.sort(np.random.default_rng([int(seed), 41]).choice(n, size=min(n, int(rows)), replace=False))
    parts = []
    for i in pick:
        r = ds[int(i)]
        if key in r:
            parts.append(np.asarray(r[key]).ravel())
    return np.concatenate(parts) if parts else np.zeros(0, np.uint8)


def ref_gray(path, blocks=8, size=64, seed=0):
    """Gray values of a reference volume: SIZE^3 blocks at seeded positions of a zarr array (a group's level "0", or
    the array itself), as uint8 (other dtypes scaled by the sample's 0.1 and 99.9 percentiles, and said so)."""
    import zarr
    np = _np()
    z = zarr.open(str(path), mode="r")
    if hasattr(z, "array_keys"):
        keys = list(z.array_keys())
        if not keys:
            raise sf.FarmError(f"{path}: a zarr group with no arrays")
        z = z["0"] if "0" in keys else z[sorted(keys)[0]]
    if z.ndim != 3:
        raise sf.FarmError(f"{path}: a 3D volume is needed, this array has {z.ndim} dimensions")
    rng = np.random.default_rng([int(seed), 43])
    parts = []
    for _ in range(int(blocks)):
        o = [int(rng.integers(0, max(1, z.shape[a] - size + 1))) for a in range(3)]
        parts.append(np.asarray(z[o[0]:o[0] + size, o[1]:o[1] + size, o[2]:o[2] + size]).ravel())
    v = np.concatenate(parts)
    note = None
    if v.dtype != np.uint8:
        lo, hi = np.percentile(v, [0.1, 99.9])
        v = np.clip((v.astype(np.float64) - lo) / max(hi - lo, 1e-12) * 255, 0, 255).astype(np.uint8)
        note = f"scaled from {z.dtype} by the sample's 0.1 to 99.9 percentiles ({lo:g} to {hi:g})"
    return v, note


def gray_distance(a, b):
    """1D Wasserstein distance (in gray levels) and the Kolmogorov-Smirnov statistic between two uint8 samples."""
    np = _np()
    ca = np.cumsum(np.bincount(np.asarray(a, np.int64), minlength=256)[:256]).astype(np.float64)
    cb = np.cumsum(np.bincount(np.asarray(b, np.int64), minlength=256)[:256]).astype(np.float64)
    ca /= max(ca[-1], 1.0)
    cb /= max(cb[-1], 1.0)
    d = np.abs(ca - cb)
    return {"wasserstein_gray_levels": round(float(d.sum()), 4), "ks": round(float(d.max()), 4)}


def gray_panel(out, path, rows=200, seed=0):
    """The dataset card's gray-value panel: `hist`'s CT gray-value histogram (a seeded sample of ROWS rows per group
    and split) as a one-panel PNG at PATH, and a table of each series' rows, mean and 1st, 50th and 99th
    percentiles. Returns (path or None without Pillow, table lines), or (None, []) when no row holds a CT."""
    np = _np()
    series, table = [], []
    for g, d in _datasets(out):
        s = sf.load_manifest(d)["spec"]
        if s["kind"] == "scrolls":
            continue
        key = "ct" if s["kind"] == "patches" else "image"
        for sp in (sorted(s["split"]) if s.get("split") else [None]):
            ds = sf.Patches(d, split=sp)
            v = _gray_values(ds, rows, key, seed)
            if not len(v):
                continue
            label = f"{g or 'all'} {sp or 'all'}"
            series.append(dict(hist_counts(v, 64, 0, 256), label=label))
            q = np.percentile(v, [1, 50, 99])
            table.append(f"| {g or 'all'} | {sp or 'all'} | {min(len(ds), int(rows))} | {float(v.mean()):.1f} | "
                         f"{q[0]:g} | {q[1]:g} | {q[2]:g} |")
    if not series:
        return None, []
    lines = ["| Group | Split | Rows sampled | Mean | 1st pct | Median | 99th pct |", "| --- | --- | --- | --- | --- | --- | --- |"]
    lines += table
    try:
        grid_image([draw_panel(series, "CT gray values")], 1, "gray values (synthetic)").save(path, optimize=True)
    except ImportError:
        return None, lines
    return str(path), lines


def hist(out, group=None, split=None, ref=None, path=None, rows=2000, seed=0):
    """Histograms per group and split: CT gray values (a seeded sample of ROWS rows), sheet share, windings, pressed
    share and the turn coordinate (where the dataset holds `turn`). Writes JSON and a PNG beside PATH (default
    OUT/hist.json and OUT/hist.png). REF: a zarr volume whose gray-value histogram is overlaid and compared."""
    np = _np()
    t0 = time.time()
    res = {"tool": "kit.simfarm hist", "out": str(out), "groups": []}
    refv, note = (ref_gray(ref) if ref else (None, None))
    gray_series, turn_series = [], []
    col = collect(out, group, split)
    for g, d in _datasets(out, group):
        man = sf.load_manifest(d)
        s = man["spec"]
        if s["kind"] == "scrolls":
            continue
        splits = sorted(s["split"]) if s.get("split") and split is None else [split]
        for sp in splits:
            ds = sf.Patches(d, split=sp)
            key = "ct" if s["kind"] == "patches" else "image"
            v = _gray_values(ds, rows, key, seed)
            entry = {"group": g, "split": sp or "all", "rows": len(ds),
                     "gray": hist_counts(v, 64, 0, 256) if len(v) else None}
            if len(v) and refv is not None:
                entry["vs_ref"] = gray_distance(v, refv)
            tv = _gray_values(ds, rows, "turn", seed) if len(ds) and "turn" in ds[0] else np.zeros(0)
            tv = tv[np.isfinite(tv)] if len(tv) else tv
            if len(tv):
                entry["turn"] = hist_counts(tv, 40)
                turn_series.append(dict(entry["turn"], label=f"{g or 'all'} {sp or 'all'}"))
            fields = col.get((g, sp or "all"), {})
            for k in FIELDS:
                if k in fields:
                    b = BINS.get(k, (20, None, None))
                    entry[k] = (hist_counts(fields[k], b[0], b[1], b[2]) if k != "windings" else
                                hist_counts(fields[k], int(max(fields[k])) + 1, -0.5, max(fields[k]) + 0.5))
            res["groups"].append(entry)
            if entry["gray"]:
                gray_series.append(dict(entry["gray"], label=f"{g or 'all'} {sp or 'all'}"))
    if refv is not None:
        res["ref"] = {"path": str(ref), "samples": int(len(refv)), "gray": hist_counts(refv, 64, 0, 256),
                      "note": note or "uint8 as stored"}
        gray_series.append(dict(res["ref"]["gray"], label="reference"))
    res["seconds"] = round(time.time() - t0, 1)
    res["note"] = ("Histograms of synthetic data. A distance to a reference compares gray-value distributions only; "
                   "it is not a realism test, and no simulated set passes the realism judge (kit.simcritic) yet.")
    path = Path(path) if path else Path(out) / "hist.json"
    path.write_text(json.dumps(res, indent=1) + "\n")
    try:
        panels = [draw_panel(gray_series, "CT gray values")]
        for k in FIELDS:
            ser = [dict(e[k], label=f"{e['group'] or 'all'} {e['split']}") for e in res["groups"] if k in e]
            panels.append(draw_panel(ser, k))
        if turn_series:
            panels.append(draw_panel(turn_series, "turn coordinate"))
        png = path.with_suffix(".png")
        grid_image(panels, 3, "simfarm histograms (synthetic)").save(png, optimize=True)
        res["png"] = str(png)
    except ImportError:
        res["png"] = None
    return res


# ------------------------------------------------------------------------------------------------------------ preview
def _preview_spec(s, n, size):
    """S cut down to N items of one small patch (or one tile) each; the scrolls kind previews as patches."""
    p = sf._canon(s)
    p["items"] = int(n)
    p["pack"], p["plan"] = 1, "list"
    if p["kind"] == "hardcases":
        p["hardcases"]["per_item"] = 1
        return p
    p["kind"] = "patches"
    sz = [min(int(size), int(v)) for v in p["patch"]["size"]] if s["kind"] == "patches" else [int(size)] * 3
    p["patch"].update(size=sz, per_item=1, group=1, noink_twin=False)
    return p


def _overlay(gray, lab):
    """RGB: GRAY with the borders between label values drawn in color."""
    np = _np()
    g = np.asarray(gray, np.float64)
    lo, hi = np.percentile(g, [1, 99.5])
    g = np.clip((g - lo) / max(hi - lo, 1e-9), 0, 1)
    rgb = (np.stack([g] * 3, -1) * 255).astype(np.uint8)
    lab = np.asarray(lab)
    edge = np.zeros(lab.shape, bool)
    edge[1:, :] |= lab[1:, :] != lab[:-1, :]
    edge[:, 1:] |= lab[:, 1:] != lab[:, :-1]
    top = lab.copy()                                  # the highest label a border pixel touches, above or to the left
    top[1:, :] = np.maximum(top[1:, :], lab[:-1, :])
    top[:, 1:] = np.maximum(top[:, 1:], lab[:, :-1])
    pal = np.array(COLORS, np.uint8)
    idx = top % len(COLORS)
    rgb[edge] = pal[idx[edge]]
    return rgb


def preview(specs, out, n=4, size=64, progress=None):
    """Render N small items of each spec in SPECS (as plan takes them) and write OUT/preview.png (one row per group:
    a CT slice per item with its exact labels outlined, then the group's CT gray-value histogram) and
    OUT/preview.json. Nothing is planned; the full specs are untouched."""
    from PIL import Image
    np = _np()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    groups = sf.expand_specs(specs)
    tiles, doc = [], {"tool": "kit.simfarm preview", "n": int(n), "size": int(size), "groups": []}
    cell = 160
    for name, sp in groups:
        s = sf.load_spec(sp)
        p = _preview_spec(s, n, size)
        t0 = time.time()
        row, grays, items = [], [], []
        for i in range(int(n)):
            it = {"id": sf.item_id(i), "index": i, "over": sf.draw(p, i) if p["kind"] != "hardcases" else {}}
            arrays, rec = sf.render_item(p, it, progress)
            if p["kind"] == "hardcases":
                img, lab = arrays["image"][0], arrays["sheet_id"][0]
            else:
                ct, lab3 = arrays["ct"][0], arrays["labels"][0]
                z = ct.shape[0] // 2
                img, lab = ct[z], lab3[z]
            grays.append(np.asarray(img).ravel())
            row.append(Image.fromarray(_overlay(img, lab)).resize((cell, cell), Image.NEAREST))
            items.append({"index": i, "over": it["over"],
                          "sheet_share": round(float((np.asarray(lab) > 0).mean()), 4)})
        h = draw_panel([dict(hist_counts(np.concatenate(grays), 32, 0, 256), label=name)], "CT gray values",
                       w=cell * 2, h=cell)
        tiles.append((name, row, h))
        doc["groups"].append({"group": name, "kind": s["kind"], "previewed_as": p["kind"], "items": items,
                              "seconds": round(time.time() - t0, 1)})
    from PIL import ImageDraw
    head, lw = 22, 8
    W = lw + int(n) * (cell + lw) + 2 * cell + lw
    H = len(tiles) * (cell + head + lw) + lw
    im = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(im)
    f = _font(14)
    for r, (name, row, h) in enumerate(tiles):
        y = lw + r * (cell + head + lw)
        dr.text((lw, y), f"{name} (synthetic)", fill=FG, font=f)
        for c, t in enumerate(row):
            im.paste(t, (lw + c * (cell + lw), y + head))
        im.paste(h, (lw + int(n) * (cell + lw), y + head))
    im.save(out / "preview.png", optimize=True)
    doc["png"] = str(out / "preview.png")
    (out / "preview.json").write_text(json.dumps(doc, indent=1) + "\n")
    return doc
