# Released tools: every Scrolls kit tool

<!-- generated from docs/releases.json by python -m kit releases render; edit that list, not this page -->

Every command-line tool released in a grouped entry of [`releases.json`](releases.json), one row each by area; each name opens its guide. The README's [Released tools](../README.md#released-tools) section lists the apps, packages and datasets and counts these tools by area. `python -m kit releases check`, which the tests run, fails when this page and the list disagree.

## Scrolls kit

Command-line tools, benchmarks and script folders that run from a clone of this repository. [Guide](tools/cli.md).

### Pipeline and agents

| Tool | What it does |
| --- | --- |
| [drivers: background jobs that cannot die unnoticed](tools/drivers.md) | Runs background jobs that report themselves lost after a kill or reboot, and revives only the restartable ones. |
| [Scan catalog and batch plans](tools/batch.md) | Lists released scan volumes, makes resumable batch plans and watches for new or changed inputs. |
| [Scroll to ink in one command (experimental)](tools/scroll2ink.md) | Experimental: one command from a public scan and a seed point to an ink map with its reverse-depth control, stopping at a failed check. |
| [Swap any stage by name](tools/stagereg.md) | Lists every option for each stage of reading a scroll, with its maker, license and maturity, so a workflow can swap any stage by name. |

### Viewers and apps

| Tool | What it does |
| --- | --- |
| [Offline ink map comparison viewer](tools/view.md) | Builds one offline HTML page to compare ink maps, their differences, labels and the mask. |
| [Terminal look and mouse viewer](tools/termstyle.md) | Gives every kit command and script one styled terminal look, plain for pipes and --json, with a full-screen mouse viewer. |
| [Tool connection instructions](tools/spaceconnect.md) | Writes and checks connection instructions and code examples for the public tools' hosted pages. |
| [vc3dtheme: theme packs for stock VC3D](tools/vc3dtheme.md) | Gives stock VC3D a modern dark, light or high-contrast look from outside, with one launch flag. |
| [volpreview: quick looks at a volume](tools/volpreview.md) | Slices, sweeps, projections and orbits of an OME-Zarr volume to a PNG or GIF, without a viewer. |
| [Volume on a sheet in Neuroglancer](tools/sheetview.md) | Samples a CT or prediction volume on a tifxyz surface and writes a mesh and Neuroglancer view. |
| [Volume overlay links](tools/volumeview.md) | Creates Neuroglancer overlay links from supplied volume metadata. |

### Surfaces and tracing

