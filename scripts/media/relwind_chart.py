#!/usr/bin/env python3
"""The winding-phase hints note's two charts as SVG drawings, from its numbers, each with a sidecar JSON.

Reads DATA.json (docs/logs/2026-10-25-winding-phase-hints/data.json: exact shares of hand-traced point pairs in
spiral fits with and without winding-phase ladders, and how neighbouring pairs were placed) and writes into OUT_DIR
exact.svg and neighbours.svg. SVG drawings with no raster in them, in the palette of
docs/media/label-snap-within1.svg, dark mode through prefers-color-scheme. Standard library only.

  python scripts/media/relwind_chart.py docs/logs/2026-10-25-winding-phase-hints/data.json \\
      docs/logs/2026-10-25-winding-phase-hints
"""

import argparse
import datetime
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import common  # noqa: E402

SCRIPTS = ("common.py", "relwind_chart.py")
STYLE = ("svg{font-family:system-ui,-apple-system,'Segoe UI',sans-serif}.bg{fill:#fcfcfb}.t1{fill:#0b0b0b}"
         ".t2{fill:#52514e}.grid{stroke:#e4e3df}.s0{fill:#2a78d6}.s1{fill:#eb6834}.s2{fill:#f2a27f}"
         ".s3{fill:#1baf7e}.s9{fill:#a8a69f}.in{fill:#ffffff}"
         "@media (prefers-color-scheme:dark){.bg{fill:#1a1a19}.t1{fill:#f0efec}.t2{fill:#c3c2b7}"
         ".grid{stroke:#383835}.s0{fill:#3987e5}.s1{fill:#d95926}.s2{fill:#a85a3a}.s3{fill:#199e72}"
         ".s9{fill:#6b6a64}}")
W = 960
CLS = {"no hints": "s0", "ladders, count 680": "s1", "ladders, default count": "s2", "shifted by one (control)": "s9",
       "one apart (right)": "s3", "merged onto one winding": "s1", "two or more apart": "s0"}


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def head(h, title, subtitle):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" role="img" '
            f'aria-label="{esc(title)}">', f"<title>{esc(title)}</title>", f"<style>{STYLE}</style>",
            f'<rect class="bg" width="{W}" height="{h}" rx="12"/>',
            f'<text class="t1" x="32" y="44" font-size="20" font-weight="650">{esc(title)}</text>',
            f'<text class="t2" x="32" y="68" font-size="13">{esc(subtitle)}</text>']


def legend(out, names, y):
    x = 32
    for n in names:
        out.append(f'<rect class="{CLS[n]}" x="{x}" y="{y}" width="12" height="12" rx="3"/>')
        out.append(f'<text class="t2" x="{x + 18}" y="{y + 11}" font-size="12.5">{esc(n)}</text>')
        x += 40 + 7.2 * len(n)


def exact(d):
    rows = d["exact"]
    series = []
    for r in rows:
        series += [k for k in r if k not in ("label", "section") and k not in series]
    bh = 20
    h = 120 + sum(26 if "section" in r else bh * (len(r) - 1) + 12 for r in rows) + 60
    out = head(h, "winding-phase ladders put more point pairs at the right winding difference",
               "Exact share of hand-traced point pairs in a fitted spiral, with and without relative-winding hints")
    legend(out, series, 88)
    x0, x1 = 200, W - 90

    def X(v):
        return x0 + (x1 - x0) * v / 70
    y = 120
    top = y
    for r in rows:
        if "section" in r:
            out.append(f'<text class="t1" x="32" y="{y + 18}" font-size="13.5" font-weight="600">'
                       f'{esc(r["section"])}</text>')
            y += 26
            continue
        keys = [k for k in r if k != "label"]
        out.append(f'<text class="t1" x="{x0 - 12}" y="{y + bh * len(keys) / 2 + 4:.1f}" font-size="13" '
                   f'text-anchor="end">{esc(r["label"])}</text>')
        for k in keys:
            out.append(f'<rect class="{CLS[k]}" x="{x0}" y="{y + 2}" width="{X(r[k]) - x0:.1f}" height="{bh - 4}" '
                       f'rx="4"><title>{esc(r["label"])}, {esc(k)}: {r[k]} %</title></rect>')
            out.append(f'<text class="t1" x="{X(r[k]) + 8:.1f}" y="{y + bh / 2 + 5:.1f}" font-size="12">'
                       f'{r[k]:.1f}</text>')
            y += bh
        y += 12
    for k in range(8):
        v = 10 * k
        out.insert(5, f'<line class="grid" x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{top}" y2="{y}"/>')
        out.append(f'<text class="t2" x="{X(v):.1f}" y="{y + 16}" font-size="11.5" text-anchor="middle">{v}</text>')
    out.append(f'<text class="t2" x="{(x0 + x1) / 2:.1f}" y="{y + 34}" font-size="12" text-anchor="middle">'
               f'pairs at the right winding difference (%)</text>')
    out.append(f'<text class="t2" x="32" y="{h - 12}" font-size="11.5">villa e2254ebe, 30,000 steps, no verified '
               f'patches. Truth: point pairs on published hand-traced segments.</text>')
    out.append("</svg>")
    return h, "\n".join(out) + "\n"


