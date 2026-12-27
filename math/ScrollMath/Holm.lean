import Mathlib

/-!
# Holm: the chance of any false alarm

The p-values are visited in some order. Step `r`, counted from zero, passes when
`p ≤ α / (m - r)`, where `m` is the declared number of tests, at least the number `n` actually
done. The first step that fails stops the procedure, and everything before it is reported.

* `holm_fwer`: if every true null has a valid p-value (`P(p ≤ t) ≤ t`), the chance of reporting
  any true null is at most `α`, whatever the dependence and whatever the order.

Known mathematics: Holm (Scand. J. Statist. 6(2), 1979).
-/

open MeasureTheory Finset

namespace ScrollMath.Holm

variable {n : ℕ}

/-- Step `r` of Holm is reached and passed: every step `r' ≤ r` passes. -/
def stepPasses (p : Fin n → ℝ) (σ : Fin n ≃ Fin n) (α : ℝ) (m : ℕ) (r : Fin n) : Prop :=
  ∀ r' : Fin n, r' ≤ r → p (σ r') ≤ α / ((m : ℝ) - (r' : ℕ))

/-- Hypothesis `i` is rejected by Holm (it is tested at step `σ.symm i`). -/
def rejects (p : Fin n → ℝ) (σ : Fin n ≃ Fin n) (α : ℝ) (m : ℕ) (i : Fin n) : Prop :=
  stepPasses p σ α m (σ.symm i)

/-- The first true null in the order sits at a step at most `n - |H0|`. -/
lemma first_null_rank (σ : Fin n ≃ Fin n) (H0 : Finset (Fin n)) (r0 : Fin n)
    (hmin : ∀ r : Fin n, σ r ∈ H0 → r0 ≤ r) : (r0 : ℕ) + H0.card ≤ n := by
  classical
  have hsub : (Finset.univ.filter (fun r : Fin n => r < r0)).map σ.toEmbedding ⊆ H0ᶜ := by
    intro x hx
    simp only [Finset.mem_map, Finset.mem_filter, Finset.mem_univ, true_and,
      Equiv.coe_toEmbedding] at hx
    obtain ⟨r, hr, rfl⟩ := hx
    simp only [Finset.mem_compl]
    intro hmem
    exact absurd (hmin r hmem) (not_le.mpr hr)
  have hc := Finset.card_le_card hsub
  rw [Finset.card_map, Finset.card_compl, Fintype.card_fin] at hc
  have : (Finset.univ.filter (fun r : Fin n => r < r0)).card = r0 := by
    have he : Finset.univ.filter (fun r : Fin n => r < r0) = Finset.Iio r0 := by ext; simp
    rw [he, Fin.card_Iio]
  rw [this] at hc
  have := Finset.card_le_univ H0
  rw [Fintype.card_fin] at this
  omega

/-- Deterministic core: if Holm rejects some true null, some true null has `p ≤ α / |H0|`. -/
theorem holm_core (p : Fin n → ℝ) (σ : Fin n ≃ Fin n) (α : ℝ) (hα : 0 ≤ α) (m : ℕ) (hm : n ≤ m)
    (H0 : Finset (Fin n)) (h : ∃ i ∈ H0, rejects p σ α m i) :
    ∃ i ∈ H0, p i ≤ α / (H0.card : ℝ) := by
  classical
  obtain ⟨i, hi, hrej⟩ := h
  have hne : (H0.image σ.symm).Nonempty := ⟨σ.symm i, Finset.mem_image_of_mem _ hi⟩
  set r0 := (H0.image σ.symm).min' hne with hr0
  have hr0mem : r0 ∈ H0.image σ.symm := Finset.min'_mem _ hne
  obtain ⟨j, hj, hjr⟩ := Finset.mem_image.mp hr0mem
  have hσr0 : σ r0 = j := by rw [← hjr]; simp
  have hmin : ∀ r : Fin n, σ r ∈ H0 → r0 ≤ r := by
    intro r hr
    have : σ.symm (σ r) ∈ H0.image σ.symm := Finset.mem_image_of_mem _ hr
    simpa using Finset.min'_le _ _ this
  have hcount := first_null_rank σ H0 r0 hmin
  have hle : r0 ≤ σ.symm i := Finset.min'_le _ _ (Finset.mem_image_of_mem _ hi)
  have hp := hrej r0 hle
  refine ⟨j, hj, ?_⟩
  rw [hσr0] at hp
  refine hp.trans ?_
  have hcpos : (0 : ℝ) < H0.card := by
    exact_mod_cast Finset.card_pos.mpr ⟨i, hi⟩
  apply div_le_div_of_nonneg_left hα hcpos
  have : ((r0 : ℕ) : ℝ) + H0.card ≤ m := by exact_mod_cast hcount.trans hm
  linarith

/-- Holm controls the family-wise error rate at `α`: with superuniform true-null p-values, any
dependence, and any (possibly data-dependent) visiting order, the chance of rejecting a true null
is at most `α`. -/
theorem holm_fwer {Ω : Type*} [MeasurableSpace Ω] (μ : Measure Ω)
    (P : Ω → Fin n → ℝ) (σ : Ω → (Fin n ≃ Fin n)) (α : ℝ) (hα : 0 ≤ α) (m : ℕ) (hm : n ≤ m)
    (H0 : Finset (Fin n))
    (hsuper : ∀ i ∈ H0, ∀ t : ℝ, μ {ω | P ω i ≤ t} ≤ ENNReal.ofReal t) :
    μ {ω | ∃ i ∈ H0, rejects (P ω) (σ ω) α m i} ≤ ENNReal.ofReal α := by
  classical
  rcases H0.eq_empty_or_nonempty with h0 | h0
  · simp [h0]
  have hsub : {ω | ∃ i ∈ H0, rejects (P ω) (σ ω) α m i}
      ⊆ ⋃ i ∈ H0, {ω | P ω i ≤ α / (H0.card : ℝ)} := by
    intro ω hω
    obtain ⟨i, hi, h⟩ := holm_core (P ω) (σ ω) α hα m hm H0 hω
    exact Set.mem_biUnion hi h
  calc μ {ω | ∃ i ∈ H0, rejects (P ω) (σ ω) α m i}
      ≤ μ (⋃ i ∈ H0, {ω | P ω i ≤ α / (H0.card : ℝ)}) := measure_mono hsub
    _ ≤ ∑ i ∈ H0, μ {ω | P ω i ≤ α / (H0.card : ℝ)} := measure_biUnion_finset_le _ _
    _ ≤ ∑ _i ∈ H0, ENNReal.ofReal (α / (H0.card : ℝ)) :=
        Finset.sum_le_sum (fun i hi => hsuper i hi _)
    _ = ENNReal.ofReal α := by
        rw [Finset.sum_const, nsmul_eq_mul]
        have hc : (0 : ℝ) < H0.card := by exact_mod_cast h0.card_pos
        rw [← ENNReal.ofReal_natCast, ← ENNReal.ofReal_mul (by positivity)]
        congr 1
        field_simp

end ScrollMath.Holm
