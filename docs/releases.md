# Released tools

Every tool this project has released. New here? Start with the short [Most used](../README.md#most-used) list in the README.

<!-- releases:start (generated from docs/releases.json by python -m kit releases render; edit that list, not this section) -->
Every released tool, one line each; each name opens its guide. Generated from [`docs/releases.json`](releases.json).

### Apps, packages and datasets

| Tool | What it does |
| --- | --- |
| [AutoPipeline](tools/autopipeline.md) | Runs villa's VC3D tools and ink detection on a released scan, from surface checks to ink maps scored with controls (package, 0.1.12). |
| [Unroll (interactive 3D scroll viewer)](tools/unroll.md) | Virtually unrolls scroll scans in 3D in your browser, with ink layers, CT tools and an Ink Bench for comparing ink models (Space). |
| [scrollperf](tools/scrollperf.md) | Fused GPU kernels for 3D CT inference, a CT reader measured at 12.9 GB/s over 1.5 TB, and an exactly repeatable sharded loader. |
| [TorchScript ink runner (flat ink inference on CPU, CUDA or Apple MPS, resumable)](tools/torchscript-infer.md) | Flat ink inference with a TorchScript ink model on CPU, CUDA or Apple MPS; --resume continues a stopped run with the same bytes. |
| [Lasagnetta Lite (the lasagna preview on small GPUs, Apple Silicon and CPUs)](tools/lasagnetta.md) | Lasagnetta in small resumable units with bf16 or fp16 on CUDA, Apple MPS or CPU, about half the CPU time in bf16 and a quarter with one student, same weights. |
| [inkrender (Reader V3 ink maps much faster on one GPU, identical to villa's)](tools/inkrender.md) | Moves villa's per-tile ink normalization to the GPU and blends whole Reader V3 maps on the GPU in one process, with a parity check against villa's command. |
| [fibrs backend (faster AFV fiber tracing, checked to match Qual's)](tools/fibrs-backend.md) | Switches AFV fiber tracing between Qual's AVF_SPLINE_GENERATOR and praveenperera's fibrs with the same flags, and checks two .afv files for identical fibers. |
| [Ink preview server (an ink model's map of the view on screen)](tools/inkpreview.md) | A local server that maps only the window a viewer shows with an ink model, on villa's flat inference grid, with a reversed-layer control view. |
| [Ringleader (winding labels for every sheet in a z-slice, in one solve)](tools/ringleader.md) | Labels every m7 sheet pixel of a z-slice with its winding in one solve; hands its surest labels to villa's spiral fit as relative windings (corrected in 1.2.0). |
| [Fiber stop score (two opt-in settings for villa's beam fiber tracer)](tools/fiber-stop-score.md) | Ends a beam fiber trace before it slides onto the next fiber; with the sheet-plane penalty it was tested with. villa draft PRs #2377 and #2265. |
| [Umbilici (center lines of 35 Herculaneum scans)](tools/umbilici.md) | Every public center line (umbilicus) we know of for 35 scans, 91 lines from seven sources, in 3D over the CT, with line ends outside the scroll hidden (Space). |
| [Parting (same layer or next layer where two papyrus layers touch)](tools/parting.md) | Scores whether a point where two papyrus layers touch lies on the same layer or the next, against base dinovol's cosine; code and model file. |
| [Vesuvius Radar (new papers, code and data for the scrolls)](tools/vesuvius-radar.md) | New papers, code, models, data and videos that could help read the scrolls, scored around the clock, with a weekly digest, an API and MCP (Space). |
| [Crackle Check (is there ink crackle in this patch?)](tools/crackle-check.md) | Asks one ink model whether a small patch of a segment shows ink crackle, with the reversed layer order as its control (Space, API and MCP). |
| [Snapped Labels (published surface labels moved onto the papyrus)](tools/snapped-labels.md) | Every published surface label of PHerc0139, PHerc0814, PHerc0841 and PHerc0172, moved onto the papyrus recto face, as tifxyz meshes with a viewer on live CT. |
| [AFV Fibers (papyrus fiber curves for six whole scans)](tools/afv-fibers.md) | Papyrus fiber curves from Qual's AFV V2 for six whole scans, as .afv files VC3D opens, with a Space to explore any box and a fiber-set catalog. |
| [Ink Atlas (seven ink models on the First Letters surfaces)](tools/ink-atlas.md) | Seven public ink models on the same First Letters surfaces, one 9.6 um canvas: a dataset, a Space with a loupe and compare, and an MCP server. |
| [Lasagnetta (fast preview of villa's lasagna field)](tools/lasagnetta.md) | A fast preview of villa's lasagna field, about 5 times faster than villa predict3d (6.6 times with larger tiles), with a built-in self-check against villa. |
| [Fiber Checker (are papyrus fibers visible on a traced surface?)](tools/fibercheck.md) | A free per-patch fiber map of any traced segment or your own tifxyz, with a self-check on every run, as a Space and a command line tool. |
| [Lasagna Fields](tools/lasagna-fields.md) | Find 56 published fields across 35 scrolls, copy normals URLs, download data and preview the selected acquisition. |
| [Segment Lens (published segment geometry viewer)](tools/segment-lens.md) | Shows published segment meshes with geometry warnings and the Segment Atlas table, with an API and MCP server for agents (Space). |
| [dinovol embeddings of PHerc0841](tools/dinovol-embeddings.md) | Precomputed dinovol embeddings of the whole PHerc0841 scan, to search, cluster or segment by feature similarity without a GPU. |
| [Headless VC3D for agents](tools/vc3d-agent.md) | An MCP server and shell command that let an AI agent run villa's VC3D tools with no display, checks built in (package, 1.1.1). |
| [Ink Lens (control-checked ink on your own VC3D region)](tools/ink-lens.md) | Checks one region of your own VC3D segment for ink in seconds, keeping only ink above its own reversed-depth control (Space). |
| [Scrolls Starter: a beginner path into the tools](tools/starter.md) | A beginner path in your browser: a synthetic practice exercise with a control, a setup checker and a Scroll Text Reader command builder. |
| [Inkfilter: fixed surface-volume filters](tools/inkfilter.md) | Makes model-free maps from a surface-volume window, each with a reversed-depth control; not a trained reader (package). |
| [Scroll Lens (3D DINO, ink and surface models on scan cubes)](tools/scroll-lens.md) | Shows what the organizers' 3D models (dinovol, 3D ink, recto surface) see inside a cube of a public scan (Space). |

### Scrolls kit

Command-line tools, benchmarks and script folders that run from a clone of this repository. [Guide](tools/cli.md). Open an area to see its tools.

<details>
<summary><b>Pipeline and agents</b> (9)</summary>

| Tool | What it does |
| --- | --- |
| [drivers: background jobs that cannot die unnoticed](tools/drivers.md) | Runs background jobs that report themselves lost after a kill or reboot, and revives only the restartable ones. |
| [kit vc3d: VC3D's tools with no display](tools/vc3d.md) | Finds VC3D's tools, runs them with no display, and self-tests a build on volumes with a known answer. |
| [patchdrift: do your villa patches still apply](tools/patchdrift.md) | Tries your villa patches on villa's latest main and says which hunk of which patch fails. |
| [Scan catalog and batch plans](tools/batch.md) | Lists released scan volumes, makes resumable batch plans and watches for new or changed inputs. |
| [Scroll to ink in one command (experimental)](tools/scroll2ink.md) | Experimental: one command from a public scan and a seed point to an ink map with its reverse-depth control, stopping at a failed check. |
| [Swap any stage by name](tools/stagereg.md) | Lists every option for each stage of reading a scroll, with its maker, license and maturity, so a workflow can swap any stage by name. |
| [vc3d-bridge: the VC3D app from Python](tools/vc3d-bridge.md) | Starts the VC3D app with no display and calls its agent bridge from Python; tested on a stand-in app. |
| [villacompat: Python that villa removed](tools/villacompat.md) | Keeps villa's normalize_robust and basic tifxyz code for scripts that must run on a villa after pull request 2440. |
| [villawatch: villa pull requests against your branches](tools/villawatch.md) | Test-merges villa's open pull requests into your branches, without touching them, and lists the conflicts. |

</details>

<details>
<summary><b>Viewers and apps</b> (7)</summary>

| Tool | What it does |
| --- | --- |
| [Offline ink map comparison viewer](tools/view.md) | Builds one offline HTML page to compare ink maps, their differences, labels and the mask. |
| [Terminal look and mouse viewer](tools/termstyle.md) | Gives every kit command and script one styled terminal look, plain for pipes and --json, with a full-screen mouse viewer. |
| [Tool connection instructions](tools/spaceconnect.md) | Writes and checks connection instructions and code examples for the public tools' hosted pages. |
| [vc3dtheme: theme packs for stock VC3D](tools/vc3dtheme.md) | Gives stock VC3D a modern dark, light or high-contrast look from outside, with one launch flag. |
| [volpreview: quick looks at a volume](tools/volpreview.md) | Slices, sweeps, projections and orbits of an OME-Zarr volume to a PNG or GIF, without a viewer. |
| [Volume on a sheet in Neuroglancer](tools/sheetview.md) | Samples a CT or prediction volume on a tifxyz surface and writes a mesh and Neuroglancer view. |
| [Volume overlay links](tools/volumeview.md) | Creates Neuroglancer overlay links from supplied volume metadata. |

</details>

<details>
<summary><b>Surfaces and tracing</b> (42)</summary>

| Tool | What it does |
| --- | --- |
| [Autocrop: good regions of a spiral fit](tools/autocrop.md) | Keeps the regions of a villa spiral fit most likely on the right winding and writes them as relative windings, with controls. |
| [Bounded surface correction (experimental)](tools/surfacefix.md) | Suggests bounded surface shifts using agreement between maps from two traces and keeps only shifts that pass its controls. |
| [certify: the clean part of a trace](tools/certify.md) | Marks the cells of a trace that fail a check for holes, folds or crossings with surfaces you give, and finds the largest square without any. |
| [curvledger: the stretch no flattening of a mesh can avoid](tools/curvledger.md) | Measures how much a traced mesh must stretch in any flattening that does not fold, vertex by vertex (library). |
| [defectbench: synthetic meshes with planted defects and known answers](tools/defectbench.md) | Scores mesh repairs and sheet-switch alarms on meshes whose defects are known. |
| [fiberqa: checks for VC3D fibers](tools/fiberqa.md) | Finds hairpins, retraces, jumps and duplicates in VC3D fibers before they reach training. |
| [flatcheck: distortion of a flattened surface](tools/flatcheck.md) | Shows where a flattening stretches, squeezes or slants the sheet, as numbers and as a map on the render. |
| [freshmap: where a scroll's papyrus is still untraced](tools/freshmap.md) | Maps a scroll's untraced m7 papyrus by band, angle and radius, ranks targets and checks new meshes against it. |
| [jumpcount: sheets that slid onto their neighbor](tools/jumpcount.md) | Counts where a traced sheet slid onto its neighbor, against a reference you trust. |
| [Label snap on a finer registered scan](tools/finesnap.md) | Snaps a label traced on a coarse scan onto the recto face seen in a finer, per-site registered scan of the same scroll. |
| [Label snap onto the recto face](tools/labelsnap.md) | Moves a tifxyz surface label along its normals onto the recto face of its papyrus band, with an abstain mask and VC3D review points. |
| [loopcert: what the loops can vouch for](tools/loopcert.md) | Checks every loop of stitched patches and says how many wrong stitches it would take to fool them. |
| [Mesh and cross-scan audit](tools/meshaudit.md) | Checks cross-scan transforms, mesh canvases and rendering depth against public catalog geometry. |
| [mesh2tifxyz: a triangle mesh with no UV map to a tifxyz grid](tools/mesh2tifxyz.md) | Turns a triangle mesh with no UV map into a tifxyz grid for VC3D and villa's renderers. |
| [meshqa: checks for traced surfaces and surface predictions](tools/meshqa.md) | Checks a traced surface for VC3D load faults and sheet switches, and a surface prediction for junk cubes. |
| [Planted defect generator](tools/planted.md) | Plants sheet switches, holes and other defects into synthetic tifxyz surfaces with a known answer, to test checkers against. |
| [predaudit: a surface prediction without labels](tools/predaudit.md) | Checks a surface prediction against its own scan when there are no labels. |
| [Published segment coverage](tools/coverage.md) | Shows the heights and winding angles covered by published meshes and the gaps between them. |
| [Relative winding consistency check](tools/windconsistency.md) | Passes relative winding counts only when every one is an integer and all of them can hold at once. |
| [Relative windings in a box](tools/windlabel-box.md) | Grows chains of sheet crossings around a point and writes villa's relative_windings.json for a spiral fit, with a VC3D plugin. |
| [Scroll center (umbilicus) finder and coverage polish](tools/umbilicus.md) | Finds a scroll's winding center line (umbilicus) in its CT scan with two small U-Nets and writes umbilicus.json for VC3D. |
| [ScrollSim 4.0: crushed and folded scrolls, turn and kollesis truth](tools/scrollsim2.md) | Renders a synthetic scroll of 100 plus windings, round, crushed flat or folded back, with a scan model, optional ink and exact winding truth. |
| [ScrollSim Hard Cases: exact 3D layouts of the hard parts of papyrus CT](tools/hardcases.md) | Exact 3D layouts of folds, contact, crushing, cracks, edges and spiral centers, with a zone map and a CT render you can fit to a real scan. |
| [seamjoin: two winding meshes joined across the spiral seam](tools/seamjoin.md) | Joins the meshes of two consecutive windings across the spiral seam into one tifxyz. |
| [Segment Atlas](tools/atlas.md) | Measures published segment meshes with the same geometry checks and builds a searchable table. |
| [Segment stack check](tools/stackcheck.md) | Checks a stack of consecutive tifxyz segments against the umbilicus from geometry alone: winding order, spacing, gaps and overlaps. |
| [Segments without VC3D](tools/tifxyz.md) | Reads a tifxyz segment, local or from the open-data bucket, and reports its true area, grid, holes and folds, with numpy and tifffile only. |
| [sheethug: fused-sheet blocks and a split score for pressed sheets](tools/sheethug.md) | Synthetic fused-contact sheet stacks and split recall, a score that sees when a model merges two touching sheets. |
| [sheetplate: a surface where it leans most](tools/sheetplate.md) | Draws one picture of a traced surface with two cuts where it leans most, to see whether it changes sheet there. |
| [Surface overlap and map comparison](tools/overlap.md) | Checks whether traced surfaces cover the same sheet and compares their labels or ink maps with controls. |
| [tifxyzrescale: a tifxyz mesh's scale from its measured grid step](tools/tifxyzrescale.md) | Sets a tifxyz mesh's declared scale to its measured grid step, so renders are not stretched. |
| [Touching-sheets benchmark](tools/hopbench.md) | Plants sheet hops at real contacts between PHerc0139's hand-traced windings and measures how often a one-sheet check misses them. |
| [traceqa: a growing trace, step by step](tools/traceqa.md) | Checks every step of a growing surface trace and names the last good one to go back to. |
| [tracerspeed: villa's autoreg_mesh inference without repeated work](tools/tracerspeed.md) | Decodes villa's autoreg_mesh model faster with the same ids, and checks that on your villa checkout. |
| [trackcmp: compare, cut and join surface-track sets](tools/trackcmp.md) | Compares, cuts and joins the surface-track files villa's spiral fit reads, without trusting their pickles. |
| [UV overlap gate](tools/uvgate.md) | Checks a flattened sheet's UV triangles for any overlap, with exact arithmetic, plus coverage. |
| [vc3d-seat: does a surface sit on a papyrus sheet](tools/vc3d-seat.md) | Scores whether a rendered surface sits on a papyrus sheet, and which candidate frame fits. |
| [windchains: check a villa relative-winding file](tools/windchains.md) | Checks that the winding numbers in a villa relative-winding file can all hold at once. |
| [Winding direction from the surface prediction](tools/slicechains.md) | Calls a scroll's winding direction (CW or ACW, the spiral fit's spiral_outward_sense) from its m7 surface prediction, with no labels. |
| [Winding direction in one command](tools/winddir.md) | Finds a scroll's winding direction for the spiral fit from its public surface prediction and center line, with a table of 27 volumes. |
| [windrules: winding rules without labels](tools/windrules.md) | Checks a trace or a winding count against rules every rolled sheet obeys, without labels; experimental. |
| [windstack: order and spacing of numbered windings](tools/windstack.md) | Checks whether numbered windings lie about one sheet apart, and names the pairs that do not. |

</details>

<details>
<summary><b>Ink maps and models</b> (11)</summary>

| Tool | What it does |
| --- | --- |
| [canvasorient: turn a render upright before ink detection](tools/canvasorient.md) | Turns the render of a surface you traced yourself upright before ink detection, and takes the ink map back. |
| [Checkpoint averaging](tools/soup.md) | Averages compatible model checkpoints from one training run and refuses a mixture of different seeds. |
| [fasttiles: surface tiles, each chunk read once](tools/fasttiles.md) | Reads overlapping surface tiles for an ink model while fetching each stored chunk once. |
| [gpurender: CT layers along a traced surface, on the CPU or a GPU](tools/gpurender.md) | Renders CT layers along a traced surface with the plain loop's bytes in less time, or with torch. |
| [hecateprep: input for the Hecate ink model](tools/hecateprep.md) | Resamples a render to the 9.6 um stack the Hecate ink model reads, and puts its map back on the render's grid. |
| [Ink map ensemble](tools/ensemble.md) | Combines ink maps of the same surface by weighted score or pixel rank, keeping only pixels predicted by every input. |
| [Mac ink inference and verification scripts](tools/mac-w045.md) | Runs public ink-model checks on a Mac with reverse-depth controls. |
| [mapscale: the scale of an ink map](tools/mapscale.md) | Names the scale of an ink map, or refuses it, before a fixed cut goes wrong. |
| [ScrollSim 3.1 crop loader and dataset card](tools/simink3dload.md) | Training patches from the ScrollSim 3.1 synthetic 3D ink crops (numpy or PyTorch), test split refused, and a checked dataset card. |
| [ScrollSim 3.1: a 3D ink benchmark](tools/simink3d.md) | Synthetic scroll crops at 256^3 and 9 um with exact voxel ink and sheet truth, a scorer with controls that can fail, and published baseline scores. |
| [v8in ink model runner](tools/v8in-run.md) | Runs the released v8in ink model on layer images, including an optional reduced-precision Mac GPU mode. |

</details>

<details>
<summary><b>Scoring and controls</b> (22)</summary>

| Tool | What it does |
| --- | --- |
| [3D ink crop scorer](tools/ink3dcrop.md) | Scores a 3D ink prediction on a crop of at most 2.5 mm against published labels, with sheet, shuffled-depth and bleed controls. |
| [3D ink hard-negative check](tools/ink3dhardneg.md) | Turns a public set of judged non-ink look-alikes into 2.5 mm crops and reports a 3D model's false alarms beside its hits on published text. |
| [Acquisition recipe fidelity against a finer reference scan](tools/sqrecipe.md) | Compares two CT acquisitions of one scroll region by region against a finer reference scan; one frozen PASS on PHerc0332, CT against CT. |
| [Controlled benchmark gate](tools/gate.md) | Checks recorded benchmark scores against the declared pass rules and required controls. |
| [Controlled ink AUC scoring](tools/auc.md) | Scores an ink map against labeled ink and background with a reverse-depth control; kit.aucreport adds curves, AP, tiles and a shifted-label null. |
| [cubescore: surface predictions on labeled cubes](tools/cubescore.md) | Scores surface predictions on labeled cubes: overlap, joined sheets and broken sheets. |
| [finite: refuse speeds, scores and maps taken from NaN or Inf output](tools/finite.md) | Refuses any speed, score or map taken from model output that holds NaN or Inf, and flags fp16 sums that would overflow. |
| [framecheck: is a render in the frame of its mesh and its CT](tools/framecheck.md) | Catches renders made in the wrong frame: wrong scan, voxel size, shift or swapped render. |
| [Ink map agreement check](tools/verify.md) | Checks whether two ink maps of the same input agree while requiring a deliberately different control to fail. |
| [Ink map self-check (neighbor-sheet test)](tools/sheetcheck.md) | Checks without labels whether an ink map reads the traced sheet, comparing it with the same model one and two sheets away. |
| [Ink offset diagnostic (AUC against surface offsets along the normal)](tools/offsetdiag.md) | Measures how much an ink model's AUC changes when a segment's surface moves along its normal, and tests a lasagna sheet-center snap against same-size controls. |
| [joinbench: made-up rolls to test the numbering of patches](tools/joinbench.md) | Scores ways of giving joined surface patches their sheet numbers, on made-up rolls where the numbers are known. |
| [Letter-scale ink score](tools/hpscore.md) | Compares an ink map with published labels after removing broad brightness changes, with displaced-label and reverse-depth controls. |
| [readerseen: every public surface Reader V3 trained on, and a site check](tools/readerseen.md) | Says whether a site is in Reader V3's published training data, by public segment id. |
| [Research integrity checks for Vesuvius claims](tools/integrity.md) | Checks a claim before it goes out: controls on the same pixels, held-out status, number sources, preregistration and wording. |
| [samplebound: how many independent samples an AUC comparison needs](tools/samplebound.md) | Prints how many independent samples an AUC comparison needs: a count below which no test works, and one that is enough. |
| [Seam-aware winding switches](tools/seamswitch.md) | Counts how often a spiral fit puts touching vertices of one traced sheet on different windings, allowing for the fit's seam. |
| [simcritic: a held-apart judge of how real simulated CT looks](tools/simcritic.md) | Fresh critics try to tell real CT from simulated tiles, with a real-against-real control and views that show what gives the simulation away. |
| [simscore: score simulated CT under the Sim Realism Standard (SRS-1)](tools/simscore.md) | A fixed, checkable way to rate how real a set of simulated scroll CT tiles looks against a public reference, with a calibrated pass bar. |
| [StrokeNet text-likeness score](tools/strokenet.md) | Scores how much a window of an ink map looks like lines of text, with rotation and IAAFT controls, using only NumPy. |
| [Synthetic map controls](tools/phantom.md) | Creates known-answer synthetic inputs for checking ink-map scoring and controls. |
| [Text-row pattern score](tools/rowscore.md) | Measures repeating bands in forward and reverse ink maps as a triage aid, without interpreting text. |

</details>

<details>
<summary><b>Letters and titles</b> (6)</summary>

| Tool | What it does |
| --- | --- |
| [Greek character language model](tools/greeklm.md) | Builds and scores a character language model from public Greek text for the letter reader. |
| [Greek gap restoration benchmark](tools/greekfill.md) | Hides letters in public Greek text and scores hosted text models against a Kneser-Ney letter model under a frozen rule. |
| [Greek letter classifier and line reader for agents](tools/letterclass.md) | Names Greek capital letters in given boxes on papyrus photographs and reads lines of boxes, as a JSON command and an MCP server. |
| [greekpages: synthetic Greek book-hand pages with exact letter labels](tools/greekpages.md) | Synthetic Greek book-hand pages as ink-probability maps with exact letter labels and pluggable styles, for training letter readers. |
| [Scroll Text Reader](tools/letterread.md) | Proposes Greek capital letters with boxes and confidences on ink maps, drawn labels and photographs, on a CPU, with null and orientation controls. |
| [selflabel: a Greek letter model teaches the letter classifier](tools/selflabel.md) | Tests whether a Greek letter model's corrections teach the letter classifier a scroll's hand. |

</details>

<details>
<summary><b>Data and downloads</b> (13)</summary>

| Tool | What it does |
| --- | --- |
| [AFV fiber streaming](tools/fibers.md) | Streams the AFV fibers in one box of a scan without the whole download: the same fibers and .afv bytes as filtering the full file. |
| [False-404 test relay](tools/false404-relay.md) | Replays selected false missing-file responses through a local relay so cache handling can be tested. |
| [Fast public label downloads](tools/hfpull.md) | Downloads a folder of the organizers' public Hugging Face datasets bucket fast, fetching each distinct file once. |
| [Find, center line, cite and villa helpers](tools/find.md) | Lists everything public for one scroll, fetches its best center line, prints credit lines, and checks villa PR timing and text. |
| [Layer extraction and shuffle control](tools/layers.md) | Exports surface-volume layers as images and creates a shuffled-depth control. |
| [Public bucket downloader](tools/fetch.md) | Copies files under a public data bucket prefix to a local folder and skips complete files when resuming. |
| [Published ink labels and model exposure](tools/labels.md) | Lists published ink label sets and the recorded training exposure of public ink models. |
| [VC3D false-404 relay and cache repair](tools/vc3dfix.md) | Runs VC3D through a relay that retries false missing-file responses and checks its empty-chunk cache. |
| [vc3d-catalog: links to the open data](tools/vc3d-catalog.md) | Turns the open-data catalog into links to scans, segments and meshes, and downloads public ink models with checked hashes. |
| [vcobjread: read VC3D project files without VC3D](tools/vcobjread.md) | Lists what a VC3D project file (.vcobj) holds and writes its fibers as fiber JSON, without VC3D. |
| [volcodec-compat: a volcomp encoder with a quality target per chunk](tools/volcodec-compat.md) | Writes volcomp chunks to a target per chunk, such as a largest error; it missed its goal of 20 % smaller files. |
| [volcodec: VolCodec lossless CT chunk codec](tools/volcodec.md) | Compresses CT chunks losslessly to a fraction of zlib's size, with a format check anyone can rerun. |
| [voltransform: move points between scan volumes with the revision 2 transforms](tools/voltransform.md) | Moves points between scan volumes with the organizers' revision 2 transforms and skips superseded data. |

</details>

<details>
<summary><b>Training</b> (10)</summary>

| Tool | What it does |
| --- | --- |
| [ink3daug: CT domain randomization for synthetic 3D crops (ScrollSim 4)](tools/ink3daug.md) | Gives each synthetic 3D crop a random draw of scanner effects at fixed voxels, so labels and the no-ink twin pairing hold. |
| [ink3dsynth: synthetic 3D ink training crops (ScrollSim 4)](tools/ink3dsynth.md) | Cuts prize-sized synthetic CT crops with exact per-voxel ink, sheet, recto-side and no-ink-twin targets from ScrollSim scrolls and Hard Cases layouts. |
| [Label suggestions from reader disagreement](tools/labelsuggest.md) | Ranks tiles by where readers' ink maps disagree, so a person labels there first; beat random tiles on two scrolls, not shown to beat simple picks. |
| [ScrollSim physics: carbonization](tools/carbon.md) | Adds carbonization to ScrollSim's plies: density drift through the roll, gas voids, blisters between plies and shrinkage cracks across the fibers. |
| [ScrollSim physics: projection-domain CT](tools/scrollproj.md) | Renders ScrollSim slices through a synchrotron's chain: propagation, photon noise, detector blur, rings, the scan's own phase retrieval and back-projection. |
| [Segmentation model comparison tools (experimental)](tools/segzoo.md) | Lists segmentation model families and provides training and controlled scoring scripts. |
| [simfarm: ScrollSim datasets at scale (ScrollSim 4)](tools/simfarm.md) | Plans thousands of seeded ScrollSim scenes from one JSON spec and renders a sharded dataset with exact truth, a card and a loader. |
| [simgan: a learned real CT look for simulated sheet tiles](tools/simgan.md) | Trains a small generator that repaints Hard Cases tiles with the texture of real CT while keeping every sheet in place, so the exact labels still hold. |
| [simpaint: learned CT texture over Hard Cases layouts](tools/simpaint.md) | Paints Hard Cases sheet layouts with the Synthetic-Slices v0.2 learned texture, as 2D tiles or z-coherent stacks, with every sheet label exact. |
| [Training-run comparison for label suggestions](tools/altrain.md) | Tests whether fine-tuning on suggested tiles beats random tiles; on three fragments it did not. |

</details>

<details>
<summary><b>Planning and prizes</b> (6)</summary>

| Tool | What it does |
| --- | --- |
| [3D ink scoring-region checker](tools/ink3dreserve.md) | Says whether a training crop touches the regions the 3D Ink Detection Prize keeps for scoring, placing it by open-data volume ids, never by a typed scroll name. |
| [guardsplit: what a guarded test region costs](tools/guardsplit.md) | Proposes a test region with a safety margin and estimates the least training data any such split must lose. |
| [Local setup checker](tools/doctor.md) | Checks the machine and installed tools before a pipeline run. |
| [Pipeline planning and cost estimates](tools/plan.md) | Prints the official pipeline commands for a scroll without running them. |
| [Public prize snapshot](tools/prizes.md) | Lists public prize requirements from a dated local snapshot. |
| [Submission folder check](tools/submitcheck.md) | Checks a submission folder against published file requirements and lists the remaining checks for a person. |

</details>

<details>
<summary><b>Compute and cost</b> (18)</summary>

| Tool | What it does |
| --- | --- |
| [accelbench: time a faster version only after its output matches](tools/accelbench.md) | Times a faster version of some code only after its output matches the original, with a control. |
| [backoff: adaptive polling gaps](tools/backoff.md) | Computes the time until a waiting program's next look, from changes, the time left and errors. |
| [buildstate: resumable state for long builds](tools/buildstate.md) | Records each finished unit of a long build with hashes, so a killed build continues where it stopped. |
| [compilecache: carry torch.compile caches between machines](tools/compilecache.md) | Restores and saves torch.compile's caches around a command, so fresh machines skip the compile. |
| [cpudiag: time a CPU flavor against a container, core by core](tools/cpudiag.md) | Benchmarks a cloud CPU machine against a known one to show why a CPU job runs slower than expected. |
| [hfbundle: one tar per bucket folder of small files](tools/hfbundle.md) | Packs a Hugging Face bucket folder of many small files into one checked tar for fast download. |
| [hubcall: Hugging Face Hub calls that back off together on a 429](tools/hubcall.md) | Retries Hugging Face Hub calls on 429 and 5xx with one cool-down shared by every process on the machine, and logs who made them. |
| [Hugging Face Jobs ledger importer](tools/hf-rows.md) | Adds finished Hugging Face Jobs to a cost ledger with the cost from Hugging Face's own bill, once per Job, and restricts public ledgers to generic work. |
| [Local run time and cost log](tools/run-local.md) | Runs a local command and records its elapsed time and estimated electricity cost, or adds records of past runs. |
| [macprof: thread settings for your Mac](tools/macprof.md) | Times numpy and torch on your Mac and prints thread settings, and fixed GPU memory limits, for heavy, light or background jobs. |
| [Modal ledger row importer](tools/modal-row.md) | Adds a recorded job to a cost ledger once and restricts public ledgers to rows marked generic. |
| [mountsafe: wait out storage mounts that refuse reads](tools/mountsafe.md) | Makes a cloud job wait until its storage mounts can be read, and copies inputs to local disk with retries. |
| [mpsparity: same training result on Apple MPS as on the CPU](tools/mpsparity.md) | Checks that a small torch training gives the same result on Apple's GPU as on the CPU, with controls. |
| [Run time and energy summary](tools/compute.md) | Summarizes machine time from run provenance records, with an optional energy estimate. |
| [runlength cpu: wall time and timeout of a CPU job on a measured flavor](tools/runlength.md) | Estimates how long a CPU job takes on a cloud CPU machine from one task timed in a small container. |
| [ScrollSim 3.2: faster renders and a one-pass no-ink twin](tools/scrollfast.md) | Renders the same ScrollSim bytes faster and makes an inked crop's no-ink twin from the same geometry pass. |
| [streambench: measure a streaming step](tools/streambench.md) | Measures what a streaming step reads, holds and writes, and checks that it repeats byte for byte. |
| [zio: lossless packing for large outputs](tools/zio.md) | Packs large files as zstd, checked bit for bit before the original goes, and reads either form by the plain name. |

</details>

<details>
<summary><b>Records and provenance</b> (5)</summary>

| Tool | What it does |
| --- | --- |
| [Experiment ledger](tools/run-ledger.md) | Keeps a run record with a fixed readout rule, status, costs, file fingerprints and checks. |
| [freeze: freeze a run by hash, guard what it loads, keep review pins honest](tools/freeze.md) | Freezes a run by the hashes of the files it executes, guards what it loads, and keeps review verdicts tied to the reviewed code. |
| [modelcard: what a model's page is missing](tools/modelcard.md) | Says what the Hugging Face card of an ink or surface model is missing or contradicts. |
| [planeorder: the layer order of an ink map](tools/planeorder.md) | Records which layer order an ink map was made in and how it was chosen, and checks that record. |
| [Run provenance records](tools/provenance.md) | Records run settings and file fingerprints, then checks the record and its files for changes. |

</details>

<details>
<summary><b>Releases and repository</b> (6)</summary>

| Tool | What it does |
| --- | --- |
| [kithome: the folder kit writes to](tools/kithome.md) | Names the folder where kit vc3d unpacks VC3D; set KIT_HOME to move it. |
| [mergedriver: git merge drivers for tables, registries and indexes](tools/mergedriver.md) | Stops git from reporting conflicts when two branches each add rows to the same table or index. |
| [Recurring repository checks](tools/routines.md) | Lists and runs the registered recurring repository checks and records their status locally. |
| [Release list and README generator](tools/releases.md) | Keeps the public release list, compact tool inventory and generated README section in step. |
| [Stale repository reference check](tools/stale.md) | Checks live documentation and registries for outdated references and pending work. |
| [Villa port check for your scripts](tools/villaports.md) | Says which references to villa's Python packages in your scripts break at a villa commit, and what replaces each. |

</details>
<!-- releases:end -->
