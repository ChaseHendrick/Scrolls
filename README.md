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

## Everything released

<!-- everything-released:start (generated from docs/readme-releases.json by python -m kit releases render; edit that list, not this section) -->
Everything released so far, sorted by what you want to do; open a line to see its list.

<details>
<summary><b>Open in your browser</b> (6)</summary>

| Name | What it is |
| --- | --- |
| [Unroll](https://huggingface.co/spaces/SharpMeow/unroll) | See scrolls in 3D and unroll them on screen, with ink layers. [Tool page](docs/tools/unroll.md) |
| [Umbilici](https://huggingface.co/spaces/SharpMeow/umbilici) | Every public scroll center line we know of, for 35 scans, in 3D. [Tool page](docs/tools/umbilici.md) |
| [Segment Lens](https://huggingface.co/spaces/SharpMeow/segment-lens) | Published papyrus surfaces in 3D, with holes, folds and stretched parts marked. [Tool page](docs/tools/segment-lens.md) |
| [Vesuvius Radar](https://huggingface.co/spaces/SharpMeow/vesuvius-radar) | New papers, code, data and videos about the scrolls, with a weekly digest. [Tool page](docs/tools/vesuvius-radar.md) |
| [Fiber Checker](https://huggingface.co/spaces/SharpMeow/fiber-checker) | Shows where papyrus fibers are visible on a traced surface, patch by patch. [Tool page](docs/tools/fibercheck.md) |
| [Ink Lens](https://huggingface.co/spaces/SharpMeow/ink-lens) | Checks one region of your own traced surface for ink, against a control. *Still experimental.* [Tool page](docs/tools/ink-lens.md) |

</details>

<details>
<summary><b>Read and learn</b> (18)</summary>

| Name | What it is |
| --- | --- |
| [Start Here](docs/start-here.md) | The long beginner guide: first in the browser, then on your computer. |
| [Questions and answers](docs/vesuvius-bible/md/30-faq.md) | What the scrolls are and why nobody can simply open them. |
| [What is Scrolls Workbench?](docs/workbench.md) | A picture guide to this toolbox and what to open first. |
| [Scrolls Starter](docs/tools/starter.md) | A beginner path with a practice exercise and a check of your computer. |
| [Letter demo](docs/tools/letterdemo.md) | Lets the computer read four lines of made-up Greek letters, as a test. |
| [The Vesuvius Challenge Bible](docs/vesuvius-bible/index.md) | A free reference book on the scrolls and the challenge, with sources. |
| [Glossary](GLOSSARY.md) | The technical words used here, A to Z, in plain language. |
| [The pipeline](docs/pipeline.md) | The steps from a scan to unwrapped papyrus and ink, explained. |
| [Tracing tools: which one for what](docs/tracing-tools.md) | Helps you choose a public tool to trace, edit or check a surface. |
| [Segments without VC3D](docs/segments-without-vc3d.md) | How to look at and measure a traced surface on any laptop. [Tool page](docs/tools/tifxyz.md) |
| [Research integrity guide](docs/integrity.md) | How to keep a scroll claim within its evidence, with a checker. [Tool page](docs/tools/integrity.md) |
| [Findings](docs/FINDINGS.md) | What we measured ourselves, with limits, corrections and failures. |
| [Ink reader leaderboard](docs/leaderboard.md) | October 2026 scores of public ink models, with their controls beside them. |
| [Results ledger](docs/results.json) | Every benchmark number with its settings and source, for programs to read. |
| [How we measure](docs/STANDARDS.md) | The rules behind our scores, beside what the community does. |
| [Community standards](docs/standards/README.md) | Draft formats for scroll data and tests that anyone can check. |
| [Rules for scroll work, checked by computer](docs/theorems/README.md) | Five short pages of known mathematics behind scroll work. |
| [Lean proofs](math/README.md) | The proof files behind those five pages, and how to check them. |

</details>

<details>
<summary><b>Models</b> (7)</summary>

| Name | What it is |
| --- | --- |
| [Scroll Text Reader](docs/tools/letterread.md) | Suggests Greek letters in an image, with controls, for a person to check. |
| [Center Finder](docs/tools/umbilicus.md) | Finds the center line a scroll is wound around, from its scan. *Non-commercial license.* |
| [Lasagnetta](https://huggingface.co/SharpMeow/lasagnetta) | A fast preview of the official papyrus layer field, with a self-check. *Still experimental.* *Non-commercial license.* [Tool page](docs/tools/lasagnetta.md) |
| [Lasagnetta Lite](docs/tools/lasagnetta.md) | The same preview for small graphics cards, Apple computers and plain processors. *Still experimental.* *Non-commercial license.* |
| [Parting](https://huggingface.co/SharpMeow/parting-v1) | Where two papyrus layers touch, scores whether two points share a layer. *Non-commercial license.* [Tool page](docs/tools/parting.md) |
| [Greek letter classifier](docs/tools/letterclass.md) | Names Greek capitals in boxes you mark on photographs of papyrus. *Still experimental.* |
| [StrokeNet](docs/tools/strokenet.md) | Scores how much part of an ink map looks like lines of text. *Still experimental.* *Non-commercial license.* |

</details>

<details>
<summary><b>Data sets</b> (12)</summary>

| Name | What it is |
| --- | --- |
| [First Letters ink atlas](https://huggingface.co/datasets/SharpMeow/first-letters-ink-atlas) | Ink maps from seven public models on the same 32 traced surfaces. *Non-commercial license.* [Tool page](docs/tools/ink-atlas.md) |
| [Segment Atlas](https://huggingface.co/datasets/SharpMeow/vesuvius-segment-atlas) | Size, holes, folds and stretch of every published surface, in one table. *Non-commercial license.* [Tool page](docs/tools/atlas.md) |
| [AFV Fibers](https://huggingface.co/spaces/SharpMeow/afv-fibers) | Papyrus fiber curves for six whole scans, with a viewer. *Non-commercial license.* [Tool page](docs/tools/afv-fibers.md) |
| [Lasagna Fields](https://huggingface.co/spaces/SharpMeow/lasagna-fields) | Find, preview and download published maps of papyrus layer direction. *Non-commercial license.* [Tool page](docs/tools/lasagna-fields.md) |
| [Snapped Labels](https://huggingface.co/spaces/SharpMeow/snapped-labels) | Published surface labels of four scrolls, moved onto the papyrus, with a viewer. *Non-commercial license.* [Tool page](docs/tools/snapped-labels.md) |
| [Center lines](https://huggingface.co/datasets/SharpMeow/vesuvius-center-lines) | Public scroll center lines by several makers, as files for VC3D. *Non-commercial license.* |
| [dinovol embeddings of PHerc0841](https://huggingface.co/spaces/SharpMeow/dinovol-embeddings) | Ready-made AI features of one whole scan, to search for similar spots. *Non-commercial license.* [Tool page](docs/tools/dinovol-embeddings.md) |
| [PHerc0139 papyrus surface table](docs/data/pherc0139-snap-sites/README.md) | Where the papyrus surface lies at 108 sites, measured in two scans. *Non-commercial license.* |
| [ScrollSim 4.0 ink crops](https://huggingface.co/datasets/SharpMeow/scrollsim4-ink3d-crops) | 792 made-up 3D scan pieces with exact ink and layer labels. |
| [ScrollSim 4.0 touching sheets](https://huggingface.co/datasets/SharpMeow/scrollsim4-touching-sheets) | 15,020 made-up scan patches of papyrus sheets that touch or do not. |
| [ScrollSim 3D ink benchmark](https://huggingface.co/datasets/SharpMeow/scrollsim-ink3d) | 23 made-up 3D pieces with known ink, to compare ink methods fairly. *Still experimental.* [Tool page](docs/tools/simink3d.md) |
| [ScrollSim tiles](https://huggingface.co/datasets/SharpMeow/scrollsim-tiles) | An earlier set: 12,000 made-up scan tiles where every layer is known. |

</details>

<details>
<summary><b>Command line tools: run the whole pipeline</b> (11)</summary>

| Name | What it is |
| --- | --- |
| [AutoPipeline](docs/tools/autopipeline.md) | Runs the official scroll tools on one scan, from surfaces to ink maps. |
| [Scrolls kit](docs/tools/cli.md) | Every command of this repository's toolbox, on one page. |
| [Local setup checker](docs/tools/doctor.md) | Says what your computer has and lacks for scroll work. |
| [Pipeline planning](docs/tools/plan.md) | Prints the official commands for one scroll, without running them. |
| [Scan catalog and batch plans](docs/tools/batch.md) | Lists every released scan and plans runs over many of them. |
| [Scroll to ink in one command](docs/tools/scroll2ink.md) | From a public scan and one start point to an ink map. *Still experimental.* |
| [Swap any stage by name](docs/tools/stagereg.md) | Lists the known options for each step of scroll reading, with their licenses. |
| [Public prize snapshot](docs/tools/prizes.md) | Lists open prizes, deadlines and eligible scrolls from a dated copy. |
| [Submission folder check](docs/tools/submitcheck.md) | Checks a prize entry folder against the published file rules. |
| [3D ink scoring-region checker](docs/tools/ink3dreserve.md) | Says whether training data touches regions the 3D ink prize keeps for scoring. *Still experimental.* |
| [guardsplit](docs/tools/guardsplit.md) | Picks a safe test region and says how much training data it costs. *Still experimental.* |

</details>

<details>
<summary><b>Command line tools: get data</b> (19)</summary>

| Name | What it is |
| --- | --- |
| [Find and cite](docs/tools/find.md) | Lists everything public about one scroll and prints its credit line. |
| [Public bucket downloader](docs/tools/fetch.md) | Downloads public scroll data and continues where it stopped. |
| [Center line download](docs/tools/centerline.md) | Downloads the best public center line of a scroll, ready for VC3D. |
| [Fast public label downloads](docs/tools/hfpull.md) | Downloads the organizers' public data folders quickly, each file once. |
| [zarrbox](docs/tools/zarrbox.md) | Copies one box out of a huge scan and checks the copy. |
| [vc3d-catalog](docs/tools/vc3d-catalog.md) | Gives links to public scans and surfaces, and downloads public ink models. |
| [Published ink labels and model exposure](docs/tools/labels.md) | Lists published ink labels and which public models trained on them. |
| [AFV fiber streaming](docs/tools/fibers.md) | Gets the papyrus fibers in one box without downloading the whole set. |
| [vcobjread](docs/tools/vcobjread.md) | Reads VC3D project files without VC3D and writes their fibers as JSON files. *Still experimental.* |
| [Layer extraction and shuffle control](docs/tools/layers.md) | Saves scan layers as images, also in shuffled order as a control. |
| [VC3D false-404 fix](docs/vc3d-false-404.md) | Stops VC3D from showing empty holes where scan data does exist. [Tool page](docs/tools/vc3dfix.md) |
| [False-404 test relay](docs/tools/false404-relay.md) | Imitates false missing-file answers from a server, to test programs against them. |
| [voltransform](docs/tools/voltransform.md) | Finds the same point in two different scans of one scroll. |
| [volcodec](docs/tools/volcodec.md) | Compresses scan data without losing anything. |
| [volcodec-compat](docs/tools/volcodec-compat.md) | Compresses scan data to a set quality; it missed its size goal. *Still experimental.* |
| [Bucket Sentinel](docs/tools/sentinel.md) | Checks new public scroll uploads for files that do not line up. *Still experimental.* |
| [datacard](docs/tools/datacard.md) | Checks that a scroll data set states its sources, license and checksums. *Still experimental.* |
| [modelcard](docs/tools/modelcard.md) | Says what the page of an ink or surface model is missing. *Still experimental.* |
| [planeorder](docs/tools/planeorder.md) | Records which layer order an ink map used and how it was chosen. *Still experimental.* |

</details>

<details>
<summary><b>Command line tools: look at scans and maps</b> (7)</summary>

| Name | What it is |
| --- | --- |
| [Offline ink map comparison viewer](docs/tools/view.md) | Makes one web page, usable offline, to compare ink maps side by side. |
| [volpreview](docs/tools/volpreview.md) | Saves quick pictures or moving images of a scan, with no viewer needed. |
| [Volume on a sheet in Neuroglancer](docs/tools/sheetview.md) | Paints scan values on a traced surface and shows it in a web viewer. |
| [Volume overlay links](docs/tools/volumeview.md) | Makes web viewer links that lay a prediction over its scan. |
| [vc3dtheme](docs/tools/vc3dtheme.md) | Dark, light and high contrast looks for the VC3D app. |
| [VC3D plugins](plugins/README.md) | Adds our tools to a plugin menu that official VC3D does not have. *Still experimental.* [Tool page](docs/tools/vc3d-plugins.md) |
| [Terminal look and mouse viewer](docs/tools/termstyle.md) | Gives every kit command one clear look in the terminal, with mouse scrolling. |

</details>

<details>
<summary><b>Command line tools: trace and unroll</b> (19)</summary>

| Name | What it is |
| --- | --- |
| [freshmap](docs/tools/freshmap.md) | Maps the papyrus in a scroll that nobody has traced yet. *Still experimental.* |
| [Published segment coverage](docs/tools/coverage.md) | Shows which parts of a scroll published surfaces cover, and the gaps. |
| [Ringleader](docs/tools/ringleader.md) | Numbers the turns of papyrus in a slice of a scan, all at once. |
| [winddir](docs/tools/winddir.md) | Tells which way a scroll is wound, with a table of 27 scans. *Still experimental.* |
| [slicechains](docs/tools/slicechains.md) | Tells which way a scroll is wound from its predicted surfaces alone. *Still experimental.* |
| [Relative windings in a box](docs/tools/windlabel-box.md) | Counts papyrus turns around a point, as input for the official unrolling. |
| [axispolish](docs/tools/axispolish.md) | Moves a scroll's center line to where the papyrus winds around it most. |
| [Autocrop](docs/tools/autocrop.md) | Keeps the parts of an automatic unrolling most likely on the right turn. *Still experimental.* |
| [trackcmp](docs/tools/trackcmp.md) | Compares, cuts and joins the track files the official unrolling reads. *Still experimental.* |
| [Label snap](docs/tools/labelsnap.md) | Moves a surface label onto the written side of its papyrus layer. |
| [Label snap on a finer scan](docs/tools/finesnap.md) | Moves a surface label onto the papyrus as seen in a finer scan. |
| [snap](docs/tools/snap.md) | Moves a traced surface onto the nearest predicted papyrus layer. *Still experimental.* |
| [Bounded surface correction](docs/tools/surfacefix.md) | Tests small shifts of a traced surface; none has passed on real papyrus yet. *Still experimental.* |
| [seamjoin](docs/tools/seamjoin.md) | Joins the surfaces of two neighboring turns into one. |
| [mesh2tifxyz](docs/tools/mesh2tifxyz.md) | Turns an ordinary 3D triangle surface into the grid format VC3D reads. *Still experimental.* |
| [tifxyzrescale](docs/tools/tifxyzrescale.md) | Corrects a surface's stated scale so its pictures are not stretched. *Still experimental.* |
| [fibrs backend](docs/tools/fibrs-backend.md) | Switches fiber tracing to a faster program and checks that the fibers match. |
| [Fiber stop score](docs/tools/fiber-stop-score.md) | Two settings meant to keep the official fiber tracer on one fiber; not merged. *Still experimental.* |
| [tracerspeed](docs/tools/tracerspeed.md) | Runs one official tracing model faster, with the same results. *Still experimental.* |

</details>

<details>
<summary><b>Command line tools: ink maps and letters</b> (17)</summary>

| Name | What it is |
| --- | --- |
| [Inkfilter](docs/tools/inkfilter.md) | Makes simple ink maps with fixed filters, no trained model, each with a control. |
| [Ink preview server](docs/tools/inkpreview.md) | Runs an ink model on just the part of a surface you are viewing. |
| [TorchScript ink runner](docs/tools/torchscript-infer.md) | Runs an ink model on almost any computer and continues after a stop. |
| [inkrender](docs/tools/inkrender.md) | Makes Reader V3 ink maps faster on one graphics card, checked against the original. *Still experimental.* |
| [v8in ink model runner](docs/tools/v8in-run.md) | Runs Youssef Nader's public v8in ink model on surface images. |
| [hecateprep](docs/tools/hecateprep.md) | Prepares surface images for the public Hecate ink model. |
| [canvasorient](docs/tools/canvasorient.md) | Turns a traced surface's picture upright before ink detection, and the map back. |
| [Mac ink scripts](docs/tools/mac-w045.md) | Runs and checks public ink models on an Apple computer. |
| [gpurender](docs/tools/gpurender.md) | Cuts scan layers along a traced surface faster; graphics card part not yet tested. *Still experimental.* |
| [fasttiles](docs/tools/fasttiles.md) | Reads surface tiles for an ink model without fetching anything twice. |
| [Ink map ensemble](docs/tools/ensemble.md) | Combines several ink maps of the same surface into one. |
| [Checkpoint averaging](docs/tools/soup.md) | Averages several saved versions of one ink model into one. |
| [mapscale](docs/tools/mapscale.md) | Says what number range an ink map uses before you apply a cutoff. |
| [Greek character language model](docs/tools/greeklm.md) | Learns which Greek letters tend to follow each other, from public texts. |
| [Greek gap restoration benchmark](docs/tools/greekfill.md) | Hides letters in known Greek text and scores how well models restore them. |
| [greekpages](docs/tools/greekpages.md) | Makes made-up Greek pages with known letters, for training letter readers. *Still experimental.* |
| [selflabel](docs/tools/selflabel.md) | Tests whether a Greek language model can teach the letter classifier. *Still experimental.* |

</details>

<details>
<summary><b>Command line tools: check surfaces</b> (27)</summary>

| Name | What it is |
| --- | --- |
| [meshqa](docs/tools/meshqa.md) | Checks a traced surface for loading faults and jumps to another layer. |
| [traceqa](docs/tools/traceqa.md) | Checks a growing surface step by step and names the last good step. *Still experimental.* |
| [certify](docs/tools/certify.md) | Marks the bad cells of a traced surface and finds its largest clean square. *Still experimental.* |
| [vc3d-seat](docs/tools/vc3d-seat.md) | Scores whether a traced surface really lies on a papyrus layer. |
| [sheetplate](docs/tools/sheetplate.md) | Draws a traced surface where it leans most, to check for layer changes there. *Still experimental.* |
| [Segment stack check](docs/tools/stackcheck.md) | Checks the order, spacing and overlaps of neighboring traced surfaces. |
| [Surface overlap and map comparison](docs/tools/overlap.md) | Checks whether two traced surfaces cover the same piece of papyrus. |
| [Mesh and cross-scan audit](docs/tools/meshaudit.md) | Checks that surfaces and scans of the same scroll line up. |
| [framecheck](docs/tools/framecheck.md) | Catches surface images made from the wrong scan, scale or position. *Still experimental.* |
| [flatcheck](docs/tools/flatcheck.md) | Shows where flattening a surface stretches, squeezes or slants it. |
| [UV overlap gate](docs/tools/uvgate.md) | Checks that a flattened surface never overlaps itself. |
| [curvledger](docs/tools/curvledger.md) | Measures the stretch that no flattening of a surface can avoid. *Still experimental.* |
| [windrules](docs/tools/windrules.md) | Checks a trace against rules that every rolled sheet obeys. *Still experimental.* |
| [windstack](docs/tools/windstack.md) | Checks that numbered turns lie about one layer apart. |
| [Relative winding consistency check](docs/tools/windconsistency.md) | Checks that a set of turn counts can all be true together. |
| [windchains](docs/tools/windchains.md) | Checks that the turn numbers in an official unrolling file agree. *Still experimental.* |
| [loopcert](docs/tools/loopcert.md) | Says which joins between surface patches the loops can vouch for. *Still experimental.* |
| [jumpcount](docs/tools/jumpcount.md) | Counts where a traced sheet slid onto its neighbor, against a reference you trust. *Still experimental.* |
| [Seam-aware winding switches](docs/tools/seamswitch.md) | Counts how often an unrolling puts one sheet on two different turns. *Still experimental.* |
| [fiberqa](docs/tools/fiberqa.md) | Finds jumps, doubles and other faults in drawn papyrus fibers. |
| [predaudit](docs/tools/predaudit.md) | Checks a predicted papyrus surface against its own scan, with no labels. *Still experimental.* |
| [cubescore](docs/tools/cubescore.md) | Scores predicted papyrus surfaces on labeled cubes, counting merged and broken layers. *Still experimental.* |
| [Touching-sheets benchmark](docs/tools/hopbench.md) | Tests how often a check misses a jump between two touching layers. |
| [SheetHug](docs/tools/sheethug.md) | Made-up pressed papyrus layers, and a score that notices when they get merged. *Still experimental.* |
| [defectbench](docs/tools/defectbench.md) | Made-up surfaces with known faults, to test repair and warning tools. *Still experimental.* |
| [joinbench](docs/tools/joinbench.md) | Made-up rolls with known layer numbers, to test ways of numbering joined surface patches. *Still experimental.* |
| [Planted defect generator](docs/tools/planted.md) | Puts known faults into made-up surfaces, to test the checking tools. |

</details>

<details>
<summary><b>Command line tools: check and score ink</b> (15)</summary>

| Name | What it is |
| --- | --- |
| [Controlled ink scoring](docs/tools/auc.md) | Scores an ink map against known ink, next to a control. |
| [Letter-scale ink score](docs/tools/hpscore.md) | Scores an ink map after removing broad changes in brightness. |
| [Ink map self-check](docs/tools/sheetcheck.md) | Checks whether an ink map follows its own papyrus layer, not a neighbor. |
| [Ink map agreement check](docs/tools/verify.md) | Checks that two ink maps of the same input agree. |
| [Text-row pattern score](docs/tools/rowscore.md) | Measures repeating bands in an ink map; it does not read text. |
| [Controlled benchmark gate](docs/tools/gate.md) | Says whether recorded ink scores pass the rules set beforehand. |
| [Ink offset diagnostic](docs/tools/offsetdiag.md) | Measures how an ink score changes when the surface moves slightly. *Still experimental.* |
| [readerseen](docs/tools/readerseen.md) | Says whether Reader V3 was trained on a given spot. |
| [Exposure Atlas](docs/tools/expatlas.md) | Shows which labeled segments public ink models already saw in training. *Still experimental.* |
| [3D ink crop scorer](docs/tools/ink3dcrop.md) | Scores a 3D ink prediction on a small cube, with controls. *Still experimental.* |
| [3D ink false alarm check](docs/tools/ink3dhardneg.md) | Counts how often a 3D ink model marks cracks or bare papyrus as ink. *Still experimental.* |
| [Scan recipe comparison](docs/tools/sqrecipe.md) | Compares two scans of one scroll against a finer third scan. *Still experimental.* |
| [Synthetic map controls](docs/tools/phantom.md) | Makes test images with known answers, to check the scoring tools. |
| [finite](docs/tools/finite.md) | Refuses scores and maps made from broken numbers. |
| [samplebound](docs/tools/samplebound.md) | Says how many samples you need to compare two ink scores. *Still experimental.* |

</details>

<details>
<summary><b>Command line tools: made-up scrolls and training</b> (16)</summary>

| Name | What it is |
| --- | --- |
| [ScrollSim 4.0](docs/scrollsim4-guide.md) | Makes made-up scroll scans, round, crushed or folded, where every answer is known. *Still experimental.* [Tool page](docs/tools/scrollsim2.md) |
| [ScrollSim Hard Cases](docs/tools/hardcases.md) | Made-up 3D examples of folds, cracks, crushing and other hard spots. *Still experimental.* |
| [simfarm](docs/tools/simfarm.md) | Makes large sets of made-up scrolls from one settings file. *Still experimental.* |
| [scrollfast](docs/tools/scrollfast.md) | Makes the same made-up scrolls faster, with and without ink. *Still experimental.* |
| [ScrollSim physics: carbonization](docs/tools/carbon.md) | Adds blisters, gas pockets and shrinkage cracks to made-up scrolls. *Still experimental.* |
| [ScrollSim physics: scanner](docs/tools/scrollproj.md) | Adds simulated X-ray scanner noise and blur to made-up scrolls. *Still experimental.* |
| [simgan](docs/tools/simgan.md) | Repaints made-up scan tiles to look more like real scans; not yet convincing. *Still experimental.* |
| [simpaint](docs/tools/simpaint.md) | Paints a learned scan texture over made-up papyrus layers. *Still experimental.* *Non-commercial license.* |
| [simcritic](docs/tools/simcritic.md) | Tests whether fresh judges can tell made-up scans from real ones. *Still experimental.* |
| [simscore](docs/tools/simscore.md) | Rates how real made-up scans look, under one fixed standard. *Still experimental.* |
| [ink3dsynth](docs/tools/ink3dsynth.md) | Makes made-up 3D training cubes where every bit of ink is known. *Still experimental.* |
| [ink3daug](docs/tools/ink3daug.md) | Adds random scanner effects to made-up 3D training examples. *Still experimental.* |
| [ScrollSim 3D ink crop loader](docs/tools/simink3dload.md) | Feeds made-up 3D ink examples to a model in training. *Still experimental.* |
| [Label suggestions](docs/tools/labelsuggest.md) | Suggests where to label ink next: where ink models disagree most. *Still experimental.* |
| [Training-run comparison](docs/tools/altrain.md) | Tests whether suggested labels train better than random ones; here they did not. *Still experimental.* |
| [Segmentation model comparison](docs/tools/segzoo.md) | Lists model families for finding papyrus layers, with scripts to train and score. *Still experimental.* |

</details>

<details>
<summary><b>Command line tools: faster and bigger runs</b> (19)</summary>

| Name | What it is |
| --- | --- |
| [scrollperf](docs/tools/scrollperf.md) | Reads and processes large 3D scans on graphics cards; missed one speed goal. *Still experimental.* |
| [drivers](docs/tools/drivers.md) | Runs long background jobs and tells you when one was lost. |
| [buildstate](docs/tools/buildstate.md) | Lets a long job continue where it stopped. |
| [zio](docs/tools/zio.md) | Shrinks large files without loss and checks them before deleting the original. |
| [macprof](docs/tools/macprof.md) | Finds good speed settings for heavy work on your Mac. *Still experimental.* |
| [mpsparity](docs/tools/mpsparity.md) | Checks that training on Apple graphics gives the same result as the processor. |
| [accelbench](docs/tools/accelbench.md) | Times a faster version of code only after its output matches. |
| [streambench](docs/tools/streambench.md) | Measures what a step downloads, holds in memory and writes. *Still experimental.* |
| [runlength cpu](docs/tools/runlength.md) | Estimates how long a job will take on a cloud machine. |
| [cpudiag](docs/tools/cpudiag.md) | Shows why a job runs slower than expected on a rented machine. |
| [compilecache](docs/tools/compilecache.md) | Saves slow start-up work so a new machine can skip it. *Still experimental.* |
| [mountsafe](docs/tools/mountsafe.md) | Makes a cloud job wait until its storage is ready. |
| [hubcall](docs/tools/hubcall.md) | Retries Hugging Face requests politely when the site is busy. |
| [hfbundle](docs/tools/hfbundle.md) | Packs many small online files into one for a faster download. *Still experimental.* |
| [backoff](docs/tools/backoff.md) | Works out how long a waiting program should sleep before checking again. |
| [Local run time and cost log](docs/tools/run-local.md) | Runs a command and logs its time and estimated electricity cost. |
| [Run time and energy summary](docs/tools/compute.md) | Adds up computer time and estimated energy from past runs. |
| [Hugging Face Jobs ledger importer](docs/tools/hf-rows.md) | Adds finished Hugging Face jobs and their cost to a log. |
| [Modal ledger row importer](docs/tools/modal-row.md) | Adds a finished Modal cloud job to a cost log. |

</details>

<details>
<summary><b>Command line tools: records and upkeep</b> (13)</summary>

| Name | What it is |
| --- | --- |
| [Experiment records](docs/tools/run-ledger.md) | Keeps one record per experiment, with its rules fixed before any result. |
| [freeze](docs/tools/freeze.md) | Locks the exact files of a test so nothing changes unnoticed. |
| [Run provenance records](docs/tools/provenance.md) | Records how a result was made, so others can check it. |
| [patchdrift](docs/tools/patchdrift.md) | Says whether your patches still fit the newest official code. |
| [villaports](docs/tools/villaports.md) | Finds parts of your scripts that newer official code breaks, with replacements. |
| [villacompat](docs/tools/villacompat.md) | Keeps two pieces of code the official repository removed, for older scripts. |
| [villawatch](docs/tools/villawatch.md) | Lists which open official pull requests conflict with your branches. |
| [villa pull request helpers](docs/tools/villapr.md) | Shows how long your official pull requests stay open and checks their text. |
| [mergedriver](docs/tools/mergedriver.md) | Stops false git conflicts when two branches add rows to one table. |
| [kithome](docs/tools/kithome.md) | Sets the folder where the kit keeps its files. |
| [Release list generator](docs/tools/releases.md) | Keeps this repository's lists of released tools up to date. |
| [Recurring repository checks](docs/tools/routines.md) | Runs this repository's regular checks and notes the results. |
| [Stale reference check](docs/tools/stale.md) | Finds outdated notes and references in this repository. |

</details>

<details>
<summary><b>For AI agents</b> (6)</summary>

| Name | What it is |
| --- | --- |
| [Headless VC3D](docs/tools/vc3d-agent.md) | Lets an AI agent run the official tracing program, VC3D, with no screen. |
| [vc3d-bridge](docs/tools/vc3d-bridge.md) | Starts VC3D with no screen and controls it from Python; untested with real VC3D. *Still experimental.* |
| [kit vc3d](docs/tools/vc3d.md) | Finds the VC3D tools, runs them with no screen and tests a build. |
| [Tool connection instructions](docs/tools/spaceconnect.md) | Writes the panels that show how to use our apps from other tools. |
| [Research integrity skill](.claude/skills/vesuvius-integrity/SKILL.md) | Teaches an agent to check a scroll claim before it goes out. |
| [Rules for agents](AGENTS.md) | What an AI agent must read first to work in this repository. |

</details>

<details>
<summary><b>Merged into the official tools</b> (9)</summary>

| Name | What it is |
| --- | --- |
| [Grow a surface past its edge](https://github.com/ScrollPrize/villa/pull/2274) | Extend a traced surface by hand in VC3D. Made with Sean Johnson. |
| [Faster edge growing](https://github.com/ScrollPrize/villa/pull/2622) | Growing a surface's edges took about a third of the time in our test. |
| [Command palette](https://github.com/ScrollPrize/villa/pull/2688) | Press Ctrl+K in VC3D to find any menu action; settings are searchable too. |
| [Measurement overlays](https://github.com/ScrollPrize/villa/pull/2690) | A histogram, line profile, coordinate grid and magnifier for VC3D's slice views. |
| [Time limit for traces](https://github.com/ScrollPrize/villa/pull/2689) | Can stop an automatic trace after a set time and save the surface. |
| [Hold the start point in place](https://github.com/ScrollPrize/villa/pull/2063) | Can keep a trace from sliding onto the next turn at the start. |
| [Unrolling on a Mac](https://github.com/ScrollPrize/villa/pull/2598) | Unrolling results from Apple graphics now match the processor's much more closely. |
| [Fiber end tags read again](https://github.com/ScrollPrize/villa/pull/2386) | Fiber training reads the ends that people marked at sheet joins. |
| [Tutorial fixes](https://github.com/ScrollPrize/villa/pull/2388) | Repairs a download loop, a missing option and broken links for newcomers. |

</details>

<!-- everything-released:end -->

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
