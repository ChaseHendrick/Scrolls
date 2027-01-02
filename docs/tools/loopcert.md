# loopcert: which joins between surface patches the loops can vouch for

On a graph of surface patches joined by stitches that carry a sheet number difference, checks every loop and the edge connectivity, and says which regions are right as long as fewer than that many stitches are wrong and turns round the core are counted rightly, and which hang on a single stitch.

| Field | Value |
| --- | --- |
| Id | `loopcert` |
| Status | Experimental |
| Kind | kit entry point, kit module |
| Area | Surfaces and tracing |
| Run | `python -m kit.loopcert`, `from kit import loopcert` |
| Code | `kit/loopcert.py` |
| Tests | `tests/test_loopcert.py` |
| Needs | Python 3.10 or newer, standard library only |
| Runs on | Any CPU, under a second for 2,000 patches and 6,000 stitches (measured 2027-01-02, 4-core cloud container) |
| Network | None |
| Writes | Nothing (prints only) |
| Go-ahead | Not needed |
| Released | Public `main` since 2027-01-02 |
| Checked | 2027-01-02 against commit `d86c626` |

## What it does

A surface of a rolled scroll is often put together from patches. Where two patches meet, a stitch records how many sheets lie between them: 0 when both are on the same sheet, 1 when the second is one sheet further out. A wrong stitch shifts the sheet number of everything behind it.

Around a closed loop the differences must add to zero ([loop rule](../theorems/loop-rule.md)). A loop that does not shows that some stitch is wrong. But a pass is worth more in some places than in others: a patch that hangs on one stitch lies on no loop, so an error there is never seen.

`loopcert` puts a number on that. For each connected region it checks every loop and finds lambda, the fewest stitches whose removal splits the region. If all loops pass, and loops round the core are accounted for rightly, either every recorded difference is right or at least lambda of them are wrong. A region that one stitch can split is judged block by block, and the single stitches it hangs on are listed.

It does not say which stitch is wrong, and it does not repair anything. It reads numbers only: no mesh, scan or ink. A pass is a statement about the joins, with a condition attached. It is not a reading.

## When to use it

- Before you trust sheet numbers that a tracer or a person got by joining patches.
- To find the single stitches that deserve a look by eye, or a second, independent stitch.

Do not use it:

- to check chains of relative winding counts for agreement only: [windconsistency](windconsistency.md) is simpler;
- to check whether a patch itself runs over two sheets: no loop of stitches sees that. [stackcheck](stackcheck.md) looks at the surfaces.

## Quick start

```bash
cat > GRAPH.json <<'EOF'
{"name": "example", "monodromy_removed": true, "edges": [
  {"a": "p", "b": "q", "k": 1}, {"a": "q", "b": "r", "k": 1}, {"a": "p", "b": "r", "k": 2},
  {"a": "r", "b": "s", "k": 1},
  {"a": "s", "b": "t", "k": 1}, {"a": "t", "b": "u", "k": 0}, {"a": "s", "b": "u", "k": 1}]}
EOF
python -m kit.loopcert GRAPH.json --eps 0.001
```

- `GRAPH.json`: any file path; the example is two triangles of patches, joined by the stitch from r to s.

It printed:

```
example: 6 patches, 7 stitches, regions {'BRIDGED': 1}, patches in certified regions or blocks 6
  BRIDGED      patches 6 stitches 7 loops 2 lambda 1 failing 0  bridges 1, certified blocks 2 (6 patches)  P(undetected) in the worst block <= 8.100072900656116e-05
```

Both triangles are certified with lambda 2. The stitch from r to s is the bridge: if it is wrong, nothing here shows it. `--json` names it. It worked when the exit code is 0. Change the last `"k": 1` to 2 and the verdict is `LOOPS-FAIL`, exit code 1.

## Checks and controls

- **The claim, against a search of every case.** On 25 small made-up graphs with lambda of 2 or more, every way to spoil fewer than lambda stitches, with errors of 1 and 2 (of 1 only on the largest graph), fails a loop. And on each graph some way to spoil exactly lambda stitches passes, so the limit is not too careful.
- **Edge connectivity**, against the smallest cut found by trying all splits, on over 460 graphs of 2 to 8 patches, many with parallel stitches.
- **The probability bound**, against the exact worst chance on up to 60 graphs of 2 to 6 patches: every set of wrong stitches is listed, and a set counts when any errors on it could pass the loops.
- **Limits.** Made-up graphs only. The tests show that the program does what the proof says, not that the stitches of a real scroll meet its conditions. You do not know how many stitches are wrong, so "fewer than lambda" stays an assumption.

