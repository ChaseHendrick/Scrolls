# streambench: measure a streaming step and check it repeats byte for byte

Measures one step that reads OME-Zarr chunks on demand (time, CPU, memory, network bytes, disk), checks that two runs give the same bytes against a control, lists what a full download would move, and fetches only the chunks along a surface.

| Field | Value |
| --- | --- |
| Id | `streambench` |
| Status | Experimental |
| Kind | kit command |
| Area | Compute and cost |
| Run | `python -m kit streambench measure`, `python -m kit streambench manifest`, `python -m kit streambench compare`, `python -m kit streambench listing`, `python -m kit streambench prefetch`, `python -m kit streambench area`; `from kit import streambench` |
| Code | `kit/streambench.py`, `kit/cli.py` (`build_parser`) |
| Tests | `tests/test_streambench.py` |
| Needs | Python 3.10 or newer, standard library only. Linux for the memory and network numbers of `measure` (elsewhere they are 0 or null); not Windows |
| Runs on | Any CPU. `measure` adds one sampling thread |
| Network | `listing` and `prefetch`: the S3 bucket or server in the URL you give. The other actions: none |
| Writes | `--out FILE` (JSON), which must not exist yet. `prefetch`: the folder given with `--dest`, which must be empty or hold an earlier prefetch of the same level. `measure`: whatever your command writes |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds it (25 December 2026) |
| Checked | 2026-12-25 against commit `284f5ad2` plus the change that adds this tool |

## What it does

Scroll volumes are too large for most local disks, so many tools read a volume's chunks over the network while they run. This tool puts numbers on one such step that someone else can check.

`measure` runs a command and records its wall time, CPU seconds, peak memory, the bytes received and sent on the network, and the size of the folders you name. `manifest` hashes every file of an output folder. `compare` then checks two runs of one plan against a **control**, a third run whose input was changed on purpose. It says PASS only when the two runs are identical and a file of the control has the same name and other content. `listing` adds up the stored bytes of a zarr level from the bucket's listing, which is what a full download would move. `prefetch` fetches only the chunks that a render along a tifxyz surface reads, in parallel, into a sparse local OME-Zarr. `area` gives a surface's area in cm2, so bytes can be given per cm2.

It does not render anything, and identical bytes say nothing about whether an output is right.

## When to use it

- Showing how much of a remote volume a step really reads, against downloading it first.
- Checking that a step is reproducible: two runs give the same bytes, and a changed input changes them.
- Sizing a rented machine from a measured peak of memory and disk.
- Fetching the CT around one surface once, before several local runs over it.

Do not use it:

- To compare outputs that may differ a little, such as sums on different thread counts: `compare` wants identical bytes. For two maps within a tolerance use [verify](verify.md).
- To time a GPU model: use [accelbench](accelbench.md).
- To download a whole folder: use [fetch](fetch.md).

## Quick start

```bash
python -m kit streambench measure --out REC.json --watch OUT_A -- COMMAND ARGS
python -m kit streambench manifest OUT_A --exclude '*.log' --out A.json      # the same for B and C
python -m kit streambench compare A.json B.json --control C.json
python -m kit streambench prefetch SURFACE LEVEL_URL --dest LOCAL.zarr
```

- `COMMAND ARGS`: the step to measure. `OUT_A`: its output folder; repeat `--watch` for caches.
- `A.json`, `B.json`: two runs of the same plan. `C.json`: a run with a changed input, such as a surface moved by one voxel.
- `SURFACE`: a tifxyz folder in level 0 voxels. `LEVEL_URL`: the level's URL, ending in `/0`.

A made-up flat square surface of 400 x 400 voxels in a public PHerc0841 scan, 25 December 2026, cloud container:

```
$ python -m kit streambench prefetch mesh https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHerc0841/volumes/20250821151531-9.366um-1.2m-113keV-masked.zarr/0 --dest loc --out rec.json
{"surface": "mesh", ..., "core_chunks": 16, "halo_chunks": 4, "samples_outside": 0, "chunks": 20, "fetched": 20, "not_stored": 0, "bytes": 41943040, "seconds": 17.924}
```

