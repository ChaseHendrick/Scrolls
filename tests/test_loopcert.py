"""Tests of kit.loopcert on made-up graphs, the main ones against a search of every case."""
import contextlib
import io
import itertools
import json
import math
import random
import tempfile
import unittest
from pathlib import Path

from kit import loopcert as C


def E(a, b, k=0, **kw):
    return dict({"a": a, "b": b, "k": k}, **kw)


def G(edges, **kw):
    """A graph whose maker states that no loop goes round the core (or that its turn was subtracted)."""
    return dict({"edges": edges, "monodromy_removed": True}, **kw)


def random_graph(rng, n, extra):
    """A connected graph of n patches with right offsets from random sheet numbers; parallel stitches may occur."""
    f = [rng.randint(-4, 4) for _ in range(n)]
    pairs = [(rng.randrange(i), i) for i in range(1, n)]
    pairs += [tuple(rng.sample(range(n), 2)) for _ in range(extra)]
    rng.shuffle(pairs)
    return [E(a, b, f[b] - f[a]) for a, b in pairs]


def cut_sizes(n, edges):
    """The number of stitches across every way to split patches 0..n-1 into two groups."""
    return [sum((s >> e["a"] & 1) != (s >> e["b"] & 1) for e in edges) for s in range(1, 2 ** (n - 1))]


def spoil(edges, wrong):
    return [dict(e, k=e["k"] + wrong.get(i, 0)) for i, e in enumerate(edges)]


def only(doc, **kw):
    r = C.certify(doc, **kw)
    assert len(r["regions"]) == 1
    return r["regions"][0]


def can_hide(n, edges, wrong):
    """(True when some nonzero errors on exactly the stitches in `wrong` pass every loop. They do when each of these
    stitches joins two different groups of the patches that the other stitches hold together: give every group its own
    number and take the differences as the errors; those group numbers)."""
    group = list(range(n))
    for i, e in enumerate(edges):
        if i not in wrong:
            x, y = group[e["a"]], group[e["b"]]
            group = [x if g == y else g for g in group]
    return all(group[edges[i]["a"]] != group[edges[i]["b"]] for i in wrong), group


K4 = list(itertools.combinations(range(4), 2))
# two groups of four, every patch on three or more stitches, held together by two: the cut is not at any one patch
DUMBBELL = [E(a, b) for a, b in K4] + [E(a + 4, b + 4) for a, b in K4] + [E(0, 4), E(1, 5)]


class BruteForce(unittest.TestCase):
    def test_edge_connectivity_is_the_smallest_cut(self):
        rng = random.Random(2)
        graphs = [(8, DUMBBELL)]
        for _ in range(400):
            n = rng.randint(2, 8)
            graphs.append((n, random_graph(rng, n, rng.randint(0, 14))))
        for _ in range(60):                              # two dense halves on a few stitches
            k = rng.randint(3, 4)
            pairs = [(a + o, b + o) for o in (0, k) for a, b in itertools.combinations(range(k), 2)]
            pairs += [(rng.randrange(k), k + rng.randrange(k)) for _ in range(rng.randint(1, 4))]
            graphs.append((2 * k, [E(a, b) for a, b in pairs]))
        seen = set()
        for n, edges in graphs:
            comp = list(range(n))
            rng.shuffle(comp)
            lam = C.edge_connectivity(comp, C.build(edges))
            self.assertEqual(lam, min(cut_sizes(n, edges)), edges)
            seen.add(lam)
        self.assertGreaterEqual(seen, {1, 2, 3, 4})
        # here the first path found stands in the way of the others and has to be led round
        edges = [E(a, b) for a, b in ((0, 1), (1, 2), (0, 3), (2, 4), (4, 5), (2, 3), (2, 3), (1, 5), (4, 0), (5, 4))]
        self.assertEqual((C.edge_connectivity(list(range(6)), C.build(edges)), min(cut_sizes(6, edges))), (3, 3))

    def test_fewer_than_lambda_wrong_stitches_always_show_and_lambda_can_hide(self):
        """The claim of the tool: every way to spoil fewer than lambda stitches fails a loop, some way with lambda passes."""
        rng = random.Random(3)
        graphs = [(8, DUMBBELL, (-1, 1))]
        while len(graphs) < 25:
            n = rng.randint(3, 5)
            edges = random_graph(rng, n, rng.randint(2, 5))
            if only(G(edges))["lambda"] >= 2:
                graphs.append((n, edges, (-2, -1, 1, 2)))
        seen = set()
        for n, edges, errors in graphs:
            good = only(G(edges))
            lam = good["lambda"]
            seen.add(lam)
            self.assertEqual(good["verdict"], "CERTIFIED")
            for size in range(1, lam):
                for where in itertools.combinations(range(len(edges)), size):
                    for how in itertools.product(errors, repeat=size):
                        g = only(G(spoil(edges, dict(zip(where, how)))))
                        self.assertEqual(g["verdict"], "LOOPS-FAIL", (edges, where, how))
            hidden = any(only(G(spoil(edges, dict(zip(where, how)))))["verdict"] == "CERTIFIED"
                         for where in itertools.combinations(range(len(edges)), lam)
                         for how in itertools.product((-1, 1), repeat=lam))
            self.assertTrue(hidden, edges)
        self.assertGreaterEqual(seen, {2, 3})

    def test_the_bound_covers_the_exact_worst_chance(self):
        """Exact: the chance that the set of wrong stitches is one on which errors can hide, over all sets."""
        rng = random.Random(4)
        told = 0
        for _ in range(60):
            n = rng.randint(2, 6)
            edges = random_graph(rng, n, rng.randint(2, 6))
            m, lam = len(edges), only(G(edges))["lambda"]
            if lam < 2:
                continue
            hiding = []
            for s in range(1, 2 ** m):
                wrong = {i for i in range(m) if s >> i & 1}
                hides, group = can_hide(n, edges, wrong)
                if hides:
                    hiding.append(len(wrong))
                    if len(hiding) <= 3:                 # the search is right: these errors do pass the tool
                        bad = {i: group[edges[i]["b"]] - group[edges[i]["a"]] for i in wrong}
                        self.assertNotIn(0, bad.values())
                        self.assertEqual(only(G(spoil(edges, bad)))["verdict"], "CERTIFIED")
            self.assertEqual(min(hiding), lam)
            for eps in (1e-4, 0.01, 0.03, 0.1, 0.2, 0.3):
                exact = sum(eps ** w * (1 - eps) ** (m - w) for w in hiding)
                bound = only(G(edges), eps=eps)["p_undetected_bound"]
                if bound is not None:
                    self.assertGreaterEqual(bound, exact, (edges, eps))
                    told += bound < 1
        self.assertGreater(told, 50)

    def test_the_count_of_cuts_behind_the_bound(self):
        rng = random.Random(5)
        ring = [(n, [E(i, (i + 1) % n) for i in range(n)]) for n in range(3, 10)]
        for n, edges in ring + [(n, random_graph(rng, n, rng.randint(1, 12))) for n in (2, 3, 4, 5, 6, 7, 8) * 8]:
            cuts = cut_sizes(n, edges)
            for r in range(2, 9):
                self.assertLessEqual(sum(2 * c <= r * min(cuts) for c in cuts), n ** r)


