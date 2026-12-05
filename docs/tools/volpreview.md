# volpreview: quick looks at a volume without a viewer

`python -m kit volpreview` draws a slice, several axes side by side, a sweep GIF, a projection, an orbit GIF, a mask overlay or a side-by-side comparison of a local or remote OME-Zarr to a PNG or GIF, reading only the chunks it draws.

| Field | Value |
| --- | --- |
| Id | `volpreview` |
| Status | Current |
| Kind | kit command, kit module |
| Area | Viewers and apps |
| Run | `python -m kit volpreview`, `python -m kit.volpreview`, `from kit import volpreview` |
| Code | `kit/volpreview.py`, `kit/cli.py` (`build_parser`) |
| Tests | `tests/test_volpreview.py` |
| Needs | Python 3.10 or newer, numpy, zarr 3 and Pillow. URLs also need fsspec, aiohttp and requests; `s3://` URLs need s3fs |
| Runs on | Any CPU. A 128 x 256 x 256 voxel crop of a public scan over HTTPS: 2.4 s for three views, 5.5 s for a 12-frame orbit (measured 2026-12-05, 4-core cloud container) |
| Network | None for local zarrs. For a URL it reads the zarr metadata and the chunks inside the drawn box from that host, such as `vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com` (anonymous) |
| Writes | The one PNG or GIF named by `-o` (its folder is created). Nothing else |
| Go-ahead | Not needed. Pictures of prize-eligible scrolls stay private; public pictures follow [the public media rule](../media/README.md) |
| Released | Public `main` from the change that adds it, a line of the Scrolls kit release entry |
| Checked | 2026-12-05 against commit `fbf3687` |

## What it does

Looking at a few slices of a volume usually means opening a viewer or writing a script. `kit volpreview` draws them straight to a file: a slice along z, y or x at a voxel index or a fraction of the crop, the three axes side by side, a sweep of slices as a GIF, a maximum or mean projection through the crop, an orbit (the projection turning about z) as a GIF, a mask or prediction drawn in red over the volume, and several volumes side by side for comparison.

It reads only the chunks inside the drawn box, at the finest pyramid level whose drawn sides fit `--max-size`, so a remote OME-Zarr of a whole scroll costs only the chunks in view. Contrast is stretched to the 0.5 and 99.5 percentiles of the middle frame, leaving a zero background out when masked volumes have one; `--range` fixes it instead.

It draws what is stored. An overlay of a prediction is model output, not a reading; the picture does not say whether the prediction is right.

It started as `vesuvius.preview` in Chase Hendrick's villa branch `qol-oct24` (villa PR 2295, closed unmerged). The port swaps villa's zarr helpers and data catalog for `zarr.open`; give a path or URL instead of `scroll:ID`.

## When to use it

- A first look at a crop before a heavier job, to check that the box holds papyrus.
- A GIF sweep or orbit for a PR, an issue or notes (check the media rule first).
- Checking that a mask, label or prediction lines up with its volume (`--overlay`).
- Comparing two volumes or two versions of a volume, with the same crop and contrast.

Do not use it:

- To browse a whole scroll interactively: use VC3D or [volumeview](volumeview.md).
- To copy a box of chunks for other tools: use [zarrbox](zarrbox.md).
- For a tifxyz segment's surface: use [tifxyz](tifxyz.md) `preview`.

## Quick start

```bash
python -m kit volpreview URL --crop 4096:4224,3456:3712,5120:5376 --views zyx -o three.png
```

`URL` is an OME-Zarr path or URL, such as a volume under `https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/`. Run on a public PHerc0009B volume (not prize-eligible) on 2026-12-05, it printed:

```
wrote three.png
```

![Three views of one box of PHerc0139](../assets/volpreview/volpreview-three-views.png)

It worked when the file opens and shows three panels, each captioned with the volume's name, the level read and the slice position.

More pictures, all from the same public PHerc0139 box (`scripts/media/volpreview_media.py`, Real data render, Vesuvius Challenge open data, CC BY-NC 4.0): [maximum projection](../assets/volpreview/volpreview-mip.png), [mean projection](../assets/volpreview/volpreview-xray.png), [sweep](../assets/volpreview/volpreview-sweep.gif), [orbit](../assets/volpreview/volpreview-orbit.gif).

## Checks and controls

The tests draw a known volume (a ramp, a single bright voxel) and require the PNG's pixels to equal the stored voxels after the fixed contrast stretch, a single voxel to stay in the middle of the orbit at every angle, a mask to turn only its own pixels red, and a mask of another shape to be refused. A wrong axis, level or crop changes the pixels and fails them.

Scope: a drawing tool. It is checked for drawing the stored voxels at the right place; it makes no claim about what the volume shows.

Claim label: None (a drawing tool; an overlay of a prediction is Model output)

