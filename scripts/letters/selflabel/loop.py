#!/usr/bin/env python3
"""Self-label loop for the letter classifier on a scroll's placed letter boxes (selflabel-v1, frozen 24 Nov 2026).

The letter classifier O5 (three letterclass runs) reads the placed letter boxes, a Greek letter language model
(socratos-kn, built with no Herculaneum author) corrects each line's read, the corrected letters retrain O5, three
rounds. Arms: `lm` (the language model), `sham` (the same model's letter shares with no context), `look` (the same
fine-tune with no pseudo-labels) and the `oracle` ceiling (true letters for the boxes `lm` round 0 keeps, one round,
last). Two folds: the models that read a fold were trained only on the other fold's pseudo-labels.

The loop never reads a true letter: `prep` writes the boxes' geometry (lines.json) and the crops with every letter
blanked (unlab.npz); every later step but `score` (and the oracle arm, which runs last) reads only those.

  python loop.py prep --boxes BOXES.json --crops CROPS.npz --between BETWEEN.npz --out RUN [--exclude-segment SEG]
  python loop.py loop --run RUN --hc HC_ROOT --o5 O5_DIR --lm SPEC [--arms look,lm,sham] [--rounds 3] [--parallel 6]
                      [--max-steps N] [--device cuda] [--ref-read O5.json]
  python loop.py score --run RUN --boxes BOXES.json --text TEXT.json --out SCORE.json
  python loop.py synth --hc HC_ROOT --lm SPEC --out DIR          # rehearsal scroll from Hell-Char crops

Model output on published ink maps of a published text; not a reading.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts" / "letters"))

from kit import selflabel as S  # noqa: E402

RUNS = ("cb128", "cs128s0", "cs128s1")    # O5, letterclass-v1
KEEP, BEAM, ROUNDS = 0.6, 128, 3
BETWEEN_GAP, NEIGHBOUR_GAP = 0.25, 0.15     # map_place.py's controls, unchanged
N_BOOT, SEED = 20000, 0
REF_AGREE = 0.98
MAX_MISSING = 0.01        # VOID when a round's read misses more than this share of boxes
C3_NEED = 7               # C3 counts only letters whose 7 letters before them are known (socratos-kn's order - 1)
C3_MIN_BITS = 1.5         # VOID when the language model scores the test text below this (it saw the text)
PRIOR = "fit"             # the prior subtracted in the decode: "fit" (training counts) or "emp" (mean prediction);
                          # chosen on a synthetic rehearsal's reads (`priors`) before any real run, then frozen
NOTE = "Model output on published ink maps of a published text; not a reading."


def jload(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def jsave(obj, p):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ------------------------------------------------------------------ prep: geometry and blanked crops only

def prep(boxes_p, crops_p, between_p, out, exclude=()):
    import maplook
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    boxes = jload(boxes_p)
    segs = {b["segment"] for b in boxes["boxes"]}
    for seg in exclude:
        if seg in segs:
            raise SystemExit(f"VOID: a box lies on {seg}")
    L = S.lines(boxes)
    F = S.folds(L)
    jsave({"note": NOTE, "lines": L, "digest": S.digest(L)}, out / "lines.json")
    jsave({"folds": F, "boxes": {f: sum(len(x["ids"]) for x in L if F[x["segment"]] == f) for f in "AB"}},
          out / "folds.json")
    rec = {"boxes": len(boxes["boxes"]), "lines": len(L), "segments": sorted(segs)}
    for name, src in (("unlab", crops_p), ("unlab-between", between_p)):
        d = maplook.load_dev(src)
        items = [(i, "unlab", u, "?", c) for i, u, c in zip(d["ids"], d["unit"], d["crops"])]
        maplook.save_dev(items, out / f"{name}.npz")
        rec[name] = len(items)
    jsave(rec, out / "prep.json")
    log("prep", rec)
    return rec


# ------------------------------------------------------------------ reads, decodes, pseudo-labels

def load_unlab(p):
    import maplook
    d = maplook.load_dev(p)
    assert set(d["letter"]) <= {"?"}, "the loop reads blanked crops only"
    return d


def read(dev, runs, ids, device):
    import icdar_train as it
    idx = [k for k, i in enumerate(dev["ids"]) if i in ids]
    lp = it.predict_folder(",".join(map(str, runs)), [dev["crops"][k] for k in idx], device=device)
    return {dev["ids"][k]: [round(float(x), 5) for x in v] for k, v in zip(idx, lp)}


def prior(runs):
    """Log class shares the runs were fitted on: fit_counts (every item a fine-tune saw, pseudo-labelled boxes with
    their repeats) when present, else the released runs' train_counts; the mean over the ensemble."""
    shares = []
    for f in runs:
        c = jload(Path(f) / "config.json")
        c = np.array(c.get("fit_counts") or c["train_counts"], float)
        shares.append(np.log(np.maximum(c, 0.5) / c.sum()))
    return np.mean(shares, axis=0)


