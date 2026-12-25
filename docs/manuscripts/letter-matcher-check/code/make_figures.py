"""Draw the four charts of README.md from data/. Standard library only.

Usage, from the folder above code/:  python3 code/make_figures.py
"""
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIG = json.loads((ROOT / "data" / "figures.json").read_text(encoding="utf-8"))
RES = json.loads((ROOT / "data" / "results.json").read_text(encoding="utf-8"))
INK, DIM, LINE, RED, BLUE, GRAY = "#161616", "#5b5b5b", "#d9d9d9", "#d3341f", "#1f66b8", "#9a9a96"


class Svg:
    def __init__(self, width, height, title):
        self.size = (width, height)
        self.parts = [f"<title>{title}</title>", f'<rect width="{width}" height="{height}" fill="#ffffff"/>']

    def line(self, x1, y1, x2, y2, color=LINE, width=1, dash=""):
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{width}"{extra}/>')

    def rect(self, x, y, w, h, color, opacity=1.0):
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="2" fill="{color}" fill-opacity="{opacity}"/>')

    def dot(self, x, y, r, color):
        self.parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{color}" stroke="#ffffff" stroke-width="1.2"/>')

    def text(self, x, y, s, anchor="start", color=DIM, weight=400):
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" fill="{color}" font-weight="{weight}">{s}</text>')

    def save(self, name):
        w, h = self.size
        body = "\n".join(self.parts)
        head = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="Helvetica, Arial, sans-serif" font-size="14">'
        (ROOT / "figures" / name).write_text(f"{head}\n{body}\n</svg>\n", encoding="utf-8")


def letters_seen():
    s = Svg(1000, 400, "Different letters seen as more shapes are named, four inputs without ink")
    left, right, top, bottom = 44, 20, 34, 56
    n = FIG["letters_seen"]["shapes"]
    x = lambda v: left + (1000 - left - right) * math.log10(v) / math.log10(n[-1])
    y = lambda v: top + (400 - top - bottom) * (1 - v / 24)
    for v in (0, 6, 12, 18, 24):
        s.line(left, y(v), 1000 - right, y(v))
        s.text(left - 8, y(v) + 5, v, "end")
    for v in (1, 10, 100, 1000, 5000):
        s.text(x(v), 400 - bottom + 22, f"{v:,}", "end" if v == 5000 else "middle")
    s.text(left, 394, "Shapes named so far (log scale)")
    s.text(left, top - 12, "Different letters seen, out of 24", color=INK, weight=600)
    looks = [("smooth noise", "Smooth noise", GRAY, ""), ("cracks", "Cracks", RED, ""), ("random points", "Random points", INK, "6 4"), ("blank fibers", "Blank fibers", BLUE, "")]
    for i, (key, label, color, dash) in enumerate(looks):
        runs = FIG["letters_seen"]["runs"][key]
        pts = []
        for j, v in enumerate(n):
            got = [r[j] for r in runs if r[j] is not None]
            if got:
                pts.append((x(v), y(sum(got) / len(got))))
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        s.parts.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.4"{extra} points="' + " ".join(f"{a:.1f},{b:.1f}" for a, b in pts) + '"/>')
        yy = y(9) + i * 24
        s.line(620, yy, 650, yy, color, 3, dash)
        s.text(660, yy + 5, label, color=INK)
    s.save("fig2-letters-seen.svg")


