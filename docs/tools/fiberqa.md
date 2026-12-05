# fiberqa: find VC3D fibers worth a second look

`python -m kit fiberqa` lists the VC3D fibers that fold back, retrace their own path, jump, duplicate another fiber or end with no recorded reason, from native fiber JSON or an object store, before they are reviewed, ingested or used as training references. Reads only.

| Field | Value |
| --- | --- |
| Id | `fiberqa` |
| Status | Current |
| Kind | kit command, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit fiberqa`, `from kit import fiberqa` |
| Code | `kit/fiberqa.py`, `kit/cli.py` (`build_parser`) |
| Tests | `tests/test_fiberqa.py` |
| Needs | Python 3.10 or newer and numpy. `--store` also needs villa's `vc_object_store` Python package |
| Runs on | Any CPU. Not timed on a large set here; the 17 unit tests take 0.5 s (measured 2026-12-05, 4-core cloud container) |
| Network | None |
| Writes | Nothing, unless `--json PATH` names a report file. It never changes a fiber file or a store |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds it, in the Scrolls kit release entry |
| Checked | 2026-12-05 against commit `fbf3687` |

## What it does

VC3D's fibers are polylines traced along papyrus fibers: a fiber's saved `line_points` and the `control_points` a person or the tracer placed on it. A trace can overshoot a control point and come back (a hairpin), run back over its own path, skip ahead, or copy another fiber, and each of those spoils a training target or an evaluation built from the fiber. This tool finds those spots and says where they are, so a person can look at them in VC3D. It reads native fiber JSON (`vc3d_fiber` files, as `vc_object_ingest --fiber` takes and `vc_object_export` writes, or a `vc3d_fiber_collection` file) or every active fiber of an object store, opened read only.

| Check | Severity | What it reports |
| --- | --- | --- |
| `read` | error | A file that is not readable JSON, a fiber without `line_points` or `control_points`, or the same fiber given twice. Links between fibers are not checked |
| `fold_back` | warning | The saved line reverses: the chords over `--fold-window` units before and after a point are more than 120 degrees apart (`--fold-cos -0.5`) |
| `retrace` | warning | The line runs back over its own path: points at least `--retrace-min-gap` units apart along it lie within `--retrace-radius` units (plus half the median step) with opposite directions (`--retrace-cos -0.8`); once per fiber, with the length traced twice |
| `jump` | warning | One step is longer than `--jump-factor` times the median step and longer than `--jump-min` units |
| `duplicate` | warning, or info when tagged | At least `--duplicate-fraction` of the shorter fiber's points lie within `--duplicate-radius` units of another fiber; info when either carries the `possible_duplicate` tag |
| `ends` | info | A first or last control point with no `kollesis_termination` or `break` tag; listed with `--show-info`, counted always |
| `shape` | error | A line whose points are not finite 3D points (`line_points are not finite 3D points`) |

Findings are candidates for review, not verdicts: a sharp but real turn can be reported as a fold-back, and a short fiber traced along a long one on purpose is still reported as a duplicate. Distances are in the files' own units, the voxels of the volume the fibers were drawn on; the defaults suit fibers saved at level 0 of a 2.4 um scan (about 8 units between saved points).

## When to use it

- Before `vc_object_ingest`, on a folder of native fiber JSON.
- Before training or scoring with a store's fibers: `--store STORE.vcobj`.
- After a tracing session, to list hairpins and retraces to fix.

Do not use it:

- To read fibers in a box of a public scan from Hugging Face: use [fibers](fibers.md).
- To check links between fibers: `vc_object_ingest` checks them.

## Quick start

```bash
python3 -m kit fiberqa FIBER_FOLDER --json fiberqa.json
```

FIBER_FOLDER holds native fiber JSON files. The report starts with a count per check, then one line per error and warning with the file, the line point, its arclength, the nearest control point and its position:

```text
620 fibers
  fold_back: 72 findings in 48 fibers
  retrace: 26 findings in 26 fibers
