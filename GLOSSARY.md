# Glossary

A plain-language list, A to Z, of the technical terms used in this repository's code and documentation. Each definition follows how the term is used here. Where a fuller treatment exists, the entry points to it. The Vesuvius Challenge book in [`docs/vesuvius-bible/`](docs/vesuvius-bible/bible.md#app-glossary) has a longer glossary of the wider field.

Status labels used across the repository (Sourced fact, Community report, Model output, Interpretation, Untested idea) are defined in [`docs/NOVELTY.md`](docs/NOVELTY.md).

## A

**ABBA order**: Timing two code paths A and B as A, B, then B, A, alternating each sample, so neither always runs first; how [`kit.accelbench`](docs/tools/accelbench.md) times its two arms.

**absorption contrast**: Image contrast that comes from how strongly different materials absorb X-rays.

**acquisition recipe**: The settings a CT scan was taken with: voxel size, beam energy, propagation distance and the like. Two scans of one scroll with different recipes can show its sheets differently; `sqrecipe` compares them region by region ([page](docs/tools/sqrecipe.md)).

**active learning**: Choosing which regions a person labels next so each label helps the model most, usually where the current models are least sure. The organizers list it under label quality in their open problems; `kit labelsuggest` is one such pick for ink labels.

**altrain (training-run comparison)**: A simulated labeling round with oracle labels: one base reader is fine-tuned on the labels of tiles picked by `kit labelsuggest` (SUGGEST), by entropy (UNCERTAIN), at random (RANDOM) or by shuffled suggestion scores (SHUF), and the fine-tuned readers' test AUC on held-out blocks of the same segment is compared (`kit/altrain.py`, [page](docs/tools/altrain.md)).

**affine (cross-scan affine)**: A linear transform plus a shift that maps coordinates in one scan of a scroll to coordinates in another scan of the same scroll. The catalog publishes these, fitted from landmarks; `kit meshaudit transforms` refits them.

**API (application programming interface)**: A defined way for one program to request data or actions from another. A tool API lets scripts use the same operations that a person might select in an app.

**AppImage**: A single-file Linux application package. villa releases VC3D as one; `kit vc3d` can run VC3D through it.

**Apple Silicon**: Apple's own Mac processors (M1 and later). VC3D, rendering and flattening run natively on them; see [`docs/mac.md`](docs/mac.md).

**arm (offset diagnostic)**: One 28-layer stack the ink offset diagnostic maps: P0 the published surface volume's box, R0 our render at the published offsets, Rm8, Rm4, Rp4, Rp8 constant shifts along the normal (m toward layer 0, p toward layer 27), SNAP each pixel moved to villa's lasagna sheet center, ANTI and RAND its same-size controls ([page](docs/tools/offsetdiag.md))

**arm (sqrecipe)**: One acquisition put on the coarse scan's grid in a paired comparison: the native arm N is the coarse scan itself, a finer arm (B) is read at a coarser level and resampled through the catalog transform. Controls add N' (N sent through B's resampling chain) and Bdeg (B blurred and noised to N's noise level).

**At a glance table**: The two-column table at the top of every tool page in `docs/tools/` (Id, Status, Kind, Area, Run, Code, Tests, Needs, Runs on, Network, Writes, Go-ahead, Released, Checked). An agent reads it first. See [`docs/TOOL-DOCS.md`](docs/TOOL-DOCS.md).

**ATLAS-15k**: Qual's community dataset of 14,678 recto surface patches on 28 open-data scrolls (Hugging Face Qualzz20/ATLAS-15k, 27 Nov 2026, CC BY-NC 4.0). The Segment Atlas measures it with `python -m kit atlascomm` ([`docs/tools/atlascomm.md`](docs/tools/atlascomm.md)).

**AUC (pixel AUC)**: Area under the ROC curve. Here it measures how well an ink map ranks labeled ink pixels above labeled non-ink pixels, inside a segment's supervision mask (`kit auc`). 0.5 is chance and 1.0 is perfect. An AUC is reported beside the same reader's reverse-depth map as the control.

**Auto3DSeg**: NVIDIA's automatic 3D segmentation pipeline in MONAI (AutoRunner). It analyzes a dataset, trains SegResNet, DiNTS and Swin UNETR and ensembles them. `kit segzoo datalist` writes the datalist it reads from an nnU-Net dataset ([page](docs/tools/segzoo.md)).

**autocast**: PyTorch's mixed precision: inside it, matmuls and convolutions run in a 16-bit type (bf16 or fp16) while the rest stays fp32. [`kit.accel`](docs/tools/accel.md) picks it per device.

**AutoPipeline (AP)**: The released package that drives villa's VC3D tools and ink detection from a scan through surface checks, rendering and controlled scoring. It records the choices for a run and keeps a control beside each check. See [AutoPipeline](docs/autopipeline/README.md) and the README's released tools list for the current version.

**autocrop (rule main)**: Picking the regions of a villa spiral fit most likely on the right winding. Rule main ranks each cell of 4 by 8 export grid vertices by four signals that need no truth (agreement with a second fit of another seed, the lasagna normal, sheet spacing, grid regularity), averages the ranks, smooths them over the 3 by 3 neighbors and keeps the top half ([page](docs/tools/autocrop.md)). Model output.

**average precision (AP score)**: A score for ranked predictions that summarizes the share of selected pixels that are positive as the selection expands to include more positives. Ink Bench uses it to compare an ink map with its reference. Here AP means average precision; in the pipeline docs, AP can also mean AutoPipeline.

## B

**B300**: An NVIDIA data-center GPU. It was the default GPU for Modal jobs in this repository until 23 Oct 2026, falling back to B200, H200 and H100 when none was free. Hugging Face Jobs, where paid work runs now, do not offer it.

**benchmark**: A fixed test with a fixed scoring rule, used to compare readers or tools. The numbers live in [`docs/results.json`](docs/results.json).

**bf16 bar**: In [`kit.mpsparity`](docs/tools/mpsparity.md), a device passes when its fp32 result sits nearer the reference fp32 result than bf16 autocast does on the reference device; the bar for networks whose fixed tolerances are stricter than fp32 rounding noise.

**BLAS oversubscription**: Each of many worker processes starting its own pool of as many math-library (BLAS) threads as the machine has CPUs, so the threads fight over the cores; 32 such workers ran 116 times slower than with one thread each in [`kit.cpudiag`](docs/tools/cpudiag.md).

**BM18**: A beamline at the ESRF built for phase-contrast tomography of large objects; used for scroll scans from 2025.

**bootstrap**: Resampling the data many times to estimate how much a score would vary. `kit auc --bootstrap` gives AUC intervals this way.

**Branch only**: The status of a tool page whose code is not on the default branch, only on another branch or in history. The page names the branch and commit that hold it and says why it is not on the default branch ([`docs/TOOL-DOCS.md`](docs/TOOL-DOCS.md)).

**bucket (open-data bucket)**: The Vesuvius Challenge's public Amazon S3 storage, which holds the scans, segments, predictions and labels that kit reads.

**Bucket Sentinel**: `python -m kit sentinel`, the standing checker of the organizers' public uploads: canvas offsets against their meshes (CT only), truncated pyramids, [1, 1, 1] scales, label grids and mesh frames, with an offset table loaders import ([`docs/tools/sentinel.md`](docs/tools/sentinel.md)).

## C

**canvas (render canvas)**: The 2D pixel grid onto which a traced surface is rendered. A published surface volume reproduces its canvas from its mesh.

**carbonized**: Turned to carbon-rich material by heat. The Herculaneum scrolls were carbonized in the eruption of Vesuvius in 79 CE.

**catalog**: The challenge's machine-readable list of samples, scans, volumes, segments and models.

**Center Finder**: Chase Hendrick's tool in `scripts/umbilicus/` that finds a scroll's winding center line (umbilicus) in its CT scan with two small U-Nets; page [`docs/tools/umbilicus.md`](docs/tools/umbilicus.md). Its lines are model output.

**centroid**: The average position of the points in a shape or mask. The papyrus centroid is a simple center estimate used as a comparison for the Center Finder; it need not be the center around which the sheets wind.

