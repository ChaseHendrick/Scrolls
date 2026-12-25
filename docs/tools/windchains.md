# windchains: audit a villa relative-winding file with windconsistency

Turns a villa relative-winding point-collections file into windconsistency chains and checks that its winding differences can all hold at once, optionally joining points from different collections at the same place.

| Field | Value |
| --- | --- |
| Id | `windchains` |
| Status | Experimental |
| Kind | kit entry point, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit.windchains check`, `from kit.windchains import check` |
| Code | `kit/windchains.py` |
| Tests | `tests/test_windchains.py` |
| Needs | Python 3.10 or newer, standard library only (it calls `kit.windconsistency`) |
| Runs on | Any CPU. A file of 2 million points (389 MB) took 30 to 49 s and one of 136,000 points 1 to 2 s (measured 2026-10-23, 4-core cloud container, before the check for repeated ids, which adds to it) |
| Network | None |
| Writes | Nothing (prints one JSON line) |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-25 |
| Checked | 2026-12-25 against commit `c98cf21` |

## What it does

villa's spiral fitter reads relative windings as VC3D point collections (`vc_pointcollections_json_version` 1): each
collection holds points with a position `p` and a winding `wind_a` that is only meaningful against the other points
of the same collection. [windconsistency](windconsistency.md) checks chains of steps (point a to point b is k windings
outward) and passes only when every k is an integer and all of them can hold together. windchains converts one format
into the other and runs that check.

Each collection becomes one chain: its points ordered by `wind_a`, each a step from the one before with k the
difference. Alone, a collection can only fail on a difference that is not a whole number. With `--join R`, points
from different collections that fall in the same R-voxel cell count as one point, so collections that pass through
the same place must agree on the winding difference there. That is where two label sources, or two parts of one
source, contradict each other.

It checks the labels, not a fit, and its output is not a reading.

## When to use it

- Before a spiral fit reads a label file: a file that fails with no join has a broken difference somewhere.
- To compare how often two label sources contradict themselves at a given join radius.

Do not use it:

- to judge whether labels are right: labels that are consistent but wrong everywhere pass;
- on chains already in a, b, k form; use `python -m kit windconsistency`.

## Quick start

```bash
python -m kit.windchains check relative_windings.json --join 2
```

`relative_windings.json` is any villa point-collections file, such as the one [windlabel-box](windlabel-box.md) writes. On a made-up file with two collections that cross the same two places and disagree there (the one in `tests/test_windchains.py`) it printed (rule text cut):

```
{"pass": false, "breaks": 1, "rule": "...", "collections": 2, "points": 4, "chains": 2, "steps": 2, "join_voxels": 2.0, "joined_points": 2}
```

The same file without `--join` passes, since each collection is whole by itself. Exit 0 and `"pass": true` mean every difference can hold; exit 1 lists `breaks` above 0, or 0 breaks when the file has no step to check.

## Checks and controls

The tests build files that must fail: a fractional difference, two collections that disagree where they cross, and
a three-collection loop that sums to 3. Each fails, and the agreeing versions pass. One more test shows the limit of
`--join`: with a radius larger than the distance between two windings, a correct file fails.

Claim label: None (it checks numbers in a file and measures nothing on a scroll).

## Commands and options

### `python -m kit.windchains check`

```
usage: python -m kit.windchains check [-h] [--join R] [--json] FILE.json
```

| Option | Default | Meaning |
| --- | --- | --- |
| `FILE.json` | required | the point-collections file |
| `--join R` | 0 | treat points from any collection in the same R-voxel cell (file units) as one point; 0 joins nothing |
| `--json` | off | one JSON line (the only output form; kept for agents that pass it) |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `WindChainsError()` | an exception | | a document that is not point collections |
| `chains(doc, join=0.0)` | (chains, counts) | `WindChainsError` | the chains windconsistency reads, and counts of collections, points, chains, steps and joined points |
| `check(doc, join=0.0)` | dict | `WindChainsError` | windconsistency's `pass` and `breaks` with the counts |
| `main(argv=None)` | exit code | | the command line |

## Inputs

A villa point-collections JSON file: `{"vc_pointcollections_json_version": "1", "collections": {ID: {"points": {PID:
{"p": [x, y, z], "wind_a": number}}}}}`. Positions are in the file's own units, and `--join R` is
in the same units. Size is limited by memory: the whole document is read at once.

## Outputs

One JSON line:

| Field | Type | Meaning |
| --- | --- | --- |
| `pass` | bool | every step is a whole number and all can hold together |
| `breaks` | int | windconsistency's count: one per chain with a bad step, one per chain with a repeated point whose k is not 0, pairs that disagree, and, when none of these is found, one per inconsistent connected component; plus one per unusable point. It is not a count of every contradiction |
| `collections`, `points`, `chains`, `steps` | int | what was read |
| `unusable_points` | int | points without a position of three finite numbers or without a number as `wind_a`; each is also one of the `breaks` |
| `join_voxels` | number | the join radius used |
| `joined_points` | int | points that landed in a cell another collection had already used |
| `rule` | str | windconsistency's rule |

| Exit code | Meaning |
| --- | --- |
| `0` | pass |
| `1` | inconsistent or invalid steps, a point that cannot be used, or no step to check |
| `2` | unreadable file, not point collections, a `wind_a` that is not finite or over 1e9 in size, or a `--join` that is negative or not finite |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `--join must be a finite number, 0 or more, not nan` | `--join` is below 0, nan or infinite | Use 0 (no join) or a positive radius |
| `--join 1e-320 is too small for these positions` | the cells would be too small to number | Use a radius of a voxel or so |
| `collection 1 point 2: wind_a inf is not a winding number` | a `wind_a` that is not finite, or over 1e9 in size | Export the file again; nothing in it was judged |
| `windchains: PATH: nested too deeply to be a point-collections file` | not such a file | Check the path |
| `not a point-collections document (no vc_pointcollections_json_version and collections)` | the file lacks `vc_pointcollections_json_version` or `collections` | Pass villa's relative-winding file, not a chains file |
| `collection ID: points must be an object of point objects` | a collection or its `points` has another shape | Export the file again from VC3D or the tool that made it |
| `the name '1' occurs twice in one JSON object, so part of the file would go unchecked` | two collections, or two points of one, share an id | Give each its own id; nothing in the file was judged |
| `windchains:` followed by a JSON or system message | the file is missing or is not JSON | Fix the path or the file |

## How it works

A point needs a position of three finite numbers and a number as `wind_a`. A point without them is left out of its
chain, counted in `unusable_points` and added to `breaks`, so one such point anywhere fails the file. Steps whose
difference is within 1e-9 of a whole number become ints; others stay floats and break. Joining floors each coordinate
divided by R, so two points closer than R can still fall in neighboring cells and a contradiction between them is
missed. Two points on different sheets can also fall in one cell when R is not well below the distance between
windings; the check then reports a contradiction that is not there (Interpretation). windconsistency then checks pairs
and assigns potentials along a spanning tree, so every closed path is checked in one pass.

## Cost and time

Measured 2026-10-23 in a 4-core cloud container, one run each, before the check for repeated ids; that check looks at every object in the file, so expect more now: 1 to 2 s for 136,000 points; for 2 million points (389 MB), 49 s with no join and 30 s with one.

## For agents

- **Command:** `python -m kit.windchains check FILE.json --join 2`
- **Parse:** the JSON line's `pass`, `breaks`, `joined_points`.
- **Rerun:** safe; it writes nothing.
- **Success:** exit 0 with `"pass": true`.
- **Not a pass:** a pass with `joined_points` 0 at a join radius above 0 checked nothing across collections.
- **Go-ahead:** Nothing.
- **Never:** call a pass a correct labeling.

## Tests

`python3 -m unittest tests.test_windchains` covers the conversion, a fractional step, joined disagreement and
agreement, a three-collection loop, single points, too large a join radius, malformed files and the exit codes. It does not read real files.

## History

- 2026-12-25: first public release, prepared from commit `c98cf21`; malformed collections now give a one-line error. The tool was written on 2026-10-23.

## Related

- [windconsistency](windconsistency.md): the check it runs.
- [windlabel-box](windlabel-box.md): makes a relative-winding file from a surface prediction.
