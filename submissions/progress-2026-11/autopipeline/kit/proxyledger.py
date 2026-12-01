#!/usr/bin/env python3
"""proxyledger: one table of every committed arm's label-free cues against the same arm's truth score.

A lane picks among arms with cues that need no truth (mesh breaks, seam disagreement, confidence, folds). This
ledger asks, from committed run records only, whether any such cue has ever tracked the truth score of the arms it
was used to pick. Per lane and cue it gives Spearman's rho with a bootstrap 95 % interval (strata resampled) and a
shuffled-arm null (truth permuted across arms within each stratum of the lane). It refuses to rank arms by a cue
whose interval spans 0, whose null p is above 0.05, or whose sign points the wrong way, because a note of the source repository
(18 November 2026, Coilfit burst 2 on spent PHerc1447) records that "the arms that improved the truth-free cues
most scored WORSE".

  python -m kit.proxyledger build [--adapter NAME ...] [--out FILE] [--json]   rows from committed records
  python -m kit.proxyledger table [--ledger FILE] [--lane L] [--json]          per lane and cue: rho, CI, null p
  python -m kit.proxyledger rank --cue C [--lane L] [--ledger FILE] [--json]   arms by cue within each stratum, or a refusal (exit 2)
  python -m kit.proxyledger check [--json]                                     planted lanes; exit 1 on a miss

It reads only numbers already committed (docs/evidence/*/ JSON); it never opens a truth file, a label, a mesh or a
volume. Every truth number it carries is a past result on spent or planted truth: a ledger, not a new read.
Standard library only.
"""

import argparse
import json
import math
import random
import sys
from pathlib import Path

VERSION = 1
SEED = 20261119
BOOT = 1000
PERM = 1000
ALPHA = 0.05
MIN_ROWS = 6
FINDING = ("a note of the source repository (18 Nov 2026, Coilfit G1 swarm burst 2, spent PHerc1447): "
           "'the arms that improved the truth-free cues most scored WORSE'")
ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- statistics

