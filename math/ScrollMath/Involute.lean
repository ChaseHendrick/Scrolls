import Mathlib
import ScrollMath.RolledSheet

/-!
# Rolled sheet: constant thickness (the circle involute)

A sheet of constant thickness `2π a`, rolled tightly, has the involute of a circle of radius `a` as
its centre line: `γ(t) = a (cos t + t sin t, sin t - t cos t)` for `t > 0`.

* `turn_gap_normal`, `turn_gap_length`: neighbouring turns are exactly `2π a` apart along the
  common normal.
* `length_eq_area`: the unrolled length equals the ring area divided by the thickness, exactly.
* `curvature`: the curvature is `1 / (a t)`.
* `one_lt_ikr`, `ikr_strictAntiOn`, `ikr_le`, `ikr_gt_lower` and the two `_sharp` theorems bound
  curvature times radius; `kr_lt_ikr` compares it with the even spiral of `RolledSheet`.

Assumptions: an ideal round roll. Real scrolls are crushed.

Standard curve formulas; nothing here is called new.
-/

open Real

namespace ScrollMath.Involute

/-- Components of the involute of a circle of radius `a`. -/
noncomputable def ix (a t : ℝ) : ℝ := a * (cos t + t * sin t)
noncomputable def iy (a t : ℝ) : ℝ := a * (sin t - t * cos t)