`compare` worked when its JSON says `"verdict": "PASS"` and the exit code is 0.

## Checks and controls

The repeat check can fail in several ways, each tested: two runs that differ in any byte give FAIL (exit 1). A control identical to run A gives VOID (exit 3), because then the check could not have caught a change. So does a control that only lacks files, as after a crash, a missing control, an empty manifest, one manifest given twice (or a copy of it), and a manifest that names symbolic links, whose targets were not hashed. A file that is no manifest, and a manifest that was edited after it was written, or built with other `--exclude` globs, are refused (exit 2). It cannot tell when you hash one run's folder twice: make the second manifest from a second run.

Two runs of the `prefetch` above into two folders gave the same digest over 29 files. The network bytes of `measure` for the second one (42,607,195 received) are a little more than the 41,943,040 bytes of the chunks, as expected with headers. That is one check on one machine, not a benchmark.

Claim label: None (a measuring tool; each number it records is a measurement of one run on one machine).

## Commands and options

### `python -m kit streambench measure`

```
usage: python -m kit streambench measure [-h] [--out OUT] [--watch WATCH]
                                         [--every EVERY] [--label LABEL]
                                         ...
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--out OUT` | none | write the record here (JSON); must not exist, which is checked before the command runs |
| `--watch WATCH` | none | folder whose size to track (repeat) |
| `--every EVERY` | `1.0` | seconds between samples |
| `--label LABEL` | none | a name for the run in the record |
| `cmd` | none | `--`, then the command |

### `python -m kit streambench manifest`

```
usage: python -m kit streambench manifest [-h] [--exclude EXCLUDE] [--out OUT]
                                          root
```

| Option | Default | Meaning |
| --- | --- | --- |
| `root` | required | the output folder to hash |
| `--exclude EXCLUDE` | none | glob of files to leave out (repeat) |
| `--out OUT` | none | write the JSON here, else print it; must not exist |

### `python -m kit streambench compare`

```
usage: python -m kit streambench compare [-h] [--control CONTROL] [--out OUT]
                                         a b
```

| Option | Default | Meaning |
| --- | --- | --- |
| `a` | required | manifest of run A |
| `b` | required | manifest of run B, the same plan |
| `--control CONTROL` | none | manifest of the run with a changed input |
| `--out OUT` | none | write the verdict here; must not exist |

### `python -m kit streambench listing`

```
usage: python -m kit streambench listing [-h] [--box Z0 Z1 Y0 Y1 X0 X1]
                                         [--max-pages MAX_PAGES] [--out OUT]
                                         url
```

| Option | Default | Meaning |
| --- | --- | --- |
| `url` | required | the level's URL, such as `https://BUCKET.s3.REGION.amazonaws.com/.../volume.zarr/0` |
| `--box Z0 Z1 Y0 Y1 X0 X1` | none | also count the chunks inside this voxel box |
| `--max-pages MAX_PAGES` | none | stop after this many pages of 1,000 objects (`complete` is then false) |
| `--out OUT` | none | write the JSON here; must not exist |

### `python -m kit streambench prefetch`

```
usage: python -m kit streambench prefetch [-h] --dest DEST [--margin MARGIN]
                                          [--workers WORKERS] [--out OUT]
                                          surface url
```

| Option | Default | Meaning |
| --- | --- | --- |
| `surface` | required | tifxyz folder in the level's voxels |
| `url` | required | the URL of level 0, such as `https://.../volume.zarr/0` |
| `--dest DEST` | required | the local OME-Zarr folder to write: empty, or an earlier prefetch of the same level |
| `--margin MARGIN` | `16` | voxels either side of the surface; give at least the number of layers your render takes on each side |
| `--workers WORKERS` | `64` | parallel fetches |
| `--out OUT` | none | write the record here; must not exist |

### `python -m kit streambench area`

```
usage: python -m kit streambench area [-h] --voxel-um VOXEL_UM [--out OUT]
                                      tifxyz
```

