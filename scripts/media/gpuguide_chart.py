#!/usr/bin/env python3
"""The rented GPU guide's six charts as SVG drawings, from measured numbers, each with a sidecar JSON.

Reads DATA.json (docs/compute/rented-gpus/data.json: seconds per patch, per training step and per lasagna run, measured
on Hugging Face Jobs and Modal in October 2026) and writes into OUT_DIR maps-speed.svg, batch-size.svg,
s3-vs-local.svg, training.svg, lasagna-small.svg and splitting.svg, the charts of docs/compute/rented-gpus.md. The
splitting chart is arithmetic on the measured numbers (whole minutes billed per job). SVG drawings with no raster in
them, in the palette of docs/media/label-snap-within1.svg, dark mode through prefers-color-scheme. Standard library
only.

  python scripts/media/gpuguide_chart.py docs/compute/rented-gpus/data.json docs/compute/rented-gpus
"""

import argparse
import datetime
import hashlib
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import common  # noqa: E402

SCRIPTS = ("common.py", "gpuguide_chart.py")
STYLE = ("svg{font-family:system-ui,-apple-system,'Segoe UI',sans-serif}.bg{fill:#fcfcfb}.t1{fill:#0b0b0b}"
         ".t2{fill:#52514e}.grid{stroke:#e4e3df}.axis{stroke:#9c9a94}.s0{fill:#2a78d6}.s1{fill:#eb6834}"
         ".l0{stroke:#2a78d6;fill:none;stroke-width:2.5}.l1{stroke:#eb6834;fill:none;stroke-width:2.5}"
         "@media (prefers-color-scheme:dark){.bg{fill:#1a1a19}.t1{fill:#f0efec}.t2{fill:#c3c2b7}"
         ".grid{stroke:#383835}.axis{stroke:#6b6a64}.s0{fill:#3987e5}.s1{fill:#d95926}"
         ".l0{stroke:#3987e5}.l1{stroke:#d95926}}")
W = 960


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def head(h, title, subtitle):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" role="img" '
            f'aria-label="{esc(title)}">', f"<title>{esc(title)}</title>", f"<style>{STYLE}</style>",
            f'<rect class="bg" width="{W}" height="{h}" rx="12"/>',
            f'<text class="t1" x="32" y="44" font-size="20" font-weight="650">{esc(title)}</text>',
            f'<text class="t2" x="32" y="68" font-size="13">{esc(subtitle)}</text>']


def hbars(title, subtitle, rows, series, unit, fmt, note, xmax):
    """Horizontal bars: one group per row, one bar per series (key, legend, class)."""
    bh, gap = 22, 14
    group = bh * len(series) + gap
    top = 96 + (26 if len(series) > 1 else 0)
    h = top + group * len(rows) + 70
    out = head(h, title, subtitle)
    if len(series) > 1:
        lx = 32
        for _, legend, cls in series:
            out.append(f'<rect class="{cls}" x="{lx}" y="90" width="12" height="12" rx="3"/>')
            out.append(f'<text class="t2" x="{lx + 18}" y="101" font-size="12.5">{esc(legend)}</text>')
            lx += 40 + 7.2 * len(legend)
    x0, x1 = 210, W - 120

    def X(v):
        return x0 + (x1 - x0) * v / xmax
    base = top + group * len(rows) - gap
    for k in range(5):
        v = xmax * k / 4
        out.append(f'<line class="grid" x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{top - 6}" y2="{base + 4}"/>')
        out.append(f'<text class="t2" x="{X(v):.1f}" y="{base + 22}" font-size="11.5" '
                   f'text-anchor="middle">{esc(fmt(v))}</text>')
    out.append(f'<text class="t2" x="{(x0 + x1) / 2:.1f}" y="{base + 42}" font-size="12" '
               f'text-anchor="middle">{esc(unit)}</text>')
    for i, r in enumerate(rows):
        y = top + i * group
        out.append(f'<text class="t1" x="{x0 - 12}" y="{y + bh * len(series) / 2 + 5:.1f}" font-size="13" '
                   f'text-anchor="end">{esc(r["label"])}</text>')
        for j, (key, legend, cls) in enumerate(series):
            v = r[key]
            yy = y + j * bh
            tip = f'{r["label"]}, {legend}: {fmt(v)} {unit}'
            out.append(f'<rect class="{cls}" x="{x0}" y="{yy + 2}" width="{X(v) - x0:.1f}" height="{bh - 4}" '
                       f'rx="4"><title>{esc(tip)}</title></rect>')
            extra = f' ({r["note"]})' if "note" in r and j == 0 else ""
            out.append(f'<text class="t1" x="{X(v) + 8:.1f}" y="{yy + bh / 2 + 5:.1f}" '
                       f'font-size="12">{esc(fmt(v) + extra)}</text>')
    out.append(f'<text class="t2" x="32" y="{h - 16}" font-size="11.5">{esc(note)}</text>')
    out.append("</svg>")
    return h, "\n".join(out) + "\n"


