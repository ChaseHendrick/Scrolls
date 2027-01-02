# ink3dreserve: does a training crop touch the 3D Ink Detection Prize's reserved regions?

Checks crop boxes and dataset manifests against the 3D Ink Detection Prize's reserved regions (the highest-z third of 13 listed volumes, plus every other scan of those scrolls), placing each crop by the open-data volume ids, never by a typed scroll name.

| Field | Value |
| --- | --- |
| Id | `ink3dreserve` |
| Status | Experimental |
| Kind | kit module |
| Area | Planning and prizes |
| Run | `python -m kit.ink3dreserve show`, `check`, `check-manifest`, `build`; library `from kit import ink3dreserve` |
| Code | `kit/ink3dreserve.py`, `kit/data/ink3d-reserved.json` |
| Tests | `tests/test_ink3dreserve.py` |
| Needs | Python 3.9 or newer, standard library only |
| Runs on | Any CPU; a check takes well under a millisecond (12 tests in 0.013 s, measured 2026-12-01 in a cloud container) |
| Network | None (`build` reads a local copy of the open-data `metadata.json`) |
| Writes | Nothing, except `build`, which writes `kit/data/ink3d-reserved.json` (or `--out`) |
| Go-ahead | Not needed |
| Released | Scrolls kit, 3D ink community tools (December 2026) |
| Checked | 2026-12-01 against commit `eeab147` |

## What it does

