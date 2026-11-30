"""Socratos Greek as a letter language model for the Scroll Text Reader and the self-label loop (31 Oct 2026).

    python -m kit.socratoslm works GREEK_DIR [--json]                  every work: author, title, letters, role
    python -m kit.socratoslm audit GREEK_DIR [--json] [--out JSON]     contamination audit against the committed plan
    python -m kit.socratoslm build GREEK_DIR OUT.npz [--order N]       fit the model on the training works only
    python -m kit.socratoslm score GREEK_DIR --lm NAME=SPEC ... [--set tune|dev] [--out JSON]

GREEK_DIR is the `greek/` folder of the Socratos data release (`greek.zip`, v2026.10.28, Zenodo record 23771348 and
https://github.com/tferris13/socratos-data; CC BY-SA 4.0, built from the Perseus Digital Library). Only
`works.tsv` and `passages.tsv` are read, as data (csv, no code from the folder). Each passage is cleaned as
kit.greeklm cleans text (capitals, accents and breathings dropped, every sigma lunate, letters only), and the
passages of a work are joined in file order into one string of scriptio continua.

The committed plan, kit/data/socratos-exclude.json, says which works are excluded (never trained, never scored:
Herculaneum authors, works that carry Herculaneum text, and every text our evaluations used), which are reserved
for tuning and for the dev score, and which local reference texts the audit checks for shared 24-letter runs. The
model is kit.knlm's interpolated modified Kneser-Ney model over the 24 capitals with no word spaces; kit.greeklm
loads it by the backend name `socratos-kn` beside the older `perseus2-kn5`.

A letter model never sees an image: any string it prefers is a guess at Greek, never a reading. Model files are
derived from CC BY-SA 4.0 texts: keep them out of git and out of any release unless shared alike with attribution.
"""

import argparse
import csv
import hashlib
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

from . import greeklm

ROOT = Path(__file__).resolve().parent.parent
PLAN = Path(__file__).resolve().parent / "data" / "socratos-exclude.json"
ROLES = ("exclude", "tune", "dev")
BLOCK = 2000


class SocratosError(ValueError):
    pass


# ---------------------------------------------------------------- the corpus

def _rows(path):
    csv.field_size_limit(1 << 30)
    with open(path, encoding="utf-8", newline="") as f:
        r = csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        head = next(r, None)
        if not head:
            raise SocratosError(f"{path}: empty")
        for row in r:
            if row:
                yield dict(zip(head, row))


def read_works(greek_dir):
    """{work: {"author", "title", "kind"}} from works.tsv."""
    p = Path(greek_dir) / "works.tsv"
    if not p.is_file():
        raise SocratosError(f"{p}: missing (give the greek/ folder of the Socratos release)")
    return {r["work"]: {"author": r.get("author", ""), "title": r.get("title", ""), "kind": r.get("kind", "")}
            for r in _rows(p)}


def read_letters(greek_dir, works=None):
    """{work: letters}: each passage cleaned to the 24 capitals, joined in file order. WORKS limits the works read."""
    p = Path(greek_dir) / "passages.tsv"
    if not p.is_file():
        raise SocratosError(f"{p}: missing (give the greek/ folder of the Socratos release)")
    want = set(works) if works is not None else None
    parts = {}
    for r in _rows(p):
        w = r["work"]
        if want is None or w in want:
            parts.setdefault(w, []).append(greeklm.clean_text(r.get("text", "")))
    return {w: "".join(v) for w, v in parts.items()}


# ---------------------------------------------------------------- the plan

def load_plan(path=PLAN):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if d.get("schema") != "socratos-exclude/1":
        raise SocratosError(f"{path}: schema is not socratos-exclude/1")
    return d


def roles(plan):
    """{work: role} for every listed work; a work listed under two roles is an error."""
    out = {}
    for role in ROLES:
        for w in plan.get(role) or {}:
            if w in out:
                raise SocratosError(f"{w} is listed as {out[w]} and {role}")
            out[w] = role
    return out


def train_works(works, plan):
    """The works the model is fitted on: every work the plan does not list."""
    r = roles(plan)
    return sorted(w for w in works if w not in r)


def reserve(works, excluded, salt, share):
    """A reproducible reserve: works whose sha256(salt + id) falls under SHARE, minus EXCLUDED; returns the sorted ids.
    Used once to write the plan's tune and dev lists, which are committed and then read, never recomputed."""
    out = []
    for w in sorted(works):
        if w in excluded:
            continue
        h = int(hashlib.sha256(f"{salt}{w}".encode()).hexdigest()[:8], 16) / 16 ** 8
        if h < share:
            out.append(w)
    return out


