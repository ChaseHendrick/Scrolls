#!/usr/bin/env python3
"""Seven SVG figures for docs/tools/auc.md, drawn from kit.auc and kit.aucreport run on synthetic data.

Every number in every figure comes from the scoring code itself (kit.auc.score_array, kit.auc.block_bootstrap,
kit.aucreport.report_arrays, kit.aucreport.tile_breakdown), run on made-up maps and labels with fixed seeds, so the
pictures cannot drift from what the tool computes. No scan, label, segment or model output of any scroll is read or
drawn. SVG drawings with no raster inside, in the palette of docs/media/greek-restoration-by-gap-length.svg, with dark
mode through prefers-color-scheme. Each SVG gets a sidecar JSON beside it.

  python scripts/media/auc_figures.py docs/media/auc

Needs numpy (as kit.auc does). About 30 s on a 4-core cloud container.
"""

import argparse
import datetime
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import common  # noqa: E402
import numpy as np  # noqa: E402
from kit import auc, aucreport  # noqa: E402

SCRIPTS = ("common.py", "auc_figures.py")
STYLE = ("svg{font-family:system-ui,-apple-system,'Segoe UI',sans-serif}.bg{fill:#fcfcfb}.t1{fill:#0b0b0b}"
         ".t2{fill:#52514e}.grid{stroke:#e4e3df}.axis{stroke:#9c9a94}.s0{fill:#2a78d6}.s1{fill:#eb6834}"
         ".s3{fill:#eda100}.s9{fill:#a8a69f}.l0{stroke:#2a78d6;fill:none}.l1{stroke:#eb6834;fill:none}"
         ".l9{stroke:#a8a69f;fill:none}.box{fill:#f3f2ef;stroke:#c9c7c0}.ok{fill:#e3eefb;stroke:#2a78d6}"
         ".no{fill:#fde9e1;stroke:#eb6834}.ar{stroke:#52514e;fill:none}.ah{fill:#52514e}.ci{stroke:#0b0b0b}"
         "@media (prefers-color-scheme:dark){.bg{fill:#1a1a19}.t1{fill:#f0efec}.t2{fill:#c3c2b7}"
         ".grid{stroke:#383835}.axis{stroke:#6b6a64}.s0{fill:#3987e5}.s1{fill:#d95926}.s3{fill:#c98500}"
         ".s9{fill:#6b6a64}.l0{stroke:#3987e5}.l1{stroke:#d95926}.l9{stroke:#6b6a64}"
         ".box{fill:#262624;stroke:#4a4945}.ok{fill:#16283d;stroke:#3987e5}.no{fill:#3a2016;stroke:#d95926}"
         ".ar{stroke:#c3c2b7}.ah{fill:#c3c2b7}.ci{stroke:#f0efec}}")
NOTE = "Synthetic data, scored by kit.auc; not a scan and not a reading."


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def head(w, h, title, subtitle):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" '
            f'aria-label="{esc(title)}">', f"<title>{esc(title)}</title>", f"<style>{STYLE}</style>",
            f'<rect class="bg" width="{w}" height="{h}" rx="12"/>',
            f'<text class="t1" x="32" y="42" font-size="20" font-weight="650">{esc(title)}</text>',
            f'<text class="t2" x="32" y="66" font-size="13">{esc(subtitle)}</text>']


def text(x, y, s, cls="t2", size=12, anchor="start", weight=None):
    wt = f' font-weight="{weight}"' if weight else ""
    return f'<text class="{cls}" x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}"{wt}>{esc(s)}</text>'


def foot(out, h, s, width=150):
    """The footnote, wrapped onto as many lines as it needs, ending 14 px above the bottom edge."""
    words, lines, cur = s.split(), [], ""
    for wd in words:
        if len(cur) + len(wd) + 1 > width:
            lines.append(cur)
            cur = wd
        else:
            cur = (cur + " " + wd).strip()
    lines.append(cur)
    for i, ln in enumerate(lines):
        out.append(text(32, h - 14 - 17 * (len(lines) - 1 - i), ln, size=11.5))


def legend(out, x, y, items):
    for cls, label in items:
        out.append(f'<rect class="{cls}" x="{x}" y="{y - 10}" width="12" height="12" rx="3"/>')
        out.append(text(x + 18, y, label, size=12.5))
        x += 34 + 7.0 * len(label)


