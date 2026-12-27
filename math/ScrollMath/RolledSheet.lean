import Mathlib

/-!
# Rolled sheet: the even (Archimedean) spiral

A roll with the same radial step `s` at every turn is the spiral `r = r₀ + b θ`, `b = s / (2π)`.
Its curvature is `κ = (r² + 2b²) / (r² + b²)^(3/2)`, the standard polar formula, which is taken as
given. With `ρ = r / b`, `κ r = kr ρ`.

* `kr_le_max`, `kr_eq_max_iff`: `κ r ≤ √(32/27)`, about 1.089, with equality exactly at `ρ = √2`.
* `kr_le_one_add`, `kr_coeff_sharp`: `κ r ≤ 1 + 1 / (2 ρ²)`, and `1/2` cannot be lowered.
* `one_le_kr_iff`: `κ r ≥ 1` exactly when `ρ⁴ + ρ² ≥ 1`.
* `kb_strictAnti`: the curvature falls as the radius grows.
* `rollLength_ge`, `rollLength_le`: the unrolled length is the ring area divided by the step, plus
  at most `(b / 2) log (r₁ / r₀)`.

Assumptions: an ideal round roll. Real scrolls are crushed. Useful as an exact test case.

Standard curve formulas and a short calculus step; nothing here is called new.
-/

open Real intervalIntegral

namespace ScrollMath.RolledSheet

/-- `κ r` of the Archimedean spiral as a function of `ρ = r / b`. -/
noncomputable def kr (ρ : ℝ) : ℝ := ρ * (ρ ^ 2 + 2) / ((ρ ^ 2 + 1) * Real.sqrt (ρ ^ 2 + 1))

/-- `κ b` of the Archimedean spiral as a function of `ρ = r / b`. -/
noncomputable def kb (ρ : ℝ) : ℝ := (ρ ^ 2 + 2) / ((ρ ^ 2 + 1) * Real.sqrt (ρ ^ 2 + 1))

lemma den_pos (ρ : ℝ) : 0 < (ρ ^ 2 + 1) * Real.sqrt (ρ ^ 2 + 1) := by
  have h : 0 < ρ ^ 2 + 1 := by positivity
  exact mul_pos h (Real.sqrt_pos.mpr h)

lemma den_sq (ρ : ℝ) : ((ρ ^ 2 + 1) * Real.sqrt (ρ ^ 2 + 1)) ^ 2 = (ρ ^ 2 + 1) ^ 3 := by
  have h : 0 ≤ ρ ^ 2 + 1 := by positivity
  rw [mul_pow, Real.sq_sqrt h]; ring

/-- The polar curvature formula, times `r`, equals `kr (r / b)`. -/
theorem kr_eq_polar {r b : ℝ} (hb : 0 < b) :
    r * (r ^ 2 + 2 * b ^ 2) / ((r ^ 2 + b ^ 2) * Real.sqrt (r ^ 2 + b ^ 2)) = kr (r / b) := by
  unfold kr
  have hb2 : (r ^ 2 + b ^ 2) = b ^ 2 * ((r / b) ^ 2 + 1) := by field_simp
  have hs : Real.sqrt (r ^ 2 + b ^ 2) = b * Real.sqrt ((r / b) ^ 2 + 1) := by
    rw [hb2, Real.sqrt_mul (by positivity), Real.sqrt_sq hb.le]
  rw [hs, hb2]
  have h1 : 0 < Real.sqrt ((r / b) ^ 2 + 1) := Real.sqrt_pos.mpr (by positivity)
  field_simp

lemma kr_sq (ρ : ℝ) : kr ρ ^ 2 = ρ ^ 2 * (ρ ^ 2 + 2) ^ 2 / (ρ ^ 2 + 1) ^ 3 := by
  unfold kr; rw [div_pow, den_sq, mul_pow]

lemma kr_nonneg {ρ : ℝ} (hρ : 0 ≤ ρ) : 0 ≤ kr ρ :=
  div_nonneg (mul_nonneg hρ (by positivity)) (den_pos ρ).le

/-- `kr ρ ≤ c` for `c ≥ 0` reduces to a polynomial inequality. -/
lemma kr_le_iff {ρ c : ℝ} (hρ : 0 ≤ ρ) (hc : 0 ≤ c) :
    kr ρ ≤ c ↔ ρ ^ 2 * (ρ ^ 2 + 2) ^ 2 ≤ c ^ 2 * (ρ ^ 2 + 1) ^ 3 := by
  rw [← pow_le_pow_iff_left₀ (kr_nonneg hρ) hc two_ne_zero, kr_sq,
    div_le_iff₀ (by positivity)]

