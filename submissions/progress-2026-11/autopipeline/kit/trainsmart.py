"""Smarter training runs: stop on a dev plateau or overfit, cool the learning rate down before stopping, keep the
best checkpoint, average weights, sample hard examples, guard reserved test data, and write down what each run learned.

Chase, 26 Oct 2026 00:03 UTC: "make my trainings smarter". Our trainers (Lasagnetta, the inkx 3D ink arms, the 2.5D
readers, the letter readers, the surface heads, the simulated-contact nets) each ran a fixed step budget, or a
hand-rolled early stop of their own; this module is one shared set of rules they can all call.

  python -m kit trainsmart replay PROGRESS.jsonl [--metric M] [--mode max|min] [--patience N] [--min-delta D] [--json]
  python -m kit trainsmart audit PATH ... [--metric M] [--grid] [--json]         many runs: steps saved, dev given up
  python -m kit trainsmart learn RUN_DIR [--metric M] [--family F] [--journal FILE] [--no-journal] [--json]
  python -m kit trainsmart advise --family F [--journal FILE] [--json]           what past runs say about the next one
  python -m kit trainsmart guard --line LINE [--train IDS] [--dev IDS] [--test IDS] [--plan PLAN.json] [--json]
  python -m kit trainsmart reserved [--line LINE] [--json]
  python -m kit trainsmart stop RUN [--reason TEXT] [--now] [--clear] | --local OUT | --list   stop a run any time

In a trainer (torch only for EMA and the checkpoint averages; everything else is standard library):

  from kit import trainsmart as ts
  ts.guard_or_exit("lasagna", train=train_ids, dev=dev_ids)          # refuses reserved test data before any fetch
  smart = ts.Smart(out, metric="peak_f1", total_steps=a.steps, eval_every=a.eval_every)
  sched = LambdaLR(opt, lambda s: base(s) * smart.lr_factor(s))       # 1.0 until a cooldown starts
  ema = ts.EMA(net, decay=0.999)                                      # optional; ema.update(net) after opt.step()
  ...  if step % a.eval_every == 0 or smart.eval_due(step):
           v = smart.after_eval(step, dev, train=fit, save_best=lambda: torch.save(net.state_dict(), out / "best.pt"))
           if v["stop"]: break
  smart.finish()                                                      # OUT/learned.json
  # resume: step0 = ts.load_resume(out / "resume.pt", smart, net=net, opt=opt, sched=sched)  (0 when none)
  #         ts.save_resume(out / "resume.pt", step, smart, net=net, opt=opt, sched=sched) at each evaluation

progress.jsonl is kit hfsweep's format: one JSON line per dev evaluation, {"step": N, "dev": {METRIC: value}},
optionally "train" (the same metrics on training crops), "loss" (a number or a dict with "total") and "dev_ema"
(the EMA weights' dev scores). Smart.after_eval appends its verdict to each line it writes under "smart".

The rules (Watch). A dev value improves when it beats the best so far by more than min_delta. After patience
evaluations in a row without an improvement the run has plateaued: Smart starts a cooldown (the learning rate
factor falls linearly to 0 over cooldown_steps, by default a tenth of the planned steps), scores dev once more at
its end and stops; without a cooldown it stops at once. Overfit: dev more than min_delta under its best for
overfit_evals evaluations in a row while the train metric (when logged) kept improving; it stops at once, since a
lower learning rate does not undo memorization. Diverged: a non-finite dev value or loss stops at once. Nothing
stops before min_evals evaluations. The best checkpoint is kept in every case, so the stop never costs the best
dev score seen. Why a cooldown and not a plain stop: a fixed cosine schedule takes much of its last gain in the
small learning rates at its end, and warmup-stable-decay schedules recover that gain from a short decay at any
stopping point (Sourced fact: Hu et al. 2024, https://arxiv.org/abs/2404.06395; Haegele et al. 2024,
https://arxiv.org/abs/2405.18392). Whether it holds for our trainers is measured on dev, not assumed:
a note of the source repository.

Leak guard. a note of the source repository lists data held for a test, by line (ink, lasagna, surface, tracing,
letters, or "*" for every line) and state: "reserved" data must not be trained on, tuned on or used for dev in
that line; "spent" data (a test already run) may be trained on or used for dev, but never again as a test. The
one exception is the never-read list (11 Nov 2026): PHerc0139 w030, w035, w039, w040 and w041 to w059 are refused in
train and dev on every line, whatever state their entries are in and whatever lines they list, since spent is
accounting and does not lift Chase's 28 Oct rule. The
guard also reads a note of the source repository (AutoPipeline's one-time set: its ink labels and hand-corrected windings,
so the ink and tracing lines). A unit is a scroll
("PHerc0139") or a scroll and segment ("PHerc0139/w030"); a whole-scroll id in training touches every segment of
that scroll. Spent tests stay spent (a note of the source repository lists the freezes); the registry is the training
side of the same rule, and kit testsites (27 Oct 2026) its test side: a new test checks its sites against it before
the freeze. An entry may name a region, a box in one scan's voxels, instead of segments; the guard refuses a
region only to whole-scroll training (or to the segments the entry lists), since it cannot see regions. Scrolls are
matched through canonical_scroll (4 Nov 2026), so Scroll1 meets PHercParis4 and PHerc841 meets PHerc0841. Since 3 Nov
2026, guard --purpose dev --method NAME --method-frozen REF lets spent data stand as a dev test, disclosed, under kit testsites'
method-level spending rule (the entry records spent_by, the method predates every read on the line, never-list and
live-freeze data excluded, the reuse logged); --purpose claim, the default, keeps "a spent test stays spent".

Stop whenever you want, pause and resume. `kit trainsmart stop RUN` writes the private bucket key
control/stop/RUN.json; every Smart looks there about once a minute (StopSwitch, under the names RUN from KIT_RUN,
which the kit hfjobs progress wrapper sets to the Job's run name, and a sweep's SWEEP_RUN and SWEEP_RUN/SWEEP_CONFIG),
and at a local OUT/STOP file on every step. Once asked, eval_due() turns true, the trainer scores dev, after_eval()
says stop, and the trainer's own end of run (save, upload, exit) follows, so the best checkpoint is kept and
uploaded. A request older than the run is ignored. With signals=True the first Ctrl-C does the same for a local run.
save_resume() and load_resume() write and read a resume point (step, Smart's state, model, optimizer, scheduler,
EMA), so a stopped or crashed run can continue from where it was: a pause is a stop plus a resume point.

Run journal. `learn` writes RUN_DIR/learned.json (the best step and value, the final value, where the run went
flat, whether it overfit, what the rules would have done, plain advice) and appends one line to the journal
(a note of the source repository), so the next run of the same family starts from what the last ones learned
(`advise`). A dev score is a selection number, not a held-out result; nothing here reads or scores a test set.
"""

import argparse
import contextlib
import functools
import json
import math
import os
import random
import re
import signal
import statistics
import sys
import tempfile
import threading
import time
import unicodedata
import warnings
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESERVED = ROOT / "kit" / "data" / "train-reserved.json"
AP_RESERVED = ROOT / "kit" / "data" / "autopipe-reserved.json"
JOURNAL = ROOT / "docs" / "training" / "journal.jsonl"
LINES = ("ink", "lasagna", "surface", "tracing", "letters", "*")
STATES = ("reserved", "no-train", "spent")
DRAFT_DAYS = 5
LOWER_IS_BETTER = re.compile(r"loss|deg|err|dist|rmse|mae|wasted|_s$|seconds|(?:^|_)[cw]er(?:_|$)", re.I)
FAMILIES = ROOT / "kit" / "data" / "trainsmart-families.json"
TUNE_MAX_GIVEN_UP = 0.005   # tune: no past run of the family may lose more dev than this at its replayed stop
TUNE_MIN_RUNS = 4           # tune: fewer past curves than this keep the defaults
EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 3, 2

# Defaults chosen on the replay of past Lasagnetta dev curves (a note of the source repository)
DEFAULTS = {"patience": 2, "min_delta": 0.002, "min_evals": 3, "overfit_evals": 2, "cooldown_frac": 0.1}
STOP_PREFIX = "control/stop"   # bucket keys control/stop/RUN.json: a request to stop RUN (kit trainsmart stop)
STOP_FILE = "STOP"             # or a file OUT/STOP next to a local run
STOP_EVERY_S = 60              # how often a running trainer looks at the bucket


class TrainSmartError(Exception):
    pass


def now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_mode(metric):
    """'min' for a metric whose name says lower is better (loss, degrees, error, distance), else 'max'."""
    return "min" if LOWER_IS_BETTER.search(metric or "") else "max"


def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _value(d, metric):
    if isinstance(d, dict):
        return d.get(metric)
    return d


def _loss_value(loss):
    if isinstance(loss, dict):
        loss = loss.get("total", next(iter(loss.values()), None) if loss else None)
    return loss


# ---------------------------------------------------------------- the rules


class Watch:
    """Decides, after each dev evaluation, whether a run should go on, cool down or stop; standard library only."""

    def __init__(self, metric, mode=None, patience=DEFAULTS["patience"], min_delta=DEFAULTS["min_delta"],
                 min_evals=DEFAULTS["min_evals"], overfit_evals=DEFAULTS["overfit_evals"], cooldown=True):
        if patience < 1 or overfit_evals < 1 or min_evals < 1 or min_delta < 0:
            raise TrainSmartError("patience, overfit_evals and min_evals must be at least 1, min_delta at least 0")
        self.metric, self.mode = metric, mode or default_mode(metric)
        if self.mode not in ("max", "min"):
            raise TrainSmartError(f"mode must be max or min, not {self.mode!r}")
        self.patience, self.min_delta, self.min_evals = patience, min_delta, min_evals
        self.overfit_evals, self.cooldown = overfit_evals, cooldown
        self.history = []          # (step, dev value, train value, loss)
        self.best = None
        self.best_step = None
        self.since_best = 0
        self.below = 0             # evaluations in a row under best - min_delta with train still improving
        self.cooling = False       # a cooldown was asked for and has not ended
        self.cool_until = None     # the step the cooldown ends at (set by Smart; None: at the next evaluation)
        self.cooled = False
        self.stopped = None

    STATE = ("history", "best", "best_step", "since_best", "below", "cooling", "cool_until", "cooled", "stopped")

    def state_dict(self):
        return {k: getattr(self, k) for k in self.STATE}

    def load_state_dict(self, d):
        for k in self.STATE:
            if k in d:
                setattr(self, k, [tuple(h) for h in d[k]] if k == "history" else d[k])
        if self.stopped and str(self.stopped).startswith("stopped on request"):
            self.stopped = None

    def better(self, a, b, margin=0.0):
        """a beats b by more than margin in the metric's direction."""
        return a > b + margin if self.mode == "max" else a < b - margin

    def update(self, step, dev, train=None, loss=None):
        v, t, lo = _value(dev, self.metric), _value(train, self.metric), _loss_value(loss)
        if v is None and isinstance(dev, dict):
            raise TrainSmartError(f"dev has no {self.metric!r}: {sorted(dev)}")
        prev_train = next((h[2] for h in reversed(self.history) if finite(h[2])), None)
        self.history.append((step, v, t, lo))
        out = {"step": step, "metric": self.metric, "value": v, "action": "continue", "stop": False, "reason": ""}
        bad = not finite(v) or (lo is not None and not finite(lo))
        improved = False
        if not bad:
            improved = self.best is None or self.better(v, self.best, self.min_delta)
            if self.best is None or self.better(v, self.best):
                self.best, self.best_step = v, step
            if improved:
                self.since_best, self.below = 0, 0
            else:
                self.since_best += 1
                under = self.better(self.best, v, self.min_delta)
                train_up = finite(t) and finite(prev_train) and self.better(t, prev_train)
                self.below = self.below + 1 if under and train_up else 0
        out["improved"] = improved
        if self.stopped:
            return self._out(out, "stop", self.stopped)
        if bad:
            self.stopped = "diverged: non-finite " + ("dev" if not finite(v) else "loss")
            return self._out(out, "stop", self.stopped)
        n = len(self.history)
        if self.cooling:
            if self.cool_until is not None and step < self.cool_until:
                return self._out(out, "continue", f"cooling down until step {self.cool_until}")
            self.cooling, self.cooled = False, True
            self.stopped = f"cooldown done: best {self._fmt(self.best)} at step {self.best_step}"
            return self._out(out, "stop", self.stopped)
        if n < self.min_evals:
            return self._out(out, "continue", f"warm-up ({n} of {self.min_evals} evaluations)")
        if self.below >= self.overfit_evals:
            self.stopped = (f"overfit: dev under its best {self._fmt(self.best)} (step {self.best_step}) for "
                            f"{self.below} evaluations while train kept improving")
            return self._out(out, "stop", self.stopped)
        if self.since_best >= self.patience:
            why = f"plateau: no gain over {self.min_delta} for {self.since_best} evaluations"
            if self.cooldown and not self.cooled:
                self.cooling, self.cool_until = True, None
                return self._out(out, "cooldown", why + "; cooling the learning rate down, then one last dev score")
            self.stopped = why
            return self._out(out, "stop", why)
        return self._out(out, "continue", "improving" if improved else f"flat for {self.since_best}")

    def _fmt(self, v):
        return f"{v:.4g}" if finite(v) else str(v)

    def _out(self, out, action, reason):
        out.update(action=action, stop=action == "stop", reason=reason, best=self.best, best_step=self.best_step,
                   since_best=self.since_best)
        return out


# ---------------------------------------------------------------- stop whenever you want, pause and resume


def _parse_utc(text):
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def run_names(run=None, environ=None):
    """The names a stop request can use for this process: the run given, else KIT_RUN (set by the kit hfjobs progress
    wrapper to the Job's run name), and a sweep's SWEEP_RUN and SWEEP_RUN/SWEEP_CONFIG."""
    env = os.environ if environ is None else environ
    names = [run or env.get("KIT_RUN")]
    if env.get("SWEEP_RUN"):
        names += [env["SWEEP_RUN"]] + ([f"{env['SWEEP_RUN']}/{env['SWEEP_CONFIG']}"] if env.get("SWEEP_CONFIG") else [])
    out = []
    for n in names:
        if n and n not in out:
            out.append(n)
    return out


def stop_key(name):
    if not name or not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]*(/[A-Za-z0-9][A-Za-z0-9_.-]*)?$", name):
        raise TrainSmartError(f"run name {name!r}: letters, digits, '.', '_' and '-' (RUN or RUN/CONFIG)")
    return f"{STOP_PREFIX}/{name}.json"


