#!/usr/bin/env python3
"""Synthetic demo picture of ScrollSim's sheet ends (`kit.scrollsim2`, `ends`, `end_sag`): every pixel comes from a
synthetic scroll this script renders itself. No scan data, no labels from any real scroll, no model output.

One seed rendered twice, with sheet ends off and on (tears through the whole height, the next winding sagging into
each gap). Top row: one axial slice of the density; bottom row: the same slice with its exact winding labels, each
winding in one of six repeating colors. Needs numpy, scipy and Pillow.

  python scripts/media/scrollsim2_ends.py --out-dir docs/assets/scrollsim2
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import common  # noqa: E402

NAME = "scrollsim2-ends.png"
COMMAND = "python scripts/media/scrollsim2_ends.py --out-dir docs/assets/scrollsim2"
SCRIPTS = ["common.py", "scrollsim2_ends.py"]
BG, FG = (250, 248, 244), (36, 40, 43)
WIND = ["#3B6FB6", "#E08A2E", "#8A55B0", "#C8453C", "#2E9C9A", "#C9A227"]
BASE = {"shape": [16, 448, 448], "pitch": 14.0, "thick": 7.0, "seed": 11, "r0": 18.0, "contact_share": 0.3,
        "warp": 3.0}
ENDS = {"ends": 2.0, "end_len": 90.0, "end_full": 1.0, "end_sag": 0.8}
SCALE = 2


def _font(size):
    from PIL import ImageFont
    for f in ("/System/Library/Fonts/Helvetica.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def render():
    import numpy as np
    from kit import scrollsim2 as s2
    out = {}
    for key, extra in (("off", {}), ("on", ENDS)):
        sc = s2.Scroll2(dict(BASE, **extra))
        z = BASE["shape"][0] // 2
        d, lab, _, _ = sc.density_block(z, z + 1, 0, BASE["shape"][1], 0, BASE["shape"][2])
        out[key] = (np.asarray(d[0], np.float32), np.asarray(lab[0]), len(sc.tears))
    return out


def draw(path, out):
    import numpy as np
    from PIL import Image, ImageDraw
    rgb = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in WIND], np.uint8)
    hi = max(float(np.percentile(v[0], 99.5)) for v in out.values())
    tiles = []
    for key in ("off", "on"):
        d, lab, _ = out[key]
        g = np.clip(d / hi, 0, 1)
        ct = (np.stack([g] * 3, -1) * 255).astype(np.uint8)
        lb = np.full(lab.shape + (3,), BG, np.uint8)
        m = lab > 0
        lb[m] = rgb[(lab[m] - 1) % len(WIND)]
        tiles.append((ct, lb))
    n = BASE["shape"][1] * SCALE
    pad, head = 24, 64
    W, H = 2 * n + 3 * pad, 2 * n + 3 * pad + head
    im = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(im)
    f1 = _font(30)
    titles = ["Sheet ends off (as before, bit for bit)", f"Sheet ends on: {out['on'][2]} tears, outer winding sags"]
    for c, (ct, lb) in enumerate(tiles):
        x = pad + c * (n + pad)
        dr.text((x, 18), titles[c], fill=FG, font=f1)
        for r, a in enumerate((ct, lb)):
            y = head + pad + r * (n + pad)
            im.paste(Image.fromarray(a).resize((n, n), Image.NEAREST), (x, y))
    im.save(path, optimize=True)
    return im.size


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args(argv)
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / NAME
    meta = common.check_meta({
        "label": "Synthetic demo",
        "alt": "Four panels of one synthetic axial slice, 448 by 448 voxels. Left column: a crushed spiral of papyrus "
               "windings in gray, and below it the same slice with each winding in one of six repeating colors. Right "
               "column: the same seed with sheet ends on: the sheet is missing across short stretches, and the "
               "winding just outside each gap bends inward into it.",
        "caption": "Synthetic demo: ScrollSim sheet ends off and on, density above and exact winding labels below. "
                   "No scan data.",
        "license": "Apache-2.0"})
    common.write_guard(meta["label"], path, meta)
    out = render()
    w, h = draw(path, out)
    common.size_guard(path, w)
    rec = common.output_record(path, w, h, kind="still", format="png")
    common.write_sidecar(path.with_suffix(".json"), meta, [rec], command=COMMAND, scripts=SCRIPTS,
                         extra={"scrollsim2": {"base": BASE, "ends": ENDS, "tears": out["on"][2]}})
    print(f"{NAME}: {w} x {h}, {path.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