def frame(out, x0, y0, x1, y1, xticks, yticks, fx, fy, xlab, ylab, xfmt="{:g}", yfmt="{:g}"):
    for t in yticks:
        y = fy(t)
        out.append(f'<line class="grid" x1="{x0}" x2="{x1}" y1="{y:.1f}" y2="{y:.1f}"/>')
        out.append(text(x0 - 8, y + 4, yfmt.format(t), size=11, anchor="end"))
    for t in xticks:
        x = fx(t)
        out.append(f'<line class="grid" x1="{x:.1f}" x2="{x:.1f}" y1="{y0}" y2="{y1}"/>')
        out.append(text(x, y1 + 17, xfmt.format(t), size=11, anchor="middle"))
    out.append(f'<line class="axis" x1="{x0}" x2="{x1}" y1="{y1}" y2="{y1}"/>')
    out.append(f'<line class="axis" x1="{x0}" x2="{x0}" y1="{y0}" y2="{y1}"/>')
    out.append(text((x0 + x1) / 2, y1 + 36, xlab, size=12, anchor="middle"))
    out.append(f'<text class="t2" font-size="12" text-anchor="middle" transform="translate({x0 - 44} '
               f'{(y0 + y1) / 2:.1f}) rotate(-90)">{esc(ylab)}</text>')


def polyline(points, cls, width=2.2, dash=None):
    d = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    da = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<polyline class="{cls}" stroke-width="{width}"{da} points="{d}"/>'


# ---------------------------------------------------------------------------------------------------- synthetic data

def demo():
    """The same synthetic segment `python -m kit.aucreport demo` uses: text-like strokes, a map that reads them with
    noise, and a reverse-depth map that does not."""
    return aucreport.demo_arrays(seed=0)


def sig(x):
    return 1 / (1 + np.exp(-x))


def smooth(a, n=2):
    for _ in range(n):
        a = (a + np.roll(a, 1, 0) + np.roll(a, -1, 0) + np.roll(a, 1, 1) + np.roll(a, -1, 1)) / 5
    return a