| Option | Default | Meaning |
| --- | --- | --- |
| `tifxyz` | required | the tifxyz folder |
| `--voxel-um VOXEL_UM` | required | voxel size in um |
| `--out OUT` | none | write the JSON here; must not exist |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `measure(cmd, watch=(), every=1.0, env=None, cwd=None, stdout=None, stderr=None, label=None)` | record (see Outputs) | `OSError` when the command cannot start, `StreamBenchError` for a bad `every` | Runs the command |
| `manifest(root, exclude=())` | dict | `StreamBenchError` | Links are named, not followed; every call gives a new `id` |
| `compare(a, b, control=None)` | dict with `verdict` | `StreamBenchError` | Takes three manifests |
| `listing(url, ranges=None, get=_get, max_pages=None)` | dict | `StreamBenchError`, `OSError` after 5 tries | Reads metadata only |
| `prefetch(surface, level_url, dest, margin=16, workers=64, get=None, scale_segmentation=1.0)` | record | `StreamBenchError`, `OSError` | Writes the sparse OME-Zarr |
| `surface_chunks(surface, zarray, margin=16, scale_segmentation=1.0)` | (sorted chunk indices, info) | `vc3d_audit.AuditError` | The chunks `prefetch` fetches |
| `tifxyz_area(path, voxel_um)` | dict | `StreamBenchError`, `vc3d_io.IOFormatError` | |
| `grid_area(xs, ys, zs, h, w, mask=None)` | (area, quads) | nothing | Only quads with four valid corners |
| `surface_points(xs, ys, zs, mask=None)` | list of bool | nothing | Which points lie on the surface: the rule under Inputs |
| `ratios(run, baseline, area_cm2=None, items=None, item_name='fiber')` | dict | nothing | A `measure` record against a `listing` record: bytes, disk, and per cm2 |
| `Sampler(pid, watch=(), every=1.0, rss=tree_rss, cgroup=cgroup_memory, size=dir_bytes)` | a sampler | nothing | `start()`, `stop()`, and the peaks as attributes |
| `net_bytes(path='/proc/net/dev')`, `tree_rss(root, proc='/proc')`, `cgroup_memory(root='/sys/fs/cgroup')`, `dir_bytes(path)` | bytes, or None | nothing | The probes |
| `split_s3_url(url)`, `chunk_box(box, chunks)`, `in_chunks(rel, ranges)` | helpers | `StreamBenchError` (the first) | |
| `sha256_file(path)`, `digest_of(files)` | hex string | `OSError` (the first) | |
| `StreamBenchError` | exception | | An input or an output the module refuses |
| `build_parser(p)`, `cmd_streambench(a)`, `main(argv=None)` | parser, exit code, exit code | | The command line |

## Inputs

- `measure`: any command. Watched folders need not exist yet.
- `manifest`: a folder. `compare`: JSON files from `manifest`.
- `listing`: a zarr v2 level on S3 (`https://BUCKET.s3.REGION.amazonaws.com/...` or `s3://...`). The box is in that level's voxels, z y x, end not included.
- `prefetch`: a tifxyz surface in the voxels of level 0, and the URL of a zarr v2 level 0.
- `area`: a tifxyz folder with `x.tif`, `y.tif` and `z.tif`, and the voxel size in um. As in VC3D, a point is no surface where x is -1, where z is 0 or less, or where `mask.tif` is under 255. A point whose y is -1, or that is not finite, is none either. A `mask.tif` may be a whole multiple of the grid's size; at another size it is ignored, as VC3D does, and `mask` says so.

## Outputs

The record of `measure` holds the whole command line, so pass secrets through the environment, not as arguments.