def rule_hits(works, plan):
    """Works the plan's author and title rules flag: {work: [reasons]} (author names and title words, case-folded)."""
    rules = plan.get("rules") or {}
    authors = [a.casefold() for a in rules.get("herculaneum_authors") or []]
    titles = [t.casefold() for t in rules.get("title_words") or []]
    out = {}
    for w, m in works.items():
        a, t = m["author"].casefold(), m["title"].casefold()
        why = [f"author matches {x!r}" for x in authors if x in a] + [f"title matches {x!r}" for x in titles if x in t]
        if why:
            out[w] = why
    return out


# ---------------------------------------------------------------- reference texts and overlap

def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield from _strings(k)
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


def reference_files(plan, root=ROOT):
    """The local reference files the plan names (globs under ROOT), skipping any path with a refused word."""
    refs = plan.get("references") or {}
    refuse = [s.casefold() for s in refs.get("refuse_paths_with") or []]
    cap = int(refs.get("max_bytes") or 20_000_000)
    out = []
    for g in refs.get("globs") or []:
        for p in sorted(Path(root).glob(g)):
            rel = p.relative_to(root).as_posix()
            if p.is_file() and p.stat().st_size <= cap and not any(s in rel.casefold() for s in refuse):
                out.append(p)
    return sorted(set(out))


def reference_letters(path):
    """Every string of 24 or more letters in a JSON or text file, cleaned like the corpus."""
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    try:
        items = list(_strings(json.loads(raw)))
    except ValueError:
        items = raw.splitlines()
    return [c for c in (greeklm.clean_text(s) for s in items) if len(c) >= 24]


_HB = np.uint64(0x9E3779B97F4A7C15)          # odd 64-bit multiplier of the run hash


def run_hashes(letters, k):
    """64-bit hashes of every K-letter run of a letter string (numpy, wrapping arithmetic); empty when shorter."""
    n = len(letters) - k + 1
    if n <= 0:
        return np.zeros(0, np.uint64)
    a = np.fromiter((greeklm._IDX[c] + 1 for c in letters), np.uint64, len(letters))
    h = np.zeros(n, np.uint64)
    with np.errstate(over="ignore"):
        for j in range(k):
            h = h * _HB + a[j:j + n]
    return h


def hash_set(texts, k):
    """The sorted, unique run hashes of several texts."""
    parts = [run_hashes(t, k) for t in texts]
    return np.unique(np.concatenate(parts)) if parts else np.zeros(0, np.uint64)


def _member(h, hs):
    if not len(hs) or not len(h):
        return np.zeros(len(h), bool)
    i = np.minimum(np.searchsorted(hs, h), len(hs) - 1)
    return hs[i] == h


def _mask(n, hit, k, pad):
    m = np.zeros(n, bool)
    if len(hit):
        d = np.zeros(n + 1, np.int64)
        np.add.at(d, np.maximum(hit - pad, 0), 1)
        np.add.at(d, np.minimum(hit + k + pad, n), -1)
        m = np.cumsum(d[:-1]) > 0
    return m


def covered(letters, hs, k, pad=0, runs=None):
    """A bool mask of the letters inside a K-letter run whose hash is in HS, widened by PAD letters each side.
    RUNS, the text's run_hashes, saves recomputing them."""
    runs = run_hashes(letters, k) if runs is None else runs
    return _mask(len(letters), np.flatnonzero(_member(runs, hs)), k, pad)


def overlap(letters, hs, k, runs=None):
    """How many of a text's K-letter runs, and how many of its letters, fall in the hashed set HS."""
    runs = run_hashes(letters, k) if runs is None else runs
    hit = np.flatnonzero(_member(runs, hs))
    return len(hit), int(_mask(len(letters), hit, k, 0).sum()) if len(hit) else 0


def pieces(letters, mask, min_len):
    """The runs of letters outside MASK, each at least MIN_LEN long (the training text left after excision)."""
    out = []
    edges = np.flatnonzero(np.diff(np.concatenate([[1], mask.astype(np.int8), [1]])))
    for a, b in zip(edges[::2], edges[1::2]):          # starts and ends of the unmasked runs
        if b - a >= min_len:
            out.append(letters[a:b])
    return out


def _ref(plan, key, default):
    return (plan.get("references") or {}).get(key) or default