Sourced fact (https://scrollprize.org/prizes#3d-ink-detection-prize, read 1 Dec 2026): the 3D Ink Detection Prize reserves, for each 8 to 9 um volume listed under the 2027 Grand Prize, "the highest 1/3 of that listed volume's z-voxel range", plus any other scan, at any resolution, of the same physical region. No data from those regions may be used for training in any form, and no model that learned from them may serve as a teacher, an initialisation or a component.

This tool turns that rule into data and checks crops against it. `kit/data/ink3d-reserved.json` holds, for each of the 13 scrolls, the listed volume, its level-0 shape and the reserved z range `[floor(2 Z / 3), Z)` over the whole y and x extent, every other volume of that scroll (reserved whole, since no published transform maps it on 1 Dec 2026), and an index of every volume and scan id in the open-data metadata (133 ids) to its sample. `check` gives one of four verdicts for a box: OK, MARGIN (outside the reserved third but within a safety margin below it), REFUSED, or UNKNOWN.

It fails closed. A crop is placed by the ids in the volume name, long id or store URL you pass, looked up in the open-data index; a scroll name you type is only compared with that answer. A name the index does not know (a copy in your own bucket, a local path, a typo) is UNKNOWN, never OK, so a renamed copy of a reserved volume cannot pass. The OME-Zarr level is read from the store path (`.../2`, `s2`, `-L2`, `_level2`), and a `--level` or voxel size that disagrees with it is refused.

**The bundled list is of 1 December 2026.** Scans and rebuilt volumes published after that day are not in it, so their ids answer UNKNOWN, also for a scroll that is on the list. Rebuild it with `build` before you rely on it. An OK is also only as new as the list of 13 scrolls and volumes written in the code: if the prize page names another scroll or volume later, a region that reads OK here can be reserved, and `build` alone does not add it.

It does not decide what the organizers accept. The margin is advice (default 3.0 mm, one 2.5 mm prize crop plus 0.5 mm, so a crop's footprint and a model's reach past it stay clear of the boundary); `--margin-mm 0` checks the bare rule. It cannot see what a pretrained model or a teacher trained on, which the rule also covers.

## When to use it

- Before you read, cut or train on any CT crop for a 3D ink model you may enter.
- On a dataset manifest before you upload it or train on it.
- After the organizers publish a new scan or transform for one of the 13 scrolls: rebuild the list.

Do not use it:

- to audit a pretrained model, teacher or initialisation: the rule covers them too, and only their training records can answer that;
- as legal advice on the prize terms: read the prize page; this is a convenience check of one clause.

## Quick start

```bash
python -m kit.ink3dreserve show
python -m kit.ink3dreserve check --volume 20250521151220 --box 15000-15256,0-256,0-256
python -m kit.ink3dreserve check --volume s3://my-bucket/stage/a.zarr --box 0-256,0-256,0-256
```

Printed on 1 Dec 2026 (the `show` table cut to two rows):

```text
  PHerc1203  volume 20250820131727  9.362 um  z 18977  reserved z 12651-18977 (59.22 mm)  other volumes reserved whole: 20260319130212 (2.403 um)
  PHerc1447  volume 20250521151220  8.64 um  z 24297  reserved z 16198-24297 (69.98 mm)  other volumes reserved whole: none
OK: z 15000-15256 (level 0) ends 942 voxels below the reserved third of PHerc1447 (from z 16198), outside the 3 mm margin
UNKNOWN: no id in 's3://my-bucket/stage/a.zarr' is in the open-data index (read 2026-12-01); a crop is placed only by the volume it is cut from. Pass the volume id, its long id or its open-data URL, or rebuild the list if the scan is new
```

It worked when the exit code is 0 and the line starts with OK. For a whole training set, write a manifest (see Inputs) and run `check-manifest`; exit 0 means every crop is OK.

## Checks and controls

- **Planted crops on both sides of the boundary** (tests): a box ending at the margin is OK, one voxel further is MARGIN, one reaching the reserved third is REFUSED, and with `--margin-mm 0` the boundary moves to the bare rule.
- **Renamed copies and wrong labels** (tests): other buckets, S3 and local paths with no open-data id are UNKNOWN; a PHerc1447 volume labeled as another scroll is REFUSED; scan ids of a reserved scroll are REFUSED until you name the volume, and segment ids are UNKNOWN.
- **Level from the path** (tests): a level-2 store named by `/2`, `s2`, `-L2` or `_level2` is scaled to level 0 (a box at level-2 z 4,500 is level-0 z 18,000, inside PHerc1447's reserved third); a `--level` or voxel size that disagrees is refused.
- **Build from metadata** (tests): other volumes of a reserved scroll, and samples whose id starts with a reserved scroll's id, are reserved whole; a listed volume missing from the metadata stops the build.

Claim label: Sourced fact (the rule, quoted from the prize page and the open-data metadata of 1 Dec 2026); the margin and the reading of "any other scan" as whole volumes are Interpretation.

## Commands and options

### `python -m kit.ink3dreserve show`

| Option | Default | Meaning |
| --- | --- | --- |
| `--json` | off | print the whole list, index included |
| `--data` | the bundled list | another list file |

### `python -m kit.ink3dreserve check`

```text
usage: python -m kit.ink3dreserve check [-h] --volume VOLUME --box BOX [--scroll SCROLL] [--level LEVEL]
                                        [--voxel-um VOXEL_UM] [--margin-mm MARGIN_MM] [--json] [--data DATA]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--volume` | required | volume id, long id, scan id or store URL the crop is cut from |
| `--box` | required | `Z0-Z1,Y0-Y1,X0-X1`, half-open voxels at the store's level |
| `--scroll` | none | the scroll you believe it is; refused when the index disagrees |
| `--level` | from the path, else 0 | OME-Zarr level of the box |
| `--voxel-um` | none | the crop's voxel size; refused when it does not match the level |
| `--margin-mm` | `3.0` | margin below the reserved third; 0 checks the bare rule |
| `--json` | off | print the verdict as JSON |

### `python -m kit.ink3dreserve check-manifest`

Every crop; prints each crop that is not OK and a count line.

| Option | Default | Meaning |
| --- | --- | --- |
| `manifest` | required | the JSON manifest (see Inputs) |
| `--margin-mm` | `3.0` | as for `check` |
| `--json` | off | print `{"verdicts": [...]}` |

### `python -m kit.ink3dreserve build`

Rebuild the list from a local, gunzipped copy of https://vesuvius-challenge-open-data.s3.amazonaws.com/metadata.json (the file is served gzip-encoded).

| Option | Default | Meaning |
| --- | --- | --- |
| `--metadata` | required | the local metadata.json |
| `--out` | `kit/data/ink3d-reserved.json` | where to write the list |
| `--etag` | none | the file's ETag, recorded as its source |
| `--last-modified` | none | its Last-Modified header, recorded |
| `--read` | none | the date the prize page and metadata were read |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `check(volume, box, scroll=None, level=None, voxel_um=None, margin_mm=3.0, doc=None)` | dict with `verdict`, `reason`, and for listed volumes `z_level0`, `reserved_z`, `margin_vox`, `train_below_z` | nothing for bad names (UNKNOWN instead) | `box` is `((z0, z1), (y0, y1), (x0, x1))` |
| `check_manifest(manifest, margin_mm=3.0, doc=None)` | list of verdicts with `index` | `ReserveError` on an empty manifest | unreadable crops are UNKNOWN |
| `exit_code(verdicts)` | 0, 1 or 2 | | the worst verdict |
| `build(metadata, listed=None, source=None, read=None)` | the list document | `ReserveError` on missing listed volumes or shapes | |
| `norm_scroll(name)` | `PHerc1447` style name | | `PHerc_1447`, `P.Herc. 1447`, `1447` all normalise |
| `level_of(volume)` | the level a store path names, or None | `ReserveError` if it names two | |
| `reserved_z0(z_len)` | first reserved z, `floor(2 z_len / 3)` | `ReserveError` (`bad z length`) | |
| `margin_vox(voxel_um, margin_mm=3.0)` | the margin in level-0 voxels | `ReserveError` (`bad voxel size`, `the margin must be 0 or more`) | exact fractions |
| `parse_box(text)` | `((z0, z1), (y0, y1), (x0, x1))` | `ReserveError` | `Z0-Z1,Y0-Y1,X0-X1` |
| `main(argv=None)` | exit code | | the command line |
| `load(path=None)` | the list | `ReserveError` on a wrong schema or scroll set | cached |

## Inputs

- A volume: the 14-digit volume id (`20250521151220`), the long id (`20250521151220-8.640um-1.2m-116keV-masked.zarr`) or the open-data URL, with the level as its last part when it is not 0.
- A box: half-open voxel ranges at that level.
- A manifest: `{"crops": [{"volume": "...", "z": [z0, z1], "y": [y0, y1], "x": [x0, x1], "level": 0, "scroll": "...", "voxel_um": 8.64}]}`; `level`, `scroll` and `voxel_um` are optional. A bare list of crops works too.

## Outputs

The verdict line, or JSON with `--json` (fields: `verdict`, `reason`, `volume`, `sample`, `level`, `box`, and for a listed volume `z_level0`, `reserved_z`, `margin_vox`, `train_below_z`).

| Exit code | Meaning |
| --- | --- |
| `0` | every crop OK |
| `1` | a crop REFUSED or inside the margin |
| `2` | a crop UNKNOWN, or the input or list unreadable |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `UNKNOWN: no id in ... is in the open-data index` | The name has no open-data id: a private copy, a local path, a new scan | Pass the volume the crop was cut from; for a new scan, rebuild the list |
| `REFUSED: ... is a PHerc1447 id, not PHerc0172` | The scroll you named is not the volume's | Fix the label: the index is right |
| `REFUSED: ... names no volume of it (a scan id)` | A scan id of a reserved scroll | Name the volume the crop is cut from |
| `UNKNOWN: unreadable crop: empty or negative range in ...` | A manifest crop with an empty or negative range | Fix the crop's `z`, `y`, `x` pairs |
| `box ...: want Z0-Z1,Y0-Y1,X0-X1`, `box ...: bad range ...`, `box ...: empty range ...` | `--box` is not three half-open integer ranges | Write it as `Z0-Z1,Y0-Y1,X0-X1` with each end above its start |
| `UNKNOWN: ... names more than one level: [...]` | The path names two levels | Pass the store of one level |
| `manifest has no crops` | An empty manifest | Give a `crops` list |
| `bad voxel size ...`, `the margin must be 0 or more`, `bad z length ...` | A broken list or a negative `--margin-mm` | Rebuild the list; use a margin of 0 or more |
| `metadata has no samples table`, `PHercNNNN: not in metadata`, `PHercNNNN: listed volume ... not in metadata`, `.../...: no usable shape ...`, `id ... belongs to both ... and ...` | `build` was given a file that is not the open-data metadata, or the organizers changed it | Download it again and gunzip it; if a listed volume is gone, the prize page may have changed |
| `...: schema ..., want ink3d-reserved/1`, `...: scrolls differ from the 13 listed volumes`, `...: no open-data id index` | `--data` names an old or edited list | Rebuild it with `build` |
| `REFUSED: --level 0 but the store path names level 2` | The level in the path and the option disagree | Give the level the box is in |

## How it works

`build` reads `samples` in the metadata. For each of the 13 listed volumes (`LISTED`, volume ids from the prize page) it takes the level-0 shape (Z, Y, X) and reserves z from `reserved_z0(Z) = floor(2 Z / 3)` to Z. Every other volume of the scroll, and of any sample whose id starts with the scroll's id, is reserved whole. It also indexes every volume and scan id to its sample (segment ids are left out: a crop is cut from a volume).

`check` finds all 14-digit ids in the volume text, looks them up, and refuses when they name more than one sample. A volume of a scroll outside the 13 is OK. On a listed volume, the box's z end at level 0 (`z1 * 2^level`) is compared with the reserved start and with the margin, `margin_vox = ceil(margin_mm * 1000 / voxel_um)` (`MARGIN_MM` 3.0; 348 voxels at 8.64 um, 321 at 9.362 um).

## Cost and time

Milliseconds per crop on any CPU; the bundled list is 48 KB.

## Results

The bundled list (open-data metadata Last-Modified 1 Dec 2026 09:46:48 GMT): reserved z starts at 13,893 (PHerc0125), 12,651 (0191), 12,944 (0211), 12,581 (0257), 9,888 (0268), 9,829 (0358), 16,198 (0800), 11,328 (0813), 11,280 (0826), 12,651 (1203), 15,498 (1218), 16,198 (1447) and 13,974 (1545). PHerc1203's 2.403 um volume `20260319130212` is reserved whole.

## For agents

- **Command:** `python -m kit.ink3dreserve check-manifest MANIFEST.json --json`
- **Parse:** `verdicts[].verdict` and `reason`; the exit code is the worst verdict.
- **Rerun:** safe; only `build` writes.
- **Success:** exit 0, every verdict OK.
- **Not a pass:** UNKNOWN (the crop could not be placed), or OK from a list older than a new scan of a reserved scroll.
- **Go-ahead:** Nothing.
- **Never:** pass a scroll name in place of the volume; edit the list by hand.

## Tests

`python -m unittest tests.test_ink3dreserve`: the boundary and margin, other scans, renamed copies, label mismatches, level from the path, manifests and exit codes, and `build` on a small metadata document. It does not fetch the live metadata.

## History

- 2027-01-01: the page says how old the bundled list is (on top of `5a03ead`).
- 2026-12-01: first version, built from the open-data metadata of 1 Dec 2026, failing closed on unplaced stores, untrusted labels and levels named only in a path (`460c687`).

## Related

- [ink3dcrop](ink3dcrop.md): scores a 3D ink prediction on one crop; it runs this check when given `--volume`.
- [simink3d](simink3d.md): synthetic 3D ink crops, which touch no scroll at all.
