# kodometer: test whether sheet joins repeat along a roll in CT

Measures sheet thickness in the CT along a whole-scroll coil fit and asks whether it repeats at a sheet width (8 to 25 cm), against windings permuted in blocks; a development kill test for the "kollesis odometer" idea.

| Field | Value |
| --- | --- |
| Id | `kodometer` |
| Status | Experimental |
| Kind | script folder |
| Area | Surfaces and tracing |
| Run | `python3 scripts/kodometer/kod.py profile`, `readout`, `fixture` |
| Code | `scripts/kodometer` |
| Tests | `tests/test_kodometer.py` |
| Needs | Python 3.10 or newer (checked with 3.13), numpy (checked with 2.5.3); `profile` also needs scipy and tifffile. Data: coil folders (`coil-idNNNNN/{x,y,z}.tif`, one winding ring each, rows in z, columns at equal angle), and level 0 of a public OME-Zarr scan |
| Runs on | Any CPU. `readout` with the full counts: about 9 minutes on 4 cores (estimated from 186 s for 6,534 tests on 4 cores, 24 Nov 2026). `profile`: Not measured before the frozen run; it holds one two-chunk slab in memory (about 5 to 7 GB for a PHerc1447 band); band A took 63 s and band B 80 s of fetch on 8 threads (25 Nov 2026) |
| Network | `profile` reads uncompressed 128^3 chunks of `vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com` (PHerc1447 20250521151220 level 0 is hard-coded as `VOLUME`); `readout` and `fixture` none |
| Writes | `profile --out BAND.npz`; `readout --out RESULT.json`; `fixture --out DIR` (A.npz, B.npz) |
| Go-ahead | Not needed for a CPU run on spent or development data; PHerc1447 is a Grand Prize scroll, so its results stay private |
| Released | Private only |
| Checked | 2026-11-25 against commit `cc6e474c37` |

## What it does

A papyrus roll is a row of sheets (kollemata) glued at joins (kolleseis), where two sheets overlap for about 1 to 1.5 cm over the full height. If the joins could be seen, their regular spacing would be a ruler along the roll that does not depend on the mesh. The idea is old in papyrology (Janko 2016) and was proposed for CT by Diego-dcv on Discord (25 Jul 2026, the "kollesis chirp").

`profile` samples the CT along the normal at every vertex of every coil and measures the sheet's full width at half maximum. `readout` turns that into a thickness series along the roll (s in cm, from the coil geometry), removes the part locked to angle (crush, folds and scan streaks repeat once per turn, not once per sheet), high-passes it, and takes the largest periodogram power at periods of 8 to 25 cm. The null permutes coils within blocks of 8, which keeps each coil's angle structure but scrambles join phase across windings. Injected joins at the band's own positions measure power.

A SURVIVES says a thickness period beats permuted windings on that trace. It does not say joins were found or located. Nothing here reads ink.

## When to use it

- A kill test whose readout rules were fixed before the run, first used on a PHerc1447 development trace (result under History).
- A later frozen test on another scroll with a whole-scroll coil fit, after a new preregistration.

Do not use it:

- To detect single joins at fiber ends: that was the October kollesis finder (`scripts/kollesis/`).
- For a single segment shorter than about three sheets (under about 50 cm of roll): the spectrum cannot resolve the band.
- On a scan other than PHerc1447 20250521151220 without changing `VOLUME` and `SHAPE`.

## Quick start

```bash
cd ~/Scrolls-private
python3 scripts/kodometer/kod.py fixture --out /tmp/kfx --joins
python3 scripts/kodometer/kod.py readout --bands /tmp/kfx/A.npz /tmp/kfx/B.npz --out /tmp/kfx/r.json --n-null 99 --n-inj 4 --n-inj-null 99
```

Printed (24 Nov 2026, this container): `A: p 0.0050 period 15.03 cm ...` and `verdict SURVIVES`. The fixture's joins are every 15 cm; without `--joins` the verdict is not SURVIVES.

## Checks and controls

- The permuted-winding null in every statistic; the no-join fixture (`smoke-fixture-fx0.json`: DIES, p 0.72 and 0.84) shows the test can fail; injected joins on real geometry with random thickness are all found (`smoke-realgeom-randomT.json`).
- Power is an upper bound: injected joins follow the chain's own s, so they ignore winding errors in the coil fit.

Cross-scroll validation: claim-dependent. The only claim so far is the one PHerc1447 development test; a SURVIVES would need a frozen test on a second scroll (PHerc0332 has human sheet-length labels).

Claim label: Model output for every readout; the idea is a Community report.

## Commands and options

### profile

| Option | Default | Meaning |
| --- | --- | --- |
| `--coils DIR` | required | folder of `coil-id*` subfolders |
| `--out BAND.npz` | required | thickness table `T` (coils, rows, columns, voxels), mass `M`, median ring positions `XY`, `meta` |
| `--threads N` | 16 | parallel chunk reads (the frozen run uses 8 for memory margin) |
| `--expect-digest HEX` | none | refuse unless the coil tifs match this digest (`coil_digest`) |

### readout

| Option | Default | Meaning |
| --- | --- | --- |
| `--bands A.npz B.npz` | required | band A then the replication band B |
| `--out RESULT.json` | required | the result |
| `--n-null` | 999 | permuted copies per band |
| `--n-inj`, `--n-inj-null` | 40, 99 | injections per band and gain, and null copies per injection |
| `--procs` | all cores | worker processes |

### fixture

