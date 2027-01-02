"""Check every loop of a graph of surface patches, and say which parts the loops can vouch for.

  python -m kit.loopcert GRAPH.json [--monodromy-removed | --turn 1 | --turn -1] [--eps P] [--json]

A stitch joins patch a to patch b and records k, the sheet number of b minus that of a. A right labelling f has
f(b) - f(a) = k on every stitch. In a connected region whose loops all sum to zero, with edge connectivity lambda (the
fewest stitches whose removal splits the region), the recorded offsets are all right, or at least lambda of them are
wrong. A region that one stitch can split (a bridge) is judged block by block, with the bridges taken out.

A loop round the core of a roll does not sum to zero: one turn moves a sheet on by one. So a region with loops is judged
only when the graph says "monodromy_removed": true (or --monodromy-removed does), or when every stitch carries
`dtheta`, the angle in radians from patch a to patch b round the core, so that turns can be counted.
Both are taken as right: a stitch whose angle is off by a whole turn and whose k is off by the matching sheet passes every
loop, alone.

Input: {"name": ..., "monodromy_removed": true, "edges": [{"a": ..., "b": ..., "k": int, "dtheta": ...}, ...]}.
The proofs, the limits and the source of the bound behind --eps: docs/tools/loopcert.md. Standard library only. It looks
at numbers only: it does not read a scan, and a pass is not a reading.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict, deque
from pathlib import Path


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def read_graph(doc):
    """The stitches of a graph document, checked, with every k as an int. ValueError says what is wrong."""
    if not isinstance(doc, dict) or not isinstance(doc.get("edges"), list):
        raise ValueError('the input is not a JSON object with a list "edges"')
    if not doc["edges"]:
        raise ValueError("the graph holds no stitch")
    edges, seen = [], {}
    for i, e in enumerate(doc["edges"]):
        if not isinstance(e, dict) or not all(x in e for x in ("a", "b", "k")):
            raise ValueError(f"stitch {i} is not an object with a, b and k")
        for u in (e["a"], e["b"]):
            if isinstance(u, bool) or not isinstance(u, (int, str)):
                raise ValueError(f"stitch {i}: a patch id is a string or a whole number, not {u!r}")
            if seen.setdefault(str(u), u) != u:
                raise ValueError(f"stitch {i}: patch id {u} is written both as a number and as a string")
        if e["a"] == e["b"]:
            raise ValueError(f"stitch {i} joins a patch to itself")
        if not _number(e["k"]) or int(e["k"]) != e["k"]:
            raise ValueError(f"stitch {i} has no whole offset: {e['k']!r}")
        if e.get("dtheta") is not None and not _number(e["dtheta"]):
            raise ValueError(f"stitch {i}: dtheta is not a finite number: {e['dtheta']!r}")
        edges.append(dict(e, k=int(e["k"])))
    return edges


def components(nodes, adj):
    seen, out = set(), []
    for s in nodes:
        if s in seen:
            continue
        comp, dq = [], deque([s])
        seen.add(s)
        while dq:
            u = dq.popleft()
            comp.append(u)
            for v, _, _ in adj[u]:
                if v not in seen:
                    seen.add(v)
                    dq.append(v)
        out.append(comp)
    return out


def build(edges):
    """Adjacency {u: [(v, k_uv, edge index)]} with k_vu = -k_uv, for stitches that read_graph has checked."""
    adj = defaultdict(list)
    for i, e in enumerate(edges):
        adj[e["a"]].append((e["b"], e["k"], i))
        adj[e["b"]].append((e["a"], -e["k"], i))
    return adj


def potentials(comp, adj):
    """BFS labelling f from comp[0] = 0 along tree stitches; returns f. The residual of a stitch
    (a, b, k) is k - (f(b) - f(a)): all zero exactly when every loop sums to zero."""
    f = {comp[0]: 0}
    dq = deque([comp[0]])
    while dq:
        u = dq.popleft()
        for v, k, _ in adj[u]:
            if v not in f:
                f[v] = f[u] + k
                dq.append(v)
    return f


def edge_connectivity(comp, adj):
    """The fewest stitches whose removal splits a connected region of two or more patches; parallel stitches each count.

    Patches are added to a growing set S one by one. For each new patch v, edge-disjoint paths from v to S are sought,
    up to the best value so far. Of a smallest cut, take the first v that lies on the other side than S: no more paths
    than the cut has stitches exist, so the value is found there, and no step gives less than some cut."""
    best = min(len(adj[u]) for u in comp)
    S = {comp[0]}
    order, queued = deque(v for v, _, _ in adj[comp[0]]), {comp[0]}
    while order and best > 1:                        # a connected region never has a cut of 0
        v = order.popleft()
        if v in queued:
            continue
        queued.add(v)
        used = {}                                    # stitch -> the patch its path leaves it from
        found = 0
        while found < best:
            back, dq, end = {v: None}, deque([v]), None
            while dq and end is None:
                u = dq.popleft()
                for w, _, i in adj[u]:
                    if w not in back and used.get(i) != u:
                        back[w] = (u, i)
                        if w in S:
                            end = w
                            break
                        dq.append(w)
            if end is None:
                break
            while back[end] is not None:             # a stitch walked against an earlier path frees it
                u, i = back[end]
                if i in used:
                    del used[i]
                else:
                    used[i] = u
                end = u
            found += 1
        best = min(best, found)
        S.add(v)
        order.extend(w for w, _, _ in adj[v] if w not in queued)
    return best


def bridges(comp, adj):
    """Edge indices of the bridges of a connected region (stitches on no loop), iteratively (Tarjan low-link)."""
    disc, low, out, t = {}, {}, set(), 0
    for root in comp[:1]:
        stack = [(root, None, iter(adj[root]))]
        disc[root] = low[root] = t
        t += 1
        while stack:
            u, pe, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                stack.pop()
                if stack:
                    p = stack[-1][0]
                    low[p] = min(low[p], low[u])
                    if low[u] > disc[p]:
                        out.add(pe)
                continue
            v, _, ei = nxt
            if ei == pe:
                continue
            if v in disc:
                low[u] = min(low[u], disc[v])
            else:
                disc[v] = low[v] = t
                t += 1
                stack.append((v, ei, iter(adj[v])))
    return out


def blocks(comp, adj):
    """2-edge-connected blocks of a region: components after removing the bridges, largest first."""
    br = bridges(comp, adj)
    sub = defaultdict(list)
    for u in comp:
        sub[u] = [x for x in adj[u] if x[2] not in br]
    return sorted(components(comp, sub), key=len, reverse=True), sub, br


def p_undetected_bound(n, lam, eps):
    """An upper bound on the chance that a region of n patches holds a wrong stitch and all loops still pass, when each
    stitch is wrong independently with chance eps: sum_{j>=1} n^(2(j+1)) eps^(j lam). It counts the cuts of j lam to
    (j+1) lam stitches, at most n^(2(j+1)) of them (docs/tools/loopcert.md gives the proof). None if it diverges."""
    if eps <= 0:
        return 0.0
    r = 2 * math.log(n) + lam * math.log(eps)  # log of n^2 eps^lam
    if r >= 0:
        return None
    # n^2 * sum_j (n^2 eps^lam)^j = n^2 * x / (1 - x)
    x = math.exp(r)
    return min(1.0, max(n * n * x / (1 - x), sys.float_info.min))  # never rounded down to 0


def core_state(doc):
    """How loops round the core are accounted for: "removed" (the graph says so), "angles" (every stitch carries a
    dtheta, so turns can be counted) or "unknown"."""
    if doc.get("monodromy_removed") is True:
        return "removed"
    return "angles" if all(e.get("dtheta") is not None for e in doc["edges"]) else "unknown"


def core_turns(comp, adj, edges):
    """{edge index: turns round the core} of a connected region, from the stitches' dtheta: for each stitch the turns
    of the loop it closes over the spanning tree (0 on the tree), so all 0 iff no loop goes round the core."""
    g = {comp[0]: 0.0}
    dq = deque([comp[0]])
    while dq:
        u = dq.popleft()
        for v, _, i in adj[u]:
            if v not in g:
                g[v] = g[u] + (edges[i]["dtheta"] if edges[i]["a"] == u else -edges[i]["dtheta"])
                dq.append(v)
    out = {}
    for i in {i for u in comp for _, _, i in adj[u]}:
        e = edges[i]
        t = (e["dtheta"] - (g[e["b"]] - g[e["a"]])) / (2 * math.pi)
        out[i] = round(t)
        if abs(t - out[i]) > 0.1:
            raise ValueError(f"the dtheta of the loop that stitch {i} closes add to {t:.2f} turns, not to whole turns")
    return out


def certify(doc, eps=None, turn=None):
    """One record per region, largest first. A region with loops is judged only when loops round the core are accounted
    for (core_state); `turn` is the change of the loop sum for one turn round the core (+1 or -1)."""
    if turn not in (None, 1, -1):
        raise ValueError(f"turn is +1 or -1, not {turn}")
    if eps is not None and not (_number(eps) and 0 <= eps <= 1):
        raise ValueError(f"eps is a chance from 0 to 1, not {eps}")
    edges = read_graph(doc)
    adj = build(edges)
    core = core_state(doc)
    nodes = sorted(set(adj), key=str)
    regions = []
    for comp in sorted(components(nodes, adj), key=len, reverse=True):
        f = potentials(comp, adj)
        eids = sorted({i for u in comp for _, _, i in adj[u]})
        # the residual of a stitch is the sum of the loop it closes over the tree; its right value is turn * turns
        resid = {i: edges[i]["k"] - (f[edges[i]["b"]] - f[edges[i]["a"]]) for i in eids}
        turns = core_turns(comp, adj, edges) if core == "angles" else {}
        round_core = sum(1 for c in turns.values() if c)
        signs = (turn,) if turn is not None or not round_core else (1, -1)
        failing = min(([edges[i] for i in eids if resid[i] != (s or 0) * turns.get(i, 0)] for s in signs), key=len)
        n, m = len(comp), len(eids)
        lam = edge_connectivity(comp, adj)
        rec = {"patches": n, "stitches": m, "independent_loops": m - n + 1, "lambda": lam,
               "loops_round_core": round_core if core == "angles" else None,
               "failing_stitches": len(failing), "failing": failing}
        if core == "unknown" and m - n + 1 > 0:
            rec["verdict"] = "CORE-UNKNOWN"
            rec["why"] = "nothing says whether a loop goes round the core, where a right loop does not sum to zero"
        elif round_core and turn is None and not failing:
            rec["verdict"] = "ROUND-CORE"
            rec["why"] = "loops go round the core and no turn (+1 or -1) was given, so their right sum is not known"
        elif failing:
            rec["verdict"] = "LOOPS-FAIL"
            rec["correctable_up_to"] = (lam - 1) // 2
        elif lam >= 2:
            rec["verdict"] = "CERTIFIED"
            given = "every dtheta and the turn are" if core == "angles" else "the statement about loops round the core is"
            rec["claim"] = f"all offsets right, or at least {lam} stitches wrong (if {given} right)"
            if eps is not None:
                rec["eps"] = eps
                rec["p_undetected_bound"] = p_undetected_bound(n, lam, eps)
        else:
            # lambda = 1: a bridge carries a relative label no loop checks. Certify the 2-edge-connected blocks.
            bl, sub, br = blocks(comp, adj)
            rec["verdict"] = "NO-LOOPS" if m - n + 1 == 0 else "BRIDGED"
            rec["bridges"] = len(br)
            rec["bridge_stitches"] = [edges[i] for i in sorted(br)]
            certs = []
            for b in bl:
                if len(b) < 2:
                    continue
                lb = edge_connectivity(b, sub)
                c = {"patches": len(b), "lambda": lb, "ids": b}
                if eps is not None:
                    c["p_undetected_bound"] = p_undetected_bound(len(b), lb, eps)
                certs.append(c)
            rec["certified_blocks"] = certs
            rec["patches_in_certified_blocks"] = sum(c["patches"] for c in certs)
        rec["labels"] = {str(u): f[u] for u in comp}
        regions.append(rec)
    by = defaultdict(int)
    for r in regions:
        by[r["verdict"]] += 1
    cert_p = sum(r["patches"] for r in regions if r["verdict"] == "CERTIFIED")
    cert_p += sum(r.get("patches_in_certified_blocks", 0) for r in regions)
    return {"name": doc.get("name"), "core": core, "turn": turn,
            "regions": regions, "verdicts": dict(by),
            "patches_certified": cert_p,
            "patches": len(nodes), "stitches": len(edges)}


def _say(text):
    """Print, with characters the terminal cannot show written as escapes."""
    enc = sys.stdout.encoding or "utf-8"
    print(text.encode(enc, "backslashreplace").decode(enc))


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit.loopcert", description=__doc__.split("\n")[0])
    p.add_argument("input", metavar="GRAPH.json", help="the graph")
    p.add_argument("--monodromy-removed", action="store_true",
                   help="you state that no loop goes round the core, or that its turn was subtracted already")
    p.add_argument("--turn", type=int, choices=(1, -1), help="change of a right loop's sum for one turn round the core "
                                                             "in the direction of growing dtheta")
    p.add_argument("--eps", type=float, help="chance that a stitch is wrong, for the probability bound")
    p.add_argument("--json", action="store_true", help="print the whole record as JSON")
    a = p.parse_args(argv)
    try:
        doc = json.loads(Path(a.input).read_text(encoding="utf-8-sig"))
        if a.monodromy_removed and isinstance(doc, dict):
            doc["monodromy_removed"] = True
        r = certify(doc, a.eps, a.turn)
        text = json.dumps(r, indent=1)
    except (ValueError, OSError, OverflowError, RecursionError) as exc:
        print(ascii(f"loopcert: {exc}")[1:-1], file=sys.stderr)
        return 2
    if a.json:
        print(text)
    else:
        _say(f"{r['name'] or a.input}: {r['patches']} patches, {r['stitches']} stitches, regions {r['verdicts']}, "
             f"patches in certified regions or blocks {r['patches_certified']}")
        for g in r["regions"][:15]:
            extra = f"  P(undetected) <= {g['p_undetected_bound']}" if "p_undetected_bound" in g else ""
            if "bridges" in g:
                extra += (f"  bridges {g['bridges']}, certified blocks {len(g['certified_blocks'])} "
                          f"({g['patches_in_certified_blocks']} patches)")
                worst = [c["p_undetected_bound"] for c in g["certified_blocks"] if "p_undetected_bound" in c]
                if worst:
                    extra += f"  P(undetected) in the worst block <= {None if None in worst else max(worst)}"
            print(f"  {g['verdict']:12s} patches {g['patches']} stitches {g['stitches']} loops "
                  f"{g['independent_loops']} lambda {g['lambda']} failing {g['failing_stitches']}{extra}")
        if len(r["regions"]) > 15:
            print(f"  and {len(r['regions']) - 15} smaller regions: see --json")
        if r["verdicts"].get("CORE-UNKNOWN"):
            print("  CORE-UNKNOWN regions are not certified: give every stitch a dtheta, or state --monodromy-removed")
        if r["verdicts"].get("ROUND-CORE"):
            print("  ROUND-CORE regions are not certified: give --turn 1 or --turn -1")
    if r["verdicts"].get("LOOPS-FAIL"):
        return 1
    return 4 if r["verdicts"].get("CORE-UNKNOWN") or r["verdicts"].get("ROUND-CORE") else 0


if __name__ == "__main__":
    sys.exit(main())
