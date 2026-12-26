"""Spend one daily ZeroGPU window on a gradio Space's batched GPU blocks in one command.

  python3 scripts/zerogpu/spend.py --space USER/SPACE (--blocks BLOCKS.json | --grid Z0 Z1 N Y0 X0) --out RUN_DIR
                                 [--floor-s 150] [--max-batch 16] [--max-blocks N] [--est-s 16] [--rate-s 22]
                                 [--dry-run] [--upload REPO]

The Space must expose a /blocks endpoint whose /blocks call takes one JSON string, a list of block specs (dicts
z0, y0, x0, n and optional min_ct), and returns (zip path, meta json): the zip holds one file per block, and the
meta's "blocks" list has one entry per block with z0, y0, x0, n and status, and when the status is done its own
fields plus optional "file" (that block's file inside the zip), "skipped" and "nonfinite"; when it is not done,
"error". That is the shape our Space uses and the only one this script knows.

The block list comes from --blocks BLOCKS.json (a JSON list of those dicts, spent in file order) or from --grid
Z0 Z1 N Y0 X0 (a simple grid of n-sized blocks at corner Y0, X0, one every N slices in z from Z0 inclusive to
Z1 exclusive, all kept; the last block may run past Z1). The private original this was adapted from also screens
blocks by CT occupancy before spending, which needs the scan, and this public one does not: every block given is
spent.

It waits for the daily reset when the quota is under the floor (one sleep to the reset time plus a pad, never a
poll loop; it stops rather than wait when the reset time is unknown), then calls /blocks in batches sized to the
quota left: every block must fit above the floor at the learned rate (the --rate-s guess first, then what the
run itself measured), and ZeroGPU must admit the call, which it does only while about 1.5 times the ask (one
attach plus each block's --est-s estimate) is left. Every block is one ledger.jsonl row (z0, y0, x0, n, batch,
wall_s and quota_before plus the block's own meta fields); a failed batch writes one batch_error row and its
blocks stay to do; a rerun skips every block the ledger already covers, errored blocks included. A block that the
answer leaves out, or calls done without a whole file of its own in the zip, is lost: it is written in a "lost" row, sent once
more at the end, and after a second loss left for a rerun, and the run then does not end as complete. The run stops
at the floor, at the first quota refusal, after three failed batch calls in a row, or when the quota cannot be
read (None, never a guess). --upload REPO uploads the run folder to that dataset repo with huggingface_hub's
upload_folder; the private original refuses a bucket that is not private because ours must stay private, and
this public one checks nothing about the repo it is told to upload to, so the caller picks what may go where.

What it costs: the daily ZeroGPU window is free minutes (2,400 s on our PRO account), and past the daily quota
Hugging Face bills, so the floor stops the run first. --dry-run prints the plan from the block list alone and
exits before any network call: no Space call, no quota read, nothing uploaded.

Standard library at import; huggingface_hub and gradio_client (Python 3.10 or newer) only for a live run. Tests
use stand-ins; no live call is made by the tests. Whatever the Space computes is its own model output, never a
reading of anything.
"""
import argparse
import json
import os
import re
import shutil
import sys
import time
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

WINDOW_S = 2400.0          # our PRO account's daily ZeroGPU window, for the dry-run estimate only
ATTACH_S = 20.0            # one GPU attach per /blocks call, as our Space's duration estimate adds it
ADMIT = 1.5                # ZeroGPU admits a call only while about 1.5 times its ask is left
RATE_CAP_S = 120.0         # the learned per-block rate never rises past this
MAX_CALL_FAILS = 3         # stop after this many batch calls in a row fail
MAX_TRIES = 2              # a block whose result is lost is sent this many times in one run
RESET_PAD_S = 90.0         # wake this long past the reset time, so the quota is really refreshed
DEFAULT_MIN_CT = 0.02      # a block spec with no min_ct is sent with this
QUOTA_TEXT = re.compile(r"exceeded your .{0,40}quota|gpu quota|zerogpu quota|quota exceeded|quota exhausted", re.I)
SPACE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")


