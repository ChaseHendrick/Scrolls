# vc3d-orient: decide which way a surface's normal points against the scroll's center

`kit.vc3d_orient` votes, once per patch, on whether a tifxyz surface's grid normal points away from the scroll's center or toward it, so VC3D stacks its layers in the usual order, and reads umbilicus files in villa's formats.

| Field | Value |
| --- | --- |
| Id | `vc3d-orient` |
| Status | Current |
| Kind | kit module |
| Area | Surfaces and tracing |
| Run | `from kit import vc3d_orient` |
| Code | `kit/vc3d_orient.py` |
| Tests | `tests/test_vc3d_orient.py`, `tests/test_snap_support.py` (umbilicus files) |
| Needs | Python 3.10 or newer, standard library only (it reads TIFFs with `kit/vc3d_io.py`). No numpy, no VC3D |
| Runs on | Any CPU. A 600 x 600 grid, 90,000 sampled vertices, took 1.6 s (measured 2026-12-25, 4-core Intel Xeon 2.3 GHz cloud container, made-up arc) |
| Network | None |
| Writes | Nothing |
| Go-ahead | Not needed |
| Released | Public `main` since October 2026, with [snap](snap.md), which reads umbilicus files through it; this page since 25 December 2026 |
| Checked | 2026-12-25 against commit `ebd8502` |

## What it does

