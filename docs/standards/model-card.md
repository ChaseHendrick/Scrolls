# Scroll model card standard, version 0.1

A short form for the page of an ink or surface model: its license, its training scans, what to feed it, how to run it and where it fails. Anyone can follow it, and `python -m kit.modelcard check` ([page](../tools/modelcard.md)) says what a card is missing.

Status: draft, 1 January 2027. The form may change before 1.0; each card names the version it follows.

## Why

Someone who downloads an ink or surface model needs five answers before the first run: may I use it, what has it seen, what do I feed it, how do I run it, and where does it fail. Model cards often answer these in prose, each in its own way. A missing answer costs a run, or worse, gives a map that looks fine and is wrong. One reported case: the text of a card, its example code and the comments in the model's code described the input scaling in three ways, and maps made by each, as the reporter read them, came out saturated ([villa issue 1659](https://github.com/ScrollPrize/villa/issues/1659), opened 31 August 2026 and since closed, Community report). A later comment there showed that the card's text was right, but left out that the library also divides by 255.

## The form

The card stays an ordinary Hugging Face `README.md`. Two parts are read by a program:

1. **The front matter**, with the keys the Hub already knows ([model cards](https://huggingface.co/docs/hub/model-cards), read 1 January 2027). `license` is required. `base_model`, `library_name`, `pipeline_tag` and `datasets` are optional.
2. **One fenced block** that opens with ` ```json scroll-model-card `, for what the Hub has no key for.

Everything else in the card is free text. Paste this and replace every `FILL_IN`:

````markdown
---
license: FILL_IN              # a Hugging Face identifier, such as cc-by-nc-4.0
library_name: FILL_IN         # optional: what loads the file, such as pytorch
pipeline_tag: FILL_IN         # optional: such as image-segmentation
tags:
- vesuvius-challenge
---

# FILL_IN: the model's name

FILL_IN: two sentences on what it does and when to use it.

Its maps are model output, not a reading.

## Model card data

```json scroll-model-card
{
 "scroll_model_card": "0.1",
 "weights": [
  {"file": "FILL_IN", "sha256": "FILL_IN"}
 ],
 "base_models": [
  {"name": "FILL_IN", "license": "FILL_IN"}
 ],
 "training": {
  "volumes": [
   {"scroll": "FILL_IN", "scan_id": "FILL_IN", "voxel_um": "FILL_IN"}
  ],
  "data_license": "FILL_IN",
  "label_source": "FILL_IN",
  "held_out": [
   {"scroll": "FILL_IN"}
  ]
 },
 "input": {
  "kind": "FILL_IN",
  "shape": ["FILL_IN"],
  "axes": "FILL_IN",
  "layers": "FILL_IN",
  "depth_order": "FILL_IN",
  "dtype": "FILL_IN",
  "value_range": ["FILL_IN", "FILL_IN"],
  "normalization": "FILL_IN",
  "voxel_um": ["FILL_IN", "FILL_IN"]
 },
 "output": {
  "meaning": "FILL_IN",
  "is_a_reading": false
 },
 "run": "FILL_IN",
 "known_failures": ["FILL_IN"]
}
```
````

Add a row to `weights`, `base_models`, `training.volumes` or `training.held_out` for each further item. Leave out `layers` when `input.kind` is `ct-volume` or `other`.

## Required fields

The list is short on purpose. Each field is there because a user needs it:

| Field | Why a user needs it |
| --- | --- |
| `license` | What a user may do with the weights (front matter) |
| `scroll_model_card` | The version of this form |
| `weights` | Which files the card is about |
| `weights[].file` | Which file to load |
| `weights[].sha256` | Shows that the file is the one described |
| `base_models` | What the model started from or learned from ([] when nothing) |
| `base_models[].name` | Where the parent's own terms and training data can be read |
| `base_models[].license` | The parent's terms can limit this model |
| `training.volumes` | A score on a scroll it trained on is not a test |
| `training.volumes[].scroll` | A score on a scroll it trained on is not a test |
| `training.volumes[].scan_id` | One scroll has several scans, with different energy and voxel size |
| `training.volumes[].voxel_um` | The voxel size the model learned at |
| `training.data_license` | The terms of the scans and labels can limit the weights |
| `training.label_source` | Labels made by another model are not independent truth |
| `training.held_out` | Where a fair score can be measured ([] when nothing was held out) |
| `training.held_out[].scroll` | Where a fair score can be measured |
| `input.kind` | Rendered layers of a surface, or raw CT |
| `input.shape` | The array size the network takes |
| `input.axes` | Which axis is depth |
| `input.layers` | How many layers of a surface volume it reads |
| `input.depth_order` | A wrong layer order can hide ink |
| `input.dtype` | The type of the stored values |
| `input.value_range` | The values it expects before normalization |
| `input.normalization` | A wrong divisor gives saturated maps that look like output |
| `input.voxel_um` | The voxel sizes it should be run at |
| `output.meaning` | What the numbers mean, and which way is ink or surface |
| `output.is_a_reading` | Must be false: a map is model output, not a reading |
| `run` | One command that starts from the files named here |
| `known_failures` | Where not to trust it |

## What to write

| Field | Values |
| --- | --- |
| `license` and every other license | A [Hugging Face identifier](https://huggingface.co/docs/hub/repositories-licenses), such as `cc-by-nc-4.0`. In the block, `other: NAME` is allowed for terms that have none |
| `weights[].file` | The path inside the model folder |
| `base_models` | Every model this one was fine-tuned from, distilled from, or needs at run time. `[]` when it was trained from scratch |
| `training.volumes[].scan_id` | The scan's id in the open data, the number its volume name starts with, in quotes |
| `training.volumes[].voxel_um` | Micrometers, as the model read it: after downsampling, not the scan's own size |
| `training.volumes[].part`, `training.held_out[].part` | Optional. Which segments or slices, when one scroll was used for both |
| `training.data_license` | One license, or a list: the scans and the labels |
| `training.label_source` | Who or what made the labels: a person, a photograph, or another model (name it) |
| `training.held_out` | Scrolls or parts the model never saw, in training or in choosing it. `[]` when there are none |
| `input.kind` | `surface-volume` (layers rendered along a surface), `ct-volume` (raw CT), or `other` |
| `input.shape`, `input.axes` | The array the network takes and one letter for each axis, from N C T Z Y X. Z is depth. A free size is `"any"` |
| `input.depth_order` | `forward` or `reversed` (the order it needs: the layers as stored, or the last one first), `test-both` (the right order differs by surface), `no-effect` (tested, and it does not matter), `not-applicable` (raw CT) |
| `input.dtype`, `input.value_range` | The stored values, before normalization: `uint8` and `[0, 255]`, or `[0, 200]` when higher values are clipped |
| `input.normalization` | The exact step from those values to the network's input, or `none` |
| `input.voxel_um` | Smallest and largest voxel size to run it at, in micrometers |
| `output.meaning` | What one value means, its range, and which way is ink or surface |
| `output.is_a_reading` | Always `false`. An ink map is model output, not a reading |
| `run` | One command that uses the files named in `weights` |
| `known_failures` | Sentences. Scans, surfaces or settings where it did badly |
| `explained` | Optional: a reason for a `CHECK` line, under `license` or `voxel_um` |

**"unknown" is an honest answer.** Write it for anything you cannot know, such as the license of a base model whose page states none. The checker reports it as a gap, so a reader sees it too. It never passes silently, and it is better than a guess.

## What the checker refuses

`python -m kit.modelcard check PATH` prints one line for each finding.

| Kind | Meaning |
| --- | --- |
| `MISSING` | A required field is absent or empty |
| `PLACEHOLDER` | `FILL_IN`, `TODO` or the Hub's own "More Information Needed" was left in. The raw form is refused at every slot |
| `UNKNOWN` | The author wrote "unknown" |
| `WRONG` | A sha256 that is not 64 hex digits, a voxel size in millimeters or nanometers, a field name that is not in the form, a wrong type |
| `CONFLICT` | Two statements disagree: a training scroll that is also held out, a value range the dtype cannot hold, a layer count that differs from the shape, a `base_model` the block does not list, a file in the folder with another sha256 |
| `CHECK` | A person must look: the card's license is more open than that of its data or base model, or the model is to be run at a voxel size it never trained at. A reason under `explained` turns it into a note |
| `NOTE` | Worth knowing, not a gap |

A license line says "check", because the checker compares names of licenses and knows nothing of permissions given elsewhere. It is not legal advice.

## Limits

- The checker reads what a card says. It cannot tell whether that is true.
- It reads the small part of YAML a card needs, and refuses the rest in the keys it uses. Other front matter keys are skipped and named.
- It knows some spellings of a scroll (`PHerc. Paris 4`, `PHercParis4`, `Scroll 1`), not every alias, and not which fragments came from which scroll.
- How the Hub's page shows the word after `json` on the block's first line was not tested.

## Open questions for the community

- Whether the block should live in the front matter instead. It is in the text so that people see it too.
- Whether `held_out` should name the test that was run there.