def maps_speed(d):
    m = d["maps_speed"]
    rows = [{"label": r["label"], "min": r["s_per_patch"] * m["patches"] / 60,
             "note": f'{r["s_per_patch"]} s per patch'} for r in m["rows"]]
    return hbars("Minutes of GPU loop for a 20,000-patch m7 surface map",
                 "vesuvius.predict, scrollprize/surface_m7_nnunet, batch 4, no TTA, input on local disk",
                 rows, [("min", "minutes", "s0")], "minutes (lower is faster)", lambda v: f"{v:.0f}",
                 "Measured seconds per patch on one box of PHerc0841 times 20,000; HF Jobs add about 90 s of "
                 "start-up per job.", 120)


def batch_size(d):
    return hbars("A bigger inference batch was slower on every card we tried",
                 "m7 surface prediction, input on local disk: batch 16 took 14 % (H200) to 75 % (B300) longer "
                 "per patch", d["batch_size"]["rows"], [("b4", "batch 4", "s0"), ("b16", "batch 16", "s1")],
                 "seconds per patch (lower is faster)", lambda v: f"{v:.4f}".rstrip("0").rstrip(".") or "0",
                 "Same box of PHerc0841, villa e0bbb8b4, scrollprize/surface_m7_nnunet, no TTA.", 0.08)


def s3_vs_local(d):
    return hbars("Copy the volume to local disk before the GPU starts",
                 "The same B300 at batch 16: streaming the input from S3 took 5.6 times as long",
                 d["s3_vs_local"]["rows"], [("minutes", "minutes", "s0")], "minutes of run",
                 lambda v: f"{v:.0f}", "Modal, 12 Oct 2026, villa e0bbb8b4 (before --chunk_cache_mb existed).",
                 140)


def training(d):
    return hbars("Training is where a faster card pays",
                 "m7 nnU-Net training step (192^3 patch, fp16 autocast, SGD), HF Jobs, 23 Oct 2026",
                 d["training"]["rows"], [("h200", "H200", "s0"), ("rtx", "RTX PRO 6000", "s1")],
                 "seconds per step (lower is faster)", lambda v: f"{v:.3f}".rstrip("0").rstrip(".") or "0",
                 "The H200's lead grows with batch: 1.37x at batch 1, 1.60x at batch 8.", 1.4)


def lasagna_small(d):
    rows = [dict(r, note=f'{r["gpu_gb"]} GB GPU peak') for r in d["lasagna_small"]["rows"]]
    return hbars("lasagna predict3d on one L4: small tiles fit any 8 GB card, at a cost in time",
                 "One 537 M voxel box of PHerc0139, CT copied to local disk first, HF Jobs, 25 Oct 2026",
                 rows, [("seconds", "seconds", "s0")], "wall seconds (lower is faster)", lambda v: f"{v:.0f}",
                 "Tile 256 does not write the same field as the default tile; keep the default for the "
                 "published field.", 500)


def split_rows(d):
    s = d["splitting"]
    rows = []
    for n in s["parts"]:
        sec = s["patches"] * s["s_per_patch"] / n + s["startup_s"]
        usd = n * math.ceil(sec / 60) * s["usd_per_hour"] / 60
        rows.append((n, sec / 60, usd))
    return rows


def splitting(d):
    rows = split_rows(d)
    h = 480
    out = head(h, "Splitting a map: the wait falls fast, then the fixed start eats the gain",
               "20,000 patches on RTX PRO 6000 jobs at 0.0486 s per patch, each job paying about 90 s of "
               "start-up (arithmetic)")
    panels = [(40, "minutes until the map is done", 1, 20, "l0", "s0", lambda v: f"{v:.1f}"),
              (510, "USD in all (whole minutes billed per job)", 2, 5, "l1", "s1", lambda v: f"{v:.2f}")]
    for px, label, idx, ymax, lcls, dcls, fmt in panels:
        x0, x1, top, base = px + 40, px + 420, 130, 390
        out.append(f'<text class="t2" x="{x0}" y="{top - 22}" font-size="13">{esc(label)}</text>')
        nt = 4 if idx == 1 else 5
        for k in range(nt + 1):
            v = ymax * k / nt
            y = base - (base - top) * v / ymax
            out.append(f'<line class="grid" x1="{x0}" x2="{x1}" y1="{y:.1f}" y2="{y:.1f}"/>')
            out.append(f'<text class="t2" x="{x0 - 8}" y="{y + 4:.1f}" font-size="11.5" '
                       f'text-anchor="end">{v:.0f}</text>')
        pts = []
        for i, r in enumerate(rows):
            x = x0 + (x1 - x0) * i / (len(rows) - 1)
            y = base - (base - top) * r[idx] / ymax
            pts.append((x, y, r))
            out.append(f'<text class="t2" x="{x:.1f}" y="{base + 20}" font-size="12" '
                       f'text-anchor="middle">{r[0]}</text>')
        out.append(f'<polyline class="{lcls}" points="{" ".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts)}"/>')
        for x, y, r in pts:
            out.append(f'<circle class="{dcls}" cx="{x:.1f}" cy="{y:.1f}" r="5"><title>{r[0]} jobs: '
                       f'{fmt(r[idx])}</title></circle>')
            out.append(f'<text class="t1" x="{x:.1f}" y="{y - 12:.1f}" font-size="12" '
                       f'text-anchor="middle">{fmt(r[idx])}</text>')
        out.append(f'<text class="t2" x="{(x0 + x1) / 2:.1f}" y="{base + 42}" font-size="12" '
                   f'text-anchor="middle">separate GPU jobs (--num_parts)</text>')
    out.append(f'<text class="t2" x="32" y="{h - 16}" font-size="11.5">Arithmetic on measured numbers: 0.0486 s '
               f'per patch, about 90 s of start-up per HF Job (23 Oct 2026), 2.75 USD per hour.</text>')
    out.append("</svg>")
    return h, "\n".join(out) + "\n"


