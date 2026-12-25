# seamjoin: join two winding meshes across the spiral seam

`python -m kit seamjoin` measures the grid offsets between two winding meshes that meet at the spiral seam and joins them into one tifxyz, copying B and A's untouched nodes bit for bit; a port of `build_concat.py` by Erwin Nieuwlaar, who won the First Letters prize for PHerc. 343.

| Field | Value |
| --- | --- |
| Id | `seamjoin` |
| Status | Current |
| Kind | kit command, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit seamjoin measure`, `python -m kit seamjoin build`, `from kit import seamjoin` |
| Code | `kit/seamjoin.py` |
| Tests | `tests/test_seamjoin.py` |
| Needs | Python 3 (checked with 3.13.16) and numpy (checked with 2.5.3). tifffile is optional: inputs are read with it when installed, else with kit's own TIFF reader (`kit.vc3d_io`); outputs are always written by kit's own writer. scipy is not needed (the filters are re-implemented in numpy; the tests compare them with scipy when it is installed). Two tifxyz meshes, A and B, of adjacent windings in the same volume frame |
| Runs on | Any CPU. On a 40 x 70 and a 45 x 50 node synthetic pair, `measure` took 1.4 s and `build` 1.3 s per command run, most of it imports (measured 2026-10-16, 4-core Xeon cloud container); the winner's 128 x 336 node join built in 0.7 s (measured 2026-12-25, cloud container) |
| Network | None |
| Writes | `measure`: nothing (prints only). `build`: `OUT_DIR/NAME.tifxyz/` (`x.tif`, `y.tif`, `z.tif`, `meta.json`), `OUT_DIR/NAME_node_source.npz` and `OUT_DIR/build.json`; it refuses to overwrite any of them without `--force`. The input meshes are never changed |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-25 |
| License | A port of MIT-licensed code, Copyright (c) 2026 Erwin Nieuwlaar ([source](https://github.com/Nieuwlaar/pherc343-first-letters/blob/e8370f1f88a211166056df62ea6fcfffe4a1063e/mesh/build_concat.py)): the notice is in the module's docstring and in [NOTICE](../../NOTICE). The rest is under this repository's [Apache License 2.0](../../LICENSE) |
| Checked | 2026-12-25 against commit `c98cf21` |

## What it does

The papyrus in a scroll is one long spiral sheet. A **winding** is one turn of it, and a **tifxyz** mesh is VC3D's surface format: a folder with `x.tif`, `y.tif` and `z.tif`, each a 2-D float32 grid giving a node's position in level-0 voxels (-1 where there is no node), and a `meta.json` whose `scale` says how many nodes per voxel the grid has. When a surface is traced or fitted one winding at a time, as the winner's spiral fit was, a surface that crosses the **seam** (the place where one turn's mesh ends and the next one's starts) is split between two meshes. The winner of the PHerc. 343 First Letters prize joined windings w047 and w048 at that seam with `mesh/build_concat.py` before rendering (Community report: [Nieuwlaar/pherc343-first-letters](https://github.com/Nieuwlaar/pherc343-first-letters) at `e8370f1`; the award is a Sourced fact, from the [organizers' post](https://scrollprize.substack.com/p/50k-first-letters-prize-awarded-for), 2026-10-08).

This module ports that script and turns its hard-coded values into options. Mesh **A** is the winding that ends at the seam (its last valid column in every row faces the seam); mesh **B** is the next winding (its first valid column faces the seam). The two grids are treated as rigid: B row = A row + **K** and B column = A column - **DELTA**, both integers. `measure` finds K and DELTA from the meshes and prints where each would sit in the joined grid. `build` places B bit for bit, places A rigidly beside it, spreads the remaining sub-node drift over a **transition strip** on A's side (A nodes resampled on A's own surface), fills the gap with a straight 3D **bridge**, checks that no original node changed or went missing, and writes the joined mesh with a per-node source map.

It does not decide that A and B are adjacent turns, it does not flatten, snap or render, and its checks are integrity checks, not a test that the join is geometrically right (see Checks and controls). A joined mesh is geometry. An ink map later rendered on it is model output, never a reading, and nothing this tool prints says anything about letters.

## When to use it

- You have two meshes of consecutive windings that meet at the spiral seam, and you want one surface across the seam to render, as the winner did between snapping and rendering.
- You want the offsets between two such meshes, or the placement a build would use, before drawing exclusion boxes in the joined frame (`measure`).
- You want to rebuild the winner's published joined mesh from the published inputs (the options are listed under How it works).

Do not use it:

- To check that a mesh is valid or free of sheet switches before joining: use `python -m kit tifxyz check` ([tifxyz](tifxyz.md)) for holes and folds, and [stackcheck](stackcheck.md) for the order and spacing of consecutive windings.
- To move a mesh onto the predicted or CT sheet: use [snap](snap.md).
- To check that a render of the joined mesh will be 1 px per voxel: use `python -m kit tifxyz stretch` ([tifxyz](tifxyz.md)); the join keeps the meshes' `scale` and does not measure it.
- To join two pieces of the same winding, or meshes that do not face each other across a seam: the rigid-offset model assumes A's right edge meets B's left edge.

## Quick start

```bash
python3 -m kit seamjoin measure A.tifxyz B.tifxyz --phase-nodes 16
python3 -m kit seamjoin build A.tifxyz B.tifxyz --phase-nodes 16 --out-dir OUT_DIR
```

- `A.tifxyz`: the winding that ends at the seam; `B.tifxyz`: the next winding. Both tifxyz folders in the same volume frame, with `meta.json` `scale` (else give `--px`).
- `OUT_DIR`: a new folder for the joined mesh, its node source map and `build.json`.

On 2026-10-16 a synthetic pair was made with the test fixture (a spiral sheet sampled on a 40 x 70 grid A and a 45 x 50 grid B with true K = 5, DELTA = 60, a small linear drift of the true offset along the seam, ragged edges and a gap of a few columns; scale 0.05), from the checkout's root so that `tests` imports:

```bash
python3 -c "from tests.test_seamjoin import make_pair, write_tifxyz; A, B = make_pair(); write_tifxyz('/tmp/sj/wA.tifxyz', A); write_tifxyz('/tmp/sj/wB.tifxyz', B)"
python3 -m kit seamjoin measure /tmp/sj/wA.tifxyz /tmp/sj/wB.tifxyz --phase-nodes 16
python3 -m kit seamjoin build /tmp/sj/wA.tifxyz /tmp/sj/wB.tifxyz --phase-nodes 16 --strip-nodes 20 --out-dir /tmp/sj/join
```

`measure` printed:

```
A wA 40 x 70, part (0, 40, 0, 70); B wB 45 x 50, part (0, 45, 0, 50)
offsets (measured): B row = A row + 5, B column = A column - 60 over 40 rows
  per-row row offset {'n': 40, 'med': 5.35, 'p10': 5.25, 'p90': 5.44, 'min': 5.23, 'max': 5.47}
  per-row column offset {'n': 40, 'med': 59.91, 'p10': 59.75, 'p90': 60.06, 'min': 59.71, 'max': 60.1}
