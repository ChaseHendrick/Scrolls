# winddir: find a scroll's winding direction with one command

winddir reads a scroll's public m7 surface prediction and center line and says whether the scroll is wound CW or ACW, the `spiral_outward_sense` villa's spiral fit asks for, or abstains. It can write the required part of the fit's input manifest.

| Field | Value |
| --- | --- |
| Id | `winddir` |
| Status | Experimental |
| Kind | script |
| Area | Surfaces and tracing |
| Run | `python3 scripts/spiralsense/winddir.py` |
| Code | `scripts/spiralsense/winddir.py`, `scripts/spiralsense/winding-directions.csv` |
| Tests | `tests/test_winddir.py` (synthetic spirals and the shipped table; skipped without its packages) |
| Needs | Python 3.10 or newer (run on 3.13); numpy, scipy, scikit-image, numcodecs. Data: an m7 surface prediction zarr and a center line, both read over HTTPS or from disk |
| Runs on | Any CPU; no GPU. 400 planes of PHerc0343 with both checks: about 10 minutes (583 s) on a 4-core cloud container, with other jobs running (measured 2026-12-21). |
| Network | The hosts of the two inputs: for the table's rows, `vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com` and `huggingface.co` |
| Writes | The `--out` JSON; with `--spec`, that file and an `umbilicus.json` beside it. It never writes over an existing spec or umbilicus |
| Go-ahead | Not needed: CPU only, public data, local files |
| Released | Public `main` from the merge of its pull request, v1.1 of the slicechains method |
| License | Apache License 2.0 ([`scripts/spiralsense/LICENSE`](../../scripts/spiralsense/LICENSE)) |
| Checked | 2026-12-21 against commit `6cf5899` plus this change |

## What it does

villa's spiral fit will not start without knowing which way the scroll is wound. The [spiral tutorial](https://scrollprize.org/tutorial_spiral) (read 21 December 2026) says the direction comes from two catalog properties of the volume, and that where they are missing a person reads it off the CT in VC3D or takes it from a spiral that is already fitted.

[slicechains](slicechains.md) (November) showed that the direction can be read from the m7 surface prediction. It left you to supply the sheet pitch, the z range and the paths. winddir runs the same rule and works those out itself, so a run is one command. It also reads the predictions made at CT level 2, runs two checks on its own answer, and writes the direction where villa's fit looks for it.

It reads geometry only: no ink, nothing about text. A call is model output, not catalog truth.

## When to use it

- You want to start a spiral fit on a volume whose catalog entry gives no direction.
- You want a second opinion on a direction from the catalog, from another person or from a transform that may have flipped the volume.

Do not use it:

- On a badly crushed core. Few sheets can be followed for a full turn there and it abstains.
- On a scan with no m7 surface prediction. It has not been tried on other surface models.

## Quick start

```bash
git clone --depth 1 https://github.com/ChaseHendrick/Scrolls.git && cd Scrolls
python3 -m venv .venv && . .venv/bin/activate
pip install numpy scipy scikit-image numcodecs
python3 scripts/spiralsense/winddir.py --scroll PHerc0343 --out p0343.json --spec spiral-inputs.json
```

What it printed (21 December 2026, clean clone, 4-core cloud container; progress lines left out):

```
{"tool": "winddir 1.1", "scroll": "PHerc0343", "volume": "20250521140437", "call": "CW", "confidence": "high", "reason": null, "CW": 421, "ACW": 11, "planes": 400, "planes_voting": 76, "mirror_flips": true, "shuffled": {"CW": 0, "ACW": 0}, "secs": 582.7}
```

It worked when `call` is CW or ACW. PHerc0343 is CW in the catalog. For a scroll that is not in the table, give the two inputs yourself:

```bash
python3 scripts/spiralsense/winddir.py --m7 M7_ZARR --line CENTER_LINE.json --out out.json
```

