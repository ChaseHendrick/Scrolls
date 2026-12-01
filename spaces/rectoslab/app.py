"""Recto Slab: a 3D ink volume laid flat on crop-local sheet surfaces, with no segment mesh, on synthetic crops.

The page runs kit.rectoslab on ScrollSim 3.1 synthetic crops only (kit.simink3d's training split and kit.cropsurf's
small synthetic crop). For each crop it finds the sheets from the CT alone, then lays two ink volumes flat on the same
sheets: the simulator's truth ink, and a simple training-free baseline (kit.simink3d's zcontrast). No real scroll
data is read or shown. The baseline's tiles are model output, not a reading.

  python3 app.py            serve the page (on a Space, or on any computer; from the Scrolls repo or a staged copy)
"""
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
for root in (HERE, HERE.parent.parent):            # a staged Space carries kit/; in the repo it is two folders up
    if (root / "kit" / "rectoslab.py").exists():
        sys.path.insert(0, str(root))
        break
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from scipy import ndimage  # noqa: E402
from kit import cropsurf, rectoslab as R, simink3d  # noqa: E402

VERSION = "1.0.0"
SPACE = "SharpMeow/rectoslab"
CONNECT_HTML = HERE / "connect.html"
ONESCROLL_HTML = HERE / "onescroll.html"      # python -m kit spaceconnect render writes it
CACHE = Path(os.environ.get("RECTOSLAB_CACHE") or Path(tempfile.gettempdir()) / "rectoslab-space")
VOXEL_UM = 9.0
CROPS = {
    "small": "Small synthetic crop, 96 voxels a side (cropsurf.synth, a few seconds)",
    "r0001": "ScrollSim 3.1 train crop r0001, easy, 256 voxels a side (about 2 minutes the first time)",
    "r0002": "ScrollSim 3.1 train crop r0002, medium, 256 voxels a side (about 2 minutes the first time)",
    "r0003": "ScrollSim 3.1 train crop r0003, hard, 256 voxels a side (about 2 minutes the first time)",
}
CAPTION = ("Synthetic data only: every crop here comes from a simulator, not from a scan. Left: the simulator's "
           "truth ink. Right: a simple training-free baseline (zcontrast: the CT minus its own blur along z), laid "
           "flat on the same sheets. The baseline tiles are model output, not a reading.")
EMPTY = (34, 38, 52)          # tile pixels with no surface sample
_LOCK = threading.Lock()
_CROP_LOCKS = {k: threading.Lock() for k in CROPS}    # one crop being made never blocks another
_DATA, _VIEWS = {}, {}


def zcontrast(ct):
    """kit.simink3d's zcontrast baseline (simink3d.baseline): the CT blurred at 1 voxel minus its own 8-voxel blur
    along z. No truth is used."""
    g = ndimage.gaussian_filter(ct.astype(np.float32), 1.0)
    return g - ndimage.gaussian_filter1d(g, 8.0, axis=0)


def crop_data(cid):
    """(ct uint8, truth float32 0..1, baseline float32 0..1, sheet patches) of one crop, made once and kept."""
    if cid not in CROPS:
        raise ValueError(f"unknown crop {cid!r}: one of {', '.join(CROPS)}")
    with _CROP_LOCKS[cid]:
        if cid in _DATA:
            return _DATA[cid]
        if cid == "small":
            ct, truth, _ev, _radial, _pitch = cropsurf.synth(96, 0)
        else:
            out = CACHE / "scrollsim"
            simink3d.make(out, split="train", count=int(cid[1:]), only=[cid], progress=None)
            ct = np.load(out / cid / "ct.npy")
            truth = np.load(out / cid / "truth" / "ink.npy")
        P = R.crop_patches(ct, VOXEL_UM)
        _DATA[cid] = (ct, truth.astype(np.float32), R.unit_range(zcontrast(ct)), P)
        return _DATA[cid]


def views(cid, half, face, mirror):
    """Both ink volumes laid flat on the crop's sheets: {truth, baseline: index}, samples (for the CT overlay)."""
    key = (cid, float(half), float(face), bool(mirror))
    with _LOCK:
        if key in _VIEWS:
            return _VIEWS[key]
    ct, truth, base, P = crop_data(cid)
    out = CACHE / "views" / f"{cid}-h{half:g}-f{face:g}-m{int(bool(mirror))}"
    res = {}
    for name, ink, note in (("truth", truth, R.SYNTH_NOTE), ("baseline", base, R.NOTE)):
        samples = R.patch_samples(P, (0, 0, 0), R.ArraySource(ink), face, half)
        res[name] = R.render_window(samples, out / name, VOXEL_UM, mirror=mirror, crop_edge=max(ct.shape), note=note,
                                    meta={"crop": cid, "synthetic": True})
        res[name]["dir"] = str(out / name)
        res["samples"] = samples
    with _LOCK:
        _VIEWS[key] = res
    return res