WARNING fold_back dj_..._000041.json: line reverses direction (chord cosine -1.00) at line point 2099 (arclength 16750.2, near control point 18) [19250.84, 15179.82, 32447.55]
```

The excerpt is the example in the tool's villa documentation (#2248). It worked when the counts print and exit code is 0 (no errors) or 1 (errors, or warnings with `--fail-on warning`).

## Checks and controls

Each check must stay quiet on a look-alike that is fine: the tests build a clean wavy fiber (no findings), a gentle bend (not a fold-back), a parallel neighbour one step away (not a retrace), two crossing fibers (not duplicates), and a pair already tagged `possible_duplicate` (info, not warning); and each must fire on its own case: a hairpin near its control point, a line run back over itself, a long step, a copied fiber. `close_pairs` is compared with a brute-force search. The tests also require that no input file changes and that a store is opened read only.

Not checked here: precision and recall on a hand-reviewed fiber set; the thresholds are the author's choice for 2.4 um level 0 traces.

Claim label: None. It flags spots for a person to look at; it makes no scientific claim.

## Commands and options

### `python -m kit fiberqa`

```
usage: python -m kit fiberqa [-h] [--store STORE] [--checks CHECKS]
                             [--json JSON_OUT] [--show-info]
                             [--fail-on {error,warning,never}]
                             [--fold-window FOLD_WINDOW] [--fold-cos FOLD_COS]
                             [--retrace-radius RETRACE_RADIUS]
                             [--retrace-cos RETRACE_COS]
                             [--retrace-min-gap RETRACE_MIN_GAP]
                             [--retrace-min-length RETRACE_MIN_LENGTH]
                             [--jump-factor JUMP_FACTOR] [--jump-min JUMP_MIN]
                             [--duplicate-radius DUPLICATE_RADIUS]
                             [--duplicate-fraction DUPLICATE_FRACTION]
                             [paths ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `paths` | none | Folders of native fiber JSON, single fiber files or collection files |
| `--store STORE` | none | An object store (`.vcobj`): check every active fiber in it, opened read only |
| `--checks CHECKS` | `shape,duplicate,ends` | Comma-separated subset of `shape`, `duplicate`, `ends` |
| `--json JSON_OUT` | none | Write the summary, options and every finding as JSON here (`-` for standard output) |
| `--show-info` | off | Also list info findings |
| `--fail-on` | `error` | Exit 1 when a finding at this severity or worse exists; `never` always exits 0 |
| `--fold-window FOLD_WINDOW` | `40.0` | Chord length each side of a point, in units |
| `--fold-cos FOLD_COS` | `-0.5` | A reversal when the two chords' cosine is below this |
| `--retrace-radius RETRACE_RADIUS` | `4.0` | Another part of the line within this distance |
| `--retrace-cos RETRACE_COS` | `-0.8` | ... running the opposite way |
| `--retrace-min-gap RETRACE_MIN_GAP` | `80.0` | ... at least this far away along the line |
| `--retrace-min-length RETRACE_MIN_LENGTH` | `40.0` | Report retraced stretches at least this long |
| `--jump-factor JUMP_FACTOR` | `8.0` | A step longer than this times the median step |
| `--jump-min JUMP_MIN` | `20.0` | ... and longer than this many units |
| `--duplicate-radius DUPLICATE_RADIUS` | `4.0` | Points of one fiber this close to another's |
| `--duplicate-fraction DUPLICATE_FRACTION` | `0.5` | ... over this share of the shorter fiber |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `load_fibers(paths)` | `({file name: doc}, [problems])` | | Reads folders, files and collections |
| `load_store(path)` | `({UUID.json: doc}, [problems])` | `SystemExit` without `vc_object_store` | Read only |
| `documents_in(root, problems)`, `read_json(path, name, problems)` | documents | | Used by `load_fibers` |
| `fiber_identity(name, doc)`, `control_point_position(value)` | identity, position | | |
| `run_checks(docs, checks, opts)` | list of findings | | `opts`: `DEFAULTS` with your changes |
| `shape_findings(name, doc, opts)`, `end_findings(name, doc)`, `duplicate_findings(docs, opts)` | lists of findings | | One check family each |
| `summarize(docs, findings)`, `print_report(summary, findings, show_info, out=None)` | summary dict, None | | |
| `finding(name, check, severity, detail, **where)` | finding dict | | |
| `line_array(doc)`, `arclength(line)`, `control_line_indices(doc, line)`, `nearest_control_point(cp_indices, index)`, `runs(mask)`, `chord_cosines(line, s, window)`, `unit_tangents(line)`, `close_pairs(points, radius)` | arrays and lists | | Geometry helpers |
| `build_parser()`, `add_arguments(parser)`, `run(args)`, `main(argv=None)` | parser, exit code | | Command line |

## Inputs

Native fiber JSON: an object with `"type": "vc3d_fiber"`, `line_points` (list of `[x, y, z]`), `control_points` (positions or objects with `position` and `tags`), optional `uuid`, `name`, `tags`; or `"type": "vc3d_fiber_collection"` with a list of such fibers. Other JSON files in a folder are skipped; other files are ignored.

## Outputs

The text report on standard output; with `--json`, `{summary, options, checks, findings}`. Each finding:

| Field | Type | Meaning |
| --- | --- | --- |
| `file` | string | The fiber's file name (UUID.json for store fibers) |
| `check` | string | `read`, `shape`, `fold_back`, `retrace`, `jump`, `duplicate` or `ends` |
| `severity` | string | `error`, `warning` or `info` |
| `detail` | string | What was found |
| `line_index`, `arclength`, `control_point`, `position` | int, float, int, list | Where, when it applies (units of the fiber's volume) |
| `name` | string | The fiber's display name, when it has one |

| Exit code | Meaning |
| --- | --- |
| `0` | No finding at the `--fail-on` severity or worse |
| `1` | At least one such finding |
| `2` | An unknown check name, or no input |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `give fiber files or folders, or --store` (exit 2) | No input | Name a folder or a store |
| `kit fiberqa needs numpy: pip install numpy` (exit 2) | numpy is not installed | `pip install numpy` |
| `unknown check(s): X` (exit 2) | A name outside `shape`, `duplicate`, `ends` | Fix `--checks` |
| `--store needs the vc_object_store Python package (see vc_object_store/README.md): ...` | villa's store package is not installed | Install villa's `vc_object_store`, or export the fibers to JSON |
| `ERROR read FILE: cannot read JSON: ...` | A broken file | Fix or remove it |
| `ERROR read FILE: not a vc3d_fiber or vc3d_fiber_collection document` | A single file of another type | Give fiber files only |
| `ERROR read FILE: missing line_points or control_points` | An incomplete fiber | Re-export it |
| `ERROR read FILE: the same fiber or file name is also given as OTHER (in ROOT); it is checked once` | The same fiber twice | Expected when folders overlap |
| `ERROR read FILE: given both as a file and in --store; checked once` | A fiber in a folder and the store | Expected; checked once |
| `ERROR read FILE: cannot read its geometry: ...` | A store revision that cannot be read | Check the store with villa's tools |
| `ERROR shape FILE: line_points are not finite 3D points` | NaN or wrong shape | Re-trace or re-export |

## How it works

1. Each fiber's line becomes an N x 3 array; its arclength and the line index of each control point are computed once.
2. Fold-back: the cosine between the chord `--fold-window` units back and the chord the same length ahead, at every point; runs below `--fold-cos` give one finding each, at the worst point.
3. Retrace: pairs of points within `--retrace-radius` plus half the median step (a grid search, `close_pairs`), at least `--retrace-min-gap` apart along the line, with tangents whose cosine is below `--retrace-cos`; stretches of at least `--retrace-min-length` are reported once per fiber.
4. Jump: a step above `--jump-factor` times the median step and above `--jump-min`.
5. Duplicate: for each pair of fibers, the share of the shorter one's points near the other; at or above `--duplicate-fraction` gives one finding per pair.
6. Ends: the first and last control points' tags.

## Cost and time

Not measured on a large set here. It is numpy with a grid search per fiber and per pair of nearby fibers; the unit tests take 0.5 s.

## For agents

- **Command:** `python3 -m kit fiberqa FOLDER --json - --fail-on never`.
- **Parse:** `summary` (counts per check) and `findings` (each with `file`, `check`, `severity`, `detail`, position).
- **Rerun:** Safe; it reads only.
- **Success:** Exit 0 under `--fail-on error` means no read or shape errors; warnings may remain.
- **Not a pass:** No warnings with raised thresholds; a clean report on fibers of another resolution without rescaling the thresholds.
- **Go-ahead:** Nothing.
- **Never:** Delete or edit fibers on its findings alone; a person looks first.

## Tests

`python3 -m unittest tests.test_fiberqa -v`: 17 tests on synthetic fibers (each check's case and its look-alike, `close_pairs` against brute force, reading folders, collections and a store through a stand-in `vc_object_store`, the command line's JSON and exit codes, and no file modified). The tests are pytest-style functions run under unittest by a small adapter at the end of the file.

## History

- 2026-12-05: first version in Scrolls, from Chase Hendrick's villa branch `fiber-qa-oct22` at `03d0394a0` (villa #2248, closed unmerged on 6 Nov 2026); wired into `kit` with no change to the checks.

## Related

- [fibers](fibers.md): read the public AFV fibers in a box of a scan.
- [afv-fibers](afv-fibers.md): the AFV fiber format.