def hf_token():
    """HF token for the Space client: HF_TOKEN if set, else the stored token file. Error if neither exists."""
    tok = (os.environ.get("HF_TOKEN") or "").strip()
    if tok:
        return tok
    p = Path("~/.cache/huggingface/token").expanduser()
    if p.is_file():
        return p.read_text().strip()
    raise RuntimeError("no Hugging Face token: set HF_TOKEN or store one in ~/.cache/huggingface/token")


def _http_quota(api):
    """The quota from the Hub's REST endpoint, for huggingface_hub before 2.0 (no get_zero_gpu_quota). Same
    fields as the library's ZeroGpuQuota; None on any failure."""
    import urllib.request
    token = getattr(api, "token", None) or os.environ.get("HF_TOKEN")
    if not token:
        try:
            from huggingface_hub import get_token
            token = get_token()
        except Exception:
            token = None
    if not token:
        return None
    req = urllib.request.Request(f"{str(api.endpoint).rstrip('/')}/api/spaces/zero-gpu/quota",
                                 headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read())
        return SimpleNamespace(base=d.get("base"), remaining=d.get("current"), resets_at=d.get("resetsAt"))
    except Exception:
        return None


def read_quota(api):
    """{base, remaining, resets_at (datetime or None)} or None when this token or huggingface_hub cannot tell.
    The same two ways our private queue reads it: the library's get_zero_gpu_quota when huggingface_hub has it
    (2.0 and newer), else the Hub's REST endpoint. None on any failure; never a guess."""
    fn = getattr(api, "get_zero_gpu_quota", None)
    if fn is None and getattr(api, "endpoint", None):
        fn = lambda: _http_quota(api)  # noqa: E731
    if fn is None:
        return None
    try:
        q = fn()
    except Exception:
        return None
    left = getattr(q, "remaining", None)
    if left is None:
        return None
    resets = getattr(q, "resets_at", None)
    if isinstance(resets, str):
        try:
            resets = datetime.fromisoformat(resets.replace("Z", "+00:00"))
        except ValueError:
            resets = None
    return {"base": getattr(q, "base", None), "remaining": float(left), "resets_at": resets}


DEFAULT_READ_QUOTA = read_quota


