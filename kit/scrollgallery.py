"""The scroll gallery: one page that shows many scrolls at once. Each card is one scroll's rendered truth
surface with its parameters; each links to its VC3D folder when one exists. Works on kit.scrollsim2 and kit.scrollsim makes: a folder holding
truth.json and truth/surfaces/spiral-center.

  python -m kit.scrollgallery SIM_ROOT [SIM_ROOT ...] --out gallery.html

A card shows: the center surface rendered as a height map (z as brightness, the winding number in hue), the
winding count, the pressed share, the ends and end_sag settings, and the sim's seed. The page orders newest
first and links each card's 'open in VC3D' to its scrollsim2.volpkg.json folder when the vc3d export was made.
Model output on synthetic scrolls. Standard library plus numpy; the render needs Pillow.
"""
import argparse
import base64
import html
import io
import json
import math
import sys
from pathlib import Path

DEFAULTS = {"stride": 4, "max_cards": 400, "tile": 320}


def load_sim(path):
    """(card dict, surface dict) from one sim folder, or None when it is not one. The surface dict holds
    the tifxyz x, y, z arrays (loaded only when the caller asks for the render)."""
    path = Path(path)
    doc_p = path / "truth.json"
    if not doc_p.exists():
        return None
    try:
        doc = json.loads(doc_p.read_text())
    except (ValueError, OSError):
        return None
    if not isinstance(doc, dict):
        return None
    surf_p = path / "truth" / "surfaces" / "spiral-center"
    card = {"folder": str(path), "name": path.name, "params": doc.get("params", {}),
            "windings": doc.get("windings"), "pressed": doc.get("pressed_share"),
            "surface_residual": doc.get("surface_residual_vox"), "seed": doc.get("params", {}).get("seed"),
            "ends": doc.get("params", {}).get("ends"), "end_sag": doc.get("params", {}).get("end_sag"),
            "voxel_um": doc.get("params", {}).get("voxel_um"), "complete": doc.get("complete", True),
            "vc3d": None}
    vc3d_p = path.parent / (path.name + "-vc3d")
    if vc3d_p.exists():
        card["vc3d"] = str(vc3d_p)
    for name in ("scrollsim2.volpkg.json", "scrollsim.volpkg.json"):
        if (path / name).exists():
            card["vc3d"] = str(path)
            break
    return card, surf_p


def render_surface(folder, stride=DEFAULTS["stride"], tile=DEFAULTS["tile"]):
    """A height-map preview of a tifxyz surface as a list of rows (tile x tile RGB, base64 BMP or PNG)."""
    import numpy as np
    from PIL import Image
    folder = Path(folder)
    try:
        z = np.asarray(Image.open(folder / "z.tif"), dtype=np.float32)
        v = np.asarray(Image.open(folder / "valid.tif"))
        w = np.load(folder / "winding.npy") if (folder / "winding.npy").exists() else None
    except (OSError, ValueError):
        return None
    if z.ndim != 2 or z.size < 4:
        return None
    m = v if v.ndim == 2 and v.shape == z.shape else np.ones_like(z, bool)
    m = m.astype(bool)
    zs = z[::stride, ::stride]
    ms = m[::stride, ::stride] if m.ndim == 2 else np.ones_like(zs, bool)
    if ms.shape != zs.shape:
        ms = np.ones_like(zs, bool)
    lo, hi = float(np.nanmin(zs[ms])) if ms.any() else 0.0, float(np.nanmax(zs[ms])) if ms.any() else 1.0
    if hi <= lo:
        hi = lo + 1.0
    h = np.clip((zs - lo) / (hi - lo), 0, 1)
    if w is not None:
        ws = w[::stride, ::stride]
        if ws.shape != h.shape:
            ws = None
    else:
        ws = None
    r = np.zeros(h.shape, np.uint8)
    g = np.zeros(h.shape, np.uint8)
    b = (h * 255).astype(np.uint8)
    if ws is not None and ws.size:
        wn = np.nan_to_num(ws, nan=-1.0)
        phase = np.where(wn >= 0, (wn * 37.0) % 360.0, 0.0)
        rad = np.where(wn >= 0, np.deg2rad(phase), 0.0)
        r = (128 + 127 * np.cos(rad)).astype(np.uint8)
        g = (128 + 127 * np.sin(rad)).astype(np.uint8)
        b = np.where(wn >= 0, (h * 255).astype(np.uint8), 30)
    else:
        r = (h * 255).astype(np.uint8)
        g = (h * 180).astype(np.uint8)
    r = np.where(ms, r, 20)
    g = np.where(ms, g, 20)
    b = np.where(ms, b, 40)
    im = Image.fromarray(np.stack([r, g, b], -1), "RGB")
    im.thumbnail((tile, tile), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.3g}"
    return html.escape(str(v))