/-- Sharp global bound: `κ r ≤ √(32/27)` on the whole spiral. -/
theorem kr_le_max {ρ : ℝ} (hρ : 0 ≤ ρ) : kr ρ ≤ Real.sqrt (32 / 27) := by
  rw [kr_le_iff hρ (Real.sqrt_nonneg _), Real.sq_sqrt (by norm_num)]
  have key : 32 * (ρ ^ 2 + 1) ^ 3 - 27 * (ρ ^ 2 * (ρ ^ 2 + 2) ^ 2)
      = (ρ ^ 2 - 2) ^ 2 * (5 * ρ ^ 2 + 8) := by ring
  nlinarith [mul_nonneg (sq_nonneg (ρ ^ 2 - 2)) (by positivity : (0:ℝ) ≤ 5 * ρ ^ 2 + 8)]

/-- The maximum `√(32/27)` is attained exactly at `ρ = √2`. -/
theorem kr_eq_max_iff {ρ : ℝ} (hρ : 0 ≤ ρ) : kr ρ = Real.sqrt (32 / 27) ↔ ρ = Real.sqrt 2 := by
  have hsq : kr ρ = Real.sqrt (32 / 27) ↔ kr ρ ^ 2 = 32 / 27 := by
    constructor
    · intro h; rw [h, Real.sq_sqrt (by norm_num)]
    · intro h
      rw [← h, Real.sqrt_sq (kr_nonneg hρ)]
  rw [hsq, kr_sq, div_eq_iff (by positivity)]
  have key : 32 / 27 * (ρ ^ 2 + 1) ^ 3 - ρ ^ 2 * (ρ ^ 2 + 2) ^ 2
      = (ρ ^ 2 - 2) ^ 2 * (5 * ρ ^ 2 + 8) / 27 := by ring
  constructor
  · intro h
    have h0 : (ρ ^ 2 - 2) ^ 2 * (5 * ρ ^ 2 + 8) = 0 := by linarith
    rcases mul_eq_zero.mp h0 with h1 | h1
    · have h2 : ρ ^ 2 = 2 := by nlinarith [pow_eq_zero_iff (n := 2) (two_ne_zero) |>.mp h1]
      rw [← h2, Real.sqrt_sq hρ]
    · nlinarith [sq_nonneg ρ]
  · intro h
    have h2 : ρ ^ 2 = 2 := by rw [h, Real.sq_sqrt (by norm_num)]
    rw [h2]; norm_num

/-- Asymptotic bound: `κ r ≤ 1 + 1 / (2 ρ²)` for `ρ > 0`. -/
theorem kr_le_one_add {ρ : ℝ} (hρ : 0 < ρ) : kr ρ ≤ 1 + 1 / (2 * ρ ^ 2) := by
  have hu : 0 < ρ ^ 2 := by positivity
  rw [kr_le_iff hρ.le (by positivity)]
  have e : 1 + 1 / (2 * ρ ^ 2) = (2 * ρ ^ 2 + 1) / (2 * ρ ^ 2) := by field_simp
  rw [e, div_pow, div_mul_eq_mul_div, le_div_iff₀ (by positivity)]
  nlinarith [pow_pos hu 2, pow_pos hu 3]

/-- A lower companion used for sharpness: `κ r ≥ 1 + 1/(2u) - 2/u²` with `u = ρ² ≥ 1`. -/
lemma kr_ge_lower {ρ : ℝ} (hρ : 1 ≤ ρ) :
    1 + 1 / (2 * ρ ^ 2) - 2 / (ρ ^ 2) ^ 2 ≤ kr ρ := by
  set u := ρ ^ 2 with hu_def
  have hu : 1 ≤ u := by nlinarith
  have hu0 : 0 < u := by linarith
  have e : 1 + 1 / (2 * u) - 2 / u ^ 2 = (2 * u ^ 2 + u - 4) / (2 * u ^ 2) := by
    field_simp; ring
  rw [e]
  rcases le_or_gt (2 * u ^ 2 + u - 4) 0 with h | h
  · exact le_trans (div_nonpos_of_nonpos_of_nonneg h (by positivity)) (kr_nonneg (by linarith))
  · have hk := kr_nonneg (ρ := ρ) (by linarith)
    rw [← pow_le_pow_iff_left₀ (by positivity) hk two_ne_zero, kr_sq, ← hu_def, div_pow,
      div_le_div_iff₀ (by positivity) (by positivity)]
    -- with v = u - 1 ≥ 0 the difference has nonnegative coefficients
    obtain ⟨v, hv, hv1⟩ : ∃ v, 0 ≤ v ∧ u = v + 1 := ⟨u - 1, by linarith, by ring⟩
    rw [hv1]
    nlinarith [pow_nonneg hv 2, pow_nonneg hv 3, pow_nonneg hv 4, pow_nonneg hv 5,
      pow_nonneg hv 6, pow_nonneg hv 7, pow_nonneg hv 8, pow_nonneg hv 9]

