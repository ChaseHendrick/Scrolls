#!/usr/bin/env python3
"""Cut placed letter boxes out of ink maps as a maplook.py crop file: the self-label loop's input crops.

Each box is drawn from a window of 0.75 letter heights above and below it and one letter height either side, as
maplook.render draws a map box (2nd to 98th percentile of the window, dark ink on light papyrus at P 151.5, I 65).
`--shift-rows 0.5` moves every box down half its line pitch: the between-line crops of the loop's control.
Extracted from the code that cut the crops of the PHerc. 1667 test: the same boxes and maps give the same crops.

  python scripts/letters/selflabel/crops.py BOXES.json MAPS --out CROPS.npz
  python scripts/letters/selflabel/crops.py BOXES.json MAPS --shift-rows 0.5 --out CROPS-between.npz

MAPS holds <segment>/map.npy (float) or <segment>/map.png (gray / 255). Model output on public maps of a published
scroll; not a reading.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

LETTER_PX = 86.0           # letter height on the 38 um grid (p1667_align.LETTER_PX)
DEFAULT_PITCH = 175.0      # a box with no line_pitch moves by this many pixels per line pitch


def load_map(maps, seg):
    d = Path(maps) / seg
    if (d / "map.npy").exists():
        return np.load(d / "map.npy").astype(np.float32)
    from PIL import Image
    with Image.open(d / "map.png") as im:
        return np.asarray(im.convert("L"), np.float32) / 255.0


def crops(boxes, maps, shift_rows=0.0):
    """The boxes as maplook.py crop-file items: each box drawn from a window of 0.75 letter heights above and below
    and one letter height either side, as maplook.render draws it. shift_rows moves every box down by that many
    line pitches (a control: between the lines). A box that pherc1667.py foldunits wrote is cut from its map_segment,
    so both box files give the same crops."""
    import maplook
    items, maps_ = [], {}
    for b in boxes["boxes"]:
        seg = b.get("map_segment", b["segment"])
        m = maps_.setdefault(seg, None)
        if m is None:
            m = maps_[seg] = load_map(maps, seg)
        y0, y1, x0, x1 = b["box"]
        dy = int(round(shift_rows * b.get("line_pitch", DEFAULT_PITCH)))
        y0, y1 = y0 + dy, y1 + dy
        py, px = int(round(0.75 * LETTER_PX)), int(round(1.0 * LETTER_PX))
        Y0, Y1, X0, X1 = max(0, y0 - py), min(m.shape[0], y1 + py), max(0, x0 - px), min(m.shape[1], x1 + px)
        y0, y1 = max(Y0, y0), min(Y1, y1)
        if y1 - y0 < 10:
            continue
        g = maplook.render(m[Y0:Y1, X0:X1], (y0 - Y0, y1 - Y0, x0 - X0, x1 - X0))
        items.append((b["id"], "PHerc1667", f"{seg}:c{b['column']}:l{b['line']}", b["letter"], g))
    return items


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("boxes", help="placed boxes JSON: {\"boxes\": [{id, segment, column, line, letter, box, ...}]}")
    ap.add_argument("maps", help="folder of <segment>/map.npy or map.png")
    ap.add_argument("--shift-rows", type=float, default=0.0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    import maplook
    items = crops(json.loads(Path(a.boxes).read_text(encoding="utf-8")), a.maps, a.shift_rows)
    maplook.save_dev(items, a.out)
    print(len(items), "crops")


if __name__ == "__main__":
    main()
