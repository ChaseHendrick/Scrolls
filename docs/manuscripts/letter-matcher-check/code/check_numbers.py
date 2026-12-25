"""Recompute the derived numbers from data/ and check that README.md prints them.

Usage, from the folder above code/:  python3 code/check_numbers.py
Exit status 0 when every check passes. Standard library only.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
FIG = json.loads((ROOT / "data" / "figures.json").read_text(encoding="utf-8"))
RES = json.loads((ROOT / "data" / "results.json").read_text(encoding="utf-8"))
M, P, D = RES["measured"], RES["published"], RES["derived"]
FAILS = []


def need(label, text):
    if text not in TEXT:
        FAILS.append(f"{label}: '{text}' is not in README.md")


def truth(label, ok):
    if not ok:
        FAILS.append(label)


def distance(a, b):
    """0 = the same mix, 1 = nothing shared (total variation), from percentages."""
    return sum(abs(x - y) for x, y in zip(a, b)) / 200


first = [n for runs in M["first_n_with_all_24"].values() for n in runs]
need("first N with all 24", f"{min(first)} to {max(first):,} shapes")
need("shapes", f"{P['shapes'] / 1e6:.1f} million shapes")
need("six-scroll share", f"{100 * P['six_scroll_shapes'] / P['shapes']:.0f} percent")
need("three-scroll share", f"about {100 * sum(P['three_scroll_shapes'].values()) / P['shapes']:.0f} percent of all shapes")
need("voxels", f"{P['voxels'] / 1e12:.1f} trillion voxels")

mix = FIG["letter_mix"]
noise = mix["smooth_noise_percent"]
scrolls = list(mix["published_percent"].values())
to_noise = [distance(noise, s) for s in scrolls]
between = [distance(scrolls[i], scrolls[j]) for i in range(3) for j in range(i)]
to_noise += [distance(mix["smooth_noise_second_checker_percent"], s) for s in scrolls]
need("noise distance", f"noise is {min(to_noise):.2f} to {max(to_noise):.2f} away")
need("scroll distance", f"differ from each other by {min(between):.2f} to {max(between):.2f}")
for name, column in [("noise", noise), *mix["published_percent"].items(), ("second noise", mix["smooth_noise_second_checker_percent"])]:
    truth(f"{name} does not add up to 100 percent", abs(sum(column) - 100) < 0.2)

ratio = P["shuffle_real_shapes"] / P["shuffle_control_shapes"]
fair = (P["shuffle_real_shapes"] / P["shuffle_real_faces"]) / (P["shuffle_control_shapes"] / D["control_faces_at_most"])
need("published ratio", f"the published ratio, {ratio:,.0f} to 1, divides")
need("published ratio, table", f"| {ratio:,.0f} to 1 |")
need("surfaces", f"from {P['shuffle_real_faces']:,} surfaces by shapes from at most {D['control_faces_at_most']}")
need("fair ratio", f"at most {fair:.1f} to 1")
need("shapes left after the shuffle", "{} to {} shapes left".format(*M["fiber_shuffle_shapes_left"]))
need("fiber ratio", "{} to {} to 1".format(*M["fiber_shuffle_ratio"]))
need("fiber mix", "{} to {} away".format(*M["fiber_mix_distance"]))
need("other grain", "{} to {} away".format(*M["other_grain_mix_distance"]))
need("other scrolls", "{} to {} away".format(*M["other_scrolls_nearest_noise_distance"]))
need("checker", f"{P['checker']['candidates']} candidates, {P['checker']['accepted']} accepted")
need("best noise score", f"scored up to {M['best_noise_score']:.3f}")
one = M["figure1"]
need("figure 1 size", "{} by {} mm".format(*one["size_mm"]))
need("figure 1 shapes", f"{one['shapes']} shapes")
need("figure 1 letters", f"{one['letters']} different Greek letters")
drawn = M["drawn_letters_right_percent"]
for lo, hi in drawn.values():
    truth(f"range {lo} to {hi} is upside down", lo <= hi)
thin, thin_f = drawn["small thin, clean sheet"], drawn["small thin, fibers"]
real, real_f = drawn["real size, quarter resolution, clean sheet"], drawn["real size, quarter resolution, fibers"]
full, full_f = drawn["real size, full resolution, clean sheet"], drawn["real size, full resolution, fibers"]
trio, trio_f = drawn["three-scroll engine, quarter resolution, clean sheet"], drawn["three-scroll engine, quarter resolution, fibers"]
need("abstract, clean sheets", f"{min(thin[0], real[0])} to {max(thin[1], real[1])} percent of drawn letters")
need("text, clean sheets", f"{thin[0]} to {thin[1]} percent right for small, thin letters, and {real[0]} to {real[1]} percent for real-size")
need("text, fibers", f"cut this to {thin_f[0]} to {thin_f[1]} and {real_f[0]} to {real_f[1]} percent")
truth("full resolution differs between clean and fibers, but the text gives one range", full == full_f)
need("full resolution, alt text", f"full resolution {full[0]} to {full[1]}, on a clean sheet and on fibers")
runs = M["full_resolution_fiber_runs_percent"]
need("full resolution, runs", "{}, {} and {} percent".format(*runs))
truth("full resolution range does not match its runs", [min(runs), max(runs)] == full_f)
need("full resolution, mean", f"about {sum(runs) / len(runs):.0f} percent of the time, which is chance")
place = M["letter_place_given_right_percent"]
at = "package engine, real size, full resolution, pen 0.19 mm, "
need("place given, abstract", f"it reached {place[at + 'fibers']} percent")
need("place given, text", f"named {place[at + 'fibers']} percent right on fibers and {place[at + 'clean sheet']} percent on a clean sheet")
trio_p, trio_0 = place["three-scroll engine, quarter resolution"], place["three-scroll engine, quarter resolution, no ink"]
need("place given, three-scroll engine", "{} to {} percent, against {} to {} percent on sheets without ink".format(*trio_p, *trio_0))
need("three-scroll engine", f"{trio[0]} to {trio[1]} percent on a clean sheet and {trio_f[0]} to {trio_f[1]} on fibers")

g = M["fragment"]
b, s = g["best"], g["scan_letters"]
need("fragment, area", "{} to {} square centimeters".format(*g["area_cm2"]))
need("fragment, settings", f"None of the {g['settings']} settings reached {g['mark_auc']:.2f}")
truth("a setting did reach the mark", b["auc"] < g["mark_auc"])
need("fragment, best", f"AUC {b['auc']}, points {b['more_points_on_ink_percent']} percent more often on ink")
need("fragment, others", f"({g['same_engine_other_order_auc']}) and on its own planes ({g['same_engine_own_planes_auc']}, an extra run)")
need("fragment, filter", f"about as well ({g['contrast_filter_auc']})")
need("fragment, range", "95 percent range is {} to {}".format(*b["ci95"]))
need("fragment, corrected bound", f"the lower bound is {b['lower_bound_corrected']}")
need("fragment, validity", f"engine {g['validity_check']['needed']:.2f}, and it gave {g['validity_check']['got']}")
truth("the validity check did pass, but the text says it failed", g["validity_check"]["got"] < g["validity_check"]["needed"])
second = g["second_measure_same_tile_package_engine"]
need("fragment, second measure", "({}, 95 percent range {} to {})".format(second["auc"], *second["range_95"]))
need("fragment, thin ink, best engine", f"The best engine gave {g['planted_thin_ink_best_engine_auc']}, just under the mark")
need("fragment, bright ink, other engine", f"another engine saw it at full resolution ({g['planted_bright_ink_other_engine_full_resolution_auc']})")
need("fragment, letters", f"for {s['letters']} whole letters, the package's engine was right in {s['right']} of {s['answers']} answers")
need("fragment, perfect ink", "named {} to {} of 17 letters right".format(*g["perfect_thin_ink_right_of_17"]))
need("fragment, wide ink", f"at most {g['perfect_wide_ink_right_of_17_at_most']} of 17")
q = g["planted_bright_ink_auc"]
need("fragment, planted", f"plain brightness ({q['brightness']}) but hardly by the package's engine at full resolution ({q['package_engine']})")
need("fragment, planted, shrunk", f"did see it ({q['package_engine_scan_shrunk_three_times']})")

if FAILS:
    print("\n".join(FAILS))
    sys.exit(1)
print("all checks passed")
