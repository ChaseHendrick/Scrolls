#!/usr/bin/env python3
"""The winding direction table as one SVG chart, with a sidecar JSON.

Reads scripts/spiralsense/winding-directions.csv and writes OUT_DIR/winding-directions.svg: one row per scroll volume,
the share of sheet-chain votes for ACW to the left and for CW to the right, the vote counts, the call and the open-data
catalog's direction. An SVG drawing with no raster in it, in the palette of docs/media/greek-restoration-by-gap-length.svg,
dark mode through prefers-color-scheme. Standard library only.

  python scripts/media/winddir_chart.py scripts/spiralsense/winding-directions.csv docs/media
"""
import argparse
import csv
import datetime
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import common  # noqa: E402
from labelsnap_chart import esc, head  # noqa: E402

SCRIPTS = ("common.py", "labelsnap_chart.py", "winddir_chart.py")
GROUPS = (("test", "Catalog direction known, not used to develop the rule"),
          ("no catalog direction", "No direction in the catalog"),
          ("development", "Used to develop the rule"))


def draw(rows):
    w, rh, y = 960, 24, 108
    out = head(w, 0, "Winding direction called from the surface prediction, 27 scroll volumes",
               "Share of sheet-chain votes. A call needs 5 votes and a share of 0.8; otherwise the tool abstains. Model output.")
    mid, half = 420, 200
    for x, cls, t in ((176, "s1", "votes for ACW"), (300, "s0", "votes for CW"), (412, "s9", "abstained")):
        out.append(f'<rect class="{cls}" x="{x}" y="84" width="12" height="12" rx="3"/>')
        out.append(f'<text class="t2" x="{x + 18}" y="95" font-size="12.5">{t}</text>')
    for x, t in ((670, "ACW : CW"), (772, "call"), (862, "catalog")):
        out.append(f'<text class="t2" x="{x}" y="95" font-size="12.5">{t}</text>')
    for use, title in GROUPS:
        y += 30
        out.append(f'<text class="t1" x="32" y="{y - 8}" font-size="13" font-weight="650">{esc(title)}</text>')
        first = y
        for r in (r for r in rows if r["use"] == use):
            cw, acw = int(r["votes_cw"]), int(r["votes_acw"])
            n, bad = cw + acw, r["call"] == "abstain"
            out.append(f'<text class="t1" x="32" y="{y + 16}" font-size="13">{esc(r["scroll"])}</text>')
            tip = f'<title>{esc(r["scroll"])}: {acw} ACW, {cw} CW, {esc(r["call"])}</title>'
            if n and acw:
                b = acw / n * half
                out.append(f'<rect class="{"s9" if bad else "s1"}" x="{mid - 1 - b:.1f}" y="{y + 4}" width="{b:.1f}" '
                           f'height="{rh - 8}" rx="3">{tip}</rect>')
            if n and cw:
                out.append(f'<rect class="{"s9" if bad else "s0"}" x="{mid + 1}" y="{y + 4}" width="{cw / n * half:.1f}" '
                           f'height="{rh - 8}" rx="3">{tip}</rect>')
            for x, t in ((670, f"{acw} : {cw}"), (772, r["call"]), (862, r["catalog"] or "none")):
                out.append(f'<text class="{"t2" if bad or t == "none" else "t1"}" x="{x}" y="{y + 16}" '
                           f'font-size="13">{esc(t)}</text>')
            y += rh
        out.append(f'<line class="axis" x1="{mid}" x2="{mid}" y1="{first}" y2="{y}"/>')
    h = y + 44
    out.append(f'<text class="t2" x="32" y="{h - 16}" font-size="11.5">Numbers: scripts/spiralsense/winding-directions.csv, '
               'runs of 20 and 21 December 2026. The bar shows the share, not the number of votes.</text></svg>')
    out[0] = out[0].replace(f'0 0 {w} 0"', f'0 0 {w} {h}"').replace('height="0"', f'height="{h}"')
    out[3] = out[3].replace('height="0"', f'height="{h}"')
    return w, h, "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("table", help="winding-directions.csv")
    ap.add_argument("out_dir", help="folder for the SVG and its sidecar")
    a = ap.parse_args(argv)
    src = Path(a.table)
    with src.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    w, h, svg = draw(rows)
    if any(ch in svg for ch in common.LONG_DASHES) or common.svg_embeds_raster(svg):
        sys.exit("the chart holds a long dash or a raster picture")
    out = Path(a.out_dir) / "winding-directions.svg"
    out.write_text(svg, encoding="utf-8")
    called = sum(r["call"] != "abstain" for r in rows)
    rec = {"schema": common.SCHEMA, "name": out.stem, "label": "Chart",
           "claim_label": "Model output: winding direction called from the m7 surface prediction, against the open-data "
                          "catalog where it gives one",
           "alt": f"One row per scroll volume: {called} of {len(rows)} called CW or ACW from sheet-chain votes, the rest "
                  "abstained; every call that has a catalog direction agrees with it.",
           "caption": "Share of sheet-chain votes for each winding direction, 27 scroll volumes. Model output; geometry, "
                      "not a reading.",
           "license": "Apache-2.0", "release_id": None,
           "data": {"source": str(src), "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
                    "credit": "Vesuvius Challenge open data, CC BY-NC 4.0 (the predictions read)"},
           "outputs": [{"file": out.name, "bytes": out.stat().st_size, "sha256": common.sha256(out), "width": w,
                        "height": h, "kind": "svg"}],
           "made": datetime.date.today().isoformat(),
           "command": f"python scripts/media/winddir_chart.py {a.table} {a.out_dir}",
           "tool": {"scripts": ["scripts/media/" + s for s in SCRIPTS],
                    "scripts_sha256": common.scripts_digest(SCRIPTS), "base_commit": common.git_commit()},
           "colors": "categorical slots 1 and 2 of the palette of greek-restoration-by-gap-length.svg (blue, orange), "
                     "neutral gray for abstentions; dark mode through prefers-color-scheme"}
    out.with_suffix(".json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