def decode_fold(reads, runs_by_fold, ids, L, F, lm, mode=None):
    """Decode each fold's lines with the prior of the models that read that fold: their fitted counts ("fit"), or
    their mean prediction on the fold's boxes ("emp"), the same prior for the between-line crops."""
    mode = mode or PRIOR
    out = {"dec": {}, "between": {}}
    for f in "AB":
        Lf = [x for x in L if F[x["segment"]] == f]
        if mode == "emp":
            pr = S.empirical_prior(reads["read"], [i for x in Lf for i in x["ids"]])
        else:
            pr = prior(runs_by_fold[f])
        for k in ("read", "between"):
            out["dec" if k == "read" else "between"].update(S.decode(reads[k], pr, Lf, lm, BEAM))
    return out


DEV_ARMS = ("oracle", "shuffle")   # synthetic rehearsal only: pseudo-labels from truth, or truth moved round
LOOK = "look"                      # the fine-tune with no pseudo-labels: map-look Hell-Char only, read and decoded


def load_lm(spec, arm):
    """The decode's language model: socratos-kn read with an open line start (kit.selflabel.OpenLM), or for the
    sham its order-1 letter shares."""
    from kit import greeklm
    lm = greeklm.load(spec)
    return S.UnigramLM.from_lm(lm) if arm == "sham" else S.OpenLM.from_lm(lm)


def train_cmd(hc, init, out, real, max_steps, workers):
    cmd = [sys.executable, str(REPO / "scripts/letters/maplook_train.py"), "train", "--hellchar", str(hc),
           "--init", str(init), "--out", str(out), "--seed", "0"]
    if real:
        cmd += ["--real", str(real)]
    if max_steps:
        cmd += ["--max-steps", str(max_steps)]
    if workers is not None:
        cmd += ["--workers", str(workers)]
    return cmd


def drop_weights(rd):
    for p in Path(rd).glob("m-*/model.pt"):
        p.unlink()          # reads are written; configs, train logs and weight hashes stay


def dev_labels(arm, lab, dev_truth):
    """oracle: the kept boxes get their true letters; shuffle: the same letters moved one place round."""
    ks = sorted(lab)
    t = [dev_truth[i] for i in ks]
    if arm == "shuffle":
        t = t[1:] + t[:1]
    return dict(zip(ks, t))


def pseudo_npz(dev, labels, out):
    import maplook
    items = [(i, "pseudo", u, labels[i], c) for i, u, c in zip(dev["ids"], dev["unit"], dev["crops"]) if i in labels]
    maplook.save_dev(items, out)
    return len(items)


def train_jobs(specs, parallel, log_dir):
    """specs: [(name, cmd)]; runs at most `parallel` at once; every one must exit 0 and leave model.pt."""
    live, todo = [], list(specs)
    while todo or live:
        while todo and len(live) < parallel:
            name, cmd = todo.pop(0)
            f = open(Path(log_dir) / f"{name}.log", "w")
            live.append((name, subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT), f))
        time.sleep(5)
        for x in list(live):
            if x[1].poll() is not None:
                x[2].close()
                live.remove(x)
                if x[1].returncode != 0:
                    for y in live:
                        y[1].kill()
                    raise SystemExit(f"training {x[0]} failed ({x[1].returncode}); see {log_dir}/{x[0]}.log")
                log("trained", x[0])