_CARD = """<div class="card"><img src="{img}" alt="{name}"/><div class="meta">
<div class="name">{name}</div>
<table><tr><td>windings</td><td>{windings}</td></tr>
<tr><td>pressed</td><td>{pressed}</td></tr>
<tr><td>ends / sag</td><td>{ends} / {sag}</td></tr>
<tr><td>seed</td><td>{seed}</td></tr>
<tr><td>voxel</td><td>{voxel}</td></tr></table>
{vc3d}</div></div>"""


def build_page(cards, title="Scroll gallery"):
    parts = ["<!DOCTYPE html><html><head><meta charset='utf-8'/><title>" + html.escape(title) + "</title><style>",
             "body{background:#111;color:#ddd;font-family:system-ui,sans-serif;margin:16px}",
             "h1{font-size:18px}p{color:#888;font-size:13px}",
             ".grid{display:flex;flex-wrap:wrap;gap:12px}",
             ".card{background:#1a1a1a;border-radius:8px;padding:8px;width:340px}",
             ".card img{width:100%;border-radius:6px}",
             ".name{font-weight:600;margin:6px 0 4px}",
             "table{width:100%;font-size:12px;color:#aaa}",
             "td:first-child{color:#777;padding-right:8px}",
             "a.vc3d{display:block;margin-top:6px;font-size:12px;color:#7ab}",
             "</style></head><body><h1>" + html.escape(title) + "</h1>",
             f"<p>{len(cards)} scroll(s), newest first. The image is the truth center surface: brightness is depth,"
             " hue is the winding number. Click 'open in VC3D' for the scrollsim2.volpkg.json folder.</p>",
             "<div class='grid'>"]
    for c in cards:
        parts.append(_CARD.format(
            img=c.get("img") or "", name=html.escape(c["name"]),
            windings=_fmt(c.get("windings")), pressed=_fmt(c.get("pressed")),
            ends=_fmt(c.get("ends")), sag=_fmt(c.get("end_sag")),
            seed=_fmt(c.get("seed")), voxel=_fmt(c.get("voxel_um")),
            vc3d=(f"<a class='vc3d' href='file://{html.escape(c['vc3d'])}'>open in VC3D</a>"
                  if c.get("vc3d") else "")))
    parts.append("</div></body></html>")
    return "\n".join(parts)


def run(roots, out, stride=DEFAULTS["stride"], tile=DEFAULTS["tile"], max_cards=DEFAULTS["max_cards"]):
    """Build the gallery: every sim folder under ROOTS, rendered and linked. Returns the card list."""
    cards = []
    for root in roots:
        root = Path(root)
        cands = sorted(root.rglob("truth.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for doc_p in cands:
            if len(cards) >= max_cards:
                break
            loaded = load_sim(doc_p.parent)
            if not loaded:
                continue
            card, surf_p = loaded
            img = render_surface(surf_p, stride=stride, tile=tile)
            if img:
                card["img"] = img
                cards.append(card)
    out = Path(out)
    out.write_text(build_page(cards))
    return {"cards": len(cards), "out": str(out)}


def main(argv=None):
    """The CLI: scan ROOTS for sims and write the one-page gallery to OUT."""
    p = argparse.ArgumentParser(description="One page that shows many scrolls at once.",
                                epilog="Each card is a sim's truth center surface with its parameters; "
                                       "the page needs no server and no JavaScript.")
    p.add_argument("roots", nargs="+", metavar="ROOT",
                   help="root folders scanned recursively for truth.json")
    p.add_argument("--out", required=True, help="the HTML file to write")
    p.add_argument("--stride", type=int, default=DEFAULTS["stride"],
                   help="the render's subsample step through the surface grid (default %(default)s)")
    p.add_argument("--tile", type=int, default=DEFAULTS["tile"],
                   help="the thumbnail's longest side in pixels (default %(default)s)")
    p.add_argument("--max-cards", type=int, default=DEFAULTS["max_cards"],
                   help="the cap; the newest sims come first (default %(default)s)")
    a = p.parse_args(argv)
    res = run(a.roots, a.out, stride=a.stride, tile=a.tile, max_cards=a.max_cards)
    print(f"{res['cards']} scroll card(s) written to {res['out']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