/-- The coefficient `1/2` in `kr_le_one_add` cannot be lowered. -/
theorem kr_coeff_sharp {c : ℝ} (hc : c < 1 / 2) : ¬ ∀ ρ > 0, kr ρ ≤ 1 + c / ρ ^ 2 := by
  intro hall
  set ε := 1 / 2 - c with hε
  have hε0 : 0 < ε := by linarith
  set ρ := Real.sqrt (4 / ε + 1) with hρ_def
  have hu : ρ ^ 2 = 4 / ε + 1 := Real.sq_sqrt (by positivity)
  have hρ1 : 1 ≤ ρ := by
    have : 0 < 4 / ε := by positivity
    rw [hρ_def]; exact Real.one_le_sqrt.mpr (by linarith)
  have h1 := kr_ge_lower hρ1
  have h2 := hall ρ (by linarith)
  rw [hu] at h1 h2
  set u := 4 / ε + 1 with hu_def
  have h4e : 0 < 4 / ε := by positivity
  have hu1 : 1 < u := by linarith
  have hu0 : 0 < u := by linarith
  have h3 : 1 / (2 * u) - 2 / u ^ 2 ≤ c / u := by linarith
  have h4 : u / 2 - 2 ≤ c * u := by
    have := mul_le_mul_of_nonneg_left h3 (by positivity : (0:ℝ) ≤ u ^ 2)
    field_simp at this
    nlinarith
  have h5 : ε * u = 4 + ε := by rw [hu_def]; field_simp
  nlinarith

/-- Threshold: `κ r ≥ 1` exactly when `ρ⁴ + ρ² ≥ 1` (`ρ² ≥ 1/φ`). -/
theorem one_le_kr_iff {ρ : ℝ} (hρ : 0 ≤ ρ) : 1 ≤ kr ρ ↔ 1 ≤ ρ ^ 4 + ρ ^ 2 := by
  rw [← pow_le_pow_iff_left₀ zero_le_one (kr_nonneg hρ) two_ne_zero, one_pow, kr_sq,
    le_div_iff₀ (by positivity), one_mul]
  have key : ρ ^ 2 * (ρ ^ 2 + 2) ^ 2 - (ρ ^ 2 + 1) ^ 3 = ρ ^ 4 + ρ ^ 2 - 1 := by ring
  constructor <;> intro h <;> linarith

lemma kb_sq (ρ : ℝ) : kb ρ ^ 2 = (ρ ^ 2 + 2) ^ 2 / (ρ ^ 2 + 1) ^ 3 := by
  unfold kb; rw [div_pow, den_sq]

lemma kb_pos (ρ : ℝ) : 0 < kb ρ := div_pos (by positivity) (den_pos ρ)

/-- The curvature strictly decreases with the radius along the spiral. -/
theorem kb_strictAnti : StrictAntiOn kb (Set.Ici 0) := by
  intro x hx y hy hxy
  simp only [Set.mem_Ici] at hx hy
  rw [← pow_lt_pow_iff_left₀ (kb_pos y).le (kb_pos x).le two_ne_zero, kb_sq, kb_sq,
    div_lt_div_iff₀ (by positivity) (by positivity)]
  set u := x ^ 2
  set v := y ^ 2
  have huv : u < v := by
    have := mul_lt_mul'' hxy hxy hx hx; simpa [u, v, sq] using this
  have hu : 0 ≤ u := by positivity
  have key : (u + 2) ^ 2 * (v + 1) ^ 3 - (v + 2) ^ 2 * (u + 1) ^ 3
      = (v - u) * (u ^ 2 * v ^ 2 + 4 * u ^ 2 * v + 4 * u ^ 2 + 4 * u * v ^ 2 + 13 * u * v
        + 11 * u + 4 * v ^ 2 + 11 * v + 8) := by ring
  have hv : 0 ≤ v := by linarith
  have hP : 0 < u ^ 2 * v ^ 2 + 4 * u ^ 2 * v + 4 * u ^ 2 + 4 * u * v ^ 2 + 13 * u * v
        + 11 * u + 4 * v ^ 2 + 11 * v + 8 := by positivity
  nlinarith [mul_pos (sub_pos.mpr huv) hP]

