#!/usr/bin/env python3
"""The self-label loop on PHerc. 1667's placed letter boxes (frozen preregistered test, 25 Nov 2026).

The method is selflabel-v1 (loop.py beside this file, imported unchanged). This file adds only what this scroll
needs:

  foldunits  the placed boxes with each box's `segment` field replaced by its fold unit "<segment>-c<column>" (the
             original kept as `map_segment`), so loop.py's folds alternate over the four edition columns instead of
             the two segments; nothing else in the box changes
  merge      join a second run's sham arm (run B) into run A's folder; the merge record is not ok when the two
             runs' round-0 reads disagree
  score      loop.score, then the merge gate and the reproduction of an earlier O5 read (reported only)

  python pherc1667.py foldunits --boxes BOXES.json --out boxes-folds.json
  python pherc1667.py merge --run-a RUN_A --run-b RUN_B
  python pherc1667.py score --run RUN_A --boxes boxes-folds.json --text text.json --out score.json
  python pherc1667.py prep|loop|table ...   (passed to loop.py unchanged)

Model output on published ink maps of a published text; not a reading.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO))

import loop  # noqa: E402
from kit import selflabel as S  # noqa: E402

JOBS_AGREE = 0.98          # Job B's round-0 argmax must agree with Job A's on at least this share of boxes
DEV_O5_ERROR = 0.4076      # O5's letter error on these 449 boxes in an earlier read, 24 Oct 2026
NOTE = loop.NOTE


def foldunits(boxes_p, out):
    boxes = loop.jload(boxes_p)
    new = dict(boxes)
    new["boxes"] = []
    for b in boxes["boxes"]:
        c = dict(b)
        c["map_segment"] = b["segment"]
        c["segment"] = f"{b['segment']}-c{int(b['column'])}"
        new["boxes"].append(c)
    # the note's text is kept byte for byte as frozen, so boxes-folds.json keeps its recorded sha256
    new["fold_note"] = ("segment holds the fold unit <segment>-c<column> (the preregistration's section 4); map_segment "
                        "holds the map the box was cut from")
    loop.jsave(new, out)
    units = sorted({b["segment"] for b in new["boxes"]})
    F = S.folds(S.lines(new))
    rec = {u: {"fold": F[u], "boxes": sum(b["segment"] == u for b in new["boxes"])} for u in units}
    loop.log("foldunits", rec)
    return rec


def merge(run_a, run_b):
    run_a, run_b = Path(run_a), Path(run_b)
    ra = S.raw_answers(loop.jload(run_a / "r0" / "read.json")["read"])
    rb = S.raw_answers(loop.jload(run_b / "r0" / "read.json")["read"])
    common = sorted(set(ra) & set(rb))
    agree = float(np.mean([ra[i] == rb[i] for i in common])) if common else 0.0
    if (run_a / "sham").exists():
        raise SystemExit("run A already holds a sham arm")
    same_lines = loop.jload(run_a / "lines.json")["digest"] == loop.jload(run_b / "lines.json")["digest"]
    rec = {"agree": round(agree, 4), "boxes": len(common), "need": JOBS_AGREE, "same_lines": same_lines,
           "ok": bool(agree >= JOBS_AGREE and same_lines)}
    loop.jsave(rec, run_a / "r0" / "jobs-agree.json")
    shutil.copytree(run_b / "sham", run_a / "sham")
    loop.log("merge", rec)
    return rec


def score(run, boxes_p, out, text_p):
    run = Path(run)
    res = loop.score(run, boxes_p, out, loop.ROUNDS, text_p, "socratos-kn", True, True)
    ja_p = run / "r0" / "jobs-agree.json"
    ja = loop.jload(ja_p) if ja_p.exists() else None
    res["gates"]["jobs_agree"] = ja
    res["gates"]["jobs_ok"] = bool(ja and ja["ok"] and ja["boxes"] >= (1 - loop.MAX_MISSING) * res["boxes"])
    if "rounds" in res:
        raw0 = res["rounds"]["lm"][0]["raw"]
        res["reported"] = {"raw_o5_error": round(1 - raw0, 4), "dev_o5_error_24oct": DEV_O5_ERROR,
                           "note": "reported only: the 24 Oct read used maplook.py, this one icdar_train.predict_folder"}
    if not res["gates"]["jobs_ok"] and res.get("verdict") != "VOID":
        res["verdict"] = "VOID"
        res["why"] = "the two Jobs' round-0 reads disagree, or the merge record is missing"
    res.pop("digest", None)
    res["digest"] = S.digest(res)
    loop.jsave(res, out)
    loop.log("verdict (1667)", res["verdict"])
    return res


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("prep", "loop", "table"):
        return loop.main(argv)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("foldunits")
    f.add_argument("--boxes", required=True)
    f.add_argument("--out", required=True)
    m = sub.add_parser("merge")
    m.add_argument("--run-a", required=True)
    m.add_argument("--run-b", required=True)
    s = sub.add_parser("score")
    s.add_argument("--run", required=True)
    s.add_argument("--boxes", required=True)
    s.add_argument("--text", required=True)
    s.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "foldunits":
        foldunits(a.boxes, a.out)
    elif a.cmd == "merge":
        merge(a.run_a, a.run_b)
    else:
        score(a.run, a.boxes, a.out, a.text)


if __name__ == "__main__":
    main()
