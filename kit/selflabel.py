"""Self-label loop for the letter classifier: a letter language model corrects the classifier's reads of a scroll's
own letter boxes, the corrected letters retrain the classifier, and the loop repeats (24 Nov 2026).

The loop never reads a box's true letter. Its inputs are the boxes' geometry (which line, which place in the line)
and the classifier's log-probabilities; truth enters only `score`. Pieces:

- `lines(boxes)`: the boxes grouped by line in reading order, keeping only ids, segments and places in the line.
- `folds(lines)`: two folds by segment (segments sorted, alternately A and B): a fold's boxes are read by models
  trained only on the other fold's pseudo-labels (cross-fitting), so no model reads a box it was trained on.
- `decode_line` / `decode`: beam search over each line's letters. A box's emission is the reader's log-probability
  minus the reader's training prior (a log-likelihood up to a constant); places with no box (letters the placement
  left out) carry no emission; the language model scores every place. The best beam's letters are the decoded read
  and the beam's normalized weights give each box a marginal probability for its decoded letter.
- `empirical_prior(logp, ids)`: the readers' mean prediction on the boxes, the alternative to training counts.
- `pick(dec, ids, keep)`: the share `keep` of boxes with the highest marginal become pseudo-labels.
- `UnigramLM`: the sham control, the same model's letter shares with no context.
- `score_rounds`: accuracy per round and line-clustered bootstrap intervals of paired differences.

Model output throughout: a decoded letter is a guess at Greek, never a reading.
"""

import hashlib
import json
import math

import numpy as np

ALPHABET = "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ"   # the classifier's order; the language models use lunate sigma at index 17
LM_ALPHABET = "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡϹΤΥΦΧΨΩ"


def canon(ch):
    return "Σ" if ch and ch in "ϹΣ" else ch      # "" (no answer) is not a sigma


def lines(boxes):
    """[{unit, segment, ids, index}] in a stable order; reads only geometry fields of map_place boxes."""
    by = {}
    for b in boxes["boxes"]:
        u = f"{b['segment']}:c{b['column']}:l{b['line']}"
        by.setdefault(u, {"unit": u, "segment": b["segment"], "items": []})["items"].append((int(b["index"]), b["id"]))
    out = []
    for u in sorted(by):
        it = sorted(by[u]["items"])
        out.append({"unit": u, "segment": by[u]["segment"], "ids": [i for _, i in it], "index": [j for j, _ in it]})
    return out


def folds(lines_):
    segs = sorted({L["segment"] for L in lines_})
    return {s: "AB"[k % 2] for k, s in enumerate(segs)}


class OpenLM:
    """A kit.knlm KNModel (such as socratos-kn) read with an open start: a history shorter than order - 1 is scored by
    the lower orders only, never as the opening of a document (the model's own next_logprobs pads short histories
    with its boundary symbol). Distributions over the 24 letters, renormalized without the boundary."""

    def __init__(self, model, max_order=None):
        self.model = model
        self.order = model.order if max_order is None else min(max_order, model.order)

    @classmethod
    def from_lm(cls, lm, max_order=None):
        return cls(lm.model, max_order)

    def next_logprobs(self, histories):
        from . import knlm
        n, V, N = len(histories), knlm.V, self.order
        if n == 0:
            return np.zeros((0, 24))
        L = max(N - 1, 1)
        ctx = np.full((n, L), knlm.B, np.int64)
        hl = np.zeros(n, np.int64)
        for i, h in enumerate(histories):
            tail = [c for c in h if c in knlm.IDX][-(N - 1):] if N > 1 else []
            hl[i] = len(tail)
            for j, ch in enumerate(reversed(tail)):
                ctx[i, j] = knlm.IDX[ch]
        keys = {1: np.zeros(n, np.int64)}
        key = np.zeros(n, np.int64)
        for k in range(2, self.model.order + 1):
            if k <= N:
                key = key + ctx[:, k - 2] * (V ** (k - 2))
                keys[k] = np.where(hl >= k - 1, key, -1)       # -1 is never a key: that order is skipped
            else:
                keys[k] = np.full(n, -1, np.int64)
        rep = {k: np.repeat(v, V) for k, v in keys.items()}
        w = np.tile(np.arange(V, dtype=np.int64), n)
        lp = np.log(self.model.prob_next(rep, w)).reshape(n, V)[:, :24]
        return lp - np.logaddexp.reduce(lp, axis=1, keepdims=True)


class UnigramLM:
    """The sham language model: one fixed distribution over the 24 letters, whatever came before."""

    order = 1

    def __init__(self, logp):
        lp = np.asarray(logp, float)
        self.lp = lp - np.logaddexp.reduce(lp)

    @classmethod
    def from_lm(cls, lm):
        """The model's order-1 (letter share) distribution: OpenLM with no history, not a document's first letter."""
        if hasattr(lm, "model"):
            return cls(OpenLM(lm.model, 1).next_logprobs([""])[0])
        return cls(lm.next_logprobs([""])[0])

    def next_logprobs(self, histories):
        return np.tile(self.lp, (len(histories), 1))