def letter_mix():
    m = FIG["letter_mix"]
    noise, scrolls = m["smooth_noise_percent"], m["published_percent"]
    order = sorted(range(24), key=lambda i: -noise[i])
    s = Svg(1000, 420, "Share of each letter: smooth noise against the counts published for three scrolls")
    left, right, top, bottom = 48, 8, 44, 40
    peak = 1.06 * max(max(noise), *(max(v) for v in scrolls.values()))
    y = lambda v: top + (420 - top - bottom) * (1 - v / peak)
    step = (1000 - left - right) / 24
    for v in range(0, int(peak) + 1, 5):
        s.line(left, y(v), 1000 - right, y(v))
        s.text(left - 6, y(v) + 5, f"{v}%", "end")
    for j, i in enumerate(order):
        x0 = left + j * step
        s.rect(x0 + step * 0.14, y(noise[i]), step * 0.72, y(0) - y(noise[i]), GRAY)
        for q, values in enumerate(scrolls.values()):
            s.dot(x0 + step * (0.3 + 0.2 * q), y(values[i]), 4.5, BLUE)
        s.text(x0 + step / 2, y(0) + 24, m["capitals"][i], "middle", INK, 600)
    s.rect(560, 10, 14, 14, GRAY)
    s.text(582, 22, "Smooth noise", color=INK)
    s.dot(700, 17, 5.5, BLUE)
    s.text(714, 22, "Three scrolls, as published", color=INK)
    s.save("fig3-letter-mix.svg")


def drawn_letters():
    r = RES["measured"]["drawn_letters_right_percent"]
    rows = [("Small thin letters (0.84 mm), clean sheet", "small thin, clean sheet"), ("The same on fibers", "small thin, fibers"),
            ("Real size and pen width, quarter resolution, clean sheet", "real size, quarter resolution, clean sheet"), ("The same on fibers", "real size, quarter resolution, fibers"),
            ("Real size and pen width, full resolution, clean sheet", "real size, full resolution, clean sheet"), ("The same on fibers", "real size, full resolution, fibers")]
    s = Svg(1000, 338, "Drawn letters named correctly, percent")
    x = lambda v: 400 + 5.0 * v
    for i, (label, key) in enumerate(rows):
        lo, hi = r[key]
        y0 = 40 + i * 48
        s.text(386, y0 + 15, label, "end", INK)
        s.rect(x(0), y0, x(lo) - x(0), 20, BLUE)
        if hi > lo:
            s.rect(x(lo), y0, x(hi) - x(lo), 20, BLUE, 0.45)
        s.text(x(hi) + 14, y0 + 15, f"{lo} percent" if lo == hi else f"{lo} to {hi} percent", color=INK, weight=600)
    s.line(x(4.2), 28, x(4.2), 316, RED, 2, "6 4")
    s.text(x(4.2), 20, "chance, 4.2 percent", "middle", RED)
    s.save("fig5-drawn-letters.svg")


def shuffle():
    p, d = RES["published"], RES["derived"]
    ratio = p["shuffle_real_shapes"] / p["shuffle_control_shapes"]
    fair = (p["shuffle_real_shapes"] / p["shuffle_real_faces"]) / (p["shuffle_control_shapes"] / d["control_faces_at_most"])
    lo, hi = RES["measured"]["fiber_shuffle_ratio"]
    rows = [("Published ratio, one scroll", ratio, ratio, f"{ratio:,.0f} to 1", GRAY), ("Per surface, our reading, at most", fair, fair, f"{fair:.1f} to 1", BLUE),
            ("Invented fibers, no ink", lo, hi, f"{lo} to {hi} to 1", RED)]
    s = Svg(1000, 220, "The shuffled-voxel control, log scale")
    x = lambda v: 290 + 590 * math.log10(v) / math.log10(20000)
    for v in (1, 10, 100, 1000, 10000):
        s.line(x(v), 20, x(v), 180)
        s.text(x(v), 204, f"{v:,}", "middle")
    for i, (label, a, b, text, color) in enumerate(rows):
        yy = 48 + i * 48
        s.text(276, yy + 5, label, "end", INK)
        s.line(x(1), yy, x(a), yy, color, 3)
        if b > a:
            s.line(x(a), yy, x(b), yy, color, 9)
        s.dot(x(b), yy, 7, color)
        s.text(x(b) + 14, yy + 5, text, color=INK, weight=600)
    s.save("fig6-shuffle-control.svg")


if __name__ == "__main__":
    for draw in (letters_seen, letter_mix, drawn_letters, shuffle):
        draw()
    print("four charts written to figures/")
