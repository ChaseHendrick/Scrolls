# vcobjread: read VC3D project files without VC3D

Opens VC3D's project files (`.vcobj`, villa's `vc_object_store`, one SQLite database) in plain Python, lists and counts what they hold, and writes their fibers as VC3D fiber JSON; one file, standard library only.

| Field | Value |
| --- | --- |
| Id | `vcobjread` |
| Status | Experimental |
| Kind | script |
| Area | Data and downloads |
| Run | `python3 scripts/vcobjread/vcobjread.py info`, `python3 scripts/vcobjread/vcobjread.py list`, `python3 scripts/vcobjread/vcobjread.py stats`, `python3 scripts/vcobjread/vcobjread.py export` |
| Code | `scripts/vcobjread/vcobjread.py` |
| Tests | `tests/test_vcobjread.py` |
| Needs | Python 3.10 or newer, standard library only. Only a geometry stored as a zstd delta needs more: Python 3.14, or the `zstandard` package. A plain `.vcobj` file of store schema 16, 17, 21 or 22 |
| Runs on | Any CPU. Time on a real store: not measured |
| Network | None |
| Writes | `export`: one JSON file per fiber and `export.sha256` in the `--out` folder. The other commands print only. Nothing is written to the store or beside it |
| Go-ahead | Not needed |
| Released | Public `main` since 2027-01-01 |
| Checked | 2027-01-01 against commit `6f97f6f` |

## What it does

VC3D keeps a project's fibers and surfaces in a `.vcobj` file. That file is one SQLite database, written by villa's package `vc_object_store`. This script reads it on a machine without VC3D. It lists and counts the objects, and it writes the fibers as VC3D fiber JSON, version 4.

The reference for the format is villa's own package, [`vc_object_store`](https://github.com/ScrollPrize/villa/tree/main/vc_object_store) in ScrollPrize/villa. Use that when you can build it. This script is for a look or an export on a machine without it.

**This published version was never run on a real store.** It is tested on small made-up stores only, so its status is Experimental. An earlier private version was compared with real files; see Checks and controls.

Only fibers are exported. Surfaces, patches and other kinds are listed and counted, not exported. A fiber is a traced curve in the scan. It says nothing about ink or text.

### What it refuses

It stops with one line on stderr and exit code 2 when the file is:

- a store of any schema other than **16, 17, 21 or 22** (18, 19 and 20 are refused too, and so is every newer one);
- a packed container (it starts with `VCOBJPK2`) or a directory store (shards or collections);
- a store with a write-ahead log (`-wal`) that is not empty, or a live rollback journal (`-journal`), beside it: the newest changes are not in the main file yet. Close VC3D, or make a complete copy with `sqlite3 STORE ".backup COPY"`, and read the copy;
- a store that requires a feature this script does not know (`info` still lists them; `--allow-unknown-features` tries anyway);
- a file that is not an SQLite database, or an SQLite database that is not a `vc_object_store`;
- a file that changes while it is read.

It does not export a single object that it cannot decode with every check passing. Such an object has a chunk, metadata bucket, delta or manifest whose SHA-256 is wrong or missing, an array layout or type the script does not know (tiled surface arrays among them), or a shape that does not fit its data. The other fibers are still written, each failure gets a line on stderr, and the exit code is 1.

### Which schemas

The schema is the format's version number, in SQLite's `PRAGMA user_version`. It changed several times in a few weeks:

