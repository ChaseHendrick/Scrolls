# Scrolls: Vesuvius Challenge workbench

[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab.svg)](#quick-start)
[![Vesuvius Challenge](https://img.shields.io/badge/Vesuvius_Challenge-scrollprize.org-b4965a.svg)](https://scrollprize.org/)

![Concept illustration of layered carbonized papyrus unfolding into a copper surface mesh.](docs/assets/scrolls-readme-hero.webp)

*Concept illustration. [Artwork notes](docs/assets/README.md).*

Open tools, public-data benchmarks and research notes for the [Vesuvius Challenge](https://scrollprize.org/): reading the carbonized Herculaneum papyri from X-ray CT scans. The tools plan, check, score and record runs of the official open-source pipeline, [ScrollPrize/villa](https://github.com/ScrollPrize/villa); they do not replace it.

> [!IMPORTANT]
> **This repository does not claim that any letters have been found in any scroll.** An ink map is model output, not a reading.

## What is here

- **Released tools** (below): each with a guide, from the automatic pipeline and map scorers to viewers and a synthetic letter reader.
- **Public benchmarks:** the [ink reader leaderboard](docs/leaderboard.md) scores every released ink reader on the labeled test segments, with its controls; every number is in [`docs/results.json`](docs/results.json).
- **Findings:** the [findings record](docs/FINDINGS.md), failures included, with a short list under [Novel findings](#novel-findings).
- **Notes and notebooks:** dated research notes in [`docs/logs/`](docs/logs/) and worked examples in [`docs/notebooks/`](docs/notebooks/).

## Start here

- **New to the challenge?** [Start Here](docs/start-here.md) goes from a browser tour to one small task with the official tools, for macOS, Linux and Windows. You can begin without a GPU or programming experience.
- **Look first:** [Unroll](https://huggingface.co/spaces/SharpMeow/unroll) shows scroll scans in 3D in your browser, and the [picture guide](docs/workbench.md) shows the toolbox with real screenshots.
- **Practice offline:** [Scrolls Starter](docs/start-here.md#2-try-scrolls-starter-on-your-computer) has a synthetic exercise and a setup check.
- **Look up a word:** the [glossary](GLOSSARY.md).

## Released tools

<!-- releases:start (generated from docs/releases.json by python -m kit releases render; edit that list, not this section) -->
Every released tool, one line each; each name opens its guide. Generated from [`docs/releases.json`](docs/releases.json).

### Apps, packages and datasets

| Tool | What it does |
| --- | --- |
| [AutoPipeline](docs/tools/autopipeline.md) | Runs villa's VC3D tools and ink detection on a released scan, from surface checks to ink maps scored with controls (package, 0.1.12). |
| [Unroll (interactive 3D scroll viewer)](docs/tools/unroll.md) | Virtually unrolls scroll scans in 3D in your browser, with ink layers, CT tools and an Ink Bench for comparing ink models (Space). |
| [TorchScript ink runner (flat ink inference on CPU, CUDA or Apple MPS, resumable)](docs/tools/torchscript-infer.md) | Flat ink inference with a TorchScript ink model on CPU, CUDA or Apple MPS; --resume continues a stopped run with the same bytes. |
| [Lasagnetta Lite (the lasagna preview on small GPUs, Apple Silicon and CPUs)](docs/tools/lasagnetta.md) | Lasagnetta in small resumable units with bf16 or fp16 on CUDA, Apple MPS or CPU, about half the CPU time in bf16 and a quarter with one student, same weights. |
| [inkrender (Reader V3 ink maps much faster on one GPU, identical to villa's)](docs/tools/inkrender.md) | Moves villa's per-tile ink normalization to the GPU and blends whole Reader V3 maps on the GPU in one process, with a parity check against villa's command. |
| [fibrs backend (faster AFV fiber tracing, checked to match Qual's)](docs/tools/fibrs-backend.md) | Switches AFV fiber tracing between Qual's AVF_SPLINE_GENERATOR and praveenperera's fibrs with the same flags, and checks two .afv files for identical fibers. |
| [Ink preview server (an ink model's map of the view on screen)](docs/tools/inkpreview.md) | A local server that maps only the window a viewer shows with an ink model, on villa's flat inference grid, with a reversed-layer control view. |
| [Ringleader (winding labels for every sheet in a z-slice, in one solve)](docs/tools/ringleader.md) | Labels every m7 sheet pixel of a z-slice with its winding in one solve; hands its surest labels to villa's spiral fit as relative windings (corrected in 1.2.0). |
| [Fiber stop score (two opt-in settings for villa's beam fiber tracer)](docs/tools/fiber-stop-score.md) | Ends a beam fiber trace before it slides onto the next fiber; with the sheet-plane penalty it was tested with. villa draft PRs #2377 and #2265. |
| [Umbilici (center lines of 35 Herculaneum scans)](docs/tools/umbilici.md) | Every public center line (umbilicus) we know of for 35 scans, 91 lines from seven sources, in 3D over the CT, with line ends outside the scroll hidden (Space). |
| [Parting (same layer or next layer where two papyrus layers touch)](docs/tools/parting.md) | Scores whether a point where two papyrus layers touch lies on the same layer or the next, against base dinovol's cosine; code and model file. |
| [Vesuvius Radar (new papers, code and data for the scrolls)](docs/tools/vesuvius-radar.md) | New papers, code, models, data and videos that could help read the scrolls, scored around the clock, with a weekly digest, an API and MCP (Space). |
| [Crackle Check (is there ink crackle in this patch?)](docs/tools/crackle-check.md) | Asks one ink model whether a small patch of a segment shows ink crackle, with the reversed layer order as its control (Space, API and MCP). |
| [Snapped Labels (published surface labels moved onto the papyrus)](docs/tools/snapped-labels.md) | Every published surface label of PHerc0139, PHerc0814, PHerc0841 and PHerc0172, moved onto the papyrus recto face, as tifxyz meshes with a viewer on live CT. |
| [AFV Fibers (papyrus fiber curves for six whole scans)](docs/tools/afv-fibers.md) | Papyrus fiber curves from Qual's AFV V2 for six whole scans, as .afv files VC3D opens, with a Space to explore any box and a fiber-set catalog. |
| [Ink Atlas (seven ink models on the First Letters surfaces)](docs/tools/ink-atlas.md) | Seven public ink models on the same First Letters surfaces, one 9.6 um canvas: a dataset, a Space with a loupe and compare, and an MCP server. |
| [Lasagnetta (fast preview of villa's lasagna field)](docs/tools/lasagnetta.md) | A fast preview of villa's lasagna field, about 5 times faster than villa predict3d (6.6 times with larger tiles), with a built-in self-check against villa. |
| [Fiber Checker (are papyrus fibers visible on a traced surface?)](docs/tools/fibercheck.md) | A free per-patch fiber map of any traced segment or your own tifxyz, with a self-check on every run, as a Space and a command line tool. |
| [Lasagna Fields](docs/tools/lasagna-fields.md) | Find 56 published fields across 35 scrolls, copy normals URLs, download data and preview the selected acquisition. |
| [Segment Lens (published segment geometry viewer)](docs/tools/segment-lens.md) | Shows published segment meshes with geometry warnings and the Segment Atlas table, with an API and MCP server for agents (Space). |
| [dinovol embeddings of PHerc0841](docs/tools/dinovol-embeddings.md) | Precomputed dinovol embeddings of the whole PHerc0841 scan, to search, cluster or segment by feature similarity without a GPU. |
| [Headless VC3D for agents](docs/tools/vc3d-agent.md) | An MCP server and shell command that let an AI agent run villa's VC3D tools with no display, checks built in (package, 1.1.1). |
| [Ink Lens (control-checked ink on your own VC3D region)](docs/tools/ink-lens.md) | Checks one region of your own VC3D segment for ink in seconds, keeping only ink above its own reversed-depth control (Space). |
| [Scrolls Starter: a beginner path into the tools](docs/tools/starter.md) | A beginner path in your browser: a synthetic practice exercise with a control, a setup checker and a Scroll Text Reader command builder. |
| [Inkfilter: fixed surface-volume filters](docs/tools/inkfilter.md) | Makes model-free maps from a surface-volume window, each with a reversed-depth control; not a trained reader (package). |
| [Scroll Lens (3D DINO, ink and surface models on scan cubes)](docs/tools/scroll-lens.md) | Shows what the organizers' 3D models (dinovol, 3D ink, recto surface) see inside a cube of a public scan (Space). |

### Scrolls kit

Command-line tools, benchmarks and script folders that run from a clone of this repository. [Guide](docs/tools/cli.md). Every tool, one line each, is on [docs/releases.md](docs/releases.md); each area below opens its part of that page.

| Area | Tools |
| --- | --- |
| [Pipeline and agents](docs/releases.md#pipeline-and-agents) | 4 |
| [Viewers and apps](docs/releases.md#viewers-and-apps) | 7 |
| [Surfaces and tracing](docs/releases.md#surfaces-and-tracing) | 23 |
| [Ink maps and models](docs/releases.md#ink-maps-and-models) | 6 |
| [Scoring and controls](docs/releases.md#scoring-and-controls) | 19 |
| [Letters and titles](docs/releases.md#letters-and-titles) | 6 |
| [Data and downloads](docs/releases.md#data-and-downloads) | 10 |
| [Training](docs/releases.md#training) | 10 |
| [Planning and prizes](docs/releases.md#planning-and-prizes) | 5 |
| [Compute and cost](docs/releases.md#compute-and-cost) | 10 |
| [Records and provenance](docs/releases.md#records-and-provenance) | 3 |
| [Releases and repository](docs/releases.md#releases-and-repository) | 5 |
<!-- releases:end -->

## Quick start

Python 3.10 or newer. Most `kit` commands need only the standard library; the map tools add numpy and tifffile, and the heavy pipeline (VC3D, PyTorch, ink models) comes from villa. `python -m kit doctor` says what is missing.

```bash
git clone --depth 1 https://github.com/ChaseHendrick/Scrolls.git
cd Scrolls
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[all]"
# open prizes, deadlines and eligible scrolls, from a dated snapshot
python -m kit prizes
# what this machine has and lacks for a run
python -m kit doctor
# the official commands for one eligible scroll, printed and never run
python -m kit plan PHerc0826
# score an ink map against its labels, with the reverse-depth map as control
python -m kit auc MAP.tif --control MAP_reverse.tif --labels L/inklabels.zarr --mask L/supervision.zarr
# Scroll Text Reader on synthetic letters
scrolls-letterdemo
python -m unittest discover -s tests
```

Every command is in [`docs/tools/cli.md`](docs/tools/cli.md), and every tool has a page in [`docs/tools/`](docs/tools/README.md). Install AutoPipeline in its own environment, since both install `kit`.

## Open prizes

Checked December 19, 2026. Deadlines are at 11:59 pm Pacific. [Official rules, eligible scrolls and submission forms](https://scrollprize.org/prizes)

| Prize | Deadline | What qualifies |
| --- | --- | --- |
| 2027 Grand Prize | June 25, 2027 | Unroll the recto of an eligible scroll and make at least 70% of the preserved characters in each counted column individually legible. The rules specify an exception for small disconnected outer patches. |
| [3D Ink Detection Prize ($150,000)](https://scrollprize.org/prizes#3d-ink-detection-prize) | January 10, 2027 | Detect ink directly in CT cubes up to 2.5 mm per side. The organizers expect at least ten consecutive letters in each of at least five evaluation regions. |
| First Letters | June 25, 2027 | Show ten letters the organizers can read within one 4 cm² area. The organizers list 16 eligible scrolls and will give awards for up to four more scrolls. |
| Scroll 1 Title | June 25, 2027 | Submit the flattened title-region mesh and a render in which papyrologists can read the title. |
| Progress Prizes | December 31, 2026 is the next cutoff | Monthly awards for open contributions that help read the scrolls. Multiple entries per month are welcome. |

## Novel findings

- **Pressed sheets can fool a tracer.** On synthetic fused contacts, widening the SheetHug network’s field of view failed to improve sheet separation under the predeclared test. Its split-recall metric scored a deliberately merged prediction at 0.44 and a perfect one at 0.996. [SheetHug benchmark and limits](docs/tools/sheethug.md)
- **Surface placement depends on the scroll.** On PHerc0814 and PHerc0841, labelsnap brought surface labels closer to the recto. On a later PHerc0009B check, the estimated gain was 0.24 voxels and its 95% interval included zero. [Finding 22 and the follow-up](docs/FINDINGS.md#tool-results)
- **Two benchmark segments cover the same sheet.** On PHerc0841, w00 and ag896 overlap. A train/test split that treats those segments as independent can put the same papyrus on both sides. [Finding 5 and the overlap measurement](docs/FINDINGS.md#earlier-measurements-and-corrections)
- **No lead shortcut for ink on two Paris fragments.** Comparing scans taken either side of lead's 88 keV absorption edge did not separate labeled ink from blank papyrus (mean 0.517 against a 0.55 bar; chance is 0.5). [Finding 31](docs/FINDINGS.md#pipeline-and-reader-checks)
- **A fine scan can teach the coarse CT to keep thin gaps open.** Trained against each scroll's own 1.129 um scan, a network reading the 9.362 um CT separated thin air gaps from sheets better than the CT on PHerc0139 and PHerc0814 (AUC gain 0.039 on each); it does not carry over between scrolls. [Finding 32](docs/FINDINGS.md#pipeline-and-reader-checks)
- **Touching sheets look like one sheet at 9 um.** Where two PHerc0139 windings touch, the scan holds about one sheet of material (area ratio 0.89 at 9.362 um, where two sheets would give about 2), so no sharper local model can split them. [Finding 33](docs/FINDINGS.md#pipeline-and-reader-checks)
- **Crush axes reflect the scanning case, not the burial.** 36 rolls' crush axes cluster only because of how scrolls sit in their cases; with no find-spot per roll, flattening groups cannot be tied to where rolls lay. [Finding 34](docs/FINDINGS.md#pipeline-and-reader-checks)
- **A finer scan adds little ink-specific contrast in raw CT.** On one PHerc0814 segment the recto's gain at 1.129 um over pooled voxels was matched by the uninked verso (margin 0.001 against a 0.01 bar). [Finding 35](docs/FINDINGS.md#pipeline-and-reader-checks)
- **A one-sheet test for ink maps.** Moving the read surface one layer over removed agreement with a prize-winning PHerc0846B map on 7 of 7 patches, while a sham kept it. [Finding 36](docs/FINDINGS.md#pipeline-and-reader-checks)

The [full findings record](docs/FINDINGS.md) keeps the original numbering, controls and corrections. The [results ledger](docs/results.json) contains the measurements.

## Documentation

- [`docs/README.md`](docs/README.md): the docs index, one home per topic.
- [`docs/MAP.md`](docs/MAP.md): the repository map, one row per module and script.
- [`docs/engine.md`](docs/engine.md): what villa does, what `kit/` adds, and what this repository does not do.
- [`docs/prizes.md`](docs/prizes.md), [`docs/state-of-play.md`](docs/state-of-play.md), [`docs/pipeline.md`](docs/pipeline.md): the prizes, what has been tried, and how a scan becomes text.
- [`AGENTS.md`](AGENTS.md) and [`docs/AI-AGENTS.md`](docs/AI-AGENTS.md): rules for AI agents and for people; [`docs/QUALITY.md`](docs/QUALITY.md), [`docs/NOVELTY.md`](docs/NOVELTY.md) and [`docs/TESTING.md`](docs/TESTING.md): the bar for claims and tests.
- [`CONTRIBUTING.md`](CONTRIBUTING.md), [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md), [`SECURITY.md`](SECURITY.md) and [`SUPPORT.md`](SUPPORT.md).

## License

Code and documentation: [Apache-2.0](LICENSE), copyright 2026 Chase Hendrick and Scrolls contributors; see [NOTICE](NOTICE). Cite with [`CITATION.cff`](CITATION.cff).

Third-party software, data, labels, renders and model weights keep their own licenses, which the code license does not cover. Scroll Text Reader's Greek weights are CC BY 4.0 (`letters-v2-ccby`) and CC BY-NC 4.0 (`letters-v2-real`, trained with ICDAR 2023 Greek letters); the Center Finder's weights (`umbilicus-v1`) are CC BY-NC 4.0, because the CT they learned from is. Local OCR language packs keep their source licenses. Check each source's terms, including the [Vesuvius data browser](https://scrollprize.org/data_browser), before use or redistribution.

> [!WARNING]
> Do not commit scroll data, renders or ink maps to this public repository.
