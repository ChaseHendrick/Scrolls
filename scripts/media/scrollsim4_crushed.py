#!/usr/bin/env python3
"""Synthetic demo picture of ScrollSim 4's crushed and folded scrolls (`kit.scrollsim2`, presets `crushed` and
`folded`): every pixel comes from a synthetic scroll this script renders itself. No scan data, no labels from any
real scroll, no model output.

One seed rendered three ways: the affine squash of earlier releases, the stadium flattening (`crushed`) and the same
with overturned folds (`folded`). Top row: one axial slice of the density; bottom row: the same slice with its exact
winding labels, each winding in one of six repeating colors. Needs numpy, scipy and Pillow.

  python scripts/media/scrollsim4_crushed.py --out-dir docs/assets/scrollsim2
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

NAME = "scrollsim4-crushed.png"
COMMAND = "python scripts/media/scrollsim4_crushed.py --out-dir docs/assets/scrollsim2"
SCRIPTS = ["common.py", "scrollsim4_crushed.py"]
BG, FG = (250, 248, 244), (36, 40, 43)
WIND = ["#3B6FB6", "#E08A2E", "#8A55B0", "#C8453C", "#2E9C9A", "#C9A227"]
BASE = {"shape": [16, 448, 448], "pitch": 12.0, "thick": 5.0, "seed": 11, "contact_share": 0.3, "warp": 3.0}
ARMS = (("round", None), ("crushed", "crushed"), ("folded", "folded"))
SCALE = 1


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
    for key, preset in ARMS:
        sc = s2.Scroll2(s2.params(dict(BASE), preset=preset))
        z = BASE["shape"][0] // 2
        d, lab, _, _ = sc.density_block(z, z + 1, 0, BASE["shape"][1], 0, BASE["shape"][2])
        out[key] = (np.asarray(d[0], np.float32), np.asarray(lab[0]), sc.crush_report())
    return out


def draw(path, out):
    import numpy as np
    from PIL import Image, ImageDraw
    rgb = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in WIND], np.uint8)
    hi = max(float(np.percentile(v[0], 99.5)) for v in out.values())
    tiles = []
    for key, _ in ARMS:
        d, lab, _ = out[key]
        g = np.clip(d / hi, 0, 1)
        ct = (np.stack([g] * 3, -1) * 255).astype(np.uint8)
        lb = np.full(lab.shape + (3,), BG, np.uint8)
        m = lab > 0
        lb[m] = rgb[(lab[m] - 1) % len(WIND)]
        tiles.append((ct, lb))
    n = BASE["shape"][1] * SCALE
    pad, head = 16, 44
    W, H = 3 * n + 4 * pad, 2 * n + 3 * pad + head
    im = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(im)
    f1 = _font(20)
    titles = ["Affine squash (earlier releases)", "Crushed: stadium flattening", "Folded: overturned stack"]
    for c, (ct, lb) in enumerate(tiles):
        x = pad + c * (n + pad)
        dr.text((x, 12), titles[c], fill=FG, font=f1)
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
        "alt": "Six panels of one synthetic axial slice, 448 by 448 voxels, in three columns. Left: an elliptical "
               "spiral of papyrus windings whose sheets thin along the short axis. Middle: the same scroll flattened "
               "onto a straight core, a stadium shape whose sheets keep about their thickness, with a gentle buckle. Right: the flattened stack "
               "sheared into wavy folds. Below each, the same slice with each winding in one of six repeating colors.",
        "caption": "Synthetic demo: ScrollSim 4 crushed and folded scrolls beside the earlier affine squash, density "
                   "above and exact winding labels below. No scan data.",
        "license": "Apache-2.0"})
    common.write_guard(meta["label"], path, meta)
    out = render()
    w, h = draw(path, out)
    common.size_guard(path, w)
    rec = common.output_record(path, w, h, kind="still", format="png")
    common.write_sidecar(path.with_suffix(".json"), meta, [rec], command=COMMAND, scripts=SCRIPTS,
                         extra={"scrollsim2": {"base": BASE, "presets": [p for _, p in ARMS],
                                               "crush": {k: out[k][2] for k, _ in ARMS}}})
    print(f"{NAME}: {w} x {h}, {path.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
