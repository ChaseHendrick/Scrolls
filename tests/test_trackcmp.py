"""Tests for kit.trackcmp: safe unpickling, the wholly-in-window cut, coverage, crossings, the readout and union.

All track sets here are made up."""
import contextlib
import dbm
import importlib.util
import io
import json
import os
import pickle
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:
    np = None

try:
    import scipy  # noqa: F401
    HAVE_SCIPY = True
except ImportError:
    HAVE_SCIPY = False

from kit import trackcmp as T


def setUpModule():
    if np is None:
        raise unittest.SkipTest("numpy missing")
    if importlib.util.find_spec("dbm.sqlite3") is None:
        raise unittest.SkipTest("track sets are dbm.sqlite3 files: Python 3.13 or newer")


class Evil:
    def __reduce__(self):
        return (os.system, ("echo pwned",))


def sheet_tracks(shift=0, z0=100, z1=140):
    """A flat sheet at x = 50 + shift: ribbons every 8 from z0 (2 deep), vy slabs every 16."""
    win = {}
    for z in range(z0, z1, 8):
        win[f"h:{z}"] = [np.array([[z, y, 50 + shift] for y in range(0, 60, 2)], np.int32)]
    for y in range(0, 60, 16):
        win[f"vy:{y}"] = [np.array([[z, y, 50 + shift] for z in range(z0, z1, 2)], np.int32)]
    return win


def write_dbm(path, entries):
    with dbm.open(str(path), "n") as d:
        for k, v in entries.items():
            d[k] = pickle.dumps(v)


class SafeLoads(unittest.TestCase):
    def test_arrays_round_trip(self):
        v = [np.arange(12, dtype=np.int32).reshape(4, 3)]
        for proto in (2, 4, 5):
            out = T.safe_loads(pickle.dumps(v, protocol=proto))
            self.assertTrue(np.array_equal(out[0], v[0]))

    def test_refuses_other_globals(self):
        with self.assertRaises(pickle.UnpicklingError):
            T.safe_loads(pickle.dumps([Evil()]))

    def test_refuses_wrong_shape(self):
        with self.assertRaises(pickle.UnpicklingError):
            T.safe_loads(pickle.dumps([np.zeros((4, 2), np.int32)]))
        with self.assertRaises(pickle.UnpicklingError):
            T.safe_loads(pickle.dumps({"a": 1}))


def short(text):
    return b"\x8c" + bytes([len(text)]) + text.encode()


def named(module, name):
    """The pickle steps that ask for module.name (protocol 4)."""
    return short(module) + short(name) + b"\x93"