| Schema | In villa's `main` | This script |
| --- | --- | --- |
| 16 | 26 October 2026, pull request [#2316](https://github.com/ScrollPrize/villa/pull/2316) | read |
| 17 | 29 October 2026, pull request [#2358](https://github.com/ScrollPrize/villa/pull/2358) | read |
| 18, 19, 20 | `main` wrote 20 from 6 November 2026, pull request [#2462](https://github.com/ScrollPrize/villa/pull/2462); its source names 18 and 19 as steps on the way | refused |
| 21 | 12 November 2026, pull request [#2491](https://github.com/ScrollPrize/villa/pull/2491) | read |
| 22 | 14 November 2026, pull request [#2546](https://github.com/ScrollPrize/villa/pull/2546) | read |

Villa's `main` still wrote schema 22 on 31 December 2026 (commit `9ee16ebe`, `kSchemaVersion` in `vc_object_store/src/internal/Database.hpp`). A newer schema is refused until someone reads what changed and adds it, so this script needs upkeep. Villa's `vc_object_convert` turns schema 16 to 21 into 22.

## When to use it

- To see what a `.vcobj` file holds (kinds, authors, days, states, point counts) on a machine without VC3D.
- To get its fibers as JSON files for a script of your own.

Do not use it:

- When you can build villa's `vc_object_store`. That is the reference: use its Python package, `vc_object_export` or `vc_object_convert`.
- For surfaces, patches, packed containers or directory stores: use villa's package.
- To write or repair a store. This script only reads.
- To move fibers from one store to another: use villa's package. This export can bring back links villa would leave out, and turns rejected links into pending ones.
- For the fibers of the public AFV data sets: see [fibers](fibers.md).

## Quick start

From a clone of this repository, make a small store of made-up fibers with the tests' own builder, then read it:

```bash
python3 - <<'EOF'
from tests.test_vcobjread import Store, pts
s = Store("demo.vcobj", 22)
a = s.fiber("one", pts(4), filename="one.json")
b = s.fiber("two", pts(3, 9), filename="two.json")
s.fiber("three", pts(2, 20), state=1)
s.branch(a, b, 1, 2)
s.close()
EOF
python3 scripts/vcobjread/vcobjread.py stats demo.vcobj
python3 scripts/vcobjread/vcobjread.py export demo.vcobj --out fibers --by-name
```

It printed (made-up data, 2027-01-01, the `stats` part shortened):

```text
schema_version: 22
objects: 3
by_kind: {"fiber": 3}
by_state: {"active": 2, "retired": 1}
edge_kinds: {"fiber_branch": 1}
problems: 0

exported 2 fibers to fibers; 0 failed; 1 retired or deleted left out
```

It worked when the last line says `0 failed` and the exit code is 0. `fibers/` then holds `one.json`, `two.json` and `export.sha256`. For your own file, put its path in place of `demo.vcobj` and run `info` first.

## Checks and controls

- **Every hash is checked.** A chunk, metadata bucket, delta or manifest that fails its SHA-256 stops that object. The tests change one bit of a chunk and the export of that fiber must fail, while the other fiber is still written.
- **Made-up stores.** The tests build stores in the layouts of schema 16, 17, 21 and 22. They compare the exported points, annotations, tags and branches with what was put in. They also check that an unknown schema, files that are not stores and hostile names are refused or contained, and that the source file is byte-identical afterwards. The tests' stores hold only the tables and columns this script reads; villa's own code did not write them.
- **Real files, earlier private version only.** An earlier private version of this reader was compared with fiber JSON files that had been uploaded separately. On one schema 16 store, control points, point annotations and line points were exactly equal for 576 of 576 files. Other fields differed in a few, and branch lists were equal for 572. On one store rebuilt for schema 17, 242 of 253 were equal. The other 11 had a different number of points, most likely because the rebuild kept only the later, edited geometry. Both comparisons used the earliest stored geometry, as `--first` does.
- **Not checked.** This published version has not been run on a real store. There is no comparison with exported JSON files for schema 21 or 22. Edges are read from villa's source and documents, and the code for branches, coordinates, names and record fields is newer than the comparison above. It follows villa's source and was not compared with a file villa wrote.

On your own store, run `info` and require `"quick_check": "ok"`. Then open one exported fiber in VC3D, or compare it with villa's own export, before you rely on the rest.

Claim label: Sourced fact for the format (villa's source, commit `9ee16ebe`). The comparison counts are measurements of an earlier version, not of this file.

## Commands and options

### `vcobjread.py info`

```text
usage: vcobjread.py info [-h] store
```

| Option | Default | Meaning |
| --- | --- | --- |
| `store` | required | the `.vcobj` file. Prints schema version, SQLite's integrity check, and object and edge counts, as JSON |

### `vcobjread.py list`

```text
usage: vcobjread.py list [-h] [--kind KIND] [--json]
                         [--allow-unknown-features]
                         store
```

| Option | Default | Meaning |
| --- | --- | --- |
| `store` | required | the `.vcobj` file. Prints one row per object, without coordinates |
| `--kind` | none | only this kind, such as `fiber` |
| `--json` | off | all fields as JSON instead of a tab-separated table |
| `--allow-unknown-features` | off | try a store that requires features this script does not know |

### `vcobjread.py stats`

```text
usage: vcobjread.py stats [-h] [--json] [--allow-unknown-features] store
```

| Option | Default | Meaning |
| --- | --- | --- |
| `store` | required | the `.vcobj` file. Prints counts by kind, author, state, day, revisions, tags and volume |
| `--json` | off | as JSON |
| `--allow-unknown-features` | off | try a store that requires features this script does not know |

### `vcobjread.py export`

```text
usage: vcobjread.py export [-h] --out OUT [--ids IDS] [--first] [--by-name]
                           [--overwrite] [--allow-unknown-features]
                           store
```

| Option | Default | Meaning |
| --- | --- | --- |
| `store` | required | the `.vcobj` file. Writes each active fiber as one fiber JSON file, version 4 |
| `--out` | required | output folder, made if missing |
| `--ids` | none | a text file with one object UUID per line: only these objects. Retired ones can be named here. Without it, every active fiber |
| `--first` | off | the earliest geometry the store still holds, instead of the current one, for both ends of a branch. Tags, names, the list of branches and their directions stay current |
| `--by-name` | off | name each file by its stored file name when that is a plain, unused name; otherwise by UUID |
| `--overwrite` | off | replace existing files. Without it nothing that exists is touched |
| `--allow-unknown-features` | off | try a store that requires features this script does not know, at your own risk |

## Inputs

- **Store:** one plain `.vcobj` file: SQLite, application id `0x56434f42`, schema 16, 17, 21 or 22. It is opened read only and immutable, so work on a finished copy, not on a file VC3D has open.
- **`--ids` file:** UTF-8 text, one UUID per line. The first column of a tab or comma separated file works too. Empty lines and lines that start with `#` are skipped.
- **Coordinates:** x, y, z as stored: voxels of the named volume times its `scale_factor`. Nothing is rescaled. Both values are in the `coordinates` field of each exported file, and are null when the store does not say.

## Outputs

`info` prints one JSON object:

| Field | Type | Meaning |
| --- | --- | --- |
| `path`, `bytes` | string, int | the file and its size |
| `schema_version` | int | 16, 17, 21 or 22 |
| `quick_check` | string | SQLite's integrity check; `ok` is good |
| `kinds`, `edge_kinds` | object | count per kind of object and of edge |
| `geometry_revisions`, `delta_revisions` | int | stored past geometries, and how many are deltas |
| `commit_sequence`, `history_enabled` | int, bool | schema 21 and 22 only: villa's commit counter, and whether the store keeps history |
| `required_features`, `unknown_required_features` | list | schema 21 and 22 only: what the store requires, and what of that this script does not know |

`list` prints one row per object. The table has the columns `uuid`, `kind`, `name`, `created_by`, `created_at`, `started_at`, `state`, `revisions`, `control_points`, `line_points`, `geometry_hash` (first 16 digits) and `problem`. `--json` adds `changed_at`, `filename` and `tags` (a count), and gives the whole hash. `problem` says why an object's metadata or manifest could not be read.

`stats` prints `schema_version`, `objects`, `by_kind`, `by_author`, `by_state`, `created_by_day`, `started_by_day`, `revisions`, `imported_from_file`, `edge_kinds`, `tags`, `by_volume` and `problems`.

`export` writes into `--out`:

| File | What it is |
| --- | --- |
| `UUID.json` (or the stored name with `--by-name`) | one fiber, `"type": "vc3d_fiber"`, `"version": 4`; its fields are below |
| `export.sha256` | the SHA-256 of each file written |

Each fiber file has the fields that villa's own export writes (`vc_object_store/src/formats/FiberJson.cpp`):

| Field | Type | Meaning |
| --- | --- | --- |
| `type`, `version` | string, int | `vc3d_fiber`, 4 |
| `uuid`, `name`, `tags` | string, string, list | the object's identity, current name and tags |
| `filename` | string | the name of this file |
| `coordinates` | object | `volume_uuid` and `scale_factor` (stored units per voxel of that volume), each null when unknown |
| `coordinate_binding` | any | only when the object has one; as stored |
| `control_points` | list of objects | `position` (x, y, z) and the point's annotations |
| `line_points` | list | positions, or objects like those above when any line point has an annotation |
| `control_point_ids` | list of int | the lasting id of each control point, in the same order |
| `width`, `width_gap_fraction`, `optimization_mode`, `hv_classification` | float, float, string, object | the fiber's current record. `optimization_mode` is absent when empty |
| `branches`, `adjacent_branches` | list of objects | links to other fibers, see below |
| other fields | any | what the imported file held, as stored |

Each branch has `edge_uuid`, `target_uuid`, `branch_file` (the other fiber's file in this export), `control_point_index` and `branch_control_point_index` (rows in `control_points`), a position and a direction for both ends, and `pending`. `pending` is true unless the link is approved. `auto` is there, and true, only on an automatic link that nobody has reviewed.

What the export does not carry, as villa's own fiber JSON does not:

- the approval of the fiber itself, and who made, changed or approved it and when (`list` shows the author and the times);
- a rejected link's state: it is `pending`, like a link nobody has looked at;
- a link's own author, times, tags and other metadata;
- past geometries, object versions and the store's history.

The imported file's original name is not in the JSON unless `--by-name` used it. `list --json` shows it.

Where this export differs from villa's:

- Villa leaves out a link that the store keeps only as a past observation, because one of its points changed since. This script does not check that, and writes the link with the point's position today.
- Villa stops when a linked control point or a direction is missing. This script writes null there. Villa's import refuses such a file.
- With `--ids`, a linked fiber may be missing from the output folder. `branch_file` then names a file that is not there, and villa's import needs that fiber in its store already.

| Exit code | Meaning |
| --- | --- |
| `0` | Done. For `info`, the integrity check said `ok` |
| `1` | Some fibers were not exported (one line each on stderr), or `info` found a damaged database |
| `2` | Refused or unreadable (`vcobjread: MESSAGE` on stderr), or a usage error |

What the values do not say:

- `created_at` is when the object entered this store file. An import or a rebuild resets it. `started_at`, where present, is VC3D's own start time.
- A branch end whose control point cannot be found gets a null index, and the position stored with the link, if there is one. This also happens when the other fiber cannot be decoded.

## Failure modes

A message about one object comes after its UUID on stderr, and the other fibers are still written. The rest come after `vcobjread:` and stop the run.

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `STORE is a directory: a sharded or collection store, which this reader does not resolve; use villa's vc_object_export or its Python package` | A directory store | Use villa's package |
| `STORE is not a file` | The path is wrong | Check the path |
| `STORE is a packed container (VCOBJPK2); use villa's vc_object_export or its Python package` | A packed store | Use villa's package |
| `STORE is not an SQLite file, so not a plain .vcobj store` | Another kind of file, or an empty one | Check the file |
| `STORE is an SQLite file but not a vc_object_store (application id ID, not 0x56434f42)` | Another program's database | Check the file |
| `STORE has store schema N; this reader knows only 16, 17, 21, 22. Use villa's own package, or vc_object_convert` | A schema this script does not know | Convert a copy with villa's `vc_object_convert`, or use villa's package |
| `STORE says schema N but lacks TABLES` | The tables do not match the schema number | Read it with villa's package. Do not change the number by hand |
| `STORE says schema N in its header and M in its store manifest` | The number was changed by hand, or the file is damaged | Use an untouched copy |
| `STORE has a write-ahead log beside it (NAME), so its latest changes may not be in the file yet. Close VC3D, or make a complete copy with: sqlite3 STORE ".backup COPY" and read the copy` | VC3D has it open, or did not close it cleanly | Do what the message says |
| `STORE has a rollback journal beside it (NAME): a write is running or was cut off. Let VC3D finish or repair it first` | A write is not finished | Open and close it in VC3D, then read it |
| `STORE changed while it was read; discard this output and run again on a finished copy` | Something wrote to the store during the run | Delete the output, copy the store, run again |
| `the store requires features this reader does not know (NAMES); use villa's own package, or pass --allow-unknown-features to try, at your own risk` | A store with a newer or optional feature | Use villa's package |
| `note: this store is in write-ahead mode and no log lies beside it. If it was copied while VC3D had it open, the newest changes may be missing.` | A note, not an error: the run goes on | Make sure the copy was taken with VC3D closed |
| `DIR already holds an export (export.sha256); use an empty folder or pass --overwrite` | An earlier export is there | Use another folder, or `--overwrite` |
| `PATH exists; pass --overwrite to replace it` | A file of that name is there | Use another folder, or `--overwrite` |
| `PATH line N: TEXT is not a UUID` | A bad line in the `--ids` file | Fix the line |
| `not in the store` | A UUID from `--ids` is not there | Check it with `list` |
| `kind KIND is not exported, only fiber` | `--ids` names another kind of object | Use villa's package for it |
| `the output file would replace the store itself` | `--out` is the store's own folder and the names meet | Use another folder |
| `the hash list would replace the store itself` | The store is named `export.sha256` in the output folder | Use another folder |
| `SQLite: MESSAGE` or `file: MESSAGE` | SQLite or the system could not read or write a file | Read the message; copy the store again |
| `malformed data (TYPE: MESSAGE)` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `WHAT is not a JSON object` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `object metadata: source is not a JSON object` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `the object has no geometry` | The object holds no points | Nothing to export |
| `the store keeps no history, so the first revision is gone` | `--first` on a store without history | Leave out `--first` |
| `the geometry is a KIND, not a fiber` | The object uses a layout this script does not read | Read it with villa's package |
| `geometry revision UUID not found` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `geometry: the revision belongs to another object` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `geometry: corrupt current manifest` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `geometry: corrupt revision manifest` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `geometry: corrupt base manifest` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `geometry: corrupt current chunk` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `a manifest names VALUE, which is not a SHA-256` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `payload HASH is missing` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `payload HASH fails its SHA-256` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `N control point ids for M control points` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `annotation has N bytes, manifest says M` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `array NAME has an unsupported layout (KEYS)` | The object uses a layout this script does not read | Read it with villa's package |
| `array NAME has unsupported dtype TYPE` | The object uses a layout this script does not read | Read it with villa's package |
| `array NAME has shape SHAPE, not N by 3` | The object uses a layout this script does not read | Read it with villa's package |
| `array NAME has N bytes, but its manifest says M bytes and shape SHAPE` | The file is damaged or half copied | Copy the store again, or read it with villa's package |
| `a zstd geometry delta needs Python 3.14 or the zstandard package` | The geometry is a zstd delta | `pip install zstandard`, or use Python 3.14 |
| `geometry delta: zstd cannot read it (MESSAGE)` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: unpacked size N is out of range` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: unsupported codec NAME` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: missing payload` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: corrupt payload` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: corrupt decoded payload` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: trailing payload` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: truncated integer` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: invalid integer` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: truncated run` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: corrupt or unsupported revision manifest` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: replayed chunk does not match the manifest` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: cyclic or missing parent` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: invalid parent` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: parent hash mismatch` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: parent chunk mismatch` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: result chunk mismatch` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: original bytes mismatch` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |
| `geometry delta: the materialized manifest disagrees with its delta` | A stored delta does not fit its parent or its hash: damage, or a layout this script does not read | Copy the store again, or read it with villa's package |

## How it works

1. Check the file's first bytes, then its side files, then open it with SQLite's `mode=ro` and `immutable=1`. Check the application id, the schema number and that the tables of that schema are there. At the end, check that the file's size and time did not change.
2. Find the geometry. Schema 16 and 17 keep it in `geometry_heads` and `geometry_revisions`, where a revision is a full manifest or a delta on its parent (XOR runs, raw or zstd). Schema 21 and 22 keep the current manifest on the `objects` row, checked by `data_checksum`.
3. Read each array as a list of chunks named by their SHA-256. An edited chunk may be stored apart, in `geometry_current_chunks`, or only as a delta; then it is rebuilt from the revision the object points to. Check every chunk, metadata bucket and delta against its hash before use. A delta may unpack to at most `MAX_DELTA`, 1 GiB.
4. Join points with their annotations, and edges of kind `fiber_branch` (code 5 in schema 22) with the row and position of their control point in the same geometry. Schema 22 lets most edge columns be absent; then the branch end has null values.
5. Write the JSON files, then `export.sha256`.

For a past revision stored as a delta that also has a ready-made full manifest, only the chunks the delta names are compared with that manifest. Every chunk is still checked against its own hash.

Known required features (`KNOWN_FEATURES`): `direct-geometry-v1`, `binary-sha256-v1`, `direct-endpoint-keys-v1`, `object-state-v1`, `binary-uuid-v1`. Villa's source at `9ee16ebe` names three more, for collections, shards and bulk imports: `collection-v1`, `uuid-hash-routing-v1` and `immutable-initial-v1`. A store that requires one of these is refused.

### Safety

- The store is opened read only and immutable. Nothing is written to it, and no side file is made beside it.
- Names inside a store are not trusted. Files are named by UUID unless `--by-name` is given. Even then only names made of letters, digits, dots, dashes, underscores and plus signs are used, so no name can leave the output folder. Links in the output folder are not followed.
- The `filename` and `branch_file` fields inside the JSON are names of files in this export, never a stored path. Other text, such as `name`, is copied as stored.

## Cost and time

Not measured on a real store. CPU only, no network, nothing rented.

## For agents

- **Command:** `python3 scripts/vcobjread/vcobjread.py info STORE`, then `python3 scripts/vcobjread/vcobjread.py export STORE --out DIR`. `list` and `stats` take `--json`.
- **Parse:** `info`: `schema_version`, `quick_check`, `unknown_required_features`. `export`: the line `exported N fibers to DIR; F failed; R retired or deleted left out`, and `export.sha256`.
- **Rerun:** safe. `export` into a folder that holds an export is refused unless you pass `--overwrite`.
- **Success:** exit 0, `quick_check` is `ok` and `0 failed`.
- **Not a pass:** exit 0 with a note about write-ahead mode: the newest changes may be missing. Any output made with `--allow-unknown-features`.
- **Go-ahead:** Nothing.
- **Never:** change a store's `user_version` to get past a refusal; call a fiber a reading.

## Tests

`python3 -m unittest tests.test_vcobjread`: 31 tests on made-up stores, no network. They cover all four schemas, delta replay, edited chunks in stores with history, `--first`, the fields of fibers and branches, corrupt chunks and manifests, every refusal in the list above, output names and links. One test needs the `zstandard` package and skips without it. Not covered: a store that villa's code wrote.

## History

- 2027-01-01: first public version (against `6f97f6f`).

## Related

- [villa's `vc_object_store`](https://github.com/ScrollPrize/villa/tree/main/vc_object_store): the reference, with its [store format](https://github.com/ScrollPrize/villa/blob/main/vc_object_store/docs/store-format.md) and [schema conversion](https://github.com/ScrollPrize/villa/blob/main/vc_object_store/docs/schema-conversion.md).
- [fibers](fibers.md): the papyrus fibers in one box of the public AFV data sets.
- [fiberqa](fiberqa.md): lists VC3D fibers that fold back or retrace their own path, from fiber JSON such as this script writes.
- [vc3d-catalog](vc3d-catalog.md): links to public scans and surfaces.