def lowfreq(rng, shape, cell):
    """Noise correlated over about CELL pixels: a coarse random grid, upsampled by repetition, then smoothed."""
    h, w = shape
    g = rng.normal(0, 1, (h // cell + 2, w // cell + 2))
    up = np.kron(g, np.ones((cell, cell)))[:h, :w]
    return smooth(up, 6)


def score(m, ink, sup):
    return auc.score_array(m, ink, sup)["auc"]


# ------------------------------------------------------------------------------------------------------------ figures

def fig_distributions(numbers):
    """Two histograms: the scores of ink and background pixels, for a map that reads ink and for its reverse."""
    pred, rev, ink, sup = demo()
    w, h = 960, 494
    out = head(w, h, "What the AUC measures: how far ink scores sit above background scores",
               "Pick one labeled ink pixel and one background pixel at random: the AUC is the chance the ink "
               "pixel scores higher (ties half).")
    legend(out, 32, 96, [("s0", "ink pixels"), ("s1", "background pixels")])
    bins = np.linspace(0, 1, 41)
    panels = [(pred, "A map that reads the ink", 60), (rev, "Its reverse-depth control", 500)]
    for m, name, px in panels:
        a = score(m, ink, sup)
        numbers[f"distributions.{'map' if m is pred else 'control'}_auc"] = a
        hi, _ = np.histogram(m[ink & sup], bins=bins, density=True)
        hb, _ = np.histogram(m[~ink & sup], bins=bins, density=True)
        x0, x1, y0, y1 = px + 50, px + 400, 130, 390
        top = max(hi.max(), hb.max()) * 1.08
        fx = lambda v: x0 + v * (x1 - x0)
        fy = lambda v: y1 - v / top * (y1 - y0)
        frame(out, x0, y0, x1, y1, [0, 0.25, 0.5, 0.75, 1], [], fx, fy, "map score", "share of pixels")
        for hist, cls in ((hb, "s1"), (hi, "s0")):
            pts = [(fx(bins[0]), y1)]
            for i, v in enumerate(hist):
                pts += [(fx(bins[i]), fy(v)), (fx(bins[i + 1]), fy(v))]
            pts.append((fx(bins[-1]), y1))
            d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + " Z"
            out.append(f'<path class="{cls}" fill-opacity="0.55" d="{d}"/>')
        out.append(text(x0, y0 - 14, name, "t1", 14, weight="600"))
        out.append(text(x1, y0 - 14, f"AUC {a:.3f}", "t1", 14, "end", "650"))
    foot(out, h, "Left: ink scores mostly above background, AUC well above 0.5. Right: the two "
                    "overlap almost fully, AUC near 0.5. " + NOTE)
    out.append("</svg>")
    return w, h, out, ("Two pairs of score histograms. Left, a map that reads synthetic ink: ink pixel scores sit "
                       "well above background scores, AUC {map:.3f}. Right, its reverse-depth control: the two "
                       "overlap, AUC {ctl:.3f}.").format(map=numbers["distributions.map_auc"],
                                                       ctl=numbers["distributions.control_auc"])


def fig_control(numbers):
    """Forward and reverse AUC for three kinds of map: one that reads ink, one that follows brightness, and noise."""
    pred, rev, ink, sup = demo()
    rng = np.random.default_rng(7)
    shape = ink.shape
    bright = sig(0.55 * ink + 1.6 * smooth(rng.normal(0, 1, shape)) - 0.3)       # brightness that tracks ink a bit,
    bright_rev = sig(0.55 * ink + 1.6 * smooth(rng.normal(0, 1, shape)) - 0.3)   # the same in either depth order
    noise_f = rng.random(shape).astype(np.float32)
    noise_r = rng.random(shape).astype(np.float32)
    rows = [("Reads the ink", pred, rev), ("Follows brightness or texture", bright, bright_rev),
            ("Noise", noise_f, noise_r)]
    w, h = 960, 494
    out = head(w, h, "The reverse-depth control separates reading ink from following brightness",
               "Forward: the map as made. Reverse: the same model with the depth order flipped. A map counts only "
               "when well above its reverse.")
    legend(out, 32, 96, [("s0", "forward (as stored)"), ("s9", "reverse-depth control")])
    x0, x1, y0, y1 = 110, 700, 130, 390
    fy = lambda v: y1 - (v - 0.3) / 0.7 * (y1 - y0)
    for t in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        out.append(f'<line class="{"axis" if t == 0.3 else "grid"}" x1="{x0}" x2="{x1}" y1="{fy(t):.1f}" '
                   f'y2="{fy(t):.1f}"/>')
        out.append(text(x0 - 8, fy(t) + 4, f"{t:.1f}", size=11, anchor="end"))
    out.append(f'<text class="t2" font-size="12" text-anchor="middle" transform="translate({x0 - 50} '
               f'{(y0 + y1) / 2:.1f}) rotate(-90)">pixel AUC</text>')
    out.append(f'<line class="axis" stroke-dasharray="5 4" x1="{x0}" x2="{x1}" y1="{fy(0.5):.1f}" y2="{fy(0.5):.1f}"/>')
    out.append(text(x1 - 4, fy(0.5) - 6, "chance", size=11, anchor="end"))
    gw = (x1 - x0) / len(rows)
    verdicts = []
    for i, (name, f, r) in enumerate(rows):
        a, b = score(f, ink, sup), score(r, ink, sup)
        key = ["reads", "brightness", "noise"][i]
        numbers[f"control.{key}_forward"], numbers[f"control.{key}_reverse"] = a, b
        gap = a - b
        ok = gap >= 0.10
        verdicts.append((name, a, b, gap, ok))
        cx = x0 + i * gw + gw / 2
        for j, (v, cls) in enumerate(((a, "s0"), (b, "s9"))):
            bx = cx - 52 + j * 56
            out.append(f'<rect class="{cls}" x="{bx:.1f}" y="{fy(v):.1f}" width="48" height="{y1 - fy(v):.1f}" '
                       f'rx="4"><title>{esc(name)}: {"forward" if j == 0 else "reverse"} {v:.3f}</title></rect>')
            out.append(text(bx + 24, fy(v) - 6, f"{v:.3f}", "t1", 11.5, "middle"))
        out.append(text(cx, y1 + 20, name, "t1", 13, "middle", "600"))
        out.append(text(cx, y1 + 38, f"forward minus reverse {gap:+.3f}", size=12, anchor="middle"))
    bx = 730
    out.append(text(bx, 150, "Verdict, Gate A's rule", "t1", 14, weight="600"))
    out.append(text(bx, 170, "(forward minus reverse at least 0.10)", size=12))
    for k, (name, a, b, gap, ok) in enumerate(verdicts):
        y = 205 + k * 62
        out.append(f'<rect class="{"ok" if ok else "no"}" x="{bx}" y="{y - 18}" width="200" height="48" rx="8"/>')
        out.append(text(bx + 12, y + 2, name, "t1", 12.5, weight="600"))
        out.append(text(bx + 12, y + 20, "passes: reads ink here" if ok else "fails: not reading ink", size=12))
    foot(out, h, "A high forward AUC alone proves nothing: the brightness map scores well in both "
                    "directions. " + NOTE)
    out.append("</svg>")
    n = numbers
    return w, h, out, ("Paired bars for three synthetic maps. Reads the ink: forward {a:.3f}, reverse {b:.3f}, "
                       "passes. Follows brightness: forward {c:.3f}, reverse {d:.3f}, fails despite a high forward "
                       "score. Noise: about 0.5 both ways, fails.").format(
        a=n["control.reads_forward"], b=n["control.reads_reverse"], c=n["control.brightness_forward"],
        d=n["control.brightness_reverse"])


def fig_curves(numbers):
    """ROC and precision-recall curves of the demo map and its control, from kit.aucreport."""
    pred, rev, ink, sup = demo()
    r = aucreport.report_arrays(pred, ink, sup, control=rev, bootstrap=0, tiles=0, null=0, scan=0)
    m, c = r["map"]["curves"], r["control"]["curves"]
    numbers.update({"curves.map_auc": m["auc"], "curves.map_ap": m["ap"], "curves.ink_share": m["ink_share"],
                    "curves.control_ap": c["ap"], "curves.map_tpr_at_5pct_fpr": m["tpr_at_fpr"]["0.05"]})
    w, h = 960, 524
    out = head(w, h, "ROC and precision-recall curves: the same map, two views",
               "ROC: how well ink ranks above background. Precision-recall: how clean the pixels called ink would "
               "be. Ink is a minority class.")
    legend(out, 32, 96, [("s0", f"map (AUC {m['auc']:.3f}, AP {m['ap']:.3f})"),
                         ("s9", f"reverse control (AUC {c['auc']:.3f}, AP {c['ap']:.3f})")])
    for k, (key, title, xl, yl, base) in enumerate((
            ("roc", "ROC curve", "false-positive rate", "true-positive rate", None),
            ("pr", "Precision-recall curve", "recall", "precision", m["ink_share"]))):
        x0 = 100 + k * 450
        x1, y0, y1 = x0 + 340, 140, 420
        fx = lambda v, x0=x0, x1=x1: x0 + v * (x1 - x0)
        fy = lambda v: y1 - v * (y1 - y0)
        frame(out, x0, y0, x1, y1, [0, 0.25, 0.5, 0.75, 1], [0, 0.25, 0.5, 0.75, 1], fx, fy, xl, yl)
        out.append(text(x0, y0 - 12, title, "t1", 14, weight="600"))
        if key == "roc":
            out.append(polyline([(fx(0), fy(0)), (fx(1), fy(1))], "l9", 1.4, "5 4"))
            out.append(text(fx(0.80), fy(0.72), "chance", size=11))
            for f, cls in ((0.01, "s3"), (0.05, "s3"), (0.10, "s3")):
                tpr = m["tpr_at_fpr"][f"{f:g}"]
                out.append(f'<circle class="{cls}" cx="{fx(f):.1f}" cy="{fy(tpr):.1f}" r="5"><title>TPR {tpr:.3f} at '
                           f'{f:.0%} false positives</title></circle>')
            out.append(text(fx(0.12), fy(m["tpr_at_fpr"]["0.1"]) + 4, "TPR at 1, 5, 10 % false positives",
                            size=11))
        else:
            out.append(polyline([(fx(0), fy(base)), (fx(1), fy(base))], "l9", 1.4, "5 4"))
            out.append(text(fx(0.02), fy(base) + 16, f"no skill: AP = ink share {base:.3f}", size=11))
        for curve, cls in ((c[key], "l9"), (m[key], "l0")):
            out.append(polyline([(fx(x), fy(y)) for x, y in curve], cls))
    foot(out, h, "Report AP beside the ink share: an AP of 0.30 is strong when ink is 5 % of pixels "
                    "and no skill when it is 30 %. " + NOTE)
    out.append("</svg>")
    return w, h, out, ("ROC curves (left) and precision-recall curves (right) of a synthetic map, AUC {a:.3f} and "
                       "AP {p:.3f}, and its reverse control near the chance lines; the no-skill AP equals the ink "
                       "share, {s:.3f}.").format(a=m["auc"], p=m["ap"], s=m["ink_share"])


def fig_ties(numbers):
    """The same map stored on fewer levels: the AUC with ties counted half, lost and won."""
    pred, rev, ink, sup = demo()
    levels = [65536, 255, 16, 4, 2]
    rows = []
    for L in levels:
        if L == 65536:
            m = pred
        else:
            m = (np.minimum(np.floor(pred * L), L - 1) + 1).astype(np.uint8)  # levels 1..L; 0 would mean unpredicted
        c = aucreport.report_arrays(m, ink, sup, bootstrap=0, tiles=0, null=0, scan=0)["map"]["curves"]
        t = c["ties"]
        rows.append((L, c["auc"], t["auc_ties_as_losses"], t["auc_ties_as_wins"], t["tied_pair_share"]))
        numbers[f"ties.levels_{L}"] = {"auc": c["auc"], "lost": t["auc_ties_as_losses"],
                                       "won": t["auc_ties_as_wins"], "tied_share": t["tied_pair_share"]}
    w, h = 960, 500
    out = head(w, h, "Ties: a map with few levels has an AUC that depends on a convention",
               "The same synthetic map stored on fewer levels. A tie counts half; each bar runs from every tie lost "
               "to every tie won.")
    legend(out, 32, 96, [("s0", "AUC, ties half (what kit auc reports)"), ("s3", "range: ties lost to ties won")])
    x0, x1, y0, y1 = 280, 760, 130, 400
    lo, hi = 0.4, 1.0
    fx = lambda v: x0 + (v - lo) / (hi - lo) * (x1 - x0)
    for t in (0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        out.append(f'<line class="{"axis" if t == 0.4 else "grid"}" x1="{fx(t):.1f}" x2="{fx(t):.1f}" y1="{y0}" '
                   f'y2="{y1}"/>')
        out.append(text(fx(t), y1 + 18, f"{t:.1f}", size=11, anchor="middle"))
    out.append(text((x0 + x1) / 2, y1 + 38, "pixel AUC", size=12, anchor="middle"))
    rh = (y1 - y0) / len(rows)
    for i, (L, a, l, wn, share) in enumerate(rows):
        y = y0 + i * rh + rh / 2
        name = "float map (65,536 levels)" if L == 65536 else (f"{L} levels" if L > 2 else "2 levels (thresholded)")
        out.append(text(x0 - 14, y - 2, name, "t1", 13, "end", "600"))
        out.append(text(x0 - 14, y + 15, f"{share:.1%} of pairs tie", size=11.5, anchor="end"))
        out.append(f'<rect class="s3" x="{fx(l):.1f}" y="{y - 7:.1f}" width="{max(fx(wn) - fx(l), 2):.1f}" '
                   f'height="14" rx="4"><title>{esc(name)}: ties lost {l:.3f}, ties won {wn:.3f}</title></rect>')
        out.append(f'<circle class="s0" cx="{fx(a):.1f}" cy="{y:.1f}" r="6"><title>{esc(name)}: AUC {a:.3f}'
                   f'</title></circle>')
        out.append(text(fx(wn) + 10, y + 4, f"{a:.3f}  ({l:.3f} to {wn:.3f})", "t1", 11.5))
    foot(out, h, "kit.aucreport prints the tied share and both bounds; a binarized map's AUC is "
                    "mostly convention. " + NOTE)
    out.append("</svg>")
    two = numbers["ties.levels_2"]
    return w, h, out, ("Range bars for one synthetic map stored on 65,536, 255, 16, 4 and 2 levels: the range "
                       "between ties lost and ties won grows as levels drop, reaching {l:.3f} to {wn:.3f} at 2 "
                       "levels.").format(l=two["lost"], wn=two["won"])


def fig_bootstrap(numbers):
    """Interval width against block size on a map with spatially correlated noise, with the spread over fresh noise
    draws as the reference."""
    rng = np.random.default_rng(11)
    _, _, ink, sup = demo()
    shape = ink.shape

    def make(seed):
        g = np.random.default_rng(seed)
        return sig(1.0 * ink + 2.0 * lowfreq(g, shape, 40) + 0.6 * g.normal(0, 1, shape) - 0.7).astype(np.float32)

    reps = [score(make(100 + s), ink, sup) for s in range(40)]
    truth = 1.96 * float(np.std(reps, ddof=1))
    m = make(100)
    use = sup.copy()
    q, _ = auc._quantize(np, m[use])
    lab = ink[use]
    a_idx, b_idx = np.flatnonzero(lab), np.flatnonzero(~lab)
    px = []
    for _ in range(200):                      # a per-pixel bootstrap, for contrast: pixels drawn independently
        ia = rng.choice(a_idx, a_idx.size)
        ib = rng.choice(b_idx, b_idx.size)
        px.append(auc.auc_scores(q[ia], q[ib]))
    pixel_hw = (np.percentile(px, 97.5) - np.percentile(px, 2.5)) / 2
    blocks = [8, 16, 32, 64, 107, 160]
    hws = []
    for b in blocks:
        r = auc.block_bootstrap(m, ink, sup, draws=300, block_px=b, seed=0)
        hws.append(r["half_width"])
    numbers.update({"bootstrap.truth_half_width": round(truth, 4), "bootstrap.pixel_half_width": round(pixel_hw, 4),
                    "bootstrap.block_half_widths": dict(zip(map(str, blocks), hws))})
    w, h = 960, 504
    out = head(w, h, "Why kit auc resamples blocks, not pixels",
               "Neighboring pixels share noise, so resampling single pixels gives intervals far too narrow; blocks "
               "keep the noise's real size.")
    legend(out, 32, 96, [("s0", "block bootstrap, 300 draws"), ("s1", "per-pixel bootstrap"),
                         ("s9", "reference: spread over 40 fresh noise draws")])
    x0, x1, y0, y1 = 110, 900, 140, 400
    xs = [math.log(4)] + [math.log(b) for b in blocks]
    lx0, lx1 = math.log(3), math.log(200)
    top = math.ceil(max(max(hws), truth) * 1.2 / 0.005) * 0.005
    fx = lambda v: x0 + (v - lx0) / (lx1 - lx0) * (x1 - x0)
    fy = lambda v: y1 - v / top * (y1 - y0)
    yt = [round(k * 0.005, 3) for k in range(int(round(top / 0.005)) + 1)]
    frame(out, x0, y0, x1, y1, [], yt, fx, fy, "block side in pixels (log scale; 107 px is 1 mm at 9.366 um)",
          "95 % interval half-width", yfmt="{:.3f}")
    for b in [4] + blocks:
        out.append(text(fx(math.log(b)), y1 + 17, "1 px" if b == 4 else str(b), size=11, anchor="middle"))
    out.append(polyline([(fx(lx0), fy(truth)), (fx(lx1), fy(truth))], "l9", 2, "6 4"))
    out.append(text(fx(lx1) - 4, fy(truth) - 8, f"reference {truth:.4f}", size=11.5, anchor="end"))
    out.append(polyline([(fx(math.log(b)), fy(v)) for b, v in zip(blocks, hws)], "l0", 2.4))
    for b, v in zip(blocks, hws):
        out.append(f'<circle class="s0" cx="{fx(math.log(b)):.1f}" cy="{fy(v):.1f}" r="5"><title>{b} px blocks: '
                   f'half-width {v:.4f}</title></circle>')
    out.append(f'<circle class="s1" cx="{fx(xs[0]):.1f}" cy="{fy(pixel_hw):.1f}" r="6"><title>per-pixel: '
               f'half-width {pixel_hw:.4f}</title></circle>')
    out.append(text(fx(xs[0]) + 12, fy(pixel_hw) - 8, f"per pixel {pixel_hw:.4f}", "t1", 11.5))
    foot(out, h, "kit auc's default block is 107 px. Blocks much smaller than the noise's grain "
                    "understate the uncertainty. " + NOTE)
    out.append("</svg>")
    return w, h, out, ("Line chart of interval half-width against bootstrap block size for a synthetic map with "
                       "correlated noise: a per-pixel bootstrap gives {p:.4f}, about a tenth of the reference spread "
                       "over fresh noise draws, {t:.4f}; blocks of 8 px and more land near the reference.").format(p=pixel_hw, t=truth)


def fig_tiles(numbers):
    """Tile AUCs of a map that reads ink on its left three quarters and is inverted on its right quarter."""
    pred, _, ink, sup = demo()
    m = pred.copy()
    W = m.shape[1]
    m[:, 3 * W // 4:] = 1.0 - m[:, 3 * W // 4:]
    whole = score(m, ink, sup)
    q, _ = auc._quantize(np, m)
    t = aucreport.tile_breakdown(q, ink, sup & (m != 0), tile_px=80, min_px=200)
    numbers.update({"tiles.whole_auc": whole, "tiles.min": t["min"], "tiles.max": t["max"],
                    "tiles.scored": t["scored"]})
    w, h = 960, 540
    out = head(w, h, "One AUC can hide a region that fails: the tile breakdown",
               "kit.aucreport scores square tiles separately. Here a synthetic map reads the ink on its left three "
               "quarters and is inverted on its right quarter.")
    gx, gy, cell = 60, 110, 44
    H = m.shape[0]
    ntile = H // 80

    def color(a):
        if a is None:
            return "#a8a69f"
        u = max(0.0, min(1.0, a))
        if u >= 0.5:
            k = (u - 0.5) / 0.5
            c0, c1 = (0xf3, 0xf2, 0xef), (0x2a, 0x78, 0xd6)
        else:
            k = (0.5 - u) / 0.5
            c0, c1 = (0xf3, 0xf2, 0xef), (0xeb, 0x68, 0x34)
        return "#" + "".join(f"{int(c0[i] + (c1[i] - c0[i]) * k):02x}" for i in range(3))

    grid = {(tt["y0"] // 80, tt["x0"] // 80): tt["auc"] for tt in t["tiles"]}
    for i in range(ntile):
        for j in range(ntile):
            a = grid.get((i, j))
            x, y = gx + j * cell, gy + i * cell
            tip = f"tile row {i}, column {j}: " + ("too few labeled pixels" if a is None else f"AUC {a:.3f}")
            out.append(f'<rect x="{x}" y="{y}" width="{cell - 2}" height="{cell - 2}" rx="4" fill="{color(a)}">'
                       f'<title>{esc(tip)}</title></rect>')
            if a is not None:
                out.append(text(x + (cell - 2) / 2, y + cell / 2 + 3, f"{a:.2f}", "t1", 10.5, "middle"))
    out.append(text(gx, gy + ntile * cell + 22, "left three quarters: reads ink", size=12))
    out.append(text(gx + ntile * cell - 2, gy + ntile * cell + 22, "right quarter: inverted", size=12, anchor="end"))
    bx = gx + ntile * cell + 50
    out.append(text(bx, 140, "Whole-segment AUC", "t1", 14, weight="600"))
    out.append(text(bx, 172, f"{whole:.3f}", "t1", 30, weight="650"))
    out.append(text(bx, 196, "looks like a weak but working map", size=12.5))
    out.append(text(bx, 246, "Tile breakdown", "t1", 14, weight="600"))
    out.append(text(bx, 270, f"{t['scored']} tiles scored, from {t['min']:.2f} to {t['max']:.2f}", size=12.5))
    out.append(text(bx, 290, "a quarter of the segment ranks ink below background", size=12.5))
    for k, (a, lab) in enumerate(((1.0, "1.0"), (0.75, "0.75"), (0.5, "0.5"), (0.25, "0.25"), (0.0, "0.0"))):
        out.append(f'<rect x="{bx + k * 58}" y="330" width="52" height="18" rx="3" fill="{color(a)}"/>')
        out.append(text(bx + k * 58 + 26, 364, lab, size=11, anchor="middle"))
    out.append(text(bx, 386, "tile AUC; gray: too few labeled pixels", size=11.5))
    foot(out, h, "The default tile is 534 px (5 mm); this demo uses 80 px tiles on a 640 px "
                    "segment. " + NOTE)
    out.append("</svg>")
    return w, h, out, ("A grid of tile AUCs on a synthetic segment: tiles on the left read near {mx:.2f}, tiles on "
                       "the right near {mn:.2f}, while the whole-segment AUC is {wh:.3f}.").format(
        mx=t["max"], mn=t["min"], wh=whole)


def fig_guide(numbers):
    """A decision guide: what a score means, step by step."""
    w, h = 960, 600
    out = head(w, h, "Reading a kit auc result, step by step",
               "Each question must pass before the next one counts. Stop at the first no.")
    steps = [("Is there a reverse-depth control on the same pixels?", "No: not a result here (rule 4)."),
             ("Is the map at least 0.10 above its control?", "No: the map is not shown to read ink."),
             ("Is the segment held out from this model and its teachers?", "No: a pipeline check only."),
             ("Does the 95 % interval of a gap exclude 0?", "No: not distinguishable from noise."),
             ("Do the tiles agree, and is the tie share small?", "No: report the weak region or the tie bounds.")]
    x, bw, bh = 60, 470, 58
    for i, (q, no) in enumerate(steps):
        y = 100 + i * 84
        out.append(f'<rect class="box" x="{x}" y="{y}" width="{bw}" height="{bh}" rx="10"/>')
        out.append(text(x + 16, y + 24, f"{i + 1}. {q}", "t1", 13, weight="600"))
        out.append(text(x + 16, y + 44, "Yes: go on.", size=12))
        nx = x + bw + 60
        out.append(f'<path class="ar" stroke-width="1.6" d="M{x + bw} {y + bh / 2} H{nx - 8}"/>')
        out.append(f'<path class="ah" d="M{nx - 8} {y + bh / 2 - 5} L{nx} {y + bh / 2} L{nx - 8} {y + bh / 2 + 5} Z"/>')
        out.append(f'<rect class="no" x="{nx}" y="{y + 8}" width="330" height="{bh - 16}" rx="8"/>')
        out.append(text(nx + 14, y + bh / 2 + 4, no, "t1", 12.5))
        if i < len(steps) - 1:
            out.append(f'<path class="ar" stroke-width="1.6" d="M{x + 40} {y + bh} V{y + 84 - 8}"/>')
            out.append(f'<path class="ah" d="M{x + 35} {y + 84 - 8} L{x + 40} {y + 84} L{x + 45} {y + 84 - 8} Z"/>')
    y = 100 + len(steps) * 84
    out.append(f'<rect class="ok" x="{x}" y="{y - 10}" width="{bw}" height="44" rx="10"/>')
    out.append(text(x + 16, y + 17, "All yes: a controlled generalization score. Still not a reading.", "t1", 13,
                    weight="600"))
    foot(out, h, "Claim label: Model output, scored against the organizers' published labels; report "
                    "it with the segment, the model, the control and the interval.")
    out.append("</svg>")
    return w, h, out, ("A flow chart of five questions: a control on the same pixels, a gap of at least 0.10, a "
                       "held-out segment, an interval that excludes 0, and agreeing tiles with few ties; a no at "
                       "any step says what the score is instead.")


FIGURES = {
    "auc-what-it-measures": (fig_distributions, "What the AUC measures: ink and background score histograms for a "
                             "synthetic map and its reverse control. Synthetic demo; not a reading."),
    "auc-reverse-control": (fig_control, "Forward against reverse-depth AUC for a map that reads synthetic ink, one "
                            "that follows brightness, and noise. Synthetic demo; not a reading."),
    "auc-roc-pr": (fig_curves, "ROC and precision-recall curves of a synthetic map and its reverse control, with "
                   "the no-skill lines. Synthetic demo; not a reading."),
    "auc-ties": (fig_ties, "How the AUC's tie convention matters as a map's levels drop. Synthetic demo; not a "
                 "reading."),
    "auc-block-bootstrap": (fig_bootstrap, "Interval width against bootstrap block size on a synthetic map with "
                            "correlated noise. Synthetic demo; not a reading."),
    "auc-tiles": (fig_tiles, "Tile AUCs reveal an inverted half that the whole-segment AUC hides. Synthetic demo; "
                  "not a reading."),
    "auc-decision-guide": (fig_guide, "Five questions to answer before an AUC counts as a result. Concept "
                           "illustration."),
}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out_dir", help="folder for the SVGs, their sidecars and auc-figures-numbers.json")
    ap.add_argument("--only", nargs="*", help="figure names to make (default: all)")
    a = ap.parse_args(argv)
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    numbers = {}
    for name, (fn, caption) in FIGURES.items():
        if a.only and name not in a.only:
            continue
        w, h, parts, alt = fn(numbers)
        svg = "\n".join(parts) + "\n"
        for ch in common.LONG_DASHES:
            if ch in svg or ch in alt or ch in caption:
                sys.exit(f"{name}: long dash in the text")
        if common.svg_embeds_raster(svg):
            sys.exit(f"{name}: the figure embeds a raster picture")
        path = out_dir / (name + ".svg")
        path.write_text(svg, encoding="utf-8")
        label = "Concept illustration" if name == "auc-decision-guide" else "Synthetic demo"
        rec = {"schema": common.SCHEMA, "name": name, "label": label,
               "claim_label": "Synthetic demo: made-up maps and labels scored by kit.auc and kit.aucreport; no "
                              "scan, label or model output of any scroll",
               "alt": alt, "caption": caption, "license": "Apache-2.0", "release_id": None,
               "data": {"source": "synthetic (kit.aucreport.demo_arrays and the generators in "
                                  "scripts/media/auc_figures.py, fixed seeds)", "credit": "none: no scan data"},
               "outputs": [{"file": path.name, "bytes": path.stat().st_size, "sha256": common.sha256(path),
                            "width": w, "height": h, "kind": "svg"}],
               "made": datetime.date.today().isoformat(),
               "command": f"python scripts/media/auc_figures.py {a.out_dir}",
               "tool": {"scripts": ["scripts/media/" + s for s in SCRIPTS],
                        "scripts_sha256": common.scripts_digest(SCRIPTS), "base_commit": common.git_commit()},
               "colors": "categorical slots 1, 2 and 4 of the palette of docs/media/greek-restoration-by-gap-"
                         "length.svg (blue, orange, amber) with a neutral gray for controls and references; dark "
                         "mode through prefers-color-scheme"}
        path.with_suffix(".json").write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(path, path.stat().st_size)
    clean = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in sorted(numbers.items())}
    (out_dir / "auc-figures-numbers.json").write_text(json.dumps(clean, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