VC3D renders a surface volume from a tifxyz surface (three float32 TIFFs, `x.tif`, `y.tif` and `z.tif`, with each grid vertex's position in voxels). It stacks layer k at `(k - (n - 1) / 2) * step` along the grid normal N = dP/dcol x dP/drow, or along -N with `--flip-normals`. villa's comment on that flag (`apps/src/vc_render_tifxyz.cpp` at `e0bbb8b`) says that for a segment in the standard orientation (rows down along +z, columns winding from the outside in) N points out of the scroll, so the flag is "usually what we want": layer numbers then grow toward the center.

A grid written with its rows or columns the other way round has N pointing in, and the same flag then stacks its layers away from the center, with no error. `orientation` measures the sign: every sampled vertex votes outward or inward by the angle between its normal and the horizontal line from the center (the umbilicus, the axis of the roll) to the vertex, weighted by area. The sign is decided once per patch, because crumpled papyrus tilts and folds locally (alexxxmur, [vesuvius-pherc0846a-2p4um](https://github.com/alexxxmur/vesuvius-pherc0846a-2p4um), read 7 October 2026; Community report). Vertices that vote the other way are reported as tiles.

It also reads umbilicus files in villa's formats, evaluates them linear in z and constant past their ends, and fits a circle to the surface when no center is given (an estimate, labeled so). [snap](snap.md) reads `--umbilicus` through it.

The result is geometry. A clear vote says which way the layers will be stacked, and nothing about what they show.

## When to use it

- Before rendering a surface that villa's tools did not trace in the standard way, or one carried into another scan's frame through a mirrored matrix (see [vc3d-landmarks](vc3d-landmarks.md)).
- One patch at a time, with `grid_box`, when a surface folds back.
- To read an umbilicus file from Python (`load_umbilicus`, `centre_at`).

Do not use it:

- To find the order of a render already made: score both orders on a labeled segment with [auc](auc.md) and its reverse map.
- To tell which scan or scale a mesh belongs to: use `frame_score` of [vc3d-prep](vc3d-prep.md).
- To make an umbilicus: use [umbilicus](umbilicus.md).

## Quick start

Run it from the root of this repository. It uses made-up data only and leaves nothing behind. The first surface is in villa's standard layout; the second has its columns reversed, the control.

```bash
python3 - <<'EOF'
import math, sys, tempfile
sys.path.insert(0, "tests")
import vc3d_fakes as fakes                        # the tests' small file writers
from kit import vc3d_orient

def arc(sign):
    """9 rows along +z, 12 columns turning around the axis x = y = 100 at radius 50."""
    return lambda r, c: (100 + 50 * math.cos(math.radians(3 * sign * c)),
                         100 + 50 * math.sin(math.radians(3 * sign * c)), 60 + 4 * r)

umb = vc3d_orient.parse_umbilicus("0, 100, 100\n500, 100, 100\n")       # lines of z, y, x
with tempfile.TemporaryDirectory() as d:
    for name, sign in (("standard", 1), ("mirrored", -1)):
        surf = fakes.write_tifxyz(f"{d}/{name}.tifxyz", arc(sign), rows=9, cols=12)
        res = vc3d_orient.orientation(surf, umbilicus=umb)
        n = res["normal"]
        print(name, n["vote"], n["outward_share"], n["confidence"], "|", res["team_order"], "|", res["layout"])
EOF
```

It printed (2026-12-25):

```
standard outward 1.0 clear | --flip-normals | villa's standard orientation (rows along +z, +N outward)
mirrored inward 0.0 clear | no flag (+N already points to the centre) | standard mirrored left to right (rows along +z, +N inward)
```

It worked when `normal.confidence` is `clear` or `weak`, `team_order` is not None, and the mirrored copy votes the other way. For a real surface, pass its folder and `umbilicus=vc3d_orient.load_umbilicus("UMBILICUS")`, where `UMBILICUS` is a file in the surface's own voxel frame.

## Checks and controls

- **The mirror control.** The same surface with its rows or columns reversed must vote the other way. The tests check all four layouts, a transposed grid and a mirroring affine against answers worked out by hand.
- **A center that cannot decide.** A ring seen from a center far outside it votes about half and half and must come out `ambiguous`, with `team_order` None. A wrong umbilicus can look like that, so act on an ambiguous vote.
- **Thresholds.** `clear` needs 0.8 of the voting weight on one side (`CLEAR`), `weak` 0.65 (`WEAK`). They are an interpretation, not a measured bar.
- **A fitted center is an estimate.** `fit.reliable` is false under a 30 degree arc or with an rms residual over 0.15 of the radius. Prefer an umbilicus.

Validation scope: made-up arcs, rings and folds only. No real surface was run for this page.

Claim label: Interpretation, for the vote and the layout it implies; it is only as good as the center it is given.

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `OrientError()` | A `ValueError` subclass | | Raised for the inputs the module refuses |
| `parse_umbilicus(data)` | `[(z, y, x), ...]` floats, sorted by z | `OrientError` (bad line, bad entry, no points, a JSON object without `points` or `control_points`); `json.JSONDecodeError` for malformed JSON; `ValueError` for a value that is not a number | `data` is text (JSON when it starts with `[` or `{`, else villa's comma-separated lines; `#` lines and blank lines skipped), bytes, a list or a dict. List entries are `[z, y, x, ...]` (extra values ignored) or objects with `x`, `y`, `z` |
| `load_umbilicus(source, scale=1.0)` | `[(z, y, x), ...]`, each coordinate times `scale` | As `parse_umbilicus` | `source` is a path to a file, or already parsed data or text. A path string that is not an existing file is parsed as text, so a mistyped path fails as `umbilicus line 1: expected z, y, x` |
| `centre_at(points, z)` | `(x, y)` | `IndexError` on an empty list | Linear between control points, constant past the ends (villa's Umbilicus); `points` as `load_umbilicus` returns them |
| `fit_circle(xs, ys)` | `(cx, cy, radius, rms, arc_degrees)` | `OrientError` for fewer than 3 points or points on a line | Kasa least-squares circle; `arc_degrees` is 360 minus the largest angular gap between the points |
| `confidence(share)` | `"clear"`, `"weak"` or `"ambiguous"` | Nothing | The larger side of a vote against `CLEAR` (0.8) and `WEAK` (0.65); `None` is ambiguous |
| `orientation(surface, umbilicus=None, centre_xy=None, scale_segmentation=1.0, affine=None, max_vertices=200000, tiles=6, grid_box=None)` | The result dict under Outputs | `OrientError`; `FileNotFoundError` or `vc3d_io.IOFormatError` for a missing or unreadable TIFF | `umbilicus` is the list `load_umbilicus` returns, in the volume's level-0 voxels; `centre_xy` a fixed `(x, y)`; neither fits a circle. `grid_box` is `[row0, row1, col0, col1)` |
| `layout(vote, rows_run)` | str | `KeyError` for a `vote` or `rows_run` it does not know | The grid's layout against villa's standard (rows along +z, +N outward); `vote` is `outward`, `inward` or `None`, `rows_run` is `+z`, `-z` or `across z` |

Constants: `CLEAR` 0.8, `WEAK` 0.65, `MIN_RADIUS` 20.0 voxels, `MIN_HORIZONTAL` 0.2, `ALONG_Z` 0.7.

## Inputs

| Input | Format | Notes |
| --- | --- | --- |
| Surface | tifxyz folder: `x.tif`, `y.tif`, `z.tif`, float32, one grid | Level-0 voxels of the volume it was traced on. A vertex is invalid when all three are -1, any is NaN, or all three are 0 |
| Umbilicus | Text lines `z, y, x` (`#` comments), or JSON `[[z, y, x], ...]`, `[{"x", "y", "z"}, ...]`, `{"points": [...]}` or `{"control_points": [...]}` | In the surface's frame after `scale_segmentation` and `affine`; `load_umbilicus(..., scale)` for one annotated at another binning |
| `centre_xy` | Two numbers, voxels | A vertical axis, the same at every height |
| `affine` | 3 rows of 4 numbers | Applied after scaling; a mirror (negative determinant) flips the vote, as it should |

## Outputs

It prints nothing and writes no file. `orientation` returns one dict:

| Field | Type | Meaning |
| --- | --- | --- |
| `surface`, `grid_rows_cols`, `sampled_every`, `vertices` | str, [int, int], int, int | The folder, its grid, the sampling stride and the vertices with a normal |
| `grid_box` | list of int | Only when given: the box after clipping to the grid |
| `centre` | str | `umbilicus`, `axis`, or a fitted circle, called an estimate |
| `fit` | object | Only for a fitted center: `centre_xy`, `radius`, `rms`, `arc_degrees`, `reliable` |
| `normal.outward_share` | float or None | Outward voting weight over all voting weight |
| `normal.vote`, `normal.confidence` | str | `outward` or `inward` (None when nothing voted); `clear`, `weak` or `ambiguous` |
| `normal.near_axis`, `normal.along_axis` | int | Vertices that did not vote: within 20 voxels of the center, or with a normal along the axis |
| `normal.thresholds` | object | `clear`, `weak` and a note |
| `team_order` | str or None | `--flip-normals`, `no flag (+N already points to the centre)`, or None when ambiguous |
| `advice` | str | One sentence on what to do |
| `rows` | object | `along_z_share`, `plus_z_share`, and `run`: `+z`, `-z` or `across z` |
| `columns` | object | `turn_share` and `turn`: `positive` when columns turn from +x toward +y about +z |
| `layout` | str | The grid's layout against villa's standard |
| `folds` | object | `neighbour_pairs`, `flipped_pairs`, `share`: neighboring normals over 90 degrees apart |
| `disagreeing_tiles` | list | Tiles that vote the other way and hold at least 1 % of the weight: `rows`, `cols`, `outward_share`, `area_share` |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `normal.confidence` is `ambiguous` and `team_order` None | Neither side holds 0.65 of the weight, or nothing voted | Vote per patch with `grid_box`, or check the umbilicus, its frame and its scale |
| `umbilicus has no points` | An empty list or file | Give the file with its control points |
| `umbilicus line N: expected z, y, x` | A text line without exactly three values, or a path that does not exist (its name is then read as text) | Fix the file or the path |
| `umbilicus JSON needs an array, or a 'points' or 'control_points' array` | A JSON object without those keys | Use one of villa's JSON forms |
| `umbilicus entry N lacks x, y or z` | An object entry with a coordinate missing | Fix the entry |
| `umbilicus entry N is neither [z, y, x] nor an object with x, y, z` | A number, or a list shorter than 3 | Fix the entry |
| `a circle needs at least 3 points` | Too few positions for the circle fit | Give an umbilicus or `centre_xy` |
| `the surface is flat in x and y: no circle to fit` | The positions lie on one line seen from above | Give an umbilicus or `centre_xy` |
| `no umbilicus or centre_xy given, and no centre to estimate from the surface: ...` | The circle fit failed for one of the two reasons above | Give an umbilicus or `centre_xy` |
| `affine must be 3 rows of 4 numbers (x, y, z rows)` | A matrix of another shape | Give a 3 x 4 or 4 x 4 matrix |
| `PATH: x, y and z grids differ in size` | The three TIFFs are not one grid | Rewrite the surface |
| `grid_box [...] holds no vertex of the R x C grid` | The box lies outside the grid | Use rows and columns inside it |
| `PATH: no vertex with valid neighbours to take a normal from` | Every sampled vertex is invalid or isolated | Check the surface |

## How it works

1. Read the three TIFFs, clip `grid_box` to the grid, and sample every `stride`-th row and column so that at most about `max_vertices` remain.
2. For each vertex, take the column and row directions U and V by differences of its neighbors; N = U x V, whose length is the area weight.
3. Find the center at the vertex's height: the umbilicus, the fixed axis, or a Kasa least-squares circle.
4. Skip vertices within `MIN_RADIUS` of the center and normals nearly along the axis (`MIN_HORIZONTAL`). The others vote by the sign of the cosine between N and the outward direction, weighted by area times its size.
5. `confidence` compares the larger share with `CLEAR` and `WEAK`; `team_order` follows the vote.
6. Describe the layout, count sharp folds, and list the tiles that vote against the patch.

The layer convention is villa's (`apps/src/vc_render_tifxyz.cpp` at `e0bbb8b`).

## Cost and time

Pure Python over at most `max_vertices` (200,000) sampled vertices. Measured 2026-12-25 on a 4-core Intel Xeon 2.3 GHz cloud container: 1.6 s for a made-up 600 x 600 arc sampled every second row and column. Memory was not measured. No GPU.

## For agents

- **Command:** `python3 -c "import json; from kit import vc3d_orient as o; print(json.dumps(o.orientation('SURFACE', umbilicus=o.load_umbilicus('UMBILICUS'))))"`.
- **Parse:** `normal.vote`, `normal.confidence`, `team_order` (the flag to render with), `centre` (a fitted circle is an estimate), `disagreeing_tiles` (where to split).
- **Rerun:** Safe; it only reads.
- **Success:** `normal.confidence` is `clear`, or `weak` with the minority tiles looked at, and `team_order` is not None.
- **Not a pass:** A vote against a fitted circle with `fit.reliable` false; a vote against an umbilicus from another scan or binning; a clear vote on a surface whose `disagreeing_tiles` show it folding back.
- **Go-ahead:** Nothing.
- **Never:** Render a patch with an ambiguous vote as if its order were known, or treat the vote as evidence of ink.

## Tests

`python3 -m unittest tests.test_vc3d_orient -v`: 11 tests on made-up arcs: the four layouts and a transposed grid, a far center with no clear sign, vertices that must not vote, the fitted center, a Z fold mapped tile by tile, `grid_box`, scaling and affines (a mirror flips the vote), villa's umbilicus formats and the refusals, `centre_at` past the ends, and the circle fit. Not covered: real surfaces, or a VC3D render in the order it advises.

## History

- 2026-12-25: this page and `tests/test_vc3d_orient.py`; no code change (on top of `ebd8502`).

## Related

- [vc3d-landmarks](vc3d-landmarks.md): which cross-scan matrices are mirrors, so a surface's normal flips between frames.
- [vc3d-prep](vc3d-prep.md): which frame a mesh belongs to, to settle before voting.
- [vc3d-seat](vc3d-seat.md): whether the surface sits on a sheet.
- [umbilicus](umbilicus.md): writes umbilicus files this module reads.
- [snap](snap.md): takes `--umbilicus` through this module.
- [tifxyz](tifxyz.md): `facing`, a quick look at which way a segment faces.