def reference_hashes(plan, root=ROOT, k=24):
    """{relative path: run hashes} of every local reference file the plan names that holds Greek letters."""
    out = {}
    for p in reference_files(plan, root):
        hs = hash_set(reference_letters(p), k)
        if len(hs):
            out[p.relative_to(root).as_posix()] = hs
    return out


def audit(greek_dir, plan=None, root=ROOT):
    """The contamination audit: every work's role, the author and title rule hits, and each work's shared K-letter
    runs with each local reference file. A training or tune work's shared runs are cut out of the training text at
    build time; `problems` lists a rule hit that is not excluded, a training or tune work whose shared letters
    exceed `work_limit_letters` (it must be excluded, not cut), and a listed work this release does not have."""
    plan = plan or load_plan()
    k, min_hits = int(_ref(plan, "shingle", 24)), int(_ref(plan, "min_hits", 3))
    limit = int(_ref(plan, "work_limit_letters", 1000))
    works = read_works(greek_dir)
    letters = read_letters(greek_dir)
    r = roles(plan)
    per_file = reference_hashes(plan, root, k)
    every = np.unique(np.concatenate(list(per_file.values()))) if per_file else np.zeros(0, np.uint64)
    rows, problems = [], []
    hits = rule_hits(works, plan)
    for w in sorted(works):
        m, t = works[w], letters.get(w, "")
        row = {"work": w, "author": m["author"], "title": m["title"], "kind": m["kind"],
               "letters": len(t), "role": r.get(w, "train"), "rule": hits.get(w, []), "overlap": {}}
        runs = run_hashes(t, k)
        for f, hs in per_file.items():
            h, cov = overlap(t, hs, k, runs)
            if h >= min_hits:
                row["overlap"][f] = {"runs": h, "letters": cov}
        row["overlap_letters"] = int(covered(t, every, k, runs=runs).sum()) if row["overlap"] else 0
        if row["role"] != "exclude" and row["rule"]:
            problems.append(f"{w} ({m['author']}, {m['title']}): {'; '.join(row['rule'])}, but not excluded")
        if row["role"] in ("train", "tune") and row["overlap_letters"] > limit:
            problems.append(f"{w} ({m['author']}, {m['title']}): {row['overlap_letters']} letters in {k}-letter runs "
                            f"shared with {', '.join(sorted(row['overlap']))}, over {limit}: exclude it")
        rows.append(row)
    for w in r:
        if w not in works:
            problems.append(f"{w}: listed as {r[w]} but not in this release")
    n = {role: sum(1 for x in rows if x["role"] == role) for role in ("train",) + ROLES}
    lt = {role: sum(x["letters"] for x in rows if x["role"] == role) for role in ("train",) + ROLES}
    cut = {role: sum(x["overlap_letters"] for x in rows if x["role"] == role) for role in ("train", "tune")}
    return {"works": len(rows), "by_role": n, "letters_by_role": lt, "shared_letters_to_cut": cut, "shingle": k,
            "min_hits": min_hits, "work_limit_letters": limit, "reference_files": sorted(per_file), "rows": rows,
            "problems": problems}


# ---------------------------------------------------------------- the model

def training_text(greek_dir, plan=None, root=ROOT):
    """(pieces, stats): the training works' letters with every span that shares a K-letter run with an excluded,
    tune or dev work or with a local reference file cut out (widened by `excise_pad` letters each side), so no
    n-gram crosses a cut."""
    plan = plan or load_plan()
    k, pad = int(_ref(plan, "shingle", 24)), int(_ref(plan, "excise_pad", 24))
    works = read_works(greek_dir)
    tw = train_works(works, plan)
    letters = read_letters(greek_dir)
    held = [t for w, t in letters.items() if w in roles(plan)]
    hs = np.unique(np.concatenate([hash_set(held, k)] + list(reference_hashes(plan, root, k).values())))
    out, cut, total = [], 0, 0
    for w in tw:
        t = letters.get(w, "")
        if not t:
            continue
        m = covered(t, hs, k, pad)
        cut += int(m.sum())
        total += len(t)
        out += pieces(t, m, 2)
    return out, {"train_works": len(tw), "work_letters": total, "excised_letters": cut, "pieces": len(out),
                 "blocked_runs": int(len(hs)), "shingle": k, "excise_pad": pad}


