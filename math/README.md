# Lean proofs

Machine-checked proofs of the rules explained in [docs/theorems/](../docs/theorems/README.md). All of it is known mathematics. Lean 4.37.0-rc2, Mathlib `07be4bec`.

| File | Main theorems | Page |
| --- | --- | --- |
| `LoopRule.lean` | `existsUnique_of_closedWalksZero`, `hole_counterexample` | [Loop rule](../docs/theorems/loop-rule.md) |
| `WrongJoins.lean` | `detect`, `decode_unique`, `ambiguous_ring` | [Loop rule](../docs/theorems/loop-rule.md) |
| `CutRule.lean` | `cut_rule` | [Cut rule](../docs/theorems/cut-rule.md) |
| `Drift.lean` | `radius_err`, `arcLen_err` | [Rolled sheet](../docs/theorems/rolled-sheet.md) |
| `RolledSheet.lean` | `kr_le_max`, `rollLength_ge`, `rollLength_le` | [Rolled sheet](../docs/theorems/rolled-sheet.md) |
| `Involute.lean` | `turn_gap_length`, `length_eq_area` | [Rolled sheet](../docs/theorems/rolled-sheet.md) |
| `BH.lean`, `BY.lean`, `Holm.lean` | `bh_fdr`, `by_fdr`, `holm_fwer` | [False finds](../docs/theorems/false-finds.md) |
| `AucTail.lean`, `SampleLB.lean` | `wrong_call`, `missed`, `enough`, `lecam` | [Enough samples](../docs/theorems/enough-samples.md) |

## Build

Install [Lean](https://lean-lang.org/install/), then, in this folder:

```bash
lake exe cache get        # ready-built Mathlib, about 8 GB on disk
lake build                # the eleven files, up to a few minutes
lake env lean Axioms.lean # what every theorem rests on
```

The last command may name only `propext`, `Classical.choice` and `Quot.sound`, the three standard axioms of Lean. `sorryAx` there would mean a gap in a proof. The build prints style warnings; none is about a gap.

`examples/cut_rule.py` needs only Python.

No human expert has reviewed these files.