| Tool | What it does |
| --- | --- |
| [Autocrop: good regions of a spiral fit](tools/autocrop.md) | Keeps the regions of a villa spiral fit most likely on the right winding and writes them as relative windings, with controls. |
| [Bounded surface correction (experimental)](tools/surfacefix.md) | Suggests bounded surface shifts using agreement between maps from two traces and keeps only shifts that pass its controls. |
| [defectbench: synthetic meshes with planted defects and known answers](tools/defectbench.md) | Scores mesh repairs and sheet-switch alarms on meshes whose defects are known. |
| [fiberqa: checks for VC3D fibers](tools/fiberqa.md) | Finds hairpins, retraces, jumps and duplicates in VC3D fibers before they reach training. |
| [freshmap: where a scroll's papyrus is still untraced](tools/freshmap.md) | Maps a scroll's untraced m7 papyrus by band, angle and radius, ranks targets and checks new meshes against it. |
| [Label snap on a finer registered scan](tools/finesnap.md) | Snaps a label traced on a coarse scan onto the recto face seen in a finer, per-site registered scan of the same scroll. |
| [Label snap onto the recto face](tools/labelsnap.md) | Moves a tifxyz surface label along its normals onto the recto face of its papyrus band, with an abstain mask and VC3D review points. |
| [Mesh and cross-scan audit](tools/meshaudit.md) | Checks cross-scan transforms, mesh canvases and rendering depth against public catalog geometry. |
| [Planted defect generator](tools/planted.md) | Plants sheet switches, holes and other defects into synthetic tifxyz surfaces with a known answer, to test checkers against. |
| [Published segment coverage](tools/coverage.md) | Shows the heights and winding angles covered by published meshes and the gaps between them. |
| [Relative winding consistency check](tools/windconsistency.md) | Passes relative winding counts only when every one is an integer and all of them can hold at once. |
| [Relative windings in a box](tools/windlabel-box.md) | Grows chains of sheet crossings around a point and writes villa's relative_windings.json for a spiral fit, with a VC3D plugin. |
| [Scroll center (umbilicus) finder and coverage polish](tools/umbilicus.md) | Finds a scroll's winding center line (umbilicus) in its CT scan with two small U-Nets and writes umbilicus.json for VC3D. |
| [ScrollSim 4.0: crushed and folded scrolls, turn and kollesis truth](tools/scrollsim2.md) | Renders a synthetic scroll of 100 plus windings, round, crushed flat or folded back, with a scan model, optional ink and exact winding truth. |
| [ScrollSim Hard Cases: exact 3D layouts of the hard parts of papyrus CT](tools/hardcases.md) | Exact 3D layouts of folds, contact, crushing, cracks, edges and spiral centers, with a zone map and a CT render you can fit to a real scan. |
| [Segment Atlas](tools/atlas.md) | Measures published segment meshes with the same geometry checks and builds a searchable table. |
| [Segment stack check](tools/stackcheck.md) | Checks a stack of consecutive tifxyz segments against the umbilicus from geometry alone: winding order, spacing, gaps and overlaps. |
| [Segments without VC3D](tools/tifxyz.md) | Reads a tifxyz segment, local or from the open-data bucket, and reports its true area, grid, holes and folds, with numpy and tifffile only. |
| [sheethug: fused-sheet blocks and a split score for pressed sheets](tools/sheethug.md) | Synthetic fused-contact sheet stacks and split recall, a score that sees when a model merges two touching sheets. |
| [Surface overlap and map comparison](tools/overlap.md) | Checks whether traced surfaces cover the same sheet and compares their labels or ink maps with controls. |
| [Touching-sheets benchmark](tools/hopbench.md) | Plants sheet hops at real contacts between PHerc0139's hand-traced windings and measures how often a one-sheet check misses them. |
| [UV overlap gate](tools/uvgate.md) | Checks a flattened sheet's UV triangles for any overlap, with exact arithmetic, plus coverage. |
| [Winding direction from the surface prediction](tools/slicechains.md) | Calls a scroll's winding direction (CW or ACW, the spiral fit's spiral_outward_sense) from its m7 surface prediction, with no labels. |

### Ink maps and models

| Tool | What it does |
| --- | --- |
| [Checkpoint averaging](tools/soup.md) | Averages compatible model checkpoints from one training run and refuses a mixture of different seeds. |
| [Ink map ensemble](tools/ensemble.md) | Combines ink maps of the same surface by weighted score or pixel rank, keeping only pixels predicted by every input. |
| [Mac ink inference and verification scripts](tools/mac-w045.md) | Runs public ink-model checks on a Mac with reverse-depth controls. |
| [ScrollSim 3.1 crop loader and dataset card](tools/simink3dload.md) | Training patches from the ScrollSim 3.1 synthetic 3D ink crops (numpy or PyTorch), test split refused, and a checked dataset card. |
| [ScrollSim 3.1: a 3D ink benchmark](tools/simink3d.md) | Synthetic scroll crops at 256^3 and 9 um with exact voxel ink and sheet truth, a scorer with controls that can fail, and published baseline scores. |
| [v8in ink model runner](tools/v8in-run.md) | Runs the released v8in ink model on layer images, including an optional reduced-precision Mac GPU mode. |

### Scoring and controls