def ranks(xs):
    """Average ranks (1-based), ties shared."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def pearson(a, b):
    n = len(a)
    if n < 2:
        return float("nan")
    ma, mb = sum(a) / n, sum(b) / n
    sab = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    saa = sum((x - ma) ** 2 for x in a)
    sbb = sum((y - mb) ** 2 for y in b)
    if saa <= 0 or sbb <= 0:
        return float("nan")
    return sab / math.sqrt(saa * sbb)


def spearman(a, b):
    return pearson(ranks(a), ranks(b))


def _groups(strata):
    g = {}
    for i, s in enumerate(strata):
        g.setdefault(s, []).append(i)
    return [g[k] for k in sorted(g, key=str)]


def bootstrap_ci(cue, truth, strata, boot=BOOT, seed=SEED):
    """Percentile 95 % interval of rho; strata are resampled whole when there are at least 5, rows otherwise."""
    rng = random.Random(seed)
    groups = _groups(strata)
    units = groups if len(groups) >= 5 else [[i] for i in range(len(cue))]
    vals = []
    for _ in range(boot):
        idx = [i for _u in range(len(units)) for i in units[rng.randrange(len(units))]]
        r = spearman([cue[i] for i in idx], [truth[i] for i in idx])
        if r == r:
            vals.append(r)
    if len(vals) < boot // 2:
        return None
    vals.sort()
    lo = vals[int(0.025 * (len(vals) - 1))]
    hi = vals[int(math.ceil(0.975 * (len(vals) - 1)))]
    return [lo, hi]


def shuffled_null(cue, truth, strata, perm=PERM, seed=SEED + 1):
    """Two-sided p of |rho| against truth permuted across arms within each stratum."""
    rng = random.Random(seed)
    obs = spearman(cue, truth)
    if obs != obs:
        return None
    groups = _groups(strata)
    hits = 0
    for _ in range(perm):
        t = list(truth)
        for g in groups:
            vals = [truth[i] for i in g]
            rng.shuffle(vals)
            for i, v in zip(g, vals):
                t[i] = v
        r = spearman(cue, t)
        if r == r and abs(r) >= abs(obs) - 1e-12:
            hits += 1
    return (1 + hits) / (1 + perm)


def assess(cue, truth, strata, boot=BOOT, perm=PERM, seed=SEED):
    """rho, CI, null p and the verdict: TRACKS (may rank upward), NEGATIVE, NOISE or TOO FEW."""
    n = len(cue)
    out = {"n": n, "strata": len(set(strata)), "rho": None, "ci": None, "null_p": None}
    if n < MIN_ROWS or len(set(truth)) < 2 or len(set(cue)) < 2:
        out["verdict"] = "TOO FEW"
        out["why"] = f"{n} rows, {len(set(truth))} distinct truth values, {len(set(cue))} distinct cue values"
        return out
    rho = spearman(cue, truth)
    ci = bootstrap_ci(cue, truth, strata, boot, seed)
    p = shuffled_null(cue, truth, strata, perm, seed + 1)
    out.update(rho=round(rho, 4), ci=None if ci is None else [round(ci[0], 4), round(ci[1], 4)],
               null_p=None if p is None else round(p, 4))
    if ci is None or p is None:
        out["verdict"], out["why"] = "TOO FEW", "degenerate resamples"
    elif p > ALPHA:
        out["verdict"], out["why"] = "NOISE", f"null p {p:.3f} above {ALPHA}"
    elif ci[0] <= 0 <= ci[1]:
        out["verdict"], out["why"] = "NOISE", f"CI [{ci[0]:.3f}, {ci[1]:.3f}] spans 0"
    elif rho < 0:
        out["verdict"], out["why"] = "NEGATIVE", f"rho {rho:.3f}: the cue points away from truth"
    else:
        out["verdict"], out["why"] = "TRACKS", f"rho {rho:.3f}, CI above 0, null p {p:.3f}"
    return out


# ---------------------------------------------------------------- adapters (committed records only)

ADAPTERS = {}


def adapter(name, about):
    def deco(fn):
        ADAPTERS[name] = {"fn": fn, "about": about}
        return fn
    return deco


def _parse_pairs(s):
    toks = str(s).split()
    out = {}
    for k, v in zip(toks[::2], toks[1::2]):
        try:
            out[k] = float(v)
        except ValueError:
            pass
    return out


COIL_CUES = ("theta_break", "z_break", "radial_bad", "skip2", "seam_bad", "dup", "kept")
# Declared from each cue's meaning, before any correlation: break, bad and duplicate rates are lower-better.
COIL_ORIENT = {"theta_break": -1, "z_break": -1, "radial_bad": -1, "skip2": -1, "seam_bad": -1, "dup": -1,
               "kept": 1}


def _coil_arm_cues(name, d):
    """The arm's own pooled cues from one ARM.json, whatever key its route used."""
    if isinstance(d.get("cues_pooled"), dict) and name in d["cues_pooled"]:
        return d["cues_pooled"][name], "cues_pooled." + name
    for key in ("cues_arm", "cues", "proxy_pooled", "cues_final"):
        if isinstance(d.get(key), dict):
            return d[key], key
    if isinstance(d.get("proxy"), dict):
        if "this_arm" in d["proxy"]:
            return _parse_pairs(d["proxy"]["this_arm"]), "proxy.this_arm"
        return d["proxy"], "proxy"
    if "proxy_cues" in d:
        return _parse_pairs(d["proxy_cues"]), "proxy_cues"
    return None, None


@adapter("coilfit-b2-1447", "Coilfit G1 swarm burst 2 on spent PHerc1447: 14 arms and 2 references; cues from "
         "arms/*.ARM.json, truth G1 from result-b2.json (Model output against organizer meshes, never held out)")
def coilfit_b2(root):
    base = Path(root) / "a folder of the source repository"
    res = json.loads((base / "result-b2.json").read_text())
    # The two references' cues, as the arms that started from them recorded them (input cues of count-icm-*).
    refs = {"ref-gref": ("count-icm-on-g", "cues_input"), "ref-reseam": ("count-icm-reseam", "cues_input")}
    rows = []
    for name, arm in res["arms"].items():
        if name in refs:
            f, key = refs[name]
            d = json.loads((base / "arms" / f"{f}.ARM.json").read_text())
            cues, src = d.get(key), f"arms/{f}.ARM.json:{key}"
        else:
            p = base / "arms" / f"{name}.ARM.json"
            if not p.exists():
                continue
            cues, key = _coil_arm_cues(name, json.loads(p.read_text()))
            src = f"arms/{name}.ARM.json:{key}"
        if not cues:
            continue
        rows.append({"lane": "coilfit-b2-1447", "stratum": "PHerc1447 v4s three bands", "arm": name,
                     "cues": {c: float(cues[c]) for c in COIL_CUES if cues.get(c) is not None},
                     "truth": float(arm["gates"]["G1"]), "truth_name": "G1 (higher better)",
                     "truth_kind": "spent organizer meshes, Model output, never held out",
                     "source": f"a folder of the source repository{src}; result-b2.json arms.{name}.gates.G1"})
    return rows, {"coilfit-b2-1447": COIL_ORIENT}