class HostilePickles(unittest.TestCase):
    """Pickles made by hand. The address in RAW is never mapped: the worst a wrong reader can do is crash."""
    RAW = b"\x40" + b"\x41" * 7

    def refused(self, body, word=""):
        with self.assertRaisesRegex(pickle.UnpicklingError, word):
            T.safe_loads(b"\x80\x04" + body + b".")

    def test_no_array_is_made_from_an_address(self):
        # [[numpy.ndarray((1,), dtype("O"), RAW)]]: run in a process of its own, since the old reader crashed on it
        obj = named("numpy", "ndarray") + b"(K\x01\x85" + named("numpy", "dtype") + short("O") + b"\x85RC\x08" + self.RAW
        value = b"\x80\x04]]" + obj + b"tRaa."
        code = ("import pickle, sys; from kit import trackcmp as T\n"
                "try: T.safe_loads(bytes.fromhex(sys.argv[1]))\n"
                "except pickle.UnpicklingError: sys.exit(7)\n")
        res = subprocess.run([sys.executable, "-c", code, value.hex()], cwd=Path(__file__).resolve().parents[1],
                             capture_output=True)
        self.assertEqual(res.returncode, 7, res.stderr[-500:])

    def test_a_pickle_cannot_change_numpy_or_the_reader(self):
        good = pickle.dumps([np.arange(12, dtype=np.int32).reshape(4, 3)], protocol=5)
        for module, name in list(T._NAMES):
            for key in ("__defaults__", "call", "shape"):
                for state in (b"N}" + short(key) + b"K\x01s\x86", b"}" + short(key) + b"K\x01s"):
                    self.refused(named(module, name) + state + b"b", "a change to a numpy name")
        self.assertEqual(T.safe_loads(good)[0].tolist(), np.arange(12).reshape(4, 3).tolist())
        try:
            from numpy._core.numeric import _frombuffer
        except ImportError:
            return
        self.assertIn(_frombuffer.__defaults__, (None, (None,)))

    def test_a_pickle_never_holds_a_numpy_object(self):
        for thing in T._NAMES.values():
            self.assertIs(type(thing), T._Name)
        for value in ([np.dtype("i4")], [np.int32(3)], np.zeros((2, 3), np.int32), [np.ndarray], [[1, 2, 3]],
                      [np.array([1, None, "x"], dtype=object)], [np.zeros((2, 3))], [np.zeros((2, 3), "M8[s]")],
                      [np.zeros(2, "i4,i4")]):
            for proto in range(6):
                with self.assertRaises(pickle.UnpicklingError):
                    T.safe_loads(pickle.dumps(value, protocol=proto))

    def test_a_message_is_one_short_printable_line(self):
        nasty = "posix\n\x1b[2Jkit trackcmp: DROP-IN\r\u202e"
        body = short(nasty)
        nested = b"]" * 3000 + b"a" * 2999
        numbers = b"](" + b"K\x07" * 200000 + b"e"
        dtype = named("numpy", "dtype")
        array = named("numpy._core.numeric", "_frombuffer") + b"(C\x00" + dtype + short("i4") + b"\x85R("
        values = [body + short("system") + b"\x93", short("posix") + body + b"\x93",
                  b"X" + struct.pack("<I", 10 ** 6) + b"m" * 10 ** 6 + short("system") + b"\x93",
                  dtype + body + b"\x85R", dtype + b"X" + struct.pack("<I", 10 ** 6) + b"i" * 10 ** 6 + b"\x85R",
                  dtype + nested + b"\x85R", dtype + numbers + b"\x85R",
                  array + b"K\x07" * 200000 + b"t" + short("C") + b"tR",
                  b"F" + b"7x" * 200000 + b"\n"]
        for value in values:
            with self.assertRaises(pickle.UnpicklingError) as cm:
                T.safe_loads(b"\x80\x04" + value + b".")
            text = str(cm.exception)
            self.assertTrue(text.isascii() and text.isprintable() and len(text) < 600, text[:300])
        for key in (nasty, "h:" + "1" * 10 ** 6, nasty.encode()):
            with self.assertRaises(T.TrackcmpError) as cm:
                T.parse_key(key)
            self.assertTrue(str(cm.exception).isprintable() and len(str(cm.exception)) < 600)
        self.refused(named("posix", "system"), "^refused global posix.system in a track value$")
        self.refused(dtype + short("f8") + b"\x85R", "^refused dtype 'f8' in a track value$")

    def test_a_damaged_value_is_an_unpickling_error(self):
        whole = pickle.dumps([np.arange(12, dtype=np.int32).reshape(4, 3)])
        for value in [whole[:n] for n in range(len(whole))] + [b"R.", b"\x80\x04K\x01K\x02R.", b"\x80\x04hello"]:
            with self.assertRaises(pickle.UnpicklingError):
                T.safe_loads(value)
        huge = named("numpy", "ndarray") + b"\x8a\x06\x00\x00\x00\x00\x00\x10\x85\x85R"
        self.refused(huge, "refused")
        self.refused(named("_codecs", "encode") + short("a") + short("this") + b"\x86R", "refused an encoding")

    def test_every_integer_type_order_and_protocol_reads_back(self):
        base = np.arange(30).reshape(10, 3)
        for dt in ("i1", "i2", "<i4", ">i4", "i8", "u1", "u2", "u4", ">u8"):
            for order in "CF":
                want = [np.asarray(base, dtype=dt, order=order), np.zeros((0, 3), dt), base.astype(dt)[::2]]
                for proto in range(6):
                    got = T.safe_loads(pickle.dumps(want, protocol=proto))
                    for g, w in zip(got, want, strict=True):
                        self.assertEqual((g.tolist(), g.shape, g.dtype.isnative), (w.tolist(), w.shape, True))