class StopSwitch:
    """A run's stop button. check() returns the reason once someone asked the run to stop, else None. It looks at a
    local file OUT/STOP (any text: the reason) on every call, and at most every `every_s` seconds at the private
    bucket key control/stop/NAME.json for each of the run's names (`kit trainsmart stop RUN` writes it). A request
    older than the switch itself is ignored, so a relaunched run is not stopped by last time's request. With
    signals=True, the first Ctrl-C (SIGINT) asks for a stop too and a second one interrupts as usual. A failed bucket
    read never stops or breaks training: it is said once and retried at the next interval."""

    def __init__(self, out=None, run=None, every_s=STOP_EVERY_S, bucket=None, api=None, signals=False,
                 clock=time.time, say=print, environ=None):
        self.local = Path(out) / STOP_FILE if out else None
        self.names = run_names(run, environ)
        self.every_s, self.bucket, self.api, self.clock, self.say = every_s, bucket, api, clock, say
        self.since = clock()
        self.last = None
        self.reason = None
        self.warned = False
        if signals and threading.current_thread() is threading.main_thread():
            try:
                self._prev = signal.signal(signal.SIGINT, self._on_sigint)
            except (ValueError, OSError):
                pass

    def _on_sigint(self, signum, frame):
        if self.reason:
            signal.signal(signal.SIGINT, getattr(self, "_prev", signal.default_int_handler) or signal.default_int_handler)
            raise KeyboardInterrupt
        self.reason = "Ctrl-C (press again to interrupt at once)"
        if self.say:
            self.say("trainsmart: stop requested by Ctrl-C; finishing with a last dev score and the best checkpoint")

    def request(self, reason):
        self.reason = self.reason or reason

    def check(self):
        if self.reason:
            return self.reason
        if self.local is not None and self.local.is_file():
            try:
                text = self.local.read_text().strip()
            except OSError:
                text = ""
            self.reason = f"{self.local} ({text or 'no reason given'})"
            return self.reason
        now = self.clock()
        if self.names and (self.last is None or now - self.last >= self.every_s):
            self.last = now
            self._check_bucket()
        return self.reason

    def _check_bucket(self):
        try:
            if self.api is None:
                from huggingface_hub import HfApi
                self.api = HfApi()
            bid = self.bucket or os.environ.get("SCROLLS_HF_BUCKET") or ""
            with tempfile.TemporaryDirectory() as d, warnings.catch_warnings():
                warnings.simplefilter("ignore")      # "not found in bucket ... Skipping" once a minute otherwise
                pairs = [(stop_key(n), str(Path(d) / f"{i}.json")) for i, n in enumerate(self.names)]
                self.api.download_bucket_files(bid, files=pairs, raise_on_missing_files=False)
                for (key, local), name in zip(pairs, self.names):
                    if not Path(local).is_file():
                        continue
                    try:
                        req = json.loads(Path(local).read_text())
                    except ValueError:
                        req = {}
                    at = _parse_utc(req.get("at"))
                    if at is not None and at < self.since:
                        continue        # last time's request, before this run started
                    self.reason = f"kit trainsmart stop {name} ({req.get('reason') or 'no reason given'})"
                    return
        except Exception as exc:        # no token, no huggingface_hub, the Hub down: keep training
            if not self.warned and self.say:
                self.say(f"trainsmart: cannot read stop requests from the bucket ({type(exc).__name__}: {exc}); "
                         f"OUT/{STOP_FILE} and Ctrl-C still work")
            self.warned = True


def request_stop(run, reason="", bucket=None, api=None, out=None, clear=False):
    """Ask a run to stop (or, with clear, withdraw the request): the bucket key control/stop/RUN.json, or with out a
    local OUT/STOP file. Returns where it was written or removed."""
    if out is not None:
        f = Path(out) / STOP_FILE
        if clear:
            f.unlink(missing_ok=True)
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text((reason or "kit trainsmart stop") + "\n")
        return str(f)
    key = stop_key(run)
    if api is None:
        from huggingface_hub import HfApi
        from huggingface_hub.utils import disable_progress_bars
        disable_progress_bars()
        api = HfApi()
    bid = bucket or os.environ.get("SCROLLS_HF_BUCKET") or ""
    if clear:
        api.batch_bucket_files(bid, delete=[key])
    else:
        body = json.dumps({"run": run, "reason": reason, "at": now_utc()}).encode()
        api.batch_bucket_files(bid, add=[(body, key)])
    return f"hf://buckets/{bid}/{key}"


def cancel_jobs(run, api=None):
    """Cancel the run's live HF Jobs now (those labelled run=RUN, as kit hfjobs, hfbatch and hfsweep label them, and
    RUN-smoke); for trainers that do not use Smart. Returns the Job ids cancelled."""
    if api is None:
        from huggingface_hub import HfApi
        api = HfApi()
    label = re.sub(r"[^A-Za-z0-9_-]", "-", str(run))[:63]      # kit.hfledger.label_value
    done = []
    for lab in (label, f"{label}-smoke"[:63]):
        for j in api.list_jobs(labels={"run": lab}):
            stage = str(getattr(getattr(j, "status", None), "stage", "")).upper()
            if stage in ("RUNNING", "SCHEDULING") and j.id not in done:
                api.cancel_job(job_id=j.id)
                done.append(j.id)
    return done


def save_resume(path, step, smart=None, **objects):
    """A resume point: the step, Smart's state and each object's state_dict() (model, optimizer, scheduler, EMA, a
    data sampler...), written atomically with torch.save. load_resume puts them back."""
    import torch
    path = Path(path)
    state = {"step": step, "smart": smart.state_dict() if smart is not None else None, "saved": now_utc(),
             "objects": {k: v.state_dict() for k, v in objects.items()}}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    torch.save(state, tmp)
    os.replace(tmp, path)
    return path


def load_resume(path, smart=None, map_location="cpu", **objects):
    """The step to continue from (0 when there is no resume point), after loading each object's and Smart's state.
    A stop on request does not carry over: the resumed run goes on."""
    path = Path(path)
    if not path.is_file():
        return 0
    import torch
    state = torch.load(path, map_location=map_location, weights_only=False)
    missing = sorted(set(objects) - set(state["objects"]))
    if missing:
        raise TrainSmartError(f"{path}: no saved state for {', '.join(missing)}")
    for k, v in objects.items():
        v.load_state_dict(state["objects"][k])
    if smart is not None and state.get("smart"):
        smart.load_state_dict(state["smart"])
    return int(state["step"])


# ---------------------------------------------------------------- the trainer-facing object