| Tool | What it does |
| --- | --- |
| [3D ink crop scorer](tools/ink3dcrop.md) | Scores a 3D ink prediction on a crop of at most 2.5 mm against published labels, with sheet, shuffled-depth and bleed controls. |
| [3D ink hard-negative check](tools/ink3dhardneg.md) | Turns a public set of judged non-ink look-alikes into 2.5 mm crops and reports a 3D model's false alarms beside its hits on published text. |
| [Acquisition recipe fidelity against a finer reference scan](tools/sqrecipe.md) | Compares two CT acquisitions of one scroll region by region against a finer reference scan; one frozen PASS on PHerc0332, CT against CT. |
| [Controlled benchmark gate](tools/gate.md) | Checks recorded benchmark scores against the declared pass rules and required controls. |
| [Controlled ink AUC scoring](tools/auc.md) | Scores an ink map against labeled ink and background with a reverse-depth control; kit.aucreport adds curves, AP, tiles and a shifted-label null. |
| [finite: refuse speeds, scores and maps taken from NaN or Inf output](tools/finite.md) | Refuses any speed, score or map taken from model output that holds NaN or Inf, and flags fp16 sums that would overflow. |
| [framecheck: is a render in the frame of its mesh and its CT](tools/framecheck.md) | Catches renders made in the wrong frame: wrong scan, voxel size, shift or swapped render. |
| [Ink map agreement check](tools/verify.md) | Checks whether two ink maps of the same input agree while requiring a deliberately different control to fail. |
| [Ink map self-check (neighbor-sheet test)](tools/sheetcheck.md) | Checks without labels whether an ink map reads the traced sheet, comparing it with the same model one and two sheets away. |
| [Ink offset diagnostic (AUC against surface offsets along the normal)](tools/offsetdiag.md) | Measures how much an ink model's AUC changes when a segment's surface moves along its normal, and tests a lasagna sheet-center snap against same-size controls. |
| [Letter-scale ink score](tools/hpscore.md) | Compares an ink map with published labels after removing broad brightness changes, with displaced-label and reverse-depth controls. |
| [readerseen: every public surface Reader V3 trained on, and a site check](tools/readerseen.md) | Says whether a site is in Reader V3's published training data, by public segment id. |
| [Research integrity checks for Vesuvius claims](tools/integrity.md) | Checks a claim before it goes out: controls on the same pixels, held-out status, number sources, preregistration and wording. |
| [Seam-aware winding switches](tools/seamswitch.md) | Counts how often a spiral fit puts touching vertices of one traced sheet on different windings, allowing for the fit's seam. |
| [simcritic: a held-apart judge of how real simulated CT looks](tools/simcritic.md) | Fresh critics try to tell real CT from simulated tiles, with a real-against-real control and views that show what gives the simulation away. |
| [simscore: score simulated CT under the Sim Realism Standard (SRS-1)](tools/simscore.md) | A fixed, checkable way to rate how real a set of simulated scroll CT tiles looks against a public reference, with a calibrated pass bar. |
| [StrokeNet text-likeness score](tools/strokenet.md) | Scores how much a window of an ink map looks like lines of text, with rotation and IAAFT controls, using only NumPy. |
| [Synthetic map controls](tools/phantom.md) | Creates known-answer synthetic inputs for checking ink-map scoring and controls. |
| [Text-row pattern score](tools/rowscore.md) | Measures repeating bands in forward and reverse ink maps as a triage aid, without interpreting text. |

### Letters and titles

| Tool | What it does |
| --- | --- |
| [Greek character language model](tools/greeklm.md) | Builds and scores a character language model from public Greek text for the letter reader. |
| [Greek gap restoration benchmark](tools/greekfill.md) | Hides letters in public Greek text and scores hosted text models against a Kneser-Ney letter model under a frozen rule. |
| [Greek letter classifier and line reader for agents](tools/letterclass.md) | Names Greek capital letters in given boxes on papyrus photographs and reads lines of boxes, as a JSON command and an MCP server. |
| [greekpages: synthetic Greek book-hand pages with exact letter labels](tools/greekpages.md) | Synthetic Greek book-hand pages as ink-probability maps with exact letter labels and pluggable styles, for training letter readers. |
| [Scroll Text Reader](tools/letterread.md) | Proposes Greek capital letters with boxes and confidences on ink maps, drawn labels and photographs, on a CPU, with null and orientation controls. |
| [selflabel: a Greek letter model teaches the letter classifier](tools/selflabel.md) | Tests whether a Greek letter model's corrections teach the letter classifier a scroll's hand. |

