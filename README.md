# Scrolls: Vesuvius Challenge workbench

[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab.svg)](#quick-start)
[![Vesuvius Challenge](https://img.shields.io/badge/Vesuvius_Challenge-scrollprize.org-b4965a.svg)](https://scrollprize.org/)

![Concept illustration of layered carbonized papyrus unfolding into a copper surface mesh.](docs/assets/scrolls-readme-hero.webp)

*Concept illustration. [Artwork notes](docs/assets/README.md).*

Open tools, benchmarks and notes for the [Vesuvius Challenge](https://scrollprize.org/), which reads the carbonized Herculaneum scrolls from X-ray CT scans. The tools plan, check and score runs of the official pipeline, [ScrollPrize/villa](https://github.com/ScrollPrize/villa); they do not replace it.

> [!IMPORTANT]
> **This repository does not claim that any letters have been found in any scroll.** An ink map is model output, not a reading.

On June 25, 2026, the Vesuvius Challenge [announced](https://scrollprize.org/firstscroll) that what survives of one scroll, PHerc. 1667, had been unwrapped on a computer and read. This project did not do that. It makes tools.

## Start here

| Door | Where to go |
| --- | --- |
| **Just curious** | Open [Unroll](https://huggingface.co/spaces/SharpMeow/unroll) to see scrolls in 3D in your browser, with nothing to install. In its ink layers, the bright marks are a model's guess at where ink is, not words. Then try the [questions and answers](docs/vesuvius-bible/md/30-faq.md): what the scrolls are and why nobody can simply open them. |
| **Make something tonight** | Let the computer read made-up Greek letters. You need no graphics card and no scan data. First [set up](docs/start-here.md#2-try-scrolls-starter-on-your-computer) on Mac, Linux or Windows, then [run the letter demo](docs/start-here.md#4-optional-suggest-text-from-an-existing-image). |
| **For experts** | See the [findings](docs/FINDINGS.md), failures and corrections included. Then the [ink reader leaderboard](docs/leaderboard.md), with controls beside the scores, and [how we measure](docs/STANDARDS.md). |

[Start Here](docs/start-here.md) is the long guide for beginners. Look up a word in the [glossary](GLOSSARY.md).

The [Quick start](#quick-start) below is for full scroll work. On a computer with no graphics card, its `kit doctor` check ends with `overall: fail`. The first two doors still work there.

## Most used

| Tool | What it does |
| --- | --- |
| [AutoPipeline](docs/tools/autopipeline.md) | Runs villa's tools and ink detection on a released scan, with controls. |
| [Unroll](docs/tools/unroll.md) | Unrolls scroll scans in 3D in your browser, with ink layers. |
| [Ink Atlas](docs/tools/ink-atlas.md) | Seven public ink models side by side on the First Letters surfaces. |
| [Segment Lens](docs/tools/segment-lens.md) | Shows published segment meshes with geometry warnings. |
| [Umbilici](docs/tools/umbilici.md) | Every public scroll center line we know of, for 35 scans, in 3D. |
| [Lasagnetta](docs/tools/lasagnetta.md) | A fast preview of villa's lasagna field, with a self-check against villa. |
| [Headless VC3D](docs/tools/vc3d-agent.md) | Lets an AI agent run villa's VC3D tools with no display. |
| [Scrolls Starter](docs/tools/starter.md) | A beginner path with a practice exercise and a setup checker. |
| [Scroll Text Reader](docs/tools/letterread.md) | Suggests Greek letters in an image, with controls, for a person to check. |

**[See all released tools](docs/releases.md).** Every tool also has a page in [`docs/tools/`](docs/tools/README.md).

## Quick start

You need Python 3.10 or newer. `python -m kit doctor` says what is missing.

```bash
git clone --depth 1 https://github.com/ChaseHendrick/Scrolls.git
cd Scrolls
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[all]"
# open prizes, deadlines and eligible scrolls
python -m kit prizes
# what this machine has and lacks for a run
python -m kit doctor
# the official commands for one eligible scroll, printed and never run
python -m kit plan PHerc0826
```

Every command is in [`docs/tools/cli.md`](docs/tools/cli.md). Install AutoPipeline in its own environment, since both install `kit`.

## Open prizes

Checked December 30, 2026. Deadlines are at 11:59 pm Pacific. [Official rules and submission forms](https://scrollprize.org/prizes)

| Prize | Deadline | In short |
| --- | --- | --- |
| 2027 Grand Prize | June 25, 2027 | Make at least 70% of the preserved characters legible in each counted column of an eligible scroll. |
| [3D Ink Detection Prize ($150,000)](https://scrollprize.org/prizes#3d-ink-detection-prize) | January 10, 2027 | Detect ink directly in CT cubes up to 2.5 mm per side. |
| First Letters | Closed December 24, 2026 | All ten $50,000 prizes are awarded: PHerc. 343, 306B, 211, 846A, 846B, 358, 125, 257, 1218 and 1545 ([last four, December 28, 2026](https://scrollprize.substack.com/p/santa-brought-letters-first-letters)). The task was ten letters, all legible, within one 4 cm² area. |
| Scroll 1 Title | June 25, 2027 | Submit the flattened title-region mesh and a render where papyrologists can read the title. |
| Progress Prizes | December 31, 2026 (next cutoff) | Monthly awards for open contributions that help read the scrolls. |

## Novel findings

- **A one-sheet test for ink maps.** Moving the read surface one layer over removed agreement with a prize-winning PHerc0846B map on 7 of 7 patches, while a sham kept it. [Finding 36](docs/FINDINGS.md#pipeline-and-reader-checks)
- **Two benchmark segments cover the same sheet.** On PHerc0841, w00 and ag896 overlap. A train/test split that treats those segments as independent can put the same papyrus on both sides. [Finding 5 and the overlap measurement](docs/FINDINGS.md#earlier-measurements-and-corrections)
- **Pressed sheets can fool a tracer.** On synthetic fused contacts, widening the SheetHug network’s field of view failed to improve sheet separation under the predeclared test. Its split-recall metric scored a deliberately merged prediction at 0.44 and a perfect one at 0.996. [SheetHug benchmark and limits](docs/tools/sheethug.md)

The [full findings record](docs/FINDINGS.md) keeps every finding with its controls and corrections, failures included. The [ink reader leaderboard](docs/leaderboard.md) and the [results ledger](docs/results.json) hold the measurements.

## Documentation

- [`docs/README.md`](docs/README.md): the docs index, one home per topic.
- [`docs/engine.md`](docs/engine.md): what villa does and what this repository adds.
- [`docs/logs/`](docs/logs/) and [`docs/notebooks/`](docs/notebooks/): dated research notes and worked examples.
- [`CONTRIBUTING.md`](CONTRIBUTING.md), [`AGENTS.md`](AGENTS.md) (rules for AI agents and people), [`SUPPORT.md`](SUPPORT.md) and [`SECURITY.md`](SECURITY.md).

## License

Code and documentation: [Apache-2.0](LICENSE), copyright 2026 Chase Hendrick and Scrolls contributors; see [NOTICE](NOTICE). Cite with [`CITATION.cff`](CITATION.cff).

Third-party software, data, labels, renders and model weights keep their own licenses, which the code license does not cover. Scroll Text Reader's Greek weights are CC BY 4.0 (`letters-v2-ccby`) and CC BY-NC 4.0 (`letters-v2-real`, trained with ICDAR 2023 Greek letters); the Center Finder's weights (`umbilicus-v1`) are CC BY-NC 4.0, because the CT they learned from is. Local OCR language packs keep their source licenses. Check each source's terms, including the [Vesuvius data browser](https://scrollprize.org/data_browser), before use or redistribution.

> [!WARNING]
> Do not commit scroll data, renders or ink maps to this public repository.
