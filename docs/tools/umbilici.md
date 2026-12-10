# umbilici: view every public center line of the 22 prize scans and 13 other public scans over live X-ray CT

A static Hugging Face Space that draws every public center line (umbilicus), with only each scan's best line glowing, for the 22 prize-eligible scans and 13 other public scans in 3D, over CT that the visitor's browser streams from the open-data bucket, with villa's lasagna field for PHerc0175A.

| Field | Value |
| --- | --- |
| Id | `umbilici` |
| Status | Current |
| Kind | app, agent tool, script |
| Area | Viewers and apps |
| Run | [huggingface.co/spaces/SharpMeow/umbilici](https://huggingface.co/spaces/SharpMeow/umbilici) (the page), `python3 spaces/umbilici/tools/build_lines.py DATASET_DIR OUT.json`, `python3 spaces/umbilici/tools/build_lasagna.py DATASET_DIR OUT_DIR`, `python3 -m http.server` in `spaces/umbilici/` (the page locally, after the two builds) |
| Code | `spaces/umbilici/app.js` (the page), `spaces/umbilici/index.html`, `spaces/umbilici/style.css`, `spaces/umbilici/tools/build_lines.py` (its CT test of line ends is the Center Finder's, loaded from that tool's lineends module), `spaces/umbilici/tools/build_lasagna.py`, `spaces/umbilici/README.md` (the Space card), `spaces/umbilici/NOTICE`, `spaces/umbilici/LICENSE` |
| Tests | `tests/test_umbilici.py`, 33 tests, standard library (2 more need numpy, numcodecs and Pillow and skip without them) |
| Needs | In the browser: WebGL 2 (3D textures), ES modules and import maps, three.js 0.160.0 from cdn.jsdelivr.net. `build_lines.py`: Python 3.10 or newer, standard library (numcodecs, when installed, lets its CT test read PHerc0172's Blosc chunks; without it that scan's lines are marked untested). `build_lasagna.py`: numpy, numcodecs (Blosc), Pillow |
| Runs on | The visitor's browser. A whole-scan radiograph of PHerc0191 (119 heights, about 1,070 range reads of 16 KB) loaded in under 25 s in headless, software-rendered Chromium on a 4-core cloud container (2026-10-23); a GPU and a home connection are faster. `build_lines.py` with the CT test of line ends took 9 min for the 91 lines of v2.8 on a cloud container (2026-11-04; most lines 1 to 6 s, the slowest 14 s). `build_lasagna.py` read the 64 PHerc0175A parts (about 48 GB) in about 4 minutes with three downloads at once, about 12 s per part (cloud container, 2026-10-23) |
| Network | The visitor's browser: `vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com` (CT chunks by HTTP range request; the bucket allows any origin and the Range header), `cdn.jsdelivr.net` (three.js), `fonts.googleapis.com` and `fonts.gstatic.com` (fonts), `huggingface.co` (the center-lines dataset's newest revision, its `index.json` and line files, read on load), the Space itself. `build_lines.py`: the same bucket (each scan's `.zattrs` and the `.zarray` of all six levels, and for the CT test of line ends, range reads of 16 KB planes of level-5 chunks around each line's outer quarter of points, plus whole level-5 slices where a point has no scroll within 4 mm). `build_lasagna.py`: none (reads a local copy) |
| Writes | The page: nothing on any server (the URL bar holds the view; downloads are made in the browser; two `localStorage` keys: `umbilici.seen` hides the first-visit hint, `umbilici.settings` keeps the viewer settings). `build_lines.py`: `OUT.json`. `build_lasagna.py`: `OUT_DIR/cos_Z.webp` and `ori_Z.webp` for nine heights, `needles.bin`, `meta.json` |
| Go-ahead | Needed to make the Space public: Chase's yes, given 2026-10-23. Later redeploys from merged `main` with public data fall under the standing yes (rule 8). Not needed to use the page or run the builds |
| Released | Space [`SharpMeow/umbilici`](https://huggingface.co/spaces/SharpMeow/umbilici) 1.14.1 (Space commit `fc4dbbf1`, deployed 2026-12-06 from `main` at `fd91620` on Chase's yes: `app.js`, `index.html` and `README.md` only, each live copy first checked equal to the commit before `fd91620`; live recheck: RUNNING, served `app.js` matches `main` and shows the 1.14.1 UNVERIFIED status, no page errors); 1.14.0 was Space commit `56f7da24` (deployed 2026-11-04 from `main` at `a204505` on Chase's yes: `app.js`, `index.html`, `style.css` and `README.md` only, each live copy first checked equal to `main` before; `data/lines.json` unchanged; live recheck: RUNNING, served files match `main`, 35 scans and 103 lines read live at dataset revision `705c2996`, exactly one best line per scan, no page errors); 1.13.0 was Space commit `68de75ed`, deployed 2026-11-04 from `main` at `48e9346`, on Chase's yes, with `data/lines.json` built from center lines v2.9 (dataset revision `705c2996`) and `tools/lineends.py`; live recheck: RUNNING, served `app.js` and `data/lines.json` match the build, 35 scans and 103 lines read live, the 12 trimmed lines have no hidden end points, no page errors); 1.12.0 was Space commit `998873d4`, deployed 2026-10-29 from `10c7ad0` on the branch of [PR #277](https://github.com/ChaseHendrick/Scrolls/pull/277), on Chase's ask; live recheck: RUNNING, read dataset revision `fdfb6103` (v2.8, 91 lines), glow 0.25, no card and control overlap at four widths); 1.11.1 was Space commit `08497deb` (from `30e0308` on the branch of [PR #254](https://github.com/ChaseHendrick/Scrolls/pull/254)); 1.11.0 was Space commit `ef8c85d3` (from `main` at `8250b23`); 1.10.0 was Space commit `3def64b4` (from `50020b3`, lines from dataset revision `51603382`, v2.6.1); 1.9.0 was Space commit `97e602a7` (from `2b5c820`, lines from `1b866db0`, v2.5), 1.8.0 Space commit `01ea09fd`. Public since 2026-10-23 (Chase switched it public); README "Released tools" entry `umbilici`. |
| License | Apache 2.0 for the page and tools ([`spaces/umbilici/LICENSE`](../../spaces/umbilici/LICENSE), [`NOTICE`](../../spaces/umbilici/NOTICE)); each line keeps its own license (MIT, CC BY 4.0, CC BY-NC 4.0), the lasagna derivative and the scans are CC BY-NC 4.0 |
| Checked | 2026-11-04 against commit `ab3ab66` |

## 1.15.0: only the best Center Finder line (not yet deployed)

Chase asked on 9 Dec 2026 for only his best Center Finder line to show. The page keeps one Center Finder line per scan (`onlyBestFinder` in `app.js`: of the sources starting `finder`, the one `byRank` puts first; on dataset v2.9 the newest Center Finder v2 line on every scan). Superseded versions stay in the dataset and leave the page, its key, the Data tables and the downloads. People's and the organizers' lines are unchanged. The CT end grades in the dataset belong to the first Center Finder lines, now superseded, so on v2.9 every scan reads UNVERIFIED. No dataset change, no new CT check and no new grade.

### 1.14.1

Version 1.14.1 binds scan summaries, traffic lights, hover labels, exports and the API to that best line. Scan exports and `scans()` identify it with `best_file` and `best_sha256`. A line without a CT-center end grade is `UNVERIFIED`, with a caution light; model cards show that status explicitly. Historical flags stay on their original line cards. Mask containment is a separate check and does not establish CT-center accuracy. This change adds no new CT checks or public grades.

## What it does

A Herculaneum scroll is a sheet of papyrus wound around a center. Its center line, the umbilicus, is where tracing tools such as VC3D and villa's lasagna begin. People have published center lines for 13 of the 22 scans on the prize page, and the other nine have lines from Chase Hendrick's Center Finder (model output). Since dataset v2.3 (24 Oct 2026) it also holds public scans that are not on the prize page: the organizers' lines for PHerc0139, PHerc0332, PHerc1451 and PHercParis4, and Center Finder lines for PHerc0343, PHerc0814, PHerc0841 (1.2 m) and PHerc1299, PHercMAN5, PHercMANB, PHercParis3 (2.4 µm, grades untested); since v2.6 (25 Oct 2026) also PHerc1667 (2.4 µm, both ends pass, untested) and PHerc0172 (7.91 µm, both ends flagged), 13 in all. They are collected, with hashes and licenses, in the dataset [SharpMeow/vesuvius-center-lines](https://huggingface.co/datasets/SharpMeow/vesuvius-center-lines). Umbilici shows them.

Three views. **Array**: every scan's lines side by side, heights to scale in millimeters, prize scans in the front two rows and the other public scans behind, one color per maker (Vesuvius Challenge cyan, Drobkov pink, Abd Elilah violet, Dopico white, Center Finder amber), scan names in a traffic light from the CT end check (green pass, yellow caution, red flag), with an optional exaggeration of side-to-side drift (default 3x, labeled on the page). **X-ray**: one scan, rendered from its level-5 CT (32x down) as a radiograph (CT summed along each ray) or a maximum intensity projection, with its lines inside and an axial slice (level 4, then level 3; level 5 on a 2.4 µm scan, whose level-5 plane is also thinned to at most 640 px across for the 3D view) on which each line's crossing is marked. Any maker or single line can be hidden (key under the list, or the box on a scan card; `show()`; kept in the URL as `off=`). In X-ray and Lasagna the scan list steps aside and a menu next to the scan's name on its card opens another scan, so one panel scrolls at a time (the list in Array, the card in X-ray and Lasagna, an open dialog above both, the Data dialog's table inside it); the page itself never scrolls (user decision, 27 October 2026). On a phone the view buttons take two full-width rows under the title, and the card, the first-visit hint and the settings sit under them. **Lasagna**: PHerc0175A with a small derivative of villa's lasagna `predict3d` field from [SharpMeow/pherc0175a-lasagna](https://huggingface.co/datasets/SharpMeow/pherc0175a-lasagna): its cos channel at nine heights, an orientation picture per height, and 155,891 surface normals drawn as short needles.

