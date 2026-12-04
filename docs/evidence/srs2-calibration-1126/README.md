# SRS-2 null calibration: collected record (4 Dec 2026)

Run of the rule fixed in [`../../prereg/2026-11-26-srs2-null-calibration.md`](../../prereg/2026-11-26-srs2-null-calibration.md), frozen at commit `2540ae654c605b567bb9b65f7dddfb925fe8cc94` (the freezing commit changes only the preregistration; its code-sha256 blocks hash the files the run executes). Synthetic `kit.hardcases` tiles only: no scan, no labels. Model output.

## Verdict: PASS

| Check | Key | Bar | Value |
| --- | --- | --- | --- |
| Control: SRS-1's fixed bar on the same G 6 draws reproduces its false FAIL | `metrics.srs1_false_fail_g6_max` | at least 0.15 | 0.415 |
| Control: the rule can fail (sigma 0.8 blur, G 24 K 24) | `metrics.blur08_power_gmax` | at least 0.5 | 1.0 |
| Pass: a perfect simulator fails at most 8 percent of the time in every cell | `metrics.false_fail_max` | at most 0.08 | 0.075 |

`metrics.admit_groups` is 6: the smallest G whose cells all hold the bar and whose K = G cell catches the sigma 0.8 blur at least 80 percent of the time.

| Cell | False FAIL (perfect sim) | SRS-1 bar, same draws | Blur 0.5 caught | Blur 0.8 caught | One-seed sim FAIL |
| --- | --- | --- | --- | --- | --- |
| G 6, K 6 | 0.020 | 0.405 | 0.28 | 0.98 | 0.04 |
| G 6, K 60 | 0.065 | 0.415 | 0.89 | 1.00 | 0.07 |
| G 12, K 12 | 0.025 | 0.305 | 0.83 | 1.00 | 0.01 |
| G 12, K 60 | 0.045 | 0.280 | 1.00 | 1.00 | 0.04 |
| G 24, K 24 | 0.075 | 0.235 | 0.99 | 1.00 | 0.03 |
| G 24, K 60 | 0.050 | 0.260 | 1.00 | 1.00 | 0.02 |

200 null replicates per cell, 100 per cell and sigma for power and for the one-seed simulator, 9,999 within-fold relabelings, pool seeds 4621001 to 4621400, one-seed simulator seed 4622001. `record.json` keeps the per-cell summary only (rates, p-value quartiles, a SHA-256 of the per-replicate p-values), as the preregistration says; the full list is regenerable with the frozen command. SHA-256 of `record.json`: `aab8fa5452277a202d2f307026c41e58aa7b6e24829639deb94980a0a06ab9f0`.

## Review

An independent session (not an author, checked by session) reviewed the freeze at `2540ae6` before the run: GO-WITH-NOTES. Its notes, and how they stand:

1. The 0.08 bar is loose: even an exactly calibrated rule exceeds it in some cell about 13 percent of the time at 200 replicates, so a FAIL would have been weak evidence. The result is a PASS, so this note did not bear on the verdict.
2. The decision text does not say what a PASS with no admissible G means. Not triggered: `admit_groups` is 6.
3. The plumbing hash set is incomplete (`kit/__init__.py` and the `kit run local` wrapper are not hashed; `kit/sentinel.py` and `kit/termstyle.py` are listed but `calibrate` does not import them). Plumbing only; recorded here.
4. No "Status: Frozen" line and no machine-readable arms block; the arms line in prose (four fold designs, one chosen) matches the development log in the text.
5. The development log cannot be checked against git: the preregistration first appears together with its development results.
6. Replicate draw seeds were also used in development; only the pool seeds are fresh. Read "fresh seeds" in the preregistration as fresh pool seeds.
7. The `--freeze` guard checks only the two seed options. The run used every other option at its default (see the command below).
8. Versions: numpy 2.5.3, scipy 1.18.1, Python 3.13, 4 workers on a 4-core x86 cloud container.
9. Runtime: 360 s wall, 609 s CPU (`kit run local`, 0.0065 kWh, cost 0), feature extraction included; the record's `seconds` (190.4) counts only the calibration loop.

A second review of the collected head (`31e80e9`, GO-WITH-NOTES, same reviewer) replayed the frozen command at `2540ae6` in a clean worktree: every metric and every cell's `p_sha256` matched; only `seconds` differed. That replay ran the spent seeds outside the frozen run as a verification at the author's request; it read nothing new and does not bear on the verdict.

## Technical breaks (disclosed; preregistration decision 3)

1. First launch: `kit run local` exited 2 before running anything (no local experiment record). The record was created with `kit run init` and the same command launched again.
2. Second launch: the calibration ran in full (388 s) and printed its per-cell lines, then crashed writing `record.json` because the folder `docs/evidence/srs2-calibration-1126/` did not exist. Nothing in the rule or the code changed.
3. Third launch, after `mkdir -p docs/evidence/srs2-calibration-1126`: exit 0. Its per-cell lines are identical to the second launch's, digit for digit; the run is fully seeded.

Command (all three launches, at the frozen commit, clean tree):

```bash
python -m kit run local --device x86-cpu --rate 0 srs2-null-calibration-1126 -- python3 -m kit.simperm calibrate --workers 4 --freeze srs2-null-calibration-1126 --out docs/evidence/srs2-calibration-1126/record.json
```

## What follows

Per decision 1 of the preregistration, `kit.simperm.ADMIT_GROUPS` is set to 6 in a separate commit with a test that pins it to this record; that commit goes to review with this pull request. SRS-1 records are not rescored.