def decode_line(emit, index, lm, beam=128):
    """emit: (n, 24) log-likelihoods of the n boxes of a line, at places `index` (increasing integers). Returns
    (letters, posterior) for the boxes: the best beam's letters and each one's posterior at its place with the rest
    of the line held at the best path (box_posterior)."""
    emit = np.asarray(emit, float)
    n = len(index)
    if n == 0:
        return [], []
    at = {j: k for k, j in enumerate(index)}
    hist = [""]
    score = np.zeros(1)
    for t in range(index[0], index[-1] + 1):
        lp = np.asarray(lm.next_logprobs(hist), float)            # (B, 24)
        if t in at:
            lp = lp + emit[at[t]][None, :]
        cand = (score[:, None] + lp).ravel()
        top = np.argsort(-cand, kind="stable")[:beam]
        hist = [hist[i // 24] + LM_ALPHABET[i % 24] for i in top]
        score = cand[top]
    best = hist[0]
    off = [j - index[0] for j in index]
    letters = [canon(best[o]) for o in off]
    marg = [box_posterior(best, o, emit[k], lm)[LM_ALPHABET.index(best[o])] for k, o in enumerate(off)]
    return letters, [float(m) for m in marg]


def box_posterior(best, o, emit_o, lm):
    """Posterior over the 24 letters at place o of the best line `best`, every other place held at the best path:
    the box's emission plus the language model's score of places o .. o + order - 1, for each letter at o."""
    order = max(1, int(getattr(lm, "order", 1)))
    end = min(len(best), o + order)
    alts = [best[:o] + c + best[o + 1:] for c in LM_ALPHABET]
    hists, nexts = [], []
    for a in alts:
        for t in range(o, end):
            hists.append(a[:t])
            nexts.append(LM_ALPHABET.index(a[t]))
    lp = np.asarray(lm.next_logprobs(hists), float)[np.arange(len(hists)), nexts]
    tot = lp.reshape(24, end - o).sum(1) + np.asarray(emit_o, float)
    return np.exp(tot - np.logaddexp.reduce(tot))


def decode(logp, prior, lines_, lm, beam=128):
    """logp: {box id: 24 log-probabilities}; prior: 24 log shares. Returns {id: {letter, p}} for boxes with a read."""
    prior = np.asarray(prior, float)
    out = {}
    for L in lines_:
        keep = [(j, i) for j, i in zip(L["index"], L["ids"]) if i in logp]
        if not keep:
            continue
        emit = np.array([np.asarray(logp[i], float) - prior for _, i in keep])
        letters, marg = decode_line(emit, [j for j, _ in keep], lm, beam)
        for (_, i), c, p in zip(keep, letters, marg):
            out[i] = {"letter": c, "p": round(p, 6)}
    return out


def empirical_prior(logp, ids):
    """Log of the readers' mean predicted distribution over the boxes `ids` they read: the prior they express on
    this scroll, estimated from reads alone (no labels and no training counts)."""
    v = np.array([np.asarray(logp[i], float) for i in ids if i in logp])
    if not len(v):
        return np.full(24, -math.log(24))
    return np.logaddexp.reduce(v, axis=0) - math.log(len(v))


def pick(dec, ids, keep):
    """The ceil(keep * n) boxes of ids with the highest marginal (ties by id) as {id: letter}."""
    ids = [i for i in ids if i in dec]
    k = int(math.ceil(keep * len(ids) - 1e-9))
    order = sorted(ids, key=lambda i: (-dec[i]["p"], i))[:k]
    return {i: dec[i]["letter"] for i in sorted(order)}


def lm_text(letters):
    """An edition line's letters as the language models spell them: '?' and anything outside the 24 dropped,
    sigma lunate."""
    out = []
    for ch in letters:
        c = "Ϲ" if ch in "ΣϹς" else ch
        if c in LM_ALPHABET:
            out.append(c)
    return "".join(out)


def c3_bits(runs, lm, need=7):
    """Bits per letter of edition text under lm, counting only letters whose `need` letters before them are all
    known: each run is a string where '?' breaks the context. Returns (bits, letters counted)."""
    hists, nexts = [], []
    for r in runs:
        for seg in str(r).split("?"):
            seg = lm_text(seg)
            for i in range(need, len(seg)):
                hists.append(seg[:i])
                nexts.append(LM_ALPHABET.index(seg[i]))
    if not hists:
        return None, 0
    tot = 0.0
    for a in range(0, len(hists), 4096):
        h, x = hists[a:a + 4096], nexts[a:a + 4096]
        tot += float(np.asarray(lm.next_logprobs(h), float)[np.arange(len(h)), x].sum())
    return -tot / len(hists) / math.log(2), len(hists)


def raw_answers(logp):
    return {i: ALPHABET[int(np.argmax(v))] for i, v in logp.items()}


def _line_boot(per_line, n_boot, seed):
    """per_line: list of (n_correct_diff_sum, n_boxes); 95 % interval of the pooled mean by resampling lines."""
    if not per_line:
        return [None, None]
    rng = np.random.default_rng(seed)
    s = np.array([a for a, _ in per_line], float)
    c = np.array([b for _, b in per_line], float)
    k = rng.integers(0, len(per_line), (n_boot, len(per_line)))
    m = s[k].sum(1) / np.maximum(1, c[k].sum(1))
    return [round(float(np.percentile(m, 2.5)), 4), round(float(np.percentile(m, 97.5)), 4)]


def accuracy(answers, truth, ids):
    ids = [i for i in ids if i in truth]
    return round(float(np.mean([canon(answers.get(i, "")) == canon(truth[i]) for i in ids])), 4) if ids else None


def paired(a, b, truth, lines_, n_boot=10000, seed=0):
    """Accuracy of answers a minus answers b on the same boxes, with a line-clustered bootstrap 95 % interval."""
    per = []
    for L in lines_:
        ids = [i for i in L["ids"] if i in truth]
        if ids:
            d = sum((canon(a.get(i, "")) == canon(truth[i])) - (canon(b.get(i, "")) == canon(truth[i])) for i in ids)
            per.append((d, len(ids)))
    tot = sum(c for _, c in per)
    return {"diff": round(sum(d for d, _ in per) / max(1, tot), 4), "ci95": _line_boot(per, n_boot, seed),
            "boxes": tot, "lines": len(per)}


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