def checkpoint(run):
    """With SL_SYNC set (a local folder), copy the run folder there after each finished step."""
    dst = os.environ.get("SL_SYNC")
    if dst:
        shutil.copytree(str(run), dst, dirs_exist_ok=True)
        log("checkpoint", dst)


def loop(run, hc, o5, lm_spec, arms, rounds, parallel, max_steps, device, ref_read, workers, dev_truth=None,
         ceiling=False):
    """The arms run in the order given; the oracle ceiling arm (true letters for the boxes the lm decode of round 0
    kept) runs last and nothing reads its outputs but score."""
    run = Path(run)
    arms = [(a.split(":")[0], int(a.split(":")[1]) if ":" in a else rounds) for a in arms]
    truth_p, dev_truth = dev_truth, None
    dev = {a for a, _ in arms if a in DEV_ARMS}
    if dev:
        if ceiling:   # real boxes: the true letters are read only when the oracle arm starts (load_truth below)
            if dev != {"oracle"} or arms[-1][0] != "oracle":
                raise SystemExit("on real boxes only the oracle ceiling arm, and it runs last")
        elif not str(jload(truth_p).get("note", "")).startswith("synthetic"):
            raise SystemExit("shuffle runs on the synthetic rehearsal only; oracle on real boxes only as --ceiling")

    def load_truth():
        return {b["id"]: b["letter"] for b in jload(truth_p)["boxes"]}
    total = 1 + sum(1 if a == LOOK else r for a, r in arms)
    L = jload(run / "lines.json")["lines"]
    F = jload(run / "folds.json")["folds"]
    dev, between = load_unlab(run / "unlab.npz"), load_unlab(run / "unlab-between.npz")
    ids = {f: {i for x in L if F[x["segment"]] == f for i in x["ids"]} for f in "AB"}
    base = [Path(o5) / r for r in RUNS]
    state_p = run / "state.json"
    state = jload(state_p) if state_p.exists() else {"done": []}
    allids = ids["A"] | ids["B"]

    r0 = run / "r0"
    if "r0" not in state["done"]:
        reads = {"read": read(dev, base, allids, device), "between": read(between, base, allids, device)}
        jsave(reads, r0 / "read.json")
        if ref_read:
            ref = jload(ref_read)["answers"]
            ans = S.raw_answers(reads["read"])
            common = [i for i in ans if i in ref]
            agree = float(np.mean([S.canon(ans[i]) == S.canon(ref[i]) for i in common])) if common else 0.0
            jsave({"agree": round(agree, 4), "boxes": len(common), "need": REF_AGREE}, r0 / "ref-agree.json")
            if agree < REF_AGREE:
                raise SystemExit(f"VOID: round-0 read agrees {agree:.4f} with the reference read, under {REF_AGREE}")
        state["done"].append("r0")
        jsave(state, state_p)
        checkpoint(run)
    print(f"PROGRESS 1/{total}", flush=True)
    step = 1
    for arm, rounds in arms:
        lm = load_lm(lm_spec, "sham" if arm == "sham" else "lm")
        dec_p = run / arm / "r0" / "dec.json"
        if not dec_p.exists():
            jsave(decode_fold(jload(r0 / "read.json"), {"A": base, "B": base}, ids, L, F, lm), dec_p)
        if arm == LOOK:
            rounds = 1
        for r in range(1, rounds + 1):
            rd = run / arm / f"r{r}"
            key = f"{arm}/r{r}"
            if key not in state["done"]:
                rd.mkdir(parents=True, exist_ok=True)
                specs, chosen, runs_by_fold = [], {}, {}
                if arm == LOOK:
                    for rn, b in zip(RUNS, base):
                        specs.append((f"{arm}-{rn}", train_cmd(hc, b, rd / f"m-{rn}", None, max_steps, workers)))
                    runs_by_fold = {f: [rd / f"m-{rn}" for rn in RUNS] for f in "AB"}
                else:
                    dec = jload(run / arm / f"r{r - 1}" / "dec.json")["dec"]
                    for f in "AB":
                        other = "B" if f == "A" else "A"
                        lab = S.pick(dec, sorted(ids[other]), KEEP)
                        if arm in DEV_ARMS:
                            dev_truth = dev_truth or load_truth()
                            lab = dev_labels(arm, lab, dev_truth)
                        chosen[f] = len(lab)
                        pseudo_npz(dev, lab, rd / f"pseudo-for-{f}.npz")
                        for rn, b in zip(RUNS, base):
                            specs.append((f"{arm}-r{r}-{f}-{rn}",
                                          train_cmd(hc, b, rd / f"m-{f}-{rn}", rd / f"pseudo-for-{f}.npz", max_steps, workers)))
                        runs_by_fold[f] = [rd / f"m-{f}-{rn}" for rn in RUNS]
                jsave(chosen, rd / "pseudo-counts.json")
                train_jobs(specs, parallel, rd)
                reads = {"read": {}, "between": {}}
                for f in "AB":
                    reads["read"].update(read(dev, runs_by_fold[f], ids[f], device))
                    reads["between"].update(read(between, runs_by_fold[f], ids[f], device))
                jsave(reads, rd / "read.json")
                jsave(decode_fold(reads, runs_by_fold, ids, L, F, lm), rd / "dec.json")
                drop_weights(rd)
                state["done"].append(key)
                jsave(state, state_p)
                checkpoint(run)
            step += 1
            print(f"PROGRESS {step}/{total}", flush=True)
    log("loop done")