**chain rule (windlabel)**: The fixed test `kit windlabel-box` applies to each step of a chain of sheet crossings: the next sheet is thin, at a spacing in line with the chain's earlier steps, and the sheet's normal turns little. Version 1 has digest `0e53e0ae5016`. See [`docs/tools/windlabel-box.md`](docs/tools/windlabel-box.md).

**checkpoint**: The saved weights of a trained model.

**Connect your tool (panel)**: The section every one of Chase's Hugging Face Spaces carries (24 Oct 2026): the URLs of the data the page shows, with tested snippets for Python, villa's `vesuvius` package, VC3D, neuroglancer, curl, gradio_client and MCP. Written from each Space's `connect.json` by `python -m kit spaceconnect`; page [`docs/tools/spaceconnect.md`](docs/tools/spaceconnect.md).

**claim level (Measured, Certified, Not shown)**: How strong a statement the Snapped Labels Space's Voxel exact tab makes for one scroll. Measured: snapped vertices scored against the face seen in an independent, finer scan of the same scroll. Certified: no finer scan, so a truth-free lower bound that holds under listed assumptions. Not shown: neither holds, with the reason. Every level is model output. See [snapped-labels](docs/tools/snapped-labels.md).

**claims ledger (`docs/claims/sources.json`)**: The list, per block of the README's Novel findings, of the results units and files its numbers come from, each pinned to its sha256, and a reason (setting, count, derived, external or context) for any number no source holds. `python -m kit.claimcheck check` fails when a number has neither. See [`docs/tools/claimcheck.md`](docs/tools/claimcheck.md).

**chunk**: One stored block of a zarr array. Readers fetch only the chunks they need.

**control**: A deliberately wrong or scrambled input run through the same check, so that the check is shown able to fail. Examples here are the reverse-depth map, the depth-shuffled volume, a displaced map and a rotated or IAAFT copy.

**control-set threshold**: Ink Lens's threshold for one region: the 99th percentile of the region's own reverse-depth ink map over its papyrus. Only stored-order ink above it is kept, and the region's status compares the share above it with the control's 1 % ([`docs/prereg/2026-10-20-ink-lens-gate.md`](docs/prereg/2026-10-20-ink-lens-gate.md)).

**coordinate frame**: The origin, axis directions and units used to describe a point. Coordinates from different scans or resolution levels must be converted into the same frame before they can be compared.

**Contact barrier**: AutoPipeline's sheet-switch repair (`kit switchfix barrier`, `qa.repair` method `barrier`, in AutoPipeline 0.1.9): where a touching sheet shows on both sides of a traced surface, it draws a barrier and keeps only the part the seed reaches. It cuts, it never mends; page [`docs/tools/contact-barrier.md`](docs/tools/contact-barrier.md).

**CORS (cross-origin resource sharing)**: The web server permission that lets a browser page read data from another site. A data URL can work when opened directly yet fail inside Unroll if its server does not allow that page to read it.

**coverage polish (`kit axispolish`)**: An adjustment of an estimated center line toward nearby points with greater winding coverage on predicted sheets. It uses geometry from the normal grids, not ink. A polished line is still model output. See [axispolish](docs/tools/axispolish.md).

**CPU**: The computer's general-purpose processor. Ink inference that runs on the CPU is much slower than on a GPU.

**crop**: A rectangular window cut from a map or volume. Gate A scores fixed crops of densest labeled ink, with a 64 pixel inner edge left out (`--inner 64`).

**CT (computed tomography)**: Building a 3D image of an object from many X-ray projections taken at different angles.

**CTC**: Connectionist temporal classification, a way to train a network to output a sequence (here, letters along a line) without marking where each letter sits. Scroll Text Reader's Greek LineNet uses a CTC line network.

**CUDA**: NVIDIA's GPU programming platform. Most villa training and inference assume an NVIDIA GPU with CUDA.

## D

**d9v2**: A community fine-tune of `ink_9um`, usable as a drop-in `ink_9um` checkpoint.

**defectbench**: `python -m kit.defectbench`, a development bench of synthetic meshes with planted sheet switches, rough tracing, folds and bridges and the known answer for every vertex, for scoring mesh repairs and sheet-switch alarms before any real column is spent; a bench score is never a result on a scroll ([page](docs/tools/defectbench.md)).

**depth shuffle**: A control volume in which the layers of a surface volume are put in a random order (`kit shuffle`, `kit layers --shuffle SEED`). Real ink signal should not survive it.

**derived cover (review pin)**: A GO that still covers a pull request's head although its own patch changed, because every commit after the pin is a merge of the base branch, each file's own change is the same by content, and each merge equals an automatic merge of its parents (`kit reviewpin`, [page](docs/tools/freeze.md)).

**Dice score**: An overlap measure between two masks: twice the shared area divided by the sum of both areas. A Dice check is reported beside the same map displaced.

**DINOv2, DINOv3**: Self-supervised image backbones from Meta, trained without labels on very large photo collections. DINOv2 is Apache-2.0; DINOv3's weights are under the DINOv3 License and gated on Hugging Face. `scripts/segzoo/segzoo_probe.py` puts a linear head on their frozen features ([page](docs/tools/segzoo.md)).

**dinovol**: The Vesuvius Challenge model family that turns small regions of a CT volume into embeddings, or lists of learned features. Those features can be compared to find regions with similar structure; similarity alone does not identify ink.

**Discord**: The chat service where the Vesuvius Challenge community meets and where most announcements appear first.

**driver (`kit drivers`)**: A background job run under a small supervisor that records its pids, boot id and exit, so it is reported lost after a kill or a reboot; only a driver started `--restartable` is ever revived ([page](docs/tools/drivers.md)).

## E

**embedding**: A list of numbers a model assigns to an input to describe learned features. Similar lists can help locate similar-looking regions, but their meaning depends on the model and its training.

**empty-chunk marker**: A `.empty` file VC3D writes in its remote chunk cache when the server answers 404 for a chunk; VC3D then reads that chunk as zeros for good. A marker for a chunk the bucket holds is a false one ([vc3d-cache](docs/tools/vc3d-cache.md)).

**ESRF**: The European Synchrotron Radiation Facility in Grenoble, where scrolls have been scanned since 2025.

**Exposure Atlas**: `python -m kit expatlas` ([page](docs/tools/expatlas.md)): for each labeled evaluation segment and each released ink model, how much of the segment's mesh a training mesh of that model already covers, measured in one scroll frame (the segment's own scan) as the share of vertices within 60 um along the normal. A name check finds a segment by its id; this finds the same papyrus under another id, scan or resolution. Model output of mesh geometry, not a proof that a model is held out.

**evidence archive**: A frozen folder under `docs/evidence/` with the inputs, rules, scripts, results and SHA-256 hashes of one study. These folders are not edited.

## F

**false 404**: A case where S3 answers "not found" (HTTP 404) for a chunk it actually holds, with the error code `NoSuchBucket` instead of `NoSuchKey`. VC3D then caches the chunk as empty (an empty-chunk marker) and reads it as zeros. `kit/s3retry.py` asks again; `python -m kit s3relay` keeps it away from VC3D and `python -m kit vc3dcache` deletes the false markers ([how-to](docs/vc3d-false-404.md)).

**fiber**: A strand of the papyrus plant, visible in CT. Fibers run horizontally on the recto.

**fiber evidence**: Fiber Checker's per-patch score, from 0.5 to 1: how strongly its judge prefers the CT rendered along a traced surface over a copy with the same texture but its strands scrambled. Near 1 where fibers show, near 0.5 where none do. Model output ([page](docs/tools/fibercheck.md)).

**finesnap**: `kit finesnap`, which snaps a surface label traced on a coarse scan onto the recto face seen in a finer scan of the same scroll, registered per site along the normal ([page](docs/tools/finesnap.md)).

**fine-tune**: A model made by further training an existing model on new data.

