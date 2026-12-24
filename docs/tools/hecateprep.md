# hecateprep: resample a render to 9.6 µm for Hecate, and Hecate's map back

`python -m kit hecateprep prep` resamples a surface volume to the 9.6 µm, 16-plane stack that the Hecate ink model reads; `back` resizes Hecate's map to the render's grid as a map `kit auc` can score.

| Field | Value |
| --- | --- |
| Id | `hecateprep` |
| Status | Current |
| Kind | kit command, kit module |
| Area | Ink maps and models |
| Run | `python -m kit hecateprep prep`, `python -m kit hecateprep back`, `from kit import hecateprep` |
| Code | `kit/hecateprep.py` |
| Tests | `tests/test_hecateprep.py` |
| Needs | Python 3.10 or newer and numpy (`--help` runs without it). Optional: zarr (without it kit's own reader opens zarr v2 and unsharded v3) and tifffile (needed in `back` to read a TIFF map or mask; without it kit's own code reads uint8 layer TIFFs and writes the uint16 TIFF). No OpenCV. Hecate itself is not included and not run |
| Runs on | Any CPU: see Cost and time |
| Network | None. A URL is refused; fetch the data first with `python -m kit fetch` |
| Writes | `prep`: the zarr v2 group OUT. `back`: the map file OUT (`.tif`, `.tiff` or `.png`), replacing any file of that name. Both create OUT's parent folders and build the output under a hidden name beside OUT (`.OUT.partial-XXXXXXXX`), then rename it |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-24 |
| License | `prep` is a port of MIT-licensed code, Copyright (c) 2026 Erwin Nieuwlaar ([source](https://github.com/Nieuwlaar/pherc343-first-letters/blob/e8370f1f88a211166056df62ea6fcfffe4a1063e/ink/scripts/hecate_prep.py)): the notice is in the module's docstring and in [NOTICE](../../NOTICE). The rest is under this repository's [Apache License 2.0](../../LICENSE) |
| Checked | 2026-12-24 against commit `22c89de` |

## What it does

[Hecate](https://huggingface.co/scrollprize/hecate) is an ink model published by the Vesuvius Challenge team (`scrollprize` on Hugging Face). Its 9.6 µm checkpoint, `hecate_9.6um.pth` with the script `hecate.py`, reads a uint8 stack sampled at 9.6 µm in x, y and depth, and takes 16 depth planes from its middle. Its model card says that the script does not resample (Sourced fact, card opened 2026-12-24). A render (surface volume) is usually on its own scan's grid, so it has to be resampled first, and the map Hecate writes has to be resampled back before it can be compared with labels or other maps on the render's grid.

`prep` does the first step. It is a port of `ink/scripts/hecate_prep.py` by Erwin Nieuwlaar, from [the author's repository](https://github.com/Nieuwlaar/pherc343-first-letters) at commit `e8370f1f`. It takes 16 planes, 9.6 µm apart, around a window center, each a linear blend of the two nearest layers. It then resizes each plane in x and y by OpenCV's area or bilinear rule, rewritten in numpy, and cuts the values to uint8.

`back` does the second step and is not part of the ported script. It resizes the map with bilinear interpolation and writes uint16: `1 + round(p * 65534)` on valid pixels and `0` elsewhere. [auc](auc.md) leaves out pixels that are exactly 0, so a plain copy of `p` would drop every pixel that Hecate called certain background.

It does not run Hecate, choose a depth, flatten a mesh or score anything. A converted map is still a Hecate map: model output, not a reading.

### The two sides

`hecate.py` has a forward run and a `--reverse` run, which flips the whole depth first. With exactly 16 prepared planes both runs see the same window in opposite order. One of them sees the layers in the direction the model is meant for (here the reading side). The other is the blind side, the control. The scripts published beside the ported one name `--reverse` the reading side for renders whose layer index increases away from the scroll axis (`--order noflip`). For the opposite layer order (`--order team`) the two swap (Interpretation). Both actions print which is which when `--order` is given. Check it on a segment with labels before you rely on it.

## When to use it

- Before running Hecate's 9.6 µm checkpoint on a render whose pixels or layers are not 9.6 µm apart: `prep`.
- After Hecate: `back`, to put its map on the render's grid for [auc](auc.md) or [ensemble](ensemble.md).

Do not use it:

- For ink models that read the render's own grid.
- For Hecate's 2.4 µm checkpoint: the window of 16 planes is the 9.6 µm model's.
- On a render whose pixel size differs along x and y, such as one of an unflattened mesh. One `--native-um` cannot describe it. Check the mesh with `python -m kit tifxyz stretch` ([tifxyz](tifxyz.md)).
- On a store that was only partly downloaded: a missing zarr chunk reads as zeros, with no error.

## Quick start

```bash
python -m kit hecateprep prep RENDER STACK.zarr --native-um UM --depth 0 --order team
# run hecate.py forward and with --reverse on STACK.zarr, then for each map:
python -m kit hecateprep back MAP.png OUT.tif --valid-from RENDER --depth 0 --order team
```

- `RENDER`: the surface volume: a local zarr group (array `0`), a bare zarr array, or a folder of uint8 layer TIFFs (`00.tif`, `01.tif`, ...).
- `STACK.zarr`: a new output path.
- `UM`: the render's pixel size in µm.
- `MAP.png`: one map written by `hecate.py`. `OUT.tif`: the uint16 map to score.
- `team` or `noflip`: the render's layer order (see `--order`).

On made-up data (28 layers of 300 x 260 random values with 10 blank rows, and a random picture in place of Hecate's map, 2026-12-24) the two commands with `UM` 9.362 printed, without the closing note on the convention:

```
written STACK.zarr (16, 293, 254) xy 9.3620 um -> scale 0.975208 (INTER_LINEAR semantics, path linear-float64) z 9.3620 um -> step 1.025422 layers (= 9.6000 um) z 5.81..21.19 (center 13.50)
order team: the reading side is hecate.py forward, the blind side hecate.py --reverse

OUT.tif: 300 x 260 uint16 from the 293 x 254 map (bilinear, cv2.INTER_LINEAR semantics, path linear-float64); 75400 of 78000 px valid, 1 of them p = 0 (kept as 1); uint16: 1 + round(p * 65534) on valid pixels, 0 elsewhere
depth 0 on a 28-layer team render: z_center 13.50
order team: the reading side is hecate.py forward, the blind side hecate.py --reverse
```

It worked when the exit code is 0, `prep` reports 16 planes and a z range inside the render, and `back` reports the render's own height and width with about the number of valid pixels you expect.

## Checks and controls

- **What was tested:** made-up arrays only. The tests compare the resizes with cases worked out by hand, with `kit rowscore`'s area weights and with scipy's bilinear zoom, and `prep` with a direct whole-plane computation.
- **What was not checked:** this copy was not compared with OpenCV or with the ported script, not run on scan data, and not run together with Hecate. ARM machines were not tested. Expect bilinear results to differ from OpenCV's by one gray level on some pixels, because the last step truncates.
- **The control for a score:** run Hecate both ways, carry both maps back, and give [auc](auc.md) the blind-side map as `--control`. The blind side should sit near or below 0.5. If it scores like the reading side, the score does not show ink on this sheet.
- **Refusals:** `prep` refuses a window that leaves the stack and a crop that leaves the layer. `back` refuses a map whose shape is not one scale of the render's grid, which catches most forgotten crops but not a crop with the same proportions as the whole.

Claim label: Model output, for every Hecate map carried back and every score on it. The resampled stack makes no claim.

## Commands and options

### `python -m kit hecateprep prep`

```
usage: python -m kit hecateprep prep [-h] --native-um NATIVE_UM
                                     [--native-um-z NATIVE_UM_Z]
                                     [--target-um TARGET_UM]
                                     [--z-center Z_CENTER] [--depth DEPTH]
                                     [--order {noflip,team}] [--layers LAYERS]
                                     [--linear {float64,opencv}] [--nz NZ]
                                     [--crop Y0 X0 H W] [--level LEVEL]
                                     [--force] [--json]
                                     src out
```

Give either `--z-center`, or `--depth` with `--order`, not both.

| Option | Default | Meaning |
| --- | --- | --- |
| `src` | required | Surface volume, uint8, (layers, height, width): zarr group (array `--level`), bare zarr array, or folder of `00.tif`, ...; local only |
| `out` | required | Output zarr v2 group (array `"0"`). It may not be the source, hold it or lie inside it |
| `--native-um NATIVE_UM` | required | Pixel size of the render in x and y, in µm |
| `--native-um-z NATIVE_UM_Z` | none | Spacing of the render's layers in µm; none means `--native-um` |
| `--target-um TARGET_UM` | `9.6` | Output voxel size in µm |
| `--z-center Z_CENTER` | none | Window center as a layer index, which may be fractional |
| `--depth DEPTH` | none | Depth d in layers from the render's center, + away from the scroll axis; needs `--order` |
| `--order ORDER` | none | `noflip`: the layer index increases away from the scroll axis (`vc_render_tifxyz` without `--flip-normals`), center (N - 1) / 2 + d. `team`: it increases toward the axis (the Vesuvius Challenge team's order, `--flip-normals`), center (N - 1) / 2 - d |
| `--layers LAYERS` | none | The render's layer count, as a check: it must equal the source's |
| `--linear LINEAR` | `float64` | Arithmetic of the bilinear resize: `float64`, or `opencv` for the float32 steps of OpenCV's own source code |
| `--nz NZ` | `16` | Planes to write. Keep 16: `hecate.py` refuses fewer, and with an odd number above 16 its two runs see windows one plane apart |
| `--crop Y0 X0 H W` | none | Window of the render in its own pixels: top row, left column, height, width |
| `--level LEVEL` | `0` | Array of a zarr group, by its name inside the store |
| `--force` | off | Replace an existing OUT that is a zarr store. The whole store is removed, every array in it, not only array `0`. Refused when the folder holds anything else, such as a note, a picture or a link. If OUT is itself a link, only the link is removed |
| `--json` | off | Print the summary as JSON |

### `python -m kit hecateprep back`

```
usage: python -m kit hecateprep back [-h] [--shape H W]
                                     (--valid-from SURFACE | --mask FILE |
                                     --all-valid) [--crop Y0 X0 H W]
                                     [--level LEVEL] [--depth DEPTH]
                                     [--order {noflip,team}] [--layers LAYERS]
                                     [--linear {float64,opencv}] [--json]
                                     map out
```

Exactly one of `--valid-from`, `--mask` and `--all-valid` is required. `--depth`, `--order` and `--layers` change only the printed convention, not the map.

| Option | Default | Meaning |
| --- | --- | --- |
| `map` | required | Hecate's map: 8 or 16-bit gray PNG, or a uint8, uint16 or float TIFF |
| `out` | required | Output map, uint16, `.tif`, `.tiff` or `.png`; an existing file is replaced without asking. It may not be an input or lie inside `--valid-from` |
| `--shape H W` | none | Height and width of the render's grid; none means the mask's. Required with `--all-valid` |
| `--valid-from SURFACE` | none | Surface volume; a pixel is valid where it is above 0 in every layer |
| `--mask FILE` | none | Mask image on the render's grid, valid where above 0 |
| `--all-valid` | off | Every pixel is valid (needs `--shape`) |
| `--crop Y0 X0 H W` | none | The window the map covers, as given to `prep`; only with `--valid-from` |
| `--level LEVEL` | `0` | Array of a zarr group, for `--valid-from` |
| `--depth DEPTH` | none | As for `prep`; needs `--order`, and a layer count from `--layers` or `--valid-from` |
| `--order ORDER` | none | `noflip` or `team`, as for `prep` |
| `--layers LAYERS` | none | The render's layer count; none means `--valid-from`'s, which it must otherwise equal |
| `--linear LINEAR` | `float64` | As for `prep` |
| `--json` | off | Print the summary as JSON |

## Python API

```python
from kit import hecateprep as hp
r = hp.prep("render.zarr", "stack.zarr", 9.362, depth=0, order="team")
b = hp.back("map.png", "map.tif", valid_from="render.zarr")
```

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `HecatePrepError()` | | | A `kit.verify.VerifyError` for anything the caller can fix |
| `z_center_for(depth, order, layers)` | float: the window center as a layer index | `HecatePrepError` for an unknown order, a depth that is not finite or a bad layer count | (N - 1) / 2 + d for `noflip`, (N - 1) / 2 - d for `team` |
| `convention(depth=None, order=None, layers=None)` | dict: `note`; with `order` also `order`, `order_means`, `reading_side`, `blind_side`; with `depth` also `depth`, `layers`, `z_center` | `HecatePrepError` | What both actions print |
| `Resize(h_in, w_in, h_out, w_out, interpolation, linear='float64')` | A resizer: `mode`, `rows_for(o0, o1)` (source rows needed), `apply(rows, i0, o0, o1)` (output rows) | `HecatePrepError` | One float32 plane, band by band |
| `resize(plane, shape, interpolation=INTER_LINEAR, linear='float64')` | float32 array of `shape` | `HecatePrepError` | The whole plane at once; `INTER_LINEAR = 1`, `INTER_AREA = 3` |
| `Source(path, level='0')` | A reader: `kind`, `shape`, `window`, `set_window(crop)`, `read(l0, l1, r0, r1)`, `valid_mask()`, `parts()` (the folder or files read) | `HecatePrepError` | Reads only the layers and rows asked for |
| `prep(src, out, native_um, native_um_z=None, target_um=TARGET_UM, z_center=None, nz=NZ, crop=None, level='0', depth=None, order=None, layers=None, force=False, linear='float64')` | dict: the summary under Outputs | `HecatePrepError`, `OSError` | A run that fails leaves no store |
| `format_prep(r)` | str: the text `prep` prints | | |
| `back(map_path, out, shape=None, valid_from=None, mask=None, all_valid=False, crop=None, level='0', depth=None, order=None, layers=None, linear='float64')` | dict: the summary under Outputs | `HecatePrepError`, `VerifyError` when tifffile is missing, `OSError` | A run that fails keeps an older OUT |
| `format_back(r)` | str: the text `back` prints | | |
| `build_parser(p)` | The argparse parser `p` with both actions added | | `kit/cli.py` calls it |
| `cmd_hecateprep(args)` | int: 0, or 2 after printing `error: MESSAGE` | | |

## Inputs

- **Surface volume:** uint8, (layers, height, width). In a folder of TIFFs only files named by digits count (`00.tif`, not `layer_00.tif`), in numeric order and without a gap. Only the digits 0 to 9 count. For `prep` the layers must cover the window: 16 planes at 9.6 µm span 15 x 9.6 / `--native-um-z` layers, 15.4 at 9.362 µm.
- **Zarr stores:** v2 or v3. The metadata is checked before any data is read. Only chunks stored plain or with blosc, zstd, gzip, zlib or lz4 are read (in v3 also under their `numcodecs.` names, with crc32c and in shards); any other codec or filter is refused.
- **Size limits:** a plane or map may have up to 2^30 pixels and 2^20 on a side, a volume up to 10,000 layers, and `--valid-from` reads up to 2^36 voxels. The two grids may differ by a factor of up to 16. Use `--crop` on larger renders.
- **Pixel and layer size:** µm, from 0.05 to 1000. The tool cannot check that they are true; a wrong number gives a wrong stack without an error.
- **Hecate's map:** `hecate.py` writes an 8-bit gray PNG of `round(255 * p)`, read here as `v / 255`. A uint16 map is read as `v / 65535` and a float map as stored, 0 to 1. Its shape must be one scale of the render's grid (or of the crop), give or take a pixel.
- **PNG files:** 8 or 16-bit, not interlaced, no palette. A color PNG passes only when its channels are equal, and an alpha channel only when it is opaque.
- **TIFF files:** one page with one sample per pixel.

## Outputs

`prep` writes a zarr v2 group with array `0`: uint8, (`nz`, h', w'), h' = max(1, round(H x s)) and w' likewise, s = `native_um` / `target_um`, chunks (`nz`, 256, 256), zlib level 1. Its attributes are `hecate_prep`, with the ported script's fields, and `kit_hecateprep`, with this tool's settings. `hecate_prep.src` holds the source path as you typed it, so check it before you share the store.

The summary of `prep` (`--json` for the object):

| Field | Type | Meaning |
| --- | --- | --- |
| `out`, `source`, `source_kind` | str | Paths, and `zarr` or `tiff` |
| `shape`, `source_shape` | list of int | Output (nz, h', w') and source (layers, H, W) |
| `crop` | list of 4 int or null | The crop given |
| `native_um`, `native_um_z`, `target_um` | float | µm |
| `xy_scale` | float | `native_um` / `target_um` |
| `interp` | int | 3 (area, scale under 0.95) or 1 (bilinear) |
| `resize`, `linear` | str | The resize path taken and the bilinear arithmetic |
| `z_step_layers` | float | Layers per output plane |
| `z_center`, `z_positions` | float, list of float | Window center and each plane's place, as layer indexes |
| `layers_read` | list of 2 int | First and last layer read |
| `convention` | object | `note`; with `--order` also `order`, `order_means`, `reading_side`, `blind_side`, `depth`, `layers`, `z_center` |

`back` writes a uint16 map on the render's grid (or the crop's), as a zlib TIFF (uncompressed without tifffile) or a 16-bit gray PNG. Its summary:

| Field | Type | Meaning |
| --- | --- | --- |
| `out`, `map` | str | Paths |
| `map_shape`, `shape` | list of int | Height and width of the map and of the output |
| `resize`, `linear` | str | As for `prep` |
| `valid_from`, `mask` | str or null | The source of the valid pixels |
| `all_valid` | bool | Whether `--all-valid` was given |
| `crop` | list of 4 int or null | The crop given |
| `valid_px`, `px` | int | Valid pixels and all pixels |
| `valid_px_p0` | int | Valid pixels where p is 0, kept as 1 |
| `encoding` | str | `uint16: 1 + round(p * 65534) on valid pixels, 0 elsewhere` |
| `convention` | object | As for `prep` |

| Exit code | Meaning |
| --- | --- |
| `0` | The output was written |
| `2` | Refused: `error: MESSAGE` on stderr and no output, or a wrong argument |

## Failure modes

`PATH`, `N` and other capitals stand for the values in a message.

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `numpy is required for python -m kit hecateprep ...`, `tifffile is required for python -m kit hecateprep ...` | The package is missing | Install it, as the message says |
| `kit hecateprep reads local zarr only: ...` | A path is a URL | Fetch the data with `python -m kit fetch`, then give the local path |
| `PATH: not found` | No such source | Check the path |
| `PATH: neither a zarr store nor a folder of numbered layer TIFFs (00.tif, ...)` | The source has another layout | Give a zarr store or a folder of numbered TIFFs |
| `cannot open PATH as zarr: ...`, `PATH: opened as ..., but its metadata says SHAPE` | The store is damaged, or kit's own reader does not know its format | Check the store; install zarr |
| `cannot read the zarr metadata of PATH: ...` (such as `the metadata is not an object`, `node_type 'X'`), `cannot use the zarr metadata of PATH: TYPE: ...` (such as `shape SHAPE with chunks CHUNKS`, `chunks CHUNKS are too large`, `codecs is not a list`, `a shard without a configuration`), `PATH has both zarr v2 and v3 metadata; remove one` | The metadata is damaged, impossible (such as a negative shape) or ambiguous | Fetch or write the store again |
| `PATH: codec 'NAME' is not read here; only blosc, zstd, gzip, zlib, lz4 are` | Another codec or a filter | Write the store again with one of these |
| `--level 'L' is not the name of an array inside the store` | An empty name, a full path or `..` | Give a name such as `0` |
| `PATH: zarr group has no array 'L'; it has [...]`, `PATH: 'L' is a zarr group, not an array` | `--level` names no array | Pick one of the arrays |
| `PATH: the volume is empty, shape SHAPE` | A side is 0 | Check the render |
| `PATH: N layers, over the limit of 10000; this is a surface volume's reader`, `PATH: N layers of H x W px are too many to read; work on a --crop` | Not a surface volume, or too large for `--valid-from` | Check the source, or give `--crop` |
| `NAME would be H x W px, over the limit of 1073741824 px and 1048576 px a side; work on a --crop`, `PATH: an image of shape SHAPE is too large` | A wrong size, or a very large render | Check the sizes, or give `--crop` |
| `error: not enough memory; work on a --crop (...)` | The machine ran out of memory | Give `--crop` |
| `PATH: expected (layers, height, width), got shape SHAPE`, `PATH: expected uint8 layers, got DTYPE`, `PATH: expected a 2D uint8 layer, got DTYPE SHAPE` | The source is not a uint8 stack | Convert it first |
| `PATH: A.tif is followed by B.tif; the layer numbers must be consecutive, one file each` | A layer is missing or there twice | Complete the folder |
| `PATH: layer shape SHAPE differs from the first layer's SHAPE` | Layers of different sizes | Render the folder again |
| `cannot read PATH: ...` | A damaged file, a missing file or a missing codec | Check the file; compressed TIFFs may need imagecodecs |
| `crop y0 Y x0 X h H w W leaves the H x W layer` | `--crop` reaches outside | Shrink the crop |
| `--native-um must be from 0.05 to 1000 um, not X` (also `--native-um-z`, `--target-um`) | Not a plausible size | Give the size in µm |
| `--native-um A and --target-um B are more than 16 times apart`, `PATH: the H x W map and the H x W render grid are more than 16 times apart` | The two grids do not belong together | Check the sizes |
| `--depth must be a finite number, not X`, `--z-center must be a finite number, not X` | NaN or infinite | Give a number |
| `--nz must be from 1 to 256, not N` | `--nz` outside the range | Keep 16 |
| `give --z-center or --depth with --order, not both`, `give --z-center, or --depth with --order`, `--depth and --order go together`, `--layers only goes with --depth and --order` | The window is named twice, half or not at all | Give `--z-center` alone, or `--depth` with `--order` |
| `--layers N but PATH has M layers; the depth convention counts from the center of the whole render, so give the render itself` | The source may be cut in depth | Give the whole render |
| `order must be one of noflip, team, not 'X'`, `the render's layer count must be a whole number from 1 to 10000, not X` | Wrong values from Python | Fix the call |
| `z window A..B lies outside 0..N ...` | The planes leave the render | Use a smaller depth or a render with more layers |
| `OUT PATH overlaps the input PATH; write somewhere else` | OUT is an input, holds one or lies inside one, links followed | Choose another OUT |
| `PATH exists; pass --force to replace it` | `prep`'s OUT exists | Add `--force` or choose another OUT |
| `PATH exists and is not a zarr store; not replacing it`, `PATH holds FILE, which is not part of a zarr store; not replacing it` | `--force` would remove something else | Choose another OUT, or move FILE away |
| `PATH: write .tif, .tiff or .png`, `PATH is a folder; give a file name` | `back`'s OUT has another ending or is a folder | Name a file with one of these endings |
| `PATH: expected a 2D map, got shape SHAPE` (or `2D mask`) | A TIFF with several pages or channels | Give one 2D image |
| `PATH: a Hecate map is uint8, uint16 or float, not DTYPE` | Another data type | Give the map Hecate wrote |
| `PATH: the float map holds NaN or infinite values; Hecate writes none`, `PATH: the float map runs from A to B; probabilities run from 0 to 1` | A float map that is not a probability | Give the map Hecate wrote, or divide it by its full scale |
| `PATH: the PNG is cut short`, `the PNG does not start with its header`, `the PNG is damaged: a chunk's checksum does not match`, `the PNG's pixel data is damaged: ...`, `the PNG's pixel data does not fill its W x H px`, `PNG row R has the unknown filter type T` | A damaged PNG | Copy or write it again |
| `cannot use a W x H PNG of bit depth D, color type C, interlace I; save it as 8 or 16-bit gray without interlacing` | A palette, 1-bit, interlaced or empty PNG | Save it as gray |
| `the PNG is a color picture, its channels differ; a map or mask is gray`, `the PNG has transparent pixels; save it as plain gray` | An overlay or a cut-out picture | Give the gray map or mask |
| `give exactly one of --valid-from SURFACE, --mask FILE or --all-valid`, `--crop goes with --valid-from (the surface window the map covers)` | Options that do not fit together | Give one source of valid pixels |
| `--shape (H, W) differs from the validity mask's (H, W)`, `--all-valid needs --shape H W (the render grid)`, `--shape H W: the render grid needs at least one pixel` | The grid is missing or wrong | Give the render's height and width |
| `PATH: the H x W map is not one scale of the H x W render grid (scales A and B); a map of a crop needs the crop (--valid-from with --crop, or a mask and --shape of the crop)` | Usually a map of a crop set on the whole render | Give the `--crop` used in `prep` |
| `--depth needs --layers N (or --valid-from, whose layer count is used)`, `--depth needs --order (noflip or team): the sign of d flips between them` | `back` cannot name the window | Add the option |
| `cannot resize H x W to H x W`, `linear arithmetic must be one of float64, opencv, not 'X'`, `interpolation N is not INTER_LINEAR (1) or INTER_AREA (3)`, `rows are N wide, the resize expects M`, `expected a 2D plane, got shape SHAPE`, `row N is not on a chunk boundary` | Wrong values from Python | Fix the call |

## How it works

**prep**, steps 1 to 4 as in the ported script:

1. Plane i sits at layer `z_center + (i - (nz - 1) / 2) * step`, with `step = target_um / native_um_z`.
2. Each plane is `layer[lo] * (1 - f) + layer[lo + 1] * f` in float32, with `lo` the layer below and `f` the fraction above it.
3. Each plane is resized by `s = native_um / target_um`: OpenCV's `INTER_AREA` when `s` is under `SHRINK_BELOW` (0.95), `INTER_LINEAR` otherwise. Both are rewritten in numpy after OpenCV's `resize.cpp`; the module's docstring gives the details.
4. The result is clipped to 0 to 255 and truncated, not rounded, to uint8. A constant area can lose one gray level this way.
5. The store is written in bands of `CHUNK` (256) rows under a hidden name and renamed when complete.

**back** decodes the map to p, resizes it with the bilinear rule, clips it to 0 to 1 and writes `1 + round(p * 65534)` where the mask is valid.

## Cost and time

- 28 layers of 4,000 x 4,000 random values, zarr (2026-12-24, 4-core x86_64 cloud container, one run each): `prep` 12.5 s at 9.362 µm (bilinear) and 7.2 s at 8.64 µm (area), `back` 2.3 s. The whole test process peaked at 550 MB.
- The quick start's small example: about 0.7 s per command, same machine.
- PNG rows stored with the Average or Paeth filter are decoded in plain Python, about 0.2 s per million pixels. `hecate.py` writes the Sub filter, which is fast.
- Hecate itself needs far more time, and usually a GPU. Not measured here.

## For agents

- **Command:** `python -m kit hecateprep prep RENDER STACK.zarr --native-um UM --depth D --order team --json`, then after Hecate `python -m kit hecateprep back MAP.png OUT.tif --valid-from RENDER --depth D --order team --json`. On a crop give both the same `--crop Y0 X0 H W`.
- **Parse:** `prep`: `shape`, `z_positions`, `convention.reading_side` and `convention.blind_side`. `back`: `shape`, `valid_px`, `valid_px_p0`.
- **Rerun:** `prep` refuses an existing OUT without `--force`. `back` replaces OUT. The same input and options give the same values.
- **Success:** exit 0; `prep`'s `shape` starts with 16; `back`'s `shape` is the render's grid or the crop's.
- **Not a pass:** a score without the blind side as control; a map carried back with `--all-valid` where the render has blank pixels; a stack made with a guessed `--native-um` or `--order`.
- **Go-ahead:** Nothing.
- **Never:** call a converted map a reading, or say that letters were found.

## Tests

```bash
python -m unittest tests.test_hecateprep -v
```

66 tests on made-up arrays, about 3 s. They cover the resizes, the plane positions, both layer orders, crops, the output format, the PNG reader, damaged and odd input, and that no input or older output is lost. They do not run OpenCV, the ported script or Hecate, and they use no scan data.

## History

- 2026-12-24: first public version (added after `22c89de`).

## Related

- [auc](auc.md): scores the map `back` writes, with the blind side as control.
- [ensemble](ensemble.md): combines several maps on one grid.
- [tifxyz](tifxyz.md): checks a mesh's stretch before you trust one pixel size.
- [fetch](fetch.md): downloads a surface volume to read it locally.
