"""Made-up rolled scrolls whose sheet numbers are known, to test ways of numbering overlapping surface patches.

  python -m kit.joinbench make --seed S [--wrong 0.05] [--crossing 0.02] --out FOLDER
  python -m kit.joinbench tree FOLDER --out NUMBERS.json
  python -m kit.joinbench score FOLDER NUMBERS.json [--json]

`make` winds one sheet many times round a core, cuts it into overlapping patches, joins the patches that overlap, and adds
faults: lost patches, wrong joins to the next sheet, and patches that cross onto the next sheet. FOLDER then holds
patches.npz and joins.json, which a way of numbering may read, and key.json, which it may not. `score` compares a sheet
number for each patch with the key. `tree` is a textbook baseline. Needs numpy and scipy. Made-up geometry only: a score
says how a way stands these faults, nothing about a scroll. Formats, rules and limits: docs/tools/joinbench.md.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import zipfile
from pathlib import Path

import numpy as np

WIDE, COVER = 250.0, 4                  # side of a patch in voxels; patches over each place before the losses
LEAST = 0.1                             # overlap of two joined patches, as a share of one patch
PRESSED = 0.7                           # spacing under this share of the usual one counts as pressed
LOST, LOST_PRESSED = 0.10, 0.40         # share of patches lost, and lost where sheets are pressed
OVER = 32.0                             # voxels over which a crossing patch goes from one sheet to the next
MESH = 25.0                             # voxels between the points of a patch; each point stands for MESH * MESH of surface
NOISE = 0.5                             # voxels, standard deviation of each coordinate of a point
HALF = WIDE / 2
MOST = 10 ** 9                          # a sheet number beyond this is a mistake


class Roll:
    """One made-up roll: radius(k, a, z) of turn K at share A of the way round and height Z, and tight(a, z), the spacing there over the usual."""

    def __init__(self, seed, turns=30, core=130.0, pitch=13.0, height=640):
        from scipy import ndimage as ndi
        rng = np.random.default_rng([seed, 1])
        self.turns, self.core, self.height = turns, core, height
        self.nt, self.nz = nt, nz = 360, 40                         # angle and height cells of the smooth fields

        def field(size, amount):
            f = ndi.gaussian_filter(rng.normal(size=(nt, nz)), size, mode=("wrap", "nearest"))
            return amount * f / f.std()
        self.wave, press = field((25, 12), 10.0), field((14, 10), 1.0)
        self._tight = np.clip(1 - 0.28 * np.clip(press, 0, 2), 0.45, 1)     # pressed sectors: spacing down to 0.45 of the pitch
        self.gaps = np.maximum(pitch * np.exp(rng.normal(0, 0.10, turns + 1)), 6.0)     # uneven from turn to turn
        self.grow = np.concatenate([[0], np.cumsum(self.gaps)])
        self.t = np.arange(turns * 720 + 1) / 720
        z = np.linspace(5, height - 5, 33)
        q = self.xyz(np.repeat(self.t[:, None], len(z), 1), np.broadcast_to(z, (len(self.t), len(z))))
        steps = np.linalg.norm(np.diff(q, axis=0), axis=2).mean(1)
        self.s = np.concatenate([[0], np.cumsum(steps)])            # length along the sheet, the mean over the heights
        self.around = np.diff(self.s[::720])                        # length of each turn

    def _at(self, f, a, z):
        from scipy import ndimage as ndi
        return ndi.map_coordinates(f, [np.asarray(a) * self.nt, np.asarray(z) / self.height * (self.nz - 1)], order=1, mode="grid-wrap")

    def tight(self, a, z):
        return self._at(self._tight, a, z)

    def radius(self, k, a, z):
        return self.core + (self.grow[k] + a * self.gaps[k]) * self.tight(a, z) + self._at(self.wave, a, z)

    def xyz(self, t, z):
        t = np.clip(t, 0, self.turns - 1e-9)
        k = t.astype(int)
        r, a = self.radius(k, t - k, z), 2 * np.pi * t
        return np.stack([r * np.cos(a), r * np.sin(a), z], -1)


def _cut_patches(roll, rng):
    """The found patches, in no order: turn t of the middle, height z, angle a as a share of a turn, number n (whole turns), voxels a turn
    there (circ), and whether the sheets are pressed there."""
    step = WIDE / math.sqrt(COVER)
    s, z = np.meshgrid(np.arange(step / 2, roll.s[-1], step), np.arange(step / 2, roll.height, step), indexing="ij")
    s = np.clip(s.ravel() + rng.uniform(-step / 4, step / 4, s.size), 0, roll.s[-1] - 1)
    z = np.clip(z.ravel() + rng.uniform(-step / 4, step / 4, z.size), 0, roll.height - 1)
    t = np.interp(s, roll.s, roll.t)
    n = np.minimum(t.astype(int), roll.turns - 1)
    a = t - n
    press = roll.tight(a, z) < PRESSED
    keep = np.flatnonzero(rng.random(len(s)) >= np.where(press, LOST_PRESSED, LOST))
    keep = rng.permutation(keep)                                    # the id of a patch says nothing about its place
    circ = np.interp(t, np.arange(roll.turns) + 0.5, roll.around)
    return {k: v[keep] for k, v in dict(t=t, z=z, a=a, n=n, circ=circ, pressed=press).items()}


def _step_between(p, i, j):
    """Number of patch j less number of patch i if both lie on one sheet, seen from their angles alone: 0, or 1 across the cut of the angle."""
    d = p["a"][j] - p["a"][i]
    near = (d + 0.5) % 1 - 0.5
    return np.rint(near - d).astype(int)


class _Crossing:
    """Which patches cross onto the next sheet: LEVEL (0, or 1 or -1 sheet), LINE (turn at which they cross), SIDE (over after or before it)."""

    def __init__(self, roll, p, share, rng):
        n = len(p["t"])
        self.p = p
        self.level, self.side, self.line = np.zeros(n, int), np.ones(n, int), np.zeros(n)
        want, order = int(round(share * n)), np.concatenate([rng.permutation(np.flatnonzero(p["pressed"])), rng.permutation(n)])
        for c in order:                                             # groups of up to six over one line of contact, pressed places first
            left = want - np.count_nonzero(self.level)
            if left <= 0:
                break
            sign, side = int(rng.choice([-1, 1])), int(rng.choice([-1, 1]))
            cut = p["t"][c] + rng.uniform(-60, 60) / p["circ"][c]
            if not 1 <= cut + sign < roll.turns - 1:
                continue
            m = (np.abs(p["t"] - cut) * p["circ"] < HALF - 25) & (np.abs(p["z"] - p["z"][c]) < 200) & (self.level == 0)
            for i in rng.permutation(np.flatnonzero(m))[:min(6, left)]:
                self.level[i], self.side[i], self.line[i] = sign, side, cut
        if np.count_nonzero(self.level) < want:
            raise ValueError(f"no room for {want} crossing patches among {n}")
        over = (self.level != 0) & ((p["t"] - self.line) * self.side > 0)     # its middle lies on the other sheet
        self.num = p["n"] + np.where(over, self.level, 0)

    def spans(self):
        """Every patch as one or two parts that each lie on one sheet: patch, first and last turn."""
        p, h, out = self.p, HALF / self.p["circ"], []
        a, b = p["t"] - h, p["t"] + h
        for i in range(len(a)):
            c, v = self.line[i], self.level[i]
            if not v:
                out.append((i, a[i], b[i]))
            else:
                out += [(i, a[i], c), (i, c + v, b[i] + v)] if self.side[i] > 0 else [(i, c, b[i]), (i, a[i] + v, c + v)]
        return out

    def joins(self):
        """(i, j, step) and overlap: patches are joined where they lie on each other on one sheet, each pair once."""
        q = np.array(self.spans())
        k, a, b = q[:, 0].astype(int), q[:, 1], q[:, 2]
        z, circ, best = self.p["z"][k], self.p["circ"][k], {}
        o = np.argsort(a, kind="stable")
        for x in range(len(o)):
            i = o[x]
            for j in o[x + 1:]:
                if a[j] >= b[i]:
                    break
                over = (min(b[i], b[j]) - a[j]) * circ[i] * (WIDE - abs(z[i] - z[j]))
                if k[i] == k[j] or abs(z[i] - z[j]) >= WIDE or over < LEAST * WIDE ** 2:
                    continue
                key = (int(min(k[i], k[j])), int(max(k[i], k[j])))
                best[key] = max(over, best.get(key, 0))
        ij = np.array(list(best))
        return np.column_stack([ij, _step_between(self.p, *ij.T)]), np.array(list(best.values()))

    def wrong_joins(self, count, taken, usual, rng):
        """COUNT joins that tie a patch to one on the next sheet at the same place, half of them in bursts along contact in pressed
        sectors (fewer where these give no room).
        USUAL holds the right joins. Of the patches there, the one is taken that lies to the first as those of a right join drawn at random do, within
        15 voxels (up to 40 draws), so that neither the weight nor the place tells a wrong join. Crossing patches get none."""
        p, out, seen = self.p, {}, set(taken)
        plain = np.flatnonzero(self.level == 0)
        t, z, circ = p["t"][plain], p["z"][plain], p["circ"][plain]

        i, j = usual[:, 0], usual[:, 1]
        usual = np.abs(np.stack([((p["a"][j] - p["a"][i] + 0.5) % 1 - 0.5) * p["circ"][i], p["z"][j] - p["z"][i]], 1))

        def tie(x, sign):
            away = np.abs(np.stack([(t - t[x] - sign) * circ[x], z - z[x]], 1))
            over = np.prod(np.clip(WIDE - away, 0, None), axis=1)
            fit = np.flatnonzero(over >= LEAST * WIDE ** 2)
            like = np.linalg.norm(away[fit][:, None] - usual[rng.integers(len(usual), size=40)], axis=2)      # patches by draws
            hit = np.flatnonzero((like < 15).any(0))
            if len(hit):
                y = int(fit[np.argmin(like[:, hit[0]])])
                i, j = int(plain[x]), int(plain[y])
                key = (min(i, j), max(i, j))
                if key not in seen:
                    seen.add(key)
                    out[key] = over[y]
        pressed, tries = np.flatnonzero(p["pressed"][plain]), 0
        while len(out) < count // 2 and len(pressed) and tries < 5 * count:     # bursts
            tries += 1
            c, sign = int(rng.choice(pressed)), int(rng.choice([-1, 1]))
            for m in range(int(rng.integers(3, 11))):
                if len(out) >= count // 2:
                    break
                to = t[c] + m * WIDE / math.sqrt(COVER) / circ[c]
                tie(int(np.argmin(((t - to) * circ[c]) ** 2 + (z - z[c]) ** 2)), sign)
        tries = 0
        while len(out) < count and tries < 50 * count:              # single ones
            tries += 1
            tie(int(rng.integers(len(plain))), int(rng.choice([-1, 1])))
        if len(out) < count:
            raise ValueError(f"no room for {count} wrong joins among {len(plain)} patches")
        if not out:
            return np.zeros((0, 3), int), np.zeros(0)
        ij = np.array(list(out))
        return np.column_stack([ij, _step_between(p, *ij.T)]), np.array(list(out.values()))

    def points(self, roll, rng):
        """3D points of all patches, with noise, and the patch each belongs to."""
        g = np.arange(MESH / 2 - HALF, HALF, MESH)
        dx, dz = (v.ravel() for v in np.meshgrid(g, g, indexing="ij"))
        p = self.p
        s, z = np.interp(p["t"], roll.t, roll.s)[:, None] + dx, p["z"][:, None] + dz
        ok = (s >= 0) & (s <= roll.s[-1]) & (z >= 0) & (z <= roll.height)
        who = np.nonzero(ok)[0]
        t, z = np.interp(s[ok], roll.s, roll.t), z[ok]
        f = np.clip((t - self.line[who]) * self.side[who] * p["circ"][who] / OVER + 0.5, 0, 1) * (self.level[who] != 0)
        q = roll.xyz(t, z) * (1 - f[:, None]) + roll.xyz(t + self.level[who], z) * f[:, None]
        return (q + rng.normal(0, NOISE, q.shape)).astype("<f4"), who.astype("<i4")


def build(seed, wrong=0.05, crossing=0.02, **kw):
    """(patches, joins, key): what `make` writes to patches.npz, joins.json and key.json. KW goes to Roll."""
    if not (isinstance(seed, int) and seed >= 0):
        raise ValueError(f"the seed is a whole number of 0 or more, not {seed!r}")
    for name, share in (("wrong", wrong), ("crossing", crossing)):
        if not 0 <= share <= 0.2:
            raise ValueError(f"the share {name} is from 0 to 0.2, not {share}")
    rng = [np.random.default_rng([seed, k]) for k in (11, 12, 13, 14, 15)]
    roll = Roll(seed, **kw)
    p = _cut_patches(roll, rng[0])
    c = _Crossing(roll, p, crossing, rng[1])
    J, over = c.joins()
    bad, bad_over = c.wrong_joins(int(round(wrong / (1 - wrong) * len(J))), map(tuple, J[:, :2].tolist()), J, rng[2])
    planted = np.arange(len(J) + len(bad)) >= len(J)
    J, over = np.concatenate([J, bad]), np.concatenate([over, bad_over])
    o = rng[3].permutation(len(J))                                  # the place of a join in the list says nothing about it
    J, over, planted = J[o], over[o], planted[o]
    off = c.num[J[:, 1]] - c.num[J[:, 0]] != J[:, 2]
    points, who = c.points(roll, rng[4])
    # float32: the last digits of a 64 bit angle would tell how large the turn was from which the whole part was taken away
    patches = {"points": points, "patch": who, "angle": p["a"].astype("<f4")}
    joins = {"name": "joinbench", "monodromy_removed": True,
             "edges": [{"a": a, "b": b, "k": k, "weight": w} for (a, b, k), w in zip(J.tolist(), np.maximum(np.rint(over / 1000), 1).astype(int).tolist())]}
    parts = [[i, *(round(float(v), 1) for v in (*np.interp([a, b], roll.t, roll.s), max(p["z"][i] - HALF, 0), min(p["z"][i] + HALF, roll.height)))]
             for i, a, b in c.spans()]
    key = {"label": "the answers: a way of numbering must not read this file", "seed": seed, "wrong": wrong, "crossing": crossing,
           "numbers": c.num.tolist(), "planted_joins": np.flatnonzero(planted).tolist(),
           "joins_off_by_crossing": np.flatnonzero(off & ~planted).tolist(), "crossing_patches": np.flatnonzero(c.level).tolist(), "parts": parts}
    return patches, joins, key


def tree(n, joins):
    """A number for each patch along the maximum spanning tree of the joins by overlap; each unconnected piece starts at 0."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import breadth_first_order, connected_components, minimum_spanning_tree
    J, w = np.array([(e["a"], e["b"], e["k"]) for e in joins["edges"]]), np.array([e["weight"] for e in joins["edges"]])
    T = minimum_spanning_tree(coo_matrix((1.0 / w, (J[:, 0], J[:, 1])), (n, n)).tocsr()).tocoo()
    step = {(i, j): d for i, j, d in J.tolist()}
    both = coo_matrix((np.ones(2 * T.nnz), (np.r_[T.row, T.col], np.r_[T.col, T.row])), (n, n)).tocsr()
    L, lab = np.zeros(n, int), connected_components(both, directed=False)[1]
    for c in np.unique(lab):
        order, pre = breadth_first_order(both, int(np.flatnonzero(lab == c)[0]), directed=False)
        for v in order[1:]:
            u = pre[v]
            L[v] = L[u] + (step[(u, v)] if (u, v) in step else -step[(v, u)])
    return L