def size_batch(remaining_s, floor_s, rate_s, todo, max_batch, est_s, attach_s=ATTACH_S, admit=ADMIT):
    """How many blocks one /blocks call should carry: every block must fit above the floor at the learned
    rate, ZeroGPU must admit the call (it starts one only while about 1.5 times its ask is left, the ask being
    one attach plus each block's estimate), and the plan and the batch cap bound it. 0 when not even one
    block fits."""
    by_quota = int((remaining_s - floor_s) // rate_s) if rate_s > 0 else 0
    by_admit = int((remaining_s / admit - attach_s) // est_s) if est_s > 0 else 0
    return max(0, min(by_quota, by_admit, todo, max_batch))


def wait_for_reset(quota, floor_s, *, say=print, sleep=time.sleep, now=None, pad_s=RESET_PAD_S):
    """One sleep until the daily reset plus pad, never a poll loop. Returns the seconds slept, or None when
    the reset time is unknown, in which case the caller stops rather than spend blind."""
    resets = quota.get("resets_at")
    if resets is None:
        say(f"quota {float(quota['remaining']):.0f} s is under the {floor_s:g} s floor and the reset time is "
            "unknown; stopping instead of waiting")
        return None
    now = now or datetime.now(timezone.utc)
    wait_s = (resets - now).total_seconds() + pad_s
    if wait_s <= 0:
        say(f"quota {float(quota['remaining']):.0f} s is under the {floor_s:g} s floor; the reset {resets} "
            "is already past")
        return 0.0
    say(f"quota {float(quota['remaining']):.0f} s is under the {floor_s:g} s floor; sleeping "
        f"{wait_s / 3600:.2f} h until the reset {resets}")
    sleep(max(0.0, wait_s))
    return wait_s


def wake_space(api, space, say=print):
    """Start the Space if it is not already running, so the first /blocks call does not wait on a cold boot."""
    try:
        rt = api.get_space_runtime(space)
        if getattr(rt, "stage", "") == "RUNNING":
            say(f"{space} is already running; no restart")
            return
    except Exception:
        pass
    api.restart_space(repo_id=space)
    say(f"{space} restarting; it boots while the quota is read")


def grid_blocks(z0, z1, n, y0, x0):
    """The --grid block list: n-sized blocks at corner (y0, x0), one every n slices in z from z0 (inclusive)
    to z1 (exclusive), all kept; the last block may run past z1. No CT screen here: the private original drops
    blocks by CT occupancy first, which needs the scan, and this public one keeps every position."""
    if z1 <= z0:
        raise ValueError(f"empty z range {z0} to {z1}")
    if n < 1:
        raise ValueError(f"block side {n} is at least 1")
    return [{"z0": k, "y0": y0, "x0": x0, "n": n} for k in range(z0, z1, n)]


def done_keys(led):
    """(z0, y0, x0, n) of every block the ledger already covers, so a rerun skips it, errored blocks included.
    A batch-error row has no z0 and is ignored."""
    done = set()
    if os.path.exists(led):
        with open(led) as fh:
            for line in fh:
                d = json.loads(line)
                if "z0" in d:
                    done.add((d["z0"], d["y0"], d["x0"], d["n"]))
    return done


def block_key(b):
    """(z0, y0, x0, n) of a block spec or of the Space's answer about it."""
    return b["z0"], b["y0"], b["x0"], b["n"]


def file_owners(led):
    """({file name: block key} of the blocks a ledger calls done with a file, the blocks whose name a later one took)."""
    owners, taken = {}, []
    if os.path.exists(led):
        with open(led) as fh:
            rows = [json.loads(line) for line in fh]
        for d in rows:
            if "z0" in d and isinstance(d.get("file"), str) and d["file"]:
                if owners.get(d["file"], block_key(d)) != block_key(d):
                    taken.append(owners[d["file"]])
                owners[d["file"]] = block_key(d)
    return owners, taken


def read_answers(meta_text):
    """{block key: its entry} of the Space's meta json. An entry that names no block is left out, and of two entries for
    one block a done one is kept. Raises when the text holds no list of blocks."""
    answers = {}
    entries = json.loads(meta_text)["blocks"]
    if not isinstance(entries, list):
        raise ValueError("the answer's blocks are no list")
    for st in entries:
        try:
            key = block_key(st)
            if key not in answers or (st.get("status") == "done" and answers[key].get("status") != "done"):
                answers[key] = st
        except (AttributeError, KeyError, TypeError):
            continue
    return answers


def save_files(zfile, answers, blocks_dir, owners):
    """Save the file of every done block. Returns ({block key: name in blocks_dir}, OSError or None): a block whose file
    is not in the zip, is damaged or is named by two blocks is not in the dict. `owners` ({name: block key}) holds the
    names taken by earlier blocks and is updated; a name taken by another block gets the block's place in front."""
    names, saved = {}, {}
    for key, st in answers.items():
        if st.get("status") == "done" and isinstance(st.get("file"), str) and st["file"]:
            names.setdefault(st["file"], []).append(key)
    if not names:
        return saved, None
    try:
        zf = zipfile.ZipFile(zfile)
    except (zipfile.BadZipFile, OSError, TypeError, AttributeError):        # no zip, or none that can be read
        return saved, None
    with zf:
        for member, keys in names.items():
            name = re.split(r"[/\\]", member)[-1]
            if len(keys) > 1 or name in ("", ".", ".."):
                continue
            if owners.get(name, keys[0]) != keys[0]:
                name = "z{}_y{}_x{}_n{}_".format(*keys[0]) + name
            part = Path(blocks_dir) / (name + ".part")
            try:
                data = zf.open(member)
            except (KeyError, zipfile.BadZipFile, NotImplementedError, RuntimeError):
                continue
            try:
                with data as src, open(part, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                os.replace(part, Path(blocks_dir) / name)
            except (zipfile.BadZipFile, zlib.error, EOFError):       # this file is damaged; the others may be whole
                part.unlink(missing_ok=True)
                continue
            except OSError as e:
                return saved, e
            saved[keys[0]] = name
            owners[name] = keys[0]
    return saved, None


def spend_window(jobs, run_dir, *, floor_s, max_batch, rate_s, est_s, api=None, client=None,
                 attach_s=ATTACH_S, admit=ADMIT, read_quota=None, say=print):
    """Call /blocks in batches sized to the quota left until the list is done, the floor is reached, the quota
    becomes unreadable or the calls keep failing. One ledger.jsonl row per block (plus the block's own meta
    fields), one row per failed batch and one "lost" row per batch with blocks that came back without a result.
    Returns the summary dict."""
    read_quota = read_quota or DEFAULT_READ_QUOTA
    blocks_dir = Path(run_dir) / "blocks"
    blocks_dir.mkdir(parents=True, exist_ok=True)
    led = Path(run_dir) / "ledger.jsonl"
    done = done_keys(str(led))
    owners, taken = file_owners(str(led))
    gone = taken + [key for name, key in owners.items() if not (blocks_dir / name).is_file()]
    if gone:
        say(f"{len(gone)} blocks are done in {led} but {blocks_dir} does not hold their files, first {gone[0]}; if you did "
            "not move them, delete their rows to compute them again")
    todo, tries = [], {}
    for b in jobs:
        if block_key(b) not in done and block_key(b) not in tries:          # a block listed twice is sent once
            todo.append(b)
            tries[block_key(b)] = 0
    summary = {"planned": len(jobs), "todo": len(todo), "done": 0, "air": 0, "error": 0, "lost": 0, "batches": 0,
               "quota_spent_s": 0.0, "quota_left_s": None, "rate_s": float(rate_s), "stopped": None}
    fails = 0

    def learn(before, n, raise_only=False):
        """The quota seconds used since `before`, or None; counts them, and sets the rate from `n` blocks."""
        q2 = read_quota(api)
        if q2 is None:
            return None
        used = max(0.0, before - float(q2["remaining"]))
        summary["quota_left_s"] = round(float(q2["remaining"]), 1)
        summary["quota_spent_s"] = round(summary["quota_spent_s"] + used, 1)
        rate = min(RATE_CAP_S, max(est_s, used / n))
        summary["rate_s"] = max(summary["rate_s"], rate) if raise_only else rate
        return used

    while todo:
        q = read_quota(api)
        if q is None:
            summary["stopped"] = ("quota unreadable (the token needs Billing: read billing usage); "
                                  "not calling, past the free minutes Hugging Face bills")
            break
        remaining = float(q["remaining"])
        summary["quota_left_s"] = round(remaining, 1)
        if remaining < floor_s:
            summary["stopped"] = f"floor {floor_s:g} s reached with {remaining:.0f} s left"
            break
        k = size_batch(remaining, floor_s, summary["rate_s"], len(todo), max_batch, est_s, attach_s, admit)
        if k <= 0:
            summary["stopped"] = (f"no block fits: {remaining:.0f} s left, rate {summary['rate_s']:.1f} s "
                                  f"per block above the {floor_s:g} s floor")
            break
        batch, todo = todo[:k], todo[k:]
        specs = json.dumps([{"z0": b["z0"], "y0": b["y0"], "x0": b["x0"], "n": b["n"],
                             "min_ct": b.get("min_ct", DEFAULT_MIN_CT)} for b in batch])
        t0 = time.time()
        try:
            zpath, meta_text = client.predict(specs, api_name="/blocks")
            answers = read_answers(meta_text)
            zfile = zpath["path"] if isinstance(zpath, dict) else zpath
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"[:400]
            with open(led, "a") as fh:
                fh.write(json.dumps({"batch_error": msg, "n_blocks": len(batch),
                                     "blocks": [block_key(b) for b in batch],
                                     "quota_before": remaining}) + "\n")
            todo = batch + todo          # no result was kept, so its blocks stay to do
            learn(remaining, len(batch), raise_only=True)
            fails += 1
            if QUOTA_TEXT.search(msg):
                summary["stopped"] = f"quota refusal: {msg[:200]}"
                break
            if fails >= MAX_CALL_FAILS:
                summary["stopped"] = f"{fails} batch calls in a row failed; last: {msg[:200]}"
                break
            say(f"batch of {len(batch)} failed ({msg[:160]}); continuing")
            continue
        fails = 0
        wall = round(time.time() - t0, 1)
        saved, disk = save_files(zfile, answers, blocks_dir, owners)
        summary["batches"] += 1
        lost = []
        for b in batch:
            st = answers.get(block_key(b))
            tries[block_key(b)] += 1
            if st is None or (st.get("status") == "done" and st.get("file") and block_key(b) not in saved):
                lost.append(b)
                continue
            rec = {"z0": st["z0"], "y0": st["y0"], "x0": st["x0"], "n": st["n"], "batch": len(batch),
                   "wall_s": wall, "quota_before": remaining}
            if st.get("status") == "done":
                rec.update({kk: vv for kk, vv in st.items() if kk != "status"})
                if st.get("file"):
                    rec["file"] = saved[block_key(b)]
                if st.get("skipped"):
                    summary["air"] += 1
                else:
                    summary["done"] += 1
            else:
                rec["error"] = str(st.get("error") or "error")[:300]
                summary["error"] += 1
                say("error block", (st["z0"], st["y0"], st["x0"], st["n"]), rec["error"][:160])
            with open(led, "a") as fh:
                fh.write(json.dumps(rec) + "\n")
        if lost:
            again = [b for b in lost if tries[block_key(b)] < MAX_TRIES]
            todo += again
            summary["lost"] += len(lost) - len(again)
            with open(led, "a") as fh:
                fh.write(json.dumps({"lost": [block_key(b) for b in lost], "again": len(again), "batch": len(batch),
                                     "wall_s": wall, "quota_before": remaining}) + "\n")
            say(f"{len(lost)} blocks came back without a result, first {block_key(lost[0])}; {len(again)} go again")
        ran = sum(1 for st in answers.values() if st.get("status") == "done" and not st.get("skipped"))
        used = learn(remaining, ran or len(batch), raise_only=not ran)     # empty blocks say nothing of a full one
        say(f"batch {summary['batches']}: {len(batch)} blocks, {ran} run, wall {wall} s, quota used "
            f"{used if used is None else round(used, 1)} s, left {summary['quota_left_s']} s, "
            f"rate {summary['rate_s']:.1f} s per block, {len(todo)} to go")
        if disk is not None:                                  # more calls would lose their results too
            summary["lost"] += sum(1 for b in lost if tries[block_key(b)] < MAX_TRIES)
            summary["stopped"] = f"a file cannot be saved: {disk}"
            break
    if summary["lost"] and not summary["stopped"]:
        summary["stopped"] = f"{summary['lost']} blocks have no result after {MAX_TRIES} tries; a rerun sends them again"
    return summary


def upload_run(run_dir, run_name=None, *, api=None, repo, prefix="jobs/zerogpu-spend", say=print):
    """The run folder to the dataset repo REPO under jobs/zerogpu-spend/<run name>, with huggingface_hub's
    upload_folder; REPO must already exist. The private original refuses a bucket that is not private because
    ours must stay private; this public one checks nothing about the repo it is given. Returns the path in
    the repo."""
    if api is None:
        from huggingface_hub import HfApi
        api = HfApi(token=hf_token())
    run_name = run_name or Path(run_dir).name
    path_in_repo = f"{prefix}/{run_name}"
    commit = api.upload_folder(repo_id=repo, repo_type="dataset", folder_path=str(run_dir),
                                path_in_repo=path_in_repo, commit_message=f"zerogpu window spend {run_name}")
    say(f"uploaded {run_dir} to {repo}/{path_in_repo} at {getattr(commit, 'oid', '')[:12]}")
    return path_in_repo


def handoff_text(summary, space, run_name, floor_s):
    """One paragraph to paste into a log or a handoff: what ran, what it cost, where it stopped."""
    return (f"{summary['planned']} blocks on {space}, run {run_name}: {summary['done']} done, "
            f"{summary['air']} air-skipped, {summary['error']} errored, {summary['lost']} without a result, "
            f"{summary['quota_spent_s']:.0f} s of ZeroGPU across {summary['batches']} batched /blocks calls, "
            f"{summary.get('quota_left_s')} s left at floor {floor_s:g} s; stopped: "
            f"{summary['stopped'] or 'block list complete'}. Whatever the Space computed is its own model "
            f"output, never a reading of anything.")


def dry_run(args, jobs, window_s=WINDOW_S, say=print):
    """Print the plan from the block list alone (no Space call, no quota read, nothing uploaded) and return 0."""
    cap = f" (--max-blocks {args.max_blocks} kept the first {len(jobs)})" if args.max_blocks is not None else ""
    say(f"dry run: {args.space}, {len(jobs)} blocks, floor {args.floor_s:g} s, batch cap {args.max_batch}{cap}")
    if jobs:
        say(f"  z0 {jobs[0]['z0']} to {jobs[-1]['z0']}, n {jobs[0]['n']} in the first block, spent in list order")
    spendable = max(1.0, window_s - args.floor_s)
    say(f"  estimate: {len(jobs) * args.rate_s:.0f} quota s at the assumed {args.rate_s:g} s per block "
        f"(--rate-s; the run learns its own), about {len(jobs) * args.rate_s / spendable:.1f} windows of "
        f"{window_s:g} s above the floor")
    say("dry run exits here: no Space call, no quota read, nothing uploaded")
    return 0


def _blocks_arg(text):
    """The --blocks file, parsed and checked here so a bad one exits with one clear message before anything
    runs."""
    try:
        data = json.loads(Path(text).read_text())
    except OSError:
        raise argparse.ArgumentTypeError(f"cannot read {text}")
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"{text} is not valid JSON: {e}")
    if not isinstance(data, list):
        raise argparse.ArgumentTypeError(f"{text}: a JSON list of block dicts")
    for i, b in enumerate(data):
        if not isinstance(b, dict):
            raise argparse.ArgumentTypeError(f"{text}: block {i} needs int z0, y0, x0 and n")
        if any(not isinstance(b.get(k), int) or isinstance(b.get(k), bool) for k in ("z0", "y0", "x0", "n")):
            raise argparse.ArgumentTypeError(f"{text}: block {i} needs int z0, y0, x0 and n")
        if isinstance(b.get("min_ct"), bool) or ("min_ct" in b and not isinstance(b["min_ct"], (int, float))):
            raise argparse.ArgumentTypeError(f"{text}: block {i}: min_ct is a number")
    return data


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Spend one daily ZeroGPU window on a gradio Space's batched GPU blocks.",
                                epilog=__doc__.splitlines()[0] if __doc__ else None)
    p.add_argument("--space", required=True, metavar="USER/SPACE",
                   help="the gradio Space to spend the window on; it must expose a /blocks endpoint that takes a "
                        "JSON list of block specs and returns (zip path, meta json)")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--blocks", metavar="BLOCKS.json", type=_blocks_arg,
                   help="a JSON file holding a list of block dicts (z0, y0, x0, n and optional min_ct), spent in "
                        "file order")
    g.add_argument("--grid", nargs=5, type=int, metavar=("Z0", "Z1", "N", "Y0", "X0"),
                   help="a simple grid: n-sized blocks at corner (Y0, X0), one every N slices in z from Z0 "
                        "inclusive to Z1 exclusive, all kept; no CT screen")
    p.add_argument("--out", required=True, metavar="RUN_DIR",
                   help="run folder: blocks/, ledger.jsonl and summary.json")
    p.add_argument("--floor-s", type=float, default=150.0,
                   help="stop when the ZeroGPU quota left falls under this many seconds (default 150)")
    p.add_argument("--max-batch", type=int, default=16,
                   help="blocks per /blocks call; the Space caps a call too (default 16)")
    p.add_argument("--max-blocks", type=int, default=None,
                   help="spend at most this many blocks, in list order")
    p.add_argument("--est-s", type=float, default=16.0,
                   help="GPU seconds one block is assumed to ask, for the admit check (default 16, what a 736 "
                        "voxel block of ours asks)")
    p.add_argument("--rate-s", type=float, default=22.0,
                   help="quota seconds one block is assumed to cost until the run measures its own (default 22, "
                        "what our blocks measured on 26 Nov 2026)")
    p.add_argument("--dry-run", action="store_true",
                   help="print the plan and exit before any network call")
    p.add_argument("--upload", default=None, metavar="REPO",
                   help="upload the run folder to this existing dataset repo after the run (default: nothing "
                        "leaves the machine)")
    args = p.parse_args(argv)
    if not SPACE_RE.fullmatch(args.space):
        p.error("--space is USER/SPACE, a gradio Space id such as YOURNAME/YOURSPACE")
    if args.grid is not None:
        z0, z1, n, y0, x0 = args.grid
        if not 0 <= z0 < z1:
            p.error("--grid needs 0 <= Z0 < Z1 (Z0 inclusive, Z1 exclusive)")
        if n < 1:
            p.error("--grid needs N at least 1")
        if y0 < 0 or x0 < 0:
            p.error("--grid needs Y0 and X0 at least 0")
    if args.max_blocks is not None and args.max_blocks < 1:
        p.error("--max-blocks is at least 1")
    if args.floor_s < 0:
        p.error("--floor-s is not negative")
    if args.max_batch < 1:
        p.error("--max-batch is at least 1")
    if args.est_s <= 0:
        p.error("--est-s is positive")
    if args.rate_s <= 0:
        p.error("--rate-s is positive")
    return args