Claim label: None. The result is a property of the numbers supplied.

## Commands and options

### `python -m kit.loopcert`

```
usage: python -m kit.loopcert [-h] [--monodromy-removed] [--turn {1,-1}]
                              [--eps EPS] [--json]
                              GRAPH.json
```

| Option | Default | Meaning |
| --- | --- | --- |
| `GRAPH.json` | required | The graph (see Inputs) |
| `--monodromy-removed` | off | You state that no loop goes round the core, or that its turn was subtracted already |
| `--turn {1,-1}` | none | By how much the sum of a right loop changes for one turn round the core, in the direction of growing `dtheta`. Used only when every stitch has a `dtheta` |
| `--eps EPS` | none | The chance, from 0 to 1, that a stitch is wrong; adds the probability bound |
| `--json` | off | Print the whole record as JSON |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `certify(doc, eps=None, turn=None)` | The record under Outputs | `ValueError` on a bad graph, `eps` or `turn` | `doc` is the graph as a dict |
| `read_graph(doc)` | The list of stitches, each `k` an int | `ValueError` | The input checks |
| `build(edges)` | Neighbors of each patch: `{patch: [(other, k, stitch index)]}` | Nothing | Takes stitches from `read_graph` |
| `components(nodes, adj)` | List of lists of patches | Nothing | The connected regions |
| `potentials(comp, adj)` | `{patch: sheet number}` | Nothing | Counted from the first patch along a spanning tree |
| `edge_connectivity(comp, adj)` | int | Nothing | lambda of a connected region of two or more patches |
| `bridges(comp, adj)` | Set of stitch indices | Nothing | The stitches on no loop |
| `blocks(comp, adj)` | `(blocks, neighbors without bridges, bridges)` | Nothing | The region with its bridges taken out |
| `core_state(doc)` | `removed`, `angles` or `unknown` | Nothing | How loops round the core are accounted for |
| `core_turns(comp, adj, edges)` | `{stitch index: turns}` | `ValueError` when the angles round a loop do not add to whole turns | Needs `dtheta` on every stitch |
| `p_undetected_bound(n, lam, eps)` | float or None | Nothing | The bound under How it works |
| `main(argv=None)` | Exit code | Nothing | The command line |

## Inputs

One UTF-8 JSON file:

| Field | Meaning |
| --- | --- |
| `name` | Optional, any text |
| `monodromy_removed` | Optional. `true` states that no loop goes round the core of the roll, or that its turn was subtracted |
| `edges` | List of stitches, at least one. Two patches may share several |
| `edges[].a`, `edges[].b` | Patch ids: strings or whole numbers. 1 and `"1"` in one file are refused |
| `edges[].k` | Whole number: sheet number of b minus sheet number of a. `1.0` counts as 1 |
| `edges[].dtheta` | Optional, in radians: the signed angle from a reference point of patch a to that of patch b round the core. Every stitch needs one, or none is used |

**Loops round the core.** One turn round the core moves a sheet on by one, so a right loop there adds to 1 or -1, and one that adds to zero is wrong. Without `monodromy_removed` or a `dtheta` on every stitch, a region with loops is therefore not certified. With `dtheta` the turns of each loop are counted. The angles are taken as right; the tool cannot see an angle and a `k` that are wrong together. Use one reference point per patch for all its stitches.

**Count each measurement once.** Two stitches between the same patches count as two independent checks. The same measurement listed twice makes lambda too high.

## Outputs

One line for the graph and one for each of the 15 largest regions. With `--json`:

