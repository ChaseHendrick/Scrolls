---
title: Recto Slab
emoji: 📜
colorFrom: yellow
colorTo: indigo
sdk: gradio
sdk_version: 6.28.0
python_version: "3.12"
app_file: app.py
pinned: false
license: apache-2.0
short_description: Lay a 3D ink volume flat on crop-local sheets, no mesh
tags:
- vesuvius-challenge
- herculaneum
- ct
- ink-detection
- synthetic-data
- mcp-server
---

# Recto Slab

A 3D ink model for the [3D Ink Detection Prize](https://scrollprize.org/prizes#3d-ink-detection-prize) writes a
volume, and a volume is hard to judge by eye: strokes show on a flattened sheet. The usual flattening needs a segment
mesh, which a crop-based model does not have. Recto Slab flattens without one:

1. **Surface.** Inside one crop (at most 2.5 mm a side), a Hessian bright-sheet filter finds the papyrus sheets and
   their normals from the CT alone.
2. **Slab.** At every surface pixel the ink volume is sampled along the normal, from -2 to +2 voxels, and the
   maximum is kept: the thin slab around the sheet.
3. **Lay flat.** Touching pieces are joined into sheets inside the crop and laid flat around the scroll axis
   estimated from the normals: rows are z, columns arc length.

**This page shows synthetic data only.** Every crop is made on the Space by the ScrollSim 3.1 simulator (the
training split of the ScrollSim 3D ink benchmark) or a smaller synthetic crop. For each sheet you see the
simulator's truth ink and a simple training-free baseline (zcontrast) side by side, laid flat on the same sheet, and
the CT row with the sheet marked. The baseline tiles are model output, not a reading.

## Run it on your own crops

The same tool is `kit.rectoslab` in [github.com/ChaseHendrick/Scrolls](https://github.com/ChaseHendrick/Scrolls):

```bash
python -m kit.rectoslab synth --out OUT                     # synthetic check, no data needed
python -m kit.rectoslab crop --ct CT.npy --ink INK.npy --voxel-um 9 --out OUT
```

`crop` takes a CT crop and your model's ink volume on the same grid (values 0 to 1, or any range with `--stretch`)
and writes one PNG per sheet, a contact sheet, and `index.json`, which maps every tile pixel back to crop voxels.
`window` reads a window of an open-data OME-Zarr level by URL, after checking that it stays clear of the prize's
reserved regions (`kit.ink3dreserve`); it reads nothing unless that check says OK.

## API and MCP

`list_crops` lists the synthetic crops; `render_sheet(crop, sheet, half, face, mirror, z)` returns the side-by-side
tile, the CT row and the tile's record. The page also serves them as MCP tools.

## Limits

- The axis is taken parallel to z; the record reports the normals' z share (above 0.3, the cylinder layout is
  wrong for that crop).
- The recto side and the reading direction are not known inside a crop: tiles are seen from outside the axis, and
  the mirror box shows the other way.
- Tiles are crop-local charts, not a mesh: nothing is joined across crops.