| Field | Type | Meaning |
| --- | --- | --- |
| `exit`, `wall_s` | int, s | the command's exit code and wall time (`measure`) |
| `cpu_user_s`, `cpu_sys_s` | s | CPU time of the command |
| `peak_tree_rss_bytes` | bytes | largest sampled resident memory of the command and its children |
| `peak_cgroup_bytes` | bytes or null | largest sampled memory of the whole container, with its file cache |
| `net_rx_bytes`, `net_tx_bytes` | bytes or null | network bytes during the run, of everything on the machine except loopback |
| `disk`, `disk_peak_total_bytes` | object, bytes | per watched folder `start`, `peak` and `end`; the largest sampled sum |
| `id`, `digest`, `files`, `excluded`, `links` | | `manifest`: a random id; sha256 over the sorted list; size and sha256 per file; files left out; symbolic links, which are not hashed |
| `verdict`, `why`, `diff`, `control_differs` | | `compare` |
| `level_objects`, `level_bytes`, `box_objects`, `box_bytes`, `complete` | | `listing` |
| `chunks`, `fetched`, `not_stored`, `bytes`, `seconds`, `samples_outside` | | `prefetch` |
| `area_cm2`, `area_vox2`, `points_valid`, `quads`, `mask` | | `area`; `mask` is `none`, `applied` or `ignored: ...` |

A watched folder that `measure` cannot read counts as 0 bytes.

`prefetch` also writes `.streambench-prefetch.json` in its folder, with `level_url` and `complete`. A zarr reader sees a chunk that was never fetched as empty, so do not use the folder while `complete` is false.

| Exit code | Meaning |
| --- | --- |
| `0` | done; for `compare`, PASS; for `measure`, the command exited 0 |
| `1` | `compare`: FAIL; `measure`: the command failed (its own code is in the record) |
| `2` | a wrong argument, a refusal or a failed read |
| `3` | `compare`: VOID; `why` says which reason |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `streambench: ErrorName: MESSAGE` on stderr, exit code 2 | A refusal, a missing file or a failed read | The message is one of those below, or the system's own |
| `FILE: already exists; nothing was run` | `--out` names a file that is there | Choose another name |
| `DIR: holds files this command did not write; give an empty folder` | `--dest` is not empty | Choose an empty folder; nothing was changed |
| `DIR: holds a prefetch of another volume (URL); give an empty folder` | `--dest` was filled from another URL | Use one folder per volume |
| `PATH: not a folder` | `--dest` is a file | Choose another name |
| `PATH is not a folder` | `manifest` got a file or a missing path | Give the output folder |
| `measure needs Python's resource module, which Windows does not have; nothing was run` | `measure` on Windows | Use Linux or macOS |
| `measure needs a command after --` | No command | Put it after `--` |
| ``not a manifest of `streambench manifest` `` | `compare` got another file | Give the JSON that `manifest` wrote |
| `every N: give a number of seconds above 0`, `N: give a number above 0` | A time or size that is not a usable number | Fix it |
| `PATH: cannot be read (WHY); no manifest` | A file or folder below the one you named is closed to you | Fix its permissions; a manifest without it could pass by mistake |
| `none of the N chunks along SURFACE is stored under URL: the surface lies in an empty part, or the volume or scale is wrong` | `prefetch` found nothing to fetch | Check both; the folder's marker says `"complete": false` |
| `no chunk under URL: check the URL, which names one level such as .../volume.zarr/0` | `listing` found nothing there | Fix the URL; this is not a volume of 0 bytes |
| `SURFACE: no point lies inside the volume of [Z, Y, X] voxels; is it the right volume and scale?` | The surface belongs to another volume or scale | Nothing was written; check both |
| `not an S3 bucket URL: URL` | `listing` reads S3 listings only | Give the bucket's S3 URL |
| `URL has no .zarray (zarr v2 only)` | Not a zarr v2 level | Give the level's URL, ending in `/0` |
| `URL: does not end in a level's name, such as /0` | The URL ends in `..` or another name that is no plain folder name | Give the level's URL |
| `URL/.zarray: not JSON (...)`, `URL/.zarray: not a JSON object`, `URL/.zarray: shape is not three whole numbers of 0 or more: ...`, `URL/.zarray: chunks is not three whole numbers of 1 or more: ...` or `URL/.zattrs: multiscales does not list levels with a path` | The volume's header has another form than an OME-Zarr v2 volume's | Check the URL |
| `URL/.zarray: dimension_separator 'S' is neither '.' nor '/'` | The level's header would put chunks at an unsafe path; nothing was written | Do not use that volume |
| `URL/.zattrs names a level outside the volume or by an unsafe path: 'NAME'` | The volume's header holds an unsafe path; nothing was written | Do not use that volume |
| `URL: no answer after N attempts` | No try succeeded | Run it again; check the network |
| `PATH: x, y and z grids differ in shape` | A broken tifxyz | Check the files |
| `PATH/mask.tif: expected one sample per pixel, found N`, or another TIFF error naming `mask.tif` | A mask in a form this reader does not take, such as RGB; no area is given, because VC3D might use that mask | Save the mask as one 8-bit channel |
| `PATH: the area is no finite number; a coordinate is far too large` | A point lies so far away that the area overflows | Check the files |
| `manifest of DIR does not match its own digest` | The manifest was edited | Write it again from the folder |
| `manifests built with different --exclude globs cannot be compared` | Different `--exclude` lists | Write all of them with the same globs |