| Field | Type | Meaning |
| --- | --- | --- |
| `name`, `core`, `turn` | str, str, int | The name, how the core is accounted for, and the turn given |
| `patches`, `stitches` | int | Size of the graph |
| `patches_certified` | int | Patches in certified regions and certified blocks |
| `verdicts` | object | Number of regions per verdict |
| `regions` | list | One record per region, largest first, with the fields below |
| `verdict` | str | See the next table |
| `patches`, `stitches`, `independent_loops`, `lambda` | int | Size and edge connectivity of the region |
| `loops_round_core` | int or null | Stitches that close a loop round the core; null without angles |
| `failing_stitches`, `failing` | int, list | Stitches whose loop over the spanning tree has the wrong sum. At least one wrong stitch is on that loop, but it need not be the one listed |
| `correctable_up_to` | int | Only for `LOOPS-FAIL`: with at most this many wrong stitches, the explanation with the fewest is the true one ([wrong joins](../theorems/loop-rule.md#wrong-joins)). The tool does not look for it |
| `claim` | str | Only for `CERTIFIED`: the claim in words |
| `bridges`, `bridge_stitches` | int, list | The single stitches that the region hangs on |
| `certified_blocks`, `patches_in_certified_blocks` | list, int | Each block's `patches`, `lambda`, `ids` and, with `--eps`, `p_undetected_bound` |
| `eps`, `p_undetected_bound` | float, float or null | The bound; null means that it says nothing for this size and `--eps` |
| `labels` | object | Sheet number of each patch, counted from one patch along a spanning tree. Do not use them where the verdict is not a pass |
| `why` | str | Why a region was not judged |

| Verdict | Meaning |
| --- | --- |
| `CERTIFIED` | All loops pass, and lambda is 2 or more |
| `BRIDGED` | All loops pass, but one stitch can split the region; only its blocks are certified |
| `NO-LOOPS` | No loop at all: nothing is checked |
| `LOOPS-FAIL` | A loop has the wrong sum, so at least one stitch is wrong |
| `CORE-UNKNOWN` | Not certified: nothing says whether a loop goes round the core |
| `ROUND-CORE` | Not certified: loops go round the core and `--turn` was not given |

| Exit code | Meaning |
| --- | --- |
| `0` | No loop failed and every region with loops was judged. This includes `BRIDGED` and `NO-LOOPS` |
| `1` | A region is `LOOPS-FAIL` |
| `2` | A bad argument, or a file that cannot be used |
| `4` | No loop failed, but a region is `CORE-UNKNOWN` or `ROUND-CORE` |

## Failure modes

N is the place of the stitch in `edges`, counted from 0.

| What you see | Why | What to do |
| --- | --- | --- |
| `the input is not a JSON object with a list "edges"` | Another kind of file | Write the format under Inputs |
| `the graph holds no stitch` | `edges` is empty | Give at least one stitch |
| `stitch N is not an object with a, b and k` | A stitch lacks a field | Add it |
| `stitch N: a patch id is a string or a whole number, not` | An id is a decimal, a boolean, null or a list | Use strings |
| `stitch N: patch id X is written both as a number and as a string` | 1 and `"1"` in one file | Use one form |
| `stitch N joins a patch to itself` | Both ends of a stitch are the same patch | Drop the stitch |
| `stitch N has no whole offset:` | `k` is not a whole number | Fix it where it was made; do not round it here |
| `stitch N: dtheta is not a finite number:` | NaN, infinity, text or a boolean | Fix or remove it |
| `the dtheta of the loop that stitch N closes add to X turns, not to whole turns` | The angles round a loop do not add up, to within a tenth of a turn | Use one reference point per patch and signed angles |
| `eps is a chance from 0 to 1, not` | `--eps` is out of range | Fix it |
| `turn is +1 or -1, not` | From Python only | Give 1, -1 or None |
| `loopcert: ...` with another text | The file cannot be read, or is not JSON | Fix what the line names |

## How it works

1. Walk a spanning tree of each region and number the patches along it. Each other stitch closes one loop; its own count must equal the difference of the two numbers. All loops pass exactly when these do.
2. With angles, add up `dtheta` the same way, count the turns of each loop and subtract the turn.
3. Find lambda. Patches join a growing set one at a time, and for each the number of paths to the set that share no stitch is counted. The smallest count is the smallest cut, by the theorem of Menger. The search starts from the fewest stitches at any patch and stops at each patch once that many paths are found.
4. Find the bridges (Tarjan's method), take them out, and do step 3 for each block.

**Why the claim holds.** Take a region whose loops all pass. Its recorded differences then fit some numbering g. The right differences fit the right numbering f. A stitch is wrong exactly when g - f is not the same at its two ends. If any stitch is wrong, g - f takes more than one value. Take all patches with one of these values: every stitch that leaves this block is wrong, and removing those stitches splits the region. So at least lambda stitches are wrong. The limit is sharp: shift one side of a smallest cut by one sheet, and lambda wrong stitches pass every loop. Parallel stitches count one each. Where turns are counted from `dtheta`, the same holds only if every `dtheta` and `--turn` are right: a stitch whose `dtheta` is off by a whole turn and whose `k` is off by the matching sheet passes every loop, so one such stitch is enough. With `monodromy_removed` it holds only if that statement is true.

The rule itself is known, and the [loop rule page](../theorems/loop-rule.md) links a computer-checked proof for graphs without parallel stitches, and its sources. The proof here is by hand. No human expert has reviewed it.

**The bound of `--eps`.** Say that loops round the core are accounted for rightly, and that each stitch is wrong with the same chance eps, independently of the others. By the proof above, an error that passes every loop needs a cut whose stitches are all wrong. For one cut of c stitches that has the chance eps^c. It remains to count cuts.

*At most n^r cuts of a region of n patches have r lambda / 2 stitches or fewer, for whole r of 2 or more.* If r is n or more, there are only 2^(n-1) - 1 cuts in all. Otherwise pick a stitch at random, merge its two ends, drop stitches that now join a patch to itself, and repeat until r patches are left. With i patches left, each has at least lambda stitches, so at least i lambda / 2 stitches remain, and a step hits a given cut of this size with chance at most r / i. So the cut survives with a chance of at least 1 / C(n, r), where C(n, r) is the number of ways to choose r of n. Fewer than 2^(r-1) cuts survive any one run, so there are at most 2^(r-1) C(n, r) of them, which is at most n^r.

Put the cuts with j lambda or more but fewer than (j + 1) lambda stitches in class j. Class j holds at most n^(2(j+1)) cuts, each with a chance of at most eps^(j lambda). So the chance is at most the sum over j = 1, 2, ... of n^(2(j+1)) eps^(j lambda), which is n^2 x / (1 - x) with x = n^2 eps^lambda. For x of 1 or more it says nothing.

This is the chance, before the check, that a region holds an error that the loops miss. It is not the chance that a region that passed is wrong. Stitches made by one tool near one damaged place are not independent, so on a real scroll the number can be far too small.

The counting argument is by Karger. [Minimum cuts in near-linear time](https://arxiv.org/abs/cs/9812007), J. ACM 47(1), 2000, section 3, gives the order n^(2 alpha) for cuts of at most alpha times the smallest, and sharper counts (Lemma 3.2 and Theorem 3.3). These leave a constant or a factor 1 + O(1/n) open, so the count above is proved here with no open constant.

## Cost and time

Measured 2027-01-02 on a 4-core cloud container (Xeon at 2.30 GHz), Python 3.13: the whole command took 0.4 s for 2,000 patches and 6,000 stitches with lambda 6. `certify` alone took 0.02 to 0.03 s on five such graphs, 0.4 s on one ring of 2,000 patches, which is slow because every path is long, and 0.3 s for 20,000 patches and 60,000 stitches. Memory was not measured.

## For agents

- **Command:** `python -m kit.loopcert GRAPH.json --json`.
- **Parse:** `verdicts`, `patches_certified`, and per region `verdict`, `lambda`, `bridge_stitches` and `certified_blocks[].ids`.
- **Rerun:** Safe; it only reads the file.
- **Success:** Exit code 0 and `patches_certified` equal to `patches`.
- **Not a pass:** Exit code 0 with `NO-LOOPS` or `BRIDGED` regions: the bridges are unchecked. A pass with `--monodromy-removed` that nobody verified.
- **Go-ahead:** Nothing.
- **Never:** Say that sheet numbers are proven without "if fewer than lambda stitches are wrong and the angles, or the statement about the core, are right"; list one measurement twice; call a pass a reading.

## Tests

```bash
python -m unittest tests.test_loopcert -v
```

14 tests on made-up graphs, under a second: the searches under Checks and controls, rings round a core, several regions, number and text ids, a graph of 2,000 patches, bad input and the exit codes. No real stitch graph is among them.

## History

- 2027-01-02: first public release, prepared from commit `d86c626`.

## Related

- [Loop rule and wrong joins](../theorems/loop-rule.md): the known mathematics behind it, and its limits.
- [windconsistency](windconsistency.md): checks only that counts agree.
- [windchains](windchains.md): turns villa's relative-winding files into chains for windconsistency.