placement: B at row +0, column +64; A at row +5, column +4; grid 48 x 128 nodes (phase 16)
```

and `build` printed, in part:

```
strip: 795 resampled A nodes ({'strip': 795, 'extrapolated': 44, 'kept_original': 5}); A original 1585; B 2138; bridge 120 nodes in 40 rows; seam voxels per step {'n': 40, 'med': 20.62, 'p10': 20.6, 'p90': 20.78, 'min': 20.58, 'max': 21.2}
integrity checks passed (they do not test the offsets); wrote /tmp/sj/join/seamjoin_wA-wB.tifxyz
  d484e44c05cc0e3edebe1cdf877156e848d852c965c01bba3b51c3e60b628d43  x.tif
```

It worked when the exit code is 0, `measure` recovers the planted K = 5 and DELTA = 60, and `build` prints no warning and ends with `integrity checks passed (they do not test the offsets)` and the sha256 of each output file. A real join also needs the offset check under Checks and controls.

## Checks and controls

- **Built-in integrity checks (every build).** Before anything is written, `join` checks that every node marked as an original A or B node is bit-identical to its source (compared as uint32), that no valid A node left of B's first node in its row was lost, that every valid B node is present, and that no strip or bridge node lies inside an exclusion box plus `--margin`. A failure raises an error, prints `kit seamjoin: ...` and exits 1 with nothing written; success sets all four `checks` fields true in `build.json`. `test_untouched_nodes_are_bit_identical` and `test_exclusion_box_is_respected` cover these.
- **These checks do not test the offsets.** On the synthetic pair above (true K = 5, DELTA = 60) a build with a wrong `--offset 8 60` and one with `--offset 5 56` both passed them and exited 0, and so does a build with A and B swapped. `build` therefore looks at three more signs and prints a line `kit seamjoin: warning: ...` on stderr for each (also in `build.json`, `warnings`): the measured offsets lie more than 1 node from the K or DELTA used; the median step across the seam is over 1.15 times the node spacing; seam rows stay unbridged. On the synthetic pair, K = 8 gives the first (2.65 rows off), DELTA = 56 the first two (3.91 columns; 101.12 voxels a step against 20) and swapped meshes the last two (131.66 voxels a step, 40 of 40 rows unbridged); the right order and offsets give none, and neither do the two published PHerc. 343 windings (2026-12-25). The three limits are this port's choice (Interpretation), and a small error passes them. So for a given offset, check that the per-row medians round to K and DELTA (`measure --offset K DELTA` prints them), and that the seam's voxels per step sit near the node spacing.
- **Seam continuity (tests).** `test_seam_is_continuous` builds the fixture with a block-ragged edge: without the strip the edge rows are more than 3.5 voxels apart in z, with it less than 0.5, and every 3D step across the bridge stays within 0.4 voxels of the spacing next to it. On the Quick start pair (a ragged edge that alternates every row), 35 of the 40 bridged rows lined up in z (median gap 0.016 voxels), but the 5 rows whose edge node was `kept_original` (no bilinear cell to resample it from) kept gaps of 8.2 to 9.16 voxels, close to the 4.6 to 9.28 of a rigid join; their seam voxels per step rose only to 21.2. Look at `strip_count.kept_original` and those rows before trusting a join (measured here 2026-10-16).
- **Offset measurement (tests).** On the fixture, `measure_offsets` recovers K = 5 and DELTA = 60 and each row's planted drift within 0.02 rows and 0.08 columns, converges from starts 0, 2, 9 and 12, and resolves a rounding cycle the same way from any start, reporting `converged` false (`MeasureTest`).
- **Reproduction of the winner's mesh.** The module docstring records that on 2026-10-08, with numpy 2.5.3, `build` with the source's crops, offsets, placement, grid, strip table, letter boxes and `--exclude-skip-ids 1-5` wrote `x.tif`, `y.tif` and `z.tif` byte-identical (sha256) to the published `outputs/concat_w047-w048_R5B2_*.tifxyz`, with the same node source map, bbox, area, node counts and per-row seam records. Measured from scratch on the same crops, K = 29 and DELTA = 250 (the hard-coded K in the source is 30); with `--measure-rows 34 67`, rows chosen by their offsets, it gave K = 30, which the docstring calls a consistency check, not an independent measurement. On 2026-12-25 the same `build` was rerun with this public copy on the two meshes from the author's repository: the three files again had the sha256 of the published ones, and the same two measurements gave K = 29 and K = 30.

Claim label: Sourced fact for the byte-identical reproduction of the winner's published join (our code checked by sha256 against the published files, 2026-10-08 and 2026-12-25); Community report for the source's method, constants and offset measurements; Model output for offsets and seam statistics measured on any other mesh, including the synthetic numbers above. The joined mesh is geometry and makes no claim about ink.

## Commands and options

### `python -m kit seamjoin measure`

```
usage: python -m kit seamjoin measure [-h] [--part-a R0 R1 C0 C1]
                                      [--part-b R0 R1 C0 C1]
                                      [--offset K DELTA]
                                      [--measure-rows R0 R1]
                                      [--place-b ROW COL]
                                      [--phase-nodes PHASE_NODES] [--grid R C]
                                      [--json]
                                      A B