class Certify(unittest.TestCase):
    def test_ring(self):
        ring = [E(0, 1, 1), E(1, 2, 1), E(2, 3, 1), E(3, 0, -3)]
        g = only(G(ring), eps=0.01)
        self.assertEqual((g["verdict"], g["lambda"], g["independent_loops"]), ("CERTIFIED", 2, 1))
        self.assertAlmostEqual(g["p_undetected_bound"], 16 * 16e-4 / (1 - 16e-4))
        self.assertEqual(only(G(spoil(ring, {0: 1, 2: -1})))["verdict"], "CERTIFIED")   # patches 1 and 2 shifted

    def test_bridge_and_tree(self):
        r = C.certify(G([E(0, 1), E(1, 2), E(2, 0), E(2, 3, 1)]))
        g = r["regions"][0]
        self.assertEqual((g["verdict"], g["bridges"], g["patches_in_certified_blocks"]), ("BRIDGED", 1, 3))
        self.assertEqual((g["bridge_stitches"], sorted(g["certified_blocks"][0]["ids"])), ([E(2, 3, 1)], [0, 1, 2]))
        self.assertEqual((r["patches_certified"], g["labels"]), (3, {"0": 0, "1": 0, "2": 0, "3": 1}))
        g = only({"edges": [E(0, 1), E(1, 2)]})
        self.assertEqual((g["verdict"], g["bridges"], g["certified_blocks"]), ("NO-LOOPS", 2, []))

    def test_parallel_stitches_regions_and_ids(self):
        doc = G([E("p", "q", 1.0), E("q", "p", -1), E("q", "r"), E(7, 8, 2), E(7, 8, 2), E(8, 7, -2), E(-1, "x", 3)])
        r = C.certify(doc)
        self.assertEqual([(g["verdict"], g["lambda"]) for g in r["regions"]],
                         [("BRIDGED", 1), ("NO-LOOPS", 1), ("CERTIFIED", 3)])
        self.assertEqual(r["patches_certified"], 4)
        bad = C.certify(G([E("p", "q", 1), E("p", "q", 2)]))["regions"][0]
        self.assertEqual((bad["verdict"], bad["failing_stitches"]), ("LOOPS-FAIL", 1))

    def test_bound(self):
        self.assertEqual(C.p_undetected_bound(10, 3, 0), 0.0)
        self.assertIsNone(C.p_undetected_bound(100, 2, 0.1))
        self.assertIsNone(C.p_undetected_bound(4, 2, 1))
        self.assertGreater(C.p_undetected_bound(4, 2000, 0.01), 0)

    def test_rings_round_the_core(self):
        step = [E(i, (i + 1) % 4, 0, dtheta=math.pi / 2) for i in range(4)]
        right = spoil(step, {3: 1})                                                     # one turn, one sheet
        g = only({"edges": right})
        self.assertEqual((g["verdict"], g["loops_round_core"]), ("ROUND-CORE", 1))
        self.assertEqual(only({"edges": right}, turn=1)["verdict"], "CERTIFIED")
        self.assertEqual(only({"edges": right}, turn=-1)["verdict"], "LOOPS-FAIL")
        for turn in (None, 1, -1):                                                      # sums to zero, so it is wrong
            self.assertEqual(only({"edges": step}, turn=turn)["verdict"], "LOOPS-FAIL")
        self.assertEqual(only({"edges": [E(0, 1), E(1, 2), E(2, 0)]})["verdict"], "CORE-UNKNOWN")
        beside = [dict(e, dtheta=0.1 if i < 3 else -0.3) for i, e in enumerate(step)]
        self.assertEqual(only({"edges": beside})["verdict"], "CERTIFIED")
        self.assertEqual(only({"edges": beside[:3] + [E(3, 0)]})["verdict"], "CORE-UNKNOWN")
        with self.assertRaisesRegex(ValueError, "whole turns"):
            C.certify({"edges": [dict(e, dtheta=0.5) for e in step]})

    def test_an_angle_and_a_count_wrong_together_pass(self):
        """A limit, not a feature: the angles are taken as right, so this one wrong stitch is not seen at lambda 2."""
        q = math.pi / 2
        ring = [{"a": i, "b": (i + 1) % 4, "k": 0, "dtheta": q} for i in range(3)]
        right = C.certify({"edges": ring + [{"a": 3, "b": 0, "k": 1, "dtheta": q}]}, turn=1)
        wrong = C.certify({"edges": ring + [{"a": 3, "b": 0, "k": 0, "dtheta": -3 * q}]}, turn=1)
        for r in (right, wrong):
            self.assertEqual(r["verdicts"], {"CERTIFIED": 1})
            self.assertIn("if every dtheta and the turn are right", r["regions"][0]["claim"])

    def test_two_thousand_patches(self):
        rng = random.Random(6)
        n = 2000
        edges = [E(i, (i + 1) % n) for i in range(n)]
        edges += [E(*rng.sample(range(n), 2)) for _ in range(2 * n)]
        g = only(G(edges))
        degree = [0] * n
        for e in edges:
            degree[e["a"]] += 1
            degree[e["b"]] += 1
        self.assertEqual(g["verdict"], "CERTIFIED")
        self.assertTrue(2 <= g["lambda"] <= min(degree))


