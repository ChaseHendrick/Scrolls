# vc3d-catalog: links to every public scan, segment and mesh, and checked model downloads

`kit.vc3d_catalog` reads the Vesuvius Challenge open-data catalog and gives HTTPS links to a scroll's scans, surface predictions, segments, meshes and ink labels, ready for VC3D. It also downloads six public ink models and checks every file's hash.

| Field | Value |
| --- | --- |
| Id | `vc3d-catalog` |
| Status | Current |
| Kind | kit module |
| Area | Data and downloads |
| Run | `from kit import vc3d_catalog` |
| Code | `kit/vc3d_catalog.py` |
| Tests | `tests/test_vc3d_catalog.py` |
| Needs | Python 3.10 or newer, standard library only |
| Runs on | Any computer. The first `load` took 1.2 s; the catalog is 76 MB as JSON (measured 2026-12-25, 4-core cloud container) |
| Network | `vesuvius-challenge-open-data.s3.amazonaws.com` for the catalog; `huggingface.co` and `github.com` (and the file stores they redirect to) for models. Anonymous reads only |
| Writes | `load`: `open-data-metadata.json` in the folder you name. `fetch_model` and `download`: the model's files in the folder you name. A file already there with other bytes is refused, never replaced |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds this page (25 December 2026); earlier copies shipped inside the AutoPipeline releases and the vc3d-agent package |
| Checked | 2026-12-25 against commit `c945984` |

## What it does

The challenge publishes one large JSON file that lists every sample's scans, predictions, segments, meshes, ink maps and labels. Finding one mesh in it by hand is slow, and the paths are bucket paths, not links. This module reads the file, keeps a copy for a day, and answers in small tables with HTTPS links that VC3D, a browser or `curl` can open.

It knows about frames. A segment's mesh is published as it was traced and again in the coordinates of other scans; `tifxyz_prefix` gives the one that matches the scan you will render, and skips a set that a newer revision replaced.

`fetch_model` downloads a model of `KNOWN_MODELS`: the challenge team's `ink_9um` (seeds 42 and 43), and the community's Reader v2, Reader V3, `d9v2` and `v8in`. Each file must match a pinned sha256, or for `v8in` the hash in Hugging Face's file list at a pinned commit. It does not run them. A listed model has its own license; read its page before you use it.

It has no command line. It does not check that a link works, that a mesh is right, or that a transform is accurate. The ink maps in the catalog are model output, not readings.

## When to use it

- To get the link of a scan, mesh or label set to give VC3D, [vc3d](vc3d.md)'s `run`, or [fetch](fetch.md).
- To find which scans a segment's mesh is published for.
- To download one of the six models and be sure of its bytes.

Do not use it:

- To search from the command line: `python -m kit find` and `python -m kit labels` ([cli](cli.md)).
- To check a transform between two scans: [vc3d-landmarks](vc3d-landmarks.md).
- To apply a transform with a spline part: [voltransform](voltransform.md).

## Quick start

```python
from kit import vc3d_catalog as catalog
cat = catalog.load("work/catalog")                           # read again after a day
for v in catalog.volumes(cat, "PHerc0139")[:2]:
    print(v["volume"], v["voxel_um"], v.get("url"))
name, prefix = catalog.tifxyz_prefix(cat, "PHerc0139", "w035", frame="20250728140407")
print(name, catalog.url_of(prefix))
```

It printed (2026-12-25):

```
20250728140407 9.362 https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHerc0139/volumes/20250728140407-9.362um-1.2m-113keV-masked.zarr/
20250820105138 2.403 https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHerc0139/volumes/20250820105138-2.403um-0.2m-77keV-masked.zarr/
20260317000000-w035_2026031718 https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHerc0139/segments/20260317000000-w035_2026031718/mesh/20260317000000-on-20250728140407-9.362um-t2.tifxyz/
```

It worked when each line ends in a link. `python3 -m kit fetch PREFIX` then downloads the mesh.

## Checks and controls

- **A wrong name fails.** An unknown sample, a segment name that matches none or several, and a frame that was not published each raise `CatalogError` and list what there is.
- **A wrong file fails.** A model file whose hash differs is kept under a new name ending in `.bad`, never at the path a loader reads. A file with no hash to check is refused before anything is downloaded.
- **Checked against the source.** On 25 December 2026 the pinned hashes of both `ink_9um` seeds, Reader v2 and Reader V3 matched Hugging Face's own lists, and all nine files of `v8in` downloaded and matched. `d9v2` was not downloaded that day.

