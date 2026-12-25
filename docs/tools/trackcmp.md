# trackcmp: compare two surface-track sets, cut a band, or add new tracks

Compares two sets of villa surface tracks on a z window (point coverage per slab plane, track and point counts, crossings), cuts a band out of a whole-scroll set, and adds one set's new tracks to another; every pickled value is read without letting the pickle run anything.

| Field | Value |
| --- | --- |
| Id | `trackcmp` |
| Status | Experimental |
| Kind | kit command, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit trackcmp info`, `python -m kit trackcmp compare`, `python -m kit trackcmp cut`, `python -m kit trackcmp union`, `from kit import trackcmp` |
| Code | `kit/trackcmp.py` |
| Tests | `tests/test_trackcmp.py` |
| Needs | Python 3.13 or newer (the sets are `dbm.sqlite3` files), numpy, and scipy for `compare` and `union` |
| Runs on | Any CPU. `compare` of two made-up sets with 12 million ribbon points each took 48 and 63 s in two runs and 1.8 GB of memory (measured 2026-12-25, cloud container). `info` reads keys only |
| Network | None |
| Writes | `compare --json OUT` and `union --json OUT` write OUT; `cut` and `union` write the new set DST and refuse one that exists; `--json` replaces only a record this tool wrote. Otherwise prints only. The inputs are never changed |
| Go-ahead | Not needed |
| Released | Public `main` since 2026-12-25 |
| Checked | 2026-12-25 against commit `c98cf21` |

## What it does

villa's spiral fit reads surface tracks: skeleton paths of a surface prediction, cut in thin horizontal ribbons (keys `h:<z>`) and thin vertical slabs (`vy:<y>`, `vx:<x>`), stored as a DBM (a key-value file, here SQLite) of pickled int32 (z, y, x) arrays in level-0 voxels. villa's `extract_surface_tracks.py` makes them, and people share the sets they made. `trackcmp compare` says how far one set can stand in for another on a z window.

It cuts both sets to the tracks lying wholly in the window, then measures, per family (ribbons, vertical slabs): track and point counts and their ratio; coverage, the share of one set's points with a point of the other within 2 or 4 voxels in the matched slab plane; and crossings, the voxels an h point and a v point share. The readout is DROP-IN when every measure meets the fixed thresholds under How it works, else DIFFERS with the measures that failed. The thresholds are this repository's own choice (Interpretation), not a villa rule. They ask more of A than of B: a DROP-IN still allows up to 15 percent of A's points to be missing from B, and up to 30 percent of B's points to be missing from A, so B can hold many extra or wrong tracks. Read both coverages, not only the verdict.

`trackcmp cut` writes a band out of a larger set, either with the tracks lying wholly in the window (`whole`) or with every track's in-window runs of at least 10 points (`clip`, which approximates a slab extracted on the window alone).

`trackcmp union` writes A unchanged plus B's tracks in the window that A does not already hold: a B track goes in when under half its points lie within 2 voxels of an A point in the matched slab plane (ribbons within 4 slices, vertical slabs within 8 voxels). A slab that gains tracks keeps A's arrays first; a B slab that A lacks becomes a new key; every other A value is copied byte for byte.

A pickle can run code when it is opened. This tool never calls `pickle.loads`. Its reader hands a pickle plain stand-ins in place of numpy's own array and type, so a pickle can neither build a numpy object from raw memory nor change numpy for the rest of the program. It takes only integer arrays of shape (n, 3), checks each one's length against its bytes, and builds the arrays itself after the load. Anything else is refused, with a message that quotes at most 80 characters of the file and no control characters. `cut` writes values again from those arrays, so a program that reads a cut band never opens the original file's pickles. `union` copies A's untouched values byte for byte, after reading each of them the same way: hand A's file only to a program you would let read A. The reader does not limit memory: a file can still be made so large that a run ends with `not enough memory`.

Tracks are model output (skeletons of a model's surface prediction). Nothing here reads CT, ink or labels, and a DROP-IN says only that two track sets agree, never that a surface is right.

## When to use it

- Before feeding another person's track set to a spiral fit in place of your own.
- To make a band for a fit from a whole-scroll set.
- To check two extractions of your own (two villa versions, two settings) on the same band.

Do not use it:

- To judge a fitted surface: use [stackcheck](stackcheck.md) or `python -m kit tifxyz check` ([tifxyz](tifxyz.md)).
- To extract tracks: use villa's `extract_surface_tracks.py`.

## Quick start

```bash
python3 -m kit trackcmp info A.dbm
python3 -m kit trackcmp compare --a A.dbm --b B.dbm --z0 0 --z1 480 --json OUT.json
python3 -m kit trackcmp cut B.dbm BAND.dbm --z0 100 --z1 300 --mode clip
```

A is the reference set, B the candidate. On two made-up sets of 40 round sheets, with every sheet of B 3 voxels further out than in A, `compare` printed (shortened):

```
{"window": [0, 480], "readout": {"verdict": "DIFFERS", "fails": ["h cov(A to B, 2) 0.004597642884298568 < 0.85", "h cov(B to A, 2) 0.0045348954651045345 < 0.7", ...]}, "families": {"h": {..., "point_ratio_b_over_a": 1.0038, "cov_a_to_b": {"r2": 0.004597642884298568, "r4": 1.0, ...
```

The counts agree, almost no point has a partner within 2 voxels, and every point has one within 4: the same sheets, moved. It worked when the JSON has `readout.verdict` and both families have counts. When you know B's sha256 from its publisher, pass it as `--b-sha256`.

## Checks and controls

The tests build a flat made-up sheet: an identical copy must read DROP-IN with coverage 1.0, a copy moved 3 voxels must fail at r 2 and pass at r 4, a set with no vertical tracks must fail on crossings, and ribbons 4 slices apart must still match. Each threshold is tested at its value and just past it. Pickles made by hand are refused: one that runs a command, one that builds an array from a memory address (it crashed the reader before its first release), ones that try to change numpy or the reader, and every value cut off at any byte.

The tool compares numbers in two files. It has no accuracy of its own to validate on a scroll, and this page reports no real track set.

Claim label: Model output (the tracks compared); the coverage numbers are measurements of that output.

## Commands and options

### `python -m kit trackcmp info`

```
usage: python -m kit trackcmp info [-h] [--json] dbm
```

| Option | Default | Meaning |
| --- | --- | --- |
| `dbm` | required | the DBM to describe |
| `--json` | off | accepted; the output is always one JSON line |

### `python -m kit trackcmp compare`

```
usage: python -m kit trackcmp compare [-h] --a A --b B --z0 Z0 --z1 Z1
                                      [--a-sha256 A_SHA256]
                                      [--b-sha256 B_SHA256]
                                      [--max-points MAX_POINTS]
                                      [--b-mode {whole,clip}] [--json JSON]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--a A` | required | reference DBM |
| `--b B` | required | candidate DBM (the source to stand in) |
| `--z0 Z0` | required | window start, level-0 z, inclusive |
| `--z1 Z1` | required | window end, level-0 z, exclusive |
| `--a-sha256 A_SHA256` | none | refuse A unless its sha256 is this |
| `--b-sha256 B_SHA256` | none | refuse B unless its sha256 is this |
| `--max-points MAX_POINTS` | `2000000` | query points per family and direction, taken by a fixed stride |
| `--b-mode {whole,clip}` | `whole` | whole: B's tracks lying wholly in the window; clip: B's in-window runs (a diagnostic, no readout) |
| `--json JSON` | none | write the record here; refused when it is A or B, or an existing file that is not a trackcmp record |

### `python -m kit trackcmp cut`

```
usage: python -m kit trackcmp cut [-h] --z0 Z0 --z1 Z1 [--sha256 SHA256]
                                  [--mode {whole,clip}]
                                  src dst
```

| Option | Default | Meaning |
| --- | --- | --- |
| `src` | required | the source DBM (for example a whole-scroll set) |
| `dst` | required | the band DBM to write; refused if it exists |
| `--z0 Z0` | required | window start, inclusive |
| `--z1 Z1` | required | window end, exclusive |
| `--sha256 SHA256` | none | refuse SRC unless its sha256 is this |
| `--mode {whole,clip}` | `whole` | `whole`: tracks lying wholly in the window; `clip`: each track's in-window runs of 10 or more points |

### `python -m kit trackcmp union`

```
usage: python -m kit trackcmp union [-h] --a A --b B --z0 Z0 --z1 Z1
                                    [--a-sha256 A_SHA256]
                                    [--b-sha256 B_SHA256]
                                    [--b-mode {whole,clip}] [--radius RADIUS]
                                    [--max-covered MAX_COVERED] [--json JSON]
                                    dst
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--a A` | required | base DBM, copied unchanged |
| `--b B` | required | the DBM whose novel tracks are added |
| `dst` | required | the union DBM to write; refused if it exists |
| `--z0 Z0` | required | start of B's window, inclusive (A is never cut) |
| `--z1 Z1` | required | end of B's window, exclusive |
| `--a-sha256 A_SHA256` | none | refuse A unless its sha256 is this |
| `--b-sha256 B_SHA256` | none | refuse B unless its sha256 is this |
| `--b-mode {whole,clip}` | `clip` | how B is cut to the window (as `cut --mode`) |
| `--radius RADIUS` | `2.0` | voxels within which a B point counts as held by A |
| `--max-covered MAX_COVERED` | `0.5` | a B track is novel when its covered share is under this |
| `--json JSON` | none | also write the record (schema `trackcmp-union/1`) here; refused as for `compare`, and when it is `dst` |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `TrackcmpError()` | an exception (`ValueError`) | | a digest that differs, a key that is not a track key, or a missing package; the command line prints it and exits 1 |
| `safe_loads(data: bytes)` | list of (n, 3) integer arrays | `pickle.UnpicklingError` | Every error of a damaged or hostile value is an `UnpicklingError`. No name in the pickle gives it a numpy object |
| `sha256_file(path)` | hex digest | `OSError` | |
| `check_sha(path, want)` | the digest, or None when `want` is empty | `TrackcmpError` on a mismatch | accepts a `sha256:` prefix |
| `check_target(path, *sets)` | None | `TrackcmpError` | refuses a `--json` file that is one of the sets, or an existing file that is not a trackcmp record |
| `parse_key(key)` | (family, prefix, w) | `TrackcmpError` | ('h', 'h', z), ('v', 'vy', y) or ('v', 'vx', x) |
| `wholly_in(tracks, z0, z1)` | list | | the tracks whose every point has z0 <= z < z1 |
| `clipped(tracks, z0, z1, min_points=10)` | list | | each track's in-window runs of min_points or more |
| `load_window(path, z0, z1, mode='whole')` | ({(prefix, w): tracks}, keys read) | as `safe_loads` | h keys outside the window are skipped unread |
| `info(path)` | dict | | key counts, ribbon z range and phase, slab starts; reads no value |
| `coverage(x_win, y_win, fam, radii, max_points)` | {"r2", "r4", "queried", "stride"} | | |
| `crossings(win)` | int | | voxels shared by an h and a v point |
| `family_points(win, fam)` | [(prefix, w, points)] | | one family, in key order |
| `counts(win)` | {"h", "v"} with n_tracks, n_points | | |
| `readout(rec)` | {"verdict", "fails"} | | the fixed bars |
| `compare(a_path, b_path, z0, z1, b_sha256=None, max_points=..., a_sha256=None, b_mode='whole')` | the record (schema `trackcmp/1`) | `TrackcmpError` on a sha256 mismatch | |
| `cut(src, dst, z0, z1, sha256=None, mode='whole')` | {"keys", "tracks", "kept", ...} | `TrackcmpError` | |
| `novel_tracks(a_slabs, prefix, w, tracks, radius=2.0, max_covered=0.5)` | (novel tracks, covered share of each) | | every point queried, no stride |
| `union(a, b, dst, z0, z1, a_sha256=None, b_sha256=None, b_mode='clip', radius=2.0, max_covered=0.5)` | the record (schema `trackcmp-union/1`) | `TrackcmpError` on a sha256 mismatch | A's values byte for byte where nothing is added |
| `add_arguments(p)` | None | | the argparse subcommands |
| `run(a)` | exit code | | runs the parsed subcommand; prints a refusal and returns 1 |
| `main(argv=None)` | exit code | | the same commands as `python -m kit.trackcmp` |

## Inputs

Villa track DBMs: keys `h:<z>`, `vy:<y>`, `vx:<x>`; each value a pickled list of int32 (n, 3) arrays (z, y, x) in
level-0 voxels, in a `dbm.sqlite3` file. A set of a whole scroll can be several GB; `compare`, `cut` and `union` hold the tracks of the window in memory, and `union` holds all of A.

## Outputs

One JSON line on stdout. `compare --json` writes the full record:

| Field | Type | Meaning |
| --- | --- | --- |
| `window` | [int, int] | the z window |
| `a_info`, `b_info` | object | `info` of each DBM |
| `families.h`, `families.v` | object | `a`, `b` (n_tracks, n_points), `point_ratio_b_over_a`, `cov_a_to_b` and `cov_b_to_a` (`r2`, `r4`: shares 0 to 1; `queried`, `stride`) |
| `crossings` | {"a", "b"} | shared h and v voxels |
| `readout` | object | `verdict` DROP-IN, DIFFERS or DIAGNOSTIC (clip mode), and `fails` |

| Exit code | Meaning |
| --- | --- |
| `0` | the command finished; a DIFFERS readout is still exit 0 |
| `1` | a refusal, printed as `trackcmp: MESSAGE` on stderr: DST exists, a sha256 differs, or a file is missing or is not a track set. A refusal writes no set; a system error while writing can leave part of one |
| `2` | wrong arguments |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `unknown track key 'zz:1'` | a key outside h, vy, vx, or a number written another way (`h:08`) | not a villa track DBM |
| `refused global posix.system in a track value` (any name) | the pickle asks for something no track needs | do not use the file; it is not plain track data |
| `refused a change to a numpy name in a track value`, `refused a call of numpy.ndarray in a track value` and other lines that start with `refused` and end with `in a track value` | the pickle does something numpy's own pickles never do | do not use the file |
| `refused dtype 'f8' in a track value`, `refused dtype given as a tuple in a track value` | an array of another type than integers | not a villa track DBM |
| `not a track value (EOFError: Ran out of input)`, `pickle data was truncated` | an empty, cut-off or damaged value | download or copy the file again |
| `a track is a list, not an array` | a track is stored as something else than an array | not a villa track DBM |
| `a track value is a dict, not a list` | a value is not a list | not a villa track DBM |
| `PATH: sha256 GOT, not WANTED; refused before any value is read` | the sha256 differs from the one given | download again, or check the digest you were given |
| `a track is i4 (4, 2), not (n, 3) integers` | a track array has another shape | not a villa track DBM |
| `trackcmp: DST exists; refused` | `cut` or `union` would overwrite DST | pick a new DST |
| `--json PATH is the track set PATH; refused`, `--json PATH exists and is not a trackcmp record; refused` | the record would replace A, B, DST or a file of yours | give another file |
| `--json PATH: no such folder`, `PATH: no such folder` | the folder of `--json` or DST does not exist | make it first |
| `an empty window: z0 9 must be below z1 9` | `--z0` is not below `--z1` | give a window |
| `--max-points must be at least 1, not 0`, `--radius must be a number of voxels, 0 or more, not nan`, `--max-covered must lie between 0 and 1, not nan` | a number out of its range | correct it |
| `a coordinate does not fit in int32; refused` | a set of wider integers holds a value that villa's int32 cannot | not level-0 voxels: check the set |
| `trackcmp: not enough memory for this window` | the tracks of the window do not fit | use a shorter window |
| `kit trackcmp needs numpy, and scipy for compare and union: pip install numpy scipy` | numpy is missing | Install both |
| `compare and union need scipy: pip install scipy` | scipy is missing | Install it |
| `writing a track set needs Python 3.13 or newer (dbm.sqlite3)` | `cut` or `union` on an older Python | Use Python 3.13 or newer |
| `db type could not be determined` | The file is not a DBM, or Python is older than 3.13 and cannot read SQLite DBMs | Check the file and the Python version |
| killed, out of memory | a whole-scroll set with a long window | use a shorter window |

## How it works

1. Both DBMs are opened read-only; keys are sorted; h keys outside the window are skipped without reading.
2. Each value goes through `safe_loads`, then `wholly_in` (or `clipped`).
3. Coverage: X's points are taken by stride `ceil(total / MAX_POINTS)` in key order. Each X ribbon at z is matched
   to Y's ribbons with |dz| at most `H_DZ` = 4, each X slab to Y's slabs of the same axis with |dw| at most
   `V_DW` = 8; a `cKDTree` on Y's in-plane coordinates gives the nearest distance, counted at r 2 and 4.
4. Crossings: unique voxel ids of all h and all v points, intersected.
5. Readout bars (`BARS`): coverage A to B at least 0.85 and B to A at least 0.70 at r 2, point ratio in [0.80, 1.25],
   crossings of B at least 0.80 times A's.

## Cost and time

Measured 2026-12-25 in a cloud container on made-up sets (480 slices, 40 sheets, 12 million ribbon points and 4 million slab points each, 188 MB a file): `compare` 48 and 63 s in two runs, with a memory peak of 1.8 GB. `--max-points` lowers the number of points searched.

## For agents

- **Command:** `python3 -m kit trackcmp compare --a A --b B --z0 Z0 --z1 Z1 --b-sha256 SHA --json OUT`.
- **Parse:** `readout.verdict`, `readout.fails`, `families.*.cov_a_to_b.r2`, `families.*.point_ratio_b_over_a`, `crossings`.
- **Union:** `python3 -m kit trackcmp union --a MINE --b THEIRS DST --z0 Z0 --z1 Z1 --b-sha256 SHA --json OUT`; parse `novel_tracks`, `families.*.novel_tracks`, `dst_sha256`.
- **Rerun:** safe; `--json` overwrites OUT. `cut` and `union` refuse an existing DST.
- **Success:** exit 0 and a `readout` in the output.
- **Not a pass:** a DIAGNOSTIC (clip mode) readout; a DROP-IN on ribbons alone; any statement about surfaces.
- **Go-ahead:** Nothing.
- **Never:** `pickle.loads` a track set from someone else; use `safe_loads`.

## Tests

`python3 -m unittest tests.test_trackcmp`: the pickle reader (every integer type, byte order, memory order and protocol; planted commands, addresses and changes to numpy; damaged values), the
whole and clip cuts, `info`, the sha refusal, and the readout on synthetic sheets (identical, moved, missing family,
ribbon phase offset), and `union` (an identical B adds nothing and leaves A byte identical, a moved sheet is added, the
half-covered threshold and radius, a new key outside A's slabs, sha and DST refusals), and the one-line refusals of the
command line. All sets are made up. Not covered: real sets, their size and memory.

## History

- 2026-12-25: first public release, prepared from commit `c98cf21`. The tool was written in November 2026.

## Related

- [windchains](windchains.md): checks the relative-winding file, another input of the spiral fit.
- [stackcheck](stackcheck.md): checks the windings a fit produced.
