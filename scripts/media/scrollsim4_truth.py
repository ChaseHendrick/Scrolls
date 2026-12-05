#!/usr/bin/env python3
"""Synthetic demo picture of ScrollSim 4's new truth (`kit.scrollsim2 make --truth turn,kolle`): every pixel comes
from a synthetic scroll this script renders itself. No scan data, no labels from any real scroll, no model output.

One crushed seed with glued joins (kolleseis) and their glue band. Panels, left to right: the density of one axial
slice; the kollesis truth (sheet, join overlap, glue band); the continuous turn coordinate `wind` (turns from the
sheet's inner end, everywhere between windings), in a repeating color ramp of one turn. Needs numpy, scipy and Pillow.

  python scripts/media/scrollsim4_truth.py --out-dir docs/assets/scrollsim2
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

NAME = "scrollsim4-truth.png"
COMMAND = "python scripts/media/scrollsim4_truth.py --out-dir docs/assets/scrollsim2"
SCRIPTS = ["common.py", "scrollsim4_truth.py"]
BG, FG = (250, 248, 244), (36, 40, 43)
WIND = ["#3B6FB6", "#E08A2E", "#8A55B0", "#C8453C", "#2E9C9A", "#C9A227"]
BASE = {"shape": [16, 448, 448], "pitch": 12.0, "thick": 5.0, "seed": 11, "contact_share": 0.3, "warp": 3.0,
        "kolle_every": 500.0, "kolle_len": 160.0, "kolle_glue": 0.9}
PRESET = "crushed"
KOLLE_RGB = {1: (150, 150, 150), 2: (224, 138, 46), 3: (200, 69, 60)}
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
    sc = s2.Scroll2(s2.params(dict(BASE), preset=PRESET))
    z = BASE["shape"][0] // 2
    n = BASE["shape"][1]
    d, lab, _, _ = sc.density_block(z, z + 1, 0, n, 0, n)
    t = sc.truth_block(z, z + 1, 0, n, 0, n, kinds=("turn", "kolle"))
    joins = int(len(sc.kolleseis))
    return np.asarray(d[0], np.float32), t["kolle"][0], t["wind"][0], joins


def draw(path, out):
    import colorsys
    import numpy as np
    from PIL import Image, ImageDraw
    d, kolle, wind, _ = out
    g = np.clip(d / float(np.percentile(d, 99.5)), 0, 1)
    ct = (np.stack([g] * 3, -1) * 255).astype(np.uint8)
    kc = np.full(kolle.shape + (3,), BG, np.uint8)
    for code, rgb in KOLLE_RGB.items():
        kc[kolle == code] = rgb
    wc = np.full(wind.shape + (3,), BG, np.uint8)
    m = np.isfinite(wind)
    frac = np.mod(wind[m], 1.0)
    wc[m] = (np.array([colorsys.hsv_to_rgb(0.62 - 0.55 * f, 0.6, 0.45 + 0.5 * f) for f in frac]) * 255).astype(np.uint8)
    n = BASE["shape"][1] * SCALE
    pad, head = 16, 44
    W, H = 3 * n + 4 * pad, n + 2 * pad + head
    im = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(im)
    f1 = _font(20)
    titles = ["Crushed scroll with glued joins", "Kollesis truth: sheet, join, glue", "Turn coordinate (one ramp per turn)"]
    for c, a in enumerate((ct, kc, wc)):
        x = pad + c * (n + pad)
        dr.text((x, 12), titles[c], fill=FG, font=f1)
        im.paste(Image.fromarray(a).resize((n, n), Image.NEAREST), (x, head + pad))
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
        "alt": "Three panels of one synthetic axial slice, 448 by 448 voxels, of a crushed papyrus roll. Left: the "
               "gray density, where short stretches of sheet are thicker with a bright line along their middle (glued "
               "joins). Middle: the same slice with sheets in gray, join overlaps in orange and the glue band in red. "
               "Right: a color ramp that repeats once per winding, filling sheets and gaps alike.",
        "caption": "Synthetic demo: ScrollSim 4 truth on a crushed scroll: kollesis joins with a glue band, and the "
                   "continuous turn coordinate. No scan data.",
        "license": "Apache-2.0"})
    common.write_guard(meta["label"], path, meta)
    out = render()
    w, h = draw(path, out)
    common.size_guard(path, w)
    rec = common.output_record(path, w, h, kind="still", format="png")
    common.write_sidecar(path.with_suffix(".json"), meta, [rec], command=COMMAND, scripts=SCRIPTS,
                         extra={"scrollsim2": {"base": BASE, "preset": PRESET, "joins": out[3]}})
    print(f"{NAME}: {w} x {h}, {path.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