RESEAT_ORIENT = {"conf_mean": 1, "folds_share": -1, "self_contact": -1, "stretch_spread": -1}


def _reseat_row(lane, stratum, arm, m, src):
    cues = {}
    for c in ("conf_mean", "folds_share", "self_contact"):
        if m.get(c) is not None:
            cues[c] = float(m[c])
    if m.get("stretch_p5") is not None and m.get("stretch_p95") is not None:
        cues["stretch_spread"] = round(float(m["stretch_p95"]) - float(m["stretch_p5"]), 6)
    return {"lane": lane, "stratum": stratum, "arm": arm, "cues": cues, "truth": float(m["within_1"]),
            "truth_name": "within_1 (share within 1 voxel of the planted seat, higher better)",
            "truth_kind": "planted displacement on spent development hosts", "source": src}


@adapter("reseat-face", "Swarm A re-seat, face arm: variants recto, centre, recto_in, recto_edge per planted unit "
         "(host, class, seed); cues are kit.reseat geometry metrics, truth within_1 of the planted seat")
def reseat_face(root):
    p = Path(root) / "a note of the source repository"
    d = json.loads(p.read_text())
    rows = []
    for k, u in enumerate(d["units"]):
        st = f"{u['host']}/{u['class']}/{u['seed']}"
        for arm, m in u.items():
            if isinstance(m, dict) and "within_1" in m and m.get("conf_mean") is not None:
                rows.append(_reseat_row("reseat-face", st, arm, m,
                                        f"a note of the source repository:units[{k}].{arm}"))
    return rows, {"reseat-face": RESEAT_ORIENT}


@adapter("reseat-mspeak", "Swarm A re-seat, mspeak arm against no move, per planted unit (host, class, seed); "
         "cues are kit.reseat geometry metrics, truth within_1 of the planted seat")
def reseat_mspeak(root):
    p = Path(root) / "a note of the source repository"
    d = json.loads(p.read_text())
    rows = []
    for k, u in enumerate(d["units"]):
        st = f"{u['host']}/{u['class']}/{u['seed']}"
        rows.append(_reseat_row("reseat-mspeak", st, u["arm"], u,
                                f"a note of the source repository:units[{k}]"))
    return rows, {"reseat-mspeak": RESEAT_ORIENT}


def build(root=ROOT, names=None):
    names = names or sorted(ADAPTERS)
    unknown = [n for n in names if n not in ADAPTERS]
    if unknown:
        raise SystemExit(f"refused: unknown adapter {', '.join(unknown)}; known: {', '.join(sorted(ADAPTERS))}")
    rows, orient, missing = [], {}, []
    for n in names:
        try:
            r, o = ADAPTERS[n]["fn"](root)
        except FileNotFoundError as e:
            missing.append(f"{n}: {e.filename}")
            continue
        rows.extend(r)
        orient.update(o)
    return {"schema": f"proxyledger/{VERSION}", "adapters": names, "orient": orient, "rows": rows,
            "missing": missing, "label": "committed past results on spent or planted truth; no new read"}


# ---------------------------------------------------------------- table and rank

def lane_cues(ledger, lane):
    cues = set()
    for r in ledger["rows"]:
        if r["lane"] == lane:
            cues.update(r["cues"])
    return sorted(cues)


def assess_cue(ledger, lane, cue, boot=BOOT, perm=PERM, seed=SEED):
    sign = ledger.get("orient", {}).get(lane, {}).get(cue, 1)
    rows = [r for r in ledger["rows"] if r["lane"] == lane and r["cues"].get(cue) is not None]
    out = assess([sign * r["cues"][cue] for r in rows], [r["truth"] for r in rows], [r["stratum"] for r in rows],
                 boot, perm, seed)
    out.update(lane=lane, cue=cue, orient="higher better" if sign > 0 else "lower better")
    return out