def read_numbers(text, n):
    """The sheet numbers of patches 0 to N - 1 from the text of a NUMBERS.json. ValueError says what is wrong."""
    def once(pairs):
        d = dict(pairs)
        if len(d) < len(pairs):
            names = [k for k, _ in pairs]
            raise ValueError(f"patch {next(k for k in names if names.count(k) > 1)} has two numbers")
        return d
    doc = json.loads(text, object_pairs_hook=once)
    if not isinstance(doc, dict):
        raise ValueError('the numbers are not a JSON object like {"0": 4, "1": 7}')
    ids = [str(i) for i in range(n)]
    if missing := [i for i in ids if i not in doc]:
        raise ValueError(f"{len(missing)} patches have no number, the first is {missing[0]}")
    if extra := sorted(set(doc) - set(ids)):
        raise ValueError(f"there is no patch {extra[0]!r}")
    for i in ids:
        v = doc[i]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not abs(v) <= MOST or int(v) != v:
            raise ValueError(f"patch {i}: a sheet number is a whole number, not {v!r}")
    return np.array([int(doc[i]) for i in ids])


def _cells(parts, keep):
    """Squares of MESH voxels of the true sheet whose middle lies under a part of the patches KEEP."""
    out = set()
    for i, a, b, lo, hi in parts:
        if keep[i]:
            s, z = (range(math.ceil(u / MESH - 0.5), math.ceil(v / MESH - 0.5)) for u, v in ((a, b), (lo, hi)))
            out.update((x, y) for x in s for y in z)
    return out