CHARTS = {
    "maps-speed": (maps_speed, "Horizontal bars of minutes of GPU loop for a 20,000-patch m7 map: H200 13, B300 13, "
                   "RTX PRO 6000 16, H100 17, L4 103.",
                   "Minutes of GPU loop for a 20,000-patch m7 surface map on five cards, from measured seconds per "
                   "patch on one public box."),
    "batch-size": (batch_size, "Paired bars of seconds per patch at batch 4 and 16: H200 0.0379 and 0.0431, B300 "
                   "0.0391 and 0.0683, H100 0.0522 and 0.0625.",
                   "Seconds per patch for m7 surface prediction at batch 4 and batch 16 on three cards."),
    "s3-vs-local": (s3_vs_local, "Two bars: 23 minutes with the input on local disk, 128 minutes streaming from S3, "
                    "on the same B300 at batch 16.",
                    "The same B300 run with its input copied to local disk and streamed from S3."),
    "training": (training, "Paired bars of seconds per training step at batch 1, 2, 4 and 8: H200 0.160, 0.251, "
                 "0.425, 0.783; RTX PRO 6000 0.220, 0.366, 0.657, 1.253.",
                 "Seconds per m7 nnU-Net training step on an H200 and an RTX PRO 6000 at batch 1 to 8."),
    "lasagna-small": (lasagna_small, "Three bars of lasagna predict3d wall time on one L4: tile 128 445 s (2.3 GB), "
                      "default tile 192 273 s (5.6 GB), tile 256 204 s (about 10 GB).",
                      "Wall time and peak GPU memory of lasagna predict3d on one L4 at three tile sizes."),
    "splitting": (splitting, "Two line charts over 1, 2, 4, 8, 16 and 32 jobs: minutes until done fall from 17.7 to "
                  "2.0; total USD rises from 0.82 to 4.40.",
                  "Wall time and total cost of a 20,000-patch map split over 1 to 32 RTX PRO 6000 jobs (arithmetic)."),
}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("data", help="the charts' numbers (JSON)")
    ap.add_argument("out_dir", help="folder for the SVGs; each sidecar goes beside its SVG")
    a = ap.parse_args(argv)
    src = Path(a.data)
    data = json.loads(src.read_text(encoding="utf-8"))
    for name, (fn, alt, caption) in CHARTS.items():
        h, svg = fn(data)
        for ch in common.LONG_DASHES:
            if ch in svg:
                sys.exit("long dash in the chart text")
        if common.svg_embeds_raster(svg):
            sys.exit("the chart embeds a raster picture")
        out = Path(a.out_dir) / (name + ".svg")
        out.write_text(svg, encoding="utf-8")
        rec = {"schema": common.SCHEMA, "name": name, "label": "Chart", "claim_label": data["claim_label"],
               "alt": alt, "caption": caption, "license": "Apache-2.0", "release_id": None,
               "data": {"source": str(src), "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
                        "credit": data["credit"]},
               "outputs": [{"file": out.name, "bytes": out.stat().st_size, "sha256": common.sha256(out), "width": W,
                            "height": h, "kind": "svg"}],
               "made": datetime.date.today().isoformat(),
               "command": f"python scripts/media/gpuguide_chart.py {a.data} {a.out_dir}",
               "tool": {"scripts": ["scripts/media/" + s for s in SCRIPTS],
                        "scripts_sha256": common.scripts_digest(SCRIPTS), "base_commit": common.git_commit()},
               "colors": "categorical slots 1 and 2 of the palette of greek-restoration-by-gap-length.svg (blue, "
                         "orange); dark mode through prefers-color-scheme"}
        out.with_suffix(".json").write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