class Cut(unittest.TestCase):
    def test_wholly_in(self):
        a = np.array([[10, 0, 0], [19, 0, 0]])
        b = np.array([[10, 0, 0], [20, 0, 0]])
        self.assertEqual(len(T.wholly_in([a, b], 10, 20)), 1)

    def test_cut_and_info(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "s.dbm", Path(d) / "c.dbm"
            write_dbm(src, sheet_tracks(z0=100, z1=200))
            rec = T.cut(src, dst, 120, 160)
            info = T.info(dst)
            self.assertEqual(info["h_z"], [124, 156])          # ribbons 124 to 156 lie wholly in [120, 160)
            self.assertEqual(rec["tracks"]["vy"], 0)            # the vertical tracks span 100 to 198: none wholly in
            self.assertEqual(info["h_phase8"], [4])

    def test_clip_keeps_in_window_runs(self):
        t = np.array([[z, 0, 0] for z in range(0, 40)] + [[z, 0, 0] for z in range(40, 0, -1)], np.int32)
        runs = T.clipped([t], 10, 30, min_points=5)
        self.assertEqual([len(r) for r in runs], [20, 20])
        self.assertEqual(T.clipped([t], 10, 30, min_points=25), [])

    def test_clip_keeps_a_run_of_exactly_min_points(self):
        # a run of exactly min_points (villa's 10) is kept, one point fewer is dropped
        t10 = np.array([[z, 0, 0] for z in range(0, 40)], np.int32)        # in [10, 20): 10 points
        self.assertEqual([len(r) for r in T.clipped([t10], 10, 20)], [10])
        self.assertEqual(T.clipped([t10], 10, 19), [])                      # 9 points
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "s.dbm"
            write_dbm(src, sheet_tracks(z0=100, z1=200))
            rec = T.cut(src, Path(d) / "c.dbm", 120, 160, mode="clip")
            self.assertEqual(rec["tracks"]["vy"], 4)              # each vertical track's in-window run is kept

    def test_sha_refusal(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "s.dbm"
            write_dbm(src, sheet_tracks())
            with self.assertRaises(T.TrackcmpError):
                T.cut(src, Path(d) / "c.dbm", 0, 999, sha256="sha256:" + "0" * 64)


def rec_at(ab=0.85, ba=0.70, ratio=0.80, ca=100, cb=80, fam_v=None):
    fam = {"cov_a_to_b": {"r2": ab}, "cov_b_to_a": {"r2": ba}, "point_ratio_b_over_a": ratio}
    return {"families": {"h": dict(fam), "v": dict(fam_v or fam)}, "crossings": {"a": ca, "b": cb}}


class Readout(unittest.TestCase):
    """Each bar on its own, at the bar and just past it."""

    def test_at_every_bar_is_drop_in(self):
        self.assertEqual(T.readout(rec_at())["verdict"], "DROP-IN")
        self.assertEqual(T.readout(rec_at(ratio=1.25))["verdict"], "DROP-IN")

    def test_each_bar_fails_alone(self):
        cases = {"cov(A to B": rec_at(ab=0.8499), "cov(B to A": rec_at(ba=0.6999), "point ratio": rec_at(ratio=0.7999),
                 "crossings": rec_at(cb=79)}
        for word, rec in cases.items():
            out = T.readout(rec)
            self.assertEqual(out["verdict"], "DIFFERS", word)
            self.assertEqual(len(out["fails"]), 1 if word == "crossings" else 2, (word, out))
            self.assertTrue(all(word in f for f in out["fails"]), (word, out))
        self.assertEqual(len(T.readout(rec_at(ratio=1.2501))["fails"]), 2)

    def test_missing_values_fail(self):
        for kw in ({"ab": None}, {"ba": None}, {"ratio": None}):
            out = T.readout(rec_at(**kw))
            self.assertEqual(len(out["fails"]), 2, (kw, out))


class CommandLine(unittest.TestCase):
    def go(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = T.main([str(a) for a in argv])
        return code, out.getvalue(), err.getvalue()

    def test_refusals_are_one_line_and_exit_1(self):
        with tempfile.TemporaryDirectory() as d:
            src, bad, evil = Path(d) / "s.dbm", Path(d) / "bad.dbm", Path(d) / "evil.dbm"
            write_dbm(src, sheet_tracks())
            write_dbm(bad, {"zz:1": []})
            write_dbm(evil, {"h:100": [Evil()]})
            cases = [(("info", Path(d) / "missing.dbm"), ""), (("info", bad), "unknown track key"),
                     (("cut", evil, Path(d) / "o.dbm", "--z0", 0, "--z1", 999), "refused global"),
                     (("cut", src, Path(d) / "o.dbm", "--z0", 0, "--z1", 999, "--sha256", "0" * 64), "refused before"),
                     (("cut", src, src, "--z0", 0, "--z1", 999), "exists; refused")]
            for argv, why in cases:
                code, out, err = self.go(*argv)
                self.assertEqual((code, out), (1, ""), argv)
                self.assertTrue(err.startswith("trackcmp: ") and why in err and err.count("\n") == 1, err)
            self.assertFalse((Path(d) / "o.dbm").exists())

    def test_json_never_replaces_a_track_set_or_somebody_elses_file(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            a, b, link = d / "a.dbm", d / "b.dbm", d / "link"
            write_dbm(a, sheet_tracks())
            write_dbm(b, sheet_tracks(shift=9))
            link.symlink_to(b)
            (d / "notes.json").write_text('{"mine": 1}')
            (d / "dangling").symlink_to(d / "nowhere")
            before = {p: p.read_bytes() for p in d.iterdir() if p.is_file()}
            window = ["--z0", 0, "--z1", 999]
            for argv in (["compare", "--a", a, "--b", b], ["union", "--a", a, "--b", b, d / "u.dbm"]):
                for target in (a, b, link, d / "notes.json", d / "dangling", d, d / "gone" / "r.json", d / "u.dbm"):
                    if argv[0] == "compare" and target.name == "u.dbm":
                        continue
                    code, out, err = self.go(*argv, *window, "--json", target)
                    self.assertEqual((code, out, err.count("\n")), (1, "", 1), (argv[0], target, err))
                    self.assertIn("--json", err)
                    self.assertEqual({p: p.read_bytes() for p in d.iterdir() if p.is_file()}, before)
            for _ in range(2):                                    # its own record may be replaced
                self.assertEqual(self.go("compare", "--a", a, "--b", b, *window, "--json", d / "r.json")[0], 0)
            self.assertEqual(json.loads((d / "r.json").read_text())["schema"], "trackcmp/1")

    def test_numbers_and_values_that_make_no_sense(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            a, wide, odd = d / "a.dbm", d / "wide.dbm", d / "odd.dbm"
            write_dbm(a, sheet_tracks())
            write_dbm(wide, {"h:0": [np.array([[0, 2 ** 33 + 5, 7]] * 12, np.int64)]})
            with dbm.open(str(odd), "n") as o:
                o["h:0"] = b""
            pair, window = ["--a", a, "--b", a], ["--z0", 0, "--z1", 999]
            cases = [(["compare", *pair, *window, "--max-points", 0], "--max-points"),
                     (["compare", *pair, "--z0", 9, "--z1", 9], "empty window"),
                     (["cut", odd, d / "o", *window], "not a track value"),
                     (["cut", wide, d / "o", *window], "does not fit in int32"),
                     (["union", "--a", a, "--b", wide, d / "o", *window], "does not fit in int32"),
                     (["cut", a, d / "gone" / "o", *window], "no such folder"),
                     (["union", *pair, d / "o", *window, "--radius", "nan"], "--radius"),
                     (["union", *pair, d / "o", *window, "--max-covered", "nan"], "--max-covered")]
            for argv, word in cases:
                code, out, err = self.go(*argv)
                self.assertEqual((code, out, err.count("\n")), (1, "", 1), (argv, err))
                self.assertIn(word, err)
                self.assertFalse((d / "o").exists())
            for key in ("h:08", "h:-0", "h:\u00b2", "h:", "vy:1.5"):
                with self.assertRaises(T.TrackcmpError):
                    T.parse_key(key)
            with self.assertRaises(T.TrackcmpError):
                T.parse_key(b"h:\xff")

    def test_info_and_cut_through_kit(self):
        from kit import cli
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "s.dbm"
            write_dbm(src, sheet_tracks())
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main(["trackcmp", "info", str(src)]), 0)
            self.assertEqual(json.loads(out.getvalue())["h_keys"], 5)


class Sha(unittest.TestCase):
    def test_prefix_optional(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "x"
            f.write_bytes(b"abc")
            h = T.sha256_file(f)
            self.assertEqual(T.check_sha(f, h), h)
            self.assertEqual(T.check_sha(f, "sha256:" + h), h)
            self.assertIsNone(T.check_sha(f, None))
            with self.assertRaises(T.TrackcmpError):
                T.check_sha(f, "sha256:x:" + h)


@unittest.skipUnless(HAVE_SCIPY, "scipy missing")
class Compare(unittest.TestCase):
    def run_pair(self, a, b):
        with tempfile.TemporaryDirectory() as d:
            pa, pb = Path(d) / "a.dbm", Path(d) / "b.dbm"
            write_dbm(pa, a)
            write_dbm(pb, b)
            return T.compare(pa, pb, 100, 140)

    def test_identical_is_drop_in(self):
        rec = self.run_pair(sheet_tracks(), sheet_tracks())
        self.assertEqual(rec["readout"]["verdict"], "DROP-IN", rec["readout"])
        self.assertEqual(rec["families"]["h"]["cov_a_to_b"]["r2"], 1.0)
        self.assertGreater(rec["crossings"]["a"], 0)
        self.assertEqual(rec["crossings"]["a"], rec["crossings"]["b"])

    def test_shifted_sheet_differs(self):
        rec = self.run_pair(sheet_tracks(), sheet_tracks(shift=3))
        self.assertEqual(rec["readout"]["verdict"], "DIFFERS")
        self.assertEqual(rec["families"]["h"]["cov_a_to_b"]["r2"], 0.0)
        self.assertEqual(rec["families"]["h"]["cov_a_to_b"]["r4"], 1.0)

    def test_missing_family_differs(self):
        b = {k: v for k, v in sheet_tracks().items() if k.startswith("h:")}
        rec = self.run_pair(sheet_tracks(), b)
        self.assertEqual(rec["readout"]["verdict"], "DIFFERS")
        self.assertTrue(any("crossings" in f for f in rec["readout"]["fails"]))

    def test_a_point_exactly_at_the_radius_counts(self):
        # integer voxels put many neighbors at exactly r; d <= r, not d < r
        a = {("h", 100): [np.array([[100, 10, 50]], np.int32)]}
        b = {("h", 100): [np.array([[100, 10, 52]], np.int32)]}
        cov = T.coverage(a, b, "h")
        self.assertEqual(cov["r2"], 1.0)
        far = {("h", 100): [np.array([[100, 10, 53]], np.int32)]}
        self.assertEqual(T.coverage(a, far, "h")["r2"], 0.0)

    def test_a_slab_beyond_the_tolerance_gives_no_hit(self):
        # Y slabs are matched to X's only within |dw| <= tol (4 for h, 8 for v)
        a = {("h", 100): [np.array([[100, 10, 50]], np.int32)]}
        for w, want in ((104, 1.0), (105, 0.0)):
            b = {("h", w): [np.array([[w, 10, 50]], np.int32)]}
            self.assertEqual(T.coverage(a, b, "h")["r2"], want, w)
        av = {("vy", 16): [np.array([[100, 16, 50]], np.int32)]}
        for w, want in ((24, 1.0), (25, 0.0)):
            bv = {("vy", w): [np.array([[100, w, 50]], np.int32)]}
            self.assertEqual(T.coverage(av, bv, "v")["r2"], want, w)

    def test_ribbon_phase_offset_matches_within_four(self):
        a = sheet_tracks(z0=100)
        b = sheet_tracks(z0=104)
        b = {k: v for k, v in b.items() if k.startswith("h:")} | {k: v for k, v in a.items() if k.startswith("v")}
        rec = self.run_pair(a, b)
        self.assertEqual(rec["families"]["h"]["cov_a_to_b"]["r2"], 1.0)


@unittest.skipUnless(HAVE_SCIPY, "scipy needed")
class Union(unittest.TestCase):
    """union: A unchanged, plus only B's tracks that A does not already hold."""

    def test_identical_b_adds_nothing_and_a_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as d:
            a, b, o = Path(d) / "a.dbm", Path(d) / "b.dbm", Path(d) / "o.dbm"
            write_dbm(a, sheet_tracks())
            write_dbm(b, sheet_tracks())
            rec = T.union(a, b, o, 0, 999)
            self.assertEqual(rec["novel_tracks"], 0)
            self.assertEqual((rec["keys_rewritten"], rec["keys_added"]), (0, 0))
            with dbm.open(str(a), "r") as da, dbm.open(str(o), "r") as do:
                self.assertEqual({k: da[k] for k in da.keys()}, {k: do[k] for k in do.keys()})

    def test_a_far_sheet_is_added_to_the_same_keys(self):
        with tempfile.TemporaryDirectory() as d:
            a, b, o = Path(d) / "a.dbm", Path(d) / "b.dbm", Path(d) / "o.dbm"
            write_dbm(a, sheet_tracks())
            write_dbm(b, sheet_tracks(shift=10))
            rec = T.union(a, b, o, 0, 999)
            n = len(sheet_tracks())
            self.assertEqual(rec["novel_tracks"], n)
            self.assertEqual(rec["keys_rewritten"], n)
            with dbm.open(str(o), "r") as do:
                v = T.safe_loads(do["h:100"])
            self.assertEqual(len(v), 2)
            self.assertEqual(int(v[0][0, 2]), 50)               # A's track first, unchanged
            self.assertEqual(int(v[1][0, 2]), 60)

    def test_coverage_threshold_and_radius(self):
        a_slabs = {("h", 100): np.array([[100, y, 50] for y in range(0, 60, 2)], np.int32)}
        near = np.array([[100, y, 52] for y in range(0, 60, 2)], np.int32)      # every point exactly 2 away
        half = np.array([[100, y, 50 if y < 30 else 60] for y in range(0, 60, 2)], np.int32)   # half covered
        under = np.array([[100, y, 50 if y < 28 else 60] for y in range(0, 60, 2)], np.int32)  # 14 of 30
        nov, shares = T.novel_tracks(a_slabs, "h", 104, [near, half, under])
        self.assertEqual(shares[:2], [1.0, 0.5])
        self.assertEqual(len(nov), 1)                            # only the track under half covered
        self.assertTrue(np.array_equal(nov[0], under))
        nov, _ = T.novel_tracks(a_slabs, "h", 105, [near])      # beyond the 4-slice tolerance: no A slab
        self.assertEqual(len(nov), 1)

    def test_new_key_and_window(self):
        with tempfile.TemporaryDirectory() as d:
            a, b, o = Path(d) / "a.dbm", Path(d) / "b.dbm", Path(d) / "o.dbm"
            write_dbm(a, sheet_tracks(z0=100, z1=140))
            write_dbm(b, sheet_tracks(z0=100, z1=180))          # ribbons 140 to 172 have no A slab within 4
            rec = T.union(a, b, o, 100, 160)                     # but only [100, 160) of B is offered
            self.assertEqual(rec["keys_added"], 3)               # h:140, h:148, h:156
            self.assertEqual(rec["families"]["v"]["novel_tracks"], 0)
            self.assertEqual(T.info(o)["h_z"], [100, 156])

    def test_refuses_a_wrong_sha_and_an_existing_dst(self):
        with tempfile.TemporaryDirectory() as d:
            a, b, o = Path(d) / "a.dbm", Path(d) / "b.dbm", Path(d) / "o.dbm"
            write_dbm(a, sheet_tracks())
            write_dbm(b, sheet_tracks())
            with self.assertRaises(T.TrackcmpError):
                T.union(a, b, o, 0, 999, b_sha256="0" * 64)
            o.write_bytes(b"x")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(T.main(["union", "--a", str(a), "--b", str(b), str(o), "--z0", "0", "--z1", "9"]), 1)


if __name__ == "__main__":
    unittest.main()
