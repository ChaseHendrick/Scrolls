"""The stage registry's label-downsampling source (kit/stagereg.py loads every kit/stagereg_ext_*.py): the stage
`labelgrid`, how a training label map is shrunk to a coarser grid (villa's label pyramid levels, nnU-Net deep
supervision, ink labels moved from 2.4 to 9.6 um), with a module of the source repository's methods as its options. Strided sampling
is the default, as villa's create_label_zarrs and kit's write_villa_label_zarr do now; MatchDown and MatchDown-P are
opt-in. The stage line is added to kit.stagereg.STAGES at import, as kit/apcouple.py does for its stages, so that
kit/stagereg.py itself stays unchanged. Standard library only."""

WORKFLOWS = ("cli",)
STAGE = "labelgrid"
STAGE_LINE = ("how a training label map is shrunk to a coarser grid (label pyramid levels, deep supervision, "
              "2.4 to 9.6 um label moves)")

_ROWS = {
    "strided": ("team", "lbl[::f] per axis: villa's create_label_zarrs 'nearest' label pyramid, which kit "
                "denselabels and kit labelxfer reproduce in write_villa_label_zarr (also StarDist's grid target)",
                "default", "what villa and our label writers do now"),
    "nearest-exact": ("published", "the pixel at i*f + f//2 per axis: PyTorch nearest-exact, as nnU-Net v2 "
                      "resamples its deep-supervision targets", "experimental",
                      "a baseline for comparison; no training result here"),
    "majority": ("published", "the most frequent label per cell (lowest label on ties), as connectomics label "
                 "pyramids pool", "experimental", "a baseline for comparison; no training result here"),
    "max": ("published", "the largest label per cell (any ink, for binary ink)", "experimental",
            "a baseline for comparison; it merges neighbouring strokes; no training result here"),
    "matchdown": ("published", "MatchDown (Zhang, Ou and Choi, arXiv 2610.39880, 29 Oct 2026; no code released), "
                  "our reference implementation in a module of the source repository: the most regions any one-region-per-cell target "
                  "keeps, with a certificate of the unavoidable losses", "experimental",
                  "label-level guarantees checked by a test of the source repository; no training comparison here yet "
                  "(a note of the source repository)"),
    "matchdown-p": ("published", "MatchDown-P: MatchDown with four priority tiers, so it keeps every scored region "
                    "it can and every scored region of at least one cell's area (a module of the source repository)", "experimental",
                    "label-level guarantees checked by a test of the source repository; no training comparison here yet "
                    "(a note of the source repository)"),
}


def register_stage():
    from . import stagereg
    stagereg.STAGES.setdefault(STAGE, STAGE_LINE)


register_stage()


def rows():
    out = []
    for name, (origin, by, maturity, why) in _ROWS.items():
        out.append({"stage": STAGE, "name": name, "origin": origin, "by": by, "kind": "classical",
                    "licence": "this repository", "needs": ["numpy", "scipy"] if name.startswith("matchdown")
                    else ["numpy"], "compute": "cpu", "dims": "2d,3d",
                    "maturity": "validated" if maturity == "default" else maturity, "why": why,
                    "use": {"cli": {"command": ["python", "-m", "kit", "matchdown", "build", "--method", name]}},
                    "source": "kit/stagereg_ext_labelgrid.py"})
    return out, {"cli": {STAGE: "strided"}}
