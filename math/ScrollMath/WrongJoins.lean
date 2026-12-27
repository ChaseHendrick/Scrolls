import Mathlib
import ScrollMath.LoopRule

/-!
# Wrong joins: how many can be seen, and how many have one best explanation

Patches are the vertices of a connected graph `G`; an edge is a join between two patches, with the
sheet offset recorded across it. A wrong join adds an error `η` to the recorded offset. A loop
check sums the offsets around a closed walk, and the true offsets cancel there (take the turn
around the core out first, see `LoopRule`).

Counting. `wt η` counts oriented edges with a nonzero error, so one wrong join counts twice. `L`
is a number such that every nonconstant relabelling of the patches changes at least `L` oriented
edges. If at least `c` joins must be cut to split the map, then `L = 2 c` works; that translation
is a remark, not a theorem in this file.

* `detect`: an error with `wt η < L` always fails some loop check.
* `correct`, `decode_unique`: if `2 * wt η < L`, any explanation with the same loop sums and no
  larger weight is the true one. In joins: fewer than `c / 2` wrong joins.
* `ambiguous_ring`: on a ring of four patches one wrong join is seen but cannot be placed.

Nothing is said about how to find the best explanation quickly.

Known mathematics: this is the minimum distance of the cut space of a graph, a standard fact about
graph codes.
-/

namespace ScrollMath.WrongJoins

open SimpleGraph Finset ScrollMath.LoopRule

variable {V : Type*} [Fintype V] [DecidableEq V] {G : SimpleGraph V} [DecidableRel G.Adj]

/-- Darts where the error is nonzero (each wrong join counts twice). -/
def wt (G : SimpleGraph V) [DecidableRel G.Adj] (η : V → V → ℤ) : ℕ :=
  (univ.filter (fun d : G.Dart => η d.fst d.snd ≠ 0)).card

/-- Darts cut by a relabelling `f`. -/
def cut (G : SimpleGraph V) [DecidableRel G.Adj] (f : V → ℤ) : ℕ :=
  (univ.filter (fun d : G.Dart => f d.fst ≠ f d.snd)).card

/-- Every nonconstant relabelling cuts at least `L` darts. -/
def EdgeConn (G : SimpleGraph V) [DecidableRel G.Adj] (L : ℕ) : Prop :=
  ∀ f : V → ℤ, (∃ x y, f x ≠ f y) → L ≤ cut G f

/-- **Detection.** An error of weight below `L` that passes every loop check is
zero on every join. -/
theorem detect (hG : G.Connected) {L : ℕ} (hL : EdgeConn G L) {η : V → V → ℤ}
    (had : Antisymm η) (hcl : ClosedWalksZero G η) (hw : wt G η < L) :
    ∀ u v, G.Adj u v → η u v = 0 := by
  obtain ⟨s⟩ := hG.nonempty
  obtain ⟨f, hf, -⟩ := exists_of_closedWalksZero hG had hcl s 0
  by_cases hc : ∃ x y, f x ≠ f y
  · exfalso
    have hcut := hL f hc
    have : cut G f = wt G η := by
      unfold cut wt
      congr 1
      ext d
      simp only [mem_filter, mem_univ, true_and]
      rw [← hf _ _ d.adj]
      constructor <;> intro h h' <;> apply h <;> linarith
    omega
  · push Not at hc
    intro u v huv
    rw [← hf u v huv, hc v u, sub_self]

/-- **Correction.** Two explanations with the same syndrome and total weight
below `L` agree on every join. -/
theorem correct (hG : G.Connected) {L : ℕ} (hL : EdgeConn G L) {η₁ η₂ : V → V → ℤ}
    (h₁ : Antisymm η₁) (h₂ : Antisymm η₂)
    (hsyn : ClosedWalksZero G (fun u v => η₁ u v - η₂ u v))
    (hw : wt G η₁ + wt G η₂ < L) :
    ∀ u v, G.Adj u v → η₁ u v = η₂ u v := by
  have had : Antisymm (fun u v => η₁ u v - η₂ u v) := by
    intro u v; simp only; rw [h₁ u v, h₂ u v]; ring
  have hwd : wt G (fun u v => η₁ u v - η₂ u v) ≤ wt G η₁ + wt G η₂ := by
    unfold wt
    refine (card_le_card ?_).trans (card_union_le _ _)
    intro d hd
    simp only [mem_filter, mem_univ, true_and, mem_union] at hd ⊢
    by_contra hcon
    push Not at hcon
    apply hd; rw [hcon.1, hcon.2]; ring
  intro u v huv
  have := detect hG hL had hsyn (lt_of_le_of_lt hwd hw) u v huv
  linarith

/-- **Minimum-weight decoding is exact** when `2 wt η < L`: any explanation with
the same syndrome and no larger weight is the true error. -/
theorem decode_unique (hG : G.Connected) {L : ℕ} (hL : EdgeConn G L) {η η' : V → V → ℤ}
    (h : Antisymm η) (h' : Antisymm η')
    (hsyn : ClosedWalksZero G (fun u v => η' u v - η u v))
    (hmin : wt G η' ≤ wt G η) (hw : 2 * wt G η < L) :
    ∀ u v, G.Adj u v → η' u v = η u v :=
  correct hG hL h' h hsyn (by omega)

/-! ### An ambiguous ring -/

/-- Four patches in a ring. -/
def ring4 : SimpleGraph (Fin 4) where
  Adj a b := b = a + 1 ∨ a = b + 1
  symm := ⟨by intro a b h; revert a b; decide⟩
  loopless := ⟨by intro a; revert a; decide⟩

instance : DecidableRel ring4.Adj := fun a b => by unfold ring4; infer_instance

/-- A wrong count on the join 0 → 1. -/
def η₁ : Fin 4 → Fin 4 → ℤ := fun u v =>
  if u = 0 ∧ v = 1 then 1 else if u = 1 ∧ v = 0 then -1 else 0

/-- A wrong count on the join 2 → 3. -/
def η₂ : Fin 4 → Fin 4 → ℤ := fun u v =>
  if u = 2 ∧ v = 3 then 1 else if u = 3 ∧ v = 2 then -1 else 0

/-- The relabelling that turns one explanation into the other. -/
def fShift : Fin 4 → ℤ := fun v => if v = 1 ∨ v = 2 then 1 else 0

theorem ambiguous_ring :
    Antisymm η₁ ∧ Antisymm η₂ ∧
      ClosedWalksZero ring4 (fun u v => η₁ u v - η₂ u v) ∧
      ring4.Adj 0 1 ∧ η₁ 0 1 ≠ η₂ 0 1 ∧
      (∀ u v, η₁ u v ≠ 0 → (u = 0 ∧ v = 1) ∨ (u = 1 ∧ v = 0)) ∧
      (∀ u v, η₂ u v ≠ 0 → (u = 2 ∧ v = 3) ∨ (u = 3 ∧ v = 2)) := by
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
  · intro u v; revert u v; decide
  · intro u v; revert u v; decide
  · apply closedWalksZero_of_consistent (w := fShift)
    intro u v; revert u v; decide
  · decide
  · decide
  · intro u v; revert u v; decide
  · intro u v; revert u v; decide

end ScrollMath.WrongJoins
