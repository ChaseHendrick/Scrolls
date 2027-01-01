# cli: the kit command line (python -m kit) and its list of commands

`python -m kit` is the one command line of the workbench: `kit/cli.py` builds the command parser, hands each to its handler, and gives the installed package its console scripts.

| Field | Value |
| --- | --- |
| Id | `cli` |
| Status | Current |
| Kind | kit module |
| Area | Releases and repository |
| Run | `python -m kit`, `python -m kit help`, `scrolls-workbench`, `scrolls-letterread`, `scrolls-letterlines`, `scrolls-letterdemo`, `scrolls-start` (the installed package's console scripts), `from kit import cli` |
| Code | `kit/cli.py` (`build_parser`, `KitParser`, `GROUPS`, `cmd_help`, `_quick_start`, `_unknown`, `_parser`, `_parse`, `main`, `_console`, `workbench_main`, `letterread_main`, `letterlines_main`, `letterdemo_main`, `start_main`, `import_advice`, `_shape`, `CONSOLE_SCRIPTS`, `READER_INSTALL`, `_PARSERS`), `kit/__main__.py`, `kit/__init__.py` |
| Tests | `tests/test_cli_parser_cache.py`, `tests/test_packaging.py`, `tests/test_localcost_regressions.py`, `tests/test_repo.py`, `tests/test_letterdemo.py`, `tests/test_letter_scripts.py` |
| Needs | Python 3.10 or newer (`requires-python` in `pyproject.toml`). The entry point and every module it imports at start are standard library only; a command that needs numpy, tifffile, zarr, Pillow or scipy imports them when it runs (see its page) |
| Runs on | Any machine. `python -m kit prizes --json` took 0.19 s wall (measured 2026-10-16, cloud container, Python 3.13.16); building the parser once and reusing it brought a repeated `main()` from 13 ms to 2 ms per call (commit `88fbee4`'s message; machine not recorded) |
| Network | None of its own. Some commands contact hosts (such as `fetch` and `run all --refresh`); each command's page says which |
| Writes | Nothing of its own. Each command's writes are on its page |
| Go-ahead | Not needed to run the entry point. A command that posts, uploads or rents compute needs Chase's yes first (the go-ahead rule, hard rule 8); its page says so |
| Released | Public `main` since 2026-10-06 (`2daee8e`); the console scripts since 2026-10-14 (`2582ab7`). Since 2026-10-20 the README's "Released tools" lists the command-line tools as one entry, Scrolls kit (`scrolls-kit` in `docs/releases.json`), with one line per tool |
| Release id | `scrolls-kit` |
| Guide | [CHANGELOG.md](../../CHANGELOG.md) (what each package version holds and how to install it) |
| Checked | 2026-10-23 against commit `cc03099` |

![Concept illustration of a still life on a dark tray with a copper lip: a cube with glowing slices in front, a small papyrus roll unrolling behind it, and two cut cross-sections on a copper thread.](../assets/workbench/workbench-hero.webp)

*Concept illustration: the toolbox's motifs on one tray. No scan data.*

## What it does

Every `python -m kit` command, from `prizes` to `run all`, starts here. `kit/__main__.py` calls `main()` in `kit/cli.py` and exits with what it returns. `main()` takes the command line, picks the command (and its action, for the eight commands that have actions, such as `run init` or `provenance check`), and calls that command's handler: a `cmd_` function in `kit/cli.py`, or `releases.run` in `kit/releases.py`. The handler's return value is the exit code.

This page covers the entry point itself: the parser, the command list, the console scripts of the installed package `scrolls-workbench`, the parser cache and the package version. Each command's options, outputs and errors are on that command's page, linked from the table under Commands and options. The `cmd_` functions belong to those pages too.

`kit/__init__.py` holds the package's docstring and `__version__` (`"0.2.0"` at this commit), which `pyproject.toml` reads as the package version and which the letter reader writes into its provenance (`kit.letterread`, `kit.letterlines` and `kit.letterexport` import it as `KIT_VERSION`). The package wraps the official pipeline in ScrollPrize/villa; it does not reimplement it.

The entry point makes no claim of its own. Nothing it prints is a result about ink: each command's page says what its output may and may not be called.

## When to use it

- To find which commands exist and what each does: `python -m kit --help`, or the table below.
- To run any workbench command from a clone of the repository (`python -m kit COMMAND`), or from an installed package (`scrolls-workbench COMMAND`).
- To call a command from Python with its exact command-line behavior: `cli.main([...])`.

Do not use it:

- To learn one command's options: read that command's page (`python -m kit.tooldocs show ID`), or run `python -m kit COMMAND --help`.
- For a `python -m kit.MODULE` entry point such as [`tooldocs`](tooldocs.md): those have their own parsers and pages and are not commands of `python -m kit`.
- For the scripts under `scripts/`: they run on their own (`bash scripts/X.sh`, `python scripts/X.py`), each with its own page.

## Quick start

```bash
cd SCROLLS
python -m kit --help
python -m kit prizes --json
```

- `SCROLLS`: the root of a clone of the repository. `python -m kit` finds the package only from there (or when the package is installed).

Run on 2026-10-23 in the checkout, `--help` printed the usage line and the commands grouped by task, starting:

```
usage: python -m kit [-h] COMMAND ...

The Scrolls workbench: one command line for the Vesuvius Challenge tools in this repository.

Start and set up:
  start            open Scrolls Starter: setup, practice and guided next steps
  doctor           check GPU, disk, tools and villa paths
```

and `prizes --json` printed the dated prize snapshot, starting `{ "checked": "2026-10-11", "source": "https://scrollprize.org/prizes", ...`, with exit code 0. It worked when the exit code is 0. An unknown command prints `python -m kit: error: no command '...'. Did you mean: ...?` and exits with 2. `python -m kit help tifxyz` prints one command's options and the worked example from its page.

## Checks and controls

The entry point has no result to control. These checks keep it honest:

- **The cached parser gives the same answer as a fresh one.** `tests/test_cli_parser_cache.py` compares the namespace from `_parse(_parser(), argv)` with `build_parser().parse_args(argv)`, and checks that a handler that changes a list default (such as `rowscore --reverse`) does not leak it into the next call.
- **Every documented command exists.** `tests/test_repo.py` (`test_documented_kit_commands_exist`) fails when a tracked `.md`, `.sh`, `.txt` or `.py` file names a `python -m kit` command the parser does not have.
- **Every command and action has a page.** `python -m kit.tooldocs check` fails when a command or action is on no page's Run field, or when a page's usage block, options or defaults differ from this parser ([tooldocs](tooldocs.md)).
- **Console scripts match.** `tests/test_packaging.py` checks that every script in `pyproject.toml`'s `[project.scripts]` points at a function here, that the one-command scripts are exactly `CONSOLE_SCRIPTS`, and that each shows its own name in its usage and errors.

Claim label: None; the entry point makes no claim, and each command's page labels its own output.

## Commands and options

### `python -m kit`

```
usage: python -m kit [-h] COMMAND ...
```

| Option | Default | Meaning |
| --- | --- | --- |
| `command` | required | One of the commands below. Everything after it goes to that command's parser. A word that is not a command prints the closest names (`no command 'tifxzy'. Did you mean: tifxyz?`) and exits 2 |
| `-h`, `--help` | off | Print the usage, the module docstring and the commands grouped by task (start and set up; find and fetch public data; segments and geometry; ink maps; letters; records and repository), with worked examples, then exit 0 |

`scrolls-workbench` takes the same arguments and shows `scrolls-workbench` in its usage and errors (`main(argv, prog="scrolls-workbench")`).

### `python -m kit help`

```
usage: python -m kit help [-h] [topic]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `topic` | none | A command, such as `tifxyz`: print its `--help` and the Quick start of its tool page. Without it, print the grouped command list (the same as `--help`) |

### Every command and its page

Each command's `--help` line, its actions, its handler and the page that documents it.

| Command | Actions | Handler | Page | What it does (`--help`) |
| --- | --- | --- | --- | --- |
| `help` | none | `cmd_help` | [cli](cli.md) | list the commands by task, or show one command's options and worked example |
| `start` | none | `starter.run` (in `kit/starter.py`) | [starter](starter.md) | open Scrolls Starter: setup, practice and guided next steps |
| `prizes` | none | `cmd_prizes` | [prizes](prizes.md) | open prizes from the dated snapshot |
| `live` | none | `termview.main` (in `kit/termview.py`) | [termstyle](termstyle.md) | run a command (after --) or page piped output in a full-screen, mouse-driven view in the Scrolls look |
| `style` | none | `termstyle.main` (in `kit/termstyle.py`) | [termstyle](termstyle.md) | the Scrolls terminal look: hook install, remove or status (style every script in a checkout), demo, pipe |
| `stages` | none | `stagereg.main` (in `kit/stagereg.py`) | [stagereg](stagereg.md) | the stage registry: every option of every stage (ours, community, team), its licence and maturity, and what a workflow would pick (list, show, pick, check) |
| `hardcases` | none | `hardcases.cmd_hardcases` (in `kit/hardcases.py`) | [hardcases](hardcases.md) | ScrollSim Hard Cases: exact 3D layouts of folds, cracks, delamination, contact, crushed areas, edges and spiral centres, with a zone map |
| `simfarm` | none | `simfarm.cmd` (in `kit/simfarm.py`) | [simfarm](simfarm.md) | ScrollSim datasets at scale: plan seeded scenes from a spec, render them in parallel or as sharded batch jobs, then verify, index and load them |
| `ink3dsynth` | none | `ink3dsynth.main` (in `kit/ink3dsynth.py`) | [ink3dsynth](ink3dsynth.md) | synthetic 3D ink training crops from ScrollSim scrolls, with exact ink, sheet and no-ink twin targets (config, shard, check) |
| `hardink` | none | `hardink.main` (in `kit/hardink.py`) | [ink3dsynth](ink3dsynth.md) | synthetic 3D ink training crops from ScrollSim Hard Cases layouts (folds, contacts, crushing) in ink3dsynth's format (crop, shard, check) |
| `ink3daug` | none | `ink3daug._main` (in `kit/ink3daug.py`) | [ink3daug](ink3daug.md) | CT domain randomization for synthetic 3D crops at fixed voxels, labels unchanged (show, draw, shard) |
| `doctor` | none | `cmd_doctor` | [doctor](doctor.md) | check GPU, disk, tools and villa paths |
| `plan` | none | `cmd_plan` | [plan](plan.md) | print an ink run plan for a scan on the last First Letters list |
| `cost` | none | `cmd_cost` | [plan](plan.md) | estimate run cost in USD |
| `find` | none | `find.cmd_find` (in `kit/find.py`) | [find](find.md) | everything public for one scroll: volumes, segments, predictions, center lines and Hugging Face matches |
| `hopbench` | `refs`, `run` | `hopbench.cmd_hopbench` (in `kit/hopbench.py`) | [hopbench](hopbench.md) | planted-hop benchmark: does a surface prediction keep touching sheets apart on PHerc0139's hand-traced windings |
| `labels` | none | `labels.cmd_labels` (in `kit/labels.py`) | [labels](labels.md) | published ink labels per segment, with which public models trained on them |
| `centerline` | `list`, `get` | `centerline.cmd_centerline` (in `kit/centerline.py`) | [centerline](centerline.md) | get a scroll's center line into your VC3D project as umbilicus.json |
| `cite` | none | `find.cmd_cite` (in `kit/find.py`) | [find](find.md) | credit and licence lines for a scroll's volumes and center lines |
| `fetch` | none | `cmd_fetch` | [fetch](fetch.md) | mirror a public bucket prefix over HTTPS (no AWS CLI needed) |
| `s3relay` | none | `vc3dfix.cmd_s3relay` (in `kit/vc3dfix.py`) | [vc3dfix](vc3dfix.md) | run VC3D through a local relay that keeps S3's false 404s from blanking chunks |
| `vc3dcache` | none | `vc3dfix.cmd_vc3dcache` (in `kit/vc3dfix.py`) | [vc3dfix](vc3dfix.md) | find and delete false empty-chunk markers in VC3D's remote chunk cache |
| `verify` | none | `cmd_verify` | [verify](verify.md) | compare two ink maps (e.g. CPU vs MPS) with a control |
| `rowscore` | none | `cmd_rowscore` | [rowscore](rowscore.md) | text-row periodicity triage score for ink maps (Bullo27's method) |
| `auc` | none | `cmd_auc` | [auc](auc.md) | pixel AUC of an ink map against a segment's published labels |
| `fibertensor` | `train`, `predict` | `cmd_fibertensor` | [fibertensor](fibertensor.md) | fiber-orientation (structure tensor) features and a tiny CPU ink reader |
| `sheetcheck` | `maps`, `volume`, `demo`, `summary` | `cmd_sheetcheck` | [sheetcheck](sheetcheck.md) | label-free self-check of an ink map: on the traced sheet, or smeared across sheets, along the mask edge or in empty space |
| `hpscore` | none | `cmd_hpscore` | [hpscore](hpscore.md) | letter-scale score: 48 um high-passed correlation with the labels (Scheirer) |
| `overlap` | none | `cmd_overlap` | [overlap](overlap.md) | do two segments trace the same papyrus? mesh gaps and label agreement |
| `expatlas` | `models`, `segments`, `pair`, `matrix`, `plant`, `show` | `cmd_expatlas` | [expatlas](expatlas.md) | Exposure Atlas: how much of each labeled segment a released ink model's training meshes already cover, in one scroll frame; the leakage matrix |
| `collate` | none | `cmd_collate` | [overlap](overlap.md) | two traces of one sheet as two copies: do their ink maps agree, against a control? |
| `atlas` | `build`, `show` | `atlas.cmd_atlas` (in `kit/atlas.py`) | [atlas](atlas.md) | Segment Atlas: area, isometry, holes and folds of every published segment |
| `atlascomm` | `build` | `atlascomm.cmd_atlascomm` (in `kit/atlascomm.py`) | [atlascomm](atlascomm.md) | Segment Atlas community table: ATLAS-15k surface patches, metadata and the atlas numbers per patch (kit/atlascomm.py) |
| `coverage` | none | `coverage.cmd_coverage` (in `kit/coverage.py`) | [coverage](coverage.md) | Winding coverage: which turns and heights a scroll's segments trace, and the gaps |
| `canvasorient` | `measure`, `apply`, `back`, `check` | `canvasorient.cmd_canvasorient` (in `kit/canvasorient.py`) | [canvasorient](canvasorient.md) | turn a surface's render canvas into the published layout (+z down the rows) before ink detection, and the maps back; self-check |
| `tifxyz` | `info`, `stretch`, `check`, `obj`, `preview`, `facing`, `chunks`, `diff` | `tifxyz.cmd_tifxyz` (in `kit/tifxyz.py`) | [tifxyz](tifxyz.md) | look at a tifxyz segment without VC3D: area, isometry, holes and folds, OBJ, picture, which way it faces, chunks it touches, diff of two versions |
| `tifxyzrescale` | none | `tifxyzrescale.main` (in `kit/tifxyzrescale.py`) | [tifxyzrescale](tifxyzrescale.md) | set a tifxyz meta.json scale to the measured grid step of each axis (no vertex moves; kit/tifxyzrescale.py) |
| `zarrbox` | `plan`, `copy`, `verify` | `zarrbox.cmd_zarrbox` (in `kit/zarrbox.py`) | [zarrbox](zarrbox.md) | copy one box of a zarr volume, chunk files byte for byte, with a sha256 manifest; plan it first, verify it later |
| `sentinel` | `scan`, `queue`, `check`, `table`, `preflight`, `controls`, `summarize` | `sentinel.cmd_sentinel` (in `kit/sentinel.py`) | [sentinel](sentinel.md) | Bucket Sentinel: check every new or changed public upload (label canvases against their meshes, pyramids, scales, mesh frames); offset table |
| `sheetview` | `build`, `serve` | `cmd_sheetview` | [sheetview](sheetview.md) | show a volume (3D ink, CT) on a tifxyz sheet's surface in Neuroglancer: a mesh with per-vertex values and a link |
| `stackcheck` | none | `cmd_stackcheck` | [stackcheck](stackcheck.md) | check consecutive tifxyz segments against the umbilicus: order, missing sectors, skipped windings, turn overlaps, stack ends (geometry only) |
| `seamjoin` | `measure`, `build` | `seamjoin.cmd_seamjoin` (in `kit/seamjoin.py`) | [seamjoin](seamjoin.md) | join two winding meshes across the spiral seam into one tifxyz (measured offsets, transition strip, bridge; kit/seamjoin.py) |
| `uvgate` | none | `cmd_uvgate` (in `kit/uvgate_cli.py`) | [uvgate](uvgate.md) | check a flattened sheet's UV triangles (JSON or CSV): no overlap, enough area, optionally one counterclockwise piece (geometry only) |
| `windconsistency` | none | `cmd_windconsistency` (in `kit/windconsistency.py`) | [windconsistency](windconsistency.md) | check that relative winding counts (a to b is k windings) can all hold at once, around every closed path |
| `trackcmp` | `info`, `compare`, `cut`, `union` | `trackcmp.run` (in `kit/trackcmp.py`) | [trackcmp](trackcmp.md) | compare two villa surface-track sets on a z window, cut a band out of one, or add one's new tracks to the other, unpickling safely (kit/trackcmp.py) |
| `axispolish` | none | `cmd_axispolish` (in `kit/axispolish.py`) | [axispolish](axispolish.md) | polish a center line (umbilicus) to the deepest point of the traced sheet on the scan's published normal grids |
| `windlabel-box` | none | `windlabel_box.cmd_windlabel_box` (in `kit/windlabel_box/__init__.py`) | [windlabel-box](windlabel-box.md) | relative windings in a box around a point, from a published surface prediction and lasagna grad_mag (model output) |
| `snap` | none | `snap.cmd_snap` (in `kit/snap.py`) | [snap](snap.md) | snap a tifxyz mesh along its normals onto the nearest predicted sheet, the CT sheet midline or a band face, regularized |
| `labelsnap` | `snap`, `check` | `labelsnap.cmd_labelsnap` (in `kit/labelsnap.py`) | [labelsnap](labelsnap.md) | move a tifxyz surface label onto the papyrus recto face: snapped tifxyz, abstain mask, OME-Zarr surface label (1 surface, 2 ignore), VC3D review points |
| `finesnap` | `snap`, `check` | `finesnap.cmd_finesnap` (in `kit/finesnap.py`) | [finesnap](finesnap.md) | move a tifxyz surface label onto the recto face seen in a finer registered scan of the same scroll (kit labelsnap's products plus source.tif) |
| `meshaudit` | `transforms`, `canvas`, `plan`, `depth` | `cmd_meshaudit` | [meshaudit](meshaudit.md) | audit published meshes, cross-scan transforms and render depth offsets |
| `meshqa` | `validity`, `windaudit`, `predcubes`, `support`, `certify` | `cmd_meshqa` in `kit/meshqa.py` | [meshqa](meshqa.md) | check a traced surface or a surface prediction: VC3D validity, sheet switches, junk cubes, support (kit/meshqa.py) |
| `flatcheck` | none | `cmd_flatcheck` in `kit/flatcheck.py` | [flatcheck](flatcheck.md) | how far a flattening stretches or slants the sheet, per triangle, with a map (kit/flatcheck.py) |
| `windrules` | `rules`, `trace`, `points`, `power` | `cmd_windrules` in `kit/windrules.py` | [windrules](windrules.md) | rules every correct trace or winding count obeys, checked without labels (kit/windrules.py) |
| `windstack` | `audit` | `cmd_windstack` in `kit/windstack.py` | [windstack](windstack.md) | check that windings lie one sheet apart in the order of their names (kit/windstack.py) |
| `traceqa` | `check`, `scan`, `watch` | `run` in `kit/traceqa.py` | [traceqa](traceqa.md) | check a growing trace at every step (jumps, folds, crossings, winding) and name the last good one (kit/traceqa.py) |
| `cubescore` | `score`, `compare` | `cmd_cubescore` in `kit/cubescore.py` | [cubescore](cubescore.md) | score surface predictions on labeled cubes: Dice, sheet merges and fragments, controls, paired comparisons (kit/cubescore.py) |
| `surfacefix` | `prepare`, `apply` | `cmd_surfacefix` | [surfacefix](surfacefix.md) | experimental region flags and bounded, controlled surface corrections |
| `provenance` | `write`, `check` | `cmd_provenance` | [provenance](provenance.md) | who ran what, when, from which inputs: a record and one digest |
| `compute` | none | `cmd_compute` | [compute](compute.md) | machine time per run, from provenance records (GENChase-style ledger) |
| `ensemble` | none | `cmd_ensemble` | [ensemble](ensemble.md) | average several ink maps of one surface (mean, or rank mean across models) |
| `hecateprep` | `prep`, `back` | `hecateprep.cmd_hecateprep` (in `kit/hecateprep.py`) | [hecateprep](hecateprep.md) | resample a surface volume to 9.6 um for the Hecate ink model, and its map back to the render grid (kit/hecateprep.py) |
| `gate` | none | `cmd_gate` | [gate](gate.md) | Gate A: rank readers on PHerc0841's three crops by the rule in kit/gate.py |
| `layers` | none | `cmd_layers` | [layers](layers.md) | export a surface-volume zarr to 00.tif, 01.tif, ... (v8in's input) |
| `shuffle` | none | `cmd_shuffle` | [layers](layers.md) | depth-shuffle control: copy a surface volume with its layers in a fixed random order |
| `phantom` | none | `cmd_phantom` | [phantom](phantom.md) | synthetic carbon-ink phantoms with known truth: make, stress-test a detector, calibrate AUC noise |
| `view` | none | `cmd_view` | [view](view.md) | one static HTML page overlaying several ink maps, their disagreement and the labels |
| `labelsuggest` | `map` | `labelsuggest.cmd_labelsuggest` (in `kit/labelsuggest.py`) | [labelsuggest](labelsuggest.md) | where to paint ink labels next: tiles where readers' ink maps disagree, with matched random and agree tiles as controls |
| `altrain` | `plan`, `readout` | `altrain.cmd_altrain` (in `kit/altrain.py`) | [altrain](altrain.md) | active-learning training-run comparison: fine-tune on suggested, uncertain or random tiles with oracle labels; layout, bootstrap and the readout rule |
| `strokenet` | none | `cmd_strokenet` | [strokenet](strokenet.md) | learned text-likeness score of a 2D ink map (StrokeNet), with rotation and IAAFT controls |
| `volumeview` | none | `cmd_volumeview` | [volumeview](volumeview.md) | build a local viewer link from explicit public volume metadata |
| `segzoo` | none | `cmd_segzoo` | [segzoo](segzoo.md) | model zoo: nnU-Net, MedNeXt, Swin UNETR, Auto3DSeg, SegFormer, DINOv3, MedSAM2 and Mamba families, their licenses and fit; Auto3DSeg datalists |
| `fibers` | `scans`, `stream`, `filter`, `parity`, `build` | `cmd_fibers` | [fibers](fibers.md) | AFV papyrus fibers in a box, streamed from Hugging Face without the full download, or filtered from a downloaded .afv; parity check; stream shards |
| `fiberdensity` | `selftest`, `box`, `scan`, `run` | `cmd_fiberdensity` | [fiberdensity](fiberdensity.md) | traced recto (horizontal) fibers per vertical cm on one sheet from AFV traces: gap spacing, spacing-ratio control, planted selftests |
| `scroll2ink` | `run`, `status` | `cmd_scroll2ink` | [scroll2ink](scroll2ink.md) | one command from a public scan and a seed point to a grown, flattened, rendered surface and its ink map with the reverse control (Headless VC3D) |
| `letterread` | none | `cmd_letterread` | [letterread](letterread.md) | Scroll Text Reader: Greek LineNet or local OCR for installed languages, with controls |
| `letterlines` | `build`, `score` | `cmd_letterlines` | [letterlines](letterlines.md) | training lines for the letter reader from your own transcribed lines, and scores on lines kept apart |
| `letterdemo` | none | `cmd_letterdemo` | [letterdemo](letterdemo.md) | offline check of the letter reader: synthetic Greek capitals and a noise image, DEMO PASS or DEMO FAIL |
| `greeklm` | `build`, `score` | `cmd_greeklm` | [greeklm](greeklm.md) | letter n-gram language model for Greek in scriptio continua |
| `routines` | `list`, `due`, `status`, `run`, `check` | `routines.run` (in `kit/routines.py`) | [routines](routines.md) | recurring repository checks any agent runs at session start (kit/routines.py, docs/routines.json) |
| `drivers` | `start`, `status`, `revive`, `stop`, `log`, `whereami` | `drivers.run` (in `kit/drivers.py`) | [drivers](drivers.md) | background jobs that cannot die unnoticed: start, status (lost after a kill or reboot), revive restartable ones, stop, log (kit/drivers.py) |
| `freeze` | `list`, `add`, `check`, `pin`, `collect`, `prereg` | `freeze.run` (in `kit/freeze.py`) | [freeze](freeze.md) | freeze a run by hash: register the exact files it executes, check them, pin the commit, collect the run (kit/freeze.py) |
| `reviewpin` | `record`, `delta`, `explain`, `list` | `reviewpin.run` (in `kit/reviewpin.py`) | [freeze](freeze.md) | tie a review verdict to the commit it covered and say whether it still covers a pull request's head (kit/reviewpin.py) |
| `hubcall` | `report` | `hubcall.run` (in `kit/hubcall.py`) | [hubcall](hubcall.md) | Hugging Face Hub calls and 429s per caller in this machine's log (kit/hubcall.py) |
| `buildstate` | `status`, `run` | `buildstate.run` (in `kit/buildstate.py`) | [buildstate](buildstate.md) | resumable state for a long build made of units: run it with a time budget, see which units are done (kit/buildstate.py) |
| `streambench` | `measure`, `manifest`, `compare`, `listing`, `prefetch`, `area` | `streambench.cmd_streambench` (in `kit/streambench.py`) | [streambench](streambench.md) | measure a step that streams a volume, check that it repeats byte for byte, fetch only the chunks along a surface (kit/streambench.py) |
| `backoff` | `plan` | `backoff.run` (in `kit/backoff.py`) | [backoff](backoff.md) | the gaps an adaptive wait would use instead of a fixed sleep (kit/backoff.py) |
| `zio` | `pack`, `unpack`, `cat`, `verify`, `scan`, `retiff`, `unpacked` | `zio.run` (in `kit/zio.py`) | [zio](zio.md) | pack large files as zstd, checked bit for bit, and read either form by the plain name (kit/zio.py) |
| `stale` | none | `stale.run` (in `kit/stale.py`) | [stale](stale.md) | what live pages and registries still say that is no longer true: old handoff rows, gone branches, retired names, dead links, MAP rows (kit/stale.py; read-only) |
| `integrity` | none | `integrity.run` (in `kit/integrity.py`) | [integrity](integrity.md) | research integrity checks for Vesuvius claims: ink scores with their controls and held-out status, overclaim wording, preregistration order, citations; each plants faults first (kit/integrity.py; read-only) |
| `submitcheck` | none | `submitcheck.cmd_submitcheck` (in `kit/submitcheck.py`) | [submitcheck](submitcheck.md) | preflight a prize submission folder against the prize page's file rules, quoting each rule |
| `prclock` | none | `villapr.cmd_prclock` (in `kit/villapr.py`) | [villapr](villapr.md) | days left before villa's PR time limits close each of a person's open PRs |
| `prtext` | none | `villapr.cmd_prtext` (in `kit/villapr.py`) | [villapr](villapr.md) | check a villa PR or issue body against villa's template before posting |
| `villaports` | `scan`, `diff` | `villaports.run` (in `kit/villaports.py`) | [villaports](villaports.md) | which references to villa's Python packages in your scripts break at a villa commit (such as villa #2440's removals), and what replaces each (kit/villaports.py; read-only) |
| `volpreview` | none | `volpreview.run` (in `kit/volpreview.py`) | [volpreview](volpreview.md) | draw a slice, sweep, projection or orbit of a local or remote OME-Zarr to a PNG or GIF (kit/volpreview.py) |
| `fiberqa` | none | `fiberqa.run` (in `kit/fiberqa.py`) | [fiberqa](fiberqa.md) | check VC3D fibers for fold-backs, retraced stretches, jumps, duplicates and unexplained ends; read-only (kit/fiberqa.py) |
| `volcodec` | `selftest`, `encode`, `decode`, `bench` | `volcodec.run` (in `kit/volcodec.py`) | [volcodec](volcodec.md) | lossless 128^3 uint8 CT chunk codec (volcodec_ng): selftest, encode, decode, bench against zlib and lzma (kit/volcodec.py) |
| `patchdrift` | none | `patchdrift.run` (in `kit/patchdrift.py`) | [patchdrift](patchdrift.md) | do your villa patches still apply to villa's main branch (kit/patchdrift.py) |
| `villawatch` | none | `villawatch.run` (in `kit/villawatch.py`) | [villawatch](villawatch.md) | does an open villa pull request conflict with one of your branches (kit/villawatch.py) |
| `vc3d` | `which`, `env`, `run`, `selftest`, `app-mcp` | `vc3d.cmd_vc3d` (in `kit/vc3d.py`) | [vc3d](vc3d.md) | find VC3D's command line tools, run them with no display, and self-test a build (kit/vc3d.py) |
| `vc3dtheme` | `list`, `build`, `install`, `check` | `vc3dtheme.run` (in `kit/vc3dtheme.py`) | [vc3dtheme](vc3dtheme.md) | build, install and check Qt style sheets that restyle stock VC3D through Qt's -stylesheet flag (kit/vc3dtheme.py) |
| `releases` | `add`, `render`, `check`, `list`, `pin`, `unpin` | `releases.run` (in `kit/releases.py`) | [releases](releases.md) | the list of tools released from private work, and the README section made from it |
| `spaceconnect` | `render`, `check`, `run`, `new` | `spaceconnect.run` (in `kit/spaceconnect.py`) | [spaceconnect](spaceconnect.md) | each Space's Connect your tool panel: render it from connect.json, check every Space has a current one |
| `vxsummary` | `check`, `fixture` | `vxsummary.run` (in `kit/vxsummary.py`) | [snapped-labels](snapped-labels.md) | the Snapped Labels Space's voxel-exact summary: check it before it ships, or write the synthetic fixture |
| `leaderboard` | `render`, `check` | `leaderboard.run` (in `kit/leaderboard.py`) | [leaderboard](leaderboard.md) | the ink reader leaderboard, docs/leaderboard.md, written from docs/results.json |
| `run` | `init`, `status`, `cost`, `record`, `check`, `list` | `cmd_run` | [run-ledger](run-ledger.md) | local experiment ledger (experiments/, gitignored) |
| `run` | `local`, `backfill` | `cmd_run` | [run-local](run-local.md) | `local`: run a local command and log wall time, CPU time and electricity cost; `backfill`: add estimated local-run costs from a JSON list of logged durations |
| `run` | `modal-row` | `cmd_run` | [modal-row](modal-row.md) | append one Modal job's row to a Modal ledger CSV, once per key (kit/modalledger.py) |
| `run` | `all`, `watch`, `catalog` | `cmd_run` | [batch](batch.md) | `all`: AutoPipeline over every released scan: catalog, per-scan config, priced plan, resumable queue (kit/autobatch.py); launches nothing. `watch`: for a scheduled routine: find new or changed volumes in the bucket, queue them priced in dry run, print them (launches nothing). `catalog`: write the catalog of every volume in the open-data bucket |

`run` takes one option of its own before the action, `--root ROOT` (default `experiments`, `ledger.DEFAULT_ROOT`), the ledger folder, as in `python -m kit run --root ROOT local SLUG -- COMMAND`. AutoPipeline (AP) is the released tool that runs villa's pipeline from a released scan to a scored ink map; its page is pending.

### Console scripts

`pyproject.toml`'s `[project.scripts]` installs four scripts with the package `scrolls-workbench`:

| Script | Function | What it runs |
| --- | --- | --- |
| `scrolls-workbench` | `kit.cli:workbench_main` | Every command, as `python -m kit` does. `gate` and `releases` read the repository's `docs/` and `README.md`, so they need a clone |
| `scrolls-letterread` | `kit.cli:letterread_main` | `python -m kit letterread` alone |
| `scrolls-letterlines` | `kit.cli:letterlines_main` | `python -m kit letterlines` alone (its actions `build` and `score`) |
| `scrolls-letterdemo` | `kit.cli:letterdemo_main` | `python -m kit letterdemo` alone |
| `scrolls-start` | `kit.cli:start_main` | `python -m kit start`, the local beginner app ([starter](starter.md)) |

A one-command script takes that command's own arguments, with no command word: `scrolls-letterdemo --quiet`, not `scrolls-letterdemo letterdemo --quiet`. Its usage and errors show the script's name (`usage: scrolls-letterlines [-h] {build,score} ...`).

### Environment variables

The entry point reads none. Commands that read environment variables list them on their own pages.

## Python API

```python
from kit import cli
code = cli.main(["prizes", "--json"])      # the same as python -m kit prizes --json; returns the exit code
```

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `main(argv=None, prog="python -m kit", sub_progs=None)` | The handler's return value: the exit code (an int, or `None`, which `sys.exit` treats as 0) | `SystemExit(2)` on a usage error and `SystemExit(0)` after `--help`, from argparse; whatever the handler raises | `argv` defaults to `sys.argv[1:]`. Uses the cached parser. For `run ... -- COMMAND`, parses the part before `--` and, when the action is `local`, appends everything after `--` to the child command unchanged |
| `build_parser(prog="python -m kit", sub_progs=None)` | A new `argparse.ArgumentParser` with every command | Nothing of its own | `sub_progs` maps a command to the program name its usage and errors show; `letterread`, `letterlines` and `letterdemo` honor it. [tooldocs](tooldocs.md) reads this parser to check every page |
| `_parser(prog="python -m kit", sub_progs=None)` | The parser for `(prog, sub_progs)`, built once per process and kept in `_PARSERS` | Nothing of its own | The parser is over a thousand `add_argument` calls; pipelines and tests call `main()` many times in one process |
| `_parse(parser, argv)` | A deep copy of `parser.parse_args(argv)` | `SystemExit` from argparse | The copy keeps a handler that changes a list default from leaking it into the next call |
| `_console(script, argv=None)` | The handler's return value | `KeyError` for a script not in `CONSOLE_SCRIPTS`; `SystemExit` from argparse | Runs the one command of a console script, with a fresh parser whose usage shows the script's name |
| `workbench_main(argv=None)` | As `main` | As `main` | Console script `scrolls-workbench` |
| `letterread_main(argv=None)`, `letterlines_main(argv=None)`, `letterdemo_main(argv=None)` | As `_console` | As `_console` | Console scripts `scrolls-letterread`, `scrolls-letterlines`, `scrolls-letterdemo` |
| `import_advice(exc)` | str: the `ImportError`'s text, plus the install line for the missing package | Nothing | Adds `READER_INSTALL` when numpy, Pillow (`PIL`), tifffile or imagecodecs is missing, and a zarr line when zarr is; used by `letterread` and `letterlines` |
| `_shape(v)` | `(v[0], v[1])`, or `(384, 384)` when `v` is empty | Nothing | The default phantom shape of `python -m kit phantom` ([phantom](phantom.md)) |
| `CONSOLE_SCRIPTS` | dict | | Console script name to command: `scrolls-letterread`, `scrolls-letterlines`, `scrolls-letterdemo` |
| `READER_INSTALL` | str | | `python -m pip install "scrolls-workbench[reader]" (numpy, pillow, tifffile and imagecodecs)` |
| `kit.__version__` | str | | The package version, `"0.2.0"` at this commit; `pyproject.toml` reads it (`[tool.setuptools.dynamic]`) |

| `start_main(argv=None)` | As `main` | As `main` | Runs Scrolls Starter through `_console` |
| `KitParser` | An `argparse.ArgumentParser` whose `format_help` lists the commands under `GROUPS`' task headings, wrapped to the terminal width, with worked examples | Nothing of its own | Only the top level uses it; each command's own parser is a plain `ArgumentParser` (`parser_class` in `build_parser`) |
| `GROUPS` | tuple of (heading, commands) | | The task groups `--help` shows; a command in no group is listed under "Other" |
| `cmd_help(args)` | 0, or 2 for an unknown topic (with `_unknown`'s message) | Nothing | `python -m kit help` prints the grouped list; `help COMMAND` prints that command's `--help` and the Quick start of its tool page (`_quick_start`) |
| `_quick_start(command)` | str or None | Nothing | The Quick start section of the `docs/tools/` page whose Run field names `python -m kit COMMAND` |
| `_unknown(word, choices, prog)` | 2 | Nothing | Prints `PROG: error: no command 'WORD'. Did you mean: ...? The list: PROG --help` |

## Inputs

The command line only: a command name, its action where it has actions, and that command's arguments. `main(argv)` takes the same as a list of strings. Everything after `--` in `run ... local SLUG -- COMMAND` is passed to the child command unchanged, including words that look like options and literal text such as `$(not executed)`.

## Outputs

The entry point prints nothing of its own except argparse's usage, help and errors (on stdout for `--help`, on stderr for errors). Each command's output is on its page.

| Exit code | Meaning |
| --- | --- |
| `0` | `--help`, or the command's handler returned 0 (or `None`) |
| `1` | Python could not find the package (`No module named kit`), the output pipe was closed before the command finished writing (no traceback), or a command's own failure or an uncaught error with a traceback; see the command's page |
| `2` | A usage error from argparse (no command, an unknown command or action, a bad option), or a command's own bad-input exit; see the command's page |
| `3` | Only from commands that use it, such as `verify` (`pass-uncontrolled`) and `run watch --exit-code` (something new queued) |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `python -m kit: error: the following arguments are required: command`, exit code 2 | No command given | Add a command; `python -m kit --help` lists them |
| `python -m kit: error: no command 'NAME'. Did you mean: A, B? The list: python -m kit --help`, exit code 2 (also from `help NAME`) | A misspelled command, or one that exists only on another branch or in Scrolls-private | Use a suggested name, or pick one from `python -m kit --help` |
| `python -m kit run: error: the following arguments are required: action` (and the same for the other commands with actions), exit code 2 | A command with actions given without one | Add the action, such as `run init` or `provenance check` |
| `scrolls-workbench: error: ...`, `scrolls-letterread: error: ...` and the like, exit code 2 | The same usage errors under an installed script's name | As above |
| `/usr/bin/python3: No module named kit`, exit code 1 | `python -m kit` run outside the clone's root, with the package not installed | `cd` to the repository root, or install the package as [CHANGELOG.md](../../CHANGELOG.md) shows and use `scrolls-workbench` |
| `No module named numpy; python -m pip install "scrolls-workbench[reader]" (numpy, pillow, tifffile and imagecodecs)` | `letterread` or `letterlines` needs a package the reader extra brings (`import_advice`) | Run the install line it prints |
| `No module named zarr; python -m pip install zarr (or "scrolls-workbench[all]", Python 3.11 or newer)` | A letter command was given a zarr input without zarr installed (`import_advice`) | Install zarr, on Python 3.11 or newer for zarr 3 |
| No message, exit code 1, and output cut short | A reader that stops early, as in `python -m kit prizes --json \| head -1`, closed the pipe; the command ends quietly, as Python's documentation advises for SIGPIPE | Nothing, when the cut was meant; otherwise write the output to a file |
| A command's own message | That command's input or environment | See the command's page, linked in the table above |

## How it works

1. `python -m kit` runs `kit/__main__.py`, which imports `main` from `kit/cli.py` and calls `sys.exit(main())`.
2. Importing `kit/cli.py` imports the standard-library-only modules its handlers call (`prizes`, `plan`, `ledger`, `verify`, `auc` and the others in its import line). Modules that need numpy or other packages import them inside functions, so the entry point starts without them.
3. `main()` gets the parser from `_parser(prog, sub_progs)`. The first call builds it with `build_parser` and stores it in `_PARSERS` under the key `(prog, sorted sub_progs)`; later calls in the same process reuse it.
4. It parses the arguments with `_parse`, which deep-copies the namespace so a handler that changes a list default cannot affect a later call, exactly as with a fresh parser.
5. Special case: when the first word is `run` and the arguments hold `--`, it parses only the part before `--`. If the action is `local`, it appends everything after `--` to the child command (`args.cmd`); otherwise it parses the whole line as usual. This works around Python 3.10's argparse, which mishandles a trailing `nargs="*"` after wrapper options (commit `7492129`).
6. It calls `args.func(args)`, the handler that `set_defaults(func=...)` attached to the command, through `_run`, which puts the typed command line in `kit.verify.RUNNING` while it runs (so an install hint names the command actually run) and flushes stdout inside the call. A `BrokenPipeError` there, from a reader that closed the pipe early, points stdout at the null device and returns 1 with no traceback. Otherwise the handler's value is the exit code.
7. A one-command console script (`_console`) builds a fresh parser with `sub_progs={command: script}`, takes that command's sub-parser, parses the arguments with it, and calls its handler.

## Cost and time

`python -m kit prizes --json` took 0.19 s wall in a cloud container (measured 2026-10-16, Python 3.13.16). `tests/test_cli_parser_cache.py` requires 20 calls of `main(["prizes", "--json"])` in one process to take under 5 s. Commit `88fbee4`'s message gives a repeated `main()` at 13 ms per call before the parser cache and 2 ms after (machine not recorded). Memory: Not measured. The entry point runs anywhere; where a command must run (a laptop, or Modal for GPU work and long CPU jobs, the Modal rule, hard rule 11) is on its page.

## For agents

- **Command:** `python -m kit COMMAND [ACTION] [OPTIONS]` from the repository root; `python -m kit --help` lists the commands, and `python -m kit COMMAND --help` gives one command's usage. Machine-readable output is each command's `--json` where it has one.
- **Parse:** the command's own output, as its page says. From the entry point itself, only the exit code and argparse's `error:` line on stderr.
- **Rerun:** The entry point changes nothing; whether a rerun is safe depends on the command (see its page's For agents).
- **Success:** Exit code 0, then the command's own success values.
- **Not a pass:** Exit code 0 from a command whose page says 0 is not enough by itself, such as an `auc` with a null `forward.auc`; exit code 3 from `verify` (no control).
- **Go-ahead:** Nothing for the entry point. Commands that post, upload or rent compute need Chase's yes first; their pages say which.
- **Never:** Edit a command's options without updating its page in the same change (the tool-pages rule, hard rule 16); add a command without a page; run a GPU job through any command on a laptop CPU instead of Modal.

## Tests

```bash
python -m unittest tests.test_cli_parser_cache tests.test_packaging tests.test_localcost_regressions tests.test_kit.CliTest -v
```

`tests/test_cli_parser_cache.py` covers the parser cache (one parser per key, the same namespace as a fresh parser, no leaking list defaults, 20 calls under 5 s). `tests/test_packaging.py` covers the console scripts (each in `pyproject.toml` points at a function here, the one-command scripts equal `CONSOLE_SCRIPTS`, each shows its own name in usage and errors, `scrolls-workbench` runs `prizes` and refuses an unknown command with exit code 2) and that the package version comes from `kit.__version__`. `tests/test_localcost_regressions.py` covers the `run ... local SLUG -- COMMAND` split. `tests/test_kit.py`'s `CliTest` checks that the module docstring names every command and that a reader that stops early ends `prizes --json` and `cost` with exit code 1 and no traceback. `tests/test_repo.py` checks that every documented `python -m kit` command exists, `tests/test_letterdemo.py` runs the `scrolls-letterdemo` function, and `tests/test_letter_scripts.py` checks that `CITATION.cff`'s version equals `__version__`. These ran in 0.14 s here (16 tests, 2026-10-16). They do not install the package or run the console scripts as installed executables; the CI workflow does that (its page is [workbench-package](workbench-package.md)).

## History

- 2026-10-23: `--help` groups the commands by task with worked examples, `help [COMMAND]` shows a command's options and its page's Quick start, and an unknown command suggests the closest names; new commands `find`, `centerline`, `cite`, `prclock`, `prtext` and `tifxyz` (`3376687`).
- 2026-10-21: the usage block and the command table list `start`, `volumeview`, `segzoo`, `routines`, `stale` and `leaderboard`, which they had left out; the checker now compares both (`bbecb37`).
- 2026-10-17: a command whose output pipe closes early (`python -m kit prizes | head -1`) ends with exit code 1 and no traceback; before, it printed a `BrokenPipeError` traceback (`f3b1ac8`).
- 2026-10-17: the module docstring's command list names `meshaudit` and `strokenet`, which it had left out (`e7dce03`).
- 2026-10-16: package version 0.2.0 in `kit/__init__.py`, with `CHANGELOG.md` (`00b0097`).
- 2026-10-16: the parser is built once per process and each parsed namespace is deep-copied; a repeated `main()` went from 13 ms to 2 ms per call (`88fbee4`).
- 2026-10-14: the installable package `scrolls-workbench` with console scripts `scrolls-workbench`, `scrolls-letterread`, `scrolls-letterlines` and `scrolls-letterdemo` (`2582ab7`).
- 2026-10-07: `run ... local SLUG -- COMMAND` parses correctly on Python 3.10 (`7492129`).
- 2026-10-06: first version of `python -m kit` (`2daee8e`).

## Related

- [tooldocs](tooldocs.md): checks every page against this parser.
- [workbench-package](workbench-package.md): `pyproject.toml` and the CI workflow that installs the package and its console scripts.
- [run-ledger](run-ledger.md), [run-local](run-local.md), [modal-row](modal-row.md) and [batch](batch.md): the four pages that split the actions of `run`.
- [CHANGELOG.md](../../CHANGELOG.md): what each package version holds.
- [MAP.md](../MAP.md): one line per module, to find a path.