def table(ledger, lane=None, boot=BOOT, perm=PERM):
    lanes = sorted({r["lane"] for r in ledger["rows"]})
    if lane:
        lanes = [x for x in lanes if x == lane]
    return [assess_cue(ledger, ln, c, boot, perm) for ln in lanes for c in lane_cues(ledger, ln)]


def rank(ledger, cue, lane=None, boot=BOOT, perm=PERM):
    """(ok, result): ok only when the cue TRACKS truth in that lane; result carries the arms or the refusal."""
    lanes = sorted({r["lane"] for r in ledger["rows"] if cue in r["cues"]})
    if lane:
        lanes = [x for x in lanes if x == lane]
    if not lanes:
        return False, {"refused": f"no lane carries cue {cue}"}
    if len(lanes) > 1:
        return False, {"refused": f"cue {cue} is in lanes {', '.join(lanes)}; name one with --lane"}
    a = assess_cue(ledger, lanes[0], cue, boot, perm)
    if a["verdict"] != "TRACKS":
        return False, {"refused": f"will not rank arms of {lanes[0]} by {cue} ({a['orient']}): {a['verdict']}, "
                                  f"{a['why']}. See {FINDING}.", "assessment": a}
    sign = ledger["orient"].get(lanes[0], {}).get(cue, 1)
    rows = [r for r in ledger["rows"] if r["lane"] == lanes[0] and r["cues"].get(cue) is not None]
    # Ranked within each stratum only: a raw cue value is not comparable across hosts or seeds, and the null and
    # the bootstrap both keep strata apart, so a cross-stratum order would claim more than was tested.
    rows.sort(key=lambda r: (str(r["stratum"]), -sign * r["cues"][cue]))
    arms, pos = [], {}
    for r in rows:
        pos[r["stratum"]] = pos.get(r["stratum"], 0) + 1
        arms.append({"stratum": r["stratum"], "rank_in_stratum": pos[r["stratum"]], "arm": r["arm"],
                     cue: r["cues"][cue]})
    return True, {"assessment": a, "ranked": "within stratum", "strata": len(pos), "arms": arms}


# ---------------------------------------------------------------- planted check

def planted(seed=SEED, n=16):
    """Synthetic lanes with known answers: a cue built from truth, a noise cue, an anti cue, a stratum confound."""
    rng = random.Random(seed)
    rows = []
    truth = [rng.random() for _ in range(n)]
    for i, t in enumerate(truth):
        rows.append({"lane": "plant", "stratum": "one", "arm": f"a{i:02d}", "truth": t,
                     "cues": {"good": t + rng.gauss(0, 0.08), "noise": rng.random(),
                              "anti": -t + rng.gauss(0, 0.08)}})
    # 6 strata of 3 arms: cue and truth share only a stratum offset. Within strata the truth order runs through
    # all 6 orders of 3 against a fixed cue order, so the within-stratum association is exactly balanced.
    orders = [(0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0)]
    for s, order in enumerate(orders):
        off = s / 6.0
        for j in range(3):
            rows.append({"lane": "confound", "stratum": f"s{s}", "arm": f"s{s}a{j}",
                         "truth": off + 0.01 * order[j], "cues": {"offset": off + 0.01 * j}})
    return {"schema": f"proxyledger/{VERSION}", "orient": {"plant": {"good": 1, "noise": 1, "anti": 1},
                                                            "confound": {"offset": 1}}, "rows": rows}


EXPECT = {("plant", "good"): ("TRACKS", True), ("plant", "noise"): ("NOISE", False),
          ("plant", "anti"): ("NEGATIVE", False), ("confound", "offset"): ("NOISE", False)}


def check(boot=400, perm=400):
    led = planted()
    out, ok = [], True
    for (lane, cue), (want, may_rank) in EXPECT.items():
        a = assess_cue(led, lane, cue, boot, perm)
        ranked, _ = rank(led, cue, lane, boot, perm)
        good = a["verdict"] == want and ranked == may_rank
        if want == "NEGATIVE":
            good = good and a["rho"] is not None and a["rho"] < 0
        ok &= good
        out.append({"lane": lane, "cue": cue, "want": want, "got": a["verdict"], "rho": a["rho"], "ci": a["ci"],
                    "null_p": a["null_p"], "ranked": ranked, "pass": good})
    return ok, out