```

| Option | Default | Meaning |
| --- | --- | --- |
| `A` | required | tifxyz folder of the winding that ends at the seam  |
| `B` | required | tifxyz folder of the next winding  |
| `--part-a R0 R1 C0 C1` | none | crop of A in source nodes, ends exclusive (default the whole grid) |
| `--part-b R0 R1 C0 C1` | none | crop of B, likewise |
| `--offset K DELTA` | none | give the grid offsets (B row = A row + K, B column = A column - DELTA) instead of measuring; `measure` then prints the per-row medians at that K, the offset check |
| `--measure-rows R0 R1` | none | measure K and DELTA as medians over these A source rows only (end exclusive) |
| `--place-b ROW COL` | none | shift of B in the output grid (default: smallest multiple of --phase-nodes that fits); refused when not a multiple of `--phase-nodes` |
| `--phase-nodes PHASE_NODES` | `1` | B's shift (and the default grid) is a multiple of this many nodes; it keeps B's tile phase when it times px per node is a multiple of the model's tile (16 x 20 px = 320 px = 5 villa 64 px tiles). 1 means no constraint |
| `--grid R C` | none | output grid size in nodes (default: the extent of both parts rounded up to a multiple of `--phase-nodes`) |
| `--json` | off | print the JSON record |

### `python -m kit seamjoin build`

```
usage: python -m kit seamjoin build [-h] [--part-a R0 R1 C0 C1]
                                    [--part-b R0 R1 C0 C1] [--offset K DELTA]
                                    [--measure-rows R0 R1] [--place-b ROW COL]
                                    [--phase-nodes PHASE_NODES] [--grid R C]
                                    [--json] --out-dir OUT_DIR [--name NAME]
                                    [--strip-nodes STRIP_NODES |
                                    --strip-table STRIP_TABLE]
                                    [--exclude EXCLUDE]
                                    [--exclude-skip-ids EXCLUDE_SKIP_IDS]
                                    [--px PX] [--sigma SIGMA]
                                    [--median MEDIAN]
                                    [--seam-sigma SEAM_SIGMA]
                                    [--seam-median SEAM_MEDIAN]
                                    [--taper-rows TAPER_ROWS]
                                    [--extrapolate-max EXTRAPOLATE_MAX]
                                    [--margin MARGIN]
                                    [--exclude-row-pad EXCLUDE_ROW_PAD]
                                    [--min-strip MIN_STRIP]
                                    [--rand-max RAND_MAX] [--d-max D_MAX]
                                    [--force]
                                    A B