def tile_rgb(idx, k, scale=2):
    """Tile k of an index as RGB, empty pixels in slate, enlarged."""
    t = idx["tiles"][k]
    d = Path(idx["dir"])
    a = np.asarray(Image.open(d / t["tile"]).convert("L"))
    v = np.asarray(Image.open(d / t["tile"].replace(".png", ".valid.png"))) > 0
    rgb = np.where(v[..., None], np.repeat(a[..., None], 3, -1), np.array(EMPTY, np.uint8)).astype(np.uint8)
    im = Image.fromarray(rgb)
    return im.resize((im.width * scale, im.height * scale), Image.NEAREST)


def pair(res, k, scale=2, gap=12):
    """Truth tile and baseline tile of sheet k side by side, labeled."""
    a, b = tile_rgb(res["truth"], k, scale), tile_rgb(res["baseline"], k, scale)
    W, H = a.width + b.width + gap, max(a.height, b.height) + 22
    im = Image.new("RGB", (W, H), (246, 245, 241))
    im.paste(a, (0, 22))
    im.paste(b, (a.width + gap, 22))
    d = ImageDraw.Draw(im)
    d.text((2, 4), "truth ink (synthetic)", fill=(30, 30, 40))
    d.text((a.width + gap + 2, 4), "baseline (model output)", fill=(30, 30, 40))
    return im


