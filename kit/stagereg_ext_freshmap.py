"""The stage registry's freshmap source (kit/stagereg.py loads every kit/stagereg_ext_*.py): kit freshmap as the
option of a new `freshmap` stage, where a scroll's predicted papyrus lies away from every surface already listed, so
trace planning can call it by name.

kit/freshmap.py and docs/tools/freshmap.md: geometry and the public m7 prediction only. Not a default in any
workflow. Standard library only."""

WORKFLOWS = ("cli",)
STAGE_LINE = ("where a scroll's predicted papyrus lies away from every listed surface (fresh), by band, sector and "
              "ring, with ranked targets and a fresh share per mesh")


def _register():
    from . import stagereg
    stagereg.STAGES.setdefault("freshmap", STAGE_LINE)


_register()


def rows():
    return [{"stage": "freshmap", "name": "freshmap", "origin": "ours",
             "by": "kit freshmap: papyrus voxels of the m7 prediction classed read, traced, boxed or fresh by exact "
                   "distance to the listed meshes (20 level-0 voxels), area from exposed faces; targets are the bins "
                   "with the most thick fresh area",
             "licence": "Apache-2.0", "compute": "cpu", "maturity": "experimental",
             "why": "synthetic sheet, distance, box and query tests pass; its area is an estimate, and its fresh "
                    "share is only as complete as the list of surfaces it is given",
             "reach": "docs/tools/freshmap.md",
             "use": {"cli": {"command": ["python3", "-m", "kit.freshmap", "build"]}},
             "source": "kit/stagereg_ext_freshmap.py"}], {}
