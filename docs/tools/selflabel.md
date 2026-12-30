# selflabel: a Greek letter model corrects the letter classifier's reads, which retrain it

A self-label loop for the letter classifier on a scroll's placed letter boxes: a Greek letter language model corrects each line's read, the confident corrected letters retrain the classifier, three rounds; with sham, no-label and true-label arms.

| Field | Value |
| --- | --- |
| Id | `selflabel` |
| Status | Experimental |
| Kind | script folder, kit module |
| Area | Letters and titles |
| Run | `python scripts/letters/selflabel/loop.py prep`, `python scripts/letters/selflabel/loop.py loop`, `python scripts/letters/selflabel/loop.py score`, `python scripts/letters/selflabel/loop.py table`, `python scripts/letters/selflabel/loop.py priors`, `python scripts/letters/selflabel/loop.py synth`, `python scripts/letters/selflabel/pherc1667.py foldunits`, `python scripts/letters/selflabel/pherc1667.py text`, `python scripts/letters/selflabel/pherc1667.py merge`, `python scripts/letters/selflabel/pherc1667.py score`, `python scripts/letters/selflabel/crops.py`, `python scripts/letters/maplook.py read`, `python scripts/letters/maplook.py report`, `python scripts/letters/maplook_train.py train`, `python scripts/letters/maplook_train.py smoke`, `from kit import selflabel` |
| Code | `kit/selflabel.py`, `scripts/letters/selflabel/loop.py`, `scripts/letters/selflabel/pherc1667.py`, `scripts/letters/selflabel/crops.py`, `scripts/letters/maplook.py`, `scripts/letters/maplook_train.py`, `scripts/letters/maplook_looks.py` |
| Tests | `tests/test_selflabel.py`, `tests/test_sl1667.py`, `tests/test_maplook.py` |
| Needs | Python 3.10 or newer and numpy; torch, timm 1.0.30 and opencv-python-headless for reads and fine-tunes; tifffile and zarr to cut the maps (`eval_p1667_text.cut_whole`). Data you fetch: the letterclass-v1 weights (`python scripts/letters/reader_api.py fetch`, [letterclass](letterclass.md)), the Hell-Char clone at commit aeef8466, the Socratos data release v2026.10.28 `greek.zip` (Zenodo 23771348) to build `socratos-kn`, and for PHerc. 1667 the two public ink maps, the edition text (from the paper) and placed boxes. Our own 449 boxes are not public yet; [pherc1667-letters](https://github.com/nerln/pherc1667-letters) by nerln is a public stand-in ([below](#public-boxes-for-pherc-1667)) |
| Runs on | A GPU for the loop: the PHerc. 1667 run took 1,591 s (look, lm and oracle arms) and 1,030 s (sham arm) as two parallel Hugging Face Jobs on RTX Pro 6000 GPUs (25 Nov 2026, the run's logs). `prep`, `foldunits`, `crops`, `merge` and `score` run on any CPU in seconds (the synthetic Quick start took under 2 s on an M5 Pro, 29 Nov 2026) |
| Network | None. Every input is a local file you fetched |
| Writes | `prep`: `RUN/lines.json`, `folds.json`, `prep.json`, `unlab.npz`, `unlab-between.npz`. `loop`: `RUN/state.json`, `RUN/r0/`, `RUN/ARM/rN/` (reads, decodes, pseudo-label crop files, run configs and train logs; weights are deleted after each read). `score`, `table`, `priors`: the `--out` JSON. `foldunits`, `text`, `crops`: the `--out` file. `merge`: copies `RUN_B/sham` into `RUN_A` and writes `RUN_A/r0/jobs-agree.json`. `maplook_train.py train`: `OUT/model.pt`, `config.json`, `train.json` |
| Go-ahead | Not needed for CPU steps on public data. The loop rents a GPU (a Hugging Face Job); posting reads, numbers or weights follows the go-ahead rule (hard rule 8) |
| Released | Public on `main` since 2026-11-29 (`selflabel-v1`), in the Scrolls kit entry of the README's "Released tools" section ([`releases.json`](../releases.json)) |
| Checked | 2026-12-30 against commit `c1361e4` |

## What it does

The letter classifier of [letterclass](letterclass.md) (three runs, together called O5 here) was trained on Hell-Char photographs of papyri, not on ink maps. On a scroll whose letters have been placed as boxes on an ink map, it reads each box to a distribution over the 24 Greek capitals. This loop asks whether a Greek letter language model can teach it the scroll without anyone telling it a letter: each line's reads are decoded with the language model (`socratos-kn`, a Kneser-Ney model of order 8 built from the Socratos Greek corpus with every Herculaneum author left out), the 60 % most confident decoded letters become pseudo-labels, the classifier is fine-tuned on them (with Hell-Char drawn in the ink-map look), and the new classifier reads again; three rounds.

The loop never reads a true letter. `prep` keeps only the boxes' geometry (which line, which place in the line) and the crops with every letter blanked; truth enters only `score` and the `oracle` arm, which runs last. Boxes are split into two folds (by segment, or for PHerc. 1667 by edition column), and the models that read a fold were trained only on the other fold's pseudo-labels.

Four arms make the result able to fail: `lm` (the language model), `sham` (the same model reduced to its letter shares, no context), `look` (the same fine-tune with no pseudo-labels) and `oracle` (one round with the true letters of the boxes `lm` round 0 keeps, a ceiling).

What it does not do: it does not find or place letters (the boxes are an input), and it does not read a scroll. A decoded letter is model output: a guess at Greek that fits the ink, never a reading.

## When to use it

- Testing whether a language model's corrections teach the letter classifier a scroll's hand, on boxes placed from a published edition.
- Repeating the PHerc. 1667 test on public boxes ([Public boxes for PHerc. 1667](#public-boxes-for-pherc-1667)). They are not the 449 boxes of the test below, so the numbers will differ.

Do not use it:

- To read an unread scroll or claim what it says: decoded letters are model output, and with boxes placed from an edition the result is reused truth.
- To place letter boxes: the boxes come from elsewhere.
- To score a letter reader on labeled letters without a loop: use `python scripts/letters/maplook.py report`, or the benchmarks of [letters-training](letters-training.md).

## Quick start

A synthetic run of the CPU steps: one random map, six boxes on two columns, fold units, crops and the blanked `prep` folder. From a clone's root:

```bash
python - <<'EOF'
import json, os, numpy as np
os.makedirs("work/sl-demo/maps/sA", exist_ok=True)
np.save("work/sl-demo/maps/sA/map.npy", np.random.default_rng(0).random((400, 600)).astype("float32"))
boxes = {"boxes": [{"id": f"sA:c{c}:l0:{j}", "segment": "sA", "column": c, "line": 0, "index": j,
                    "letter": "ΚΑΙ"[j], "box": [100, 186, 60 + 250 * (c - 1) + 50 * j, 110 + 250 * (c - 1) + 50 * j],
                    "line_pitch": 172.0, "prev": "?", "next": "?"} for c in (1, 2) for j in range(3)]}
json.dump(boxes, open("work/sl-demo/boxes.json", "w", encoding="utf-8"), ensure_ascii=False)
EOF
python scripts/letters/selflabel/pherc1667.py foldunits --boxes work/sl-demo/boxes.json --out work/sl-demo/boxes-folds.json
python scripts/letters/selflabel/crops.py work/sl-demo/boxes.json work/sl-demo/maps --out work/sl-demo/crops.npz
python scripts/letters/selflabel/crops.py work/sl-demo/boxes.json work/sl-demo/maps --shift-rows 0.5 --out work/sl-demo/between.npz
python scripts/letters/selflabel/loop.py prep --boxes work/sl-demo/boxes-folds.json --crops work/sl-demo/crops.npz --between work/sl-demo/between.npz --out work/sl-demo/run
```

It printed (29 Nov 2026):

```
19:22:48 foldunits {'sA-c1': {'fold': 'A', 'boxes': 3}, 'sA-c2': {'fold': 'B', 'boxes': 3}}
6 crops
6 crops
19:22:48 prep {'boxes': 6, 'lines': 2, 'segments': ['sA-c1', 'sA-c2'], 'unlab': 6, 'unlab-between': 6}
```

It worked when `prep` exits 0 and `work/sl-demo/run/` holds `lines.json`, `folds.json` (one column per fold) and two crop files whose letters are all `?`. The decode itself, in Python (a tiny model fitted on a repeated phrase; the third box is unreadable):

```python
import numpy as np
from kit import knlm, selflabel as S
lm = S.OpenLM(knlm.KNModel(4).fit_texts(["ΚΑΙΤΟΝΘΕΟΝΚΑΙΤΟΥϹΘΕΟΥϹ"] * 50))
emit = np.full((4, 24), np.log(0.5 / 23))
for k, c in enumerate("ΚΑΖΤ"):
    emit[k, S.ALPHABET.index(c)] = np.log(0.5)
emit[2] = np.log(np.full(24, 1 / 24))
print(S.decode_line(emit, [0, 1, 2, 3], lm)[0])                         # ['Κ', 'Α', 'Ι', 'Τ']
print(S.decode_line(emit, [0, 1, 2, 3], S.UnigramLM.from_lm(lm))[0])   # ['Κ', 'Α', 'Α', 'Τ']
```

The full loop (`loop.py loop`) needs the O5 weights, Hell-Char and `socratos-kn`, and a GPU; Commands and options lists its options and How it works its steps.

## Checks and controls

The test reports letter accuracy on the placed boxes, not AUC, so there is no reverse-depth map. The failable controls are:

- **Sham arm**: the language model replaced by its own letter shares (no context). If the gain came from the fine-tune or the letter frequencies, the sham would climb too.
- **Between-line crops** (C1): every box moved down half a line pitch and read and decoded the same way; box accuracy must beat between-line accuracy by at least 0.25 (`BETWEEN_GAP`).
- **Neighbour share** (C2): wrong answers that name the previous or next letter must stay at least 0.15 below accuracy (`NEIGHBOUR_GAP`).
- **C3**: the language model must score the edition text at no less than 1.5 bits per letter (`C3_MIN_BITS`), so it cannot simply recite the text.
- `look` (no labels) and `oracle` (true labels, one round) bracket the loop; G1 and the two-run merge gate check that the reads reproduce.

Rule, frozen before the run: CLIMBS only if decoded `lm` round 3 beats both decoded `lm` round 0 and decoded `look`, each with the lower end of a 95 % interval (20,000 bootstrap draws of whole lines, seed 0) above 0; else DIES; any failed gate or control is VOID.

**PHerc. 1667, frozen preregistered test (25 Nov 2026): CLIMBS.** 449 boxes on 34 lines (edition columns 16 to 19 on segments w018 and w023), maps cut from the organizers' public 2.4 um ink maps.

| Read (decoded, 449 boxes) | Accuracy |
| --- | --- |
| `lm` round 0 | 0.6526 |
| `lm` round 1 | 0.7016 |
| `lm` round 3 | 0.6971 |
| `oracle` round 1 (true labels, ceiling) | 0.6882 |

- Primary: `lm` round 3 minus `lm` round 0, +0.0445 (95 % +0.0022 to +0.0882); `lm` round 3 minus `look`, +0.0668 (+0.0188 to +0.1151).
- Sham: `sham` round 3 minus round 0, +0.0000 (-0.0292 to +0.0298): the sham did not move.
- C1 and C2 passed for all four reads checked (raw `lm` round 3, decoded `lm` rounds 3 and 0, decoded `look`): between-line accuracy 0.0557 to 0.0824 against 0.6303 to 0.6971 on the boxes; neighbour share 0.0379 to 0.0624. C3: 2.2462 bits per letter over 312 letters. G1 and the merge gate agreed on 449 of 449 boxes.

Limits, read before quoting the result:

- **Reused truth, never held out.** The boxes were placed from the published edition, so where each letter sits and how many letters lie in each gap come from the truth; these boxes had been read before. The result is a PASS on reused truth with no level.
- **Best-case maps.** The ink maps came from an ink model trained on these segments' own labels.
- **The edition was revised since.** The boxes and C3 follow version 1 of the paper (arXiv 2606.29085v1). Version 2 (23 November 2026) revised the transcription; in columns 16 to 19 it changes the letters of one line of 45 (column 16, line 5 in version 1 and line 6 in version 2).
- **Thin margin.** The lower end of the gain over round 0 is +0.0022, and all of the gain came in round 1 (0.6526 to 0.7016); rounds 2 and 3 held or slipped (0.6971).
- **Model output.** Every letter read or decoded is model output, never a reading.

Claim label: Model output (letter reads on public ink maps of a published text), scored as a PASS on reused truth; boxes placed from the edition, not held out.

## Public boxes for PHerc. 1667

Our 449 boxes are not in this repository, so the run above cannot be repeated box for box. A public set can stand in for them: **[PHerc. 1667, letter by letter](https://github.com/nerln/pherc1667-letters)** by [nerln](https://github.com/nerln) (December 2026), offered in [issue 488](https://github.com/ChaseHendrick/Scrolls/issues/488). It gives the place of 1,517 letters of the published reading, and `data/boxes_38um.json` holds its boxes in this tool's format, on this tool's 38.4 um grid. Our thanks to nerln for making the set, for writing that file for this tool, and for checking the boxes with [letterclass-v1](letterclass.md) first.

Pin: commit [`a9087fe`](https://github.com/nerln/pherc1667-letters/tree/a9087fee64250f81b5f69e523ebb3980a162a25e) (30 December 2026). We read its JSON files and README, and ran none of its code.

| | Our test | pherc1667-letters at the pin |
| --- | --- | --- |
| Boxes | 449 on 34 lines | 1,628 on 14 segments; 631 in columns 16 to 19; **574 on 44 lines** in the four fold units of our test (270 clear, 304 damaged) |
| Who placed them | A program, from the edition | Two AI agents who knew the text, a third deciding where they differed; directed by one person |
| Edition | Version 1 of arXiv 2606.29085 | Version 2, so column 16's line numbers are one higher |
| Ink maps they were drawn on | The first version of June 2026, replaced since | The `-t2` version of November 2026, on a slightly larger canvas |
| License | Not public | The files hold the reading: CC BY-NC 4.0 (Angelotti et al. 2026). The boxes themselves are MIT |

Credit it as its author asks: "nerln, 2026. Text: Angelotti et al. 2026. Scan, segments and ink maps: Vesuvius Challenge."

The issue counts 653 letters in columns 16 to 19. That is the full table, `data/letters.csv`; the file for this tool leaves out 22 of them (21 with no visible ink and one unread trace).

Limits, from its README and our check of the files:

- **Use the `-t2` maps with these boxes**, as the commands below do. The organizers rendered both segments again on corrected surfaces in November 2026 and the first maps are superseded ([log](../logs/2026-11-18-open-data-r2-transforms.md)). The w018 canvas grew from 98,100 x 42,380 to 98,916 x 42,600 pixels, so on the first map a box at the right end of column 19 would sit about 1.6 mm, half a letter, off its letter.
- **No papyrologist has checked the boxes.** Whoever placed them knew the text, as with ours, so a result on them is reused truth, never held out.
- **Some boxes are wrong.** By the author's own check on letters seen on two segments, at least 6 % of the lines that can be tested are off somewhere, and 62 % of the rows lie on lines that cannot be tested.
- **Many letters are faint.** The author's read with letterclass-v1, over all 14 segments, names 79.5 % of the clear letters and 29.0 % of the damaged ones on the first guess (Community report). That is the classifier this loop starts from, so its start on these boxes is already known in part.
- **The same letter can have two boxes.** Column 17 lies on w018 and on w023. Over the whole file, 80 letters would have a box in both folds and train the models that read them, so `foldunits` refuses it. Name the units, as below.

The commands, from a clone's root (HC is the Hell-Char folder that holds `hellchar.csv` and `cliplets/`; `socratos-kn` as under Inputs):

```bash
git clone https://github.com/nerln/pherc1667-letters work/sl/letters
git -C work/sl/letters checkout a9087fee64250f81b5f69e523ebb3980a162a25e
python scripts/letters/selflabel/pherc1667.py foldunits --boxes work/sl/letters/data/boxes_38um.json --out work/sl/boxes-folds.json --units w018-c17,w018-c18,w018-c19,w023-c16
python scripts/letters/selflabel/pherc1667.py text --lines work/sl/letters/data/edition_lines.json --out work/sl/text.json

# the two public ink maps, version -t2 (731 MB), cut to the 38 um grid
B=https://vesuvius-challenge-open-data.s3.amazonaws.com/PHerc1667/segments
M=2.399um-0.22m-78keV-volume-20251217075048-t2-20260417190342-new_canon_autoresearch_recipe-tile256-stride128.tif
mkdir -p work/sl/tif work/sl/maps/w018 work/sl/maps/w023
curl -o work/sl/tif/w018.tif $B/20240304144031-w018_20240304144031_flatboi/ink-detection/PHerc1667-20240304144031-$M
curl -o work/sl/tif/w023.tif $B/20240304161941-w023_20240304161941_flatboi/ink-detection/PHerc1667-20240304161941-$M
python scripts/letters/eval_p1667_text.py cut work/sl/tif work/sl/cut w018 w023
mv work/sl/cut/w018.npy work/sl/maps/w018/map.npy
mv work/sl/cut/w023.npy work/sl/maps/w023/map.npy

python scripts/letters/selflabel/crops.py work/sl/boxes-folds.json work/sl/maps --out work/sl/crops.npz
python scripts/letters/selflabel/crops.py work/sl/boxes-folds.json work/sl/maps --shift-rows 0.5 --out work/sl/between.npz
python scripts/letters/selflabel/loop.py prep --boxes work/sl/boxes-folds.json --crops work/sl/crops.npz --between work/sl/between.npz --out work/sl/run

# from here on a GPU
python scripts/letters/reader_api.py fetch --into work/sl/o5
python scripts/letters/maplook.py read work/sl/run/unlab.npz --runs work/sl/o5/cb128,work/sl/o5/cs128s0,work/sl/o5/cs128s1 --device cuda --out work/sl/o5-ref.json
python scripts/letters/selflabel/loop.py loop --run work/sl/run --hc HC --o5 work/sl/o5 --lm socratos-kn --arms look,lm,sham,oracle:1 --ceiling --dev-truth work/sl/boxes-folds.json --ref-read work/sl/o5-ref.json --device cuda
python scripts/letters/selflabel/loop.py score --run work/sl/run --boxes work/sl/boxes-folds.json --text work/sl/text.json --out work/sl/score.json
```

**We have not run the test on these boxes, so there is no result yet.** On 30 December 2026 we ran `foldunits` and `text` on the two files at the pin, and `crops` and `prep` on the 574 boxes with random numbers in place of the ink maps: 574 crops of each kind on 44 lines, 285 boxes in fold A and 289 in fold B. No ink map was opened, no letter read and nothing trained. The rule for a run is written down in advance in [the draft preregistration](../prereg/2026-12-30-selflabel-public-boxes.md), with its cost.

## Commands and options

### `python scripts/letters/selflabel/loop.py prep`

```
usage: loop.py prep [-h] --boxes BOXES --crops CROPS --between BETWEEN
                    --out OUT [--exclude-segment EXCLUDE_SEGMENT]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--boxes` | required | Placed boxes JSON (Inputs); only `id`, `segment`, `column`, `line`, `index` are kept |
| `--crops` | required | maplook.py crop file of the boxes (from `crops.py`) |
| `--between` | required | The same, cut with `--shift-rows 0.5` |
| `--out` | required | Run folder to write |
| `--exclude-segment` | none | A segment no box may lie on (repeatable); `prep` stops when one does |

### `python scripts/letters/selflabel/loop.py loop`

```
usage: loop.py loop [-h] --run RUN --hc HC --o5 O5 --lm LM [--arms ARMS]
                    [--rounds ROUNDS] [--parallel PARALLEL]
                    [--max-steps MAX_STEPS] [--workers WORKERS]
                    [--device DEVICE] [--ref-read REF_READ]
                    [--dev-truth DEV_TRUTH] [--ceiling]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--run` | required | The run folder `prep` wrote; finished steps in `state.json` are skipped |
| `--hc` | required | Hell-Char data folder (`hellchar.csv`, `cliplets/`) for the fine-tunes |
| `--o5` | required | Folder holding the three letterclass-v1 runs `cb128`, `cs128s0`, `cs128s1` |
| `--lm` | required | Language model: a backend name (`socratos-kn`) or a model file (kit.greeklm `load`) |
| `--arms` | `look,lm,sham` | Arms in order; `ARM:N` sets that arm's rounds; `oracle` only last and with `--ceiling` |
| `--rounds` | `3` | Rounds per arm |
| `--parallel` | `6` | Fine-tunes run at once |
| `--max-steps` | none | Cap each fine-tune's steps (smoke runs) |
| `--workers` | none | Data loader workers per fine-tune (default: up to 8) |
| `--device` | `cpu` | Torch device for reads, such as `cuda` |
| `--ref-read` | none | A `maplook.py read` JSON of the same crops; round 0 must agree with it on at least 0.98 of boxes (G1) |
| `--dev-truth` | none | Boxes JSON with letters: the oracle arm's truth, or the synthetic rehearsal's |
| `--ceiling` | off | Allow the oracle arm on real boxes, as the ceiling |

### `python scripts/letters/selflabel/loop.py score`

```
usage: loop.py score [-h] --run RUN --boxes BOXES --out OUT [--rounds ROUNDS]
                     [--no-ceiling] [--text TEXT] [--lm LM] [--no-text-ok]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--run` | required | The run folder |
| `--boxes` | required | Boxes JSON with `letter`, `prev` and `next` (the truth) |
| `--out` | required | Score JSON to write |
| `--rounds` | `3` | Rounds of the `lm` and `sham` arms |
| `--no-ceiling` | off | Rehearsal only: no oracle arm to score |
| `--text` | none | Edition text JSON for C3 (Inputs) |
| `--lm` | `socratos-kn` | Language model for C3 |
| `--no-text-ok` | off | Rehearsal only: score without C3 |

### `python scripts/letters/selflabel/loop.py table`

```
usage: loop.py table [-h] --run RUN --boxes BOXES --out OUT
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--run` | required | The run folder |
| `--boxes` | required | Boxes JSON with letters |
| `--out` | required | Development table JSON (no verdict) |

### `python scripts/letters/selflabel/loop.py priors`

```
usage: loop.py priors [-h] --run RUN --boxes BOXES --out OUT [--o5 O5]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--run` | required | A synthetic rehearsal's run folder |
| `--boxes` | required | Its boxes JSON |
| `--out` | required | JSON comparing the `fit` and `emp` priors |
| `--o5` | none | The released O5 runs (their `config.json`), for round 0 |

### `python scripts/letters/selflabel/loop.py synth`

```
usage: loop.py synth [-h] --hc HC --lm LM --out OUT [--lines LINES]
                     [--noise NOISE]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--hc` | required | Hell-Char data folder |
| `--lm` | required | Language model that writes the synthetic text |
| `--out` | required | Folder for `boxes.json`, `crops.npz`, `crops-between.npz` and `hc-train/` |
| `--lines` | `60` | Synthetic lines |
| `--noise` | `0.35` | Noise added to each crop, as a share of 255 |

### `python scripts/letters/selflabel/pherc1667.py foldunits`

```
usage: pherc1667.py foldunits [-h] --boxes BOXES --out OUT [--units UNITS]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--boxes` | required | Placed boxes JSON |
| `--out` | required | Boxes JSON with `segment` set to `<segment>-c<column>` and `map_segment` kept |
| `--units` | every unit | Keep only these fold units, comma-separated, such as `w018-c17,w018-c18` |

### `python scripts/letters/selflabel/pherc1667.py merge`

```
usage: pherc1667.py merge [-h] --run-a RUN_A --run-b RUN_B
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--run-a` | required | Run folder of the look, lm and oracle arms |
| `--run-b` | required | Run folder of the sham arm, copied into run A |

### `python scripts/letters/selflabel/pherc1667.py score`

```
usage: pherc1667.py score [-h] --run RUN --boxes BOXES --text TEXT --out OUT
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--run` | required | Run A after `merge` |
| `--boxes` | required | `boxes-folds.json` |
| `--text` | required | Edition text JSON (C3) |
| `--out` | required | Score JSON |

### `python scripts/letters/selflabel/pherc1667.py text`

```
usage: pherc1667.py text [-h] --lines LINES --out OUT
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--lines` | required | Edition lines JSON, a list of `{column, line, letters, states, gap_before}`: `data/edition_lines.json` of pherc1667-letters |
| `--out` | required | Edition text JSON for `score --text`; a restored letter, an unread trace and each gap become `?`, sigma lunate |

`pherc1667.py prep`, `loop` and `table` pass their arguments to `loop.py` unchanged.

### `python scripts/letters/selflabel/crops.py`

```
usage: crops.py [-h] [--shift-rows SHIFT_ROWS] --out OUT boxes maps
```

| Option | Default | Meaning |
| --- | --- | --- |
| `boxes` | required | Placed boxes JSON with `box` and `line_pitch`, or the file `foldunits` wrote (cut from each box's `map_segment`) |
| `maps` | required | Folder of `<segment>/map.npy` or `map.png` |
| `--shift-rows` | `0.0` | Move every box down this many line pitches (`0.5`: the between-line control) |
| `--out` | required | maplook.py crop file to write |

### `python scripts/letters/maplook.py read`

```
usage: maplook.py read [-h] --runs RUNS [--device DEVICE] --out OUT dev
```

| Option | Default | Meaning |
| --- | --- | --- |
| `dev` | required | maplook.py crop file |
| `--runs` | required | Run folders, comma-separated |
| `--device` | `cpu` | Torch device |
| `--out` | required | JSON of `answers` and `logp` per box |

### `python scripts/letters/maplook.py report`

```
usage: maplook.py report [-h] [--vs VS] dev reads [reads ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `dev` | required | maplook.py crop file with letters |
| `reads` | required | One or more read JSON files |
| `--vs` | none | A rival's read for paired differences |

### `python scripts/letters/maplook_train.py train`

```
usage: maplook_train.py train [-h] --hellchar HELLCHAR --init INIT --out OUT
                              [--seed SEED] [--real REAL]
                              [--hold-out [HOLD_OUT ...]] [--epochs EPOCHS]
                              [--batch BATCH] [--lr LR] [--wd WD]
                              [--smooth SMOOTH] [--ema EMA] [--warmup WARMUP]
                              [--p-map P_MAP] [--p-blob P_BLOB]
                              [--real-repeat REAL_REPEAT]
                              [--max-steps MAX_STEPS] [--workers WORKERS]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--hellchar` | required | Hell-Char data folder |
| `--init` | required | An icdar_train run folder to start from |
| `--out` | required | Run folder to write |
| `--seed` | `0` | Seed |
| `--real` | none | maplook.py crop file whose boxes join training (the loop's pseudo-labels) |
| `--hold-out` | none | Scrolls of `--real` left out of training |
| `--epochs` | `8` | Epochs |
| `--batch` | `128` | Batch size |
| `--lr` | `0.0001` | Learning rate |
| `--wd` | `0.05` | Weight decay |
| `--smooth` | `0.1` | Label smoothing |
| `--ema` | `0.998` | Weight average decay |
| `--warmup` | `1` | Warm-up epochs |
| `--p-map` | `0.7` | Share of Hell-Char crops drawn in the ink-map look |
| `--p-blob` | `0.7` | Share of those drawn with `to_blob_map` rather than `to_mild_map` |
| `--real-repeat` | `20` | Times each `--real` box is repeated per epoch |
| `--max-steps` | none | Stop after this many steps |
| `--workers` | none | Data loader workers (default: up to 8) |

### `python scripts/letters/maplook_train.py smoke`

```
usage: maplook_train.py smoke [-h] --out OUT
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--out` | required | Folder for a three-step CPU run on random crops |

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `SL_SYNC` | none | A local folder; when set, `loop` copies the run folder there after each finished step |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `canon(ch)` | str | Nothing | Lunate and plain sigma as one letter `Σ` |
| `lines(boxes)` | list of `{unit, segment, ids, index}` | `KeyError` for a box without a geometry field | Boxes grouped by line in reading order; reads only geometry fields |
| `folds(lines_)` | dict segment to `"A"` or `"B"` | Nothing | Segments sorted, then alternately A and B |
| `OpenLM(model, max_order=None)` | A language model with `next_logprobs(histories)` over the 24 letters | Nothing of its own | A kit.knlm `KNModel` (such as socratos-kn) read with an open start: a history shorter than order minus 1 is scored by the lower orders only, never as a document's opening. `OpenLM.from_lm(lm)` wraps a kit.greeklm `KNModelLM` |
| `UnigramLM(logp)` | A language model | Nothing | The sham: one fixed distribution whatever came before. `UnigramLM.from_lm(lm)` takes a model's order-1 letter shares |
| `decode_line(emit, index, lm, beam=128)` | `(letters, posteriors)` for the line's boxes | Nothing of its own | `emit`: (n, 24) log-likelihoods at places `index`; places with no box carry no emission; beam search with the language model over every place |
| `box_posterior(best, o, emit_o, lm)` | numpy array of 24 probabilities | Nothing of its own | Posterior at place `o` with the rest of the best line held fixed: the box's emission plus the model's score of places `o` to `o` + order minus 1 |
| `decode(logp, prior, lines_, lm, beam=128)` | `{id: {letter, p}}` for boxes with a read | Nothing of its own | Emission is the read's log-probability minus `prior` |
| `empirical_prior(logp, ids)` | numpy array of 24 log shares | Nothing | The readers' mean prediction over `ids`; uniform when none is read |
| `pick(dec, ids, keep)` | `{id: letter}` | Nothing | The ceil(keep times n) boxes with the highest posterior, ties by id |
| `lm_text(letters)` | str | Nothing | Edition letters as the language model spells them: `?` and anything outside the 24 dropped, sigma lunate |
| `c3_bits(runs, lm, need=7)` | `(bits per letter or None, letters counted)` | Nothing of its own | Counts only letters whose `need` letters before them are known; `?` breaks the context |
| `raw_answers(logp)` | `{id: letter}` | Nothing | Each read's argmax |
| `accuracy(answers, truth, ids)` | float rounded to 4 places, or `None` | Nothing | Share of `ids` with a truth that are answered right |
| `paired(a, b, truth, lines_, n_boot=10000, seed=0)` | `{diff, ci95, boxes, lines}` | Nothing | Accuracy of a minus b on the same boxes, 95 % interval from resampling whole lines |
| `digest(obj)` | str, SHA-256 hex | `TypeError` for an object JSON cannot hold | Of the object's sorted-key JSON |

`ALPHABET` (plain sigma) is the classifier's letter order; `LM_ALPHABET` (lunate sigma) is the language model's.

## Inputs

- **Placed boxes** JSON: `{"boxes": [{"id", "segment", "column", "line", "index", "letter", "box": [y0, y1, x0, x1], "line_pitch", "prev", "next"}]}`, pixels on the 38 um grid of the map. `letter`, `prev` and `next` are read only by `crops.py` (stored in the crop file, then blanked by `prep`), `score` and the oracle arm. For PHerc. 1667 the 449 boxes were placed from the published edition on 24 Oct 2026; that file is not in this repository yet. Public boxes in this format: [Public boxes for PHerc. 1667](#public-boxes-for-pherc-1667).
- **Maps**: `<segment>/map.npy` (float, ink high). For PHerc. 1667, the organizers' public 2.4 um `new_canon_autoresearch_recipe` ink maps of w018 (`20240304144031`) and w023 (`20240304161941`) from `https://vesuvius-challenge-open-data.s3.amazonaws.com/PHerc1667/segments/`, cut whole to the 38 um grid with `scripts/letters/eval_p1667_text.py` `cut_whole`. The November test used their first version; the public boxes need the `-t2` version ([above](#public-boxes-for-pherc-1667)).
- **Crop files** (`crops.py`, maplook.py `save_dev`): compressed `.npz` with `ids`, `scroll`, `unit`, `letter`, `shapes` and `buf` (gray uint8 crops, dark ink on light).
- **Edition text** JSON for C3: `{"columns": {"COL": [{"line": N, "letters": "..."}]}}`, `?` for a lost letter. For PHerc. 1667, the transcription of arXiv 2606.29085v1: `python scripts/letters/p1667_text.py PAPER.pdf text.json` builds it from the [version 1 PDF](https://arxiv.org/pdf/2606.29085v1), with the same letters on all 177 lines as the text the test used (30 Dec 2026). `pherc1667.py text` builds one from the edition file of pherc1667-letters, which follows version 2.
- **O5**: the letterclass-v1 runs `cb128`, `cs128s0`, `cs128s1` (`python scripts/letters/reader_api.py fetch`, CC BY 4.0).
- **Hell-Char**: the clone at commit aeef8466 (`hellchar.csv`, `cliplets/`).
- **socratos-kn**: build it yourself, `python -m kit.socratoslm build GREEK_DIR work/letters/socratos-kn.npz --order 8`, where GREEK_DIR is the `greek/` folder of the Socratos release v2026.10.28. It is CC BY-SA 4.0 derived, so no model file is shipped. The model the test used (sha256 `0616a4f3935d42acd8b8feace0e77cbcabd1ed09ca79c9268b6967c9f2973fd6`, 32,776,742 training letters) also cut spans shared with local reference texts that are not in this repository, so a rebuild is close but not byte-identical (`kit/data/socratos-exclude.json`, `references`). Set `KIT_GREEKLM_DIR` to the folder that holds it.

## Outputs

`score` writes one JSON and logs the verdict:

| Field | Type | Meaning |
| --- | --- | --- |
| `boxes`, `lines` | int | Boxes and lines scored |
| `gates` | object | `missing` (share of boxes without a read or decode, per file), `nonfinite`, `g1` and `g1_ok`, `reads_ok`, `c3_bits_per_letter`, `c3_letters`, `c3_ok`; for PHerc. 1667 also `jobs_agree` and `jobs_ok` |
| `rounds` | object | Per arm, per round: `raw` and `decoded` accuracy |
| `primary` | object | `lm_r3_minus_lm_r0` and `lm_r3_minus_look`: `diff`, `ci95`, `boxes`, `lines` |
| `secondary` | object | S1 to S5 paired differences, deciding nothing |
| `ceiling` | object | `oracle_r1_minus_look`, `oracle_r1_minus_lm_r0` |
| `controls` | object | Per read: `accuracy`, `between_accuracy`, `neighbour_share`, `between_control`, `neighbour_control` |
| `verdict` | str | `CLIMBS`, `DIES` or `VOID` (`why` says which gate) |
| `digest` | str | SHA-256 of the record |

| Exit code | Meaning |
| --- | --- |
| `0` | The step finished; for `score`, read `verdict` |
| `1` | A `VOID` or training stop raised as `SystemExit` with a message (Failure modes) |
| `2` | Wrong arguments |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `VOID: a box lies on SEGMENT` | A box sits on a segment named with `--exclude-segment` | Fix the boxes or the exclusion; the run is void |
| `N letters are too few for a batch of B: lower --batch or give more` | `maplook_train.py train` with fewer items than `--batch` | Lower `--batch`, or give more letters |
| `on real boxes only the oracle ceiling arm, and it runs last` | `--ceiling` with a shuffle arm, or the oracle arm not last | Put `oracle:1` last in `--arms` |
| `shuffle runs on the synthetic rehearsal only; oracle on real boxes only as --ceiling` | A truth arm on real boxes without `--ceiling`, or shuffle on real boxes | Use `--ceiling`, or the synthetic rehearsal |
| `VOID: round-0 read agrees AGREE with the reference read, under 0.98` | The loop's round 0 does not reproduce `--ref-read` | Check the weights, crops and torch versions |
| `training NAME failed (CODE); see DIR/NAME.log` | A fine-tune exited non-zero | Read the log; the other fine-tunes were stopped |
| `N letter(s) of column C have a box in both folds, so they would train the models that read them: keep one segment per column with --units` | `foldunits` on boxes where one column lies on two segments that fall in different folds | Name the units to keep with `--units` |
| `column C line L: N letters but M states` | `text` on an edition file whose line has not one state per letter | Fix that line, or fetch the file again at the pinned commit |
| `no box lies on UNIT` | A unit named with `--units` is not in the boxes file | Check the spelling: `<segment>-c<column>` |
| `TypeError: list indices must be integers or slices, not str` from `score --text` | The edition file of pherc1667-letters was given as it is | Convert it first with `pherc1667.py text` |
| `run A already holds a sham arm` | `merge` ran twice | Start from a clean run A copy |

## How it works

1. `prep`: group boxes into lines (`lines`), split them into folds (`folds`), and write the crops with every letter blanked.
2. Round 0: the three O5 runs read every box and its between-line crop; the mean log-probabilities are the read.
3. Decode (`decode_fold`): each fold's lines with that fold's readers' prior `PRIOR = "fit"` (the class counts they were fitted on), beam `BEAM = 128`, the language model read through `OpenLM` with an open line start. A place with no box carries only the language model.
4. Pick: for each fold, the top `KEEP = 0.6` of the other fold's boxes by posterior become pseudo-labels.
5. Fine-tune each O5 run from its released weights with `maplook_train.py train` defaults (8 epochs, Hell-Char in the map look, pseudo-labelled boxes repeated 20 times), read the fold, decode again. `ROUNDS = 3`.
6. `look` runs one fine-tune with no pseudo-labels; `sham` the same loop with `UnigramLM`; `oracle` one round with true letters for the boxes `lm` round 0 keeps.
7. `score`: accuracies, paired differences (`N_BOOT = 20000`, `SEED = 0`), controls (`BETWEEN_GAP = 0.25`, `NEIGHBOUR_GAP = 0.15`, `C3_MIN_BITS = 1.5`, `C3_NEED = 7`), gates (`REF_AGREE = 0.98`, `MAX_MISSING = 0.01`) and the verdict.

For PHerc. 1667, `pherc1667.py` sets folds by edition column (only two segments hold boxes): fold A w018 columns 17 and 19 (228 boxes), fold B w018 column 18 and w023 column 16 (221). The sham arm ran as a second run, joined by `merge`, which requires the two runs' round-0 reads to agree on at least `JOBS_AGREE = 0.98` of boxes.

## Cost and time

On 25 Nov 2026 the PHerc. 1667 run took 1,591 s (look, lm, oracle) and 1,030 s (sham) on two RTX Pro 6000 Hugging Face Jobs (the run's logs). The CPU steps take seconds. Fine-tunes need a GPU: run the loop as a Hugging Face Job, never on a laptop CPU. Memory: Not measured.

## For agents

- **Command:** `python scripts/letters/selflabel/pherc1667.py score --run RUN_A --boxes boxes-folds.json --text text.json --out score.json` after `prep`, `loop` (two runs) and `merge`.
- **Parse:** `verdict`; `primary.lm_r3_minus_lm_r0.ci95` and `primary.lm_r3_minus_look.ci95`; `controls.*.between_control`; `gates`.
- **Rerun:** `loop` skips steps listed in `RUN/state.json`; `score` overwrites its `--out`; `merge` refuses a second sham.
- **Success:** exit 0 and `verdict` `CLIMBS` with both lower ends above 0 and every gate true.
- **Not a pass:** a CLIMBS on boxes placed from an edition is reused truth, never held out; a decoded accuracy with no sham and no between-line control; any run with `--no-ceiling` or `--no-text-ok` (rehearsal only).
- **Go-ahead:** renting a GPU for the loop, and posting any read or number.
- **Never:** call a decoded letter a reading; ship a socratos-kn model file; read truth before `score`.

## Tests

`python -m unittest tests.test_selflabel tests.test_sl1667 tests.test_maplook` covers the line decode, the open-start and sham models, folds, pick, paired scores, C3, fold units and their two refusals, the edition text converter, the merge gate, score's VOID without the merge record, crops and `prep`'s blanking, and the map looks. They do not run a fine-tune or read with real weights.

## History

- 2026-12-30: public boxes for PHerc. 1667 ([issue 488](https://github.com/ChaseHendrick/Scrolls/issues/488)): `foldunits --units` and its refusal of a letter in both folds, `text`, and `crops.py` on the file `foldunits` writes.
- 2026-11-29: public package of the loop, the PHerc. 1667 wrapper, crops and maplook scripts, on public main `2423b8d`.

## Related

- [letterclass](letterclass.md): the O5 classifier the loop fine-tunes.
- [pherc1667-letters](https://github.com/nerln/pherc1667-letters) by nerln: the public letter boxes of PHerc. 1667.
- [greeklm](greeklm.md): loads `socratos-kn` by backend name.
- [letters-training](letters-training.md): other letter benchmarks.