Claim label: Sourced fact for the links, which are the catalog's own; None for the rest.

## Python API

Below, `cat` is what `load` returns, and `sample` is a name such as `PHerc0139`, in any case.

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `CatalogError` | An exception class | Not applicable | The message says what is wrong |
| `load(cache_dir, refresh=False, max_age=MAX_AGE, opener=None)` | The catalog as a dict | `CatalogError` with no network and no copy; `ValueError` for an answer that is not JSON | Uses the copy in `cache_dir` for a day (`MAX_AGE`, 86,400 s), or an older one when the network fails, without saying so. `refresh=True` asks again |
| `url_of(path)` | The HTTPS link of a bucket path | Nothing | |
| `data_url(entry)` | The link of one data entry, or `None` | Nothing | Follows the entry's own web address when it has one (some 2023 scans are on another host) |
| `samples(cat)` | Rows of `sample`, `type`, `volumes`, `segments` (counts) | Nothing | |
| `volumes(cat, sample)` | One row per scan | `CatalogError` | Fields under Outputs |
| `segments(cat, sample, query=None, limit=100)` | `(rows, count)` | `CatalogError` | `query` is part of a segment's long id; `count` is before `limit` |
| `find_segment(cat, sample, key)` | `(id, entry)` | `CatalogError` unless exactly one matches | By id, long id, suffix, then part of the long id |
| `segment(cat, sample, key)` | One row with `created` and `data`, every published item with its link | `CatalogError` | |
| `tifxyz_prefix(cat, sample, key, frame=None)` | `(long id, bucket prefix)` of the mesh | `CatalogError` | `frame` is a volume id; `None` is the mesh as traced |
| `transforms(cat, sample, from_volume=None)` | Rows of `from`, `to`, `matrix_xyz`, and `revision` and `steps` when given | `CatalogError` | The matrix is the affine part only; a revision 2 step may add a spline |
| `models(cat)` | Rows of the catalog's own models | Nothing | Not the ink models below |
| `volume_for_url(cat, url)` | `(sample, row)` or `None` | Nothing | |
| `volume_by_id(cat, vid)` | `(sample, row)` or `None` | Nothing | |
| `umbilicus_for(cat, volume)` | The link of the scan's center line, or `None` | Nothing | `volume` is a URL, an id or a folder name |
| `hf_files(repo, revision, opener=None)` | `(path, size, (algorithm, hash))` per file | `OSError` | From Hugging Face's list |
| `file_hash(path, algo, chunk=1 << 22)` | Hex digest | `CatalogError` for another algorithm | `sha256`, or `git-sha1`, git's own id of a file |
| `sha256_file(path, chunk=1 << 22)` | Hex digest | `OSError` | |
| `file_url(spec, path)` | Where a model file is downloaded from | `CatalogError` for an unknown host | |
| `download(url, dest, opener=None, chunk=1 << 22, expect_size=None, timeout=600, expect_hash=None)` | `(bytes, headers)` | `CatalogError`; `OSError` | Keeps a file that is already right, refuses one that is not. With no size and no hash given, the bytes are compared with the server's `Content-Length`; a server that sends none leaves nothing to check |
| `fetch_model(name, dest, opener=None, log=print, spec=None)` | The receipt under Outputs | `CatalogError`; `OSError` | Looks at every path and every file already in `dest` before it downloads anything |

## Inputs

- A folder for the catalog's copy, and a sample's name.
- For `fetch_model`, a name in `KNOWN_MODELS` and a folder, new or used. It needs 273 MB for `d9v2`, 138 MB for each of the other four `villa` models, and 334 MB in 9 files for `v8in`.

## Outputs

A row of `volumes`:

| Field | Type | Meaning |
| --- | --- | --- |
| `volume`, `long_id` | str | The scan's id and full name |
| `voxel_um`, `energy_keV` | float | Voxel size in micrometers and beam energy |
| `shape_zyx` | list | Size in voxels |
| `superseded_by`, `license` | str or null | The scan that replaced it; its license |
| `url` | str | The OME-Zarr |
| `vcd3d_url` | str | A lossless, smaller copy, where there is one |
| other names | list | One list per other kind of data, such as `surface_prediction_zarr`, `normal_grids`, `umbilicus`, each item with `url` and, when known, `model` and `level` |