| Option | Default | Meaning |
| --- | --- | --- |
| `--out DIR` | required | writes A.npz and B.npz: synthetic bands on an Archimedean spiral with an angle-locked artifact |
| `--joins` | off | add joins every 15 cm |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `fwhm(prof, t)` | width per row, voxels, NaN where undefined | none | half level midway between peak and side minima |
| `sample_profiles(vol, off, P, N, t)` | CT along normals | none | trilinear, `off` is the slab's z, y, x origin |
| `chain(XY)` | first and end coil, filled rings, direction, seam distances | none | geometry only |
| `Band(T, XY).test(rng, n)` | dict with `stat`, `period_cm`, `p`, `sub_p`, spectrum | none | |
| `readout(bands, out, ...)` | result dict, also written to `out` | `SystemExit` on infinite input | |
| `pvalue(obs, nulls)` | (1 + ties and exceedances) / (1 + n) | `SystemExit` on a non-finite statistic | |
| `is_hit(p, period_cm, W)` | whether an injection was found | none | p at most 0.01, period within 10 percent |
| `verdict(A, B)` | verdict and conditions | none | the frozen table of prereg section 5 |
| `fill_circular(xy, cen)` | ring positions with gaps filled | none | radius and unwrapped angle interpolated about `cen` |

## Inputs

Coil tifxyz grids in level 0 voxels (x, y, z), invalid points below -0.5. CT uint8, level 0, z y x order.

## Outputs

`RESULT.json`: `verdict` (SURVIVES, DIES or UNDERPOWERED), `conditions` (c1 to c3), and per band `stat`, `period_cm`, `p`, `sub_p` (12 to 25 cm), `null_p50`, `null_p99`, `power`, `power_low_descriptive`, `power_by_width`, `power_low_by_width`, `injections`, `length_cm`, `valid_share`, `coils`, `direction`, `sha256` of the band file, `circumference_cm` (smallest and largest ring length), a thinned `spectrum`.

| Exit code | Meaning |
| --- | --- |
| `0` | finished; read `verdict` |
| `1` | an unexpected error (traceback) |
| `2` | bad arguments |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `no coil-id* folders in` | Wrong folder | Point `--coils` at a folder holding `coil-id*` |
| `chunk.../.../...:...bytes, expected` | A chunk is not an uncompressed 128^3 uint8 chunk | Check `VOLUME`; this reader handles only that layout |
| `the coil band does not hold two whole chunk layers` | The coils span under 256 aligned slices | Use a band whose z span holds two chunk layers |
| `non-finite or empty thickness table` | No width could be measured | Check the mesh lies on the CT (frame, level) |
| `two bands: A then B` | One or three bands given | Give exactly two |
| `coil digest...is not the pinned` | Coil files differ from the pin | Re-sync the pinned build, or preregister the new one |
| `non-finite periodogram statistic (all-NaN or constant series?)` | The thickness series of a band, or of a null copy, has no finite spectrum peak | Check the band file: too few valid columns or a constant table |
| `non-finite thickness` | An infinite value in a band file | Rebuild the band with `profile` |

## How it works

`T_HALF` 10 voxels each side in steps of 0.5, peak within `SNAP` 4; column value is the row median when half the rows are valid; 64 angle bins with a window of 10 coils each side; 1 mm resampling; 50 cm running-median high-pass; periodogram oversampled 4 times; band 8 to 25 cm; blocks of 8 coils; 999 nulls; injections at gain 0.25 (and 0.10, descriptive) over 1.25 cm at widths 8 to 20 cm with 3 percent jitter.

## Cost and time

CPU only, 0 USD. Readout timing in Runs on. `profile` reads about 1,600 to 2,200 chunks (3.3 to 4.4 GB) per PHerc1447 band, streamed, not kept.

## For agents

- **Command:** the three commands in section 6 of the preregistration.
- **Parse:** `verdict` and `conditions` in RESULT.json; `bands.A.period_cm` for the period.
- **Rerun:** safe; it overwrites `--out`. A frozen readout runs once.
- **Success:** exit 0 and a `verdict` field.
- **Not a pass:** a SURVIVES on a fixture, or any result with `power` under 0.8 read as a kill.
- **Go-ahead:** Nothing for CPU dev runs; outward posts need Chase's yes.
- **Never:** call a peak "kolleseis found"; publish PHerc1447 results.

## Tests

`python3 -m unittest tests.test_kodometer -v` (14 tests): FWHM on Gaussians and a flat profile, a planar sheet sampled from a volume (skipped without scipy), the direction rule, polar gap filling, the row rule, the verdict table with its boundaries, the p-value rule and its finite guard, the injection hit rule, the readout on fixtures with and without joins (power checked) and with unfindable injections (UNDERPOWERED), and joins placed at an independently computed s on a spiral read with decreasing column. Not covered: the remote chunk reader.

## History

- 2026-11-24: first version for the PHerc1447 kill test (`c49c7800d1`).
- 2026-11-25: first run, on about 16 m and 19 m of a PHerc1447 development trace (8.64 um), read UNDERPOWERED: neither band showed a sheet-thickness period of 8 to 25 cm above permuted windings (p 0.110 and 0.964), but band A's power to find injected joins 25 percent thicker over 1.25 cm was 0.75, under the 0.80 the rule needs to call it dead (band B 0.925). Joins only 10 percent thicker were not findable (power 0.075 and 0.30). Interpretation: a kollesis period is not seen at this resolution; a stronger test needs a finer scan or a longer, cleaner trace. Afterwards `load_slab` frees each chunk once it is copied, so a long band fits in memory (released to public Scrolls in [PR 423](https://github.com/ChaseHendrick/Scrolls/pull/423)).

## Related

- [ringleader](ringleader.md): winding labels for traced sheets, the kind of coil trace this tool reads.