# ------------------------------------------------------------------ score: the only step that reads truth

def score(run, boxes_p, out, rounds=ROUNDS, text_p=None, lm_spec="socratos-kn", need_text=True, ceiling=True):
    """The frozen readout: gates, accuracies, paired differences, controls and the verdict. The only step that
    reads truth."""
    run = Path(run)
    boxes = jload(boxes_p)
    B = {b["id"]: b for b in boxes["boxes"]}
    truth = {i: S.canon(b["letter"]) for i, b in B.items()}
    L = jload(run / "lines.json")["lines"]
    ids = [i for x in L for i in x["ids"]]

    def path(arm, r, kind):
        return run / "r0" / "read.json" if (kind == "read.json" and r == 0) else run / arm / f"r{r}" / kind

    def raw(arm, r, k="read"):
        return S.raw_answers(jload(path(arm, r, "read.json"))[k])

    def dec(arm, r, k="dec"):
        return {i: v["letter"] for i, v in jload(path(arm, r, "dec.json"))[k].items()}

    def ctrl(ans, ans_b):
        acc = S.accuracy(ans, truth, ids)
        b_acc = S.accuracy(ans_b, truth, [i for i in ids if i in ans_b])
        nb = float(np.mean([ans.get(i, "") != truth[i] and ans.get(i, "") in {S.canon(B[i]["prev"]), S.canon(B[i]["next"])} - {"?"}
                            for i in ids]))
        return {"accuracy": acc, "between_accuracy": b_acc, "neighbour_share": round(nb, 4),
                "between_control": bool(acc - b_acc >= BETWEEN_GAP), "neighbour_control": bool(acc - nb >= NEIGHBOUR_GAP)}

    plan = [("lm", r) for r in range(rounds + 1)] + [("sham", r) for r in range(rounds + 1)] + [(LOOK, 0), (LOOK, 1)]
    if ceiling:
        plan += [("oracle", 0), ("oracle", 1)]
    # VOID gates: G1 and its coverage, every stored read and decode covers 99 % of boxes, all finite
    gates = {"missing": {}, "nonfinite": 0}
    ra = run / "r0" / "ref-agree.json"
    g1 = jload(ra) if ra.exists() else None
    gates["g1"] = g1
    gates["g1_ok"] = bool(g1 and g1["agree"] >= REF_AGREE and g1["boxes"] >= (1 - MAX_MISSING) * len(ids))
    for arm, r in plan:
        for kind, keys in (("read.json", ("read", "between")), ("dec.json", ("dec", "between"))):
            p = path(arm, r, kind)
            if not p.exists():
                gates["missing"][f"{arm}/r{r}/{kind}"] = 1.0
                continue
            j = jload(p)
            for k in keys:
                gates["missing"][f"{arm}/r{r}/{kind}:{k}"] = round(1 - sum(i in j[k] for i in ids) / len(ids), 4)
            if kind == "read.json":
                gates["nonfinite"] += sum(not np.all(np.isfinite(np.asarray(v, float))) for k in keys for v in j[k].values())
    gates["reads_ok"] = max(gates["missing"].values()) <= MAX_MISSING and gates["nonfinite"] == 0
    if text_p:
        from kit import greeklm
        lm = S.OpenLM.from_lm(greeklm.load(lm_spec))
        tx = jload(text_p)
        cols = sorted({int(b["column"]) for b in B.values()})
        runs = ["?".join(str(L_["letters"]) for L_ in sorted(tx["columns"][str(c)], key=lambda x: int(x["line"])))
                for c in cols if str(c) in tx["columns"]]
        bits, n = S.c3_bits(runs, lm, need=C3_NEED)
        gates["c3_bits_per_letter"] = round(float(bits), 4) if bits is not None else None
        gates["c3_letters"] = n
        gates["c3_ok"] = bool(bits is not None and bits >= C3_MIN_BITS)
    else:
        gates["c3_ok"] = None
    res = {"note": NOTE, "boxes": len(ids), "lines": len(L), "gates": gates}
    if not gates["reads_ok"]:
        res["verdict"] = "VOID"
        res["why"] = "a stored read or decode is missing or not finite"
        res["digest"] = S.digest(res)
        jsave(res, out)
        log("verdict VOID", res["why"])
        return res
    res["rounds"] = {arm: [{"round": r, "raw": S.accuracy(raw(arm, r), truth, ids),
                            "decoded": S.accuracy(dec(arm, r), truth, ids)}
                           for r in range(rounds + 1 if arm in ("lm", "sham") else 2)]
                     for arm in ("lm", "sham", LOOK) + (("oracle",) if ceiling else ())}
    d0, d3, dl = dec("lm", 0), dec("lm", rounds), dec(LOOK, 1)
    P = lambda a_, b_: S.paired(a_, b_, truth, L, N_BOOT, SEED)   # noqa: E731
    res["primary"] = {"lm_r3_minus_lm_r0": P(d3, d0), "lm_r3_minus_look": P(d3, dl)}
    res["secondary"] = {
        "S1_lm_r3_decoded_minus_raw_o5": P(d3, raw("lm", 0)),
        "S2_lm_r3_raw_minus_raw_o5": P(raw("lm", rounds), raw("lm", 0)),
        "S3_lm_r3_minus_sham_r3": P(d3, dec("sham", rounds)),
        "S4_sham_r3_minus_sham_r0": P(dec("sham", rounds), dec("sham", 0)),
        "S5_look_minus_lm_r0": P(dl, d0),
    }
    if ceiling:
        res["ceiling"] = {"oracle_r1_minus_look": P(dec("oracle", 1), dl), "oracle_r1_minus_lm_r0": P(dec("oracle", 1), d0)}
    res["controls"] = {"lm_r3_raw": ctrl(raw("lm", rounds), raw("lm", rounds, "between")),
                       "lm_r3_decoded": ctrl(d3, dec("lm", rounds, "between")),
                       "lm_r0_decoded": ctrl(d0, dec("lm", 0, "between")),
                       "look_decoded": ctrl(dl, dec(LOOK, 1, "between"))}
    ok = all(c["between_control"] and c["neighbour_control"] for c in res["controls"].values()) \
        and gates["g1_ok"] and gates["c3_ok"] is not False and (gates["c3_ok"] is True or not need_text)
    lo0 = res["primary"]["lm_r3_minus_lm_r0"]["ci95"][0]
    lo1 = res["primary"]["lm_r3_minus_look"]["ci95"][0]
    if not ok:
        verdict = "VOID"
    elif lo0 is not None and lo0 > 0 and lo1 is not None and lo1 > 0:
        verdict = "CLIMBS"
    else:
        verdict = "DIES"
    if ceiling and verdict == "DIES":   # the ceiling resolves only under the primary's own two-bound rule
        lo_c = [res["ceiling"][k]["ci95"][0] for k in ("oracle_r1_minus_look", "oracle_r1_minus_lm_r0")]
        res["ceiling_resolved"] = bool(all(x is not None and x > 0 for x in lo_c))
    res["verdict"] = verdict
    res["digest"] = S.digest(res)
    jsave(res, out)
    log("verdict", verdict, res["primary"])
    return res