### Data and downloads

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
| [volcodec: VolCodec lossless CT chunk codec](tools/volcodec.md) | Compresses CT chunks losslessly to a fraction of zlib's size, with a format check anyone can rerun. |
| [voltransform: move points between scan volumes with the revision 2 transforms](tools/voltransform.md) | Moves points between scan volumes with the organizers' revision 2 transforms and skips superseded data. |

### Training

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

### Planning and prizes

| Tool | What it does |
| --- | --- |
| [3D ink reserved-region checker](tools/ink3dreserve.md) | Says whether a training crop touches the 3D Ink Detection Prize's reserved regions, placing it by open-data volume ids, never by a typed scroll name. |
| [Local setup checker](tools/doctor.md) | Checks the machine and installed tools before a pipeline run. |
| [Pipeline planning and cost estimates](tools/plan.md) | Prints the official pipeline commands for a scroll without running them. |
| [Public prize snapshot](tools/prizes.md) | Lists public prize requirements from a dated local snapshot. |
| [Submission folder check](tools/submitcheck.md) | Checks a submission folder against published file requirements and lists the remaining checks for a person. |

### Compute and cost

| Tool | What it does |
| --- | --- |
| [accelbench: time a faster version only after its output matches](tools/accelbench.md) | Times a faster version of some code only after its output matches the original, with a control. |
| [cpudiag: time a CPU flavor against a container, core by core](tools/cpudiag.md) | Benchmarks a cloud CPU machine against a known one to show why a CPU job runs slower than expected. |
| [hubcall: Hugging Face Hub calls that back off together on a 429](tools/hubcall.md) | Retries Hugging Face Hub calls on 429 and 5xx with one cool-down shared by every process on the machine, and logs who made them. |
| [Hugging Face Jobs ledger importer](tools/hf-rows.md) | Adds finished Hugging Face Jobs to a cost ledger with the cost from Hugging Face's own bill, once per Job, and restricts public ledgers to generic work. |
| [Local run time and cost log](tools/run-local.md) | Runs a local command and records its elapsed time and estimated electricity cost, or adds records of past runs. |
| [Modal ledger row importer](tools/modal-row.md) | Adds a recorded job to a cost ledger once and restricts public ledgers to rows marked generic. |
| [mpsparity: same training result on Apple MPS as on the CPU](tools/mpsparity.md) | Checks that a small torch training gives the same result on Apple's GPU as on the CPU, with controls. |
| [Run time and energy summary](tools/compute.md) | Summarizes machine time from run provenance records, with an optional energy estimate. |
| [runlength cpu: wall time and timeout of a CPU job on a measured flavor](tools/runlength.md) | Estimates how long a CPU job takes on a cloud CPU machine from one task timed in a small container. |
| [ScrollSim 3.2: faster renders and a one-pass no-ink twin](tools/scrollfast.md) | Renders the same ScrollSim bytes faster and makes an inked crop's no-ink twin from the same geometry pass. |

### Records and provenance

| Tool | What it does |
| --- | --- |
| [Experiment ledger](tools/run-ledger.md) | Keeps a run record with a fixed readout rule, status, costs, file fingerprints and checks. |
| [freeze: freeze a run by hash, guard what it loads, keep review pins honest](tools/freeze.md) | Freezes a run by the hashes of the files it executes, guards what it loads, and keeps review verdicts tied to the reviewed code. |
| [Run provenance records](tools/provenance.md) | Records run settings and file fingerprints, then checks the record and its files for changes. |

### Releases and repository

| Tool | What it does |
| --- | --- |
| [mergedriver: git merge drivers for tables, registries and indexes](tools/mergedriver.md) | Stops git from reporting conflicts when two branches each add rows to the same table or index. |
| [Recurring repository checks](tools/routines.md) | Lists and runs the registered recurring repository checks and records their status locally. |
| [Release list and README generator](tools/releases.md) | Keeps the public release list, compact tool inventory and generated README section in step. |
| [Stale repository reference check](tools/stale.md) | Checks live documentation and registries for outdated references and pending work. |
| [Villa port check for your scripts](tools/villaports.md) | Says which references to villa's Python packages in your scripts break at a villa commit, and what replaces each. |
