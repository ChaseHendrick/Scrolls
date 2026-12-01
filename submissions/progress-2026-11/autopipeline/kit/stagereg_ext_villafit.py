"""The stage registry's villa rebase source (kit/stagereg.py loads every kit/stagereg_ext_*.py): opt-in options for
"a villa-based surface method" (Chase, 13 Nov 2026), the villa rebase lane of the cross-scroll mesh and winding work.

- spiral `villa-main-20261113`: our arm A spiral fit at the newer villa pin of kit villapin (villa main 14d4e725),
  selectable for plans and checks only until its input route exists (kit villapin fit_route).
- spiral `villa-0332-recipe`: the same pin with kit villapin's `pherc0332-m6` profile (villa #2509's patch weights
  and inner track exclusion).
- trace `villa-sheet-tracer-pieces`: villa PR #2508's sheet tracer with --piece-points (kit villastage trace-argv).
- winding `villa-fiber-min-flow`: villa PR #2216's integer winding solver (kit villastage minflow); `winding` is a
  stage of its own, added to kit.stagereg.STAGES at import as a module of the source repository adds its stages.

None is a default: a workflow uses one only when it is named (`--use STAGE=NAME`), and each says why it is
experimental. Standard library only; it imports neither villa nor kit.villapin."""

WORKFLOWS = ("cli",)
STAGE_LINES = {
    "winding": "integer winding labels solved over a graph of traced pieces (fibers or sheet patches) before they "
               "supervise or label a fit",
}
MAC = "a script of the source repository"
LICENCE = "MIT (villa's root LICENSE, read 13 Nov 2026; called from a checkout, not copied)"

_ROWS = (
    ("spiral", "villa-main-20261113", "villa's spiral fit at villa main 14d4e725 (13 Nov 2026) with our arm A "
     "settings, through kit villapin", "gpu",
     "selectable for plans only: a fit at this pin needs a Metal patch rebase (both of ours fail to apply), a fit "
     "input manifest and a schema 21 object store, which no runner of ours builds yet (kit villapin show "
     "main-20261113)", ["python3", MAC, "plan", "--villa-pin", "main-20261113"]),
    ("spiral", "villa-0332-recipe", "villa's spiral fit with villa #2509's PHerc0332 recipe (patch name and core "
     "weights, inner track exclusion; kit villapin profile pherc0332-m6)", "gpu",
     "no satisfaction, area or winding count is published for villa's PHerc0332 fit; its keys act only on patches "
     "and tracks, which arm A leaves off, and its radii are PHerc0332's (kit villapin check reports both)",
     ["python3", MAC, "plan", "--villa-pin", "main-20261113", "--profile", "pherc0332-m6"]),
    ("trace", "villa-sheet-tracer-pieces", "villa PR #2508 (damsolanke, head eb0c58b7, not merged): the sheet "
     "tracer tracing a long seed row in overlapping --piece-points pieces", "gpu",
     "the author's held-out PHerc0139 coverage 0.433 to 0.626 (Community report, PR text); not run or scored here",
     ["python3", "-m", "kit", "villastage", "trace-argv"]),
    ("winding", "villa-fiber-min-flow", "villa PR #2216 (hendrikschilling, head 4c71714b, not merged): "
     "fiber_min_flow.solve, integer winding labels from a capacitated minimum-cost circulation with an optimality "
     "certificate", "cpu",
     "solves a graph exactly as given; no graph of our pieces has been built or scored with it, and it was not run "
     "in the cloud container (running villa code there was refused)",
     ["python3", "-m", "kit", "villastage", "minflow"]),
)


def register_stages():
    from . import stagereg
    for st, line in STAGE_LINES.items():
        stagereg.STAGES.setdefault(st, line)


register_stages()


def rows():
    out = []
    for stage, name, by, compute, why, cmd in _ROWS:
        out.append({"stage": stage, "name": name, "origin": "community", "by": by, "licence": LICENCE,
                    "compute": compute, "maturity": "experimental", "why": why,
                    "reach": "a note of the source repository, a note of the source repository",
                    "use": {"cli": {"command": list(cmd)}}, "source": "kit/stagereg_ext_villafit.py"})
    return out, {}