class Refuses(unittest.TestCase):
    def run_main(self, text, *args):
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "g.json"
            p.write_text(text, encoding="utf-8")
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = C.main([str(p), *args])
        return code, out.getvalue(), err.getvalue()

    def test_bad_graphs_end_in_one_line_and_exit_2(self):
        bad = [json.dumps(G(x)) for x in (
            [], None, [3], [{"a": 0, "b": 1}], [E(0, 0)], [E("a", "a", 1)], [E(0, 1, 0.5)], [E(0, 1, None)],
            [E(0, 1, "1")], [E(0, 1, True)], [E(0, 1, float("nan"))], [E(0, 1, float("inf"))], [E(True, 2)],
            [E(None, 2)], [E([1], 2)], [E(1.5, 2)], [E(1, 2), E("1", 3)], [E(0, 1, dtheta=float("nan"))],
            [E(0, 1, dtheta=True)], [E(0, 1, dtheta="1")], [E(0, 1, dtheta=10 ** 400)])]
        for text in bad + ["[]", "3", "{}", "not json"]:
            code, out, err = self.run_main(text)
            self.assertEqual((code, out), (2, ""), text)
            self.assertRegex(err, r"\Aloopcert: .+\n\Z")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(C.main([str(Path("no") / "such.json")]), 2)
        for eps in ("nan", "-0.1", "1.5"):
            self.assertEqual(self.run_main(json.dumps(G([E(0, 1)])), f"--eps={eps}")[0], 2)
        with self.assertRaises(ValueError):
            C.certify(G([E(0, 1)]), turn=2)

    def test_a_file_that_windows_marked_as_utf8(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "g.json"
            p.write_text('{"edges": [{"a": "p", "b": "q", "k": 1}]}', encoding="utf-8-sig")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(C.main([str(p)]), 0)

    def test_exit_codes(self):
        tri = {"name": "t\u00e9st", "edges": [E(0, 1, 1), E(1, 2, 1), E(2, 0, -2.0)]}
        self.assertEqual(self.run_main(json.dumps(tri), "--monodromy-removed")[0], 0)
        self.assertEqual(self.run_main(json.dumps(tri))[0], 4)
        code, out, _ = self.run_main(json.dumps(tri), "--monodromy-removed", "--json", "--eps", "0.01")
        r = json.loads(out)
        self.assertEqual((code, r["patches_certified"], r["regions"][0]["lambda"]), (0, 3, 2))
        tri["edges"][2]["k"] = -1
        code, out, _ = self.run_main(json.dumps(tri), "--monodromy-removed", "--json")
        self.assertEqual((code, json.loads(out)["verdicts"]), (1, {"LOOPS-FAIL": 1}))


if __name__ == "__main__":
    unittest.main()
