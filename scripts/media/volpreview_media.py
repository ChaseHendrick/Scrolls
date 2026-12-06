#!/usr/bin/env python3
"""kit volpreview's pictures for its page: real data renders of a public PHerc0139 volume, each with a sidecar JSON.

Draws, with `python -m kit volpreview`, five views of one 128 x 256 x 256 voxel box of PHerc0139 (volume
20250728140407, 9.362 um, read over HTTPS from the open-data bucket): three views, a maximum projection, a mean
projection (X-ray-like), a sweep GIF and an orbit GIF. PHerc0139 is on none of the prize lists and no labels are drawn,
so the pictures pass the public media rule (docs/media/README.md); write_guard() checks that before each is written.
Prints the docs/assets/README.md row for each file.

  python scripts/media/volpreview_media.py docs/assets/volpreview
"""

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import common  # noqa: E402

VOLUME = ("https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHerc0139/volumes/"
          "20250728140407-9.362um-1.2m-113keV-masked.zarr")
CROP = "10528:10656,2963:3219,2363:2619"
SCRIPTS = ("common.py", "volpreview_media.py")
PICTURES = (
    ("volpreview-three-views.png", ["--views", "zyx"], "still",
     "Three gray CT panels side by side, each captioned with the volume name, level 0 and the slice position: a z "
     "slice of many thin papyrus layers running top to bottom with a few bright specks, and y and x slices through "
     "the same box.",
     "kit volpreview --views zyx: the z, y and x slices through the middle of one box of PHerc0139."),
    ("volpreview-mip.png", ["--mip"], "still",
     "One gray panel: the brightest voxel along z through the box, a fibrous gray texture with many small bright specks and two larger bright patches.",
     "kit volpreview --mip: the maximum along z through the same box."),
    ("volpreview-xray.png", ["--mip", "--project", "mean"], "still",
     "One gray panel: the mean along z through the box, a soft X-ray-like view of the layers.",
     "kit volpreview --mip --project mean: the mean along z through the same box, like a radiograph."),
    ("volpreview-sweep.gif", ["--sweep", "24"], "gif",
     "An animation of 24 z slices stepping down through the box, the papyrus layers shifting from frame to frame.",
     "kit volpreview --sweep 24: z slices across the box, as a looping GIF."),
    ("volpreview-orbit.gif", ["--orbit", "24"], "gif",
     "An animation of a short, wide panel: the box's maximum projection seen from the side, turning about the z axis in 24 steps, bright specks moving across it.",
     "kit volpreview --orbit 24: the box's maximum projection turning about z, as a looping GIF."),
)
DATA = {"scan": "PHerc0139", "voxel_size": "9.362 um", "labels": "none", "credit": common.DATA_CREDIT,
        "volume": "20250728140407", "box": f"z, y, x {CROP} (level-0 voxels)"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out_dir", help="folder for the pictures and sidecars, normally docs/assets/volpreview")
    a = ap.parse_args(argv)
    from kit import volpreview
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, flags, kind, alt, caption in PICTURES:
        out = out_dir / name
        caption = (f"Real data render: {caption} Volume 20250728140407 of PHerc0139, 9.362 um, box z, y, x {CROP}; "
                   f"no labels. {common.DATA_CREDIT}.")
        meta = {"label": "Real data render", "alt": alt, "caption": caption, "license": common.DATA_LICENSE,
                "data": DATA, "sources": [VOLUME]}
        common.write_guard(meta["label"], out, meta)
        volpreview.main([VOLUME, "--crop", CROP, *flags, "-o", str(out)])
        w, h = common.media_size(out)
        common.size_guard(out, w)
        rec = common.output_record(out, w, h, kind=kind, format=out.suffix[1:])
        cmd = f"python -m kit volpreview {VOLUME} --crop {CROP} {' '.join(flags)} -o {out_dir.as_posix()}/{name}"
        common.write_sidecar(out.with_suffix(".json"), meta, [rec], scripts=SCRIPTS, command=cmd,
                             extra={"made_by": "python scripts/media/volpreview_media.py " + out_dir.as_posix()})
        print(f"| [`volpreview/{name}`](volpreview/{name}) | {w} x {h} pixels | {out.stat().st_size:,} | "
              f"Real data render | {common.DATA_LICENSE} | {caption} Sidecar: [`{out.stem}.json`](volpreview/"
              f"{out.stem}.json). |")


if __name__ == "__main__":
    main()
