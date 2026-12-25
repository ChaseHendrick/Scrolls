<a id="ch-compute"></a>

# Compute, Storage and Costs {#ch-compute}

> **Chapter summary.** The economics of reading a scroll are dominated by human time for unwrapping, then by data volume. In 2023 manual segmentation cost "more than $100 per square centimeter"; in 2025 the master plan put a whole scroll at $1 to 5 million with current techniques and set a target of $5,000 or less. By 23 December 2026 the challenge had awarded $2,287,250 in prizes. The public catalog's volumes total about 853 TB uncompressed, but nearly all of them now exist in a compressed copy that is much smaller. Training the tutorial ink model takes about an hour and a half on one H100, and one published attempt on an unread scroll cost $55.70, most of it for a rented machine that stood idle. This chapter collects the published numbers and the arithmetic that follows from them.

## The cost of unwrapping

| Quantity | Value | Source |
|---|---|---|
| Manual segmentation, 2023 | "more than $100 per square centimeter in manual labor" | [VC-GrandPrize] |
| Implied cost for all scrolls at that rate | "hundreds of millions or maybe even billions of dollars" | [VC-GrandPrize] |
| Whole scroll with current techniques (July 2025) | "$1-5 million" | [VC-MasterPlan] |
| Target | "$5000 or below. It might even be possible to fully automate it" | [VC-MasterPlan] |
| Stage Two budget | $5 to 6 million, partly funded (Musk Foundation $2,084,000) | [VC-MasterPlan] |
| Stage Three budget | $4 to 8 million with an efficient beamline protocol; $15 million or more otherwise | [VC-MasterPlan] |
| Spent by October 2023 | "about $500,000 in prizes and operational costs"; about $1.8 million raised in total by then | [VC-RaceIsOn] |
| Prizes awarded to 23 December 2026 | $2,287,250 | [VC-Winners], Chapter 14 |
| Open prize pool on 23 December 2026 | $2,290,000, with $500,000 of it for First Letters, a prize that closed a day later | [VC-Prizes] [Villa-PrizesSource] [VC-FirstLettersClosed] |
| Donations listed on the homepage | about $7.2 million in all (editors' sum); the largest are Nat Friedman $2,750,000 and the Musk Foundation $2,084,000 | [VC-Home] |

The master plan is from July 2025. The challenge has since marked the page as archived: it "reflects the project's plans as originally written" [VC-MasterPlan]. No newer figure for the cost of a whole scroll was found in the sources consulted.

**Arithmetic.** Scrolls are "10cm-20cm wide and up to 15 meters long" [VC-MasterPlan]. A roll 15 m by 20 cm has 30,000 cm2 of surface; at $100 per cm2 manual tracing that is $3 million, consistent with the master plan's $1 to 5 million range. The $5,000 target is about $0.17 per cm2 for the same roll, a reduction of roughly 600 times. *These two figures are the editors' arithmetic from the quoted numbers, not published estimates.*

![Bar chart on a logarithmic scale of published cost figures: manual tracing per square centimeter, cost per scroll with the techniques of 2025, target per scroll, stage budgets and prize totals.](../figures/charts/compute_costs.svg)
*Figure 25.1. Published cost figures for unwrapping and for the program (log scale). Chart by the editors. Data: data/compute_costs.csv from [VC-GrandPrize], [VC-MasterPlan], [VC-RaceIsOn], [VC-Winners] and [VC-Prizes]. License: CC BY 4.0 (this book).*

## Human time limits in prize rules

| Prize | Human input allowed | Compute allowed | Source |
|---|---|---|---|
| First Automated Segmentation (2024) | "Maximum 4 hours of human input" | "48 hours of compute (in any order)" | [VC-Prizes2024] |
| 2027 Grand Prize | "up to 8 documented hours of human annotation / input are tolerated"; the pipeline "should be fully automated" | "Unlimited time, compute, and manual effort may be spent creating generic ML datasets to train ML models" | [VC-Prizes] |
| 3D Ink Detection Prize (deadline 10 January 2027) | none per scroll, apart from an optional umbilicus file: the method "must be applied unchanged to every evaluation scroll" | no limit is stated; at inference the input is one crop of "at most 2.5 mm on each side" | [VC-Prizes] |

## Data volume

Volumes are 8-bit (uint8) in the catalog, so uncompressed bytes equal voxels [VC-Catalog]. On 24 December 2026 the 103 catalog volumes with known shapes (of 104) total about **853 TB** uncompressed; on 15 October it was 811 TB in 70 volumes. The table by voxel size was made on 23 December, when the total was 831 TB. The 19 reconstructions added that evening bring 11.7 TB more at 8.6 µm and 9.9 TB more at 9.4 µm (editors' arithmetic from the array headers in the bucket [VC-Catalog]):

| Voxel size (µm, rounded) | Uncompressed total (TB) |
|---|---|
| about 2.4 | 614.7 |
| about 1.1 | 147.9 |
| 8.6 | 19.0 |
| 9.4 | 18.4 |
| 2.2 | 12.9 |
| 3.24 | 5.8 |
| 7.91 | 5.7 |
| about 8.1 | 5.0 |
| 4.3 | 1.4 |
| 0.55 | 0.5 |
| 45.5 (two overview scans) | less than 0.1 |

Largest samples: PHerc. 139 (181 TB across its volumes), PHerc. Paris 4 (153 TB), PHerc. Paris 3 (123 TB), PHerc. 814 (65 TB) [VC-Catalog].

What is stored is smaller than this. The older copies in the bucket are cut into chunks and leave out chunks that are empty; the newer copies, added since November 2026, are also compressed without loss ([Chapter 23](23-formats.md#ch-formats)). For one volume, PHerc. 139 at 9.362 µm, the editors added up the public file listing on 23 December 2026 [VC-Catalog]:

| PHerc. 139, 9.362 µm, full resolution | Size | Share of the full array |
|---|---|---|
| Full array | 919 GB | 100% |
| Older copy (Zarr 2, empty chunks left out) | 265 GB | 29% |
| Newer copy (Zarr 3 with vc-delta3d) | 88 GB | 10% |

With all its coarser levels the newer copy is 109 GB, which fits on a laptop. *One volume is not a rule: the savings depend on how much of the box is empty and on the papyrus.* The codec's own tests on masked scroll data give 27 percent of the raw size at its default setting [VcDelta3D].

The raw X-ray frames, public since late November 2026, are larger than the volumes made from them. One scan of PHerc. 125 (two helical scans) is 2.8 TB in 5,752 files [VC-RawProjections]; its uncompressed volume is 1.5 TB [VC-Catalog].

![Bar chart of uncompressed catalog volume size in terabytes by voxel size, dominated by 2.4 micrometer volumes at about 615 terabytes.](../figures/charts/storage_by_voxel.svg)
*Figure 25.2. Uncompressed size of catalog volumes by voxel size. Chart by the editors. Data: [VC-Catalog] on 23 December 2026, before the 19 reconstructions of that evening, summed in data/storage_by_voxel.csv; the file data/catalog_volumes.csv still holds the state of 15 October 2026. License: CC BY 4.0 (this book).*

The voxel-scaling rule ([Chapter 7](07-xray.md#ch-xray)) explains the concentration: halving the voxel size multiplies voxels by eight. The August 2025 post on the compressed regions noted that the reconstructed high-resolution volume "for the same region is about 64 times larger than a scan captured at a 2 µm pixel size, and 4,096 times larger than one captured at 8 µm" [VC-CompressedRegions]. The ratios imply a voxel size near 0.5 µm (editors' arithmetic).

Dataset sizes quoted by the challenge:

| Dataset | Size | Source |
|---|---|---|
| Tutorial ink segment (one PHerc. Paris 4 segment, from a Hugging Face bucket) | about 25 GB | [VC-InkTutorial] |
| Full ink-labels dataset | "hundreds of GB" | [VC-InkTutorial] |
| Rendered w035 surface volume (28 slices at 9.362 µm) | about 900 MB | [VC-InkTutorial] |
| spiral-input for PHerc. Paris 4 | "~49.6 GB total" on the datasets page; the spiral tutorial labels the download "Spiral Datasets (~90 GB)" | [VC-Datasets] [VC-SpiralTutorial] |
| 2023 Grand Prize banner volume (zarr) | 77 GB | [VC-Datasets] |
| 2023 Grand Prize banner TIFF stack | 389.9 GB | [VC-Datasets] |
| ATLAS-15k, 14,678 surface patches (community) | 8.6 GB | [ATLAS15k] |
| All curated datasets on Hugging Face together | 3.7 TB in 11.7 million files | [HF-Datasets] |
| Raw output of the winding model for PHerc. Paris 4 | about 39 TB before compression, avoided with the option `--spiral-supervision-only` | [VC-SpiralTutorial] |

## Hosting

The dataset is "hosted for free on the AWS Open Data Program for 2 years" from March 2026 [VC-WeAreCooking], that is until March 2028, in the bucket s3://vesuvius-challenge-open-data/ [VC-Data]. VC3D streams chunks and caches them locally (default `~/.VC3D/remote_cache`), "so only the parts of the scroll your segment touches ever get downloaded" [VC-InkTutorial]. The open-problems document asks that contributions be "cloud-native from the beginning": read chunks directly, run tiled inference, write inspectable outputs, preserve coordinate metadata, and "avoid unnecessary full-volume copies" [VC-OpenProblems2026].

## GPU time

| Task | Time | Hardware | Source |
|---|---|---|---|
| Train the tutorial ink model (the "full 20,000-iteration run" with the tutorial config) | "about an hour and a half" | "a single H100" | [VC-InkTutorial] |
| Inference on a full segment | "on the order of an hour" | one GPU | [VC-InkTutorial] |
| Train the native 3D ink model of the tutorial (20,000 iterations at batch size 8) | "about ten hours" | "an H100" | [VC-InkTutorial] |
| Run that 3D model on the tutorial segment | "about two and a half hours" | "an H100" | [VC-InkTutorial] |
| Train the public 9 µm recipe (78,125 iterations) | "about five hours" | "one H100" | [VC-InkTutorial] |
| Render the w035 surface volume, streaming from S3 | "about five minutes", writing "a ~900 MB Zarr" | (not stated) | [VC-InkTutorial] |
| Autoresearch agents | four agents "working 24/7" | team cluster | [VC-WeAreCooking] |
| Spiral fit | 30,000 steps; the time depends on the height fitted (see below) | an NVIDIA GPU or an Apple-silicon Mac; torch is pinned below 2.13 because later versions "will require _significantly_ more vram" | [VC-SpiralTutorial] |
| Extract surface tracks for the spiral fit, 400 slices of PHerc. Paris 4 | 337 seconds on a CPU, about 4 seconds on a GPU | Core i9 with 8 workers; RTX 4090 | [Villa-2026-12-23] |
| Reconstruct a volume from raw frames: calibrate the geometry of PHerc. 343P | 2 to 5 minutes, once per scan | RTX 5090 | [Villa-VcTomography] |
| Reconstruct one slice of the PHerc. 608 mosaic, 22,207 pixels wide | about 3 minutes | a GB10 machine | [Villa-VcTomography] |

Community work has lowered the bar: spiral fitting on consumer GPUs and on Windows, Apple MPS and CPU; portable GPU kernels for ScrollFiesta on AMD; a single-pass Hecate with "a ~35% speedup"; renderer memory reductions [VC-Winners] [VC-CommunityProjects] [Recent-2026-10-15]. Much of this is now in the main code. The spiral tutorial itself covers Macs [VC-SpiralTutorial], villa has install notes for AMD GPUs, and three changes between 30 October and 25 November 2026 report ink inference about 23 percent faster (#2003), blending 1.55 to 1.62 times faster on a PHerc. 139 test (#2684), and 3D U-Nets 4 to 5 times faster on Apple GPUs (#2634) [Villa-2026-12-23].

Some community methods need no GPU at all. Matt Watts reports that his solver *lattice-unroll* gave winding numbers to a band of 1,500 slices of PHerc. 343 in 18 minutes on a laptop CPU, against about 3 hours on an RTX 4090 for the published chain [LatticeUnroll]. *These are the author's own measurements; the two methods do not produce the same surface.*

## What one attempt cost

Lutfiya Miller and Chris Müller published the bill for a First Letters attempt on PHerc. 826 in August 2026, run on a rented GPU at $0.72 per hour [FirstLight0826]:

| Item | Time | Cost |
|---|---|---|
| Spiral fit of 1,000 slices, 30,000 steps | 30 minutes | $0.36 |
| All spiral fits, including two short trials | about 40 minutes | about $0.50 |
| Flatten, render and ink inference | about 56 minutes | about $0.67 |
| Whole project, with the machine on for about 71 hours | | $55.70 |

The authors claim no letters. Their advice: "stop your pod between sessions", because "nearly all of this project's spend was idle rental time, not compute" [FirstLight0826]. *It is one attempt with the tools of August 2026; a search over many regions and models costs more (editors' note).*

The challenge gave this work a $1,000 progress prize [VC-Winners].

## Scanning throughput

On BM18, "tetra-, hexa-, and octa-helical acquisitions" allow scanning "a large scroll at 9.2 µm pixel size in under two hours", more than halving earlier scan times; "more than thirty scrolls have been scanned under varied setups" (July 2025) [VC-MasterPlan]. Twenty scrolls were scanned in one April 2025 week at Diamond [VC-ScanningAtScale]. The master plan expects scanning and reading the remaining 300 scrolls to take "2-3 years", depending on "the maximum speed of scanning with a protocol that also maximizes ink signal" [VC-MasterPlan]. On 23 December 2026 the catalog lists 84 scans of 60 samples, the newest from the first week of December 2026 [VC-Catalog]; [Chapter 8](08-scans.md#ch-scans) gives recorded scan times. Beam-time prices are not published in the sources consulted.

## Practical guidance for contributors

Drawn from the tutorials and the figures above:

1. Start with one segment (about 25 GB) before syncing a whole scroll [VC-InkTutorial].
2. Stream volumes from the public S3 bucket, which "is read anonymously, no AWS account needed", instead of downloading whole volumes [VC-InkTutorial].
3. "If you run out of GPU memory, reduce `batch_size` to 1, or reduce the `patch_size` to `[64, 128, 128]`" [VC-InkTutorial].
4. The tutorial's first-letters workflow uses the ~9 µm `ink_9um` models [VC-InkTutorial]. Data at 9.4 µm is smaller than 2.4 µm data by about (2.4/9.4)^3, roughly 1/60 (editors' arithmetic).
5. Where your tools can read it, use the compressed copy of a volume, whose name ends in `.vcd3d.zarr`. It needs about a third of the download in the example above.
6. Fit a short range first. For the spiral fit "a ~1,000-slice range is a good first run on a smaller GPU" [VC-SpiralTutorial].
7. Switch rented machines off between sessions [FirstLight0826].