def neighbours(d):
    rows = d["neighbours"]
    keys = [k for k in rows[0] if k != "label"]
    h = 320
    out = head(h, "The gain is fewer neighbours pushed apart, not fewer merged",
               "PHerc1667: pairs one winding apart, by how the fit placed them, mean of three seeds")
    legend(out, keys, 88)
    x0, x1, bh = 200, W - 40, 44

    def X(v):
        return x0 + (x1 - x0) * v / 100
    for i, r in enumerate(rows):
        y = 124 + i * (bh + 22)
        out.append(f'<text class="t1" x="{x0 - 12}" y="{y + bh / 2 + 5}" font-size="13" text-anchor="end">'
                   f'{esc(r["label"])}</text>')
        acc = 0.0
        for k in keys:
            a, b = X(acc), X(acc + r[k])
            out.append(f'<rect class="{CLS[k]}" x="{a:.1f}" y="{y}" width="{b - a:.1f}" height="{bh}">'
                       f'<title>{esc(r["label"])}, {esc(k)}: {r[k]} %</title></rect>')
            out.append(f'<text class="in" x="{(a + b) / 2:.1f}" y="{y + bh / 2 + 5}" font-size="13" '
                       f'text-anchor="middle">{r[k]:.1f} %</text>')
            acc += r[k]
    base = 124 + len(rows) * (bh + 22) - 10
    for v in range(0, 101, 20):
        out.append(f'<text class="t2" x="{X(v):.1f}" y="{base + 14}" font-size="11.5" text-anchor="middle">{v}</text>')
    out.append(f'<text class="t2" x="{(x0 + x1) / 2:.1f}" y="{base + 34}" font-size="12" text-anchor="middle">'
               f'hand-traced pairs on neighbouring windings (%)</text>')
    out.append(f'<text class="t2" x="32" y="{h - 12}" font-size="11.5">villa e2254ebe, 30,000 steps, no verified '
               f'patches. Assigned pairs only.</text>')
    out.append("</svg>")
    return h, "\n".join(out) + "\n"


CHARTS = {
    "exact": (exact, "Horizontal bars. PHerc1667, three seeds: no hints 35.6, 34.1, 37.7 %; ladders 45.9, 46.8, "
              "47.2 %; ladders shifted by one winding 19.7, 17.7, 18.9 %. PHerc0139, one seed: no hints 43.6 %, "
              "ladders at the default count 55.6 %, ladders at count 680 57.5 %.",
              "Exact share of hand-traced point pairs in spiral fits with and without winding-phase ladders, with a "
              "shifted-ladder control."),
    "neighbours": (neighbours, "Two stacked bars for PHerc1667 pairs one winding apart: no hints 51.5 % right, "
                   "12.7 % merged, 35.9 % two or more apart; ladders 61.3 %, 16.0 %, 22.7 %.",
                   "How spiral fits placed hand-traced pairs on neighbouring windings, with and without ladders."),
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
               "command": f"python scripts/media/relwind_chart.py {a.data} {a.out_dir}",
               "tool": {"scripts": ["scripts/media/" + s for s in SCRIPTS],
                        "scripts_sha256": common.scripts_digest(SCRIPTS), "base_commit": common.git_commit()},
               "colors": "blue, orange, light orange, green and a neutral gray for the control; dark mode through "
                         "prefers-color-scheme"}
        out.with_suffix(".json").write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
