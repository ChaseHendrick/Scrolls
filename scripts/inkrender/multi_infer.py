"""Run several villa flat-inference jobs in one process, so torch and villa are imported once.

    multi_infer.py JOBS.json

JOBS.json is a list of {"argv": [...], "moves": [[from, to], ...]}: argv is the argument list for
`python -m vesuvius.ink_detection.inference.infer`, moves the finished maps to put in place (a reverse map first),
done as soon as that job ends, so a later failure or a stopped container keeps every map already made. Checkpoints
load through safe_infer.py's weights-only loader (importing it installs the patch). Jobs run in order; a failed
job is reported and the rest still run; the exit code is 1 if any job failed.
"""
import json
from pathlib import Path
import sys
import traceback

import safe_infer  # noqa: F401  (installs the weights-only checkpoint loader)
from vesuvius.ink_detection.inference import infer


def run(jobs, main=None):
    main = main or infer.main
    failed = []
    for i, job in enumerate(jobs, 1):
        argv = [str(a) for a in job["argv"]]
        print(f"+ job {i}/{len(jobs)}: infer {' '.join(argv)}", flush=True)
        try:
            rc = main(argv)
        except Exception:  # noqa: BLE001 (villa raises on a bad input): report it and go on
            traceback.print_exc()
            rc = 1
        if rc:
            print(f"FAILED job {i}/{len(jobs)}: exit {rc}", flush=True)
            failed.append(i)
            continue
        for src, dst in job["moves"]:
            Path(dst).parent.mkdir(parents=True, exist_ok=True)
            Path(src).replace(dst)
    return failed


def main(path):
    return 1 if run(json.loads(open(path).read())) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