A row of `segments` has `segment`, `long_id`, `suffix`, `size_px`, `original_volume`, `frames` (scans its mesh is published for), `surface_volumes`, `ink_maps` (a count) and `labels_on`.

The receipt of `fetch_model` has `model`, `repo`, `revision`, `resolved_commit` (or null), `dest`, `files` (`path`, `bytes`, `sha256`, `sha256_checked`, true for a pinned file, and `hash_checked`, the algorithm), `engine`, `checkpoint` or null, and `model_dir` or null.

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `cannot fetch https://vesuvius-challenge-open-data.s3.amazonaws.com/metadata.json: ...` | No network and no copy | Check the network |
| `no sample 'NAME'; samples: ...` | Unknown sample | Pick one from the list |
| `N segments of SAMPLE match 'KEY': ...` | None or several match | Give the full long id |
| `LONG_ID has no tifxyz in the frame of volume 'ID'; frames: [...] (or omit frame for the original)` | The mesh is not published for that scan | Pick a listed frame |
| `no model 'NAME'; models: ...` | Not in `KNOWN_MODELS` | Pick one from the list, or pass `spec` |
| `FILE already exists and is not the file URL should give; move it, or name another folder` | Something else has that name; it was not touched | Name another folder |
| `URL: got N bytes, expected M` | A short download; nothing was kept | Run it again |
| `URL: ALGORITHM HASH, expected HASH; the file is set aside at FILE for inspection` | The bytes are not the pinned ones | Do not use the file; the model may have changed upstream |
| `REPO at REVISION: it lists no file to download, or only files left out on purpose` | The repository is empty at that revision, or `exclude` in the `spec` leaves out every file | Check the `spec` |
| `REPO/PATH: no pinned or listed hash to check it against; refusing it` | Nothing to check the file with | Download and check it by hand |
| `refusing file path 'PATH': not a plain relative path`, `refusing file path 'PATH': it leaves DEST` | A file list, or a link in `DEST`, points outside the folder | Do not fetch from that repository |
| `unknown hash 'NAME'` | `file_hash` takes `sha256` or `git-sha1` | Use one of them |
| `REPO: unknown host 'HOST'` | A `spec` with another `host` | Use `huggingface` or `github-release` |

## How it works

The catalog is asked for through [s3retry](s3retry.md), because S3 sometimes answers 404 for a file it holds. A link is the entry's path under its own web address, else under the bucket's. The current mesh of a frame is chosen by [voltransform](voltransform.md): replaced sets are skipped and the highest revision wins. Each download goes to a new `.part` file, is hashed, and is then renamed.

## Cost and time

The first `load` took 1.2 s, and a later one reads the 76 MB copy from disk (2026-12-25, 4-core cloud container). Model downloads depend on the network. Nothing is rented.

## For agents

- **Command:** none; import it in Python as in the Quick start, and print what you need with `json.dumps`.
- **Parse:** `url` of a `volumes` row; the prefix from `tifxyz_prefix`; `checkpoint` or `model_dir` of a receipt.
- **Rerun:** Safe. `load` reads its copy; `fetch_model` hashes what is there and downloads only what is missing.
- **Success:** No exception.
- **Not a pass:** A catalog read with no network, which can be days old; a mesh used with another scan than its frame; a transform used without checking it.
- **Go-ahead:** Nothing for downloads.
- **Never:** Use a `.bad` file; call an ink map from the catalog a reading.

## Tests

`python3 -m unittest tests.test_vc3d_catalog -v`: 28 tests, under a second, on a small made-up catalog and a stand-in network. They cover the copy and its use offline, each lookup, replaced meshes, downloads with right, wrong, short and unlisted files, paths that leave the folder, and files of your own in the folder. None reaches the real servers.

## History

- 2026-12-25: on public `main` (on top of `c945984`), from the AutoPipeline 0.1.12 release. Left out: the list of models that run inside AutoPipeline, and other names for models. Changed: a file with other bytes is refused, where the released copy moved it to one `.bad` name and wrote over what was there; a pinned file already on disk is not downloaded again.

## Related

- [vc3d](vc3d.md): runs VC3D's tools on these links.
- [fetch](fetch.md): downloads a bucket prefix.
- [voltransform](voltransform.md) and [vc3d-landmarks](vc3d-landmarks.md): apply and check the transforms between scans.
- [v8in-run](v8in-run.md): runs the `v8in` model.
