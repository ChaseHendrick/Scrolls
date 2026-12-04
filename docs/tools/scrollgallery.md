# scrollgallery: one page that shows many scrolls at once

A static HTML gallery that shows every scrollsim2 (or scrollsim) sim in a folder as a card: the truth center surface as a height map, its parameters, and a link to open it in VC3D. It is the contact sheet for a whole sweep of sims.

| Field | Value |
| --- | --- |
| Id | `scrollgallery` |
| Status | Experimental |
| Kind | kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit.scrollgallery SIM_ROOT [SIM_ROOT ...] --out gallery.html` |
| Code | `kit/scrollgallery.py` |
| Tests | `tests/test_scrollgallery.py` |
| Needs | Python 3.10 or newer, numpy, Pillow (the render needs it; the loader does not) |
| Runs on | CPU; one page over dozens of sims in seconds (the surface tifs are small) |
| Network | None |
| Writes | The `--out` HTML file only |
| Go-ahead | Not needed (local file rendering, no scan data unless you point it at real exports) |
| Released | Public (this PR) since 2026-11-30 |
| Checked | 2026-11-30 against commit `65a88a6` (11 tests pass in seconds on CPU) |

## What it does

Scans each root folder recursively for `truth.json` (a scrollsim2 make output), loads the truth center surface from `truth/surfaces/spiral-center/`, renders it as a PNG data URI (strided, thumbnailed), and writes one self-contained HTML page: a grid of cards, each with the image, the winding count, the pressed share, the ends and end_sag settings, the seed and voxel size, and an 'open in VC3D' link when a vc3d export folder or project file sits beside the sim. The page has no JavaScript, no external files, no server: open it in any browser.

The image: brightness encodes z (the depth through the surface), and hue encodes the winding number from `winding.npy` (each winding gets a colour around the hue wheel, so a tracer that switches sheets shows as a colour break). Invalid pixels are dark.

## When to use it

- After a scrollsim2 sweep: point it at the folder of sims and see every variant at once, sorted newest first.
- To compare a batch of synthetic scrolls (ends, end_sag, pitch, noise) before picking which to run a tracer on.
- Over any folder of VC3D exports: each card links to its project.

Do not use it:

- To publish: the page embeds the images; a public post needs the same check as any other.

## Quick start

```bash
python -m kit.scrollsim2 make work/sims/ends-low --preset smoke --surfaces --set ends=2 --set end_sag=0.3
python -m kit.scrollsim2 make work/sims/ends-high --preset smoke --surfaces --set ends=2 --set end_sag=0.8
python -m kit.scrollgallery work/sims --out work/sims/gallery.html
open work/sims/gallery.html
```

It worked when the page opens and every sim has a card with a visible surface.

## Checks and controls

Each card's parameters come from the sim's own truth.json (never re-measured). The render fails per sim (no image) when the surface files are missing; the card still appears if the sim loads.

Claim label: Model output on synthetic scrolls (or spent real exports; the page is a local rendering).

## Commands and options

```text
usage: python -m kit.scrollgallery [-h] ROOTS [ROOTS ...] --out OUT [--stride N] [--tile N] [--max-cards N]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `ROOTS` | required | One or more root folders scanned recursively for `truth.json` |
| `--out` | required | The HTML file to write |
| `--stride` | `4` | The render's subsample step through the surface grid |
| `--tile` | `320` | The thumbnail's longest side in pixels |
| `--max-cards` | `400` | The cap; the newest sims come first |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `load_sim(path)` | `(card, surface_path)` or `None` | | Reads truth.json only; the card holds the params |
| `render_surface(folder, stride, tile)` | a PNG data URI or `None` | | Reads the tifxyz surface; `None` when missing |
| `build_page(cards)` | the HTML string | | One self-contained page, no JavaScript |
| `run(roots, out, ...)` | `{"cards": N, "out": path}` | | The CLI body; returns the card count |
| `main(argv=None)` | exit code | | The command line |

## Inputs

A sim folder per scroll: `truth.json` and `truth/surfaces/spiral-center/` (the tifxyz: `x.tif`, `y.tif`, `z.tif`, `valid.tif`, and `winding.npy` when the sim was made with `--surfaces`).

## Outputs

The `--out` HTML file: a grid of cards, each with an embedded PNG, a parameter table, and a `file://` link to the vc3d folder when one exists.

| Exit code | Meaning |
| --- | --- |
| `0` | The page was written (possibly with zero cards when no sim was found) |
| `1` | A Python error |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| A card with no image | The surface tifs are missing (the make ran without `--surfaces`) | Rerun the make with `--surfaces` |
| `ModuleNotFoundError: PIL` | Pillow is not installed | `uv pip install --python <venv> Pillow` |
| Zero cards | No folder under ROOTS holds a `truth.json` | Check the path |

## How it works

1. Walk each root for `truth.json` and read the sim's parameters (`load_sim`).
2. Read the truth center surface's `z.tif`, `valid.tif` and, when present, `winding.npy`; stride and thumbnail them (`render_surface`).
3. Color each pixel: brightness from z, hue from the winding number; invalid pixels dark. Encode the image as a PNG data URI.
4. Write one self-contained HTML page of cards, newest first (`build_page`), with a VC3D link when an export sits beside the sim.

## Cost and time

CPU only; seconds for dozens of sims (each surface tif is a few MB).

## For agents

- **Command:** `python -m kit.scrollgallery <root> --out <html>`
- **Parse:** the `run` return's `cards` count.
- **Rerun:** safe; it overwrites the page.
- **Success:** the page opens with one card per sim.
- **Not a pass:** anything scientific; this is a local viewer.
- **Go-ahead:** not needed (local rendering).
- **Never:** point it at reserved or never-read data, or publish the page without the usual checks.

## Tests

`tests/test_scrollgallery.py`: 11 tests (the loader, the render, the page, the run, the cap, the CLI, no long dashes), with synthetic surface files.

## History

- 2026-11-30: first version (`b52eb02`, [PR 412](https://github.com/ChaseHendrick/Scrolls/pull/412)), released beside the ScrollSim 3.0 sheet-ends update.

## Related

- [scrollsim2](scrollsim2.md): the sims it renders.
- [vc3d-agent](vc3d-agent.md): VC3D itself, which opens one project at a time.