def table(run, boxes_p, out):
    """Development table for any arms and rounds present (the rehearsal); no verdict."""
    run = Path(run)
    truth = {b["id"]: S.canon(b["letter"]) for b in jload(boxes_p)["boxes"]}
    L = jload(run / "lines.json")["lines"]
    ids = [i for x in L for i in x["ids"]]
    r0 = jload(run / "r0" / "read.json")
    res = {"note": "development table", "raw_r0": S.accuracy(S.raw_answers(r0["read"]), truth, ids),
           "raw_r0_between": S.accuracy(S.raw_answers(r0["between"]), truth, ids), "arms": {}}
    for d in sorted(p for p in run.iterdir() if p.is_dir() and (p / "r0" / "dec.json").exists()):
        rows = []
        for r in range(0, 10):
            dp = d / f"r{r}" / "dec.json"
            if not dp.exists():
                break
            dj = jload(dp)
            row = {"round": r, "decoded": S.accuracy({i: v["letter"] for i, v in dj["dec"].items()}, truth, ids),
                   "decoded_between": S.accuracy({i: v["letter"] for i, v in dj["between"].items()}, truth, ids)}
            if r:
                rj = jload(d / f"r{r}" / "read.json")
                row["raw"] = S.accuracy(S.raw_answers(rj["read"]), truth, ids)
                row["raw_between"] = S.accuracy(S.raw_answers(rj["between"]), truth, ids)
                row["pseudo_counts"] = jload(d / f"r{r}" / "pseudo-counts.json")
            rows.append(row)
        last = rows[-1]["round"]
        dl = {i: v["letter"] for i, v in jload(d / f"r{last}" / "dec.json")["dec"].items()}
        d0 = {i: v["letter"] for i, v in jload(d / "r0" / "dec.json")["dec"].items()}
        res["arms"][d.name] = {"rounds": rows, "decoded_last_minus_r0": S.paired(dl, d0, truth, L, N_BOOT, SEED)}
    lk = run / LOOK / "r1" / "dec.json"
    if lk.exists():   # the rehearsal's pilot rule compares every arm's last round with look
        dk = {i: v["letter"] for i, v in jload(lk)["dec"].items()}
        for name, a in res["arms"].items():
            if name != LOOK:
                last = a["rounds"][-1]["round"]
                dl = {i: v["letter"] for i, v in jload(run / name / f"r{last}" / "dec.json")["dec"].items()}
                a["decoded_last_minus_look"] = S.paired(dl, dk, truth, L, N_BOOT, SEED)
    jsave(res, out)
    print(json.dumps(res, ensure_ascii=False))
    return res


