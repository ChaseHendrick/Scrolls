# Preregistration (draft): does the self-label loop climb again on public letter boxes of PHerc. 1667?

**Status: DRAFT, not frozen, nothing run** (30 December 2026). No ink map was opened and no letter was read or decoded for this test. Freeze it by a commit that changes this line, before the first read; until then there is no result. Corrected the same day, before any run: the first draft named the first version of the two ink maps, and the boxes were drawn on the `-t2` version.

Tool: [selflabel](../tools/selflabel.md), method selflabel-v1, unchanged. Asked for in [issue 488](https://github.com/ChaseHendrick/Scrolls/issues/488) by nerln, who made the boxes.

## 1. Question

On placed letter boxes that anyone can fetch, is the language-model-corrected read after three self-label rounds more accurate than both the corrected read of the released classifier (round 0) and the same fine-tune with no pseudo-labels (`look`)?

Our November test on 449 boxes of the same scroll said CLIMBS, with a thin margin (+0.0445, 95 % +0.0022 to +0.0882). Those boxes are not public. These are.

## 2. Inputs, pinned

| Input | Pin |
| --- | --- |
| [pherc1667-letters](https://github.com/nerln/pherc1667-letters) | commit `a9087fee64250f81b5f69e523ebb3980a162a25e` |
| `data/boxes_38um.json` | sha256 `97dfdb132ef4dfb8ac9d31ce29d9fdf8eff1138e37a30c1650092723a8e8c3ac` |
| `data/edition_lines.json` | sha256 `468d5543408b4e80abd7eed3c03554af4b5b86849bab105cf14523f5c215859a` |
| `boxes-folds.json` (`foldunits --units w018-c17,w018-c18,w018-c19,w023-c16`) | sha256 `d54be6268e03a076172518766e88b38b7aab1fee11aec01b7440bf8daadad6ee` |
| `text.json` (`pherc1667.py text`) | sha256 `eb1ec891aeddae8c994fbc8e2480327785498f289e1a412292c097d839d5db41` |
| Ink map of w018 (`new_canon_autoresearch_recipe`, 2.399 um, version `-t2`) | 342,712,898 bytes, S3 ETag `8d1f553e2ff065a283aeb8f3fab1b43c-41`; its sha256 is recorded at the freeze |
| Ink map of w023 (the same recipe and version) | 388,706,483 bytes, S3 ETag `a5a556325ab75700b1190d86452924d3-47`; its sha256 is recorded at the freeze |
| Classifier, Hell-Char, language model | As in the tool's page: letterclass-v1, Hell-Char at aeef8466, `socratos-kn`; its sha256 is recorded at the freeze |

The files of the set that hold the reading are CC BY-NC 4.0 (text: Angelotti et al. 2026, arXiv 2606.29085; boxes: nerln).

**Which maps.** The set's README says its boxes were drawn on the `-t2` maps, which replaced the first ones in November 2026 on a slightly larger canvas. Our November test used the first ones, so the maps differ from that test as well as the boxes. On the first map a box at the right end of w018 column 19 would sit about half a letter off.

**Which boxes.** The four fold units of the November test: w018 columns 17, 18 and 19, w023 column 16. That gives 574 boxes on 44 lines (270 clear, 304 damaged): 285 in fold A (w018 columns 17 and 19) and 289 in fold B (w018 column 18, w023 column 16). Every box of these units is used, damaged ones included. w023 column 17 (57 boxes) is left out: 31 of its letters are also in w018 column 17, and a letter counted twice makes the interval too narrow. The choice was made from the list of boxes and the edition alone.

## 3. What is already known

- The scroll, its edition and these four columns are the ones of the November test. This is **reused truth, never held out**.
- The author read all 1,628 boxes of the set with letterclass-v1, the classifier the loop starts from: 79.5 % of 572 clear letters and 29.0 % of 1,056 damaged ones right on the first guess (Community report, README at the pin). We have not looked at that file's answers for these columns.
- The boxes were drawn by AI agents who knew the text; no papyrologist has checked them. By the author's own check at least 6 % of the lines that can be tested are off somewhere.
- The ink maps come from a model trained on these segments' own labels: a best case.

## 4. Method, decision and controls

As frozen in November and written in the tool's page, with no option changed: folds by edition column, arms `look`, `lm` (three rounds), `sham` (three rounds) and `oracle` (one round, last), 60 % of the other fold's boxes as pseudo-labels. One run holds all four arms, so there is no merge gate.

- **CLIMBS** only if decoded `lm` round 3 beats both decoded `lm` round 0 and decoded `look`, each with the lower end of a 95 % interval (20,000 bootstrap draws of whole lines, seed 0) above 0. Else **DIES**.
- **VOID** if a gate or control fails: G1 (round 0 agrees with a separate read of the same crops on at least 98 % of boxes), C1 (boxes beat between-line crops by at least 0.25), C2 (neighbour share at least 0.15 below accuracy), C3 (at least 1.5 bits per letter on the edition text), a missing or non-finite read, or an input whose sha256 differs.
- The sham arm is reported beside the result. If it climbs as much as `lm`, the gain is not the language model's.

One run. The outcome is added below whatever it is, with every control. It is not pooled with the November test and does not replace it. No decoded letter is a reading.

## 5. Power

The November interval was about 0.043 either side on 34 lines. On 44 lines the same spread gives about 0.038 (Interpretation), so a gain of the November size (0.0445) would clear 0 only narrowly. Over half of these boxes are damaged, so more pseudo-labels may be wrong. A DIES would be weak evidence against the loop.

## 6. Cost, and why it has not run

- **CPU: no.** The run is 45 fine-tunes, 45,432 steps of 128 crops. That is over 12 hours even at one second a step, and a ConvNeXt step of that size takes a CPU far longer.
- **GPU:** the November run took 2,621 s in all on RTX Pro 6000 cards (43,584 steps). By step count this one needs about 46 minutes on one such card, about 2.20 USD at November's hourly price. Stop it at 70 minutes.
- **What it waits for:** the owner's go-ahead for a paid run, and a clearance of its inputs under our own data rules.

## Outcome

None. Not run.