def main(argv=None):
    if sys.stdout.isatty():                   # the styled terminal, when this runs from a checkout that has kit
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
            from kit import termstyle
            termstyle.script()
        except Exception:
            pass
    args = parse_args(argv)
    jobs = list(args.blocks) if args.blocks is not None else grid_blocks(*args.grid)
    if args.max_blocks is not None:
        jobs = jobs[:args.max_blocks]
    if args.dry_run:
        return dry_run(args, jobs)
    run_dir = Path(args.out)
    run_dir.mkdir(parents=True, exist_ok=True)
    say = print
    if not jobs:
        say("no blocks to spend; nothing to do")
        return 0
    from gradio_client import Client
    from huggingface_hub import HfApi
    tok = hf_token()
    api = HfApi(token=tok)
    wake_space(api, space=args.space, say=say)
    q = read_quota(api)
    if q is not None and float(q["remaining"]) < args.floor_s:
        slept = wait_for_reset(q, args.floor_s, say=say)
        if slept is None:
            return 1
        q = read_quota(api)
    if q is None:
        say("stop: the ZeroGPU quota cannot be read (the token needs Billing: read billing usage)")
        return 1
    if float(q["remaining"]) < args.floor_s:
        say(f"stop: quota {float(q['remaining']):.0f} s is still under the {args.floor_s:g} s floor after the "
            "reset wait")
        return 1
    client = Client(args.space, token=tok, verbose=False)
    summary = spend_window(jobs, run_dir, floor_s=args.floor_s, max_batch=args.max_batch,
                           rate_s=args.rate_s, est_s=args.est_s, api=api, client=client, say=say)
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True, default=str) + "\n")
    if args.upload:
        bucket_path = upload_run(run_dir, api=api, repo=args.upload, say=say)
        say(f"run folder is in {args.upload} at {bucket_path}")
    say(handoff_text(summary, args.space, run_dir.name, args.floor_s))
    return 0


if __name__ == "__main__":
    sys.exit(main())