def priors(run, boxes_p, out, o5=None, lm_spec="socratos-kn"):
    """Development only (the prior rule, on the synthetic rehearsal): every stored read decoded again with each
    prior, its accuracy, and each arm's last round against look."""
    run = Path(run)
    truth = {b["id"]: S.canon(b["letter"]) for b in jload(boxes_p)["boxes"]}
    L = jload(run / "lines.json")["lines"]
    F = jload(run / "folds.json")["folds"]
    ids = {f: {i for x in L if F[x["segment"]] == f for i in x["ids"]} for f in "AB"}
    allids = [i for x in L for i in x["ids"]]
    lm = load_lm(lm_spec, "lm")
    res = {"note": "development: priors compared on synthetic reads", "modes": {}}
    for mode in ("fit", "emp"):
        acc, decs = {}, {}
        for d in sorted(p for p in run.iterdir() if p.is_dir() and (p / "r1" / "read.json").exists()):
            lmx = load_lm(lm_spec, "sham") if d.name == "sham" else lm
            r = max(int(q.name[1:]) for q in d.iterdir() if q.name.startswith("r") and (q / "read.json").exists())
            rd = d / f"r{r}"
            runs = {f: sorted(rd.glob(f"m-{f}-*")) or sorted(rd.glob("m-*")) for f in "AB"}
            dj = decode_fold(jload(rd / "read.json"), runs, ids, L, F, lmx, mode)
            decs[d.name] = {i: v["letter"] for i, v in dj["dec"].items()}
            acc[f"{d.name}/r{r}"] = S.accuracy(decs[d.name], truth, allids)
        if o5:
            base = [Path(o5) / x for x in RUNS]
            d0 = decode_fold(jload(run / "r0" / "read.json"), {"A": base, "B": base}, ids, L, F, lm, mode)
            acc["r0"] = S.accuracy({i: v["letter"] for i, v in d0["dec"].items()}, truth, allids)
        vs = {k: S.paired(v, decs[LOOK], truth, L, N_BOOT, SEED) for k, v in decs.items() if k != LOOK and LOOK in decs}
        keys = [k for k in acc if k == "r0" or k.split("/")[0] in (LOOK, "oracle", "lm")]
        res["modes"][mode] = {"accuracy": acc, "last_minus_look": vs,
                              "rule_mean": round(float(np.mean([acc[k] for k in keys])), 4) if keys else None}
    m = res["modes"]
    res["chosen"] = "emp" if m["emp"]["rule_mean"] is not None and m["emp"]["rule_mean"] > m["fit"]["rule_mean"] + 0.001 \
        else "fit"
    jsave(res, out)
    print(json.dumps(res, ensure_ascii=False))
    return res