theorem ix_deriv (a t : ℝ) : HasDerivAt (ix a) (a * t * cos t) t := by
  have h1 : HasDerivAt (fun t => t * sin t) (1 * sin t + t * cos t) t :=
    (hasDerivAt_id' t).mul (hasDerivAt_sin t)
  have h2 := ((hasDerivAt_cos t).add h1).const_mul a
  have e : a * (-sin t + (1 * sin t + t * cos t)) = a * t * cos t := by ring
  rw [e] at h2
  exact h2

theorem iy_deriv (a t : ℝ) : HasDerivAt (iy a) (a * t * sin t) t := by
  have h1 : HasDerivAt (fun t => t * cos t) (1 * cos t + t * -sin t) t :=
    (hasDerivAt_id' t).mul (hasDerivAt_cos t)
  have h2 := ((hasDerivAt_sin t).sub h1).const_mul a
  have e : a * (cos t - (1 * cos t + t * -sin t)) = a * t * sin t := by ring
  rw [e] at h2
  exact h2

/-- Second derivatives (derivatives of the velocity components). -/
theorem ix_deriv2 (a t : ℝ) :
    HasDerivAt (fun t => a * t * cos t) (a * (cos t - t * sin t)) t := by
  have h := ((hasDerivAt_id' t).const_mul a).mul (hasDerivAt_cos t)
  have e : a * 1 * cos t + a * t * -sin t = a * (cos t - t * sin t) := by ring
  rw [e] at h
  exact h

theorem iy_deriv2 (a t : ℝ) :
    HasDerivAt (fun t => a * t * sin t) (a * (sin t + t * cos t)) t := by
  have h := ((hasDerivAt_id' t).const_mul a).mul (hasDerivAt_sin t)
  have e : a * 1 * sin t + a * t * cos t = a * (sin t + t * cos t) := by ring
  rw [e] at h
  exact h

lemma pyth (k t : ℝ) : (k * cos t) ^ 2 + (k * sin t) ^ 2 = k ^ 2 := by
  have := sin_sq_add_cos_sq t
  calc (k * cos t) ^ 2 + (k * sin t) ^ 2 = k ^ 2 * (sin t ^ 2 + cos t ^ 2) := by ring
    _ = k ^ 2 := by rw [this, mul_one]

/-- Speed `|γ'(t)| = a t`. -/
theorem speed {a t : ℝ} (ha : 0 ≤ a) (ht : 0 ≤ t) :
    Real.sqrt ((a * t * cos t) ^ 2 + (a * t * sin t) ^ 2) = a * t := by
  rw [pyth, Real.sqrt_sq (mul_nonneg ha ht)]

/-- Radius: `|γ(t)|² = a² (1 + t²)`. -/
theorem radius_sq (a t : ℝ) : ix a t ^ 2 + iy a t ^ 2 = a ^ 2 * (1 + t ^ 2) := by
  unfold ix iy
  have := sin_sq_add_cos_sq t
  calc (a * (cos t + t * sin t)) ^ 2 + (a * (sin t - t * cos t)) ^ 2
      = a ^ 2 * (1 + t ^ 2) * (sin t ^ 2 + cos t ^ 2) := by ring
    _ = a ^ 2 * (1 + t ^ 2) := by rw [this, mul_one]

/-- One turn later the curve has moved by `2π a (sin t, -cos t)`: along the normal, since the
tangent direction `(cos t, sin t)` is the same at `t` and `t + 2π`. -/
theorem turn_gap (a t : ℝ) :
    ix a (t + 2 * π) - ix a t = 2 * π * a * sin t ∧
      iy a (t + 2 * π) - iy a t = -(2 * π * a * cos t) := by
  unfold ix iy
  rw [cos_add_two_pi, sin_add_two_pi]
  constructor <;> ring

theorem turn_gap_normal (a t : ℝ) :
    (ix a (t + 2 * π) - ix a t) * cos t + (iy a (t + 2 * π) - iy a t) * sin t = 0 := by
  rw [(turn_gap a t).1, (turn_gap a t).2]; ring

/-- The gap between consecutive turns is exactly `2π a`: constant thickness. -/
theorem turn_gap_length {a : ℝ} (ha : 0 ≤ a) (t : ℝ) :
    Real.sqrt ((ix a (t + 2 * π) - ix a t) ^ 2 + (iy a (t + 2 * π) - iy a t) ^ 2) = 2 * π * a := by
  rw [(turn_gap a t).1, (turn_gap a t).2, neg_sq, add_comm, pyth,
    Real.sqrt_sq (by positivity)]

/-- Unrolled length `∫ a t dt` equals the annulus area over the thickness `2π a`, exactly. -/
theorem length_eq_area {a : ℝ} (ha : 0 < a) (t₀ t₁ : ℝ) :
    ∫ t in t₀..t₁, a * t = π * (a ^ 2 * (1 + t₁ ^ 2) - a ^ 2 * (1 + t₀ ^ 2)) / (2 * π * a) := by
  rw [intervalIntegral.integral_const_mul, integral_id]
  field_simp; ring

/-- Curvature `(x' y'' - y' x'') / |γ'|³ = 1 / (a t)`. -/
theorem curvature {a t : ℝ} (ha : 0 < a) (ht : 0 < t) :
    ((a * t * cos t) * (a * (sin t + t * cos t)) - (a * t * sin t) * (a * (cos t - t * sin t)))
      / Real.sqrt ((a * t * cos t) ^ 2 + (a * t * sin t) ^ 2) ^ 3 = 1 / (a * t) := by
  rw [speed ha.le ht.le]
  have hc := sin_sq_add_cos_sq t
  have e : (a * t * cos t) * (a * (sin t + t * cos t)) - (a * t * sin t) * (a * (cos t - t * sin t))
      = (a * t) ^ 2 * (sin t ^ 2 + cos t ^ 2) := by ring
  rw [e, hc, mul_one]
  have : 0 < a * t := mul_pos ha ht
  field_simp

/-- `κ r` of the involute as a function of the unwound angle `t` (`σ² = r² / a² = 1 + t²`). -/
noncomputable def ikr (t : ℝ) : ℝ := Real.sqrt (1 + 1 / t ^ 2)

/-- `κ r = (1 / (a t)) · a √(1 + t²) = ikr t`. -/
theorem ikr_eq {a t : ℝ} (ha : 0 < a) (ht : 0 < t) :
    1 / (a * t) * Real.sqrt (ix a t ^ 2 + iy a t ^ 2) = ikr t := by
  rw [radius_sq, Real.sqrt_mul (by positivity), Real.sqrt_sq ha.le, ikr]
  have e : 1 + 1 / t ^ 2 = (1 + t ^ 2) / t ^ 2 := by field_simp; ring
  rw [e, Real.sqrt_div (by positivity), Real.sqrt_sq ht.le]
  field_simp

lemma ikr_sq {t : ℝ} : ikr t ^ 2 = 1 + 1 / t ^ 2 := Real.sq_sqrt (by positivity)

lemma ikr_pos (t : ℝ) : 0 < ikr t := Real.sqrt_pos.mpr (by positivity)

/-- `y < ikr t` from `y² < 1 + 1/t²` (any sign of `y`). -/
lemma lt_ikr_of_sq {y t : ℝ} (h : y ^ 2 < 1 + 1 / t ^ 2) : y < ikr t := by
  calc y ≤ |y| := le_abs_self y
    _ = Real.sqrt (y ^ 2) := (Real.sqrt_sq_eq_abs y).symm
    _ < ikr t := Real.sqrt_lt_sqrt (sq_nonneg y) h

/-- `ikr t < y` from `1 + 1/t² < y²` and `y > 0`. -/
lemma ikr_lt_of_sq {y t : ℝ} (hy : 0 < y) (h : 1 + 1 / t ^ 2 < y ^ 2) : ikr t < y := by
  calc ikr t < Real.sqrt (y ^ 2) := Real.sqrt_lt_sqrt (by positivity) h
    _ = y := Real.sqrt_sq hy.le

theorem one_lt_ikr {t : ℝ} (ht : 0 < t) : 1 < ikr t := by
  apply lt_ikr_of_sq; have : 0 < 1 / t ^ 2 := by positivity
  linarith [one_pow (M := ℝ) 2]

theorem ikr_strictAntiOn : StrictAntiOn ikr (Set.Ioi 0) := by
  intro x hx y hy hxy
  simp only [Set.mem_Ioi] at hx hy
  unfold ikr
  apply Real.sqrt_lt_sqrt (by positivity)
  have : 1 / y ^ 2 < 1 / x ^ 2 :=
    one_div_lt_one_div_of_lt (by positivity) (pow_lt_pow_left₀ hxy hx.le two_ne_zero)
  linarith

/-- Upper bound `κ r ≤ 1 + 1 / (2 t²) = 1 + 1 / (2 (σ² - 1))`. -/
theorem ikr_le {t : ℝ} (ht : 0 < t) : ikr t ≤ 1 + 1 / (2 * t ^ 2) := by
  unfold ikr
  rw [Real.sqrt_le_left (by positivity)]
  have : (1 + 1 / (2 * t ^ 2)) ^ 2 = 1 + 1 / t ^ 2 + 1 / (4 * t ^ 4) := by field_simp; ring
  rw [this]; have : 0 < 1 / (4 * t ^ 4) := by positivity
  linarith

/-- The constant `1/2` in `ikr_le` cannot be lowered. -/
theorem ikr_upper_sharp {c : ℝ} (hc : c < 1 / 2) : ¬ ∀ t > 0, ikr t ≤ 1 + c / t ^ 2 := by
  intro hall
  have hd : 0 < 1 - 2 * c := by linarith
  set T := (c ^ 2 + 1) / (1 - 2 * c) with hT
  have hT0 : 0 < T := by positivity
  set t := Real.sqrt T
  have htT : t ^ 2 = T := Real.sq_sqrt hT0.le
  have ht : 0 < t := Real.sqrt_pos.mpr hT0
  have h := hall t ht
  rw [htT] at h
  have key : (1 + c / T) ^ 2 = 1 + 1 / T - 1 / T ^ 2 := by
    rw [hT]; field_simp; ring
  have hlt : (1 + c / T) ^ 2 < 1 + 1 / t ^ 2 := by
    rw [htT, key]; have : 0 < 1 / T ^ 2 := by positivity
    linarith
  have := lt_ikr_of_sq hlt
  linarith

/-- Strict lower bound `κ r > 1 + 1 / (2 σ²)`, `σ² = 1 + t²`. -/
theorem ikr_gt_lower {t : ℝ} (ht : 0 < t) : 1 + 1 / (2 * (1 + t ^ 2)) < ikr t := by
  apply lt_ikr_of_sq
  have hw : 0 < t ^ 2 := by positivity
  have key : 1 + 1 / t ^ 2 - (1 + 1 / (2 * (1 + t ^ 2))) ^ 2
      = (3 * t ^ 2 + 4) / (4 * t ^ 2 * (1 + t ^ 2) ^ 2) := by
    field_simp; ring
  have : 0 < (3 * t ^ 2 + 4) / (4 * t ^ 2 * (1 + t ^ 2) ^ 2) := by positivity
  linarith

/-- The constant `1/2` in `ikr_gt_lower` cannot be raised. -/
theorem ikr_lower_sharp {c : ℝ} (hc : 1 / 2 < c) : ¬ ∀ t > 0, 1 + c / (1 + t ^ 2) ≤ ikr t := by
  intro hall
  have hd : 0 < 2 * c - 1 := by linarith
  have hc0 : 0 < c := by linarith
  have h4 : 0 < 4 * c - 1 := by linarith
  set W := 2 * c / (2 * c - 1) with hW
  have hW0 : 0 < W := by positivity
  set t := Real.sqrt W
  have htW : t ^ 2 = W := Real.sq_sqrt hW0.le
  have ht : 0 < t := Real.sqrt_pos.mpr hW0
  have h := hall t ht
  have hd' : 2 * c - 1 ≠ 0 := hd.ne'
  have h4' : 4 * c - 1 ≠ 0 := h4.ne'
  have hc' : c ≠ 0 := hc0.ne'
  set q := c / (1 + W) with hq
  have hq0 : 0 < q := by positivity
  have e1 : 1 / W = (2 * c - 1) / (2 * c) := by rw [hW]; field_simp
  have hW1 : 1 + W = (4 * c - 1) / (2 * c - 1) := by rw [hW]; field_simp; ring
  have e2 : q = c * (2 * c - 1) / (4 * c - 1) := by
    rw [hq, hW1]; field_simp
  have gap : 1 / W < 2 * q := by
    rw [e1, e2, mul_div_assoc', div_lt_div_iff₀ (by positivity) h4]
    nlinarith [pow_pos hd 3]
  have hlt : 1 + 1 / t ^ 2 < (1 + q) ^ 2 := by
    rw [htW]; nlinarith [sq_nonneg q]
  have := ikr_lt_of_sq (by positivity : 0 < 1 + q) hlt
  rw [htW] at h
  linarith

/-- At the same radius and pitch (`b = a`, so the spiral's `ρ = σ = √(1 + t²)`) the involute bends
more than the Archimedean spiral. -/
theorem kr_lt_ikr {t : ℝ} (ht : 0 < t) :
    ScrollMath.RolledSheet.kr (Real.sqrt (1 + t ^ 2)) < ikr t := by
  have hS : 0 < 1 + t ^ 2 := by positivity
  have hρ : 0 < Real.sqrt (1 + t ^ 2) := Real.sqrt_pos.mpr hS
  have h1 := ScrollMath.RolledSheet.kr_le_one_add hρ
  rw [Real.sq_sqrt hS.le] at h1
  exact lt_of_le_of_lt h1 (ikr_gt_lower ht)

end ScrollMath.Involute