**First Letters prize**: A Vesuvius Challenge prize for being the first to show letters in a given scroll. It is closed: the organizers announced on 24 December 2026 that it is over, and all ten prizes are awarded, the last four on 28 December 2026 ([post](https://scrollprize.substack.com/p/santa-brought-letters-first-letters)). `python -m kit prizes` prints the awarded scrolls and the last list of eligible ones.

**flattening**: Mapping a traced 3D surface onto a flat plane with as little distortion as possible.

**fp16 (half precision)**: Storing and computing numbers with 16 bits instead of the usual 32 (fp32). It can make GPU inference faster at a small cost in accuracy. `V8IN_FP16=1` turns it on for v8in on MPS, where it is kept only if the crop check still passes and it is faster.

**fragment**: A detached piece of papyrus, often with visible ink, used as ground truth for ink models.

**framecheck**: `python -m kit.framecheck`, a numpy port of gpchain's frame check (MIT): a render is in frame when its two middle layers match the CT sampled at the mesh's own positions (Pearson r at least 0.95) and its empty pixels lie only in villa's unrendered edge band ([page](docs/tools/framecheck.md)).

**freeze (hash freeze)**: A registry entry that fixes the sha256 of every file a run executes at the commit that froze its preregistration. It is live until the run's evidence is collected, then spent; a live freeze's files must not change, and the run refuses to load a repository file the freeze does not list (`kit freeze`, [page](docs/tools/freeze.md)).

**freshmap**: `python -m kit.freshmap`, a map of where a scroll's m7 papyrus prediction lies more than about one sheet pitch from every surface already read or traced (FRESH), with ranked targets and a check of new meshes against it ([page](docs/tools/freshmap.md)).

**frozen-feature probe (linear probe)**: A test of a pretrained backbone in which the backbone is not trained at all: only a linear (logistic) head on its features is fitted. Cheap enough for a CPU, and a fair first check of whether a big model helps a small task.

**frozen-test protocol**: The community spec in [`docs/standards/frozen-test.md`](docs/standards/frozen-test.md) for claims others can trust: preregister, freeze, pin an independent review before launch, a reviewer who is never the author, spent seeds and truth kept out of tests, and the arms tried reported (Draft 0.1, 26 Nov 2026).

## G

**gap letter accuracy**: In the Greek gap restoration benchmark (`python -m kit.greekfill`, [page](docs/tools/greekfill.md)), the share of hidden letters a model puts back in the right place, counted position by position, so a reply of the wrong length loses the letters it misplaces.

**Gate A**: The repository's rule for ranking two released ink readers (`python -m kit gate`, rule in `kit/gate.py`): a lead of at least 0.02 mean AUC over three PHerc0841 crops, with forward minus reverse AUC at least 0.10 on every crop.

**generalization**: How well a model does on data it was not trained on. Claims of generalization need a held-out labeled segment.

**GPU**: A graphics processor, used here for fast model training and inference.

**grad_mag**: A sheet-density channel published with lasagna's model outputs: high where papyrus sheets are, so its integral along a short line counts roughly how many sheets the line crosses. `kit windlabel-box` uses it to find steps that cross more than one sheet.

**Grand Prize**: The largest Vesuvius Challenge prize of a challenge year.

**GrowPatch**: A VC3D tracer that grows a surface mesh outward step by step by optimization.

**greekpages**: `python -m kit.greekpages`, synthetic Greek book-hand pages drawn as ink-probability maps with exact letter labels; the hand, map model and background come from a pluggable style file ([page](docs/tools/greekpages.md)).

## H

**halo (block halo)**: The margin rendered around a block and then cut away, wide enough for every filter, so a voxel's value does not depend on which block rendered it. ScrollSim v2 uses one ([page](docs/tools/scrollsim2.md)).

**Hard Cases (ScrollSim Hard Cases, hardcases)**: `python -m kit hardcases`, exact 3D sheet layouts of the hard parts of papyrus CT (folds, contact, crushing, delamination, cracks, edges, spiral centres), each sheet keeping one id, with a zone map and a physics CT render. Synthetic data ([page](docs/tools/hardcases.md)).

**Harness2 (Harness squared)**: An optional framework for testing changes to the software around an agent while keeping model weights fixed. Scrolls uses a bounded local adapter to compare provenance workflows on generated files; it does not train an ink reader. See [the adapter guide](docs/tools/harness2.md).

**Headless VC3D**: The released `vc3d-agent` package, which exposes villa tools through shell commands and an MCP server so scripts and agents can trace, check, flatten and render surfaces without a graphical display. See [the tool page](docs/tools/vc3d-agent.md).

**heatmap**: An image in which each pixel holds a score. The Center Finder predicts a heatmap whose peak estimates the center of a CT slice.

**held-out**: Data a model never saw in training. A test on held-out data is the only kind that supports a claim about how well a model generalizes. For example, w045 is held out from v8in but not from `ink_9um`, which trained on its 2.4 µm render. Which released reader trained on which labeled segment is tabulated in [`docs/logs/2026-10-16-reader-exposure.md`](docs/logs/2026-10-16-reader-exposure.md).

**Hecate**: An ink model by Giorgio Angelotti, used in the PHerc. 343 First Letters result. Its base model is `scrollprize/ink_canonical_2um`, whose committed trainer lists all three PHerc0841 segments, so PHerc0841 is not held out from Hecate, although Hecate's own published split rule, applied to the published masks, would keep PHerc0841 validation-only ([log](docs/logs/2026-10-16-reader-exposure.md)).

**Herculaneum papyri (Herculaneum scrolls)**: Papyrus rolls from a Roman villa at Herculaneum, carbonized by Vesuvius in 79 CE.

**hero (hero image)**: The wide picture at the top of a README or release entry. Here every released tool has one: 1920 x 640 pixels, WebP, at most 300 KB, in the charcoal, ivory and copper style of the root README's, with its media label in the caption. Made by `scripts/media/hero.py`; listed in [`docs/assets/README.md`](docs/assets/README.md).

**hfpull**: The public bucket download helper `python -m kit.hfpull`. It downloads each distinct file once, then copies it to other paths with the same content. It downloads files; it does not upload them. See [hfpull](docs/tools/hfpull.md).

**HF65 canvas**: The 65-plane surface render (the canvas) in a segment folder of the organizers' Hugging Face bucket `scrollprize/datasets` under `ink/`, on whose grid that folder's ink labels are drawn (villa #2370's term).

**Hugging Face**: A site that hosts models, datasets and small web apps called Spaces. Several released weights and the Unroll viewer live there.

## I

**IAAFT**: Iterative amplitude-adjusted Fourier transform. It makes a surrogate copy of an image with the same brightness values and nearly the same frequency content but no real structure. StrokeNet reports results against IAAFT copies as a control.

**inference**: Running a trained model on new data to get predictions.

**Ink Bench**: The ink map scoring in the Unroll Space. It aligns an ink map of one PHerc0139 winding with the published 2.4 um ink detection and reports Pearson r, IoU, Dice and average precision, with the X-ray intensity and uniform noise as floors; `tools/inkbench.py` in the Space gives the same numbers on the command line. It scores agreement with another model's output, not ground truth ([`docs/tools/unroll.md`](docs/tools/unroll.md)).

**ink detection**: Predicting where ink lies on a rendered surface from the CT data. The output is an ink map.

**Ink Atlas**: A Space ([SharpMeow/ink-atlas](https://huggingface.co/spaces/SharpMeow/ink-atlas)) and MCP server over the public First Letters ink atlas dataset ([SharpMeow/first-letters-ink-atlas](https://huggingface.co/datasets/SharpMeow/first-letters-ink-atlas)): seven public ink models on 32 traced surfaces of the First Letters scrolls and PHerc0343, each rendered once on one shared 9.6 um canvas so the maps line up pixel for pixel. Model output ([page](docs/tools/ink-atlas.md)).

**Ink Lens**: A tool and ZeroGPU Space ([SharpMeow/ink-lens](https://huggingface.co/spaces/SharpMeow/ink-lens), live since 24 Oct 2026) that runs an openly licensed 9 um ink model on one region of a VC3D segment in both depth orders over three depth windows, keeps ink above the control-set threshold, and writes the overlay and letter-candidate pins as VC3D's own files ([`docs/tools/ink-lens.md`](docs/tools/ink-lens.md)).

**ink label (inklabels)**: A human-drawn mask of where ink is on a segment (`inklabels.zarr`), used for training and scoring.

**ink map (ink probability map)**: A model's per-pixel prediction of ink. It is model output, not a reading; only papyrologists decide what letters an image shows.

**ink preview (ink preview api 1)**: An ink model's output for only the window of a segment a viewer has on screen, served by the local server `scripts/ane/inkpreview.py`. Ink preview api 1 is its HTTP protocol: a status request, and `POST /preview`, which in stack mode (the viewer uploads the layers under the view) answers 409 with the canvas rectangle to upload until every patch of the view is cached or uploaded; in path mode the server reads a surface volume from disk. A window backend (inkrs) tiles a whole window itself, and the window rule says which of its pixels equal the whole map's. A preview is model output, not a reading ([page](docs/tools/inkpreview.md)).

**ink3daug (`kit ink3daug`)**: CT domain randomization for synthetic 3D crops: each crop gets a random draw of scanner effects (blur, resolution change, noise, gain, contrast, quantization, a phase-retrieval mismatch) at fixed voxels, so labels and the no-ink twin pairing hold; hand-set default ranges, not fitted to any scan ([page](docs/tools/ink3daug.md)).

**ink3dsynth (`kit ink3dsynth`, `kit hardink`)**: Synthetic 3D ink training crops (at most 256^3) from ScrollSim scrolls and Hard Cases layouts, with exact per-voxel ink, sheet, recto-side and no-ink-twin targets. A training-data generator; nothing shows yet that training on it helps on real CT ([page](docs/tools/ink3dsynth.md)).

**ink_9um**: The Vesuvius Challenge's cross-scroll ink models for scans at about 9 µm.

**Inkfilter**: The released package that combines fixed image filters to make a map from a surface volume, with a reverse-depth control and no trained model. Its output is not a reading. See [Inkfilter](docs/tools/inkfilter.md).

**inkrs**: Praveen Perera's GPU engine for villa's flat ink readers ([praveenperera/inkrs](https://github.com/praveenperera/inkrs), MIT or Apache 2.0; `inkrs` on PyPI). It keeps the model resident on the GPU (Metal or CUDA), tiles and blends a window itself and returns villa's uint8 map. The ink preview server uses it as one of its backends ([page](docs/tools/inkpreview.md)).

**intercolumn**: The blank space between two columns of text.

**integrity check (`kit integrity`)**: This repository's checker for Vesuvius claims: an ink score needs its reverse-depth control and a held-out status from that reader, wording must not call model output a reading, a preregistration must precede its result, citations must match arXiv. It plants faults it must catch before it reports anything. The `vesuvius-integrity` Claude skill states the same rules as instructions ([guide](docs/integrity.md)).

**IoU (intersection over union)**: The area marked positive by both masks divided by the area marked positive by either mask. It measures overlap, so the masks must describe the same pixel grid.

**isometry (of a segment grid)**: How closely a tifxyz grid keeps the spacing its `meta.json` promises: every edge's 3D length over the promised step, each cell's area over the promised area, and the angle between the grid's two directions (1.0, 1.0 and 90 degrees when exact). `kit tifxyz stretch` reports them; a grid far from isometric distorts a flattened render ([`docs/tools/tifxyz.md`](docs/tools/tifxyz.md)).

## K

**Kaggle**: A data-science competition platform that has hosted Vesuvius Challenge competitions.

**keep-open**: The label on a ScrollPrize/villa pull request that exempts it from villa's daily time-limit workflow, which otherwise closes a PR after 14 days without activity or 28 days open; `kit prclock` shows each PR's clock ([`docs/tools/villapr.md`](docs/tools/villapr.md)).

**keV (kiloelectronvolt)**: The unit of X-ray photon energy. Scan names in the bucket give it, for example `113keV`.

**kit**: The repository's Python package (`python -m kit`). It plans and records runs of the official pipeline, scores ink maps, checks results and keeps the experiment ledger. Every subcommand is in `kit/cli.py`; the full list is in [`docs/MAP.md`](docs/MAP.md).

**Kneser-Ney (KN) letter model**: A letter n-gram language model that predicts each letter from the few before it, with modified Kneser-Ney smoothing (Chen and Goodman 1999). Here it is the baseline of the Greek gap restoration benchmark (`kit/greekkn.py`, order 8) and, separately, Scroll Text Reader's optional order-5 prior (`kit/greeklm.py`).

## L

**label set**: One dated folder of a segment's published ink labels on the open-data bucket, `SCROLL/segments/SEGMENT/ink-labels/<voxel size>um-volume-<VOLUME>/<date>/`, holding `inklabels.zarr`, `supervision.zarr` and sometimes `validation.zarr`, all drawn on one volume's render. `kit labels` lists them ([`docs/tools/labels.md`](docs/tools/labels.md)).

**labelsnap**: `kit labelsnap`, which moves each vertex of a tifxyz surface label along its normal onto the recto face of its papyrus band in the label's own CT, with a confidence and an abstain mask ([page](docs/tools/labelsnap.md)).

**labelsuggest**: `kit labelsuggest`, which ranks the tiles of a segment by how much two or more readers' ink maps disagree there, so a person paints labels first where a label corrects at least one model. A suggested tile is a place to label, not a claim about ink ([page](docs/tools/labelsuggest.md)).

**label smoothing**: Training with softened targets, so ink and background labels are not exactly 1 and 0.

**lasagna field**: The output of villa's lasagna model (`lasagna-preprocess predict3d`) over a whole scan: OME-Zarr channels cos (a signal that repeats once per papyrus layer), grad_mag and the surface normals nx and ny, with a `SCAN.lasagna.json` manifest. villa's lasagna surface fitting and the spiral fit read it. Fields for ten scans are in the [Lasagna Fields](https://huggingface.co/spaces/SharpMeow/lasagna-fields) datasets. Model output.

**landmark**: A point marked in two scans of one scroll, used to fit the cross-scan transform between them.

**lasagna**: villa's lasagna surface fitter and the model outputs it reads, such as grad_mag; outputs are published for open-data volumes, for example PHerc0139's `20260102150214-lasagna-20260419180421-L2`.

**Lasagna Fields**: The public collection of villa lasagna model outputs and its guide app. A lasagna field describes predicted sheet structure for surface fitting; it is not an ink map. See [Lasagna Fields](docs/tools/lasagna-fields.md).

**Lasagnetta**: A faster student of villa's lasagna net that writes a preview of a lasagna field, about 5 times faster than villa `predict3d`, with a self-check that points to villa where they disagree. villa's own field stays the reference. Model output. See [Lasagnetta](docs/tools/lasagnetta.md).

**layer**: One image in a surface volume, at a fixed depth from the traced surface. `kit layers` writes them as numbered TIFF files. In the scroll itself, "layer" also means one turn of papyrus (see winding).

**layer order**: The order of images through the depth of a surface volume. The surface normal determines which side comes first. Reversing the order supplies the reverse-depth control used alongside an ink model.

**ledger (experiment ledger)**: The local record of each run in `experiments/<slug>/run.json`, with its readout-rule hash, status, wall time and cost. Modal launches have their own ledger in `docs/compute/modal-ledger.csv`.

**level (resolution level)**: One copy of a volume at a given downsampling in a multi-resolution zarr. Level 0 is full resolution; higher levels are smaller, downsampled copies.

## M

**maturity (stage registry)**: How far an option of a stage has been shown to work, on one scale: default (what a workflow runs when nothing is named), validated (a held-out or published benchmark with its control), experimental (runs; no passing held-out result yet), pending (in development checks, not runnable until it passes) and failed (failed a frozen test or its controls) ([stagereg](docs/tools/stagereg.md)).

**m7**: The organizers' binary surface prediction model for the open data: a voxel map of where papyrus sheet surfaces are. Several kit tools read its published outputs; it can merge sheets that touch.

**Mamba (selective scan, SS2D)**: A sequence layer that carries a state along a sequence, with step sizes chosen from the input (the selective scan). SS2D is VMamba's 2D form: the same scan along rows and columns, both ways. U-Mamba and SS2DNet are segmentation networks built with it. `scripts/segzoo/segzoo_ss2d.py` is a pure-PyTorch version ([page](docs/tools/segzoo.md)).

**maximum intensity projection (MIP)**: A flat view of a volume that keeps the brightest voxel along each viewing ray. Unroll uses it to show CT around a selected point; several depths can contribute to the image.

**MCP (Model Context Protocol)**: A protocol through which an agent discovers tools, sends structured requests and receives results. Headless VC3D uses it to expose its commands to agents.

**memorization probe**: In the Greek gap restoration benchmark, an item that shows the start of a passage and asks for the next letters exactly; high accuracy would mean a model recalls the text rather than restores it.

**mask**: An image that marks which pixels or voxels belong to a region, such as papyrus, labeled ink or trusted labels.

**media label**: What a picture shows, written first in its caption and in its sidecar JSON: Concept illustration, Real data render, Model output or Synthetic demo ([`docs/assets/README.md`](docs/assets/README.md)). Public Scrolls holds concept illustrations, synthetic demos and real data renders allowed by the public media rule; model output pictures and real data renders of prize-eligible scrolls stay in Scrolls-private.

**MedNeXt**: A U-Net built from ConvNeXt blocks (large depthwise kernels), in sizes S, B, M and L. In the nnU-Net Revisited comparison it is the one family that scored above nnU-Net's ResEnc L on every dataset, at about twice the training time.

**MedSAM2**: SAM 2 fine-tuned on 3D medical images and video. Its weights are licensed for research and education only, so nothing trained from it is released here.

**merge driver**: A program git runs instead of its line merge for files listed in `.gitattributes`; [`kit.mergedriver`](docs/tools/mergedriver.md) merges CSV tables by row, JSON registries by entry and indexes by line, and falls back to git's line merge on a real conflict.

**mesh**: A connected surface made of vertices and faces. Traced segments are stored as meshes, usually in tifxyz form.

**m7**: The organizers' public surface prediction for PHerc0139 scan 20250728140407 (`...-surface-m7-L0-th0.2.zarr` under `PHerc0139/representations/predictions/surfaces/`), stored as 0 or 255. `kit hopbench` uses it as its default prediction and baseline.

**micro-CT**: CT at micrometer resolution. The scrolls are imaged this way, now mostly with phase-contrast synchrotron scans.

**micrometer (µm, um)**: One thousandth of a millimeter. Written "um" in file names and some docs.

**Modal**: A cloud computing service that runs jobs on rented GPUs and CPUs, billed by use. Until 23 Oct 2026 any job here that needed a GPU, or more than about an hour of CPU, ran on Modal; paid work now runs on Hugging Face (AGENTS.md hard rule 11). Past specs are in [`docs/compute/modal-specs/`](docs/compute/modal-specs/README.md) and prices in [`docs/compute/modal-pricing.md`](docs/compute/modal-pricing.md).

**model card**: A short document that describes a released model: its training data, intended use, results and limits.

**MPS**: Metal Performance Shaders, the backend PyTorch uses to run on Apple Silicon GPUs.

## N

**n_pub**: The normal of a published surface volume: layer j of its 28 layers sits at offset j - 13.5 voxels along it ([page](docs/tools/offsetdiag.md))

**neighbor-sheet test (`kit sheetcheck`)**: A label-free check that an ink map reads the traced sheet: the same model is read one and two sheet pitches (wrap pitches) away along the mesh normals, and the map there must not correlate with the map on the sheet at 0.5 or more after slow shading is removed. A pass is necessary, not sufficient: a map with no ink signal passes too ([`docs/tools/sheetcheck.md`](docs/tools/sheetcheck.md)).

**Neuroglancer**: An external browser viewer for multidimensional image volumes. `kit volumeview` creates a local viewer link from explicitly declared public grid metadata; it does not verify the remote volume or its registration.

**nnU-Net**: A self-configuring U-Net framework: given a labeled dataset it picks the patch size, network depth, augmentation and training schedule itself. ResEnc M, L and XL are its residual-encoder presets. The community's surface model m7 is an nnU-Net ResEnc L.

**normal**: A direction perpendicular to a surface. A normal grid is a published 3D field of such directions that tracing uses.

**null pair**: Two acquisitions of one scroll whose recipes are so close that no difference is expected, such as PHerc0500P2's 9.362 um scan (a 4.681 um acquisition binned by 2) and its 4.317 um scan. A null pair checks a comparison, but it is not a second test of a recipe difference.

**null result**: A run that found no signal. Several teams have published nulls from running the released 9 µm ink models on eligible scrolls.

**NumPy**: The standard Python library for numerical arrays. Several released tools need only NumPy to run.

## O

**On-winding E0**: Ringleader's main score: the share of matched sheet pixels (pixels of the surface prediction's skeleton within 4 voxels of a hand-traced winding) whose winding label minus true turn equals the slice's most common offset. One constant offset per slice is free, since labels are relative. Pooled over slices, weighted by matched labeled pixels. It counts only pixels the prediction marks as sheet ([page](docs/tools/ringleader.md#checks-and-controls)).

**one-sheet check (`kit.sheetgap`)**: A check that a traced surface stays on one sheet where sheets touch. At each mesh point it reads a surface prediction along the normal and passes only an isolated run no thicker than one sheet, with empty voxels on both sides; neighbors link only when their runs line up. Its blind spot is a prediction that draws two pressed sheets as one thin run ([`docs/tools/hopbench.md`](docs/tools/hopbench.md)).

**OCR (optical character recognition)**: A model proposing text from an image. Its output still needs independent checks and is not a verified reading.

**OME-Zarr**: A zarr layout for large microscopy-style images, with several resolution levels and metadata. The challenge stores its CT volumes this way.

**one-scroll fragment (`onescroll.html`)**: The style and short script every Space page carries so that only the page scrolls: it fits each same-origin frame inside the page (a guide shown with `iframe srcdoc`) to its content, so the frame never shows a scroll bar of its own. Written by `python -m kit spaceconnect render`; a frame that must scroll (a map) opts out with `data-scroll="inner"`. See [`docs/tools/spaceconnect.md`](docs/tools/spaceconnect.md).

**one-screen viewer**: A Space whose page never scrolls (Umbilici, Unroll, Segment Lens), marked `"layout": "one-screen"` in `spaces/connect/spaces.json`. It may keep one scrolling list or panel, never two at once.

**open problems**: The Vesuvius Challenge's published list of unsolved tasks ([scrollprize.org/2026_open_problems](https://scrollprize.org/2026_open_problems)).

## P

**papyrologist**: A scholar of ancient papyri. Only the Vesuvius Challenge papyrology team decides whether an image is legible.

**Parting**: Our contact classifier: where two papyrus layers touch, it scores whether a candidate point lies on the same layer as a reference point or on the next one, from base dinovol token, CT and normal-profile features of the two points. Trained on hand-traced windings of PHerc0139 and PHerc0172; code released under Apache-2.0 and the model file on Hugging Face as SharpMeow/parting-v1 (30 October 2026). Passed one of three preregistered tests on fragments it never saw (it missed on the other two), and adds little where layers are fused ([log](docs/logs/2026-10-29-parting-fragment-contact.md)). Model output.

**patch**: A small piece. In tracing, a patch is one traced piece of surface that can be merged with others. In ink detection, a patch is the small 3D block of a surface volume that a model reads at one time.

**Pearson correlation (Pearson r)**: A measure of how closely two sets of values vary together in a straight-line relationship. Ink Bench applies it to aligned image pixels. Correlation with a model-generated reference is agreement with that reference, not proof of ink.

**perturbed control**: In [`kit.accelbench`](docs/tools/accelbench.md), the reference output with one element moved just past the comparison rule; it must fail the rule, or the rule cannot tell outputs apart and no speed is reported.

**phase contrast**: Image contrast from the shift in phase of X-rays passing through a sample, made visible by letting the beam travel to the detector.

**PHerc.**: Short for Papyrus Herculanensis, followed by an inventory number, for example PHerc. 0139 or PHerc0139. PHerc. Paris 4 is also called Scroll 1.

**pixel AUC**: See AUC.

**planted hop (`kit hopbench`)**: A copy of a patch of one hand-traced winding moved partly onto its touching neighbor at a real contact, so that the patch switches sheets on purpose. Band plants step across only inside the contact zone; ramp plants slide across over 16 voxels. Used to measure how often a one-sheet check misses a switch ([`docs/tools/hopbench.md`](docs/tools/hopbench.md)).

**planted defect (`kit.planted`)**: A sheet switch, lens, skip, merger, hole or bridged hole put on purpose into a synthetic tifxyz surface whose every vertex records the winding it truly sits on, so a detector, stack check or labeler can be tested against a known answer. Synthetic data only ([`docs/tools/planted.md`](docs/tools/planted.md)).

**preregistration**: Writing down the readout rule, data and pass bar before any result is seen (`python -m kit run init`, or a committed file in `docs/prereg/`). It stops a rule from being tuned to fit the answer.

**prize eligible**: A scroll that one of the open prizes accepts results on. `python -m kit prizes` lists them from a dated snapshot; [scrollprize.org/prizes](https://scrollprize.org/prizes) wins where they differ. Results on a prize-eligible scroll stay private until the official announcement. The scrolls First Letters listed when it closed on 24 December 2026 still count as prize-eligible in this repository.

**Progress Prize**: A monthly Vesuvius Challenge prize for open-source contributions such as bug fixes, tools and benchmarks.

**provenance**: The record of who ran what, when, on which machine and from which inputs (`kit/provenance.py`).

**pseudo-label**: A provisional label created from model output and human review. Pseudo-labeling trains a model, keeps its confident predictions as new labels and trains again.

**public media rule**: What pictures and clips public Scrolls' Git may hold (18 October 2026, set by the agents on Chase's delegation): concept illustrations, synthetic demos, and real data renders of public scans that are not prize eligible and show no held-out labels, each at most 1920 px wide and 4 MB with a sidecar; never model output of any scroll ([`docs/media/README.md`](docs/media/README.md)).

**pyramid (image pyramid)**: Copies of an image or volume at several resolutions. A viewer can read a smaller copy for an overview and finer copies for detail; the level determines the coordinate scale.

## R

**R343-v1**: The default real reference of SRS-1: six fixed axial slices of the public PHerc0343P scan (level-2 z 1460 to 1660), resampled to 9.362 µm, 211 windows of 128 px with published digests ([standard](docs/standards/sim-realism.md#the-r343-v1-reference)).

**Reader v2**: A community fine-tune of `ink_9um` by Domenico Russo. It is AutoPipeline's default ink reader.

**readerseen**: `python -m kit.readerseen`, Reader V3's published training list resolved to public segment ids, with a check that says whether a scroll or segment is TRAINED, SELECTED, SAME-SCROLL, SAME-ROLL or FRESH-BY-LIST for Reader V3, Reader v2 and their fine-tunes ([page](docs/tools/readerseen.md)).

**readout set, plumbing set**: The two kinds of `code-sha256` block in a preregistration. Readout files (scoring code, labels, thresholds) change only by a dated amendment; plumbing files (container image, installs, logging) may change by a dated deviation line with the new hash (`kit freeze prereg`, [page](docs/tools/freeze.md)).

**recto**: The written inner side of a roll, where the fibers run horizontally.

**recto face**: The side of a papyrus band in CT that faces the scroll's axis, where a surface label should sit; `kit labelsnap` and `kit finesnap` find it as the band's edge toward the axis along each vertex normal.

**relative windings**: Points along a line from a scroll's core, each labeled with how many windings it lies outward of the first, without saying which absolute winding that is. villa's spiral fit reads them as a `relative_windings.json` point collection; `kit windlabel-box` makes them and `kit windconsistency` checks them.

**remote chunk cache (VC3D)**: The folder where VC3D keeps every chunk it streams from a remote volume, so later runs read them from disk; `kit doctor --remote` shows where it is and how much space it has ([`docs/tools/doctor.md`](docs/tools/doctor.md)).

**render (rendering)**: Sampling the CT volume along a traced surface, and at depths around it, to make a surface volume.

**resolution (voxel size)**: The edge length of one voxel, given in micrometers, for example 9.362 µm, 2.4 µm or about 9 µm. Smaller numbers show finer detail.

**resume (scroll2ink)**: Continue an interrupted run from its saved stage records. Completed stages are reused, and changed scientific settings are refused so one run folder does not mix incompatible results.

**reverse-depth map**: An ink map made from the same surface volume with its layers in reverse order. It is the required control for an ink AUC: real ink signal should depend on the true depth order.

**Ringleader**: Our winding labeler: it thins a binary surface prediction (such as m7) in a z-slice to a skeleton, cuts it into pieces and gives every piece its turn number about the umbilicus in one convex solve (phase unwrapping, solved exactly as a minimum-cost flow), alone or for a stack of slices; with a scorer against published hand windings. Code in `scripts/ringleader/`, Apache-2.0 (31 October 2026); v1 is the version frozen for its two tests of 30 October 2026. Model output, not a reading ([page](docs/tools/ringleader.md)).

**review pin**: A review verdict (GO, NO-GO or GO-WITH-NOTES) recorded with the commit it covered, so `kit reviewpin delta` can say whether it still covers a pull request's head ([page](docs/tools/freeze.md)).

**ROC curve**: A plot of true positive rate against false positive rate over all thresholds. AUC is the area under it.

**ROCm**: AMD's GPU computing stack, the counterpart of NVIDIA's CUDA. PyTorch has ROCm builds that run CUDA code through `torch.cuda`; `kit doctor` reports a ROCm card as a warning, because villa's spiral fitting asks for an NVIDIA GPU.

**routine (`kit routines`)**: A recurring, read-only repository check listed in `docs/routines.json`, daily or weekly, that any agent runs at session start with `python3 -m kit routines run --due`, so it does not depend on one account's scheduler. Its results stay in the ignored `work/routines/`.

## S

**S3**: Amazon's object storage service, which hosts the open-data bucket.

**SAM 2**: Meta's Segment Anything Model 2: segments an object in an image or a video from a click, box or mask, and follows it from frame to frame. `scripts/segzoo/segzoo_sam2.py` treats a cube's slices as frames to follow papyrus sheets ([page](docs/tools/segzoo.md)).

**Scroll Lens**: A Hugging Face ZeroGPU Space that runs the organizers' 3D DINO, ink and surface models on a small cube of a public scan, with click search over the embeddings, slice views and a 3D view drawn in the browser, and agent tools (an API and MCP server) ([`docs/tools/scroll-lens.md`](docs/tools/scroll-lens.md)).

**scroll2ink**: `python -m kit scroll2ink`, one command from a public scan and a seed point to a grown, checked, flattened and rendered surface and its ink map with the reverse-depth control, each step a Headless VC3D tool ([`docs/tools/scroll2ink.md`](docs/tools/scroll2ink.md)).

**Scrolls kit**: The grouped release entry for command-line tools maintained in this repository. It links each listed tool to its command, documentation and evidence; standalone products keep their own entries. The public [release registry](docs/releases.json) identifies the group as `scrolls-kit`.

**ScrollSim v2 (scrollsim2)**: `python -m kit.scrollsim2`, a simulator that renders a synthetic rolled, pressed and crushed papyrus scroll at full scale (100 plus windings) block by block, with the exact winding of every voxel and the sheet's center and recto surfaces as truth. Its output is synthetic data, not real CT; it is not yet calibrated against real scrolls ([page](docs/tools/scrollsim2.md)).

**Scroll Text Reader**: Formerly Greek Letter Reader. The `scrolls-letterread` tool proposes Greek letters with LineNet or words with explicitly installed local Tesseract language packs. Both routes record model provenance and controls; neither verifies a reading ([guide](docs/letter-reader.md)).

**Scrolls Starter**: The local browser introduction to the released tools, with a synthetic controls exercise, setup checks and a Scroll Text Reader command builder. Its portable edition opens without Python and leaves setup unchecked. See [starter](docs/tools/starter.md).

**seam (of a spiral fit)**: The angle at which a spiral fit's winding count steps by one as it goes around the roll. A fit may put it anywhere, so a sheet that crosses it is not an error; `kit.seamswitch` allows for it in seam cells of 10 degrees by 250 voxels ([`docs/tools/seamswitch.md`](docs/tools/seamswitch.md)).

**seating (of a surface)**: Whether a traced surface lies on papyrus rather than in the gap between sheets. A seating check can reject misplaced surfaces, but passing it does not by itself rule out a jump to a neighboring sheet.

**sheethug**: `python -m kit.sheethug`, synthetic 3D sheet stacks whose pressed contacts are fused to zero gap, a two-scale 3D sheet net, and the split recall score ([page](docs/tools/sheethug.md)).

**seed (seed point)**: A starting point for tracing a surface. villa's tracer does not hold an explicit seed, so a trace can start on the next winding.

**SegFormer**: A 2D segmentation network with a hierarchical transformer encoder (Mix Transformer, sizes B0 to B5) and a light MLP decoder. Its code and weights are under NVIDIA's non-commercial license.

**segment**: A traced piece of papyrus surface together with its rendered surface volume. Segments are named by id, for example w035 or w045 of PHerc0139.

**Segment Atlas**: The table of `kit tifxyz`'s numbers for every tifxyz mesh on the open-data bucket, one row per mesh, published as the Hugging Face dataset SharpMeow/vesuvius-segment-atlas and refreshed when a new segment appears in the open data (`python -m kit atlas`, [`docs/tools/atlas.md`](docs/tools/atlas.md)).

**segmentation (tracing)**: Finding and tracing the rolled papyrus surface inside a CT volume.

**SHA-256**: A hash function. A file's SHA-256 is checked to prove that downloaded weights or evidence are exactly the published ones.

**sheet fidelity**: How much of the sheet pattern a finer, independent scan shows in a region a cube keeps there: the normalized cross-correlation of the two cubes on one grid after a band-pass to the sheet band, at the best integer shift within a few voxels (`kit.sqfid`). A Measurement of the CT, not of ink or readability ([page](docs/tools/sqrecipe.md)).

**single-mesh layer**: Neuroglancer's layer type `mesh` for one triangle mesh read from a file (`vtk://` ASCII VTK or `obj://`), which can carry a value per vertex that the layer's shader colors. `kit sheetview` writes one with a volume sampled onto a segment ([`docs/tools/sheetview.md`](docs/tools/sheetview.md)).

**sheet switch**: A tracing error in which a mesh jumps from one turn of papyrus to another.

**sheet_plane_weight (sheet-plane penalty)**: An opt-in setting of villa's beam fiber tracer, proposed in villa #2265: each step pays the squared angle between it and the local lasagna sheet plane, so a trace that drifts out of its sheet costs more ([page](docs/tools/fiber-stop-score.md)).

**sidecar (media sidecar)**: The JSON file next to a picture or clip, `NAME.json`, recording its media label, alt text, caption, license, sizes and SHA-256, inputs, and the command and scripts that made it (schema `scrolls-media/1`; [`docs/tools/media.md`](docs/tools/media.md)).

**simfarm (`kit simfarm`)**: ScrollSim datasets at scale: one JSON spec plans many seeded synthetic scenes (fixed and varied scrollsim2 parameters), `run` renders them in parallel or as sharded batch jobs (patches cut with scrollsim2's own block renderer, whole scrolls, or Hard Cases tiles), and `index` and `Patches` give a dataset card and a loader. Synthetic data ([page](docs/tools/simfarm.md)).

**simgan**: `python -m kit.simgan`: a small GAN that repaints ScrollSim Hard Cases tiles with a texture learned from real CT gray values, keeping sheets in place so the exact labels hold; a development tool that has not passed the realism bar ([page](docs/tools/simgan.md)).

**SMT (simultaneous multithreading)**: Two hardware threads sharing one physical core; a 32 vCPU cloud machine can be 16 cores, so a process past the 16th shares a core with another.

**Space (Hugging Face Space)**: A small web app hosted on Hugging Face.

**spent (site)**: A scroll, segment, region, synthetic seed or label set that any earlier test, tuning step, selection, bar setting, training run or viewing has read. It can carry development results only, never a held-out claim ([frozen-test protocol](docs/standards/frozen-test.md#rule-5-keep-spent-seeds-and-truth-out-of-tests)).

**spiral fit**: Fitting one deformed spiral to the whole rolled papyrus of a scroll.

**split rule (windlabel)**: The fixed rule `kit windlabel-box` uses to cut a chain: every step whose grad_mag integral, scaled by 0.765 so one sheet reads about 1, is above 0.95 is cut, so each piece claims only counts the grad_mag agrees with. Digest `c6d2eecbebc2`.

**sqrecipe**: `scripts/sqrecipe/sqrecipe.py` with `kit.sqrecipe` and `kit.sqfid`, which compares two CT acquisitions of one scroll by their sheet fidelity against a finer reference scan in the same 128-voxel regions, with controls that can fail ([page](docs/tools/sqrecipe.md)).

**stage registry (`kit stages`)**: The one list of every option for each stage of reading a scroll (tracer, surface model, lasagna field, flatten, render, 2.5D or 3D ink reader, letter reader and others), with origin, license and maturity; workflows pick from it with `--use STAGE=NAME` or `KIT_STAGE_<STAGE>` instead of hard-coding a tool ([page](docs/tools/stagereg.md)).

**stackcheck**: `kit stackcheck`, which checks a stack of consecutive tifxyz segments of one scroll against its umbilicus from geometry alone.

**stop score (fiber tracer)**: An opt-in early stop for villa's beam fiber tracer, proposed in villa #2377: the trace ends before a step where a weighted sum of fiber presence, direction agreement and a stronger fiber just to the side is above zero ([page](docs/tools/fiber-stop-score.md)).

**SRS-1 (Sim Realism Standard, version 1)**: A fixed way to rate how real simulated CT tiles look: three fresh critics on grouped folds, planted and control gates, the fixed simcritic pass bar, a sample-size rule and a checkable JSON record, scored by `python -m kit.simscore` ([standard](docs/standards/sim-realism.md)).

**SRS-2 (draft)**: The proposed next Sim Realism Standard: SRS-1's critics cross-fitted on whole units (reference slices and same-size runs of simulated tiles), with a stratified permutation p-value in place of the fixed bar, so a perfect simulator fails about alpha of the time; not in force until its preregistered calibration passes review (`python -m kit.simperm`, [page](docs/tools/simperm.md)).

**STREAM triad**: The memory-bandwidth benchmark a = b + s x c over arrays far larger than the caches; [`kit.cpudiag`](docs/tools/cpudiag.md) runs a STREAM-like version to find where adding processes stops adding bandwidth.

**StrokeNet**: A small learned score in this repository for how much a window of an ink map looks like lines of text (`kit strokenet`), with rotation and IAAFT controls ([model card](docs/strokenet.md)).

**submitcheck**: `kit submitcheck`, a preflight of a prize submission folder against the prize page's file rules (tifxyz meshes, image names, Grand Prize `column_NN` names), quoting each rule ([`docs/tools/submitcheck.md`](docs/tools/submitcheck.md)).

**supervision mask (supervision.zarr)**: The region of a segment where its ink labels are trusted. Scores are computed only inside it.

**surface prediction**: A model's voxel-by-voxel prediction of where the papyrus surface is in a CT volume, used to guide tracing.

**surface volume**: A stack of images rendered at depths above and below a traced surface. Ink models read it.

**Swin UNETR**: A U-Net whose encoder is a Swin transformer (attention inside shifted windows), from MONAI. Its input sides must divide by 32.

**synchrotron**: A particle accelerator that produces very bright X-rays, used for the scroll scans.

**synthetic data**: Data made by a program, with a known answer, used to test that a tool works before it runs on real scans.

**split recall**: The share of true sheet centre-line pixels that have a predicted line pixel within 2 px assigned to the same sheet. Plain recall cannot see two touching sheets merged into one line; split recall can. Used by `kit.sheethug` in contact zones.

## T

**termstyle**: The terminal look of every Scrolls command (`kit/termstyle.py`): color, wrapping and a title and closing line on a terminal, plain text everywhere else; `kit live` is its mouse viewer ([page](docs/tools/termstyle.md)).

**Tesseract**: An open-source local OCR engine with separate language packs. The reader can explicitly select an installed pack and records its hash; printed-text accuracy does not establish accuracy on scroll ink maps.

**threshold**: A cut-off value that turns a probability map into a yes or no mask.

**tifxyz**: A surface format of three float32 TIFF images giving the x, y and z position of each grid cell, with -1 for missing cells.

**tile**: One fixed-size square piece of a map or surface volume, processed on its own and then put back together. Inference wrappers log how many tiles they ran; StrokeNet's tile grid pilot scores a map tile by tile.

**timing receipt**: The JSON record [`kit.accelbench`](docs/tools/accelbench.md) writes for a benchmark: the comparison, the control, every timing sample, the machine and the git state. Only a `pass` receipt carries a speedup.

**tool page**: The reference page of one tool in [`docs/tools/`](docs/tools/README.md): what it does, a quick start, its checks and controls, every option with its default, inputs, outputs, failure modes, cost, rules for agents, tests and history, written to [`docs/TOOL-DOCS.md`](docs/TOOL-DOCS.md) and checked against the code by `python -m kit.tooldocs check`. Pages still to be written are listed in `docs/tools/pending.json`.

**touched chunks**: The chunks of a zarr volume that lie within a margin of a segment's surface: the only part of the volume a render or check of that segment reads. `kit tifxyz chunks` lists them with their bytes and can copy only those ([`docs/tools/tifxyz.md`](docs/tools/tifxyz.md)).

**trace (tracer)**: A traced surface, and the program that grows it. villa's tracer grows a surface from a seed.

**training labels**: The labels a model learned from. Scoring a model on its own training labels shows only that the pipeline runs, not that the model generalizes.

**two-density score**: A simple ink score with no network (`kit strokenet --two-density`): for each 48 px label window (about 2.2 mm) of a pooled ink map, z(logit of its ink density) plus 0.25 times z(logit of the ink density of the 128 px window around it), z taken within one map, so it ranks windows of one map and never compares maps. Its one test was on PHerc0500P2 with ink_9um ([model card](docs/strokenet.md#the-two-density-score)). Model output, not a reading.

## U

**U-Net**: A common neural network shape for image segmentation. The Center Finder uses two small U-Nets.

**uint8**: An 8-bit unsigned whole number (0 to 255), the data type of the catalog volumes.

**Umbilici**: The browser app that displays public scroll center lines over CT, credits their sources and provides data links. The plural of umbilicus is umbilici; a center line is geometry, not a reading. See [Umbilici](docs/tools/umbilici.md).

**umbilicus**: The central axis of a roll. In the data it is a fitted center line with one control point per height.

**umbilicus.json**: The umbilicus file name VC3D searches for first, beside its project file and its segment folders (then `estimated_umbilicus.json`), and the one a spiral-fitting dataset folder must hold. Its `metadata` may state `volume_width`, `volume_height` and `volume_slices`, the voxel grid its points are in (all three or none; VC3D refuses a partial set), which VC3D uses to place the points on the volume it has open. `scripts/umbilicus/predict.py --vc3d-name` writes one with the scan's level-0 grid when available ([page](docs/tools/umbilicus.md#use-it-in-vc3d-and-spiral-fitting)).

**Unroll**: The browser viewer that displays traced scroll windings in 3D and virtually unrolls them, with CT and ink layers, close-up views and Ink Bench. The displayed ink layers are model output, not readings. See [Unroll](docs/tools/unroll.md).

**UV (u, v)**: The two coordinates of a point on a surface's own 2D grid, as opposed to its x, y, z position in the scan. The u axis runs along the roll.

## V

**v8in**: A community ink model (`YoussefMoNader/ink-8um-v8in`, released 28 September 2026). It never saw PHerc0139 w045, which makes w045 a held-out test for it.

**VC3D (Volume Cartographer 3D)**: The main application for viewing CT volumes and tracing, rendering and flattening surfaces. It is part of villa.

**VC3D plugin**: A JSON manifest that adds one external tool to VC3D's Plugins menu: the program, its arguments with placeholders for what VC3D has open, and how VC3D loads what it writes. Proposed on villa branch `vc3d-plugins`; this repository's manifests are in [`plugins/`](plugins/README.md).

**VolCodec**: Chase Hendrick's codec for scroll CT chunks, written so in prose (code names: volcodec, volcodec_ng). Its lossless mode codes one 128^3 uint8 chunk by per-chunk fitted prediction and rANS; `kit volcodec` builds and runs it ([`docs/tools/volcodec.md`](docs/tools/volcodec.md)).
**VC3D theme pack**: A Qt style sheet and its icons that restyle stock VC3D from outside, passed with Qt's `-stylesheet` flag; villa removed VC3D's built-in themes before merging its command palette (villa PR [#2688](https://github.com/ScrollPrize/villa/pull/2688), 5 Dec 2026). `kit vc3dtheme` builds and checks them ([`docs/tools/vc3dtheme.md`](docs/tools/vc3dtheme.md)).

**vc_reader**: villa's Python package for reading and writing zarr volumes and tifxyz surfaces and for image transforms, at `vc_reader/src/vc_reader` in villa. Villa PR [#2440](https://github.com/ScrollPrize/villa/pull/2440), the vc_reader takeover (merged 4 Nov 2026 as `baf5e605b`), moved this work out of the `vesuvius` package, which lost `vesuvius.tifxyz`, `vesuvius.image_proc` and `vesuvius.Volume`; `kit villaports` finds what that breaks in a folder of scripts ([`docs/tools/villaports.md`](docs/tools/villaports.md)).

**verso**: The outer back side of a roll, where the fibers run vertically.

**verso guard**: An experimental option of `kit snap`'s band face snap and `kit labelsnap` (`--verso-guard flag|behind`) for a label lying past its band's verso face, as where a sheet meets a void: `flag` abstains such vertices, `behind` takes the band whose recto face faces the label.

**Vesuvius Challenge**: The public competition, with prizes, to read the Herculaneum scrolls from X-ray scans ([scrollprize.org](https://scrollprize.org/)).

**villa**: The official ScrollPrize open-source repository ([ScrollPrize/villa](https://github.com/ScrollPrize/villa)), containing VC3D, ink detection and other tools. This repository plans runs of it and does not reimplement it.

**villaports**: `kit villaports`, which scans a folder of scripts for references to villa's `vesuvius` and `vc_reader` packages and says which break at a villa commit and what replaces each ([`docs/tools/villaports.md`](docs/tools/villaports.md)).

**virtual unwrapping**: Recovering the content of a rolled surface from a 3D scan without opening it.

**VOID (check)**: A check whose control did not differ enough for the check to be able to fail; it counts as neither a pass nor a fail, and a run with one is not a pass.

**volume**: A reconstructed 3D CT image of a scroll or fragment.

**voxel**: A volume element, the 3D version of a pixel. Voxel size is its edge length in micrometers.

## W

**WebGL**: The browser graphics interface used to draw interactive 3D scenes with the graphics processor. Unroll uses it to display traced surfaces and CT views.

**weights**: The learned numbers inside a trained model. Weights are never stored in git here; released weights are downloaded and checked by SHA-256.

**winding (wrap, turn, layer, sheet)**: One turn of papyrus around the roll. The terms are used interchangeably. A winding number counts turns from the center.

**winding coverage**: How many times a slice's traced sheet winds around a point: the summed angle its segments subtend there, divided by a full turn, in wraps. Deep inside the roll it is high; off center it drops. `kit windcheck` computes it from villa's normal grids, and `kit axispolish` moves a center line to where it is highest (the coverage polish) ([page](docs/tools/windcheck.md)). A measurement on model-predicted sheets, not a distance to the true axis.

**winding switch (seam-aware)**: A pair of touching vertices of one traced sheet that a spiral fit puts on different windings, once the fit's seam is allowed for. `python -m kit.seamswitch` counts them per 1000 neighbor pairs; a geometry score of a fit, not a reading ([`docs/tools/seamswitch.md`](docs/tools/seamswitch.md)).

**window and level (CT display)**: Display controls for CT brightness and contrast. Window sets the range of values shown, and level sets its midpoint. Changing them changes the view, not the stored scan values.

**wrap pitch**: The radial distance from one wrap of a scroll to the next. `kit coverage` measures it on the published meshes: along a mesh row that goes more than a full turn around the center line, the radius one turn further on less the radius here ([`docs/tools/coverage.md`](docs/tools/coverage.md)).

## X

**X-ray CT**: See CT.

## Z

**zarr**: A format that stores a large array as many compressed chunks, so a program can read only the part it needs. kit reads zarr with the zarr 3 Python library.