def build(greek_dir, out, order=7, plan=None, root=ROOT, text=None):
    """Fit kit.knlm's modified KN model of ORDER on the training text (training_text), one letter sequence per
    piece with no word spaces, and save it to OUT. TEXT, a (pieces, stats) pair, skips rebuilding the text."""
    from . import knlm
    texts, stats = text or training_text(greek_dir, plan, root)
    seqs = (np.concatenate([np.full(max(order - 1, 1), knlm.B, np.int8),
                            np.fromiter((knlm.IDX[c] for c in t), np.int8, len(t)),
                            np.full(1, knlm.B, np.int8)]) for t in texts)
    t0 = time.time()
    m = knlm.KNModel(order).fit_sequences(seqs)
    m.save(out)
    return {**stats, "order": order, "train_letters": int(m.n_train), "fit_seconds": round(time.time() - t0, 1),
            "out": str(out), "sha256": greeklm._sha256(out)}


# ---------------------------------------------------------------- dev scores

def blocks(letters, max_letters, block=BLOCK):
    """Whole BLOCK-letter blocks of one text, evenly spaced, up to MAX_LETTERS in all."""
    n = len(letters) // block
    if n == 0:
        return [letters] if letters else []
    take = max(1, min(n, max_letters // block))
    idx = np.unique(np.linspace(0, n - 1, take).round().astype(int))
    return [letters[i * block:(i + 1) * block] for i in idx]


def next_dist(lm, histories):
    """(n, 24) natural-log next-letter distributions for any model (batched where the model can)."""
    if hasattr(lm, "next_logprobs") and isinstance(lm, greeklm.KNModelLM):
        return lm.next_logprobs(histories)
    return np.stack([lm.logp_next(h) for h in histories]) if histories else np.zeros((0, 24))


def text_scores(lm, texts, topk=(1, 3, 5), chunk=4096):
    """Per-letter cross-entropy (bits), perplexity and top-k next-letter accuracy over TEXTS (each from its start)."""
    nll, n, top = 0.0, 0, {k: 0 for k in topk}
    for t in texts:
        y = np.array([greeklm._IDX[c] for c in t])
        for a in range(0, len(t), chunk):
            hs = [t[max(0, i - 16):i] for i in range(a, min(len(t), a + chunk))]
            lp = next_dist(lm, hs)
            yy = y[a:a + len(hs)]
            nll -= float(lp[np.arange(len(hs)), yy].sum())
            rank = (lp > lp[np.arange(len(hs)), yy][:, None]).sum(1)
            for k in topk:
                top[k] += int((rank < k).sum())
            n += len(hs)
    bits = nll / max(1, n) / math.log(2)
    return {"letters": n, "bits_per_letter": round(bits, 4), "perplexity": round(2 ** bits, 3),
            **{f"top{k}": round(top[k] / max(1, n), 4) for k in topk}}


def gap_items(texts, rng, lengths=(1, 2, 3), per_len=100, ctx=24):
    """Gap items: (left, truth, right) with CTX letters of context each side, drawn from TEXTS by RNG."""
    items = []
    usable = [t for t in texts if len(t) >= 2 * ctx + max(lengths)]
    for L in lengths:
        for _ in range(per_len):
            t = usable[int(rng.integers(len(usable)))]
            a = int(rng.integers(ctx, len(t) - ctx - L + 1))
            items.append((t[a - ctx:a], t[a:a + L], t[a + L:a + L + ctx]))
    return items


def fill(lm, left, L, right, beam=128):
    """The fill of L letters that the model scores highest with its left and right context: a left-to-right beam of
    BEAM candidates, then each candidate scored on its own letters and the right context."""
    cands = [("", 0.0)]
    for _ in range(L):
        lp = next_dist(lm, [left + s for s, _ in cands])
        nxt = [(s + greeklm.ALPHABET[j], sc + float(lp[i, j])) for i, (s, sc) in enumerate(cands) for j in range(24)]
        nxt.sort(key=lambda x: -x[1])
        cands = nxt[:beam]
    hs, ys, owner = [], [], []
    for ci, (s, _) in enumerate(cands):
        full = left + s + right
        for i in range(len(left), len(full)):
            hs.append(full[:i])
            ys.append(full[i])
            owner.append(ci)
    if isinstance(lm, greeklm.KNModelLM):
        lp = lm.logp_of(hs, ys)
    else:
        lp = np.array([float(lm.logp_next(h)[greeklm._IDX[y]]) for h, y in zip(hs, ys)])
    tot = np.bincount(owner, weights=lp, minlength=len(cands))
    return cands[int(tot.argmax())][0]


def gap_scores(lm, items):
    by = {}
    for left, truth, right in items:
        guess = fill(lm, left, len(truth), right)
        d = by.setdefault(len(truth), [0, 0, 0])
        d[0] += sum(a == b for a, b in zip(guess, truth))
        d[1] += len(truth)
        d[2] += guess == truth
    out = {f"gap{L}": {"letter_acc": round(c / n, 4), "exact": round(e / (n // L), 4), "items": n // L}
           for L, (c, n, e) in sorted(by.items())}
    c = sum(v[0] for v in by.values())
    n = sum(v[1] for v in by.values())
    out["gap_letter_acc"] = round(c / max(1, n), 4)
    return out


def dev_sets(greek_dir, plan, which):
    """{set name: [blocks]}: the plan's reserved works of role WHICH, pooled, and each named dev text on its own."""
    r = roles(plan)
    sc = plan.get("scoring") or {}
    named = [w for w in sc.get("named_dev") or [] if r.get(w) == "dev"] if which == "dev" else []
    ids = sorted(w for w, x in r.items() if x == which)
    letters = read_letters(greek_dir, ids)
    cap = int(sc.get("max_letters_per_work") or 20_000)
    out = {f"{which}-works": [b for w in ids if w not in named for b in blocks(letters.get(w, ""), cap)]}
    for w in named:
        if w in letters:
            out[w] = blocks(letters[w], int(sc.get("max_letters_named") or 100_000))
    return out


def evaluate(greek_dir, lms, which="dev", plan=None, gaps=True, seed=20261031):
    plan = plan or load_plan()
    sets = dev_sets(greek_dir, plan, which)
    res = {"set": which, "seed": seed, "sets": {}}
    for name, texts in sets.items():
        row = {"letters": sum(map(len, texts)), "models": {}}
        items = gap_items(texts, np.random.default_rng(seed)) if gaps else []
        for mname, lm in lms.items():
            t0 = time.time()
            row["models"][mname] = text_scores(lm, texts)
            if items:
                row["models"][mname].update(gap_scores(lm, items))
            row["models"][mname]["seconds"] = round(time.time() - t0, 1)
        res["sets"][name] = row
    return res


# ---------------------------------------------------------------- command line

def _print(obj, as_json):
    print(json.dumps(obj, ensure_ascii=False, indent=1) if as_json else obj)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.socratoslm", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("works", help="every work in the release with its role in the plan")
    a.add_argument("greek_dir")
    a.add_argument("--json", action="store_true")
    a = sub.add_parser("audit", help="contamination audit: rules and shared letter runs with local reference texts")
    a.add_argument("greek_dir")
    a.add_argument("--json", action="store_true")
    a.add_argument("--out", help="also write the full audit as JSON")
    a = sub.add_parser("build", help="fit the model on the training works")
    a.add_argument("greek_dir")
    a.add_argument("out", help="model .npz (keep it out of git)")
    a.add_argument("--order", type=int, default=7)
    a = sub.add_parser("score", help="dev scores of letter models (cross-entropy, top-k, gap fills)")
    a.add_argument("greek_dir")
    a.add_argument("--lm", action="append", required=True, metavar="NAME=SPEC",
                   help="a model to score: NAME=backend name or model file (repeatable)")
    a.add_argument("--set", choices=("tune", "dev"), default="dev")
    a.add_argument("--no-gaps", action="store_true")
    a.add_argument("--out")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "works":
            plan, works = load_plan(), read_works(args.greek_dir)
            r = roles(plan)
            rows = [{"work": w, **m, "role": r.get(w, "train")} for w, m in sorted(works.items())]
            if args.json:
                _print(rows, True)
            else:
                for x in rows:
                    print(f"{x['work']}\t{x['role']}\t{x['author']}\t{x['title']}")
        elif args.cmd == "audit":
            rep = audit(args.greek_dir)
            if args.out:
                Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            short = {k: v for k, v in rep.items() if k != "rows"}
            short["flagged"] = [{k: x[k] for k in ("work", "author", "title", "role", "rule", "overlap")}
                                for x in rep["rows"] if x["rule"] or x["overlap"]]
            _print(short, True)
            return 1 if rep["problems"] else 0
        elif args.cmd == "build":
            _print(build(args.greek_dir, args.out, args.order), True)
        else:
            lms = {}
            for spec in args.lm:
                name, sep, s = spec.partition("=")
                if not sep:
                    name, s = spec, spec
                lms[name] = greeklm.load(s)
            res = evaluate(args.greek_dir, lms, args.set, gaps=not args.no_gaps)
            res["models"] = {n: greeklm.describe(lm) for n, lm in lms.items()}
            if args.out:
                Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            _print(res, True)
    except (SocratosError, OSError, KeyError, ValueError) as exc:
        print(f"kit.socratoslm: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