def ct_slice(cid, res, k, z):
    """CT at row z of the crop, truth ink in orange, the chosen sheet's surface points at that z in cyan."""
    ct, truth, _base, _P = crop_data(cid)
    z = int(np.clip(z, 0, ct.shape[0] - 1))
    g = ct[z].astype(np.uint8)
    rgb = np.repeat(g[..., None], 3, -1).astype(np.float32)
    ink = truth[z] > 0.5
    rgb[ink] = 0.35 * rgb[ink] + 0.65 * np.array([245, 140, 40])
    if res["truth"]["tiles"]:
        grp = res["truth"]["tiles"][k]["group"]
        pts = np.concatenate([res["samples"][i]["pts"] for i in grp])
        on = pts[np.abs(pts[:, 0] - z) < 0.5]
        q = np.clip(np.rint(on[:, 1:]).astype(int), 0, np.array(ct.shape[1:]) - 1)
        rgb[q[:, 0], q[:, 1]] = (40, 210, 230)
    im = Image.fromarray(rgb.clip(0, 255).astype(np.uint8))
    s = max(1, 512 // max(im.size))
    return im.resize((im.width * s, im.height * s), Image.NEAREST)


def tile_summary(res, k):
    t, b = res["truth"]["tiles"][k], res["baseline"]["tiles"][k]
    keys = ("layout", "z", "radius_vox", "angle_rad", "shape", "points", "filled")
    out = {key: t.get(key) for key in keys if key in t}
    out.update(truth_mean=t["mean"], baseline_mean=b["mean"], sheets_in_crop=res["truth"]["sheets"],
               axis=res["truth"]["axis"], note=CAPTION)
    return out


# ---------------------------------------------------------------- API (and MCP tools)

def list_crops():
    """The synthetic crops this page can lay flat: id and a description. No real scroll data."""
    return [{"id": k, "description": v} for k, v in CROPS.items()]


def render_sheet(crop="small", sheet=0, half=2.0, face=0.0, mirror=False, z=-1):
    """Lay one synthetic crop's ink flat on its crop-local sheets and return sheet `sheet` (0 is the largest):
    a picture with the truth tile and the zcontrast baseline tile side by side, the CT row z with the sheet marked
    (z -1: the middle row), and the tile's record (z range, radius, angle range in crop voxels). Synthetic data;
    the baseline is model output, not a reading."""
    res = views(crop, float(half), float(face), bool(mirror))
    n = res["truth"]["sheets"]
    if not n:
        raise ValueError("no sheet large enough in this crop")
    k = int(np.clip(int(sheet), 0, n - 1))
    ct = crop_data(crop)[0]
    zz = ct.shape[0] // 2 if int(z) < 0 else int(z)
    return pair(res, k), ct_slice(crop, res, k, zz), dict(tile_summary(res, k), sheet=k)


# ---------------------------------------------------------------- page

CSS = """
.rs-head h1 { margin:0 0 4px; font-size:30px; letter-spacing:-0.01em; }
.rs-head p { margin:0; color:#555; max-width:70em; }
.rs-note { border-left:3px solid #e07b24; padding:6px 10px; background:#fff7ef; color:#4a3a2a; border-radius:4px; }
.dark .rs-note { background:#2a2118; color:#f3e3d2; }
.dark .rs-head p { color:#b9bccb; }
"""

HEAD = """
<meta name="description" content="Recto Slab: a 3D ink volume laid flat on crop-local sheet surfaces, with no
segment mesh, shown on synthetic ScrollSim crops. The baseline tiles are model output, not a reading.">
<meta property="og:title" content="Recto Slab">
"""


def page_head():
    """HEAD plus onescroll.html, so the page scrolls as a whole and no frame inside it keeps a scroll bar of its own."""
    return HEAD + (ONESCROLL_HTML.read_text() if ONESCROLL_HTML.exists() else "")


def build_demo():
    import gradio as gr
    with gr.Blocks(title="Recto Slab") as demo:
        gr.HTML('<div class="rs-head"><h1>Recto Slab</h1><p>A 3D ink prediction is judged on the thin slab around '
                'each papyrus sheet. This page finds the sheets inside one crop from its CT alone (no segment '
                'mesh), samples an ink volume along each sheet\'s normal, keeps the maximum over the slab, and lays '
                'each sheet flat: rows are z, columns arc length around the scroll axis estimated in the crop. The '
                'same tool runs on your own crops with <code>python -m kit.rectoslab</code>.</p></div>')
        gr.HTML(f'<p class="rs-note">{CAPTION}</p>')
        with gr.Row():
            crop = gr.Dropdown([(v, k) for k, v in CROPS.items()], value="small", label="Synthetic crop")
            sheet = gr.Slider(0, 40, value=0, step=1, label="Sheet (0 is the largest)")
            z = gr.Slider(-1, 255, value=-1, step=1, label="CT row z (-1: middle)")
        with gr.Row():
            half = gr.Slider(0, 4, value=2, step=0.5, label="Slab half thickness, voxels")
            face = gr.Slider(-3, 3, value=0, step=0.5, label="Slab center offset along the normal, voxels")
            mirror = gr.Checkbox(False, label="Mirror columns (the other reading direction)")
        go = gr.Button("Lay flat", variant="primary")
        with gr.Row():
            tiles = gr.Image(label="Sheet laid flat: truth ink and baseline", type="pil", interactive=False)
            slice_ = gr.Image(label="CT row z: truth ink orange, this sheet cyan", type="pil", interactive=False)
        rec = gr.JSON(label="Tile record")
        with gr.Accordion("How it works", open=False):
            gr.Markdown(
                "1. **Surface.** A Hessian bright-sheet filter on the crop gives a sheet probability and a normal per "
                "voxel; ridge voxels are joined into near-flat sheet pieces, each a height field (`kit.cropsurf`).\n"
                "2. **Slab.** At every surface pixel the ink volume is sampled at offsets from -half to +half voxels "
                "along the normal (step 0.5) and the maximum is kept.\n"
                "3. **Stitch and unwrap.** Touching pieces with agreeing normals and radii are joined into sheets "
                "inside the crop; each sheet is laid flat around the axis where the normals meet.\n\n"
                "Nothing is joined beyond the crop, so the tiles are crop-local charts, not a mesh. The recto side "
                "and the reading direction are not known inside a crop: use the mirror box to see the other way. "
                "The crops are ScrollSim 3.1 synthetic scrolls (`python -m kit.simink3d make OUT --split train`); "
                "the baseline is the benchmark's published zcontrast baseline.")
        gr.HTML(CONNECT_HTML.read_text() if CONNECT_HTML.exists() else "")
        gr.HTML(f'<p style="color:#777;font-size:12px">Recto Slab {VERSION}. Code Apache 2.0, '
                '<a href="https://github.com/ChaseHendrick/Scrolls">github.com/ChaseHendrick/Scrolls</a>. '
                'Synthetic data only. Model output, not a reading.</p>')
        ins = [crop, sheet, half, face, mirror, z]
        outs = [tiles, slice_, rec]
        go.click(render_sheet, ins, outs, api_name="render_sheet",
                 api_description=render_sheet.__doc__.split("\n\n")[0])
        for c in (sheet, mirror):
            c.change(render_sheet, ins, outs, api_visibility="private")
        z.release(render_sheet, ins, outs, api_visibility="private")
        demo.load(render_sheet, ins, outs, api_visibility="private")
        hidden = gr.Button(visible=False)
        o_json = gr.JSON(visible=False)
        hidden.click(list_crops, [], o_json, api_name="list_crops", api_description=list_crops.__doc__)
    return demo


def warm():
    """Make the first ScrollSim crop in the background, so a visitor rarely waits for it."""
    try:
        t = time.time()
        views("r0001", 2.0, 0.0, False)
        print(f"r0001 ready in {time.time() - t:.0f} s", flush=True)
    except Exception as exc:  # noqa: BLE001 - a failed warm-up only means the first visitor waits
        print(f"warm-up failed: {exc}", flush=True)


def launch_kwargs():
    return dict(css=CSS, head=page_head(), footer_links=["api", "gradio"], mcp_server=True, ssr_mode=False)


if __name__ == "__main__":
    if os.environ.get("RECTOSLAB_WARM", "1") == "1":
        threading.Thread(target=warm, daemon=True).start()
    build_demo().queue(max_size=32, default_concurrency_limit=2).launch(**launch_kwargs())