`M7_ZARR` is the URL or folder of a `...-surface-m7-...zarr`; `CENTER_LINE.json` is an umbilicus in the same volume, for example from [vesuvius-center-lines](https://huggingface.co/datasets/SharpMeow/vesuvius-center-lines).

## The directions so far

[`winding-directions.csv`](../../scripts/spiralsense/winding-directions.csv) holds the result for 27 scroll volumes, with the votes, the catalog's direction where there is one, and the two input URLs, so every row can be rerun.

A rerun reads 400 planes spread over the range up to `z_max` (the height my run stopped at; empty means the whole center line). Six rows were recorded from fewer planes, because my run left some out: PHerc0211 (307), PHerc0306B (340), PHerc0800 (352), PHerc0814 (331), PHerc1203 (245) and PHerc1218 (286), as `planes_read` says. Expect different vote counts there. Those six have not been rerun at 400 planes.

![One row per scroll volume: 20 of 27 called CW or ACW from sheet-chain votes, the rest abstained; every call that has a catalog direction agrees with it.](../media/winding-directions.svg)

Three scrolls had no direction in the open-data catalog when this was made (21 December 2026) and now have a call. All three are model output:

| Scroll | Volume | Call | Votes CW : ACW | How firm |
| --- | --- | --- | --- | --- |
| PHerc0846A | 20250728152254 | CW | 229 : 0 | firm |
| PHerc1203 | 20250820131727 | CW | 179 : 6 | firm, from the lower part of the scroll only |
| PHerc0490A | 20250521151210 | CW | 15 : 2 | weaker: with half the planes, one half still says CW and the other abstains |

## Checks and controls

**Against the catalog** (Model output against the open-data catalog, 20 and 21 December 2026). The rule was fixed in writing, and the answers were committed before scoring.

| Volumes | Called, agrees | Called, disagrees | Abstained |
| --- | --- | --- | --- |
| 15 with a catalog direction, not used to develop the rule | 12 | 0 | 3 |
| 6 with no catalog direction | 3 (nothing to check against) | | 3 |
| 6 used to develop the rule | 5 | 0 | 1 |

Read the 12 of 12 with care:

- **It is mostly not a fresh test.** 11 of the 12 are scrolls whose direction we had already scored in earlier tests. Only PHercMANB was new. Do not call the result held out.
- **Three calls sit near the floor:** PHerc0257 (10 : 2), PHercMANB (7 : 1) and PHerc0358 (0 : 5, the fewest votes allowed).
- **It is not every scroll.** The table covers 27 volumes. Others in the open data were not run, or have no public m7 prediction or center line. PHerc0332 was tried and the run stopped on a plane with no sheet pieces; that is fixed here, but it has not been rerun.

**Mirror check.** Every plane is tracked as stored and mirrored. The two must give opposite answers or the call is withdrawn.

**Shuffled check.** Each plane is cut into 12 wedges put back in a random order, which breaks the spiral. If those planes still give the same answer, the call is withdrawn. They gave no votes on all 21 volumes outside the development set. This shows that votes come from sheets followed round the center, not from the method alone. It does not test whether the direction is right; the catalog does that.

**Same planes, same votes.** This script was rerun on 36 planes of PHerc0343, PHerc0483B and PHerc0826 from the recorded runs, and on all 400 of PHerc0343. Every plane gave the recorded votes. The level-2 predictions (PHercMANB, PHercMAN5) were not rerun with this script, only covered by the synthetic test.

**Fewer planes.** Taking every second or every fourth plane of the recorded runs never turned a call into the opposite one, but it often turned a weak call into an abstention. That is why the default is 400.

Not measured: whether a spiral fit ends up better. This answers a question the fit asks before it starts.

Scope: one rule, one surface model (m7), 27 volumes.

Claim label: Model output (the calls)

## Commands and options

### `python3 scripts/spiralsense/winddir.py`

```
usage: winddir.py [-h] [--scroll SCROLL] [--m7 M7] [--line LINE] [--planes PLANES] [--z-max Z_MAX]
                  [--no-control] [--workers WORKERS] [--out OUT] [--spec SPEC] [--name NAME]
                  [--voxel-um VOXEL_UM]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--scroll` | none | a scroll or volume id in `winding-directions.csv`; supplies both inputs |
| `--m7`, `--line` | none | the surface prediction and center line, as a path or URL; use both, instead of `--scroll` |
| `--planes` | 400 | z planes sampled, evenly spaced along the center line |
| `--z-max` | the table's `z_max` | read only planes below this level-0 z |
| `--no-control` | off | skip the shuffled check; the output then says `not run` |
| `--workers` | up to 4 | planes processed at once |
| `--out` | none | full result JSON, with one row per plane |
| `--spec` | none | write the required part of villa's `spiral-inputs.json` here when there is a call |
| `--name`, `--voxel-um` | from the table | scroll name and level-0 voxel size for `--spec` |

## Python API

A script, not a package.

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `verdict(rows, control=True)` | dict with `call`, `confidence`, `reason` and the vote totals | nothing of its own | pools per-plane `votes` and `shuffled` lists and applies both checks |
| `decide(cw, acw)` | `CW`, `ACW` or `None` | nothing | the 5-vote, 0.8-share rule |
| `lookup(scroll)` | the table row as a dict | `SystemExit` when the scroll is not listed | takes a scroll name or volume id |

## Inputs

- m7 surface prediction: OME-Zarr v2, uint8, axes z, y, x. A `-L2-` in the name means it was made at CT level 2 and is read at its level 0; any other is read at level 1.
- Center line: JSON with `control_points` or `points` of z, y, x, or CSV lines `z,y,x`, in level-0 voxels of the same volume.

## Outputs

The last line of standard output and the `--out` file hold `call` (`CW`, `ACW` or `abstain`), `confidence` (`high` from 20 votes and a 0.9 share, else `moderate`), `reason` when it abstained, the votes `CW` and `ACW`, `planes`, `planes_voting`, `mirror_flips` and `shuffled`. `chunks` and `chunks_missing` count the chunks asked for and those the store does not hold, which are read as empty.

`--spec` writes `schema_version`, `volume_uuid`, the `scroll` block (`name`, `voxel_size_um`, `spiral_outward_sense`) and `umbilicus`. Add your own `lasagna`, `fiber_directions` and `winding_inference` entries. The fit's object store must declare the same volume. villa's own `load_input_manifest` (main at `adbc99aa`, 21 December 2026) read the PHerc0343 file without errors; no fit was run.

| Exit code | Meaning |
| --- | --- |
| `0` | ran, whatever the call |
| `1` | an input is missing, refused or unreadable, or the store holds no chunk of any plane |
| `2` | wrong arguments, or `--spec` would write over a file |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `"call": "abstain"`, fewer than 5 votes | a crushed core, or a center line off the core | check the center line over the CT; read the direction by eye |
| `winddir: no surface prediction at...(no.../.zarray)` | the URL is wrong, or the volume has no m7 prediction | check the volume's `representations/predictions/surfaces/` folder |
| `winddir:...is not in...; give --m7 and --line` | the scroll was not run | give `--m7` and `--line` |
| `winddir: no public surface prediction and center line listed for...; give --m7 and --line` | the row has no inputs | give `--m7` and `--line` |
| `winddir: the center line and --z-max leave no planes to read` | `--z-max` is below the center line's start | raise `--z-max`, or check that the line is in this volume |
| `could not read...:` | the host failed or refused (403) five times, or gave a [false 404](s3retry.md) ten times; such a chunk is never read as empty | check that your network lets the data host through, then run it again |
| `the center line lies outside the volume at z...(y..., x...); check that it belongs to it` | the line belongs to another volume or scale | use the line of this volume, in level-0 voxels |
| `winddir: the store holds no chunk of any of the...planes, so there is nothing to call; check that the center line belongs to this volume` | the planes lie outside the volume, or a local copy has no chunks there | check both inputs |
| `"call": "abstain"` with a high `chunks_missing` | a local copy that is not complete: a missing chunk is read as empty | compare with the count from the URL |
| `give --scroll, or both --m7 and --line` | too few inputs, or both kinds | use one of the two forms |
| `--planes and --workers must be at least 1` | zero or less was given | use 1 or more |
| `--spec needs --name and --voxel-um for inputs that are not in the table` | the fit needs both | add them |
| `...exists; --spec does not write over files` | the spec or an `umbilicus.json` beside it is already there | choose another folder |
| `the folder of...does not exist` | `--out` or `--spec` points into a folder that is not there; this is checked before the long run | make the folder, or choose another |

## How it works

1. Take 400 z planes evenly along the center line. Read the prediction within 1,500 level-0 voxels of the center.
2. Measure the sheet pitch in each plane: the median first peak of the radial autocorrelation over 48 rays.
3. Follow the sheets with the [slicechains](slicechains.md#how-it-works) rule, as stored and mirrored. Each chain that makes a full turn votes by whether its radius grew.
4. Pool the votes, apply the rule, then the two checks.

## Cost and time

400 planes of PHerc0343 with both checks: about 10 minutes (583 s) on a 4-core cloud container, with other jobs running (measured 2026-12-21). Nothing is rented.

## For agents

- **Command:** `python3 scripts/spiralsense/winddir.py --scroll NAME --out OUT.json`
- **Parse:** `call`, `confidence` and `reason` in `OUT.json`.
- **Rerun:** safe; `--out` is overwritten, `--spec` refuses to overwrite.
- **Success:** exit 0 and `call` CW or ACW with `reason` null.
- **Not a pass:** a call made with fewer planes after an abstention at 400.
- **Go-ahead:** Nothing.
- **Never:** write a call into a catalog as truth, or call the 12 of 12 held out.

## Tests

`python -m unittest tests.test_winddir -v`: both directions called end to end from small local zarrs at both levels, rings and blank planes abstain, the two checks withdraw a call, the spec holds villa's required fields and is never overwritten, a refused chunk stops the run, missing chunks are counted, and every table row follows the rule. They do not touch the network.

## History

- 2026-12-27: most of the table was read again on 26 December, with a reader that never takes a refused chunk for empty papyrus: 8,322 planes of 25 volumes. No vote changed on any of them. That confirms 23 of the 27 rows, 14 of them on fewer planes than the table counts; the planes that voted in the other 4 rows were not read again. The table is unchanged (on top of `3fc7603`).
- 2026-12-26: a refused chunk (403) stops the run; it was read as empty papyrus before, as was a [false 404](s3retry.md), which is now asked again. Missing chunks are counted in the output. The rule and the table are unchanged, and the table was not run again; its runs did not record refused chunks (on top of `6972f9b`).
- 2026-12-21: first version, 1.1 of the slicechains method (on top of `6cf5899`). A plane with no sheet pieces no longer stops a run.

## Related

- [slicechains.md](slicechains.md): the rule itself, for one set of planes with your own pitch and z range.
- [umbilicus.md](umbilicus.md): finds the center line it needs.
- [ringleader.md](ringleader.md): labels every sheet in a slice with its winding.