# ---------------------------------------------------------------- command line

def _load(path):
    return json.loads(Path(path).read_text()) if path else build()


def _fmt(a):
    ci = "n/a" if a["ci"] is None else f"[{a['ci'][0]:+.3f}, {a['ci'][1]:+.3f}]"
    rho = "n/a" if a["rho"] is None else f"{a['rho']:+.3f}"
    p = "n/a" if a["null_p"] is None else f"{a['null_p']:.3f}"
    return f"{a['lane']:<16} {a['cue']:<15} {a['orient']:<13} n {a['n']:>3}  rho {rho}  CI {ci}  p {p}  {a['verdict']}"


def _cmd_build(a):
    led = build(a.root, a.adapter)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(led, indent=1) + "\n")
    if a.json:
        print(json.dumps(led, indent=1))
        return 0
    lanes = {}
    for r in led["rows"]:
        lanes.setdefault(r["lane"], []).append(r)
    for ln, rs in sorted(lanes.items()):
        print(f"{ln}: {len(rs)} rows, {len({r['stratum'] for r in rs})} strata, cues {', '.join(lane_cues(led, ln))}")
    for m in led["missing"]:
        print(f"missing: {m}")
    if a.out:
        print(f"wrote {a.out}")
    return 0 if led["rows"] else 1


def _cmd_table(a):
    rows = table(_load(a.ledger), a.lane, a.boot, a.perm)
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            print(_fmt(r))
        print(f"Model output about past arms; ranking needs TRACKS. {FINDING}.")
    return 0


def _cmd_rank(a):
    ok, res = rank(_load(a.ledger), a.cue, a.lane, a.boot, a.perm)
    if a.json:
        print(json.dumps({"ok": ok, **res}, indent=1))
    elif ok:
        print(_fmt(res["assessment"]))
        print(f"ranked within each of {res['strata']} strata; arms of different strata are not ordered")
        for r in res["arms"]:
            print(f"{r['rank_in_stratum']:>3}  {r['stratum']:<28} {r['arm']:<22} {r[a.cue]}")
    else:
        print(f"refused: {res['refused']}", file=sys.stderr)
    return 0 if ok else 2


def _cmd_check(a):
    ok, out = check()
    if a.json:
        print(json.dumps({"ok": ok, "plants": out}, indent=1))
    else:
        for r in out:
            ci = "n/a" if r["ci"] is None else f"[{r['ci'][0]:+.3f}, {r['ci'][1]:+.3f}]"
            print(f"{'PASS' if r['pass'] else 'FAIL'}  {r['lane']}/{r['cue']}: want {r['want']}, got {r['got']}, "
                  f"rho {r['rho']}, CI {ci}, p {r['null_p']}, ranked {r['ranked']}")
        print("check " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit.proxyledger", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("build", help="collect arm, cue and truth rows from committed records")
    q.add_argument("--adapter", action="append", help=f"one of {', '.join(sorted(ADAPTERS))} (repeatable; default all)")
    q.add_argument("--root", default=str(ROOT), help="repository root (default this checkout)")
    q.add_argument("--out", help="write the ledger here as JSON")
    q.add_argument("--json", action="store_true")
    q.set_defaults(fn=_cmd_build)
    for name, fn, hlp in (("table", _cmd_table, "per lane and cue: rho, bootstrap CI, shuffled-arm null p"),
                          ("rank", _cmd_rank, "arms ranked by a cue, refused unless the cue TRACKS truth")):
        q = sub.add_parser(name, help=hlp)
        if name == "rank":
            q.add_argument("--cue", required=True)
        q.add_argument("--lane")
        q.add_argument("--ledger", help="a ledger from build --out (default: build from this checkout)")
        q.add_argument("--boot", type=int, default=BOOT)
        q.add_argument("--perm", type=int, default=PERM)
        q.add_argument("--json", action="store_true")
        q.set_defaults(fn=fn)
    q = sub.add_parser("check", help="planted lanes: a tracking cue ranks, noise, anti and confound cues refuse")
    q.add_argument("--json", action="store_true")
    q.set_defaults(fn=_cmd_check)
    a = p.parse_args(argv)
    if sys.stdout.isatty():                  # the Scrolls look (AGENTS.md rule 16)
        from . import termstyle
        termstyle.script()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