# ------------------------------------------------------------------ synth: a rehearsal scroll, no real truth

def synth(hc, lm_spec, out, n_lines=60, per_line=16, n_seg=6, gap=0.15, noise=0.35, seed=0):
    """Lines of text sampled from perseus2-kn5-like LM_SPEC, each letter a Hell-Char crop of a held-back papyrus
    (TM) drawn in the map look plus noise. Writes boxes.json, crops.npz, crops-between.npz (pure noise), and
    hc-train/ (Hell-Char without the held-back papyri, for the loop's fine-tunes)."""
    import csv
    import shutil
    import icdar_train as it
    import maplook
    import maplook_train as mt
    from kit import greeklm
    rng = np.random.default_rng(seed)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    items = it.hellchar_items(hc)
    tms = sorted({t for *_, t in items})
    held = set(rng.choice(tms, size=max(1, len(tms) // 5), replace=False).tolist())
    pool = {}
    for a, c, t in items:
        if t in held:
            pool.setdefault(c, []).append(a)
    lm = greeklm.load(lm_spec)
    text = lm.sample(rng, n_lines * per_line * 2)
    boxes, crops, between = [], [], []
    pos = 0
    for k in range(n_lines):
        seg = f"syn{k % n_seg}"
        line = text[pos:pos + per_line]
        pos += per_line
        for j, ch in enumerate(line):
            if rng.random() < gap:
                continue
            c = S.ALPHABET.index(S.canon(ch))
            if c not in pool:
                continue
            src = pool[c][int(rng.integers(len(pool[c])))]
            g = mt.map_look(src, rng).astype(float)
            g = np.clip(g + rng.normal(0, noise * 255, g.shape), 0, 255).astype(np.uint8)
            bid = f"{seg}:c1:l{k}:{j}"
            boxes.append({"id": bid, "segment": seg, "column": 1, "line": k, "index": j, "letter": S.canon(ch),
                          "prev": S.canon(line[j - 1]) if j else "?", "next": S.canon(line[j + 1]) if j + 1 < len(line) else "?"})
            crops.append((bid, "SYN", f"{seg}:c1:l{k}", S.canon(ch), g))
            nz = np.clip(rng.normal(150, noise * 255, g.shape), 0, 255).astype(np.uint8)
            between.append((bid, "SYN", f"{seg}:c1:l{k}", S.canon(ch), nz))
    jsave({"note": "synthetic rehearsal; no scroll data", "boxes": boxes}, out / "boxes.json")
    maplook.save_dev(crops, out / "crops.npz")
    maplook.save_dev(between, out / "crops-between.npz")
    h = out / "hc-train"
    (h / "cliplets").mkdir(parents=True, exist_ok=True)
    with open(Path(hc) / "hellchar.csv", newline="", encoding="utf-8") as f, \
            open(h / "hellchar.csv", "w", newline="", encoding="utf-8") as g:
        rd = csv.DictReader(f)
        w = csv.DictWriter(g, fieldnames=rd.fieldnames)
        w.writeheader()
        for r in rd:
            if r["TM"].strip() not in held:
                w.writerow(r)
                src = Path(hc) / "cliplets" / r["filename"]
                if src.exists():
                    dst = h / "cliplets" / r["filename"]
                    if not dst.exists():
                        os.link(src, dst) if hasattr(os, "link") else shutil.copy(src, dst)
    log("synth", len(boxes), "boxes,", len(held), "held-back papyri")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prep")
    p.add_argument("--boxes", required=True)
    p.add_argument("--crops", required=True)
    p.add_argument("--between", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--exclude-segment", action="append", default=[],
                   help="a segment no box may lie on (repeatable); prep stops when one does")
    lp = sub.add_parser("loop")
    lp.add_argument("--run", required=True)
    lp.add_argument("--hc", required=True)
    lp.add_argument("--o5", required=True)
    lp.add_argument("--lm", required=True)
    lp.add_argument("--arms", default="look,lm,sham")
    lp.add_argument("--rounds", type=int, default=ROUNDS)
    lp.add_argument("--parallel", type=int, default=6)
    lp.add_argument("--max-steps", type=int)
    lp.add_argument("--workers", type=int)
    lp.add_argument("--device", default="cpu")
    lp.add_argument("--ref-read")
    lp.add_argument("--dev-truth", help="synthetic boxes.json, for the oracle and shuffle rehearsal arms only")
    lp.add_argument("--ceiling", action="store_true", help="allow the oracle arm on real boxes, as the ceiling")
    s = sub.add_parser("score")
    s.add_argument("--run", required=True)
    s.add_argument("--boxes", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--rounds", type=int, default=ROUNDS)
    s.add_argument("--no-ceiling", action="store_true", help="rehearsal only: no oracle arm to score")
    s.add_argument("--text", help="the edition text.json (C3): {\"columns\": {COL: [{\"line\", \"letters\"}]}}")
    s.add_argument("--lm", default="socratos-kn")
    s.add_argument("--no-text-ok", action="store_true", help="rehearsal only: score without C3")
    t = sub.add_parser("table")
    t.add_argument("--run", required=True)
    t.add_argument("--boxes", required=True)
    t.add_argument("--out", required=True)
    q = sub.add_parser("priors", help="development: the prior rule on the synthetic rehearsal's reads")
    q.add_argument("--run", required=True)
    q.add_argument("--boxes", required=True)
    q.add_argument("--out", required=True)
    q.add_argument("--o5", help="the released O5 runs (their config.json), for round 0")
    y = sub.add_parser("synth")
    y.add_argument("--hc", required=True)
    y.add_argument("--lm", required=True)
    y.add_argument("--out", required=True)
    y.add_argument("--lines", type=int, default=60)
    y.add_argument("--noise", type=float, default=0.35)
    a = ap.parse_args(argv)
    if a.cmd == "prep":
        prep(a.boxes, a.crops, a.between, a.out, a.exclude_segment)
    elif a.cmd == "loop":
        loop(a.run, a.hc, a.o5, a.lm, a.arms.split(","), a.rounds, a.parallel, a.max_steps, a.device, a.ref_read,
             a.workers, a.dev_truth, a.ceiling)
    elif a.cmd == "score":
        score(a.run, a.boxes, a.out, a.rounds, a.text, a.lm, not a.no_text_ok, not a.no_ceiling)
    elif a.cmd == "table":
        table(a.run, a.boxes, a.out)
    elif a.cmd == "priors":
        priors(a.run, a.boxes, a.out, a.o5)
    else:
        synth(a.hc, a.lm, a.out, n_lines=a.lines, noise=a.noise)


if __name__ == "__main__":
    main()
