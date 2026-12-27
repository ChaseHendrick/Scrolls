import Mathlib

/-!
# Cut rule: when the best whole numbers are the true ones

Patches `V` have unknown whole numbers. A measurement `e` joins `src e` to `dst e` and reports the
difference of their numbers with an integer error `err e`. The method picks the numbers that
disagree least with the measurements, that is, it minimises the sum of absolute differences.
Written as `true numbers + u`, a candidate costs `F u = ∑ |err e - (u (dst e) - u (src e))|`, and
the truth costs `F 0`.

* `cut_rule`: the truth is the only best answer, up to one shared shift, exactly when on every cut
  fewer than half of the measurements are wrong in the same direction. The size of an error does
  not matter.
* `l1_exact` and `cut_necessary` are its two halves, in terms of cost.
* `cut_sufficient` and `peel` hold for any integer convex cost.

The condition speaks about which measurements are wrong. On a real scroll nobody knows that, so
this theorem cannot confirm an answer.

Known mathematics: it follows from the optimality criterion for L-natural-convex functions
(Murota, Discrete Convex Analysis, SIAM 2003; restated in arXiv:2307.11491): a point is a best one
exactly when no step of one, up or down, on any subset lowers the cost.
-/

namespace ScrollMath.CutRule

open Finset

set_option linter.unusedSectionVars false
set_option linter.unusedTactic false

variable {V ι : Type*} [Fintype V] [DecidableEq V] [Fintype ι]

/-- Excess cost of the potential `u` (an integer label correction) under edge costs `g`. -/
def F (src dst : ι → V) (g : ι → ℤ → ℤ) (u : V → ℤ) : ℤ :=
  ∑ e, g e (u (dst e) - u (src e))

/-- Integer convexity: increments are nondecreasing. -/
def IConvex (g : ℤ → ℤ) : Prop := ∀ s t : ℤ, s ≤ t → g (s + 1) - g s ≤ g (t + 1) - g t

/-- The indicator of a set of patches, as an integer potential. -/
def ind (S : Finset V) (v : V) : ℤ := if v ∈ S then 1 else 0

lemma F_shift (src dst : ι → V) (g : ι → ℤ → ℤ) (u : V → ℤ) (c : ℤ) :
    F src dst g (fun v => u v + c) = F src dst g u := by
  unfold F; congr 1; ext e; congr 1; ring

lemma F_const (src dst : ι → V) (g : ι → ℤ → ℤ) (c : ℤ) :
    F src dst g (fun _ => c) = F src dst g (fun _ => 0) := by
  unfold F; simp

/-- One edge of the layer-cake step. `a, b` are the corrected labels at the two ends, both at most `m`;
`S` is the set at level `m`. -/
lemma edge_peel (g : ℤ → ℤ) (hg : IConvex g) (a b m : ℤ) (ha : a ≤ m) (hb : b ≤ m) :
    g (b - a) - g ((b - (if b = m then 1 else 0)) - (a - (if a = m then 1 else 0)))
      ≥ g ((if b = m then 1 else 0) - (if a = m then 1 else 0)) - g 0 := by
  by_cases hA : a = m <;> by_cases hB : b = m <;> simp only [hA, hB, ite_true, ite_false]
  · subst hA; subst hB; simp
  · -- a = m, b < m: t = b - a ≤ -1
    have h := hg (b - a) (-1) (by omega)
    have key : g (b - a) - g (b - a + 1) ≥ g (-1) - g 0 := by norm_num at h; linarith
    convert key using 3 <;> (try subst hA) <;> (try subst hB) <;> ring
  · -- b = m, a < m: t = b - a ≥ 1
    have h := hg 0 (b - a - 1) (by omega)
    have key : g (b - a) - g (b - a - 1) ≥ g 1 - g 0 := by
      have e1 : b - a - 1 + 1 = b - a := by ring
      rw [e1] at h; norm_num at h; linarith
    convert key using 3 <;> (try subst hA) <;> (try subst hB) <;> ring
  · simp

