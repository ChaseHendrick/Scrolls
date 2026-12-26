"""scripts/zerogpu/spend: the batch sizing math, the reset wait, the resume filter, the grid, the dry run and
the stops, all with stand-ins for the clock, the quota, the Space and the ledger. No network, no GPU."""
import importlib.util
import io
import json
import os
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SPEND = os.path.abspath(os.path.join(HERE, "..", "scripts", "zerogpu", "spend.py"))


def _load():
    """Load scripts/zerogpu/spend.py by path, the way this repo's tests load scripts (no package needed)."""
    spec = importlib.util.spec_from_file_location("zerogpu_spend", SPEND)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SP = _load()


def block(z0, y0=10, x0=20, n=64, **kw):
    d = {"z0": z0, "y0": y0, "x0": x0, "n": n}
    d.update(kw)
    return d


def quota(remaining, resets_at=None):
    return {"base": 2400.0, "remaining": float(remaining), "resets_at": resets_at}


def fixed_quota(remaining):
    return lambda api: quota(remaining)


def quota_at(values):
    """A read_quota stand-in returning the given quota dicts in order, one per call."""
    it = iter(values)
    return lambda api: next(it)


class FakeSpace:
    """A gradio_client Client stand-in: it records every /blocks call's parsed specs and serves one queued
    response per call, or raises the queued exception."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def predict(self, specs, api_name="/blocks"):
        self.calls.append((api_name, json.loads(specs)))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def make_response(folder, sts):
    """(zip path, meta json text) for the given per-block entries; each entry with a file gets that file in the
    zip, so the extraction path in spend_window is exercised on a real zip."""
    zpath = str(Path(folder) / "batch.zip")
    payloads = {}
    with zipfile.ZipFile(zpath, "w") as zf:
        for i, st in enumerate(sts):
            if st.get("file"):
                payloads[st["file"]] = f"payload {i} {st['file']}".encode()
                zf.writestr(st["file"], payloads[st["file"]])
    return zpath, json.dumps({"blocks": sts}), payloads


def ledger_rows(run_dir):
    p = Path(run_dir) / "ledger.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


class TestSizeBatch(unittest.TestCase):
    """size_batch: the batch is the smallest of the quota fit above the floor, the admit fit, the todo and the
    cap, and 0 whenever any of them says not even one block fits."""

    def test_the_floor_and_rate_bind(self):
        self.assertEqual(SP.size_batch(1000.0, 150.0, 100.0, 50, 16, 1.0, attach_s=20.0, admit=2.0), 8)

    def test_the_admit_factor_binds(self):
        self.assertEqual(SP.size_batch(100.0, 10.0, 1.0, 50, 16, 20.0, attach_s=20.0, admit=2.0), 1)

    def test_the_todo_binds(self):
        self.assertEqual(SP.size_batch(10000.0, 10.0, 1.0, 3, 16, 1.0, attach_s=0.0, admit=2.0), 3)

    def test_the_batch_cap_binds(self):
        self.assertEqual(SP.size_batch(10000.0, 10.0, 1.0, 50, 5, 1.0, attach_s=0.0, admit=2.0), 5)

    def test_zero_when_the_floor_eats_the_quota(self):
        self.assertEqual(SP.size_batch(100.0, 150.0, 22.0, 10, 16, 16.0), 0)

    def test_zero_when_nothing_admits(self):
        # 30 s left, admit 1.5 and one 20 s attach leave exactly 0 s of ask
        self.assertEqual(SP.size_batch(30.0, 0.0, 1.0, 10, 16, 20.0, attach_s=20.0, admit=1.5), 0)

    def test_zero_at_a_zero_rate(self):
        self.assertEqual(SP.size_batch(1000.0, 150.0, 0.0, 10, 16, 16.0), 0)

    def test_zero_at_a_zero_estimate(self):
        self.assertEqual(SP.size_batch(1000.0, 150.0, 22.0, 10, 16, 0.0), 0)

    def test_zero_on_a_negative_quota(self):
        self.assertEqual(SP.size_batch(-10.0, 150.0, 22.0, 10, 16, 16.0), 0)

    def test_the_admit_uses_one_attach_for_the_whole_call(self):
        # one attach of 20 s is subtracted once, not per block: 2 blocks ask 20 + 40 = 60 s and 1.5 times 60
        # fits in 110 s, while a third would ask 80 s and 1.5 times 80 does not
        self.assertEqual(SP.size_batch(110.0, 0.0, 1.0, 10, 16, 20.0, attach_s=20.0, admit=1.5), 2)

    def test_fractional_quota_floors_down(self):
        self.assertEqual(SP.size_batch(1000.5, 150.0, 22.1, 50, 40, 1.0, attach_s=20.0, admit=2.0), 38)

    def test_the_private_shape_still_sizes_the_same(self):
        # the numbers of the private original's first batch: 2400 s window, 150 s floor, 22 s per block
        self.assertEqual(SP.size_batch(2400.0, 150.0, 22.0, 50, 16, 16.0), 16)


class TestWaitForReset(unittest.TestCase):
    NOW = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)

    def fake_clock(self):
        slept = []

        def sleep(s):
            slept.append(s)
        return slept, sleep

    def test_sleeps_once_until_the_reset_plus_the_pad(self):
        slept, say = [], []

        def sleep(s):
            slept.append(s)
        rc = SP.wait_for_reset(quota(100.0, self.NOW + timedelta(hours=2)), 150.0,
                               say=say.append, sleep=sleep, now=self.NOW)
        self.assertEqual(rc, 7290.0)                 # 2 h plus the default 90 s pad
        self.assertEqual(slept, [7290.0])
        self.assertEqual(len(say), 1)

    def test_a_custom_pad_changes_only_the_pad(self):
        slept, sleep = self.fake_clock()
        rc = SP.wait_for_reset(quota(100.0, self.NOW + timedelta(hours=2)), 150.0,
                               say=lambda *a: None, sleep=sleep, now=self.NOW, pad_s=0.0)
        self.assertEqual((rc, slept), (7200.0, [7200.0]))

    def test_a_past_reset_returns_zero_and_sleeps_not(self):
        slept, sleep = self.fake_clock()
        say = []
        rc = SP.wait_for_reset(quota(100.0, self.NOW - timedelta(minutes=5)), 150.0,
                               say=say.append, sleep=sleep, now=self.NOW)
        self.assertEqual(rc, 0.0)
        self.assertEqual(slept, [])
        self.assertTrue(any("already past" in l for l in say))

    def test_an_unknown_reset_stops_rather_than_wait(self):
        slept, sleep = self.fake_clock()
        say = []
        rc = SP.wait_for_reset(quota(100.0, None), 150.0, say=say.append, sleep=sleep, now=self.NOW)
        self.assertIsNone(rc)
        self.assertEqual(slept, [])
        self.assertTrue(any("stopping instead of waiting" in l for l in say))

    def test_returns_exactly_the_seconds_slept(self):
        slept, sleep = self.fake_clock()
        resets = self.NOW + timedelta(seconds=3600)
        rc = SP.wait_for_reset(quota(10.0, resets), 150.0, say=lambda *a: None, sleep=sleep, now=self.NOW)
        self.assertEqual(rc, 3690.0)
        self.assertEqual(slept, [3690.0])


class TestGridBlocks(unittest.TestCase):
    def test_steps_by_n_over_the_z_range(self):
        self.assertEqual(SP.grid_blocks(0, 300, 100, 10, 20),
                         [{"z0": 0, "y0": 10, "x0": 20, "n": 100},
                          {"z0": 100, "y0": 10, "x0": 20, "n": 100},
                          {"z0": 200, "y0": 10, "x0": 20, "n": 100}])

    def test_the_last_block_may_run_past_the_end(self):
        blocks = SP.grid_blocks(0, 250, 100, 0, 0)
        self.assertEqual([b["z0"] for b in blocks], [0, 100, 200])

    def test_one_block_when_the_range_is_narrower_than_the_step(self):
        self.assertEqual(SP.grid_blocks(96, 150, 96, 5, 6), [{"z0": 96, "y0": 5, "x0": 6, "n": 96}])
        # a range at least as wide as two steps still starts the second block
        self.assertEqual([b["z0"] for b in SP.grid_blocks(96, 200, 96, 5, 6)], [96, 192])

    def test_an_empty_or_reversed_range_raises(self):
        with self.assertRaises(ValueError):
            SP.grid_blocks(100, 100, 64, 0, 0)
        with self.assertRaises(ValueError):
            SP.grid_blocks(200, 100, 64, 0, 0)

    def test_a_bad_side_raises(self):
        with self.assertRaises(ValueError):
            SP.grid_blocks(0, 300, 0, 0, 0)

    def test_grid_blocks_carry_no_min_ct(self):
        self.assertNotIn("min_ct", SP.grid_blocks(0, 100, 100, 0, 0)[0])


class TestDoneKeys(unittest.TestCase):
    def test_every_row_with_a_z0_covers_its_block(self):
        with TemporaryDirectory() as d:
            led = Path(d) / "ledger.jsonl"
            led.write_text(json.dumps({"z0": 0, "y0": 10, "x0": 20, "n": 64, "error": "boom"}) + "\n"
                           + json.dumps({"z0": 100, "y0": 10, "x0": 20, "n": 64, "tiles": 2}) + "\n")
            self.assertEqual(SP.done_keys(str(led)), {(0, 10, 20, 64), (100, 10, 20, 64)})

    def test_a_batch_error_row_is_ignored(self):
        with TemporaryDirectory() as d:
            led = Path(d) / "ledger.jsonl"
            led.write_text(json.dumps({"batch_error": "boom", "n_blocks": 2,
                                       "blocks": [[0, 10, 20, 64]], "quota_before": 100.0}) + "\n")
            self.assertEqual(SP.done_keys(str(led)), set())

    def test_a_missing_ledger_is_empty(self):
        self.assertEqual(SP.done_keys("/no/such/ledger.jsonl"), set())


class TestSpendWindow(unittest.TestCase):
    def setUp(self):
        self.d = TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.run_dir = str(Path(self.d.name) / "run")

    def spend(self, jobs, space, read_quota, floor_s=150.0, max_batch=16, rate_s=22.0, est_s=16.0, say=None):
        return SP.spend_window(jobs, self.run_dir, floor_s=floor_s, max_batch=max_batch, rate_s=rate_s,
                               est_s=est_s, api=None, client=space, read_quota=read_quota,
                               say=say if say is not None else (lambda *a: None))

    def test_skips_blocks_the_ledger_already_covers(self):
        led = Path(self.run_dir) / "ledger.jsonl"
        led.parent.mkdir(parents=True)
        led.write_text(json.dumps({"z0": 0, "y0": 10, "x0": 20, "n": 64, "tiles": 4, "gpu_s": 15.0}) + "\n")
        zpath, meta, _ = make_response(self.d.name, [dict(block(100), status="done", tiles=4, gpu_s=15.5)])
        space = FakeSpace([(zpath, meta)])
        summary = self.spend([block(0), block(100)], space, fixed_quota(2000.0))
        self.assertEqual(summary["planned"], 2)
        self.assertEqual(summary["todo"], 1)
        self.assertEqual(summary["done"], 1)
        self.assertIsNone(summary["stopped"])
        self.assertEqual(len(space.calls), 1)
        self.assertEqual(space.calls[0][1], [{"z0": 100, "y0": 10, "x0": 20, "n": 64, "min_ct": 0.02}])

    def test_a_block_keeps_its_own_min_ct(self):
        zpath, meta, _ = make_response(self.d.name, [dict(block(7), status="done")])
        space = FakeSpace([(zpath, meta)])
        self.spend([block(7, min_ct=0.05)], space, fixed_quota(2000.0))
        self.assertEqual(space.calls[0][1][0]["min_ct"], 0.05)

    def test_one_ledger_row_per_block_and_files_pulled_from_the_zip(self):
        sts = [dict(block(0), status="done", tiles=3, gpu_s=12.0, file="z0_y10_x20.npy"),
               dict(block(100), status="done", tiles=2, gpu_s=11.0, file="z100_y10_x20.npy")]
        zpath, meta, payloads = make_response(self.d.name, sts)
        space = FakeSpace([(zpath, meta)])
        summary = self.spend([block(0), block(100)], space, fixed_quota(2000.0))
        rows = ledger_rows(self.run_dir)
        self.assertEqual(len(rows), 2)
        for row, st in zip(rows, sts):
            self.assertEqual(row["z0"], st["z0"])
            self.assertEqual(row["batch"], 2)
            self.assertEqual(row["quota_before"], 2000.0)
            self.assertIn("wall_s", row)
            for k in ("tiles", "gpu_s", "file"):
                self.assertEqual(row[k], st[k])
            self.assertNotIn("status", row)
        self.assertEqual(summary["done"], 2)
        for name, data in payloads.items():
            self.assertEqual((Path(self.run_dir) / "blocks" / name).read_bytes(), data)

    def test_a_failed_batch_is_retried_and_its_blocks_stay_to_do(self):
        zpath, meta, _ = make_response(self.d.name, [dict(block(0), status="done"),
                                                     dict(block(100), status="done")])
        space = FakeSpace([ValueError("boom"), (zpath, meta)])
        summary = self.spend([block(0), block(100)], space, fixed_quota(2000.0))
        self.assertEqual(len(space.calls), 2)
        self.assertEqual(len(space.calls[0][1]), 2)       # the failed batch carried both blocks
        self.assertEqual(len(space.calls[1][1]), 2)       # and so did the retry
        rows = ledger_rows(self.run_dir)
        self.assertIn("batch_error", rows[0])
        self.assertEqual(summary["done"], 2)
        self.assertEqual(summary["batches"], 1)
        self.assertIsNone(summary["stopped"])

    def test_stops_at_the_first_quota_refusal(self):
        space = FakeSpace([RuntimeError("You have exceeded your requested GPU quota")])
        summary = self.spend([block(0)], space, fixed_quota(2000.0))
        self.assertTrue(summary["stopped"].startswith("quota refusal"))
        self.assertEqual(summary["done"], 0)
        rows = ledger_rows(self.run_dir)
        self.assertEqual(rows[0]["blocks"], [[0, 10, 20, 64]])

    def test_stops_after_three_failed_calls_in_a_row(self):
        space = FakeSpace([ValueError("boom")] * 4)
        summary = self.spend([block(0), block(100)], space, fixed_quota(2000.0))
        self.assertTrue(summary["stopped"].startswith("3 batch calls in a row failed"))
        self.assertEqual(len(space.calls), 3)
        self.assertEqual(len(ledger_rows(self.run_dir)), 3)

    def test_stops_at_the_floor_without_calling(self):
        space = FakeSpace([])
        summary = self.spend([block(0)], space, fixed_quota(100.0))
        self.assertTrue(summary["stopped"].startswith("floor 150 s reached"))
        self.assertEqual(space.calls, [])
        self.assertEqual(summary["done"], 0)

    def test_stops_when_the_quota_is_unreadable(self):
        space = FakeSpace([])
        summary = self.spend([block(0)], space, lambda api: None)
        self.assertTrue(summary["stopped"].startswith("quota unreadable"))
        self.assertEqual(space.calls, [])

    def test_the_learned_rate_is_what_the_batch_used_per_block(self):
        zpath, meta, _ = make_response(self.d.name, [dict(block(0), status="done")])
        summary = self.spend([block(0)], FakeSpace([(zpath, meta)]), quota_at([quota(2000.0), quota(1900.0)]))
        self.assertEqual(summary["rate_s"], 100.0)
        self.assertEqual(summary["quota_spent_s"], 100.0)
        self.assertEqual(summary["quota_left_s"], 1900.0)

    def test_the_learned_rate_never_rises_past_the_cap(self):
        zpath, meta, _ = make_response(self.d.name, [dict(block(0), status="done")])
        summary = self.spend([block(0)], FakeSpace([(zpath, meta)]), quota_at([quota(2000.0), quota(1500.0)]))
        self.assertEqual(summary["rate_s"], 120.0)

    def test_the_learned_rate_never_drops_below_the_estimate(self):
        zpath, meta, _ = make_response(self.d.name, [dict(block(0), status="done")])
        summary = self.spend([block(0)], FakeSpace([(zpath, meta)]), quota_at([quota(2000.0), quota(1990.0)]))
        self.assertEqual(summary["rate_s"], 16.0)

    def answer(self, name, sts, files):
        """(zip path, meta) of one answer, with only `files` in the zip."""
        zpath = str(Path(self.d.name) / name)
        with zipfile.ZipFile(zpath, "w") as zf:
            for f in files:
                zf.writestr(f, f"bytes of {f}")
        return zpath, json.dumps({"blocks": sts})

    def test_lost_blocks_go_again_and_are_never_called_done(self):
        jobs = [block(z) for z in (0, 100, 200, 300)]
        sts = [dict(block(z), status="done", file=f"{z}.npy") for z in (0, 100, 200, 300)]
        said = []
        # The first answer names one block, whose file is not in the zip; the second brings two of the four.
        space = FakeSpace([self.answer("1.zip", sts[:1], []), self.answer("2.zip", sts[:2], ["0.npy", "100.npy"])])
        summary = self.spend(jobs, space, fixed_quota(2000.0), say=lambda *a: said.append(" ".join(map(str, a))))
        self.assertEqual([len(c[1]) for c in space.calls], [4, 4])           # sent twice, not for ever
        self.assertEqual((summary["done"], summary["lost"]), (2, 2))
        self.assertIn("2 blocks have no result after 2 tries", summary["stopped"])
        self.assertNotIn("complete", SP.handoff_text(summary, "a/b", "run", 150.0))
        self.assertIn("came back without a result", " ".join(said))
        rows = ledger_rows(self.run_dir)
        self.assertEqual([r["lost"] for r in rows if "lost" in r],
                         [[[z, 10, 20, 64] for z in (0, 100, 200, 300)], [[200, 10, 20, 64], [300, 10, 20, 64]]])
        self.assertEqual(sorted(p.name for p in (Path(self.run_dir) / "blocks").iterdir()), ["0.npy", "100.npy"])
        space = FakeSpace([self.answer("3.zip", sts[2:], ["200.npy", "300.npy"])])    # a rerun sends just these
        summary = self.spend(jobs, space, fixed_quota(2000.0))
        self.assertEqual([b["z0"] for b in space.calls[0][1]], [200, 300])
        self.assertEqual((summary["done"], summary["lost"], summary["stopped"]), (2, 0, None))
        (Path(self.run_dir) / "blocks" / "0.npy").unlink()                    # a ledger that names a missing file
        self.spend(jobs, FakeSpace([]), fixed_quota(2000.0), say=said.append)
        self.assertIn("1 blocks are done in", said[-1])

    def test_an_answer_that_cannot_be_read_is_a_failed_batch(self):
        good = self.answer("ok.zip", [dict(block(0), status="done", file="0.npy")], ["0.npy"])
        for bad in ((good[0], "not json"), (good[0], json.dumps({"other": 1})), (good[0], json.dumps({"blocks": 3}))):
            with TemporaryDirectory() as d:
                self.run_dir = d
                space = FakeSpace([bad, good])
                summary = self.spend([block(0)], space, fixed_quota(2000.0))
                self.assertEqual((summary["done"], summary["stopped"], len(space.calls)), (1, None, 2))
                self.assertIn("batch_error", ledger_rows(d)[0])

    def test_one_bad_entry_or_damaged_file_does_not_send_the_good_blocks_again(self):
        sts = [None, {"z0": 0}, dict(block(0), status="done", file="0.npy"), dict(block(100), status="done", file="100.npy"),
               dict(block(200), status="error", error={"why": 1}), dict(block(0), status="error", error="late")]
        path, meta = self.answer("1.zip", sts, ["0.npy", "100.npy"])
        raw = bytearray(Path(path).read_bytes())
        raw[raw.index(b"bytes of 100.npy")] ^= 1                             # its checksum no longer fits
        Path(path).write_bytes(raw)
        again = self.answer("2.zip", [dict(block(100), status="done", file="100.npy")], ["100.npy"])
        space = FakeSpace([(path, meta), again])
        summary = self.spend([block(0), block(100), block(200)], space, fixed_quota(2000.0))
        self.assertEqual([b["z0"] for b in space.calls[1][1]], [100])
        self.assertEqual((summary["done"], summary["error"], summary["lost"], summary["stopped"]), (2, 1, 0, None))
        self.assertEqual((Path(self.run_dir) / "blocks" / "100.npy").read_text(), "bytes of 100.npy")
        with TemporaryDirectory() as d:                                      # no zip at all: its file is lost
            self.run_dir = d
            space = FakeSpace([(__file__, again[1])] * 2)
            self.assertEqual(self.spend([block(100)], space, fixed_quota(2000.0))["lost"], 1)

    def test_two_blocks_never_share_one_file(self):
        def st(z):
            return dict(block(z), status="done", file="out.npy")
        jobs = [block(0), block(100)]
        space = FakeSpace([self.answer("1.zip", [st(0)], ["out.npy"]), self.answer("2.zip", [st(100)], ["out.npy"])])
        self.assertEqual(self.spend(jobs, space, fixed_quota(2000.0), max_batch=1)["done"], 2)
        self.assertEqual([r["file"] for r in ledger_rows(self.run_dir)], ["out.npy", "z100_y10_x20_n64_out.npy"])
        self.assertEqual(len(list((Path(self.run_dir) / "blocks").iterdir())), 2)
        with TemporaryDirectory() as d:                                      # in one zip nobody can say whose it is
            self.run_dir = d
            space = FakeSpace([self.answer(f"{i}.zip", [st(0), st(100)], ["out.npy"]) for i in (3, 4)])
            self.assertEqual((self.spend(jobs, space, fixed_quota(2000.0))["lost"], len(space.calls)), (2, 2))

    def test_a_rerun_keeps_the_names_of_earlier_blocks(self):
        def st(z):
            return dict(block(z), status="done", file="out.npy", error=None)
        for z in (0, 100):
            self.spend([block(z)], FakeSpace([self.answer(f"{z}.zip", [st(z)], ["out.npy"])]), fixed_quota(2000.0))
        self.assertEqual(len(list((Path(self.run_dir) / "blocks").iterdir())), 2)
        led = Path(self.run_dir) / "ledger.jsonl"                            # an older version let the second overwrite
        led.write_text(led.read_text().replace("z100_y10_x20_n64_", ""))
        said = []
        self.spend([block(0)], FakeSpace([]), fixed_quota(2000.0), say=said.append)
        self.assertIn("1 blocks are done in", said[0])
        self.assertIn("(0, 10, 20, 64)", said[0])

    def test_empty_answers_and_failed_calls_teach_the_rate(self):
        jobs = [block(z) for z in range(0, 1000, 100)]
        space = FakeSpace([self.answer("1.zip", [], []), self.answer("2.zip", [], [])])
        summary = self.spend(jobs, space, quota_at([quota(2000.0), quota(1000.0), quota(1000.0), quota(200.0), quota(200.0)]))
        self.assertEqual([len(c[1]) for c in space.calls], [10, 8])          # 100 s a block: eight fit above the floor
        self.assertIn("no block fits", summary["stopped"])
        self.assertEqual(summary["quota_spent_s"], 1800.0)
        with TemporaryDirectory() as d:                                      # empty blocks do not make full ones cheap
            self.run_dir = d
            air = [dict(block(z), status="done", skipped="air") for z in range(0, 1000, 100)]
            space = FakeSpace([self.answer("a.zip", [], []), (None, json.dumps({"blocks": air[:8]})), self.answer("b.zip", [], [])])
            summary = self.spend(jobs, space, quota_at([quota(2000.0), quota(1000.0), quota(1000.0), quota(998.0), quota(998.0),
                                                        quota(900.0), quota(900.0)]))
            self.assertEqual((summary["air"], summary["batches"], summary["rate_s"]), (8, 3, 100.0))
        with TemporaryDirectory() as d:
            self.run_dir = d
            space = FakeSpace([ValueError("boom"), self.answer("3.zip", [], [])])
            self.spend(jobs, space, quota_at([quota(2000.0), quota(1000.0), quota(1000.0), quota(160.0), quota(140.0)]))
            self.assertEqual(len(space.calls[1][1]), 8)

    def test_a_full_disk_stops_the_run(self):
        good = self.answer("ok.zip", [dict(block(0), status="done", file="0.npy")], ["0.npy"])
        space = FakeSpace([good, good, good])
        with mock.patch.object(SP.shutil, "copyfileobj", side_effect=OSError(28, "No space left on device")):
            summary = self.spend([block(0)], space, fixed_quota(2000.0))
        self.assertIn("a file cannot be saved", summary["stopped"])
        self.assertEqual((len(space.calls), summary["lost"], summary["done"]), (1, 1, 0))

    def test_a_file_name_with_folders_is_saved_in_the_run_folder(self):
        sts = [dict(block(0), status="done", file="../out.npy")]
        self.assertEqual(self.spend([block(0)], FakeSpace([self.answer("1.zip", sts, ["../out.npy"])]),
                                    fixed_quota(2000.0))["done"], 1)
        self.assertFalse((Path(self.run_dir) / "out.npy").exists())
        self.assertTrue((Path(self.run_dir) / "blocks" / "out.npy").is_file())
        self.assertEqual(ledger_rows(self.run_dir)[0]["file"], "out.npy")

    def test_a_block_listed_twice_is_sent_once(self):
        space = FakeSpace([self.answer("1.zip", [dict(block(0), status="done")], [])])
        summary = self.spend([block(0), block(0)], space, fixed_quota(2000.0))
        self.assertEqual((len(space.calls[0][1]), summary["done"], summary["stopped"]), (1, 1, None))

    def test_air_and_error_blocks_count_and_ledger_their_verdicts(self):
        sts = [dict(block(0), status="done", skipped="air"),
               dict(block(100), status="error", error="the nets refused")]
        zpath, meta, _ = make_response(self.d.name, sts)
        summary = self.spend([block(0), block(100)], FakeSpace([(zpath, meta)]), fixed_quota(2000.0))
        rows = ledger_rows(self.run_dir)
        self.assertEqual(summary["air"], 1)
        self.assertEqual(summary["done"], 0)
        self.assertEqual(summary["error"], 1)
        self.assertEqual(rows[0]["skipped"], "air")
        self.assertEqual(rows[1]["error"], "the nets refused")


class TestUploadRun(unittest.TestCase):
    def setUp(self):
        self.d = TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.run_dir = Path(self.d.name) / "myrun"
        (self.run_dir / "blocks").mkdir(parents=True)
        (self.run_dir / "ledger.jsonl").write_text("{}\n")

    def test_uploads_the_run_folder_to_the_given_repo(self):
        api = SimpleNamespace(uploads=[], upload_folder=None)

        def upload_folder(**kw):
            api.uploads.append(kw)
            return SimpleNamespace(oid="abcdef1234567890")
        api.upload_folder = upload_folder
        path = SP.upload_run(self.run_dir, api=api, repo="someone/data", say=lambda *a: None)
        self.assertEqual(path, "jobs/zerogpu-spend/myrun")
        kw = api.uploads[0]
        self.assertEqual(kw["repo_id"], "someone/data")
        self.assertEqual(kw["repo_type"], "dataset")
        self.assertEqual(kw["folder_path"], str(self.run_dir))
        self.assertEqual(kw["path_in_repo"], "jobs/zerogpu-spend/myrun")
        self.assertEqual(kw["commit_message"], "zerogpu window spend myrun")

    def test_an_explicit_run_name_names_the_folder_in_the_repo(self):
        api = SimpleNamespace(uploads=[])

        def upload_folder(**kw):
            api.uploads.append(kw)
            return SimpleNamespace(oid="0" * 40)
        api.upload_folder = upload_folder
        path = SP.upload_run(self.run_dir, "named", api=api, repo="someone/data", say=lambda *a: None)
        self.assertEqual(path, "jobs/zerogpu-spend/named")


class TestDryRun(unittest.TestCase):
    def setUp(self):
        self.d = TemporaryDirectory()
        self.addCleanup(self.d.cleanup)

    def test_prints_the_plan_and_exits_before_any_network_call(self):
        out = str(Path(self.d.name) / "run")
        saved, SP.hf_token = SP.hf_token, (lambda: (_ for _ in ()).throw(AssertionError("no token in a dry run")))
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = SP.main(["--space", "someone/space", "--grid", "0", "300", "100", "10", "20",
                              "--out", out, "--dry-run"])
        finally:
            SP.hf_token = saved
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(out))            # the run folder is never made
        text = buf.getvalue()
        self.assertIn("dry run: someone/space, 3 blocks", text)
        self.assertIn("66 quota s", text)
        self.assertIn("dry run exits here: no Space call, no quota read, nothing uploaded", text)

    def test_reads_a_blocks_file_and_respects_max_blocks(self):
        blocks = str(Path(self.d.name) / "blocks.json")
        Path(blocks).write_text(json.dumps([block(0), block(100), block(200), block(300)]))
        out = str(Path(self.d.name) / "run")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = SP.main(["--space", "someone/space", "--blocks", blocks, "--out", out,
                          "--max-blocks", "2", "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertIn("2 blocks", buf.getvalue())
        self.assertIn("--max-blocks 2 kept the first 2", buf.getvalue())

    def test_an_empty_blocks_file_spends_nothing(self):
        blocks = str(Path(self.d.name) / "blocks.json")
        Path(blocks).write_text("[]")
        out = str(Path(self.d.name) / "run")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = SP.main(["--space", "someone/space", "--blocks", blocks, "--out", out, "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertIn("0 blocks", buf.getvalue())


class TestParseArgs(unittest.TestCase):
    BASE = ["--space", "someone/space", "--grid", "0", "300", "100", "10", "20", "--out", "RUN"]

    def parse(self, argv):
        return SP.parse_args(argv)

    def exits(self, argv):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                self.parse(argv)
        self.assertEqual(cm.exception.code, 2)

    def test_good_grid_args_parse(self):
        a = self.parse(self.BASE)
        self.assertEqual(a.space, "someone/space")
        self.assertEqual(a.grid, [0, 300, 100, 10, 20])
        self.assertEqual(a.out, "RUN")
        self.assertEqual(a.floor_s, 150.0)
        self.assertEqual(a.max_batch, 16)
        self.assertIsNone(a.max_blocks)
        self.assertEqual(a.est_s, 16.0)
        self.assertEqual(a.rate_s, 22.0)
        self.assertIsNone(a.upload)
        self.assertFalse(a.dry_run)

    def test_good_blocks_args_parse(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "blocks.json"
            p.write_text(json.dumps([block(0, min_ct=0.05)]))
            a = self.parse(["--space", "someone/space", "--blocks", str(p), "--out", "RUN"])
        self.assertEqual(a.blocks, [{"z0": 0, "y0": 10, "x0": 20, "n": 64, "min_ct": 0.05}])
        self.assertIsNone(a.grid)

    def test_space_is_required(self):
        self.exits(["--grid", "0", "300", "100", "10", "20", "--out", "RUN"])

    def test_space_needs_a_namespace(self):
        self.exits(["--space", "noslash", "--grid", "0", "300", "100", "10", "20", "--out", "RUN"])

    def test_blocks_or_grid_is_required(self):
        self.exits(["--space", "someone/space", "--out", "RUN"])

    def test_blocks_and_grid_are_exclusive(self):
        self.exits(["--space", "someone/space", "--blocks", "whatever.json",
                    "--grid", "0", "300", "100", "10", "20", "--out", "RUN"])

    def test_a_bad_grid_range_exits(self):
        self.exits(["--space", "someone/space", "--grid", "300", "300", "100", "10", "20", "--out", "RUN"])
        self.exits(["--space", "someone/space", "--grid", "200", "100", "100", "10", "20", "--out", "RUN"])
        self.exits(["--space", "someone/space", "--grid", "-1", "100", "100", "10", "20", "--out", "RUN"])

    def test_a_bad_grid_side_or_corner_exits(self):
        self.exits(["--space", "someone/space", "--grid", "0", "300", "0", "10", "20", "--out", "RUN"])
        self.exits(["--space", "someone/space", "--grid", "0", "300", "100", "-10", "20", "--out", "RUN"])
        self.exits(["--space", "someone/space", "--grid", "0", "300", "100", "10", "-20", "--out", "RUN"])

    def test_a_missing_blocks_file_exits(self):
        self.exits(["--space", "someone/space", "--blocks", "/no/such/file.json", "--out", "RUN"])

    def test_a_blocks_file_that_is_not_a_list_exits(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "blocks.json"
            p.write_text(json.dumps({"z0": 0}))
            self.exits(["--space", "someone/space", "--blocks", str(p), "--out", "RUN"])

    def test_a_blocks_file_with_a_bad_block_exits(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "blocks.json"
            p.write_text(json.dumps([block(0), {"z0": 1, "y0": 2}]))
            self.exits(["--space", "someone/space", "--blocks", str(p), "--out", "RUN"])
            p.write_text(json.dumps([block(0), [1, 2, 3, 4]]))
            self.exits(["--space", "someone/space", "--blocks", str(p), "--out", "RUN"])
            p.write_text(json.dumps([block(0, min_ct="high")]))
            self.exits(["--space", "someone/space", "--blocks", str(p), "--out", "RUN"])
            p.write_text(json.dumps([block(0, min_ct=True)]))
            self.exits(["--space", "someone/space", "--blocks", str(p), "--out", "RUN"])
            p.write_text("{not json")
            self.exits(["--space", "someone/space", "--blocks", str(p), "--out", "RUN"])

    def test_bad_numbers_exit(self):
        for extra in (["--floor-s", "-1"], ["--max-batch", "0"], ["--max-blocks", "0"],
                      ["--est-s", "0"], ["--rate-s", "0"]):
            self.exits(["--space", "someone/space", "--grid", "0", "300", "100", "10", "20",
                        "--out", "RUN"] + extra)


if __name__ == "__main__":
    unittest.main()