The Space stores no CT. The browser reads one z plane of each 128-voxel chunk (16 KB, uncompressed uint8 in the bucket) with an HTTP range request. One scan cannot be read that way: PHerc0172's 7.91 µm scan is stored Blosc-compressed (zstd), so since 1.10.0 the page draws its line without CT and says why in the status line, the slice panel and the scan card. Every line keeps its source, license, upstream link and note; the 18 Center Finder lines show the automatic CT end check's grade for each end (PASS, FLAG, and CT recap where an end was refit to the CT) and which ends are usable.

For every level of reader: a **Guide** with six tabs (Start here for newcomers; VC3D and villa, with how each of villa's readers treats these files, cited to villa's source and tutorial, and two Python snippets that were run against the live dataset and bucket; For researchers, with every statistic defined; Data details, with frames, pyramids and encodings; Connect your tool, with the data URLs and tested snippets; Credits). A **Data** dialog holds every number as sortable tables (57 lines, 35 scans, from center lines v2.6.1) with `lines.csv`, `scans.csv`, `points.csv` and `umbilici.json` downloads. Each scan card gives, per line, a download link and copyable URL for the raw file, the sha256, every statistic (points, z range, coverage, control-point steps, mean and offset from the grid center, stray, tilt and wiggle about a least-squares line, path length, whether the file carries VC3D's frame stamp), the pair gaps between two lines, each line's x, y, z at the current slice, the scan's OME-Zarr URL and pyramid, and a link that reopens the view.

A center line is geometry, and the lasagna field is model output. Nothing on the page is a reading of any text.

The Guide's Connect your tool tab (also the Connect button) lists the URLs of every line, scan and the lasagna field with tested snippets for Python, villa's `vesuvius` package, VC3D, neuroglancer and the command line; each scan card has an open in neuroglancer link ([spaceconnect](spaceconnect.md), 24 Oct 2026).

## When to use it

- To see where the public center lines are, how they wander, and where two people's lines disagree (the card gives the median gap).
- To check a line against CT at any height before using it as a tracing start.
- To show the PHerc0175A lasagna field to someone before they download 48 GB.
- To get a scan's lines, or a line's position at a height, from a script (`window.umbilici`).
- To load a line in VC3D or villa's spiral fit: the guide's VC3D and villa tab says how each reads the files, and the card copies the file URL, the OME-Zarr URL and the x, y, z at a slice.
- To download every line's statistics as CSV or JSON.

Do not use it:

- To score or compare center finders: use the frozen tests in the Center Finder's own records; the page has no control.
- To read CT at full resolution: the slice stops at level 3 (8x down). Use VC3D or the OME-Zarr directly.
- To view traced windings or ink: use [Unroll](unroll.md) or [Scroll Lens](scroll-lens.md).

## Quick start

```bash
cd spaces/umbilici
hf download SharpMeow/vesuvius-center-lines --repo-type dataset --local-dir /tmp/center-lines
python3 tools/build_lines.py /tmp/center-lines data/lines.json
python3 -m http.server 8765    # then open http://localhost:8765/?mode=scan&scan=PHerc0191&z=10400
```

`build_lines.py` prints one line per scan (`PHerc0191 20250821151635-9.362um-1.2m-113keV-masked.zarr [18977, 8387, 8387] 6 ['drobkov', 'tauil']`, 2026-10-23). It worked when the page's Array view shows 35 scans and the X-ray view's status reads `CT level 5 (300 µm voxels), 119 heights`. Without `data/lasagna/` the Lasagna button is disabled; build it with `tools/build_lasagna.py` from a local copy of the lasagna dataset.

## Checks and controls

- **Lines are copied, not changed.** `build_lines.py` copies each file's control points (rounded to whole voxels), the public fields of the dataset's `index.json` and the frame stamp VC3D reads (`voxelsize_um`, `volume`, `volume_width`, `volume_height`, `volume_slices`); nothing else in a file's metadata is copied (`tests/test_umbilici.py`).
- **The villa claims are cited.** The guide's statements about VC3D and spiral-fitting come from villa `main`'s `volume-cartographer/core/src/Umbilicus.cpp` and `spiral-fitting/umbilicus.py`, read 2026-10-23, and the spiral tutorial (last updated 16 Sep 2026); a test checks the citations are on the page. They can go stale when villa changes. The dataset's `SHA256SUMS` checks the files themselves.
- **Lasagna chunks have one owner.** A chunk is taken only from the part whose crop holds its origin, so overlapping parts cannot overwrite each other (`inside()`, tested). The shipped `needles.bin`, `cos_6400.webp` and `ori_6400.webp` were rebuilt byte for byte by `tools/build_lasagna.py`'s writer from the same reduction (2026-10-23).
- **Line ends outside the scroll (1.13.0).** `build_lines.py` tests each line's outer quarter of points at each end against level 5 of the scan's masked CT: a point is outside when it lies more than 4 mm outside the convex hull of its slice's nonzero voxels, or its slice has none. The hull, not the nearest voxel, is the bar because a survey of all 57 shown lines on 4 Nov 2026 (level 5, every point) found people's lines crossing gaps between the fragments of a tapering end up to 10.9 mm from any voxel yet inside the outline (Vesuvius Challenge PHerc0139, Iyan Dopico PHerc1218); the same survey found no outside point in the middle 80 percent of any line, and every point moved to a slice corner outside on all 57. Each line passes two built-in checks or is drawn whole and marked untested: its middle point inside, and the slice corner farthest from it outside. On v2.8 (91 lines, built 2026-11-04) 90 lines were tested; PHercMANB's polished line failed the corner check and is drawn whole. Hidden ends: 12 of the 34 Center Finder v2 lines (PHerc0125 low 6 points, up to 44.0 mm past the scroll; PHerc0191 low 14, 30.7 mm, 2 in slices with no scroll; PHerc0211 low 1; PHerc0257 low 8 and high 10, 62.1 and 53.6 mm; PHerc0268 low 15 and high 18, 55.0 mm; PHerc0358 low 9 and high 6; PHerc0800 low 17 and high 8; PHerc0813 low 6; PHerc0826 low 7, 44.3 mm; PHerc1218, PHerc1447 and PHerc1545 a few), 8 of Alexey Drobkov's 10 (at most 5 points an end, up to 19.2 mm on PHerc0800's high end) and the organizers' PHerc0332 line (high 1, 7.4 mm); none of the Center Finder's first or polished lines, Abd Elilah's or Iyan Dopico's. Measurement on the published mask, not a check of where the center is. Tests on synthetic scans cover inside, outside, an excursion that comes back, empty slices, a fragment gap, the interior never hidden, a line wholly outside, an unmasked scan and short lines. Cause of the v2 overshoots (Interpretation): those v2 lines started from a Center Finder line that was not trimmed to the papyrus, so the polish ran on over the mount and cap slices; the fix belongs in Center Finder v2 and a new dataset release, after which the page needs no change.
- **No control for the picture itself.** The page shows lines and CT; it does not test whether a line is at the true center. The end-check grades come from the dataset, and their meaning is on the page.

Claim label: Sourced fact, for the lines and their sources (copied from the dataset); Model output, for the 18 Center Finder lines, their 15 polished versions and the lasagna layers. Interpretation, for the statistics' meaning (each is defined on the page).

## Commands and options

### build_lines.py

```text
python3 tools/build_lines.py DATASET_DIR OUT.json [--no-ct]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `DATASET_DIR` | required | A copy of SharpMeow/vesuvius-center-lines: `index.json` and `lines/` |
| `OUT.json` | required | The page's line table, normally `data/lines.json` |
| `--no-ct` | off | Skip the CT test of line ends: every line gets `outside: null` and is drawn whole, with the reason on its card |

### build_lasagna.py

```text
python3 tools/build_lasagna.py DATASET_DIR OUT_DIR
```

| Option | Default | Meaning |
| --- | --- | --- |
| `DATASET_DIR` | required | A copy of SharpMeow/pherc0175a-lasagna: `index.json` and `parts/*.tar` |
| `OUT_DIR` | required | Where the slices, `needles.bin` and `meta.json` go, normally `data/lasagna` |

### The page

| URL parameter | Default | Meaning |
| --- | --- | --- |
| `mode` | `array` | `array`, `scan` (the X-ray view) or `lasagna` |
| `scan` | none | A scroll id such as `PHerc0191`; needed for `scan` and `lasagna` |
| `z` | the line's middle | Slice height in level-0 voxels; in `lasagna` it snaps to the nearest of the nine heights |
| `ex` | `2` | Side-to-side exaggeration in the Array view, 1 to 20; Reset returns to 2x, and an explicit URL overrides the default. Published coordinates are unchanged |
| `outside` | off | `1` draws the line ends that lie outside the scroll in the CT, faded and dotted (the control **show ends outside the scroll**); off, they are hidden |
| `guide` | none | Opens the guide at a tab: `basics`, `vc3d`, `research`, `data`, `credits` |
| `data` | none | Opens the Data tables: `lines` or `scans` |
| `glow` | `0.25` | Glow (bloom) strength, 0 to 3; the gear button's settings also hold glow spread, quality, film grain and spin, saved in `localStorage` under `umbilici.settings` |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `build_lines.main(src, out, *flags)` | None; writes `out` | `KeyError` when a scan has no line with a volume; `urllib.error.URLError` without network | Reads each scan's `.zattrs` and every level's `.zarray` from the bucket, then runs the CT test of each line's ends unless `flags` holds `--no-ct`; a scan or line the test cannot read is marked untested, never an error |
| `build_lines.outside_ends(points, slices)` (since the Center Finder's papyrus trim, `lineends.outside_ends` from `scripts/umbilicus/lineends.py`, which `build_lines.py` loads from `tools/lineends.py` beside it when present, as on the Space, else from the repository) | `(result, None)` or `(None, why)` | | The CT test of one line: `points` as `(x, y, z)` level-0 voxels sorted by z, `slices` a `Slices`; `result` per end: `hidden`, `far`, `empty`, `max_mm` |
| `build_lines.Volume(shape, chunks, tile)`, `build_lines.Slices(volume, f, vox_mm)` | objects | | A uint8 level read one plane of a chunk at a time (`tile(zi, cy, cx)` returns bytes or None, read as zeros), and the test's view of it (`material_near`, `hull_of`, `outside`); `open_slices(base, pyramid, um)` opens level 5 of a bucket scan |
| `build_lasagna.reduce(ds)` | `(field16, slices)`: dicts of uint8 arrays | `FileNotFoundError` for a missing part | Reads tars in place |
| `build_lasagna.write(field16, slices, out)` | None; writes the files under `out` | `OSError` | |
| `build_lasagna.orientation_rgb(nx, ny, val)` | uint8 RGB array | | Hue from the doubled in-plane angle, so a normal and its opposite match |

## Inputs

- **Lines:** `index.json` (`scrolls`, `files` with `scroll`, `scan`, `source`, `kind`, `credit`, `licence`, `upstream`, `file`, `sha256`, `z`, `note`, `volume`; `licence` is the dataset's own spelling of the license key, kept as published in `data/lines.json`, `lines()` and the JSON downloads, while the Data tables and CSVs call that column `license`) and one VC3D umbilicus JSON per line (`control_points` with `x`, `y`, `z` in the scan's level-0 voxels).
- **Lasagna:** the dataset's `index.json` (`parts` with `part`, `tar`, `crop_zyx`) and its tars, each holding `PHerc0175A_{cos,grad_mag,nx,ny}.ome.zarr` chunks (64³, Blosc zstd, uint8; normals stored as `v * 127 + 128`).
- **CT:** the open-data OME-Zarr volumes named in `lines.json`, levels 3 to 5 (chunks 128³, uncompressed uint8).

## Outputs

`data/lines.json`:

| Field | Type | Meaning |
| --- | --- | --- |
| `made`, `frame` | string | Copied from the dataset |
| `sources` | object | Source id to `label` and `short` (the page's chips) |
| `scrolls[].scroll`, `scan`, `volume`, `zarr` | string | Scroll id, scan id, volume name, bucket URL of the OME-Zarr |
| `scrolls[].voxel_um` | number | Voxel size in µm, from the volume name |
| `scrolls[].shape` | [int, int, int] | Level-0 shape, z y x |
| `scrolls[].pyramid[]` | object | Per level: `path`, `shape`, `chunks`, `dtype`, `compressor` (210 levels of the 35 scans, all `\|u1` in 128³ chunks; compressor none except PHerc0172's six levels, `blosc`; 2026-10-27) |
| `scrolls[].lines[].stamp` | object | The file's `voxelsize_um`, `volume`, `volume_width`, `volume_height`, `volume_slices`, when present (50 of 57) |
| `scrolls[].lines[].points` | [int] | Flat x, y, z triples, sorted by z, level-0 voxels |
| `scrolls[].lines[].grade` | string or null | `PASS` or `FLAG` for a Center Finder line (FLAG when either end is; `VOID` only in builds from releases before v2.2) |
| `scrolls[].lines[].ends` | object | Per end (`low`, `high`): `grade`, `recapped` (the end's last 10 mm is a straight fit to the CT) and `D_mm`, from the dataset index's `ct_ends` (v2.2 and later); empty for lines made by people |
| `scrolls[].lines[].usable` | [string] or null | The ends the file's `usable_ends` marks usable |
| `scrolls[].lines[].outside` | object or null | The CT test of the line's ends (1.13.0): per end (`low`, `high`) `hidden` (control points hidden, from the end to the innermost outside point), `far` (how many of them lie outside), `empty` (of those, in slices with no scroll), `max_mm` (largest distance past the scroll's outline, or null); and `level`, `far_mm` (4.0), `end_share` (0.25). Null when the line could not be tested |
| `scrolls[].lines[].outside_why` | string or null | Why the line was not tested (fewer than three points, its middle point outside, a scan whose air is not zero, a compressed scan without numcodecs, a read that failed, or `--no-ct`) |

`data/lasagna/meta.json` names the nine heights and `needles.bin`'s layout: `count` uint16 x, y, z triples (level-0 voxels), then `count` int8 nx, ny, nz triples (times 127), then `count` uint8 grad_mag.

| Exit code | Meaning |
| --- | --- |
| `0` | The output was written |
| `1` | A Python error (missing file, no network for `build_lines.py`); nothing usable was written |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| A Python traceback ending in `IndexError` or `FileNotFoundError` | Too few arguments, or a wrong folder | Pass the dataset folder and the output path |
| The slice says `CT unavailable` | The bucket did not answer, or a browser extension blocks range requests | Reload; check the browser console |
| `404` lines in the browser console | Chunks outside the scroll's mask are not stored | Nothing: they read as empty |
| `no CT here: this scan's chunks are blosc-compressed and the page reads only uncompressed ones` | The scan's OME-Zarr has a compressor (PHerc0172) | Nothing on the page; read its CT with zarr, VC3D or the card's neuroglancer link |
| The Lasagna button is gray | `data/lasagna/meta.json` is missing | Run `build_lasagna.py` |

## How it works

1. `build_lines.py` reads the dataset index, finds each scan's volume, reads its pyramid (every level's shape, chunks, dtype, compressor) from the bucket, and writes the control points, sorted by z, with each line's public fields and frame stamp.
2. It then tests each line's ends against the scan's masked CT at level 5 (`outside_ends`). A control point lies outside the scroll when, in its own axial slice, it is more than 4 mm outside the convex hull of the nonzero voxels (the masked scans are zero outside the scroll), or the slice holds no nonzero voxel. A point with a nonzero voxel within 4 mm is inside at once (one to four 16 KB reads); only the others need their whole slice for the hull. The hull, not the nearest voxel, is the bar because scroll ends taper into fragments, and a point between fragments is still inside the scroll's outline. Only the outer quarter of a line's points at each end is tested, and at each end the hidden run reaches from the end to the innermost outside point there, so an excursion that comes back inside before the end is hidden with it; the middle half is never hidden. Two checks make the test able to fail: the middle point must be inside (else the frame or mask is in doubt) and the slice corner farthest from it outside (else the scan's air is not zero); a line that fails either is drawn whole and marked untested with the reason.
3. The page draws each line's inside part as a tube through its control points (Catmull-Rom); with `outside=1` each hidden end run is drawn as faded dots along the same curve. World units are millimeters: voxels times the voxel size from the volume name.
4. The X-ray view picks a z stride so the level-5 volume has at most 120 heights (72 on touch screens), fetches every fourth height first and copies it into the gap, then fills the rest, three heights at a time and at most ten requests at once. A raymarching shader takes 220 samples per pixel (140 on touch screens or at low quality, half while the camera moves) and shows either `1 - exp(-gain * sum)` (radiograph) or the brightest sample.
5. The slice reads level 4, draws it, waits 220 ms, then reads level 3. Contrast is the 1st to 99.5th percentile of non-empty pixels. Each line's position at the slice height is interpolated between control points; in a hidden end run it is not marked unless the ends are shown, and then dashed and faded.
6. The statistics are computed in the browser from the rounded control points. Points, z range, coverage and steps describe the whole file; mean, offset, stray, tilt, wiggle, path and the pair gaps use the inside part only, so an end that runs off past the scroll does not count as drift. A least-squares line x(z), y(z) gives the tilt (its angle from vertical) and the wiggle (RMS distance from it); the pair gap samples both lines every 64 voxels where both inside parts exist. The Data downloads are made in the browser from the same numbers.
7. `build_lasagna.py` reads level-3 chunks of cos, grad_mag, nx and ny into a 16x field (normals subsampled, the others averaged) and level-2 chunks at nine heights. Needles sit on a 96 by 96 by 192 voxel grid where cos is above 40 and grad_mag above 20.

## Cost and time

Free: a static Space, and CT comes from the public bucket at the visitor's end. See Runs on for the measured times. Building `data/lasagna/` needs a local copy of the 48 GB dataset or a fast link to it.

## For agents

- **Command:** open `https://sharpmeow-umbilici.static.hf.space/?mode=scan&scan=PHerc0191&z=10400` in a headless browser with WebGL, then call `window.umbilici.state()`.
- **Parse:** `scans()` lists scans with `sources` and `grade`; `lines(scroll)` gives control points `[x, y, z]` (every point of the file) and `outside`, the points hidden at each end, or null with `outside_why`; `outside(true)` shows the hidden ends; `at(scroll, z)` gives each line's `xy` at a height; `stats(scroll)` gives every statistic and the pair gaps; `settings({glow: 1.5})` sets the glow; `bench(n)` times `n` frames; `table('lines')`, `table('scans')` and `csv('lines' | 'scans' | 'points')` give the Data tables; `state().ct` is `{loaded, total}` for the CT stream; `image()` and `slice()` return PNG data URLs.
- **Rerun:** safe; the page writes nothing. The builds overwrite their outputs.
- **Success:** `state().ct.loaded === state().ct.total` and the status line names the level and heights.
- **Not a pass:** a line drawn through bright CT is not a checked line; only the end-check grades and a person's look on CT say anything about a line's quality.
- **Go-ahead:** creating, pushing or making the Space public.
- **Never:** call a center line or the lasagna field a reading; rehost CT on the Space; copy a line file's own metadata into the page; change a line's points or file to hide an end (the page hides it in the drawing only).

## Tests

`python3 -m unittest tests.test_umbilici -v`: the line table (volumes, sorting, rounding, grades, sources, no copied metadata), the CT test of line ends on synthetic masked scans with no network (inside, an end that runs off, an excursion that comes back, slices with no scroll, a gap between fragments, the interior never hidden, a line wholly outside, an unmasked scan, short lines, a scan that cannot be read or opened, `--no-ct`), the page's hidden ends (one named control kept in the view link, inside-part statistics, the new Data columns, raw downloads unchanged), the lasagna helpers (orientation ignores the normal's sign; a chunk belongs to one part), the page (no long dashes, every `window.umbilici` call documented in the card, no hard-coded volume URL, both datasets linked, the villa claims cite their source files, Center Finder written as a name, one scrolling panel at a time, labels say license while the data keeps its key, the view buttons wrap within a phone's width with the card, hint and settings placed under them). Not covered: the WebGL rendering and the streaming, which were checked by eye in headless Chromium on 2026-10-23.

## History

- 2026-12-10: 1.15.0 ([PR #460](https://github.com/ChaseHendrick/Scrolls/pull/460)), after Chase asked for only his best Center Finder line to show: one Center Finder line per scan (`onlyBestFinder`), superseded versions hidden from the page, its key, tables and downloads; works on dataset v2.9 as published. Not yet deployed.
- 2026-12-06: 1.14.1 deployed to the Space from `main` (`fd91620`, the summary grading fix of 2026-11-29) as Space commit `fc4dbbf1`.
- 2026-11-04: 1.14.0 ([PR #336](https://github.com/ChaseHendrick/Scrolls/pull/336)), after Chase found many glowing lines at once confusing. One line per scan glows: its best line, ranked like `kit centerline get` and AutoPipeline (`order()` in `kit/centerline.py`: a person's or the organizers' line first, then the newest version, then the polished Center Finder line, then by source name; a withdrawn line counts as old). The others are drawn gray, thinner and below the glow threshold, and labeled `alternate` (a current line the default passes over) or `unused` (superseded or withdrawn) on the scan card (best first), the scan list chips, the slice marks, the Data tables (`role`, and `best line` per scan), the downloads and the agent API (`lines()`, `at()`, `scans()`, new `best()`). On v2.9 the best line is a person's or the organizers' on 17 scans and Center Finder v2 on 18 (35 best, 22 alternate, 46 unused of 103 lines). A new test keeps the page's rank in step with kit's. Checked in headless Chromium (software WebGL) against v2.9 read live: no page errors; before and after screenshots of Array and PHerc0257 shown to Chase before any deploy.
- 2026-11-04: 1.13.0 ([PR #323](https://github.com/ChaseHendrick/Scrolls/pull/323)), after Chase saw center lines stretch far out sideways in the Array view. Each line is drawn from its first to its last point inside the scroll; the end runs that lie outside the scroll in the CT are hidden by default and drawn faded and dotted with **show ends outside the scroll** (`outside=1` in the view link, `outside(on)` for agents). `build_lines.py` adds the CT test (`outside_ends`, `--no-ct` to skip) and writes `outside` and `outside_why` per line; the files, points, sha256 and download links are unchanged. Scan cards say per end how many points are hidden, how many lie outside and how far; the Data tables gain `low out` and `high out`; mean, stray, tilt, wiggle, path and pair gaps use the inside part, with the guide's definitions saying so (PHerc0191's v2 line: stray 48.0 to 10.8 mm; PHerc0257's: 49.3 to 13.3 mm). Lines the live dataset adds after a build are drawn whole and say why. Checked in headless Chromium (software WebGL, quality low) with a page built from v2.8, reading v2.8 live at revision `fdfb6103`: the PHerc0191 and PHerc0257 overshoots no longer stretch out in Array or X-ray, the control shows them, the Data table shows the new columns, no page errors, one scrolling box and no sideways scroll at 1440x900 and 390x844.

- 2026-10-29: 1.12.0 ([PR #277](https://github.com/ChaseHendrick/Scrolls/pull/277)). The page reads SharpMeow/vesuvius-center-lines at its newest revision each time it opens (`liveData` in `app.js`: the dataset's revision from the Hub API, then `index.json` and only the line files the build lacks), so a new dataset release shows without a redeploy (Chase, 29 Oct 2026); `data/lines.json` from `build_lines.py` stays the fallback and supplies the points of files it holds and each scan's pyramid; a scan it lacks gets its pyramid from the bucket. The guide's release line says which revision was read, or that the built copy is shown. Center Finder v2 lines (`finder-v2`, coral) from dataset v2.7 and v2.8. Default glow strength 0.25 (was 0.8; Chase, 29 Oct 2026). Scan card layout (Chase, 29 Oct 2026): the NEWEST, SUPERSEDED and end check tags are one-line tags beside the name, wrapping under each other instead of stretching into boxes; the CT end check gets its own line apart from the usable-ends sentence, with smaller pills; space between the stats, notes and links; no double period after a note; the card stops above the bottom controls at every width (it measured a fixed 86 px; now the controls' own height, `--bl-h`), checked at 1440x900, 1024x640, 390x844 and 375x667 with no overlap and no sideways scroll; the browser now keeps only the settings a viewer changed, and a saved 0.8, the old default, gives way. Checked in headless Chromium: a page built from v2.6.1 (57 lines) read v2.8 live (91 lines, 34 v2, 33 superseded), the same as one built from v2.8; with huggingface.co blocked it shows the built copy and logs why; glow 0.25.
- 2026-10-28: 1.11.1 ([PR #254](https://github.com/ChaseHendrick/Scrolls/pull/254)), found by `python -m kit spaceconnect scroll --width 390` and the live checks after the 27 October deploy, deployed as Space commit `08497deb` from `30e0308`: in X-ray and Lasagna on a phone the slice panel covered the render menu; it now sits above the controls at bottom left (app.js measures their height as `--bl-h`), and on a short phone it narrows and the scan card shortens to 20vh so the two stay apart. Checked in headless Chromium with the live Space's data at 390x844, 375x667, 360x640, 412x915 and 844x390: the panel clears the render menu and the card in X-ray and Lasagna.
- 2026-10-27: 1.11.0 ([PR #253](https://github.com/ChaseHendrick/Scrolls/pull/253)), deployed on 28 Oct as Space commit `ef8c85d3` from `8250b23` (only the changed files, each checked against the live copy first). One scrolling panel at a time (user decision, 27 October 2026): the scan list in Array, the scan card in X-ray and Lasagna, where the list steps aside and a scan menu on the card opens another scan; an open dialog stops the list and card behind it (`body.modal`), and the Data dialog scrolls only its table. American spelling in every label, with the Data tables and CSVs saying `license` while `data/lines.json`, `lines()` and the JSON downloads keep the dataset's own key. Fixed: at 390 px the view buttons ran off the screen (Connect cut off, the settings gear unreachable); on phones they now wrap into two full-width rows, the kicker no longer runs under them, and the card, hint and settings are placed from where the page measures the header and buttons end. Checked in headless Chromium with the live Space's data at 1440x900, 1366x768, 1024x640, 390x844 and 375x667 (Array, X-ray on PHerc0175A with every details open, Lasagna, every Guide tab, the Guide over X-ray, Connect, Data Lines and Scans): at most one scrolling box in every view, no page scroll, every button on screen, the scan menu works from X-ray and Lasagna, Escape clears `body.modal`.
- 2026-10-27: 1.10.0 ([PR #250](https://github.com/ChaseHendrick/Scrolls/pull/250)), branched from `main` at `45836d9`: lines from SharpMeow/vesuvius-center-lines v2.6.1 (dataset revision `51603382`, every file matching its SHA256SUMS): 35 scans, 57 lines; new Center Finder lines for PHerc1667 (2.4 µm) and PHerc0172 (7.91 µm), and polished lines for PHerc1299, PHercMAN5 and PHercMANB, whose originals are now superseded. PHerc0172's scan is Blosc-compressed, so the page draws its line without CT and says so (status line, slice panel, card), and the guide's Python snippet reads and decodes a whole chunk there (run against the bucket 2026-10-27); slice marks scale x and y apart for its non-square grid. Fixed: the Data dialog's Scans tab threw an error since 1.9.0 and showed no rows. The dataset's `other_scans` lines are not drawn (`build_lines.py` reads `files`). Checked in headless Chromium: Data shows 57 lines and 35 scans, PHerc1667 streamed its CT (116 heights), no page errors. Deployed as Space commit `3def64b4` from `50020b3`; live recheck: RUNNING, `data/lines.json` byte-identical to the build, the same headless check passes on the live page.
- 2026-10-24: 1.9.0, on top of `44f547c`: lines from SharpMeow/vesuvius-center-lines v2.5 (33 scans, 52 lines): the 12 coverage-polished Center Finder lines drawn in lime as the newest version of each line (NEWEST on the card), the originals kept, faded and marked SUPERSEDED from the dataset's `superseded_by` (on Chase's ask, 24 Oct 2026, since later polishes will follow); a `superseded` column in the Data table; `finder-polished` as a maker in `show()`. Checked in headless Chromium with the live CT: no page errors (only the masked scan's absent chunks answer 404, as on 1.8.0). Deployed as Space commit `97e602a7` from `2b5c820`; live recheck: `app.js` and `data/lines.json` byte-identical to the build, 52 lines, 12 superseded, no page errors.
- 2026-10-24: 1.8.0 (`4a1c032`, [PR #185](https://github.com/ChaseHendrick/Scrolls/pull/185)), deployed as Space commit `01ea09fd` from `912b8e04`: lines from SharpMeow/vesuvius-center-lines v2.3 (33 scans, 40 lines; the 11 scans not on the prize page listed last and drawn in a back row); one color per maker and a show or hide control per maker and per line (`show(kind, name, on)`, `off=` in the URL), and green, yellow and red grades on the scan names, the list and the cards (Chase, 24 Oct 2026); 2.4 µm scans read at level 5 for the slice and thinned to at most 640 px across, with fewer heights, for the 3D view; `untested` grades marked; the card kicker names the prize lists a scan is on (PHerc1447 no longer reads FIRST LETTERS). Checked in headless Chromium on PHerc0191, PHerc0139, PHerc1447, PHercParis4 and PHercParis3 (PHercParis3: level 5 every third pixel, 230 µm voxels, 24 heights).
- 2026-10-24: 1.7.0, Connect your tool tab and per-scan neuroglancer links, branched from `main` at `2ce4d50`. Deployed as Space commit `5658a903` from `8e76106` ([PR #170](https://github.com/ChaseHendrick/Scrolls/pull/170)).
- 2026-10-24: the Connect your tool tab links the Lasagna Fields Space, which gives the ten public lasagna fields with their own tested snippets ([PR #170](https://github.com/ChaseHendrick/Scrolls/pull/170) follow-up).
- 2026-10-23: first version, private Space preview (Space commit `45a55be`); code added here in the PR for branch `claude/project-thread-xrkbs0`.
- 2026-10-23: 1.1.0 (Space commit `1db9a117`). Guide (five tabs), Data tables with CSV and JSON downloads, per-line statistics, VC3D and villa hooks (raw file URLs, OME-Zarr URL, x, y, z at a slice, view links), CT pyramids and frame stamps in `lines.json`; "Center Finder" written as a name (Chase, 2026-10-23). The lasagna dataset links read "(soon)" until that dataset is on the Hub; it went public at 08:09 UTC on 23 Oct and the live page links it directly.
- 2026-10-23: 1.2.0 (Space commit `a1af38e8`). Settings (gear button): glow strength and spread, quality, film grain, spin. The glow no longer flickers while the camera moves: the X-ray takes fewer ray steps during a drag instead of lowering the pixel ratio, which had resized the bloom buffers.
- 2026-10-23: 1.2.1 (Space commit `b0a19cdf`). The rest of the flicker: a drag across the Array view swept the pointer over scans, and each hover dimmed every other line at once, halving and restoring the glow many times a second (measured: mean frame brightness 14.5 to 7.0 and back). Hover now waits while the camera is dragged and eases in; withdrawn lines keep their fade under hover.
- 2026-10-23: 1.2.3 (Space commit `0808a83d`). Contrast default 44, 20% lower; panels no longer use a backdrop blur over the WebGL canvas, a likely cause of the glitch Chase saw while the first-visit spin redraws every frame; the first-visit hint sits under the buttons on phones; the guide and cards say why a VOID end check cannot judge an end.
- 2026-10-23: 1.3.0 (Space commit `47a3febe`). Faster. Frame cost scales with pixels (headless, 2x screen: about 3.7 s per frame at pixel ratio 2, 2.2 s at 1.5, 0.6 s at 0.75, software rendering), so auto quality starts at 1.5 (1.25 on touch screens) instead of the full screen density and steps down to 1 and 0.75, at most twice, when the median frame takes over 25 ms; X-ray rays stop once a pixel is white; the film grain no longer animates; the CT texture uploads every 400 ms instead of 220 while streaming. `bench(n)` and `state().pixel_ratio` report it.
- 2026-10-23: 1.4.0 (Space commit `ecfaea91`). Frames capped at 60 a second, 30 while the array only spins, with the spin timed rather than per frame, so a 120 Hz screen no longer draws everything twice as often; the canvas drops antialias and the preserved buffer, which the composer never used; the opening view refits when the Hub resizes the Space's frame until the visitor moves the camera; the first-visit hint sits under the intro instead of over the view buttons. The glitch itself was not reproduced in headless Chromium.
- 2026-10-23: 1.5.0 (Space commit `6a5911be`). Slice panel: hide and show buttons and a settings switch (`inset`); "turn with view" (`turn`) turns the slice to face the way the 3D view does, checked from above against the 3D slice plane; the height slider redraws it live from the level-5 CT already loaded (or a cached level 3 or 4 slice), then sharpens; it is composed off screen and swapped in at once, so it no longer goes black while CT streams (the lasagna path cleared it before streaming). Speed: auto quality starts at 1.25 pixels per CSS pixel, slice pixels go through a lookup table, the CT texture re-uploads every 1.2 s instead of 0.4 s while streaming, and URL updates are debounced.
- 2026-10-23: 1.6.1 (Space commit `c72b2cb0`). Grade coloring: FLAG is red (it was orange, close to the Center Finder amber), and each end's grade shows as its own colored tag on the scan card, the hover tip, the guide and the Data table, with CT recap as a dim note beside it.
- 2026-10-24: 1.6.2 in this repository, not yet deployed to the Space: each line on a scan card has a **copy kit command** button that copies `python -m kit centerline get SCROLL --source NAME --into YOUR_PROJECT_FOLDER` ([centerline](centerline.md)), and the guide's VC3D tab says what that command checks and refuses. Checked in headless Chromium on PHerc0191's card (both people's lines give their command, the toast confirms), and the copied command run for the `tauil` line wrote `umbilicus.json` with its sha256 checked.
- 2026-10-23: 1.6.0 (Space commit `1e158abe`). Lines rebuilt from SharpMeow/vesuvius-center-lines v2.2 (dataset commit `668455b8`, every file matching its SHA256SUMS), whose CT end check replaces the tilt check: per-end grades on each Center Finder card (14 of 18 ends PASS, 5 of them CT recap; 4 FLAG), in the Data table (`low end`, `high end`) and in the guide; no VOID. Geometry changed for PHerc0175A, PHerc0483A, PHerc0490A and PHerc0490B.

## Related

- [Unroll](unroll.md): the sibling 3D viewer for traced windings and ink; Umbilici borrows its look.
- [Scroll Lens](scroll-lens.md): model views of small cubes of non-prize scans.
- The datasets: [SharpMeow/vesuvius-center-lines](https://huggingface.co/datasets/SharpMeow/vesuvius-center-lines), [SharpMeow/pherc0175a-lasagna](https://huggingface.co/datasets/SharpMeow/pherc0175a-lasagna).
