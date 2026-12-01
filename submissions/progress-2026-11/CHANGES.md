# AutoPipeline 0.1.12: revision 2 transforms, safer seeds and downloads, newer stage options

This package follows AutoPipeline 0.1.11 at public commit `22cecae` (branch `submission/progress-2026-10-fix11`). Earlier released branches and tags stay unchanged. Every surface, label and score the pipeline makes is model output, not a reading.

## Why

Three things changed around AutoPipeline in November 2026. The open data re-registered its volumes (revision 2, 16 November 2026) and marked the old per-volume transforms for removal after 31 December 2026. villa's surface growth was found to save a surface lying wholly outside the volume, and report success, when given a seed outside it (fixed upstream in villa PR #2572). And the community published new ink and surface models and villa gained new winding tools, which a plan could not pick by name.

## Revision 2 volume transforms and t2 meshes

The catalog now reads the open data's revision 2 transforms: 14 re-registered volume pairs on 10 scrolls, 13 of them with a thin-plate spline as well as the affine part. A segment's cross-volume mesh is taken from its current (t2) copy, and a superseded t1 mesh is never used, so a t1 and a t2 mesh of the same segment never collide. Points move between scans exactly as villa's `volreg.cores.deformable` reader moves them (identical on all 13 bent files). The lossless vc-delta3d copies of a volume are found too. `python -m kit voltransform` exposes the reader on its own.

## Growth seeds inside the volume

Every wrapper that hands a seed to villa's surface growth checks it first: a seed with any coordinate outside the scan volume (0 to size minus 1 on each axis, in the wrapper's own axis order) is refused with its value, the bounds and the axis order named, with no clamp and no skip. A grown surface whose valid vertices all lie outside the volume fails instead of being accepted. When a wrapper cannot know the volume's shape it records that the check did not run.

## Downloads

Every download from the open-data bucket retries transient network failures and S3's false 404 answers, and reads each attempt in full before using it.

## Where to label next (`suggest`, opt in)

A plan that names `suggest` ends with kit labelsuggest on each accepted surface's forward ink maps: the tiles where the planned ink models are least sure, written as masks VC3D can show, with matched random and agreeing tiles and a pixel-shuffle control beside them. It is a reading order for a person who labels, not a verdict.

## Newer stage options (`python -m kit stages`; all experimental, none a default)

- ink: `label-j-1667` (jo-tud's 3D U-Nets for PHerc1667) and `scan-transfer-9um` (TequilaYuen's ink_9um fine-tune with a scan-transfer augmentation).
- surface: `emiraran-kaggle-ensemble` (a 10-model 3D surface segmentation ensemble).
- spiral: `villa-wgraph-2546` (villa's fiber winding workflow, villa #2546), `villa-pitch-start-2603` (a winding pitch start for villa's spiral fit, open villa #2603), `gilman-tracks-4scrolls` (Jack and Andrew Gilman's spiral-fit input tracks), `villa-main-20261113` and `villa-0332-recipe` (villa's spiral fit at a newer villa pin), and `slicechains` (winding direction from the m7 surface prediction).
- trace: `villa-sheet-tracer-pieces` (villa #2508's sheet tracer with piece points) and `fibrs-afv` (praveenperera's fibrs as the AFV fiber tracer, checked fiber for fiber against Qual's generator).
- winding: `villa-fiber-min-flow` (villa #2216's integer winding solver), a stage of its own.
- pick: `freshmap` (start where the papyrus is not traced yet).
- labelgrid (a stage of its own): how a training label map is shrunk to a coarser grid; strided sampling stays the default, MatchDown and MatchDown-P are opt in.

Each option names who made it, its license and why it is experimental. Community results quoted there are their authors' reports; none was run as a test here.

## Other changes

- A reserved-segments file (segments a checkout keeps out of every score) is compared by physical extent, not only by name, so a reserved region cannot be scored again under another segment's name.
- Port preparation for villa #2440 (the reader cache layout and explicit zarr, tifffile and numcodecs dependencies).
- The compute note in `kit/apbackends.py` gives a local CPU limit of about 17 minutes of estimated work (a cap of at most 30); longer work goes to a larger host. AutoPipeline launches nothing paid itself.

## Checks

The release cut's leak scan passes. Its suite, run from a scratch copy on an Apple Silicon Mac (macOS, Python 3.14), ran 1,460 tests: 1,407 pass, 46 skip for missing optional tools, and 7 fail; the same 7 fail in the source repository on the same Mac (temporary paths seen as /var and /private/var, and a local VC3D build), so they come from that machine, not from this version. Earlier versions were checked in a Linux container. These checks show the steps run and the guards refuse what they should; they are not a test of any trace or ink map, and this version adds no ink-accuracy result.

## Package

Version metadata changes from 0.1.11 to 0.1.12. The Docker image was not rebuilt for this version. This package does not assert a Progress Prize form submission or award.