class Smart:
    """One object a trainer calls: lr_factor(step) for the schedule, eval_due(step), after_eval(...) and finish()."""

    def __init__(self, out, metric, mode=None, total_steps=None, eval_every=None, patience=None,
                 min_delta=None, min_evals=None, overfit_evals=None, cooldown_frac=None,
                 cooldown_steps=None, enabled=True, family=None, say=print, run=None, stop=True, signals=False):
        # a rule left as None takes the family's tuned value (a note of the source repository), else the default
        r = rules_for(family)
        patience = r["patience"] if patience is None else patience
        min_delta = r["min_delta"] if min_delta is None else min_delta
        min_evals = r["min_evals"] if min_evals is None else min_evals
        overfit_evals = r["overfit_evals"] if overfit_evals is None else overfit_evals
        cooldown_frac = r["cooldown_frac"] if cooldown_frac is None else cooldown_frac
        self.rules = {"patience": patience, "min_delta": min_delta, "min_evals": min_evals,
                      "overfit_evals": overfit_evals, "cooldown_frac": cooldown_frac,
                      "from": r.get("from", "defaults")}
        self.out = Path(out) if out else None
        self.enabled = enabled
        self.total = total_steps
        self.eval_every = eval_every
        steps = cooldown_steps
        if steps is None and cooldown_frac and total_steps:
            steps = max(1, int(round(cooldown_frac * total_steps)))
        if steps and eval_every:
            steps = max(steps, eval_every // 2)
        self.cooldown_steps = steps or 0
        self.watch = Watch(metric, mode, patience, min_delta, min_evals, overfit_evals, cooldown=bool(steps))
        self.family = family
        self.say = say
        self.cool_from = None      # step at which the cooldown started
        self.cool_to = None
        self.would_stop_at = None  # the first step the rules said stop (also in shadow mode, enabled=False)
        self.ema = {}              # step: the EMA weights' dev value, when the trainer passes one
        self.verdicts = []
        self.started = now_utc()
        self.switch = (stop if isinstance(stop, StopSwitch) else
                       StopSwitch(out, run, say=say, signals=signals) if stop else None)

    def stop_requested(self):
        """The reason someone asked this run to stop (kit trainsmart stop, OUT/STOP, Ctrl-C with signals=True), or None."""
        return self.switch.check() if self.switch is not None else None

    STATE = ("cool_from", "cool_to", "would_stop_at", "started")

    def state_dict(self):
        d = {k: getattr(self, k) for k in self.STATE}
        d.update(watch=self.watch.state_dict(), ema={str(k): v for k, v in self.ema.items()})
        return d

    def load_state_dict(self, d):
        for k in self.STATE:
            if k in d:
                setattr(self, k, d[k])
        self.watch.load_state_dict(d.get("watch", {}))
        self.ema = {int(k): v for k, v in d.get("ema", {}).items()}

    def lr_factor(self, step):
        """1.0, except during a cooldown: falls linearly from 1 at its start to 0 at its end (and stays 0)."""
        if self.cool_from is None:
            return 1.0
        span = max(1, self.cool_to - self.cool_from)
        return max(0.0, 1.0 - (step - self.cool_from) / span)

    def eval_due(self, step):
        """True at the step where a cooldown ends, and as soon as someone asked the run to stop: the trainer scores dev
        there whatever its own cadence, and after_eval then says stop."""
        return (self.cool_to is not None and step == self.cool_to) or bool(self.stop_requested())

    def after_eval(self, step, dev, train=None, loss=None, save_best=None, dev_ema=None):
        """The verdict for this evaluation; calls save_best() when the dev value is the best so far. dev_ema (the EMA
        weights' scores, optional) is only recorded for learned.json; the rules watch dev."""
        v = self.watch.update(step, dev, train, loss)
        if dev_ema is not None:
            self.ema[step] = _value(dev_ema, self.watch.metric)
        if save_best is not None and v.get("best_step") == step and finite(v.get("value")):
            save_best()
        if v["action"] == "cooldown":
            end = step + self.cooldown_steps
            if self.total:
                end = min(end, self.total)
            if end <= step:
                v = dict(v, action="stop", stop=True, reason=v["reason"] + " (no steps left to cool down)")
                self.watch.stopped = v["reason"]
            else:
                self.watch.cool_until = end
                if self.enabled:
                    self.cool_from, self.cool_to = step, end
                v["cooldown_to"] = end
        if v["stop"] and self.would_stop_at is None:
            self.would_stop_at = step
        if not self.enabled:
            v = dict(v, action="continue", stop=False, would=v["action"], reason="shadow (trainsmart off): " + v["reason"])
        asked = self.stop_requested()
        if asked:                       # a person's request wins over the rules, in shadow mode too
            why = f"stopped on request: {asked}; best {self.watch._fmt(self.watch.best)} at step {self.watch.best_step}"
            v = dict(v, action="stop", stop=True, reason=why, requested=True)
            self.watch.stopped = self.watch.stopped or why
        self.verdicts.append(v)
        if self.say:
            self.say(f"trainsmart at {step}: {v['action']} ({v['reason']})")
        return v

    def progress_line(self, step, dev, verdict, **extra):
        """A progress.jsonl line (kit hfsweep's format) with this verdict under 'smart'."""
        line = {"step": step, "dev": dev}
        line.update(extra)
        line["smart"] = {k: verdict.get(k) for k in ("action", "reason", "best", "best_step")}
        return line

    def summary(self):
        w = self.watch
        rows = [{"step": s, "dev": {w.metric: v}, **({"train": {w.metric: t}} if t is not None else {}),
                 **({"dev_ema": {w.metric: self.ema[s]}} if s in self.ema else {})}
                for s, v, t, _ in w.history]
        res = learned(rows, w.metric, w.mode, patience=w.patience, min_delta=w.min_delta, min_evals=w.min_evals,
                      overfit_evals=w.overfit_evals, total_steps=self.total, cooldown_steps=self.cooldown_steps)
        res.update(trainsmart={"enabled": self.enabled, "stopped": w.stopped, "would_stop_at": self.would_stop_at,
                               "stop_requested": self.switch.reason if self.switch is not None else None,
                               "cooldown": [self.cool_from, self.cool_to], "cooldown_steps": self.cooldown_steps,
                               "started": self.started, "finished": now_utc(), "family": self.family,
                               "planned_steps": self.total, "rules": self.rules})
        return res

    def finish(self, write=True):
        res = self.summary()
        if write and self.out:
            self.out.mkdir(parents=True, exist_ok=True)
            (self.out / "learned.json").write_text(json.dumps(res, indent=1) + "\n")
        return res


# ---------------------------------------------------------------- weight averages (torch)


class EMA:
    """An exponential moving average of a module's weights (Polyak averaging); evaluate it with `with ema.swapped(net):`.
    Float tensors are averaged in float32, integer buffers copied. warmup uses decay min(decay, (1 + n) / (10 + n))
    so the average is not dominated by the random start."""

    def __init__(self, net, decay=0.999, warmup=True):
        import torch
        self.torch = torch
        self.decay, self.warmup, self.n = decay, warmup, 0
        with torch.no_grad():
            self.shadow = {k: (v.detach().float().clone() if v.is_floating_point() else v.detach().clone())
                           for k, v in net.state_dict().items()}

    def current_decay(self):
        return min(self.decay, (1 + self.n) / (10 + self.n)) if self.warmup else self.decay

    def update(self, net):
        torch = self.torch
        with torch.no_grad():
            d = self.current_decay()
            for k, v in net.state_dict().items():
                s = self.shadow[k]
                if v.is_floating_point():
                    s.mul_(d).add_(v.detach().float(), alpha=1.0 - d)
                else:
                    s.copy_(v)
        self.n += 1

    def state_dict(self, like=None):
        """The averaged weights, in the dtypes of `like` (a module or state dict) when given."""
        ref = like.state_dict() if hasattr(like, "state_dict") else like
        if ref is None:
            return {k: v.clone() for k, v in self.shadow.items()}
        return {k: self.shadow[k].to(dtype=ref[k].dtype).clone() for k in ref}

    @contextlib.contextmanager
    def swapped(self, net):
        """Load the averaged weights into net for the block, then put the trained weights back."""
        torch = self.torch
        with torch.no_grad():
            keep = {k: v.detach().clone() for k, v in net.state_dict().items()}
            net.load_state_dict(self.state_dict(keep))
        try:
            yield net
        finally:
            with torch.no_grad():
                net.load_state_dict(keep)


def average_state_dicts(states):
    """The uniform average of state dicts with the same keys (a checkpoint soup): float tensors averaged in float32
    and cast back, others taken from the first."""
    states = list(states)
    if not states:
        raise TrainSmartError("no state dicts to average")
    keys = list(states[0])
    for s in states[1:]:
        if list(s) != keys:
            raise TrainSmartError("state dicts differ in keys")
    out = {}
    for k in keys:
        v0 = states[0][k]
        if hasattr(v0, "is_floating_point") and v0.is_floating_point():
            acc = v0.detach().float().clone()
            for s in states[1:]:
                acc += s[k].detach().float()
            out[k] = (acc / len(states)).to(dtype=v0.dtype)
        else:
            out[k] = v0
    return out


# ---------------------------------------------------------------- hard examples and curriculum


class HardMiner:
    """Sampling weights from each example's running loss: (loss / mean) ** power, clipped to [lo, hi] (Lasagnetta's
    --mine rule, a script of the source repository mining_weights, generalized). power can ramp from 0 (uniform) over the
    first `ramp` fraction of training, a curriculum from easy-and-uniform to hard-weighted. Unseen examples weigh 1."""

    def __init__(self, n, power=1.0, lo=0.25, hi=4.0, momentum=0.9, ramp=0.0, seed=0):
        if n < 1 or lo <= 0 or hi < lo:
            raise TrainSmartError("n must be at least 1 and 0 < lo <= hi")
        self.n, self.power, self.lo, self.hi, self.momentum, self.ramp = n, power, lo, hi, momentum, ramp
        self.loss = [None] * n
        self.rng = random.Random(seed)

    def observe(self, idx, losses):
        for i, v in zip(idx, losses):
            if finite(v):
                old = self.loss[i]
                self.loss[i] = v if old is None else self.momentum * old + (1 - self.momentum) * v

    def power_at(self, progress):
        if self.ramp <= 0:
            return self.power
        return self.power * min(1.0, max(0.0, progress) / self.ramp)

    def weights(self, progress=1.0):
        p = self.power_at(progress)
        seen = [v for v in self.loss if v is not None]
        m = sum(seen) / len(seen) if seen else 0.0
        if p == 0 or m <= 0:
            return [1.0] * self.n
        return [1.0 if v is None else min(self.hi, max(self.lo, (v / m) ** p)) for v in self.loss]

    def sample(self, k, progress=1.0):
        return self.rng.choices(range(self.n), self.weights(progress), k=k)


# ---------------------------------------------------------------- reading runs


def read_progress(path):
    """The dev evaluations of one run, in step order: dicts with step, dev and the optional train, loss, dev_ema."""
    rows = []
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and "step" in rec and isinstance(rec.get("dev"), dict):
            rows.append(rec)
    rows.sort(key=lambda r: r["step"])
    return rows


def pick_metric(rows, metric=None):
    if metric:
        return metric
    for r in rows:
        if r.get("dev"):
            return next(iter(r["dev"]))
    raise TrainSmartError("no dev metric in the progress file")


def replay(rows, metric, mode=None, total_steps=None, cooldown_steps=None, **rules):
    """What Watch would have done on a finished run's curve: the stop step (plus the cooldown's steps), the best value
    reached by then, the run's overall best, the share of steps saved and the dev value given up (overall best minus
    best by the stop). Under the run's own fixed schedule, so the dev given up is a pessimistic bound for a run whose
    learning rate would have cooled down at the stop."""
    if not rows:
        raise TrainSmartError("no evaluations to replay")
    mode = mode or default_mode(metric)
    last = rows[-1]["step"]
    total = total_steps or last
    cool = cooldown_steps if cooldown_steps is not None else int(round(rules.pop("cooldown_frac",
                                                                              DEFAULTS["cooldown_frac"]) * total))
    rules.pop("cooldown_frac", None)
    w = Watch(metric, mode, cooldown=bool(cool), **rules)
    stop_at, reason, action_at = None, "ran to the end", None
    for r in rows:
        v = w.update(r["step"], r["dev"], r.get("train"), r.get("loss"))
        if v["action"] == "cooldown" and action_at is None:
            action_at = r["step"]
            stop_at = min(total, r["step"] + cool)
            reason = v["reason"]
            break
        if v["stop"]:
            stop_at, reason = r["step"], v["reason"]
            break
    vals = [(r["step"], _value(r["dev"], metric)) for r in rows]
    ok = [(s, x) for s, x in vals if finite(x)]
    if not ok:
        return {"metric": metric, "mode": mode, "evals": len(rows), "stop_step": vals[0][0], "reason": "no finite dev"}
    pick = max if mode == "max" else min
    best_step, best = pick(ok, key=lambda t: t[1])
    end = stop_at if stop_at is not None else last
    upto = [(s, x) for s, x in ok if s <= end]
    kept_step, kept = pick(upto, key=lambda t: t[1]) if upto else (None, None)
    used = end
    given_up = (best - kept) if mode == "max" else (kept - best)
    return {"metric": metric, "mode": mode, "evals": len(rows), "last_step": last, "stop_step": end,
            "cooldown_from": action_at, "reason": reason, "best": best, "best_step": best_step,
            "kept": kept, "kept_step": kept_step, "final": ok[-1][1],
            "steps_saved_frac": round(1.0 - used / last, 4) if last else 0.0,
            "given_up": round(given_up, 6), "stopped": stop_at is not None,
            "stopped_early": stop_at is not None and end < last}


def learned(rows, metric=None, mode=None, total_steps=None, cooldown_steps=None, **rules):
    """What one run learned, from its dev curve: best and final, where it went flat, whether it overfit, EMA against
    raw weights when both were logged, what the rules would have done, and plain advice for the next run."""
    if not rows:
        raise TrainSmartError("no evaluations")
    metric = pick_metric(rows, metric)
    mode = mode or default_mode(metric)
    sign = 1 if mode == "max" else -1
    min_delta = rules.get("min_delta", DEFAULTS["min_delta"])
    pts = [(r["step"], _value(r["dev"], metric), _value(r.get("train") or {}, metric)) for r in rows]
    good = [(s, v, t) for s, v, t in pts if finite(v)]
    out = {"metric": metric, "mode": mode, "evals": len(rows), "first_step": pts[0][0], "last_step": pts[-1][0]}
    if not good:
        out["advice"] = ["no finite dev value: the run diverged or never scored; fix it before spending more steps"]
        return out
    best_step, best, best_train = max(good, key=lambda p: sign * p[1])
    fs, fv, _ = good[-1]
    out.update(best={"step": best_step, "value": best}, final={"step": fs, "value": fv},
               final_minus_best=round(fv - best, 6), best_at_frac=round(best_step / pts[-1][0], 4) if pts[-1][0] else 1.0,
               first={"step": good[0][0], "value": good[0][1]})
    # flat from: the first step after which no later evaluation beat the best so far by more than min_delta
    flat, run_best = good[0][0], good[0][1]
    for s, v, _ in good[1:]:
        if sign * (v - run_best) > min_delta:
            flat = s
        if sign * (v - run_best) > 0:
            run_best = v
    out["flat_from"] = flat
    out["flat_frac"] = round(flat / pts[-1][0], 4) if pts[-1][0] else 1.0
    out["gain_after_flat"] = round(sign * (best - max((v for s, v, _ in good if s <= flat), key=lambda x: sign * x)), 6)
    if finite(best_train):
        out["train_minus_dev_at_best"] = round(sign * (best_train - best), 6)
    # overfit: dev falls more than min_delta under its best while train rises, at two or more evaluations after best
    after = [(s, v, t) for s, v, t in good if s > best_step]
    over = [s for s, v, t in after if sign * (best - v) > min_delta and finite(t) and finite(best_train)
            and sign * (t - best_train) > 0]
    out["overfit_from"] = over[0] if len(over) >= 2 else None
    emas = [(r["step"], _value(r.get("dev_ema") or {}, metric)) for r in rows]
    emas = [(s, v) for s, v in emas if finite(v)]
    if emas:
        raw = {s: v for s, v, _ in good}
        diffs = [sign * (v - raw[s]) for s, v in emas if s in raw]
        e_step, e_best = max(emas, key=lambda p: sign * p[1])
        out["ema"] = {"best": {"step": e_step, "value": e_best}, "best_minus_raw_best": round(sign * (e_best - best), 6),
                      "mean_gain_per_eval": round(sum(diffs) / len(diffs), 6) if diffs else None,
                      "evals_ahead": sum(d > 0 for d in diffs), "evals": len(diffs)}
    rp = replay(rows, metric, mode, total_steps=total_steps, cooldown_steps=cooldown_steps, **rules)
    out["replay"] = rp
    advice = []
    if sign * (best - fv) > min_delta:
        advice.append(f"the final checkpoint is {abs(fv - best):.4g} under the best ({best:.4g} at step {best_step}): "
                      "keep the best checkpoint (Smart's save_best), not the last")
    if out["flat_frac"] < 0.6 and out["gain_after_flat"] <= min_delta:
        advice.append(f"dev went flat at step {flat} ({out['flat_frac']:.0%} of the run) and gained "
                      f"{out['gain_after_flat']:.4g} after: plan about {int(math.ceil(flat * 1.25 / 1000.0)) * 1000} "
                      "steps plus a cooldown, or let Smart stop it")
    if out["overfit_from"] is not None:
        advice.append(f"overfit from step {out['overfit_from']}: more data or augmentation, or stop at the best")
    if "train_minus_dev_at_best" in out and out["train_minus_dev_at_best"] < min_delta and best_step == pts[-1][0]:
        advice.append("train is no better than dev and still rising at the end: underfit; a bigger or longer run")
    if out.get("ema") and out["ema"]["best_minus_raw_best"] > min_delta:
        advice.append(f"EMA weights beat the raw best by {out['ema']['best_minus_raw_best']:.4g}: select on EMA")
    if not advice:
        advice.append("nothing to change from this curve alone")
    out["advice"] = advice
    return out


def progress_files(paths):
    """progress.jsonl files under the given folders, or the files themselves; smoke folders left out."""
    found = []
    for p in map(Path, paths):
        if p.is_dir():
            found += [f for f in sorted(p.rglob("progress.jsonl")) if "smoke" not in f.parts]
        elif p.is_file():
            found.append(p)
        else:
            raise TrainSmartError(f"{p}: no such file or folder")
    return found


def run_name(path):
    p = Path(path)
    name = p.parent.name if p.name == "progress.jsonl" else p.stem
    return name.replace("__progress", "")


def audit(files, metric=None, mode=None, **rules):
    """replay over many runs; runs with fewer than three evaluations are listed but not counted."""
    runs, skipped = [], []
    for f in files:
        rows = read_progress(f)
        if len(rows) < 3:
            skipped.append(run_name(f))
            continue
        m = pick_metric(rows, metric)
        r = replay(rows, m, mode, **dict(rules))
        r["run"] = run_name(f)
        runs.append(r)
    saved = [r["steps_saved_frac"] for r in runs]
    lost = [r["given_up"] for r in runs]
    steps_total = sum(r["last_step"] for r in runs)
    steps_used = sum(r["stop_step"] for r in runs)
    return {"runs": runs, "skipped": skipped, "counted": len(runs),
            "steps_saved_frac": round(1 - steps_used / steps_total, 4) if steps_total else 0.0,
            "stopped": sum(r["stopped"] for r in runs),
            "stopped_early": sum(r["stopped_early"] for r in runs),
            "median_given_up": round(statistics.median(lost), 6) if lost else None,
            "max_given_up": round(max(lost), 6) if lost else None,
            "runs_giving_up_over_delta": sum(x > rules.get("min_delta", DEFAULTS["min_delta"]) for x in lost),
            "mean_saved_frac": round(statistics.mean(saved), 4) if saved else None,
            "rules": {**DEFAULTS, **rules}}


def grid(files, metric=None, mode=None, patience=(1, 2, 3, 4), min_delta=(0.0, 0.001, 0.002, 0.005), cooldown_frac=0.1):
    """audit over a grid of rules: one row each with the share of steps saved and the dev given up."""
    rows = []
    for p in patience:
        for d in min_delta:
            a = audit(files, metric, mode, patience=p, min_delta=d, cooldown_frac=cooldown_frac)
            rows.append({"patience": p, "min_delta": d, "steps_saved_frac": a["steps_saved_frac"],
                         "median_given_up": a["median_given_up"], "max_given_up": a["max_given_up"],
                         "runs_giving_up_over_0.005": sum(r["given_up"] > 0.005 for r in a["runs"]),
                         "counted": a["counted"]})
    return rows


def read_families(path=FAMILIES):
    """The tuned stop rules per trainer family: {family: {patience, min_delta, ..., evidence}}; {} when absent."""
    p = Path(path)
    if not p.is_file():
        return {}
    return json.loads(p.read_text()).get("families", {})


def rules_for(family, path=FAMILIES):
    """DEFAULTS with the family's tuned values on top (and "from" saying which), for Smart and the CLI."""
    out = dict(DEFAULTS, **{"from": "defaults"})
    fam = read_families(path).get(family) if family else None
    if fam:
        out.update({k: fam[k] for k in DEFAULTS if k in fam})
        out["from"] = f"family {family}"
    return out


def tune(files, metric=None, mode=None, patience=(2, 3, 4, 6), min_delta=(0.002, 0.005), cooldown_frac=0.1,
         max_given_up=TUNE_MAX_GIVEN_UP, min_runs=TUNE_MIN_RUNS):
    """Pick one family's stop rule from its own past dev curves: of the grid's rules under which no run gives up more
    than max_given_up of dev (replayed under the run's fixed schedule, so a pessimistic bound), the one that saves the
    most steps; ties go to the larger patience. Too few curves, or no safe rule, keeps the defaults."""
    rows = grid(files, metric, mode, patience=patience, min_delta=min_delta, cooldown_frac=cooldown_frac)
    counted = max((r["counted"] for r in rows), default=0)
    res = {"grid": rows, "counted": counted, "max_given_up": max_given_up, "min_runs": min_runs}
    if counted < min_runs:
        res.update(pick=None, why=f"{counted} curves with 3 or more evaluations, under {min_runs}: keep the defaults")
        return res
    safe = [r for r in rows if r["max_given_up"] is not None and r["max_given_up"] <= max_given_up
            and r["steps_saved_frac"] > 0]
    if not safe:
        res.update(pick=None, why=f"no rule in the grid saves steps while keeping every run within {max_given_up}: "
                                  "keep the defaults")
        return res
    best = max(safe, key=lambda r: (r["steps_saved_frac"], r["patience"]))
    res["pick"] = {"patience": best["patience"], "min_delta": best["min_delta"], "cooldown_frac": cooldown_frac,
                   "steps_saved_frac": best["steps_saved_frac"], "max_given_up": best["max_given_up"],
                   "median_given_up": best["median_given_up"]}
    res["why"] = (f"saves {best['steps_saved_frac']:.0%} of steps over {counted} past runs, none giving up more than "
                  f"{best['max_given_up']}")
    return res


def write_family(family, res, source, path=FAMILIES, metric=None, mode=None):
    """Record a tune pick as the family's rule (replacing an older one); refuses when tune kept the defaults."""
    if not res.get("pick"):
        raise TrainSmartError(f"no pick for {family}: {res.get('why')}")
    p = Path(path)
    doc = json.loads(p.read_text()) if p.is_file() else {"note": "Stop rules per trainer family, picked by "
                                                          "python -m kit trainsmart tune from that family's past "
                                                          "dev curves; Smart(family=...) uses them.", "families": {}}
    pick = res["pick"]
    doc["families"][family] = {"patience": pick["patience"], "min_delta": pick["min_delta"],
                               "cooldown_frac": pick["cooldown_frac"], "metric": metric, "mode": mode,
                               "evidence": {"runs": res["counted"], "steps_saved_frac": pick["steps_saved_frac"],
                                            "max_given_up": pick["max_given_up"],
                                            "median_given_up": pick["median_given_up"],
                                            "bound": res["max_given_up"], "source": source, "tuned": now_utc()}}
    p.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc["families"][family]


# ---------------------------------------------------------------- journal


def journal_line(res, run, family, source):
    keep = ("metric", "mode", "evals", "last_step", "best", "final", "final_minus_best", "best_at_frac", "flat_from",
            "flat_frac", "gain_after_flat", "overfit_from", "train_minus_dev_at_best", "ema", "advice")
    line = {"run": run, "family": family, "recorded": now_utc(), "source": str(source)}
    line.update({k: res[k] for k in keep if k in res})
    rp = res.get("replay") or {}
    line["replay"] = {k: rp.get(k) for k in ("stop_step", "steps_saved_frac", "given_up", "reason")}
    return line


def read_journal(path=JOURNAL):
    p = Path(path)
    if not p.is_file():
        return []
    out = []
    for line in p.read_text().splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def append_journal(line, path=JOURNAL):
    """Append one run's line; a run already in the journal (same run, family and source) is replaced."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    rows = [r for r in read_journal(p) if (r.get("run"), r.get("family"), r.get("source")) !=
            (line["run"], line["family"], line["source"])]
    rows.append(line)
    p.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    return len(rows)


def advise(family, path=JOURNAL):
    """What the journal's runs of one family say about the next: where they went flat and peaked, as step counts and
    as shares of their runs, how much they gained after going flat, how often the last checkpoint lost to the best."""
    rows = [r for r in read_journal(path) if r.get("family") == family and r.get("best")]
    if not rows:
        raise TrainSmartError(f"no journal runs of family {family!r} in {path}")
    med = lambda xs: statistics.median(xs) if xs else None
    flat = [r["flat_from"] for r in rows if r.get("flat_from") is not None]
    gain = [r["gain_after_flat"] for r in rows if r.get("gain_after_flat") is not None]
    lost = [r for r in rows if r.get("final_minus_best") is not None and abs(r["final_minus_best"]) > 0.002]
    saved = [r["replay"]["steps_saved_frac"] for r in rows if (r.get("replay") or {}).get("steps_saved_frac") is not None]
    ema = [r["ema"]["best_minus_raw_best"] for r in rows if r.get("ema")]
    res = {"family": family, "runs": len(rows), "median_flat_step": med(flat),
           "median_flat_frac": med([r["flat_frac"] for r in rows if r.get("flat_frac") is not None]),
           "median_best_at_frac": med([r["best_at_frac"] for r in rows if r.get("best_at_frac") is not None]),
           "median_gain_after_flat": med(gain), "final_worse_than_best_by_over_0.002": len(lost),
           "median_replay_steps_saved_frac": med(saved), "ema_runs": len(ema), "median_ema_gain": med(ema)}
    tips = []
    if res["median_flat_frac"] is not None and res["median_flat_frac"] < 0.6:
        tips.append(f"half the {family} runs were flat by {res['median_flat_frac']:.0%} of their steps "
                    f"(median step {res['median_flat_step']}): run with Smart on, or plan fewer steps")
    if lost:
        tips.append(f"{len(lost)} of {len(rows)} runs ended more than 0.002 under their best: keep the best checkpoint")
    if ema:
        tips.append(f"EMA against raw best, median {res['median_ema_gain']:+.4g} over {len(ema)} runs")
    res["advice"] = tips or ["no pattern yet"]
    return res


# ---------------------------------------------------------------- leak guard


def norm(s):
    return re.sub(r"[\s._-]", "", str(s)).lower()


SCAN_SCROLLS = ROOT / "kit" / "data" / "scan-scrolls.json"
SCROLL_ALIASES = {"paris4": "phercparis4", "scroll1": "phercparis4"}
_PHERC_NUM = re.compile(r"pherc0*(\d{1,4})(?!\d)(.*)")


def _scroll_catalog():
    """({alias: scroll}, {scan id: scroll}) from a note of the source repository, norm()ed; read once."""
    global _CATALOG
    if _CATALOG is None:
        try:
            cat = json.loads(SCAN_SCROLLS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cat = {}
        aliases = {norm(k): norm(v) for k, v in (cat.get("aliases") or {}).items()}
        aliases.update(SCROLL_ALIASES)
        _CATALOG = (aliases, {str(k): norm(v) for k, v in (cat.get("scans") or {}).items()})
    return _CATALOG


_CATALOG = None


@functools.lru_cache(maxsize=8192)
def canonical_scroll(s):
    """norm() of a scroll name with its known aliases mapped, so a reserved or spent entry is found under any of
    them (4 Nov 2026): Scroll1 to Scroll5 (the aliases of a note of the source repository), Paris4, a bare 14-digit scan
    id (its scroll in the same file), and a PHerc number with or without leading zeros (PHerc841 and PHerc0841 are
    one scroll, as are PHerc51Cr4Fr8 and PHerc0051Cr4Fr8). The name is NFKC-normalized first, so full-width and
    other compatibility forms meet their plain spelling."""
    n = norm(unicodedata.normalize("NFKC", str(s)))
    aliases, scans = _scroll_catalog()
    n = aliases.get(n, scans.get(n, n))
    m = _PHERC_NUM.fullmatch(n)
    return f"pherc{int(m.group(1)):04d}{m.group(2)}" if m else n


def clear_scroll_cache():
    """Forget the cached scroll catalog and canonical_scroll's answers (for tests, or after
    a note of the source repository changes in a long-running process)."""
    global _CATALOG
    _CATALOG = None
    canonical_scroll.cache_clear()
    _registered_from.cache_clear()


def _unit_fields(x):
    """(scroll, segment) of a plan unit as written: a 'scroll/segment' string, a crop or plan dict (sample or
    scroll, segment or window) or a (scroll, segment) pair. The segment is None when none is written."""
    if isinstance(x, dict):
        return x.get("sample") or x.get("scroll"), x.get("segment") or x.get("window")
    if isinstance(x, (tuple, list)) and len(x) == 2:
        return x[0], x[1]
    scroll, _, seg = str(x).partition("/")
    return scroll, seg


def _names_something(seg):
    """Whether a segment field holds a letter or a digit. One that does not ('.', '..', '-', '_', a blank, a tab,
    '*') names no segment: the unit is its whole scroll (review 8 of PR #3868, B1: norm() emptied 'PHerc0139/.',
    and the empty segment passed where the whole scroll was refused)."""
    return seg is not None and any(ch.isalnum() for ch in str(seg))


def unit_of(x):
    """(scroll, segment or None) from 'PHerc0139', 'PHerc0139/w030', a crop or plan dict (sample, segment) or a
    (scroll, segment) pair. A segment with no letter or digit in it is no segment: the unit is the whole scroll."""
    scroll, seg = _unit_fields(x)
    if not scroll:
        raise TrainSmartError(f"no scroll in {x!r}")
    return canonical_scroll(scroll), (norm(seg) if _names_something(seg) else None)


AP_LINES = ("ink", "tracing")


def ap_lines(e):
    """The lines an AutoPipeline reserved entry holds: ink and tracing, unless the entry's own "lines" key names
    fewer (17 Nov 2026: Chase released the PHerc1447 w058/w060 tracing line, keeping ink). Only a subset of
    AP_LINES is allowed, never empty, so the file can release a line but never widen one."""
    got = e.get("lines", list(AP_LINES))
    if not isinstance(got, list) or not got or any(x not in AP_LINES for x in got) or len(set(got)) != len(got):
        raise TrainSmartError(f"autopipe-reserved {e.get('sample')} {e.get('segment')}: lines must be a non-empty "
                              f"subset of {list(AP_LINES)}, not {got!r}")
    return [x for x in AP_LINES if x in got]


def load_reserved(path=RESERVED, ap_path=AP_RESERVED):
    entries = []
    p = Path(path)
    if p.is_file():
        data = json.loads(p.read_text())
        entries += data.get("entries", [])
    q = Path(ap_path)
    if q.is_file():
        for e in json.loads(q.read_text()):
            entries.append({"id": f"autopipe-{e['sample']}-{e['segment']}", "scroll": e["sample"],
                            "segments": [e["segment"]], "lines": ap_lines(e), "state": "reserved",
                            "why": e.get("why", ""),
                            "source": "a note of the source repository",
                            # the segment's physical box from a written record, when one is given (13 Nov 2026):
                            # kit testsites compares boxes with it beside the name
                            **{k: e[k] for k in ("extent", "extent_source", "extent_partial") if k in e}})
    for e in entries:
        if e.get("state") not in STATES:
            raise TrainSmartError(f"{e.get('id')}: state must be one of {STATES}")
        bad = [x for x in e.get("lines", []) if x not in LINES]
        if bad or not e.get("lines"):
            raise TrainSmartError(f"{e.get('id')}: lines must be from {LINES}")
        if not e.get("source"):
            raise TrainSmartError(f"{e.get('id')}: every entry names its source")
    return entries


# A VC3D fiber store object named by id: a run of 32 hex digits anywhere in the normed name (a UUID once norm drops
# its hyphens, so PHerc0139/<uuid>, obj_<uuid>, <uuid>.json and a glued pherc0139<uuid> all match), or a store file
# (.vcobj, a fibers_db path), such as the organizer test copy annotators/test/0139_fibers/0139_fibers.vcobj.
# 12 Nov 2026 review of PR #3917: a full match missed PHerc0139/<uuid> in kit testsites, which keeps the prefix.
_STORE_OBJECT = re.compile(r"[0-9a-f]{32}")


def store_object_seg(seg):
    """True when a segment names a fiber store object or a store file, by its shape alone (no store is read)."""
    s = norm(seg)
    return bool(_STORE_OBJECT.search(s) or "vcobj" in s or "fibersdb" in s)


def store_hold_hit(entry, seg):
    """True when entry is a store hold (`store_objects`: true, reserved or no-train) and seg names a store object or
    store file (12 Nov 2026, fibers-0139-store-hold: its pattern segment names objects by start time, which no
    name match can see, so every object-shaped segment of the scroll on its lines is refused)."""
    return bool(entry.get("store_objects")) and entry.get("state") in ("reserved", "no-train") \
        and seg is not None and store_object_seg(seg)


def _touches(unit, entry):
    scroll, seg = unit
    if canonical_scroll(entry["scroll"]) != canonical_scroll(scroll):
        return False
    if store_hold_hit(entry, seg):
        return True
    if entry.get("region") and not entry.get("segments"):
        return seg is None    # a box of the scan (kit testsites): whole-scroll training covers it; a segment may not
    segs = [norm(s) for s in entry.get("segments") or ["*"]]
    return seg is None or "*" in segs or seg in segs


def _binds(entry, line, family):
    if line not in entry["lines"] and "*" not in entry["lines"]:
        return False
    if family is not None and family in entry.get("except_families", ()):
        return False                                # released for this family by a decision of Chase's
    fams = entry.get("families")
    return not fams or family is None or family in fams


# PHerc0139's never-read windings (Chase's 28 Oct 2026 boundary, confirmed 10 Nov 2026; a note of the source repository): w030,
# w035, w039, w040 and w041 to w059 are never read, except the one slab Chase released under its own freeze. The
# rule does not depend on the state of a registry entry: on 11 Nov 2026 Chase ruled ink-0139-holdout-geometry spent
# for geometry ("Spend their geometry", after the 30 Oct g256ab-1030 load), which is accounting (the four windings
# can no longer serve as a clean geometry test) and does not make them usable. So the guard refuses them in train and
# dev whatever state their entries are in (never_read_0139). The set equals kit.testsites.NEVER_0139 (since PR
# #3811); testsites imports this module, so the set is written here and a test of the source repository keeps the two equal.
NEVER_READ_0139 = frozenset({30, 35, 39, 40}) | frozenset(range(41, 60))
NEVER_READ_0139_TEXT = "w030, w035, w039, w040 and w041 to w059"
NEVER_READ_LINES = tuple(x for x in LINES if x != "*")     # every line (coordinator, 11 Nov 2026, about 10:05 UTC:
# w030, w035, w039 and w040 are refused on every line, the same as w041 to w059; the standing 28 Oct rule applied)
NEVER_READ_RULE = (f"PHerc0139 {NEVER_READ_0139_TEXT} are never read (Chase's 28 Oct 2026 rule, a note of the source repository); "
                   "a spent entry does not make them usable")
_BARE_WINDING = re.compile(r"w(\d{3})")


def never_entries_0139(entries):
    """The registry entries of PHerc0139, in any state, that name windings by segment (no region) and whose bare
    windings (wNNN) all lie on the never-read list: ink-0139-holdout, ink-0139-holdout-geometry,
    report-0139-w041-w059 and the like. Their other spellings are never-read names too."""
    out = []
    for e in entries:
        if canonical_scroll(e.get("scroll", "")) != "pherc0139" or e.get("region"):
            continue
        bare = {int(m.group(1)) for m in (_BARE_WINDING.fullmatch(str(x).lower()) for x in e.get("segments") or [])
                if m}
        if bare and bare <= NEVER_READ_0139:
            out.append(e)
    return out


def _raw_segment(x):
    """The segment of a plan unit as written (before norm), or None: what never_spelling_0139 reads."""
    seg = _unit_fields(x)[1]
    return str(seg) if _names_something(seg) else None


def _raw_unit(x):
    """A plan unit as written, scroll and segment: what the never-read rule reads when the scroll field is not the
    scroll PHerc0139 (never_read_0139, _reads_as_0139)."""
    scroll, seg = _unit_fields(x)
    return f"{scroll}/{seg}" if _names_something(seg) else str(scroll)


# The PHerc0139 rule is allow-by-construction (11 Nov 2026, after three review rounds of PR #3868 each found new
# spellings of the never-read windings that an enumerating matcher let through): a PHerc0139 winding name passes only
# when it EXACTLY equals an allowed tune spelling (tune_spellings_0139) after one normalisation, lower case and at
# most one known file suffix off the end (SUFFIXES_0139), or is a list of such spellings joined by one list
# separator each (LIST_SEPARATORS_0139). Every other name on PHerc0139 is refused: it cannot be shown to be a tune
# winding. Nothing here lists forbidden spellings.
TUNE_0139 = frozenset(range(23, 30)) | frozenset(range(31, 35)) | frozenset(range(36, 39))
TUNE_0139_TEXT = "w023 to w029, w031 to w034 and w036 to w038"
# The tune windings' open-data bucket ids (scan id, then the bucket stem wNNN_stamp). The registry lists each id, its
# stem and its Hugging Face name pherc0139-wNNN_stamp; they are kept here too, so a registry without the PHerc0139
# entries still reads them as the tune windings (the tests keep this list inside the registry)
TUNE_IDS_0139 = ("20260311000000-w023_202603112281", "20260215000000-w024_2026021572",
                 "20250108000000-w025_2025010863", "20250108000001-w026_2025010854",
                 "20250108000002-w027_2025010845", "20250108000003-w028_2025010836",
                 "20250108000004-w029_2025010827", "20260130000000-w031_2026013019",
                 "20260203000000-w032_2026020303", "20260219000000-w033_2026021913",
                 "20260303000000-w034_2026030317", "20260316000000-w036_2026031607",
                 "20260310000000-w037_2026031015", "20260306000000-w038_2026030608")
TUNE_STEMS_0139 = tuple(x.partition("-")[2] for x in TUNE_IDS_0139)
# The never-read windings' open-data bucket ids, the last one the misnamed w030 tracing that lies between public w045
# and w047. The never entries list each id, its stem, its Hugging Face name and its ink bank folder names; the ids
# are kept here too, so these spellings are read as PHerc0139's under any scroll field and in any registry state
# (_segment_names_0139; the tests keep this list equal to what the never entries list)
NEVER_IDS_0139 = ("20250108000005-w030_2025010818", "20260317000000-w035_2026031718",
                  "20260302000000-w039_2026030210", "20250831000000-w040_2025083102",
                  "20260108000000-w041_2026010816", "20260206000000-w042_2026020613",
                  "20260112000000-w043_2026011217", "20260115000000-w044_2026011522",
                  "20260126000000-w045_2026012619", "20260325000000-w046_20260325",
                  "20260206000001-w047_2026020613", "20260219000001-w048_2026021912",
                  "20260318000000-w049_20260318", "20260302000001-w050_2026030220",
                  "20260306000001-w051_2026030600", "20260227000000-w052_2026022705",
                  "20260220000000-w053_2026022021", "20260206000002-w054_2026020617",
                  "20251226000000-w055_2025122611", "20260115000001-w056_2026011514",
                  "20260127000000-w057_2026012713", "20260210000000-w058_2026021020",
                  "20250223000000-w059_2025022312", "20260130000001-w030_202601301912")
# The organizers' names of public w029 (kit.testsites.ALIASES_0139_KNOWN; voxel-exact-0139-unspent lists them)
TUNE_ALIASES_0139 = {"w016_2025010815": 29, "pherc0139-w016": 29}
# The organizers' w028 and w029 are public w044 and w045, so a plain w028 or w029 reads as the tune winding only as
# the whole name: with a file suffix or inside a list it is refused (review 2 of PR #3837: w028.obj, w029_mesh)
AMBIGUOUS_TUNE_0139 = frozenset({28, 29})
# The ink training banks' folder names of a winding (3 Nov 2026 exposure check: teacher tiles t-p139-wNNN-stamp,
# new_canon folders n-0139-<bucket id> and label folders l-0139-<bucket id>; a folder of the source repository and
# a folder of the source repository name the tune windings this way, and the never entries list the same forms of theirs)
BANK_FORMS_0139 = ("t-p139-{dashed}", "n-0139-{id}", "l-0139-{id}")
SUFFIXES_0139 = ("_ink.tif", ".tifxyz", ".obj")         # the one normalisation strips at most one of these, once
LIST_SEPARATORS_0139 = ("-", "_", "+")                  # one of these between the names of a list (w031-w034)
# the shapes a registry spelling of a tune winding may have: wNNN, wNNN_stamp, scan id-wNNN_stamp and the Hugging
# Face name pherc0139-wNNN_stamp. pherc0139-wNNN with no stamp is the organizers' numbering and is not one of them
_TUNE_SHAPE_0139 = re.compile(r"(?:\d{14}-|pherc0139-)?w(\d{3})_\d{8,16}|w(\d{3})")
_PUBLIC_WINDING = re.compile(r"w(\d{3})")
_STAMP_RUN = re.compile(r"\d{8,}")


def _key_0139(entries):
    """What tune_spellings_0139 reads of the registry, as a hashable key: the PHerc0139 entries' ids, segments and
    aliases, and whether each is a never entry."""
    never = {id(e) for e in never_entries_0139(entries)}
    return tuple((str(e.get("id")), id(e) in never, tuple(str(x) for x in e.get("segments") or []),
                  tuple(sorted((str(k), str(v)) for k, v in (e.get("aliases") or {}).items())))
                 for e in entries if canonical_scroll(e.get("scroll", "")) == "pherc0139")


@functools.lru_cache(maxsize=64)
def _tune_spellings_0139(key, table):
    refused = set()                 # spellings that are never a tune winding, whatever else lists them
    for _eid, is_never, segs, aliases in key:
        if is_never:
            refused |= {norm(x) for x in segs} | {norm(k) for k, _v in aliases}
    tune_alias = dict(TUNE_ALIASES_0139)
    for name, public in table:
        m = _PUBLIC_WINDING.fullmatch(public.strip().lower())
        if m and int(m.group(1)) in TUNE_0139:
            tune_alias[name.lower()] = int(m.group(1))
        else:
            refused.add(norm(name))            # an organizers' name of a never-read winding, or of no known window
    found = [(f"w{n:03d}", n) for n in sorted(TUNE_0139)]
    for bid in TUNE_IDS_0139:
        stem = bid.partition("-")[2]
        found += [(x, int(stem[1:4])) for x in (bid, stem, "pherc0139-" + stem)
                  + tuple(form.format(id=bid, dashed=stem.replace("_", "-")) for form in BANK_FORMS_0139)]
    found += sorted(tune_alias.items())
    for _eid, _is_never, segs, _aliases in key:         # a never entry's segments are all in `refused`
        for seg in segs:
            m = _TUNE_SHAPE_0139.fullmatch(seg.lower())
            n = int(m.group(1) or m.group(2)) if m else None
            if n in TUNE_0139:
                found.append((seg.lower(), n))
    out = {}
    for name, n in found:
        for form in (name.lower(), norm(name)):
            if norm(form) not in refused:
                out.setdefault(form, n)
    listed = {}                     # norm() of each spelling a never entry lists, with the entries' ids
    for eid, is_never, segs, aliases in key:
        if is_never:
            for x in segs + tuple(k for k, _v in aliases):
                listed.setdefault(norm(x), []).append(eid)
    ambiguous = {f"w{n:03d}" for n in AMBIGUOUS_TUNE_0139}
    # the spellings that name one never-read object of PHerc0139 by themselves, under any scroll field: what a
    # never entry or the organizers' alias table lists other than a plain wNNN (which another scroll may have
    # too), and the bucket ids of NEVER_IDS_0139 with their stems, Hugging Face names and ink bank folder names
    specific = {x for x in refused if x and not _BARE_WINDING.fullmatch(x)}
    for bid in NEVER_IDS_0139:
        stem = bid.partition("-")[2]
        specific |= {norm(x) for x in (bid, stem, "pherc0139-" + stem)
                     + tuple(form.format(id=bid, dashed=stem.replace("_", "-")) for form in BANK_FORMS_0139)}
    # the stamps and scan ids of the never-read objects (runs of 8 or more digits in NEVER_IDS_0139 and in what a
    # never entry lists), less any run a tune spelling also holds (w017_2025010815 shares its stamp with the tune
    # alias w016_2025010815): a segment of another scroll that holds one is refused (review 9 of PR #3868, R4-B1)
    stamps = {r for bid in NEVER_IDS_0139 for r in _STAMP_RUN.findall(bid)}
    for _eid, is_never, segs, aliases in key:
        if is_never:
            stamps |= {r for x in segs + tuple(k for k, _v in aliases) for r in _STAMP_RUN.findall(x)}
    stamps -= {r for x in out for r in _STAMP_RUN.findall(x)}
    return (out, tuple(sorted((x for x in out if x not in ambiguous), key=len, reverse=True)), listed,
            frozenset(specific - set(out)), frozenset(stamps))


def tune_spellings_0139(entries=None):
    """{spelling: public winding number}: every spelling of PHerc0139's 14 tune windings (TUNE_0139: w023 to w029,
    w031 to w034 and w036 to w038) that the never-read rule accepts, lower case. They are
      the plain name wNNN;
      each winding's bucket id, its bucket stem wNNN_stamp and its Hugging Face name pherc0139-wNNN_stamp
      (TUNE_IDS_0139, the fallback copy of what the registry lists), and its ink bank folder names
      t-p139-wNNN-stamp, n-0139-<bucket id> and l-0139-<bucket id> (BANK_FORMS_0139);
      the organizers' names of a public tune winding (TUNE_ALIASES_0139 and the alias table of kit testsites:
      w016_2025010815 and pherc0139-w016 are public w029);
      a segment that a PHerc0139 registry entry lists, other than a never entry (never_entries_0139), in one of the
      shapes wNNN, wNNN_stamp, scan id-wNNN_stamp or pherc0139-wNNN_stamp with NNN a tune winding, so the registry
      can add a new tracing of a tune winding without a code change;
      and the norm() form of each of these (w0282025010836), since units reach the rule after norm() too.
    A spelling a never entry lists, or an organizers' name of anything but a public tune winding (w028_20260115221
    is public w044), is never in the result."""
    entries = load_reserved() if entries is None else entries
    return dict(_tables_0139(entries)[0])


def _tables_0139(entries):
    """(allowed spellings, the ones that may stand in a list or before a suffix, longest first, never entries'
    spellings, the spellings that name a never-read object under any scroll field): what the rule reads of the
    registry, built once per registry content."""
    from . import testsites as T        # at call time: kit/testsites.py imports this module
    table = tuple(sorted((str(k), str(v)) for k, v in T._table_0139(entries).items()))
    return _tune_spellings_0139(_key_0139(entries), table)


def _tune_reading_0139(name, allowed, in_lists=None):
    """(windings, why): the public tune windings a PHerc0139 name names, as a list, or None with the reason when the
    name is not an allowed spelling. `allowed` is tune_spellings_0139's dict. The one normalisation: lower case, and
    at most one known file suffix (SUFFIXES_0139) off the end. The name must then equal an allowed spelling, or be
    a list of allowed spellings with exactly one list separator (LIST_SEPARATORS_0139) between neighbours; a list
    is refused when a never-read winding lies between its lowest and highest winding (w034-w036 holds w035). A
    plain w028 or w029 passes only as the whole name (AMBIGUOUS_TUNE_0139; `in_lists` is the allowed spellings
    without them, longest first). Names with characters outside ASCII never pass."""
    text = str(name)
    if not text.isascii():
        return None, None
    low = text.lower()
    if low in allowed:
        return [allowed[low]], None
    for suffix in SUFFIXES_0139:
        if low.endswith(suffix):
            low = low[:-len(suffix)]
            break
    if in_lists is None:
        ambiguous = {f"w{n:03d}" for n in AMBIGUOUS_TUNE_0139}
        in_lists = sorted((x for x in allowed if x not in ambiguous), key=len, reverse=True)

    def read(at):                           # the windings of low[at:], which must start with an allowed spelling
        for spelling in in_lists:
            if low.startswith(spelling, at):
                end = at + len(spelling)
                if end == len(low):
                    return [allowed[spelling]]
                if low[end] in LIST_SEPARATORS_0139:
                    rest = read(end + 1)
                    if rest is not None:
                        return [allowed[spelling]] + rest
        return None

    nums = read(0) if low else None
    if nums is None:
        return None, None
    held = [n for n in range(min(nums), max(nums) + 1) if n in NEVER_READ_0139]
    if held:
        return None, (f"{name} names windows w{min(nums):03d} to w{max(nums):03d}, a span that holds "
                      f"w{held[0]:03d}")
    return nums, None


def never_spelling_0139(seg, entries=None):
    """Why a PHerc0139 segment name cannot be used, whatever the registry says about the state of its entries, or
    None when the name is a tune winding. The rule is allow-by-construction (11 Nov 2026, PR #3868): the name passes
    only when it is exactly an allowed tune spelling, after one normalisation, or a list of them
    (_tune_reading_0139, tune_spellings_0139). Every other name is refused, since it cannot be shown to be a tune
    winding: the never-read windings w030, w035, w039, w040 and w041 to w059 in any spelling, the organizers'
    aliases of them, patterns, ranges, numbers with no w, decorated or misspelled tune names, and names of anything
    else on PHerc0139. The reason says which: a spelling a never entry lists, a plain never-read winding, a list
    whose span holds one, or a name that is no allowed spelling. Nothing is read from a list of forbidden forms, so
    a new decoration needs no new rule; a new legitimate spelling of a tune winding is added by listing it in the
    registry (or in TUNE_IDS_0139)."""
    if not seg:
        return None
    entries = load_reserved() if entries is None else entries
    allowed, in_lists, listed, _specific, _stamps = _tables_0139(entries)
    nums, why = _tune_reading_0139(seg, allowed, in_lists)
    if nums is not None:
        return None
    if why:
        return why
    hits = listed.get(norm(seg))                      # from here on only the wording of the refusal
    if hits:
        return f"{seg} is a spelling listed by {', '.join(sorted(set(hits)))}"
    m = _BARE_WINDING.fullmatch(str(seg).lower())
    if m and int(m.group(1)) in NEVER_READ_0139:
        return f"{seg} names w{int(m.group(1)):03d}"
    return (f"{seg!r} is not the plain name or a listed spelling of a tune winding ({TUNE_0139_TEXT}), so it cannot "
            f"be shown to be a tune winding")


# The unit layer is allow-by-construction too (12 Nov 2026, reviews 8 and 9 of PR #3868; the coordinator's ruling of
# 12 Nov, which Chase may change). A unit is left to another scroll only when all of these hold (_registered_problem):
#   (a) its scroll field, after canonical_scroll, is a registered scroll (_registered_scrolls: the catalog of
#       a note of the source repository and the scrolls of the registry), and the field writes its number as one digit
#       run (PHerc0139.1 and PHerc 139 2 are not PHerc1391 and PHerc1392);
#   (b) the scroll field and the segment are ASCII only;
#   (c) the segment has no '..' part, does not start with '/' or '\\', and holds no '*', '?' or '[';
#   (d) a dict's paired keys (sample and scroll; segment and window) agree (_pair_problem);
#   (e) the segment holds no stamp or scan id of a never-read object of PHerc0139 (case-insensitive, also when
#       read with lookalike letters such as O for 0, and with its separators squeezed out), and nothing else that
#       names PHerc0139 (_segment_names_0139).
# A unit whose scroll field fails (a) is read, whole and as written, as a PHerc0139 name, and passes only as an exact
# allowed tune spelling (never_spelling_0139): a bare w031 passes, foo/w045 does not. One that fails (b) to (e) is
# refused whatever it spells. No list of forbidden scroll spellings is read.
_PHERC_EXACT_0139 = re.compile(r"pherc[^0-9a-z]*0*139(?![0-9])")  # the number ends there: PHerc1391 is not PHerc0139
_FOLDER_139 = re.compile(r"p?0*139")                              # a folder named 139, 0139 or p139
_LOOKALIKE = str.maketrans("lio", "110")
_STAMP_LOOKALIKE = str.maketrans("oilszb", "011528")             # O 0, I and l 1, S 5, Z 2, B 8 in a stamp
_PATH_SEP = re.compile(r"[/\\]")
_GLOB = re.compile(r"[*?\[]")
_DIGIT_RUN = re.compile(r"[0-9]+")
_PAIRED_KEYS = (("sample", "scroll"), ("segment", "window"))


def _plain_digits(text):
    """A text after NFKC, lower case, with every decimal digit of any script as its ASCII digit."""
    out = []
    for ch in unicodedata.normalize("NFKC", str(text)):
        digit = unicodedata.decimal(ch, None)
        out.append(ch.lower() if digit is None else str(digit))
    return "".join(out)


def _letters_digits(text):
    """The letters and digits of a text after NFKC, lower case, every decimal digit of any script as its ASCII
    digit: where a mention of PHerc0139 is looked for, so that no character between its parts hides it."""
    return "".join(ch for ch in _plain_digits(text) if ch.isalnum())


def _registered_scrolls(entries):
    """The canonical names of the registered scrolls other than PHerc0139: every scroll and alias target of the
    catalog (a note of the source repository, Scroll1 to Scroll5 and Paris4) and every scroll a registry entry holds."""
    aliases, scans = _scroll_catalog()
    return _registered_from(frozenset(aliases.values()) | frozenset(scans.values())
                            | frozenset(str(e.get("scroll", "")) for e in entries))


@functools.lru_cache(maxsize=64)
def _registered_from(names):
    return frozenset(c for c in map(canonical_scroll, names) if c and c != "pherc0139")


def _one_digit_run(field):
    """Whether a scroll field writes each number as one run of digits: norm() drops no separator from between two
    digits (PHerc0139.1, PHerc0139-2, PHerc 139 2, PHerc1-139 and P.Herc.139-0 do not)."""
    text = unicodedata.normalize("NFKC", str(field)).lower()
    return _DIGIT_RUN.findall(text) == _DIGIT_RUN.findall(norm(text))


def _pair_problem(x):
    """Why a dict unit is refused because its paired keys disagree, or None: sample and scroll, or segment and
    window, both written with different values ({sample PHerc1667, scroll PHerc0139}). Which one a reader uses
    cannot be shown, so neither is trusted."""
    if not isinstance(x, dict):
        return None
    for a, b in _PAIRED_KEYS:
        if x.get(a) is not None and x.get(b) is not None and str(x[a]) != str(x[b]):
            return f"its {a} {x[a]!r} and its {b} {x[b]!r} disagree, so the data it names cannot be shown"
    return None


def _never_stamp_in(seg, entries):
    """The stamp or scan id of a never-read object of PHerc0139 that a segment holds, or None. Case-insensitive,
    also with lookalike letters read as digits (_STAMP_LOOKALIKE: W045_2O26012619) and with everything but letters
    and digits squeezed out (w045_2026-0126-19); a glued name (w045_2026012619ink, w0452026012619) holds it too.
    The stamp counts wherever it ends a run of digits: what comes before it does not matter, but a digit right
    after it makes it part of a longer number, so another scroll's 14-digit segment id 20260220213127 does not hold
    w053's stamp 2026022021 (no real timestamp YYYYMMDDhhmmss ends in a stamp, whose month would be 20 or more)."""
    stamps = _tables_0139(entries)[4]
    low = str(seg).lower()
    squeezed = re.sub(r"[^0-9a-z]+", "", low)
    for hay in (low, low.translate(_STAMP_LOOKALIKE), squeezed, squeezed.translate(_STAMP_LOOKALIKE)):
        for stamp in sorted(stamps):
            if re.search(re.escape(stamp) + r"(?![0-9])", hay):
                return stamp
    return None


def _segment_names_0139(rest, entries):
    """How the segment of a unit of another scroll names PHerc0139, as a clause, or None when it does not:
      it holds pherc0139 or pherc139, with anything but letters and digits between or inside (or a lookalike l, I
      or O for 1 or 0), and the number ends there (PHerc1667/pherc0139-w045, PHerc1667/PHerc/0139/w045; PHerc1391
      is another number);
      or a folder of the path, any part before the last, is the number 139 alone, with or without zeros (or the
      letter O for one) or a p before it (PHerc1667/0139/w045, Scroll1/ink/139/w045, PHerc1667/p139/w045);
      or a run of its whole parts is a spelling that names one never-read object of PHerc0139 by itself: a bucket
      id of NEVER_IDS_0139, its stem, Hugging Face name or ink bank folder name, an organizers' name of a
      never-read winding, or any other spelling a never entry lists except a plain wNNN
      (x/20250108000005-w030_2025010818, ink/w017_2025010815, volumes/w040_2025083102/surface.obj)."""
    squeezed = _letters_digits(rest)
    plain = _plain_digits(rest)
    if (_PHERC_EXACT_0139.search(plain) or _PHERC_EXACT_0139.search(squeezed)
            or _PHERC_EXACT_0139.search(squeezed.translate(_LOOKALIKE))):
        return "its segment names PHerc0139"
    for part in _PATH_SEP.split(rest)[:-1]:
        if _FOLDER_139.fullmatch(_letters_digits(part).replace("o", "0")):
            return f"the folder {part!r} of its path is the number 139"
    toks = name_tokens(plain)
    specific = _tables_0139(entries)[3]
    for i in range(len(toks)):
        joined = ""
        for tok in toks[i:]:
            joined += tok
            if joined in specific:
                return f"its segment holds {joined}, a spelling of a never-read winding of PHerc0139"
    return None


def _registered_problem(field, seg, entries):
    """Why a unit whose scroll field is a registered scroll other than PHerc0139 is not left to that scroll, as a
    clause, or None: checks (b), (c) and (e) of the rule above, and the one-digit-run half of (a). `field` and `seg`
    are as written (seg None when none is written)."""
    if not field.isascii():
        return "its scroll field holds characters outside ASCII"
    if not _one_digit_run(field):
        return "its scroll field writes its number in more than one run of digits"
    if not seg:
        return None
    if not seg.isascii():
        return "its segment holds characters outside ASCII"
    if seg.lstrip().startswith(("/", "\\")):
        return "its segment starts at the root of a path"
    if any(re.fullmatch(r"\s*\.{2,}\s*", part) for part in _PATH_SEP.split(seg)):
        return "its segment has a '..' part, which leaves the scroll"
    if _GLOB.search(seg):
        return "its segment is a pattern (it holds '*', '?' or '[')"
    stamp = _never_stamp_in(seg, entries)
    if stamp:
        return f"its segment holds {stamp}, a stamp of a never-read object of PHerc0139"
    return _segment_names_0139(seg, entries)


def _reads_as_0139(unit, entries, whole=None, written=None):
    """(name, why, strict) when a unit whose scroll field is not the scroll PHerc0139 is not left to another scroll,
    or None when it is. `written` is (scroll field, segment) as written, `whole` the unit as written; without them
    the unit's own (canonical) fields stand in. The name is the whole unit as written.
      A registered scroll (_registered_scrolls) keeps its unit unless _registered_problem finds something: then the
      unit is refused whatever it spells (strict), except when only its digit runs fail, which reads it as a
      PHerc0139 name like an unknown field.
      Any other scroll field is no registered scroll: the unit is read whole as a PHerc0139 name."""
    scroll, seg = unit
    c = canonical_scroll(scroll)
    field, seg_written = written if written else (scroll, seg)
    field = "" if field is None else str(field)
    text = str(whole) if whole else c + (f"/{seg}" if seg else "")
    if c not in _registered_scrolls(entries):
        return text, "its scroll field is no registered scroll", False
    why = _registered_problem(field, None if seg_written is None else str(seg_written), entries)
    if not why:
        return None
    return text, why, why != "its scroll field writes its number in more than one run of digits"


def _unit_reason_0139(unit, entries, raw=None, whole=None, written=None):
    """Why the never-read rule refuses a (scroll, segment) unit on every line, or None: the one reading of a unit
    that kit trainsmart guard and kit zgqueue share. `raw` is the segment, `whole` the unit and `written` the
    (scroll field, segment) pair as written.
      On PHerc0139 a unit with no segment, or with a segment that holds no letter or digit, is the whole scroll,
      which holds the never-read windings; any other segment is read by never_spelling_0139.
      A unit of another scroll field is read by _reads_as_0139: left alone, refused, or read whole as a PHerc0139
      name."""
    scroll, seg = unit
    if not _names_something(seg):
        seg = None
    if canonical_scroll(scroll) == "pherc0139":
        if seg is None:
            return "the whole scroll holds them"
        return never_spelling_0139(raw if _names_something(raw) else seg, entries)
    read = _reads_as_0139((scroll, seg), entries, whole, written)
    if not read:
        return None
    name, how, strict = read
    spelling = never_spelling_0139(name, entries)
    if strict:
        return f"{name!r} reads as a PHerc0139 name, since {how}: it is refused whatever it spells"
    return f"{name!r} reads as a PHerc0139 name, since {how}: {spelling}" if spelling else None


def _written(x):
    """(scroll field, segment) of a plan unit as written, each a str or None: what checks (a) to (e) read."""
    scroll, seg = _unit_fields(x)
    return (None if scroll is None else str(scroll)), (None if seg is None else str(seg))


def never_reason_0139(x, entries=None):
    """Why the never-read rule refuses a plan unit as written, on every line and whatever state the registry holds
    its entries in, or None when it does not: a 'scroll/segment' string, a dict (sample or scroll, segment or
    window) or a (scroll, segment) pair. kit trainsmart guard (through never_read_0139) and kit zgqueue
    (reserve_problems) both read units through this one rule (_unit_reason_0139). A dict whose paired keys
    disagree is refused (_pair_problem). A unit with no scroll field is read, segment alone, as a PHerc0139 name
    (kit zgqueue's {segment PHerc0139/w045}); one that names neither a scroll nor a segment names nothing."""
    entries = load_reserved() if entries is None else entries
    pair = _pair_problem(x)
    if pair:
        return f"{x!r} is refused, since {pair}"
    scroll, seg = _unit_fields(x)
    if not scroll:
        if not _names_something(seg):
            return None
        spelling = never_spelling_0139(str(seg), entries)
        return (f"{str(seg)!r} reads as a PHerc0139 name, since it has no scroll field: {spelling}"
                if spelling else None)
    return _unit_reason_0139(unit_of(x), entries, _raw_segment(x), _raw_unit(x), _written(x))


def never_read_0139(unit, line, family=None, entries=None, raw=None, whole=None, written=None):
    """Why a training plan may not use this (scroll, segment) unit on this line, whatever state the registry holds
    it in, as a list of sentences; empty when the never-read rule does not apply. Two cases, for train and dev:
      a never entry (never_entries_0139) that names the unit and binds this line and family refuses it in every
      state; reserved (and no-train) ones are reported by guard itself, so only the others are returned here, with
      the entry's own never_read text when it has one;
      on every line (NEVER_READ_LINES: ink, lasagna, surface, tracing and letters), a unit that a never entry names
      on any line, a name never_spelling_0139 does not read as a tune winding (raw, the segment as written, else
      the unit's norm() form), or the whole scroll, is refused even when no entry binds it there (an entry spent,
      renamed, missing, or listed for other lines only). A segment that holds no letter or digit ('.', '-', a
      blank) is the whole scroll.
    A unit whose scroll field is not the scroll PHerc0139 is left alone only when that field is a registered scroll
    written as one digit run and the unit passes checks (b), (c) and (e) (_reads_as_0139; `whole` is the unit and
    `written` its two fields as written). Every other unit is refused or read whole as a PHerc0139 name:
    PHerc0139_w045, a bare w045, w045/layers, 139/w045, PHerc0139.1/w031 and x/20250108000005-w030_2025010818 are
    refused."""
    scroll, seg = unit
    entries = load_reserved() if entries is None else entries
    if not _names_something(seg):
        seg = None
        unit = (scroll, None)
    if canonical_scroll(scroll) != "pherc0139":
        why = _unit_reason_0139(unit, entries, raw, whole, written)
        return [f"never read: {NEVER_READ_RULE} ({why})"] if why and line in NEVER_READ_LINES else []
    named = [e for e in never_entries_0139(entries) if _touches(unit, e)]
    out, bound = [], False
    for e in named:
        if not _binds(e, line, family):
            continue
        bound = True
        if e.get("state") != "reserved":
            out.append(f"{e.get('state')} by {e['id']} ({e['source']}): " + (e.get("never_read") or NEVER_READ_RULE))
    spelling = _unit_reason_0139(unit, entries, raw, whole, written) if seg is not None else None
    listed = seg is None or bool(named) or bool(spelling)
    if not bound and listed and line in NEVER_READ_LINES:
        ids = ", ".join(sorted(e["id"] for e in named))
        out.append("never read: " + NEVER_READ_RULE + (f" (named by {ids})" if ids else "")
                   + (f" ({spelling})" if spelling and not ids else "")
                   + ("; the whole scroll holds them" if seg is None else ""))
    return out


def guard(line, train=(), dev=(), test=(), family=None, entries=None, purpose="claim", method=None, reuse_log=None,
          freezes=None, disclosures=None, git_time=None):
    """Problems with a training plan for one line (and trainer family): reserved data in train or dev, no-train data
    in train, spent data offered as a test, and test data that is also in train or dev. Plain sentences; empty
    means clean. A plan that names no family is bound by every entry of its line.

    Never-read windings (11 Nov 2026): PHerc0139 w030, w035, w039, w040 and w041 to w059 in train or dev are a
    problem on every line, whatever state their registry entries are in (never_read_0139): spent, as
    ink-0139-holdout-geometry is since Chase's ruling of 11 Nov, does not make them usable.

    Method-level spending (3 Nov 2026): with purpose "dev" and method (kit.testsites.resolve_method's dict, for the
    named method under test), spent data offered as a test is no problem when kit testsites' rule allows the reuse (the
    entry records spent_by, the method was frozen before every read on this line, nothing is on the never list or
    held by a live freeze) and reuse_log records it; each such use is appended to disclosures (a list) instead.
    Purpose "claim", the default, keeps the rule that a spent test stays spent."""
    if line not in LINES or line == "*":
        raise TrainSmartError(f"line must be one of {LINES[:-1]}")
    entries = load_reserved() if entries is None else entries
    mine = [e for e in entries if _binds(e, line, family)]
    problems = []
    parts = {"train": [unit_of(x) for x in train], "dev": [unit_of(x) for x in dev], "test": [unit_of(x) for x in test]}
    for part, xs in (("train", train), ("dev", dev), ("test", test)):
        for x in xs:                    # check (d): a dict whose paired keys disagree names no one unit
            pair = _pair_problem(x)
            if pair:
                problems.append(f"{part} unit {x!r} is refused, since {pair}")
    raws = {"train": [(_raw_segment(x), _raw_unit(x), _written(x)) for x in train],
            "dev": [(_raw_segment(x), _raw_unit(x), _written(x)) for x in dev]}
    for part in ("train", "dev"):
        for u, (raw, whole, written) in zip(parts[part], raws[part]):
            for e in mine:
                if _touches(u, e) and (e["state"] == "reserved" or (e["state"] == "no-train" and part == "train")):
                    problems.append(f"{part} uses {_show(u)}, {e['state']} by {e['id']} ({e['source']}): {e['why']}")
            for why in never_read_0139(u, line, family, entries, raw, whole, written):  # state does not lift it
                problems.append(f"{part} uses {_show(u)}, {why}")
    if purpose not in ("claim", "dev"):
        raise TrainSmartError("purpose must be claim or dev")
    for u in parts["test"]:
        for e in mine:
            if e["state"] == "spent" and _touches(u, e):
                text = f"test uses {_show(u)}, spent by {e['id']} ({e['source']})"
                if purpose == "dev":
                    from . import testsites
                    site = {"scroll": u[0], "segments": [u[1]] if u[1] else ["*"], "lines": [line]}
                    ok, reason, reads = testsites.reuse_status(site, e, method, freezes, git_time=git_time,
                                                               entries=entries)
                    if ok and testsites.reuse_logged(reuse_log or [], e["id"], method, site):
                        if disclosures is not None:
                            disclosures.append(f"{text}: dev, reused; disclose {len(reads)} earlier read(s): "
                                               + "; ".join(testsites._show_read(r) for r in reads))
                        continue
                    problems.append(f"{text}: a spent test stays spent; "
                                    + ("a dev reuse is allowed once logged (kit testsites check --purpose dev "
                                       "--log-reuse PATH)" if ok else f"no dev reuse: {reason}"))
                    continue
                problems.append(f"{text}: a spent test stays spent")
        for part in ("train", "dev"):
            for v in parts[part]:
                if u[0] == v[0] and (u[1] is None or v[1] is None or u[1] == v[1]):
                    problems.append(f"test {_show(u)} is also in {part} ({_show(v)})")
    return sorted(set(problems))


def stale_drafts(entries=None, today=None):
    """Draft reservations older than the 5 days the 18 Oct 2026 rule allows: freeze them into their test or release."""
    entries = load_reserved() if entries is None else entries
    today = today or datetime.now(timezone.utc).date()
    out = []
    for e in entries:
        if e.get("draft") and e.get("reserved_on"):
            age = (today - datetime.strptime(e["reserved_on"], "%Y-%m-%d").date()).days
            if age > DRAFT_DAYS:
                out.append({"id": e["id"], "reserved_on": e["reserved_on"], "days": age})
    return out


def _show(u):
    return u[0] + (f"/{u[1]}" if u[1] else "")


_NAME_SEP = re.compile(r"[\s._/:-]+")
_WINDING = re.compile(r"w\d{3}")


def entry_names(entry_ids, entries=None):
    """{entry id: (names, windings)} for the given registry entries: norm() of every listed segment and alias key, and
    the bare winding names (wNNN) among the segments. Scripts that keep their own refusal list read the registry
    through this and names_hit, so every spelling the registry lists is refused there too (3 Nov 2026). An id that
    is not in the registry is left out."""
    entries = load_reserved() if entries is None else entries
    out = {}
    for e in entries:
        if e.get("id") in entry_ids:
            segs = [str(s) for s in e.get("segments") or [] if s != "*"]
            names = {norm(s) for s in segs} | {norm(a) for a in (e.get("aliases") or {})}
            out[e["id"]] = (names, {s.lower() for s in segs if _WINDING.fullmatch(s.lower())})
    return out


def whole_names(name):
    """norm() of a name, of each of its path parts and of each part without its file extension: the forms a listed
    spelling is compared with ('ink/0139/w017_2025010815.zarr' gives w0172025010815 among them). Backslashes count
    as path separators."""
    s = str(name).replace("\\", "/")
    pieces = [p for p in s.split("/") if p]
    return {norm(s)} | {norm(p) for p in pieces} | {norm(p.split(".", 1)[0]) for p in pieces if p.split(".", 1)[0]}


_TOKEN_SEP = re.compile(r"[^0-9a-z]+")


def name_tokens(name):
    """The parts of a name, lower case, between start, end and any run of characters other than letters and digits
    ('/', '\\', '.', '-', '_', ':', blanks, '+', ',' and the like)."""
    return tuple(t for t in _TOKEN_SEP.split(str(name).lower()) if t)


def token_hits(name, scroll, entries=None):
    """Ids of the registry entries of `scroll` (any state) that name `name` by token: a listed segment, an alias key
    or a bare winding, after norm, equal to a run of whole parts of the name joined together, so a suffix, a prefix
    or a missing separator does not hide it (w017_2025010815_ink.tif, pherc0139-w017-native_layers,
    ink\\0139\\w017_2025010815, pherc0139w030_ink.tif). Only the alias table can overrule a match: an entry's
    `alias_distinct` names are other segments that start like an alias key, and a match inside a longer run that
    equals one of them does not count (pherc0139-w028_2025010836, the tune winding w028, is not the alias
    pherc0139-w028, which is public w044). Matches of other entries never hide one another."""
    entries = load_reserved() if entries is None else entries
    toks = name_tokens(name)
    if not toks:
        return set()
    owners, distinct = {}, set()
    for e in entries:
        if canonical_scroll(e.get("scroll", "")) != canonical_scroll(scroll):
            continue
        for sp in [str(x) for x in e.get("segments") or [] if x != "*"] + [str(a) for a in e.get("aliases") or {}]:
            if norm(sp):
                owners.setdefault(norm(sp), set()).add(e.get("id"))
        distinct |= {norm(sp) for sp in e.get("alias_distinct") or [] if norm(sp)}
    runs = [(i, j, "".join(toks[i:j])) for i in range(len(toks)) for j in range(i + 1, len(toks) + 1)]
    shield = [(i, j) for i, j, joined in runs if joined in distinct]
    hits = set()
    for i, j, joined in runs:
        if joined in owners and not any(a <= i and j <= b and (b - a) > (j - i) for a, b in shield):
            hits |= owners[joined]
    return hits


def names_hit(name, entry_ids, entries=None):
    """Sorted ids of the given registry entries that name `name`: by whole_names (the whole name, a path part, or a
    part without its extension, after norm), or by token_hits (a listed spelling, alias key or bare winding equal to
    a run of whole parts of the name, unless the alias table's alias_distinct names a longer run). Empty means no
    listed spelling matches."""
    entries = load_reserved() if entries is None else entries
    s = str(name)
    whole = whole_names(s)
    mine = entry_names(entry_ids, entries)
    scrolls = {canonical_scroll(e.get("scroll", "")) for e in entries if e.get("id") in mine}
    by_token = set().union(*(token_hits(s, sc, entries) for sc in scrolls)) if scrolls else set()
    return sorted(eid for eid, (names, _winds) in mine.items() if whole & names or eid in by_token)


def guard_or_exit(line, train=(), dev=(), test=(), family=None, entries=None):
    problems = guard(line, train, dev, test, family, entries)
    if problems:
        raise SystemExit("trainsmart guard refused the plan:\n  " + "\n  ".join(problems))


# Scripts that fetch or load PHerc0139 windings without a training plan never reach guard: older job scripts and
# saved records that name the never-read windings in their own fetch lists (a note of the source repository,
# "Committed scripts and specs ... that name the four windings"). Coordinator's ruling, 11 Nov 2026, applying Chase's
# standing 28 Oct rule: each such script refuses at its own fetch or load, through this one helper and the one list
# above (NEVER_READ_0139); a test of the source repository fails when one of the guarded scripts it lists stops
# calling it, and checks that the guards fire before any read.
_WHOLE_WINDING = re.compile(r"(?<![0-9a-z])w\d{3}(?![0-9])")
# A two-digit winding (w45) after a separator, the start or a digit, never a letter: never_read_names_0139 also reads
# the name with it padded to three digits (w045), so a two-digit spelling is refused as the three-digit one is
# (review note 2 of PR #3941, 12 Nov 2026). The padded reading only ever adds refusals.
_TWO_DIGIT_WINDING = re.compile(r"(?<![a-z])w(\d{2})(?![0-9])")
NEVER_READ_SCRIPT_RULE = ("refused at the script's own fetch or load since 11 Nov 2026 (coordinator's ruling applying "
                          "that rule, a note of the source repository), whatever state the registry holds them in")


def _listed_spelling_0139(seg, entries):
    """Why a name a script will fetch or load names a PHerc0139 never-read winding, or None: the matcher that
    never_spelling_0139 was before it became allow-by-construction (PR #3851, 11 Nov 2026), kept for
    never_read_names_0139 only. Script names are paths, bucket prefixes and dataset keys, which the
    allow-by-construction rule refuses even for a tune winding, so here a name is refused when it holds, as
    written: characters outside ASCII after NFKC; a spelling a never entry lists (names_hit); an organizers'
    name, as a run of whole parts, whose public window is on the list or names none (the Hugging Face names of
    tune w028 and w029 shielded); a w-number on the list inside any part, or one glued to a bucket stamp; or
    several w-numbers whose span holds one."""
    if not seg:
        return None
    from . import testsites as T        # at call time: kit/testsites.py imports this module
    entries = load_reserved() if entries is None else entries
    low = unicodedata.normalize("NFKC", str(seg)).lower()
    if any(not ch.isascii() for ch in low):
        return (f"{seg!r} has characters outside ASCII after NFKC, so it cannot be shown to avoid "
                f"{NEVER_READ_0139_TEXT}")
    never_ids = [e["id"] for e in never_entries_0139(entries)]
    hits = names_hit(seg, never_ids, entries) if never_ids else []
    if hits:
        return f"{seg} is a spelling listed by {', '.join(hits)}"
    toks = name_tokens(low)
    runs = [(i, j, "".join(toks[i:j])) for i in range(len(toks)) for j in range(i + 1, len(toks) + 1)]
    distinct = {norm(x) for e in entries if canonical_scroll(e.get("scroll", "")) == "pherc0139"
                for x in e.get("alias_distinct") or [] if norm(x)}
    distinct |= {norm("pherc0139-" + stem) for stem in TUNE_STEMS_0139 if int(stem[1:4]) in AMBIGUOUS_TUNE_0139}
    shield = [(i, j) for i, j, joined in runs if joined in distinct]
    covered, named = set(), set()
    for key, public in T._table_0139(entries).items():
        k = T._alnum(key)
        for i, j, joined in runs:
            if not k or joined != k or any(a <= i and j <= b and (b - a) > (j - i) for a, b in shield):
                continue
            nums = [int(x) for x in T._NUMS.findall(str(public).lower())]
            if not nums or any(n in NEVER_READ_0139 for n in nums):
                return f"{seg} carries the organizers' name {key}, public {public}"
            covered |= set(range(i, j))
            named |= set(nums)
    for t, tok in enumerate(toks):
        if t in covered:
            continue
        for m in T._W_RUN.finditer(tok):
            d = m.group(1)
            if len(d) == 3 or len(d) >= 9:          # wNNN, or wNNN glued to a bucket stamp (norm removed the _)
                num = int(d[:3])
                if num in NEVER_READ_0139:
                    return f"{seg} names w{num:03d}"
                named.add(num)
    inside = [n for n in range(min(named), max(named) + 1) if n in NEVER_READ_0139] if len(named) > 1 else []
    if inside:
        return f"{seg} names windows w{min(named):03d} to w{max(named):03d}, a span that holds w{inside[0]:03d}"
    return None


def never_read_names_0139(names, line="surface", entries=None):
    """The names among `names` that are PHerc0139 never-read windings, one sentence each (empty: none is). For a
    script about to fetch or load PHerc0139 data outside a training plan. `names` are what it will fetch or load, in
    any of the forms scripts keep: a winding number (30), a bare id (w030), a segment folder
    (20250108000005-w030_2025010818), a bucket or file path that holds one, a dataset key (0139-w030,
    pherc0139-w017). The caller passes PHerc0139 names only: another scroll's w030 is not this rule's business.
    A name is never read when
      a whole winding id wNNN inside it, or a two-digit wNN read as w0NN (w45, pherc0139-w45), is on
      NEVER_READ_0139 (the list alone, with no registry, so a missing,
      spent or renamed entry changes nothing), or
      _listed_spelling_0139 reads it as a never-read winding (a spelling a never entry lists, an organizers' name
      whose public window is on the list, so pherc0139-w017, the Hugging Face name of public w030, is caught, a
      w-number glued to a bucket stamp, or a span that holds one).
    It does not use never_spelling_0139, which is allow-by-construction for training plan units and refuses every
    path and dataset key, tune windings' included; the guarded scripts pass such names."""
    if line not in NEVER_READ_LINES:
        raise TrainSmartError(f"line must be one of {NEVER_READ_LINES}")
    entries = load_reserved() if entries is None else entries
    out = []
    for name in names:
        s = str(name) if isinstance(name, str) or not hasattr(name, "__index__") else f"w{int(name):03d}"
        padded = _TWO_DIGIT_WINDING.sub(r"w0\1", s.lower())    # w45, pherc0139-w45, 0139w45 read as w045
        winds = sorted(w for w in set(_WHOLE_WINDING.findall(s.lower())) | set(_WHOLE_WINDING.findall(padded))
                       if int(w[1:]) in NEVER_READ_0139)
        spelling = _listed_spelling_0139(s, entries) or (_listed_spelling_0139(padded, entries)
                                                         if padded != s.lower() else None)
        if winds or spelling:
            out.append(f"{s}: " + (", ".join(winds) if winds else spelling)
                       + (f" ({spelling})" if winds and spelling else ""))
    return out


def refuse_never_read_0139(names, line, what, entries=None):
    """Exit before `what` (the script and its step, for the message) fetches or loads a PHerc0139 never-read winding
    among `names` (never_read_names_0139). Call it where the script resolves which windings it will read, before any
    network or file read; it returns None when no name is never read."""
    bad = never_read_names_0139(names, line, entries)
    if bad:
        raise SystemExit(f"refused: {what} would read PHerc0139 windings that are never read. {NEVER_READ_RULE}; "
                         f"{NEVER_READ_SCRIPT_RULE}:\n  " + "\n  ".join(bad))


def plan_units(plan):
    """train, dev and test unit lists from a plan JSON: {"train": [...], "dev": [...], "test": [...]} or a crops
    plan {"crops": {"train": [{"sample": ...}], "dev": [...]}} (Lasagnetta's)."""
    src = plan.get("crops", plan)
    return tuple(src.get(k, []) for k in ("train", "dev", "test"))


# ---------------------------------------------------------------- command line


def _ids(s):
    return [x for x in re.split(r"[,\s]+", s or "") if x]


def _rules(a):
    return {"patience": a.patience, "min_delta": a.min_delta, "min_evals": a.min_evals,
            "overfit_evals": a.overfit_evals, "cooldown_frac": a.cooldown_frac}


def add_arguments(p):
    sub = p.add_subparsers(dest="action", required=True)

    def rules(q):
        q.add_argument("--metric")
        q.add_argument("--mode", choices=("max", "min"))
        q.add_argument("--patience", type=int, default=DEFAULTS["patience"])
        q.add_argument("--min-delta", type=float, default=DEFAULTS["min_delta"])
        q.add_argument("--min-evals", type=int, default=DEFAULTS["min_evals"])
        q.add_argument("--overfit-evals", type=int, default=DEFAULTS["overfit_evals"])
        q.add_argument("--cooldown-frac", type=float, default=DEFAULTS["cooldown_frac"])
        q.add_argument("--json", action="store_true")

    q = sub.add_parser("replay", help="what the rules would have done on one finished run's dev curve")
    q.add_argument("progress")
    rules(q)
    q = sub.add_parser("audit", help="replay over many runs: steps saved and dev given up")
    q.add_argument("paths", nargs="+")
    q.add_argument("--grid", action="store_true", help="also try patience 1 to 4 and min-delta 0 to 0.005")
    rules(q)
    q = sub.add_parser("tune", help="pick a trainer family's stop rule from its past dev curves (Smart(family=) "
                       "then uses it)")
    q.add_argument("paths", nargs="+")
    q.add_argument("--family", required=True, help="the family name the trainer passes to Smart")
    q.add_argument("--metric")
    q.add_argument("--mode", choices=("max", "min"))
    q.add_argument("--max-given-up", type=float, default=TUNE_MAX_GIVEN_UP)
    q.add_argument("--min-runs", type=int, default=TUNE_MIN_RUNS)
    q.add_argument("--source", default="", help="where the curves live, such as their bucket prefix")
    q.add_argument("--write", action="store_true", help=f"record the pick in {FAMILIES.relative_to(ROOT)}")
    q.add_argument("--families", default=str(FAMILIES))
    q.add_argument("--json", action="store_true")
    q = sub.add_parser("learn", help="write RUN_DIR/learned.json and add the run to the journal")
    q.add_argument("run_dir")
    q.add_argument("--family", help="the trainer and recipe family, such as lasstudent or inkx-3d (default: none)")
    q.add_argument("--run", help="run name (default: the folder name)")
    q.add_argument("--source", help="where the curve lives, recorded in the journal, such as its bucket key "
                   "(default: the progress file's path)")
    q.add_argument("--journal", default=str(JOURNAL))
    q.add_argument("--no-journal", action="store_true")
    rules(q)
    q = sub.add_parser("advise", help="what the journal's runs of one family say about the next run")
    q.add_argument("--family", required=True)
    q.add_argument("--journal", default=str(JOURNAL))
    q.add_argument("--json", action="store_true")
    q = sub.add_parser("guard", help="refuse reserved test data in training or dev, and spent data as a test")
    q.add_argument("--line", required=True, choices=LINES[:-1])
    q.add_argument("--train", default="")
    q.add_argument("--dev", default="")
    q.add_argument("--test", default="")
    q.add_argument("--plan", help="a plan JSON (train, dev, test lists, or a crops plan)")
    q.add_argument("--family", help="the trainer family (entries for other families do not bind it)")
    q.add_argument("--purpose", choices=("claim", "dev"), default="claim", help="claim (default): spent data is "
                   "never a test; dev: spent test data may be reused by a method frozen before its reads, once the "
                   "reuse is logged (kit testsites check --purpose dev --log-reuse), and is disclosed (3 Nov 2026)")
    q.add_argument("--method-frozen", metavar="REF", help="with --purpose dev: the record that froze the method, "
                   "committed on the default branch and listing it (a freeze id whose methods field holds NAME, a "
                   "docs/prereg/ file with a 'Methods: NAME' line, or a commit such a freeze record cites)")
    q.add_argument("--method", metavar="NAME", help="with --purpose dev (required): the method's name")
    q.add_argument("--json", action="store_true")
    q = sub.add_parser("reserved", help="list the reserved and spent data the guard knows")
    q.add_argument("--line", choices=LINES)
    q.add_argument("--json", action="store_true")
    q = sub.add_parser("stop", help="ask a run to stop now: it scores dev once more, keeps its best checkpoint, "
                       "uploads and exits (runs using kit trainsmart's Smart; they look about once a minute)")
    q.add_argument("run", nargs="?", help="the run name (kit hfjobs --run, or RUN/CONFIG for one config of a sweep)")
    q.add_argument("--reason", default="", help="a few words, kept in the run's learned.json")
    q.add_argument("--local", metavar="OUT", help="a local run: write OUT/STOP instead of the bucket key")
    q.add_argument("--clear", action="store_true", help="withdraw the request")
    q.add_argument("--list", action="store_true", help="list the stop requests in the bucket")
    q.add_argument("--now", action="store_true", help="also cancel the run's HF Jobs at once, for a trainer that does "
                   "not use kit trainsmart (it keeps only what it already uploaded)")
    q.add_argument("--bucket", help="the private bucket (default SCROLLS_HF_BUCKET, required for this command)")


def _print_replay(r, say):
    say(f"{r.get('run', '')} {r['metric']} ({r['mode']}): {r['evals']} evaluations to step {r.get('last_step')}")
    say(f"  stop at {r['stop_step']} ({r['reason']}); saved {r['steps_saved_frac']:.0%} of steps")
    say(f"  best {r['best']:.4f} at {r['best_step']}, kept {r['kept']:.4f} at {r['kept_step']}, given up "
        f"{r['given_up']:.4f}; final {r['final']:.4f}")


def run(a, say=print):
    try:
        if a.action == "replay":
            rows = read_progress(a.progress)
            m = pick_metric(rows, a.metric)
            r = replay(rows, m, a.mode, **_rules(a))
            r["run"] = run_name(a.progress)
            say(json.dumps(r, indent=1)) if a.json else _print_replay(r, say)
        elif a.action == "audit":
            files = progress_files(a.paths)
            res = audit(files, a.metric, a.mode, **_rules(a))
            if a.grid:
                res["grid"] = grid(files, a.metric, a.mode, cooldown_frac=a.cooldown_frac)
            if a.json:
                say(json.dumps(res, indent=1))
            else:
                say(f"{'run':28s} {'evals':>5s} {'stop':>7s} {'saved':>6s} {'best':>7s} {'kept':>7s} {'given':>7s}  why")
                for r in res["runs"]:
                    say(f"{r['run'][:28]:28s} {r['evals']:5d} {r['stop_step']:7d} {r['steps_saved_frac']:6.0%} "
                        f"{r['best']:7.4f} {r['kept']:7.4f} {r['given_up']:7.4f}  {r['reason'][:60]}")
                say(f"{res['counted']} runs ({len(res['skipped'])} with under 3 evaluations left out): "
                    f"{res['steps_saved_frac']:.0%} of steps saved, {res['stopped_early']} stopped early "
                    f"({res['stopped']} hit a rule), dev given up "
                    f"median {res['median_given_up']}, max {res['max_given_up']}")
                for g in res.get("grid", []):
                    say(f"  patience {g['patience']} min-delta {g['min_delta']}: saved {g['steps_saved_frac']:.0%}, "
                        f"given up median {g['median_given_up']} max {g['max_given_up']}, "
                        f"{g['runs_giving_up_over_0.005']} runs over 0.005")
        elif a.action == "tune":
            res = tune(progress_files(a.paths), a.metric, a.mode, max_given_up=a.max_given_up, min_runs=a.min_runs)
            if a.write and res.get("pick"):
                res["written"] = write_family(a.family, res, a.source or " ".join(a.paths), a.families,
                                              a.metric, a.mode)
            if a.json:
                say(json.dumps(res, indent=1))
            else:
                for g in res["grid"]:
                    say(f"  patience {g['patience']} min-delta {g['min_delta']}: saved {g['steps_saved_frac']:.0%}, "
                        f"given up max {g['max_given_up']}")
                p = res.get("pick")
                say(f"{a.family}: " + (f"patience {p['patience']}, min-delta {p['min_delta']}; " if p else "")
                    + res["why"] + ("; written" if res.get("written") else ""))
        elif a.action == "learn":
            d = Path(a.run_dir)
            f = d / "progress.jsonl" if d.is_dir() else d
            rows = read_progress(f)
            res = learned(rows, a.metric, a.mode, **_rules(a))
            name = a.run or run_name(f)
            if d.is_dir():
                (d / "learned.json").write_text(json.dumps(res, indent=1) + "\n")
            if not a.no_journal:
                append_journal(journal_line(res, name, a.family, a.source or f), a.journal)
            if a.json:
                say(json.dumps(res, indent=1))
            else:
                say(f"{name}: best {res['best']['value']:.4f} at {res['best']['step']}, final "
                    f"{res['final']['value']:.4f}, flat from {res['flat_from']}")
                for t in res["advice"]:
                    say(f"  - {t}")
        elif a.action == "advise":
            res = advise(a.family, a.journal)
            if a.json:
                say(json.dumps(res, indent=1))
            else:
                say(f"{res['family']}: {res['runs']} runs in the journal")
                for t in res["advice"]:
                    say(f"  - {t}")
        elif a.action == "guard":
            train, dev, test = _ids(a.train), _ids(a.dev), _ids(a.test)
            if a.plan:
                pt, pd, pe = plan_units(json.loads(Path(a.plan).read_text()))
                train, dev, test = train + list(pt), dev + list(pd), test + list(pe)
            method, rows, disclosures = None, [], []
            if a.purpose == "dev":
                from . import testsites
                if not a.method_frozen or not a.method:
                    raise TrainSmartError("--purpose dev needs --method NAME and --method-frozen REF")
                try:
                    method = testsites.resolve_method(a.method_frozen, a.method)
                except testsites.SitesError as exc:
                    raise TrainSmartError(str(exc)) from exc
                try:
                    rows = testsites.load_reuse_log()
                except testsites.SitesError as exc:
                    raise TrainSmartError(str(exc)) from exc
            elif a.method_frozen or a.method:
                raise TrainSmartError("--method-frozen and --method go with --purpose dev")
            problems = guard(a.line, train, dev, test, a.family, purpose=a.purpose, method=method, reuse_log=rows,
                             disclosures=disclosures)
            if a.json:
                rep_ = {"line": a.line, "ok": not problems, "problems": problems}
                if a.purpose == "dev":
                    rep_["disclose"] = disclosures
                say(json.dumps(rep_, indent=1))
            else:
                for d in disclosures:
                    say("disclose: " + d)
                say(("clean: no reserved data in train or dev, no spent data as a test" if not disclosures else
                     "no reserved data in train or dev; spent test data reused as dev (not held out), disclosed "
                     "above")
                    if not problems else "refused:\n  " + "\n  ".join(problems))
            return EXIT_REFUSED if problems else EXIT_OK
        elif a.action == "reserved":
            es = [e for e in load_reserved() if not a.line or a.line in e["lines"] or "*" in e["lines"]]
            stale = stale_drafts(es)
            if a.json:
                say(json.dumps({"entries": es, "stale_drafts": stale}, indent=1))
            else:
                for e in es:
                    say(f"{e['state']:8s} {','.join(e['lines']):22s} {e['scroll']}/{','.join(e.get('segments') or ['*'])}"
                        f"  {e['id']}" + (f" [{','.join(e['families'])}]" if e.get("families") else "")
                        + (" DRAFT" if e.get("draft") else ""))
                for d in stale:
                    say(f"past the 5-day rule: {d['id']} (reserved {d['reserved_on']}, {d['days']} days): "
                        "freeze it into its test or release it")
        elif a.action == "stop":
            if a.list:
                from huggingface_hub import HfApi
                bid = a.bucket or os.environ.get("SCROLLS_HF_BUCKET") or ""
                keys = [f.path for f in HfApi().list_bucket_tree(bid, prefix=STOP_PREFIX, recursive=True)
                        if f.type == "file"]
                say("\n".join(k[len(STOP_PREFIX) + 1:-len(".json")] for k in keys) if keys else "no stop requests")
                return EXIT_OK
            if not a.run and not a.local:
                raise TrainSmartError("name the run (or --local OUT, or --list)")
            where = request_stop(a.run, a.reason, a.bucket, out=a.local, clear=a.clear)
            if a.clear:
                say(f"stop request withdrawn: {where}")
            elif a.now:
                ids = cancel_jobs(a.run)
                say(f"stop requested ({where}) and {len(ids)} Job(s) cancelled now: {', '.join(ids) or 'none running'}")
            else:
                say(f"stop requested: {where}. A run using kit trainsmart sees it within about a minute, scores dev "
                    f"once more, keeps its best checkpoint, uploads and exits; a trainer that does not use it does "
                    f"not see it (cancel its Job with hf jobs cancel, keeping only what it already uploaded)")
    except (TrainSmartError, OSError, ValueError) as exc:
        print(f"kit trainsmart: {exc}", file=sys.stderr)
        return EXIT_USAGE
    return EXIT_OK


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit trainsmart", description=__doc__.split("\n")[0])
    add_arguments(p)
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