## Commands and options

### `python -m kit volpreview`

```
usage: python -m kit volpreview [-h] -o OUTPUT [--axis {z,y,x}]
                                [--views VIEWS] [--at AT] [--crop CROP]
                                [--level LEVEL] [--max-size MAX_SIZE]
                                [--sweep N | --mip | --orbit N]
                                [--project {max,mean}] [--overlay OVERLAY]
                                [--alpha ALPHA] [--range LO HI] [--fps FPS]
                                [--no-labels]
                                inputs [inputs ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `inputs` | required | OME-Zarr or zarr path or URL |
| `--output OUTPUT` | required | output .png or .gif |
| `--axis AXIS` | `z` | slice axis (default z) |
| `--views VIEWS` | none | several axes side by side, such as zyx (overrides --axis) |
| `--at AT` | none | slice position: a voxel index, or a fraction such as 0.3 (default: middle) |
| `--crop CROP` | none | Z0:Z1,Y0:Y1,X0:X1 in full-resolution voxels |
| `--level LEVEL` | none | pyramid level to read (default: finest that fits --max-size) |
| `--max-size MAX_SIZE` | `1024` | largest side of each panel, in pixels |
| `--sweep N` | none | GIF of N slices across the crop |
| `--mip` | off | project the crop along the axis (see --project) |
| `--orbit N` | none | GIF of N projections turning about z |
| `--project PROJECT` | `max` | projection for --mip and --orbit: max, or mean for an X-ray-like view |
| `--overlay OVERLAY` | none | mask or prediction of the same shape, drawn in red where > 0 |
| `--alpha ALPHA` | `0.45` | overlay opacity (default 0.45) |
| `--range LO HI` | none | fixed contrast range |
| `--fps FPS` | `8` | GIF frames per second (default 8) |
| `--no-labels` | off | leave out the caption bar |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `Source()` | a dataclass |  | One input: its pyramid levels and a display name. |
| `open_source(spec: str)` | `Source` | `SystemExit` | Open an OME-Zarr group or a zarr array, local or remote. |
| `parse_crop(text: Optional[str], shape: Sequence[int])` | list of three `(lo, hi)` | `SystemExit` | ``Z0:Z1,Y0:Y1,X0:X1`` in full-resolution voxels; empty parts mean the whole axis. |
| `pick_level(source: Source, crop, max_size: int, axis: Optional[int]=None)` | level index |  | The finest level at which the drawn sides of the crop are at most max_size pixels. |
| `read_block(arr, box)` | `np.ndarray` |  | Reads one box of a level; leading non-spatial axes take index 0 |
| `contrast(images: Sequence[np.ndarray], value_range=None)` | `(lo, hi)` |  | Percentile stretch, or `value_range` when given |
| `to_u8(img: np.ndarray, lo: float, hi: float)` | `np.ndarray` uint8 |  | Linear stretch, clipped |
| `blend(gray: np.ndarray, mask: Optional[np.ndarray], alpha: float)` | `PIL.Image` |  | Gray image, or RGB with the mask in red |
| `orbit_projection(block: np.ndarray, angle: float, how: str='max')` | `np.ndarray` (z, width) |  | Projection (max or mean) of a (z, y, x) block seen from an angle about the z axis. |
| `side_by_side(images: Sequence[Image.Image], gap: int=6)` | `PIL.Image` |  | Panels in a row with a gap |
| `build_frames(args, sources: List[Source], masks: List[Optional[Source]])` | list of frames | `SystemExit` | Return a list of frames (one for a PNG), each a list of (panel image, label) per input. |
| `make_images(args, sources: List[Source], masks: Optional[List[Optional[Source]]]=None)` | list of `PIL.Image` | `SystemExit` | One image per frame: every input and view side by side. |
| `options(**overrides)` | `argparse.Namespace` | `TypeError` | The command line defaults, for calling the preview from Python. |
| `render(args)` | `Path` written | `SystemExit` | Opens the inputs, draws and saves |
| `add_arguments(p: argparse.ArgumentParser)` | the parser |  | Add volpreview's options to a parser (the kit CLI's subcommand, or build_parser's). |
| `build_parser()` | `argparse.ArgumentParser` |  | The standalone parser, for python -m kit.volpreview. |
| `run(args)` | `0` | `SystemExit` | Draw what args ask for and print the file written (the kit CLI's handler). |
| `main(argv: Optional[Sequence[str]]=None)` | `0` | `SystemExit` | Standalone entry point |

## Inputs

An OME-Zarr group (its `multiscales` metadata names the levels; without it, arrays named `0`, `1`, ... are used) or a single zarr array, local or by URL. The last three axes are z, y, x; leading axes take index 0. `--crop` and `--at` are in level-0 voxels, half-open. `--overlay` is a volume with the same z, y, x shape as an input, nonzero where it should be drawn.

## Outputs

One line, `wrote PATH`. The file is a PNG (8-bit gray, or RGB with an overlay) for one frame, or a looping GIF for `--sweep` and `--orbit`.

| Exit code | Meaning |
| --- | --- |
| `0` | The picture was written |
| `1` | A refused input or option, with the message on stderr (see Failure modes) |
| `2` | A missing or wrong argument (argparse) |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `kit volpreview needs numpy and Pillow: pip install numpy pillow zarr` | numpy or Pillow is not installed | Install them |
| `...holds no arrays to draw` | The group has no level arrays | Point at the group or array holding the volume |
| `--crop needs three ranges Z0:Z1,Y0:Y1,X0:X1, got...` | `--crop` has fewer or more than three ranges | Give `Z0:Z1,Y0:Y1,X0:X1` |
| `--views takes letters from zyx, got...` | A letter other than z, y, x | Use letters from `zyx` |
| `...has levels 0 to..., not...` | `--level` beyond the pyramid | Pick a listed level, or leave `--level` out |
| `reading...needs more packages (...): pip install fsspec aiohttp requests (and s3fs for s3://)` | fsspec, aiohttp or requests is missing for a URL | `pip install fsspec aiohttp requests` (and `s3fs` for `s3://`) |
| `...is not a zarr group or array (...)` | The path or URL is not a zarr | Check the path; a volume URL ends in `.zarr` |
| `--crop range...is outside 0:...` | A range outside the volume or empty | Keep each range inside the level-0 shape |
| `unknown preview option...` | A wrong keyword to `options()` | Use the long option names with underscores |
| `--overlay...has shape..., unlike every input` | The overlay matches no input's shape | Give a mask with the same z, y, x shape |
| `--sweep and --orbit make several frames; write them to a .gif` | Several frames into a PNG | Name a `.gif` output |
| `--at...is outside...:...` | `--at` outside the crop on that axis | Give an index inside the crop, or a fraction |

## How it works

1. Open each input and list its pyramid levels; parse `--crop` in level-0 voxels.
2. Per input and view, pick the finest level whose drawn sides fit `--max-size` (default 1024), unless `--level` is given, and scale the crop to it.
3. Read only the box needed: one slice per frame for slices and sweeps, the whole box once for `--mip` and `--orbit`.
4. An orbit casts rays every half voxel across and along the box at each angle about z and pools pairs back to one column per voxel, so a one-voxel feature is never stepped over; `mean` divides by the full ray length, like a radiograph.
5. Stretch to the middle frame's 0.5 and 99.5 percentiles (or `--range`), blend the overlay in red (`OVERLAY_RGB` 255, 64, 64) at `--alpha` 0.45, undo anisotropic pyramid steps, caption, and place the panels side by side with 6 px gaps.

## Cost and time

A 128 x 256 x 256 voxel crop of a public 8.64 um scan over HTTPS from the open-data bucket: 2.4 s for three views and 5.5 s for a 12-frame orbit, wall time including Python start (2026-12-05, 4-core cloud container). Remote time grows with the chunks read; memory holds the box read for `--mip` and `--orbit`.

## For agents

- **Command:** `python3 -m kit volpreview INPUT --crop Z0:Z1,Y0:Y1,X0:X1 --views zyx -o out.png`.
- **Parse:** The last line, `wrote PATH`; then open the file.
- **Rerun:** Safe; it overwrites only the `-o` file.
- **Success:** Exit 0 and the file exists.
- **Not a pass:** A picture with a `--range` that clips everything to black or white; an overlay drawn at the wrong level is refused only when shapes differ, so check that the mask is the volume's.
- **Go-ahead:** Nothing to run it; posting pictures follows the media rule and Chase's yes.
- **Never:** Put pictures of prize-eligible scrolls, or overlays of model output on them, in public places.

## Tests

`python3 -m unittest tests.test_volpreview -v`: 13 tests on small local OME-Zarrs (crop parsing, level choice, contrast, orbit centering, exact slice pixels, views, sweeps, comparison, projections, overlays and refusals, and the kit CLI). Remote reading is not covered by the tests; it was run by hand on 2026-12-05.

## History

- 2026-12-05: first version in Scrolls, from Chase Hendrick's `vesuvius.preview` in villa branch `qol-oct24` at `209d3b794` (villa PR 2295, closed unmerged); villa's zarr helpers and catalog replaced with `zarr.open`, a clearer message when URL packages are missing.

## Related

- [zarrbox](zarrbox.md): copy a box of chunks byte for byte.
- [volumeview](volumeview.md): look at public volumes in a browser.
- [tifxyz](tifxyz.md): previews of a segment surface.
- [The public media rule](../media/README.md): what pictures may go public.