## How it works

1. `measure` reads `/proc/net/dev` and the children's CPU time before and after. While the command runs, a thread samples the resident memory of the command and its children, the container's memory and the size of each watched folder. A peak between two samples is missed.
2. `manifest` hashes each file with sha256, and takes a sha256 over the sorted lines of path, size and hash.
3. `compare` says VOID when A and B are one manifest or one is empty, FAIL when A and B differ, VOID when a manifest names links or the control is missing or has no changed file, else PASS.
4. `listing` pages through ListObjectsV2, 1,000 keys a page, and adds up the sizes, leaving out the zarr headers.
5. `prefetch` finds the chunks within half the surface's point spacing plus one voxel of a point, and those within `--margin` voxels more ([vc3d-audit](vc3d-audit.md) has the rule). It fetches them with up to 5 tries each. A 404 counts as absent only when S3 names the key as missing ([s3retry](s3retry.md)); any other failure stops the run.
6. `area` splits each grid square with four valid corners into two triangles and adds their areas.

## Cost and time

The prefetch above moved 42 MB in 18 s (25 December 2026, cloud container, 64 workers, one new connection per chunk). `listing` needs one request per 1,000 objects: 1.8 s for two pages. `measure` walks every watched folder at each sample, so raise `--every` for folders with many thousands of files.

## For agents

- **Command:** `python -m kit streambench measure --out REC.json --watch OUT -- CMD`, then `manifest` per run and `compare A.json B.json --control C.json --out V.json`.
- **Parse:** `verdict` and `why`; `wall_s`, `net_rx_bytes`, `peak_tree_rss_bytes`, `disk_peak_total_bytes`; for `prefetch`, `fetched`, `not_stored` and `samples_outside`.
- **Rerun:** a second `prefetch` into the same folder is safe and fetches everything again; `--out` needs a new name.
- **Success:** exit 0 and `"verdict": "PASS"`.
- **Not a pass:** VOID; a prefetch folder with `"complete": false`; `samples_outside` above 0, which often means a wrong volume or scale; network bytes on a machine that does other things.
- **Go-ahead:** Nothing.
- **Never:** delete or edit a manifest to make `compare` pass.

## Tests

`python -m unittest tests.test_streambench`: PASS, FAIL and the VOID cases, edited and mismatched manifests, `measure` on a small child process and on a failing one, the memory and network probes on made-up `/proc` files, a two-page listing, `prefetch` with a made-up volume (only chunks along the surface, a folder with somebody else's files, another volume, a failure in the middle, unsafe headers), the area and the exit codes. The tests use no network.

## History

- 2026-12-26: `area` leaves out every point that VC3D leaves out. Before, only -1 marked a hole, so a mesh with a `mask.tif`, or with 0 or NaN in its holes, got a wrong area: about 2 times too large on a made-up mesh whose right half is a hole, more on others, or not a number. Meshes that mark holes with -1 alone keep their area (on top of `6972f9b`).
- 2026-12-25: first public version ([CHANGELOG](../../CHANGELOG.md)).

## Related

- [vc3d-audit](vc3d-audit.md): the rule for which chunks a render reads, and a check that they exist.
- [scrollperf](scrollperf.md): speed of reading and decoding chunks.
- [accelbench](accelbench.md): speed of models on accelerators.
- [zio](zio.md): packs large outputs.