/-- Pointwise bounds behind the length estimate. -/
lemma sqrt_one_add_sq_bounds {x : ℝ} (hx : 0 < x) :
    x ≤ Real.sqrt (1 + x ^ 2) ∧ Real.sqrt (1 + x ^ 2) ≤ x + 1 / (2 * x) := by
  constructor
  · exact Real.le_sqrt_of_sq_le (by nlinarith)
  · rw [Real.sqrt_le_left (by positivity)]
    have : (x + 1 / (2 * x)) ^ 2 = 1 + x ^ 2 + 1 / (4 * x ^ 2) := by field_simp; ring
    rw [this]; have : 0 < 1 / (4 * x ^ 2) := by positivity
    linarith

lemma cont : Continuous fun x : ℝ => Real.sqrt (1 + x ^ 2) := by fun_prop

/-- Unrolled length is at least the annulus-area estimate. -/
theorem rollLength_ge {a b : ℝ} (ha : 0 < a) (hab : a ≤ b) :
    (b ^ 2 - a ^ 2) / 2 ≤ ∫ x in a..b, Real.sqrt (1 + x ^ 2) := by
  have hid : IntervalIntegrable (fun x : ℝ => x) MeasureTheory.volume a b := intervalIntegrable_id
  have h := intervalIntegral.integral_mono_on hab hid (cont.intervalIntegrable a b)
    (fun x hx => (sqrt_one_add_sq_bounds (lt_of_lt_of_le ha hx.1)).1)
  rw [integral_id] at h
  linarith

/-- Unrolled length exceeds the annulus-area estimate by at most `log (b / a) / 2`. -/
theorem rollLength_le {a b : ℝ} (ha : 0 < a) (hab : a ≤ b) :
    ∫ x in a..b, Real.sqrt (1 + x ^ 2) ≤ (b ^ 2 - a ^ 2) / 2 + Real.log (b / a) / 2 := by
  have hb : 0 < b := lt_of_lt_of_le ha hab
  have hinv : IntervalIntegrable (fun x : ℝ => x⁻¹) MeasureTheory.volume a b := by
    apply intervalIntegral.intervalIntegrable_inv (f := id) _ continuousOn_id
    intro x hx
    rw [Set.uIcc_of_le hab] at hx
    exact (lt_of_lt_of_le ha hx.1).ne'
  have hid : IntervalIntegrable (fun x : ℝ => x) MeasureTheory.volume a b := intervalIntegrable_id
  have hc : IntervalIntegrable (fun x : ℝ => (1 / 2 : ℝ) * x⁻¹) MeasureTheory.volume a b :=
    hinv.const_mul _
  have hint : IntervalIntegrable (fun x : ℝ => x + (1 / 2 : ℝ) * x⁻¹) MeasureTheory.volume a b :=
    hid.add hc
  have h := intervalIntegral.integral_mono_on hab (cont.intervalIntegrable a b) hint
    (fun x hx => by
      have hx0 : 0 < x := lt_of_lt_of_le ha hx.1
      have h2 := (sqrt_one_add_sq_bounds hx0).2
      have : 1 / (2 * x) = (1 / 2 : ℝ) * x⁻¹ := by field_simp
      simpa [this] using h2)
  have e1 : ∫ x in a..b, (x + (1 / 2 : ℝ) * x⁻¹) = (∫ x in a..b, x) + ∫ x in a..b, (1 / 2 : ℝ) * x⁻¹ :=
    intervalIntegral.integral_add hid hc
  have e2 : ∫ x in a..b, (1 / 2 : ℝ) * x⁻¹ = (1 / 2 : ℝ) * Real.log (b / a) := by
    rw [intervalIntegral.integral_const_mul, integral_inv_of_pos ha hb]
  rw [e1, e2, integral_id] at h
  linarith

end ScrollMath.RolledSheet
