# planeorder: record which layer order an ink map was made in, and check how that order was chosen

`python -m kit.planeorder` writes and checks the `plane_order` block of the [plane order standard](../standards/plane-order.md): in a segment folder's `ink-detections.json` records and in sidecars beside villa prediction files.

| Field | Value |
| --- | --- |
| Id | `planeorder` |
| Status | Experimental |
| Kind | kit entry point, kit module |
| Area | Records and provenance |
| Run | `python -m kit.planeorder check`, `python -m kit.planeorder set`, `python -m kit.planeorder template` |
| Code | `kit/planeorder.py` |
| Tests | `tests/test_planeorder.py` |
| Needs | Python 3.10 or newer; standard library only (`kit.villafmt` for its file write and its reading of villa names) |
| Runs on | Any CPU; the 28 tests take under a second (2 Jan 2027, cloud container) |
| Network | None |
| Writes | `check`, `template`: nothing. `set`: the `plane_order` key of the matching record in `SEGDIR/ink-detections.json`, and `SEGDIR/preds/NAME.tif.json` for a villa prediction file or with `--sidecar` |
| Go-ahead | Not needed. Local files only |
| Released | Public `main` since 2027-01-02 |
| Checked | 2027-01-02 against commit `6f97f6f` |

## What it does

An ink model reads a segment's layers in an order, and the map made in the other order is its usual control. `planeorder` keeps that choice with the map: the order (`forward` or `reversed` against the stored stack), how it was chosen (labels, a check without labels, both, or assumed), and the evidence. `check` refuses a block whose evidence prefers the other order.

## When to use it

Every time an ink map is added to a segment folder's list (`python -m kit.villafmt inkmap add`) or written as a villa prediction, and before a map is shared. VC3D does not show the block; the [standard](../standards/plane-order.md#the-block) says what VC3D reads.

## Quick start

```bash
python -m kit.planeorder template
```

```bash
python -m kit.planeorder set SEGDIR ink/map.png --order forward --chosen-by labels --model my-model --layers 10 27 --auc-forward 0.71 --auc-reversed 0.52 --labels-source my-labels/a
```

```bash
python -m kit.planeorder check SEGDIR
```

## Checks and controls

Claim label: Model output (metadata about model output; the block records how a layer order was chosen, not a reading)

Each rule can fail: labels, or a check without labels, that prefer the other order are refused; `both` with the two disagreeing is refused; AUCs under 0.02 apart give an "undecided" warning; `assumed` warns that nothing checked the order; a villa file named for the other direction is flagged as the control. The tests feed each of these.

## Commands and options

| Command or option | Meaning |
| --- | --- |
| `check SEGDIR [--json]` | Every record of `ink-detections.json` and every `preds/*.tif` of the folder; exit 0 only when all are present and valid |
| `set SEGDIR MAP` | Write one block for MAP (refused when MAP has no record and is not under `preds/`, unless `--sidecar`) |
| `--order` | `forward` or `reversed` |
| `--chosen-by` | `labels`, `without-labels`, `both` or `assumed` |
| `--model`, `--layers START END` | The model and its layer window |
| `--auc-forward`, `--auc-reversed`, `--labels-source`, `--pixels` | The label evidence |
| `--check-method`, `--check-forward`, `--check-reversed`, `--check-lower-is-ink`, `--check-source` | The evidence that needs no labels |
| `--sidecar` | Also write `MAP.json` beside the map |
| `template` | Print an example block |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `validate(block, file_name=None)` | `(errors, warnings)`, two lists of strings | nothing | The rules above; `file_name` adds the villa-direction check |
| `build(order, chosen_by, model, layers, ...)` | a block (dict) | nothing | Fills `labels` and `without_labels` for the evidence `chosen_by` names |
| `set_block(segdir, map_path, block, sidecar=None)` | `{"written", "warnings", "block"}` | `PlaneOrderError` | Refuses a block that fails `validate`, or a map with no record that is not under `preds/` |
| `check(segdir)` | the report dict (`ok`, `errors`, `missing`, `items`) | `PlaneOrderError` on a malformed `ink-detections.json` | Read-only |
| `template()` | an example block | nothing | |
| `main(argv=None)` | exit code | nothing | The command line |

## Inputs

A segment folder with `ink-detections.json` and optionally `preds/`.

## Outputs

| Exit code | Meaning |
| --- | --- |
| `0` | `check`: every map has a valid block; `set`, `template`: written or printed |
| `1` | `check`: a block is missing or fails a rule |
| `2` | Bad arguments, a block that fails a rule at `set`, or an unknown map |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `labels prefers forward, but order says reversed` | The label AUCs favor the other order | Fix `--order`, or check that the AUCs were not swapped |
| `both: the labels and the check without labels disagree` | The two pieces of evidence point different ways | Record one with its own `chosen_by`, or look again |
| `... is in no ink-detections.json record of ... and is not a preds/ file: register it first (python -m kit.villafmt inkmap add), or pass --sidecar` | The map was never registered | `python -m kit.villafmt inkmap add` first, or `--sidecar` |
| `is not a JSON array` | `ink-detections.json` is malformed | Fix it with `python -m kit.villafmt inkmap check` |
| `... is not a file, so it gets no sidecar` | The name is mistyped, or the map is not there | Check the path |
| `... lies outside ..., so it gets no sidecar` | The map, or what a link points to, is not inside `SEGDIR` | Give the segment folder that holds the map |
| `... is not a JSON object; fix or move it first` | The sidecar beside the map holds something else | Look at the file, then fix or move it |
| `AUCs were given: use --chosen-by labels or both` | The AUCs would not be recorded | Change `--chosen-by`, or leave the AUCs out |
| `--check scores were given: use --chosen-by without-labels or both` | The scores of the check would not be recorded | Change `--chosen-by`, or leave them out |
| `kit planeorder: ...` on stderr, exit code 2 | `set` refused a block, a map, or an unreadable file; the rest of the line says which | Fix what the line names and rerun |

## How it works

Pure JSON rules; `set` rewrites the record in place with `kit.villafmt`'s atomic write and keeps every other key.

## Cost and time

Instant.

## For agents

- **Command:** `python -m kit.planeorder check SEGDIR --json`.
- **Parse:** `ok`, `errors`, `missing`, and `items[].status` (`ok`, `error`, `missing`) with `items[].errors` and `items[].warnings`.
- **Rerun:** `check` and `template` are read-only; `set` replaces the block of one map and keeps every other key.
- **Success:** exit 0 from `check`: every map has a valid block.
- **Not a pass:** a block with only warnings (undecided, assumed) passes `check`; read the warnings before treating the order as settled.
- **Go-ahead:** Nothing.
- **Never:** write an order its own evidence contradicts; describe an ink map as a reading.

## Tests

`python3 -m unittest tests.test_planeorder`

## History

- 2027-01-02: first public release, record version 0.1, prepared from commit `6f97f6f`.

## Related

- [Plane order standard](../standards/plane-order.md): the record and its rules.
- [auc](auc.md): the AUC of a map and of its reverse-depth control.