def score(numbers, joins, key):
    """Compare NUMBERS (one a patch) with the key. The pieces are what hangs together by the joins that the numbers agree with."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    L, true = np.asarray(numbers), np.array(key["numbers"])
    J, n = np.array([(e["a"], e["b"], e["k"]) for e in joins["edges"]]), len(true)

    def largest(L):
        good = L[J[:, 1]] - L[J[:, 0]] == J[:, 2]
        count, lab = connected_components(coo_matrix((np.ones(good.sum()), (J[good, 0], J[good, 1])), (n, n)), directed=False)
        return lab == np.bincount(lab).argmax(), int(count)

    def wrong(m):
        return 1 - int(np.unique((L - true)[m], return_counts=True)[1].max()) / int(m.sum())

    def surface(m):
        return len(_cells(key["parts"], m)) / len(_cells(key["parts"], np.ones(n, bool)))
    big, pieces = largest(L)
    return {"patches": n, "pieces": pieces, "patches_in_largest": int(big.sum()), "wrong_in_largest": wrong(big), "wrong_in_all": wrong(np.ones(n, bool)),
            "surface_in_largest": surface(big), "surface_of_true_numbers": surface(largest(true)[0])}


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write(path, doc):
    Path(path).write_text(json.dumps(doc) + "\n", encoding="utf-8", newline="\n")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m kit.joinbench", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="action", required=True)
    m = sub.add_parser("make", help="make a roll with known sheet numbers")
    m.add_argument("--seed", type=int, required=True, help="whole number that fixes everything that is drawn")
    m.add_argument("--wrong", type=float, default=0.05, help="share of all joins that are planted wrong ones, 0 to 0.2")
    m.add_argument("--crossing", type=float, default=0.02, help="share of the patches that cross onto the next sheet, 0 to 0.2")
    m.add_argument("--out", required=True, help="a new or empty folder")
    t = sub.add_parser("tree", help="number the patches with the baseline, a maximum spanning tree")
    t.add_argument("folder", metavar="FOLDER", help="a folder from make")
    t.add_argument("--out", required=True, help="the numbers, a JSON file")
    s = sub.add_parser("score", help="score a sheet number for each patch")
    s.add_argument("folder", metavar="FOLDER", help="a folder from make")
    s.add_argument("numbers", metavar="NUMBERS.json", help="one whole number for each patch")
    s.add_argument("--json", action="store_true", help="print the score as JSON")
    a = ap.parse_args(argv)
    try:
        if a.action == "make":
            out = Path(a.out)
            if out.exists() and (not out.is_dir() or any(out.iterdir())):
                raise ValueError(f"{out} is in use: give a new or empty folder")
            patches, joins, key = build(a.seed, a.wrong, a.crossing)
            out.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(out / "patches.npz", **patches)
            _write(out / "joins.json", joins)
            _write(out / "key.json", key)
            print(f"{len(key['numbers'])} patches, {len(joins['edges'])} joins; {len(key['planted_joins'])} joins planted wrong, "
                  f"{len(key['crossing_patches'])} patches cross and put {len(key['joins_off_by_crossing'])} more joins off")
        elif a.action == "tree":
            with open(Path(a.folder) / "patches.npz", "rb") as h, np.load(h) as f:
                n = len(f["angle"])
            _write(a.out, {str(i): v for i, v in enumerate(tree(n, _read(Path(a.folder) / "joins.json")).tolist())})
            print(f"numbers of {n} patches written")
        else:
            joins, key = _read(Path(a.folder) / "joins.json"), _read(Path(a.folder) / "key.json")
            r = score(read_numbers(Path(a.numbers).read_text(encoding="utf-8-sig"), len(key["numbers"])), joins, key)
            print(json.dumps(r) if a.json else
                  f"largest piece: {r['patches_in_largest']} of {r['patches']} patches, {r['wrong_in_largest']:.4f} wrong, "
                  f"{r['surface_in_largest']:.4f} of the found surface (the true numbers: {r['surface_of_true_numbers']:.4f})\n"
                  f"all patches: {r['wrong_in_all']:.4f} wrong, {r['pieces']} pieces")
    except (ValueError, OSError, LookupError, ArithmeticError, TypeError, AttributeError, RecursionError, zipfile.BadZipFile, EOFError) as exc:
        print(ascii(f"joinbench: {exc}" if isinstance(exc, (ValueError, OSError)) else f"joinbench: a file cannot be used ({type(exc).__name__}: {exc})")[1:-1], file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