```

| Option | Default | Meaning |
| --- | --- | --- |
| `A` | required | tifxyz folder of the winding that ends at the seam  |
| `B` | required | tifxyz folder of the next winding  |
| `--part-a R0 R1 C0 C1` | none | crop of A in source nodes, ends exclusive (default the whole grid) |
| `--part-b R0 R1 C0 C1` | none | crop of B, likewise |
| `--offset K DELTA` | none | give the grid offsets (B row = A row + K, B column = A column - DELTA) instead of measuring |
| `--measure-rows R0 R1` | none | measure K and DELTA as medians over these A source rows only (end exclusive) |
| `--place-b ROW COL` | none | shift of B in the output grid (default: smallest multiple of --phase-nodes that fits) |
| `--phase-nodes PHASE_NODES` | `1` | B's shift (and the default grid) is a multiple of this many nodes; it keeps B's tile phase when it times px per node is a multiple of the model's tile (16 x 20 px = 320 px = 5 villa 64 px tiles) |
| `--grid R C` | none | output grid size in nodes |
| `--json` | off | print the JSON record (the same record as `build.json`) instead of the summary |
| `--out-dir OUT_DIR` | required | output folder: NAME.tifxyz, NAME_node_source.npz, build.json |
| `--name NAME` | none | output name (default seamjoin_<A>-<B>, from the folder names without `.tifxyz`) |
| `--strip-nodes STRIP_NODES` | `100.0` | constant transition strip width in nodes (default 100); not allowed with `--strip-table` |
| `--strip-table STRIP_TABLE` | none | strip width per output row: JSON [[row, width], ...] inline or a file (piecewise linear); 'pherc343' is the source's table for its own join |
| `--exclude EXCLUDE` | none | exclusion boxes JSON in output render px ({'letters': [...]}, a list of {'id', 'box'} or of [x0, y0, x1, y1]); the strip never enters them. Inline when it starts with `[` or `{`, else a file path |
| `--exclude-skip-ids EXCLUDE_SKIP_IDS` | none (an empty string in the code: no ids skipped) | box ids to ignore, e.g. 1-5 (boxes that lie on B) |
| `--px PX` | none | render px per node of the frame the exclusion boxes are given in (default 1 / meta.json scale); meta.json scale and area_vx2 still follow the meshes' scale |
| `--sigma SIGMA` | `1.5` | Gaussian sigma of the drift along the seam (rows) |
| `--median MEDIAN` | `3` | median filter of the drift (rows, odd) |
| `--seam-sigma SEAM_SIGMA` | `4.0` | Gaussian sigma of the seam line |
| `--seam-median SEAM_MEDIAN` | `5` | median filter of the seam line (odd) |
| `--taper-rows TAPER_ROWS` | `8` | rows over which the drift tapers to 0 beyond the seam rows; must be positive |
| `--extrapolate-max EXTRAPOLATE_MAX` | `1.0` | nodes of bilinear extrapolation allowed at the ragged edge |
| `--margin MARGIN` | `0.5` | exclusion margin in nodes |
| `--exclude-row-pad EXCLUDE_ROW_PAD` | `2` | rows above and below each box where the strip start is capped |
| `--min-strip MIN_STRIP` | `3.0` | smallest strip width allowed in rows that carry a drift |
| `--rand-max RAND_MAX` | `12` | bridge rows at most this many columns wide |
| `--d-max D_MAX` | `120.0` | bridge rows at most this many voxels wide |
| `--force` | off | overwrite an existing output (never an input) |

## Python API

`from kit import seamjoin`. Every function that reads arrays imports numpy on first use and raises `SeamJoinError` if it is missing.

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `SeamJoinError` | an exception class | | Subclass of `ValueError`; every refusal and failed check in the module raises it. The command line prints it as `kit seamjoin: MSG` and exits 1 |
| `stats(x)` | dict `n`, `med`, `p10`, `p90`, `min`, `max` (or `{'n': 0}`) | | `stats()` of the source: n, median, p10, p90, min, max, rounded to 0.01. Drops None and non-finite values |
| `write_tiff_f32(path, a)` | None | `SeamJoinError` for a non-2-D array or more than 2^32 - 4096 bytes | Write a 2-D float32 array as tifffile.imwrite (2026.9.20) does, byte for byte: little-endian classic TIFF, 15 tags, one uncompressed strip aligned to 16 bytes, Software `tifffile.py` |
| `Mesh(X, Y, Z, name='mesh', scale=None, sha256=None, path=None)` | a mesh with `X`, `Y`, `Z`, `ok` (validity), `P` (float64 positions, rows x columns x 3), `shape`, `name`, `scale`, `sha256`, `path` | `SeamJoinError` when a grid is not 2-D float32 or the shapes differ | x/y/z float32 grids (bit-exact) with validity as in VC3D (x/y/z != -1, z > 0, finite). |
| `read_mesh(folder)` | `Mesh` | `SeamJoinError` for a folder without x/y/z.tif, a grid that is not 2-D float32, or unreadable `meta.json` | Reads `scale` from `meta.json` when present, records the sha256 of x/y/z.tif, and names the mesh after the folder without `.tifxyz` |
| `tangents(np, P, ok, r, c, sgn)` | (row tangent, column tangent) or None | | Median row and column tangent around (r, c), one-sided into the part (sgn +1: toward lower columns, the A edge), over 7 rows x 4 columns. As in the source |
| `bilinear(np, P, ok, rho, kap, ext_max=0.0)` | (point, extrapolation in nodes) or (None, None) | | Bilinear in cell (floor rho, floor kap); with ext_max > 0 also in a neighboring cell with 4 valid corners, as long as the extrapolation is at most ext_max. As in the source |
| `smoothstep(x)` | array | | x clipped to [0, 1], then x^2 (3 - 2x) |
| `median_filter1d(y, size)` | float64 array | `SeamJoinError` for an even size above 1 | scipy.ndimage.median_filter(y, size, mode='nearest') for 1-D y and odd size (exact: a selection). Size 1 or less returns a copy |
| `gaussian_kernel(sigma, truncate=4.0)` | (weights, radius) | | scipy's _gaussian_kernel1d(sigma, 0, radius) with radius int(truncate * sigma + 0.5). |
| `gaussian_filter1d(y, sigma, truncate=4.0)` | float64 array | | scipy.ndimage.gaussian_filter1d(y, sigma, mode='nearest') for 1-D float64 y, bit for bit with scipy's summation order on the tested cases; sigma 0 or less returns a copy |
| `smooth(y, sigma, med)` | float64 array | as `median_filter1d` | `smooth()` of the source: gaussian_filter1d(median_filter(y, size=med, mode='nearest'), sigma, mode='nearest'). |
| `edge_offsets(A, B, okcA, okcB, pa, pb, K)` | (list of per-row dicts `r_a`, `r_b`, `L`, `F`, `Kc`, `Dc`; list of skipped A rows) | | Step 1 of the source: per A row r with B row r + K inside both parts, the row and column offsets measured at the edge nodes by tangent least squares. Rows with no tangents or a rank-deficient system are skipped |
| `initial_row_offset(A, B, okcA, okcB, pa, pb)` | int | `SeamJoinError` "a part has no valid nodes" | Median over A edge nodes of (row of the nearest B edge node in 3D) - (A row), rounded half up |
| `measure_offsets(A, B, part_a=None, part_b=None, measure_rows=None, k_init=None)` | dict `K`, `DELTA`, `K_median`, `DELTA_median`, `K_initial`, `K_rounds`, `converged`, `K_cycle`, `rows_used`, `rows_measured`, `rows_skipped`, `measure_rows`, `row_offset`, `col_offset`, `per_row` | `SeamJoinError` for a part outside its grid or no seam rows to measure | Integer grid offsets K (B row = A row + K) and DELTA (B column = A column - DELTA) across the gap, iterated at most `MAX_K_ROUNDS` (6) times |
| `layout(pa, pb, K, DELTA, place_b=None, phase_nodes=1, grid=None)` | dict `row_a`, `col_a`, `row_b`, `col_b`, `grid`, `phase_nodes` | `SeamJoinError` for an off-phase `place_b` or a part outside the grid | B shift, A shift and grid size. Default B shift: the smallest multiple of phase_nodes that keeps both parts at non-negative rows and columns; default grid: the extent rounded up to a multiple of phase_nodes |
| `load_boxes(spec)` | list of `{'id', 'box'}` | `SeamJoinError` for a bad format, a bad or reversed box, or unreadable JSON | Boxes [x0, y0, x1, y1] in output render px with optional ids, from a path, inline JSON, a list or a dict with `letters` or `boxes` |
| `parse_ids(text)` | set of int | `SeamJoinError` for a part it cannot read | '1-5,7' -> {1, 2, 3, 4, 5, 7} (non-negative ids). |
| `load_strip_table(spec)` | list of (row, width) or None | `SeamJoinError` for a bad table, rows out of order or a width of 0 or less | [[output row, width], ...] from inline JSON, a file, a list, or "pherc343" (`PHERC343_STRIP_TABLE`). |
| `join(A, B, **options)` | dict: `xyz` (rows x columns x 3 float32, -1 for no node), `source` (uint8), `valid` (bool), `K`, `DELTA`, `offset_source`, `measured`, `layout`, `parts`, `px`, `scale`, `seam`, `strip`, `nodes`, `strip_count`, `seam_rows`, `bridged_rows`, `seam_vox_per_step`, `exclusion`, `checks`, `warnings`, `params` | `SeamJoinError` for any refusal or failed check | Join meshes A and B (two `Mesh` objects). Options are the build options as keywords: `part_a`, `part_b`, `offset`, `measure_rows`, `place_b`, `phase_nodes`, `grid`, `strip_nodes`, `strip_table`, `exclude`, `skip_ids`, `px`, `sigma`, `median`, `seam_sigma`, `seam_median`, `taper_rows`, `extrapolate_max`, `margin`, `exclude_row_pad`, `min_strip`, `rand_max`, `d_max`, with the defaults of `DEFAULTS`. Writes nothing |
| `join_warnings(K, DELTA, per_row, seam_rows, steps, spacing)` | list of sentences | | The signs under Checks and controls; `join` puts them in `warnings` |
| `refuse_input_overwrite(out_dir, name, meshes, files=())` | None | `SeamJoinError` when an output is an input, through links too | `force` does not lift it; `build` calls it before the work |
| `refuse_links(out_dir, name)` | None | `SeamJoinError` when an output is a link | `force` does not lift it |
| `write_outputs(A, B, res, out_dir, name, force=False, started=None)` | (path of NAME.tifxyz, build record dict) | `SeamJoinError` when an output exists and force is false; `OSError` from the file system | Writes x/y/z.tif, `meta.json`, `NAME_node_source.npz` and `build.json` from a `join` result |
| `build(mesh_a, mesh_b, out_dir, name=None, force=False, **kw)` | (path of NAME.tifxyz, build record, `join` result) | as `read_mesh`, `join` and `write_outputs` | Reads two tifxyz folders, joins them and writes the outputs; what `kit seamjoin build` calls |
| `build_parser(p)` | the parser `p` | | Adds the `measure` and `build` subcommands to an argparse parser; `kit/cli.py` calls it |
| `cmd_seamjoin(args)` | exit code 0 or 1 | | Runs `measure` or `build`; catches `SeamJoinError` and `OSError`, prints `kit seamjoin: MSG` on stderr and returns 1 |

Constants: `DEFAULTS` (the source's constants, the option defaults), `MAX_K_ROUNDS` = 6, `STEP_WARN_RATIO` = 1.15, `OFFSET_WARN_NODES` = 1.0, `PHERC343_STRIP_TABLE` (the source's strip table), `SOURCE_URL`, `SOURCE_COMMIT`, `SOURCE_FILE`, and the node source codes `NONE` 0, `FROM_A` 1, `FROM_B` 2, `BRIDGE` 3, `A_RESAMPLED` 4.

## Inputs

- **A and B.** tifxyz folders: `x.tif`, `y.tif`, `z.tif`, each a 2-D float32 TIFF of the same shape (rows x columns), giving node positions in level-0 voxels of one volume; -1 marks a missing node. A node is valid when x, y and z are not -1, z is above 0 and all three are finite (VC3D's rule). Any other sample type is refused. `meta.json` is optional but its `scale` ([sx, sy], nodes per voxel along columns and rows, two positive numbers) is needed unless `--px` is given; both meshes must have the same scale. A must end at the seam on its right (highest valid column per row) and B must start at the seam on its left.
- **Crops** (`--part-a`, `--part-b`): source node rows and columns, ends exclusive, inside each grid.
- **Exclusion boxes** (`--exclude`): JSON inline or in a file: the source's letter-box format `{"letters": [{"id": ID, "box": [x0, y0, x1, y1]}, ...]}`, a list of such objects, or a list of `[x0, y0, x1, y1]`, with x0 <= x1 and y0 <= y1, in render px of the OUTPUT grid (column x = node column x px per node, row y likewise; px per node = 1 / scale, 20 at scale 0.05, or `--px`). Only ids and coordinates are read. Run `measure` first: nothing checks that the boxes were drawn for the placement the build uses.
- **Strip table** (`--strip-table`): `[[output row, width in nodes], ...]` with rows in increasing order and widths above 0, inline, in a file, or `pherc343`.
- Size: the whole of both meshes is loaded into memory as float32 grids plus float64 position arrays; an output grid over about 4 GB per coordinate file is refused (classic TIFF). No other limit is set.

## Outputs

`measure` prints the meshes and parts, the offsets with their source (`measured` or `given`) and number of rows, the per-row row and column offset statistics (n, median, p10, p90, min, max), any skipped A rows, a `not converged` line when K cycled, and the placement and grid. With `--json` it prints:

| Field | Type | Meaning |
| --- | --- | --- |
| `K`, `DELTA` | int | grid offsets: B row = A row + K, B column = A column - DELTA |
| `source` | string | `measured` or `given` |
| `K_median`, `DELTA_median` | float | median per-row offsets at the final K, in nodes (measured only) |
| `K_initial`, `K_rounds` | int, list of int | starting K from nearest edge nodes, and every K tried (measured only) |
| `converged` | bool | false when K cycled; then `K_cycle` lists the cycle and K is the member closest to its own median (measured only) |
| `rows_used`, `rows_measured`, `rows_skipped` | int, int, list | rows in the medians, rows measured, A rows skipped (no tangents or rank deficient) |
| `measure_rows` | list or null | the `--measure-rows` range (measured only) |
| `row_offset`, `col_offset` | object | `stats()` of the per-row offsets in nodes |
| `per_row` | list | per A row: `r_a`, `r_b`, `L` (last A column), `F` (first B column), `Kc`, `Dc` (row and column offset in nodes) |
| `layout` | object | `row_a`, `col_a`, `row_b`, `col_b` (shifts in nodes), `grid` [rows, columns], `phase_nodes` |
| `parts` | object | `A`, `B`: [r0, r1, c0, c1] crops used |

`build` prints the offsets, the seam rows with their offset statistics, the placement, the node counts, `integrity checks passed (they do not test the offsets); wrote PATH` and the sha256 of each file in `NAME.tifxyz`. It writes:

- `OUT_DIR/NAME.tifxyz/x.tif`, `y.tif`, `z.tif`: float32 grids, -1 for no node, byte layout as tifffile 2026.9.20 writes.
- `OUT_DIR/NAME.tifxyz/meta.json`: `uuid` and `name` (NAME), `type` `seg`, `format` `tifxyz`, `scale` (the meshes' scale, or 1 / `--px` when neither has one), `bbox` (min and max x, y, z of valid nodes, voxels), `area_vx2` (full quads x voxels per node along rows x along columns, voxels^2), `source` (a plain-text note on how it was built) and `concat` (tool, port, parts with their source rows, columns, shifts and input sha256, offsets and rule, phase, node counts, transition strip, bridge rows and rule, seam voxels per grid step).
- `OUT_DIR/NAME_node_source.npz`: `source` (uint8, the output grid's shape: 0 none, 1 A original, 2 B original, 3 bridge, 4 A resampled in the strip) and `valid` (bool).
- `OUT_DIR/build.json` (also printed by `build --json`):

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | string | output name |
| `nodes_hw` | [int, int] | output grid rows and columns |
| `valid_nodes` | int | valid nodes in the output |
| `nodes` | object | `a_original`, `a_resampled_in_transition_strip`, `b_original`, `bridge` node counts |
| `strip_count` | object | `strip` (resampled nodes), `extrapolated` (of those, resampled by extrapolation), `kept_original` (strip nodes left unchanged because no cell was available) |
| `seam_rows` | list | per output row with both A and B nodes: `R`, `C_L` (last A column), `C_R` (first B column), `steps`, `d3_vox` (3D gap, voxels), `vox_per_step`, `bridged` |
| `output_sha256` | object | sha256 of each file in NAME.tifxyz |
| `seconds` | float | wall time from reading the meshes to writing, seconds |
| `tool`, `port_of` | string | `kit seamjoin` and the source script, URL and commit |
| `inputs` | object | `A`, `B`: `path` and the sha256 of their x/y/z.tif |
| `offsets` | object | `row_offset_b_minus_a` (K), `col_offset_b_minus_a` (DELTA), `source`, `measured` (the measurement record without `per_row`, or null when given) |
| `layout`, `parts` | object | as in `measure` |
| `px_per_node_row_col` | [float, float] | render px per node along rows and columns, the frame of the exclusion boxes |
| `seam` | object | `rows` [first, last] output rows measured, `row_gaps_filled`, `rows_skipped`, `row_offset`, `col_offset`, `per_row` (as in `measure`, plus output row `R`) |
| `strip` | object | `width_nodes` (the constant or the table), `width_used` (per output row, nodes), `max_shift_px_row_col` (largest resampling shift, render px) |
| `exclusion` | object | `boxes_used`, `ids_used`, `skip_ids` |
| `checks` | object | `original_nodes_bit_identical`, `no_valid_a_node_lost`, `all_valid_b_nodes_present`, `no_strip_or_bridge_in_exclusion_boxes`, all true in a written record |
| `warnings` | list of strings | signs that A and B do not meet as the join assumes; empty when there are none |
| `params` | object | the numeric options used |
| `node_source_codes` | object | the meaning of each code in the npz |

| Exit code | Meaning |
| --- | --- |
| `0` | `measure` printed its result; `build` passed its integrity checks and wrote every output. It does not mean the offsets are right: read the warnings on stderr (see Checks and controls) |
| `1` | A refusal or failed check (`SeamJoinError`) or a file system error (`OSError`), printed as `kit seamjoin: MSG` on stderr. Checks fail before anything is written; a file system error while writing can leave some outputs. An exception the command does not catch also exits 1, with a traceback instead of the `kit seamjoin:` line |
| `2` | `usage: ...` and `error: ...` from argparse: a missing or bad argument, or `--strip-nodes` with `--strip-table` |

## Failure modes

All messages below are printed as `kit seamjoin: MSG` on stderr with exit code 1, unless the row says otherwise.

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument, or `--strip-nodes` and `--strip-table` together | Check the command against Commands and options |
| `kit seamjoin:` followed by an OS message, such as `[Errno 2] No such file or directory` or `[Errno 20] Not a directory` | A file system error: a `--strip-table` or `--exclude` file that does not exist, or an `--out-dir` that is a file (both seen 2026-10-16) | Fix the path; check for partial outputs if it happened while writing |
| `kit seamjoin needs numpy (pip install numpy; tifffile is optional)` | numpy is not installed | Install numpy |
| `: not a tifxyz folder (x.tif, y.tif, z.tif)` | A or B lacks one of the three grids | Point at the tifxyz folder itself |
| `PATH: expected a 2-D float32 grid, found uint16 (40, 70)` (any dtype and shape) | A grid read with tifffile is not 2-D float32 (seen 2026-10-16 with a uint16 x.tif) | Use float32 tifxyz grids; convert other exports first |
| `PATH: u16 samples; tifxyz grids must be float32` (any sample kind) | The same, when tifffile is not installed and kit's own reader read it | As above |
| `NAME: x/y/z must be 2-D float32 grids` | A `Mesh` was built from arrays that are not 2-D float32 | Pass float32 grids |
| `NAME: x/y/z shapes differ` | x.tif, y.tif and z.tif of one mesh have different shapes (seen 2026-10-16) | Re-export the mesh |
| `FOLDER/meta.json: Expecting property name ...` (any JSON error) | `meta.json` is not valid JSON (seen 2026-10-16) | Fix or remove `meta.json` and give `--px` |
| `NAME: meta.json scale [0.05, -1] is not two positive numbers` | `scale` is missing values, not numeric or not positive (seen 2026-10-16) | Fix `scale` in `meta.json` |
| `meshes have different scales [0.05, 0.05] and [0.1, 0.1]` | A and B have different node spacing (seen 2026-10-16); the rigid grid model needs one spacing | Resample one mesh to the other's scale |
| `no meta.json scale in either mesh; give --px (render px per node, 20 at scale 0.05)` | Neither mesh has a `scale` (seen 2026-10-16) | Give `--px`; it then also sets the output `scale` and `area_vx2` |
| `--px must be positive` | `--px` is 0, negative or not finite | Give a positive `--px` |
| `part A rows 0:50 columns 0:70 is outside its 40 x 70 grid` (`is outside its`) | A `--part-a` or `--part-b` crop runs off its mesh or is empty | Give a crop inside the grid, ends exclusive |
| `a part has no valid nodes` | A crop has no valid nodes, so no starting K can be found | Check the crop and the mesh |
| `no seam rows to measure at row offset 6 (parts or --measure-rows share no rows)` | At this K no A row pairs with a B row inside both parts and `--measure-rows` | Widen the parts or `--measure-rows`, or give `--offset` |
| `the parts share no seam rows at row offset K` | The same at build time, at the K used (given or measured) | As above; check a given K with `measure --offset` |
| `cannot round nan` | A median offset is not finite, so K or DELTA cannot be rounded | Check the meshes for non-finite positions near the edges |
| `--place-b 3 64 is not a multiple of --phase-nodes 16` (`is not a multiple of --phase-nodes`) | An off-phase B shift would break B's tile phase | Give multiples of `--phase-nodes`, or leave `--place-b` out |
| `part A placed at row +5, column +0 covers rows 5:45 and columns 0:70, outside the 10 x 10 grid` (`placed at row`) | With the given `--place-b`, `--grid` or offsets, a part falls outside the output grid (also the case when the offsets do not match the placement) | Leave `--place-b` and `--grid` to the defaults, or make them fit; run `measure` to see the default placement |
| `--taper-rows must be positive` | `--taper-rows` is 0 or negative | Give a positive value |
| `median filter size must be odd` | `--median` or `--seam-median` is even (seen 2026-10-16 with 4) | Give an odd size, or 1 for none |
| `--exclude: expected {'letters': [...]}, a list of {'id', 'box'} or a list of boxes` | The exclusion JSON has another shape (seen 2026-10-16 with `{"x": 1}`) | Use one of the three formats under Inputs |
| `--exclude: bad box [1, 2, 3]` (`--exclude: bad box`) | A box is not four numbers (seen 2026-10-16) | Give [x0, y0, x1, y1] |
| `--exclude: box None [40, 0, 0, 40] must be finite [x0, y0, x1, y1] with x0 <= x1, y0 <= y1` | A box is reversed or not finite; a reversed box would make the box check pass on an empty region | Order the corners |
| `--exclude: Expecting value: line 1 column 2 (char 1)` (any JSON error) | The inline or file JSON does not parse (seen 2026-10-16); `--strip-table` reports the same way | Fix the JSON |
| `--exclude-skip-ids: cannot read 'a-b' (use e.g. 1-5,7)` (`--exclude-skip-ids: cannot read`) | An id or range is not an integer | Use integers and ranges such as 1-5,7 |
| `--strip-table: expected [[row, width], ...]` | The table is not a list of pairs of numbers | Give pairs |
| `--strip-table: rows must be given in increasing order` | Table rows go backwards, or the table is empty | Sort the rows |
| `--strip-table: widths must be positive` | A width is 0 or negative | Give widths above 0 |
| `transition strip narrower than 3.0 nodes in 20 rows that carry a drift (row, width, exclusion box ids): [...]; an exclusion box on B needs --exclude-skip-ids, or the strip needs room` | An exclusion box caps the strip below `--min-strip` in rows that need a correction; usually a box that lies on B and was not skipped | Skip the ids of boxes on B with `--exclude-skip-ids`, or move the boxes or lower `--min-strip` knowingly |
| `part A has no valid nodes` | After placement no output row has a valid A node | Check the crop of A |
| `row R: the last A node (column cL) is not left of the first B node (cR)` (`) is not left of the first B node (`) | After placement, A overlaps B in a row: the offsets or the placement are wrong. Swapped meshes usually do not end here: they build, with the warnings below | Check that A ends at the seam and B starts there; check K and DELTA with `measure` |
| `kit seamjoin: warning: the measured offsets lie -2.65 rows and -0.10 columns from the K and DELTA used` (exit code 0) | A given `--offset` does not fit the meshes | Compare with `measure`; leave `--offset` out |
| `kit seamjoin: warning: the median step across the seam is 131.66 voxels, 6.58 times the node spacing (20)` (exit code 0) | The two edges do not meet: swapped meshes, meshes that are not neighbors, or a wrong offset | Check which mesh ends at the seam |
| `kit seamjoin: warning: 40 of 40 seam rows are not bridged (the gap is over --rand-max or --d-max), the first at output row 5` (exit code 0) | The gap is too wide in those rows, so the joined mesh keeps a hole there | Check the order of the meshes; raise `--rand-max` or `--d-max` only when the gap is real |
| `kit seamjoin: warning: no output row holds nodes of both meshes` (exit code 0) | The parts were placed side by side without a shared row | Check the parts and the offsets |
| `N valid A nodes lost` (`valid A nodes lost`) | A check failed: a valid A node left of B's first node did not reach the output | Report it as a bug with the inputs and options; nothing was written |
| `A: original nodes are not bit-identical` (`: original nodes are not bit-identical`) | A check failed: a node marked as original differs from its source | As above |
| `a valid B node is missing` | A check failed: a valid B node is not in the output | As above |
| `strip or bridge inside exclusion box ID` (`strip or bridge inside exclusion box`) | A check failed: a resampled or bridge node lies inside a box plus `--margin`, for example a bridge row crossing a box | Move the box, skip it if it is on B, or lower `--rand-max` and `--d-max` so that row is not bridged |
| `PATH exists; pass --force to overwrite` (`exists; pass --force to overwrite`) | An output already exists in `--out-dir`; `build.json` is one per folder, so a second name in one folder also hits this | Use a new folder, or `--force` to replace (only the last build's `build.json` is kept) |
| `PATH exists and is not a file` | With `--force`, a folder has the name of an output file | Move the folder, or give another `--name`; nothing was removed |
| `the output PATH is the input PATH; give another --out-dir or --name` | An output file of the build is a file of A or B (or the `--exclude` or `--strip-table` file), by path or through a link; `--force` does not lift this | Give another `--out-dir` or `--name` |
| `PATH is a link; remove it, or give another --out-dir or --name` | `NAME.tifxyz` or an output file in it or beside it is a symbolic link, so writing would change a file somewhere else; `--force` does not lift this | Remove the link, or give another `--out-dir` or `--name` |
| `--sigma must be a finite number, not nan` (also `--seam-sigma`, `--taper-rows`, `--extrapolate-max`, `--margin`, `--min-strip`, `--strip-nodes`), `--d-max must be a number, not nan` | An option is nan or infinite (`--d-max inf` is allowed: no limit) | Give a number |
| `PATH: cannot read it as a TIFF (not a TIFF file: header=...)` | A grid file is not a TIFF or is cut off, with or without tifffile installed; the text in brackets is the reader's own | Re-export the mesh; check the files with `tifffile` or VC3D |
| `write_tiff_f32 takes a 2-D array` | `write_tiff_f32` was called with an array that is not 2-D (API only) | Pass a 2-D array |
| `grid too large for a classic TIFF` | One coordinate grid is over 2^32 - 4096 bytes | Join smaller crops |

## How it works

The method is the winner's `mesh/build_concat.py` (version 3.2, MIT, Erwin Nieuwlaar, [repository](https://github.com/Nieuwlaar/pherc343-first-letters) at `e8370f1f88a211166056df62ea6fcfffe4a1063e`), with its constants as defaults (`DEFAULTS`) and its hard-coded crops, placements, offsets, grid, strip widths and box ids turned into options. The module docstring has the full rules, the deviations and the license.

1. **Offsets.** With `--offset` they are given. Otherwise the initial K is the median, over A's edge nodes, of the row difference to the nearest B edge node in 3D. Then for each paired row: L = last valid A node, F = first valid B node; median row and column tangents of each grid one-sided into its own part (7 rows x 4 columns); solve `[t_row t_col] s = P_B(F) - P_A(L)` by least squares on A's side and the reverse on B's side; the row and column offsets are the means of the two estimates. K = round half up of the median row offset, repeated until K stops changing, at most `MAX_K_ROUNDS` = 6 rounds. If K cycles (near a half row), the member closest to its own median is taken, the smaller on a tie, and `converged` is false. DELTA = round half up of the median column offset at the final K. `--measure-rows` restricts the medians.
2. **Placement.** B is copied bit for bit at `--place-b`, by default the smallest multiple of `--phase-nodes` that keeps both parts inside the grid. A is placed rigidly at B's shift + (K, -DELTA). B keeps the tile phase of its own render for a model with tiles of T render px only when `--phase-nodes` x px per node is a multiple of T: the source's 16 nodes x 20 px = 320 px = 5 of villa's 64 px tiles. The grid is `--grid`, or the extent rounded up to a multiple of `--phase-nodes` (the source's 128 x 336 at phase 16).
3. **Residual drift.** The per-row offsets at the chosen K, minus K and DELTA, are median filtered (`--median` 3) and Gaussian smoothed (`--sigma` 1.5 rows) along the seam, interpolated to every output row, and tapered to 0 by 1 - smoothstep over `--taper-rows` (8) above and below the measured rows. Missing rows inside the seam are filled by linear interpolation first (the source asserts they are contiguous).
4. **Transition strip on A.** The seam line Cs(R) is the last valid placed A column per row, smoothed (median 5, Gaussian sigma 4) and never left of the last valid node. The strip width W(R) is `--strip-nodes` (100) or the `--strip-table` interpolated per row, capped so that the strip starts right of every exclusion box plus `--margin` (0.5 node) in the box rows +- `--exclude-row-pad` (2), and at least 1; rows that carry a drift need at least `--min-strip` (3). Across the strip, t = smoothstep((C - (Cs - W)) / W), and node (R, C) becomes A's surface at A grid position (r - t delta, c + t eps), bilinear between four valid A nodes; at the ragged edge the cell may extrapolate by up to `--extrapolate-max` (1) node, only to replace an existing A node. Where no cell is available the original node is kept (`kept_original`), and that row keeps its full drift at the seam. B owns every column from its first valid node in a row.
5. **Bridge.** Per row, the nodes between the last A node and the first B node are linear 3D interpolations, when the two are at most `--rand-max` (12) columns and `--d-max` (120) voxels apart.
6. **Checks and writing.** The four integrity checks run; then x/y/z.tif are written by a standard-library writer that reproduces tifffile.imwrite's byte layout, so the bytes do not depend on whether tifffile is installed. The numpy re-implementations of scipy's median and Gaussian filters match scipy 1.18.1 bit for bit on the tested cases on one machine; the docstring warns that bits across machines are not promised, because np.exp and LAPACK's least squares vary by CPU.

To rebuild the winner's mesh from `outputs/w047_R5B2_*.tifxyz` (A) and `outputs/w048_R5B2_*.tifxyz` (B) of the author's repository: `--part-a 3 120 96 266 --part-b 32 123 11 176 --offset 30 250 --place-b -32 160 --grid 128 336 --strip-table pherc343`, the published letter boxes (`inputs/concat_w047-w048_R5B2_*_letter_boxes.json` in the author's repository) as `--exclude` and `--exclude-skip-ids 1-5`.

## Cost and time

Measured 2026-10-16 in a 4-core Xeon cloud container (2.80 GHz per /proc/cpuinfo), Python 3.13.16, numpy 2.5.3: 1.4 s for `measure` and 1.3 s for `build` per command run on the 40 x 70 and 45 x 50 node synthetic pair, of which `build.json` recorded 0.3 s for reading, joining and writing. The nearest-node search of the initial K compares every A edge node with every B edge node, and the strip resamples node by node in Python, so time grows with the edge length and the strip area; the winner's 128 x 336 join took 0.7 s (2026-12-25). It runs on any CPU.

## For agents

- **Command:** `python3 -m kit seamjoin measure A.tifxyz B.tifxyz --json`, then `python3 -m kit seamjoin build A.tifxyz B.tifxyz --out-dir OUT_DIR --json` with the same crop, phase and placement options. Both print one JSON object with `--json`.
- **Parse:** From `measure`: `K`, `DELTA`, `converged`, `K_cycle`, `rows_used`, `rows_skipped`, `row_offset.med`, `col_offset.med` and `layout`. From `build` (stdout or `OUT_DIR/build.json`): `checks` (all true), `offsets`, `nodes`, `strip_count.kept_original`, `seam_rows[].vox_per_step` and `bridged`, and `output_sha256`.
- **Rerun:** `measure` is safe to rerun. `build` refuses to overwrite its outputs without `--force`; with `--force` it replaces NAME.tifxyz, the npz and `build.json` in OUT_DIR.
- **Success:** Exit code 0; for `build`, all four `checks` true, an empty `warnings`, `K` and `DELTA` equal to the per-row medians rounded, and seam voxels per step near the node spacing in every row.
- **Not a pass:** Any entry in `warnings`; exit 0 with a given `--offset` that the per-row medians do not round to (a wrong offset still passes the integrity checks); `converged` false; many `kept_original` nodes or `rows_skipped`; a bridged row whose `vox_per_step` is far from the node spacing; exclusion boxes drawn for a different placement than the build used.
- **Go-ahead:** Nothing.
- **Never:** Edit the input meshes; call the joined mesh, or an ink map rendered on it, a reading.

## Tests

```bash
python3 -m unittest tests.test_seamjoin -v
```

25 tests, 8.4 s here on 2026-10-16, none skipped with numpy, tifffile 2026.10.15 and scipy 1.18.1 installed. All fixtures are synthetic (a spiral sheet on two rigid grids with a known offset, a linear drift, ragged edges and a gap); no scroll data. They cover id, box and strip-table parsing, round half up, phase-aligned layout and `--help`; the numpy filters against scipy bit for bit; the TIFF writer's round trip and its bytes against tifffile; offset recovery, convergence from wrong starts, a resolved K cycle and `--measure-rows`; bit-identical untouched nodes, seam continuity against a rigid join, exclusion boxes (and a box on B that must be skipped), phase-aligned placement, strip tables and bridge limits, a filled gap in the seam rows, an offset that does not fit the placement, the source note and the scale rule; and the command line's measure and build round trip, `--px` and refusal to overwrite. They do not include the winner's meshes, so the byte-identical reproduction is not part of the suite; Checks and controls says when it was last run by hand.

## History

- 2026-12-25: first public release, prepared from commit `c98cf21`; the strip table of the source is now named `pherc343`, a grid that is not a TIFF gives a one-line error, and the reproduction was run again. The tool was written on 2026-10-08.

## Related

- [stackcheck](stackcheck.md): order, spacing and gaps of consecutive windings, before joining two of them.
- [tifxyz](tifxyz.md): `check` and `stretch` on the joined mesh.
- [snap](snap.md): snapping each winding onto the sheet before joining.
- [hecateprep](hecateprep.md): another port from the same repository.
- [vc3d-io](vc3d-io.md): kit's TIFF reader used when tifffile is not installed.