/-- The layer-cake step summed over edges. -/
theorem peel (src dst : ι → V) (g : ι → ℤ → ℤ) (hg : ∀ e, IConvex (g e)) (u : V → ℤ) (m : ℤ)
    (hm : ∀ v, u v ≤ m) :
    F src dst g u - F src dst g (fun v => u v - ind (univ.filter (fun v => u v = m)) v)
      ≥ F src dst g (ind (univ.filter (fun v => u v = m))) - F src dst g (fun _ => 0) := by
  unfold F
  rw [← sum_sub_distrib, ← sum_sub_distrib]
  apply sum_le_sum
  intro e _
  have := edge_peel (g e) (hg e) (u (src e)) (u (dst e)) m (hm _) (hm _)
  simp only [ind, mem_filter, mem_univ, true_and] at this ⊢
  simpa using this

/-- Sufficiency, weak and strict together, for potentials with values in `[0, n]`. -/
theorem cut_sufficient_bounded (src dst : ι → V) (g : ι → ℤ → ℤ) (hg : ∀ e, IConvex (g e))
    (hcut : ∀ S : Finset V, S.Nonempty → S ≠ univ → F src dst g (ind S) > F src dst g (fun _ => 0)) :
    ∀ n : ℕ, ∀ u : V → ℤ, (∀ v, 0 ≤ u v ∧ u v ≤ n) →
      F src dst g u ≥ F src dst g (fun _ => 0) ∧
      ((∃ a b, u a ≠ u b) → F src dst g u > F src dst g (fun _ => 0)) := by
  intro n
  induction n with
  | zero =>
    intro u hu
    have hz : u = fun _ => 0 := by
      funext v; have := hu v; push_cast at this; omega
    subst hz
    exact ⟨le_refl _, fun ⟨a, b, h⟩ => absurd rfl h⟩
  | succ n ih =>
    intro u hu
    set S := univ.filter (fun v => u v = (n : ℤ) + 1) with hS
    set u' : V → ℤ := fun v => u v - ind S v with hu'
    have hm : ∀ v, u v ≤ (n : ℤ) + 1 := fun v => by have := (hu v).2; push_cast at this; exact this
    have hpeel := peel src dst g hg u ((n : ℤ) + 1) hm
    rw [← hS] at hpeel
    by_cases hSe : S.Nonempty
    · by_cases hSu : S = univ
      · -- every label is n + 1: u is constant
        have hc : u = fun _ => (n : ℤ) + 1 := by
          funext v
          have : v ∈ S := hSu ▸ mem_univ v
          simpa [hS] using this
        refine ⟨?_, ?_⟩
        · rw [hc, F_const]
        · rintro ⟨a, b, hab⟩; rw [hc] at hab; exact absurd rfl hab
      · -- proper level set: peel it, the rest has values in [0, n]
        have hu'b : ∀ v, 0 ≤ u' v ∧ u' v ≤ n := by
          intro v
          have h1 := hu v; have h2 := hm v
          simp only [hu', ind, hS, mem_filter, mem_univ, true_and]
          split_ifs with h
          · constructor <;> omega
          · constructor
            · omega
            · have : u v ≠ (n : ℤ) + 1 := h
              omega
        have ih' := (ih u' hu'b).1
        have hstrict := hcut S hSe hSu
        refine ⟨by linarith, fun _ => by linarith⟩
    · -- no label reaches n + 1
      have hS0 : S = ∅ := not_nonempty_iff_eq_empty.mp hSe
      have hb : ∀ v, 0 ≤ u v ∧ u v ≤ n := by
        intro v
        refine ⟨(hu v).1, ?_⟩
        have hv : v ∉ S := by rw [hS0]; exact Finset.notMem_empty v
        simp only [hS, mem_filter, mem_univ, true_and] at hv
        have := hm v; omega
      exact ih u hb

/-- **Exact recovery from the cut condition.** If every proper nonempty set of patches, shifted up one
winding, costs strictly more than the truth, then every non-constant correction `u` costs strictly
more: the L1 solve returns the true labels, up to a global shift, and nothing else. -/
theorem cut_sufficient (src dst : ι → V) (g : ι → ℤ → ℤ) (hg : ∀ e, IConvex (g e))
    (hcut : ∀ S : Finset V, S.Nonempty → S ≠ univ → F src dst g (ind S) > F src dst g (fun _ => 0))
    (u : V → ℤ) (hu : ∃ a b, u a ≠ u b) :
    F src dst g u > F src dst g (fun _ => 0) := by
  -- shift u to be nonnegative and bounded
  set c : ℤ := ∑ v, |u v|
  have hle : ∀ v, |u v| ≤ c := fun v =>
    single_le_sum (f := fun v => |u v|) (fun v _ => abs_nonneg (u v)) (mem_univ v)
  have hb : ∀ v, 0 ≤ u v + c ∧ u v + c ≤ ((2 * c).toNat : ℤ) := by
    intro v
    have h1 := hle v
    have h2 := abs_le.mp h1
    have hc0 : 0 ≤ c := le_trans (abs_nonneg _) h1
    refine ⟨by linarith [h2.1], ?_⟩
    rw [Int.toNat_of_nonneg (by linarith)]; linarith [h2.2]
  have hu' : ∃ a b, u a + c ≠ u b + c := by
    obtain ⟨a, b, h⟩ := hu; exact ⟨a, b, fun h' => h (by linarith)⟩
  have := (cut_sufficient_bounded src dst g hg hcut (2 * c).toNat (fun v => u v + c) hb).2 hu'
  rwa [F_shift] at this

/-- **Necessity.** If some proper nonempty set costs no more when shifted up one winding, the truth is
not the unique minimiser: `ind S` is a non-constant correction at no extra cost. -/
theorem cut_necessary (src dst : ι → V) (g : ι → ℤ → ℤ) (S : Finset V) (h1 : S.Nonempty)
    (h2 : S ≠ univ) (h : F src dst g (ind S) ≤ F src dst g (fun _ => 0)) :
    ∃ u : V → ℤ, (∃ a b, u a ≠ u b) ∧ F src dst g u ≤ F src dst g (fun _ => 0) := by
  refine ⟨ind S, ?_, h⟩
  obtain ⟨a, ha⟩ := h1
  obtain ⟨b, hb⟩ : ∃ b, b ∉ S := by
    by_contra hc; exact h2 (eq_univ_of_forall (fun x => by by_contra hx; exact hc ⟨x, hx⟩))
  exact ⟨a, b, by simp [ind, ha, hb]⟩

/-- The L1 edge cost `t ↦ |ε - t|` is integer-convex. -/
lemma abs_iconvex (ε : ℤ) : IConvex (fun t => |ε - t|) := by
  intro s t hst
  rcases abs_cases (ε - (s + 1)) with ⟨h1, _⟩ | ⟨h1, _⟩ <;>
  rcases abs_cases (ε - s) with ⟨h2, _⟩ | ⟨h2, _⟩ <;>
  rcases abs_cases (ε - (t + 1)) with ⟨h3, _⟩ | ⟨h3, _⟩ <;>
  rcases abs_cases (ε - t) with ⟨h4, _⟩ | ⟨h4, _⟩ <;>
  simp only [h1, h2, h3, h4] <;> omega

/-- Unit step of the L1 cost: an edge whose error, oriented out of the shifted set, is `ε` changes the
cost by `+1` if `ε ≥ 0` and by `-1` if `ε ≤ -1`, whatever the size of `ε`. -/
lemma unit_step (ε : ℤ) : |ε + 1| - |ε| = if 0 ≤ ε then 1 else -1 := by
  split_ifs with h
  · rw [abs_of_nonneg h, abs_of_nonneg (by omega)]; ring
  · rw [abs_of_neg (by omega : ε < 0)]
    rcases eq_or_lt_of_le (show ε + 1 ≤ 0 by omega) with h' | h'
    · rw [h']; simp; omega
    · rw [abs_of_neg h']; ring

/-- **L1 winding solve, exact recovery.** With measurement errors `err`, the L1 solve's excess cost is
`F src dst (fun e t => |err e - t|)`. If every proper nonempty cut costs more when shifted up one winding,
the truth is the unique L1 minimiser up to a global shift. -/
theorem l1_exact (src dst : ι → V) (err : ι → ℤ)
    (hcut : ∀ S : Finset V, S.Nonempty → S ≠ univ →
      F src dst (fun e t => |err e - t|) (ind S) > F src dst (fun e t => |err e - t|) (fun _ => 0))
    (u : V → ℤ) (hu : ∃ a b, u a ≠ u b) :
    F src dst (fun e t => |err e - t|) u > F src dst (fun e t => |err e - t|) (fun _ => 0) :=
  cut_sufficient src dst _ (fun e => abs_iconvex (err e)) hcut u hu

/-! ### The same condition, counted in measurements -/

/-- Measurements with exactly one end in `S`. -/
def cutE (src dst : ι → V) (S : Finset V) : Finset ι :=
  univ.filter (fun e => ¬ (src e ∈ S ↔ dst e ∈ S))

/-- Measurements across the cut that are wrong in the direction that lifts `S`: too large going
into `S`, or too small going out of `S`. -/
def liftE (src dst : ι → V) (err : ι → ℤ) (S : Finset V) : Finset ι :=
  univ.filter (fun e => (src e ∉ S ∧ dst e ∈ S ∧ 1 ≤ err e) ∨ (src e ∈ S ∧ dst e ∉ S ∧ err e ≤ -1))

/-- The unit step of the cost in the other direction. -/
lemma unit_step_down (ε : ℤ) : |ε - 1| - |ε| = if 1 ≤ ε then -1 else 1 := by
  have h := unit_step (ε - 1)
  rw [sub_add_cancel] at h
  split_ifs at h ⊢ <;> omega

/-- Shifting `S` up by one changes the cost by the size of the cut minus twice the number of
measurements that are wrong in the direction of the shift. The size of an error does not matter. -/
theorem cost_shift (src dst : ι → V) (err : ι → ℤ) (S : Finset V) :
    F src dst (fun e t => |err e - t|) (ind S) - F src dst (fun e t => |err e - t|) (fun _ => 0)
      = ((cutE src dst S).card : ℤ) - 2 * ((liftE src dst err S).card : ℤ) := by
  unfold F cutE liftE
  rw [card_filter, card_filter, ← sum_sub_distrib]
  push_cast
  rw [mul_sum, ← sum_sub_distrib]
  apply sum_congr rfl
  intro e _
  have h1 := unit_step (err e)
  have h2 := unit_step_down (err e)
  by_cases hs : src e ∈ S <;> by_cases hd : dst e ∈ S
  · simp [ind, hs, hd]
  · by_cases h : err e ≤ -1
    · rw [if_neg (by omega)] at h1; simp [ind, hs, hd, h]; linarith
    · rw [if_pos (by omega)] at h1; simp [ind, hs, hd, h]; linarith
  · by_cases h : 1 ≤ err e
    · rw [if_pos h] at h2; simp [ind, hs, hd, h]; linarith
    · rw [if_neg h] at h2; simp [ind, hs, hd, h]; linarith
  · simp [ind, hs, hd]

/-- **Cut rule.** The true numbers are the only best answer, up to one shared shift, exactly when
on every cut fewer than half of the measurements are wrong in the same direction. (A cut in the
other direction is the cut of the complement of `S`.) -/
theorem cut_rule (src dst : ι → V) (err : ι → ℤ) :
    (∀ S : Finset V, S.Nonempty → S ≠ univ →
        2 * (liftE src dst err S).card < (cutE src dst S).card) ↔
      ∀ u : V → ℤ, (∃ a b, u a ≠ u b) →
        F src dst (fun e t => |err e - t|) u > F src dst (fun e t => |err e - t|) (fun _ => 0) := by
  constructor
  · intro h u hu
    refine l1_exact src dst err (fun S h1 h2 => ?_) u hu
    have a := cost_shift src dst err S
    have b := h S h1 h2
    zify at b
    linarith
  · intro h S h1 h2
    by_contra hc
    have a := cost_shift src dst err S
    zify at hc
    obtain ⟨u, hu, hle⟩ := cut_necessary src dst (fun e t => |err e - t|) S h1 h2 (by linarith)
    exact absurd (h u hu) (not_lt.mpr hle)

end ScrollMath.CutRule
