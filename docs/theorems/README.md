# Rules for scroll work, checked by computer

Five short pages on known mathematics that scroll work leans on. None of it is new. Each page says what the rule is, what it assumes, what it cannot tell you on a real scroll, and who proved it first. "Proved in Lean" means that the proof assistant [Lean](https://lean-lang.org) checked every step from the stated assumptions. It does not check that a scroll meets the assumptions.

No human expert has reviewed these pages.

| Page | In one sentence | State of the proof |
| --- | --- | --- |
| [Loop rule and wrong joins](loop-rule.md) | Sheet numbers exist exactly when every closed loop of counts adds to zero, and a well connected map shows its wrong joins. | Lean; two short steps argued by hand, not computer-checked |
| [Cut rule](cut-rule.md) | The whole numbers that disagree least with the counts are the true ones exactly when, on every cut, fewer than half of the counts are wrong in the same direction. | Lean |
| [Drift and the rolled sheet](rolled-sheet.md) | A small error in every gap grows with the square of the number of turns, and an ideal roll has an exact length. | Lean, starting from standard curve formulas |
| [False finds](false-finds.md) | Three standard rules keep the share, or the chance, of false finds under a limit you choose. | Lean |
| [Enough samples](enough-samples.md) | How many independent samples a comparison by AUC needs. | Lean; for each count one or two short steps argued by hand, not computer-checked |

The tool [curvledger](../tools/curvledger.md) rests on a short argument on its own page, argued by hand, not computer-checked.

The Lean files and how to build them: [math/](../../math/README.md).
