"""Tests for kit.vc3d_bridge against a stand-in for the VC3D app (a Python script that prints the bridge's handshake
and answers on its Unix socket). No VC3D runs here."""
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from kit import vc3d_bridge as bridge

# The bridge's protocol as villa's apps/VC3D/agent_bridge/SPEC.md gives it: one JSON-RPC message per line, and
# notifications that may come before the reply.
APP = r"""#!PYTHON
import json, os, signal, socket, sys, tempfile, time
name = sys.argv[sys.argv.index("--agent-bridge-name") + 1]
if name == "dies":
    sys.exit("no display")
if name == "silent":
    time.sleep(60)
if name == "stubborn":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
path = os.path.join(tempfile.mkdtemp(prefix="vcb", dir="/tmp"), "s")
server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
server.bind(path)
server.listen(8)
print("VC3D-AGENT-BRIDGE: listening name=" + name + " path=" + path, flush=True)
while True:
    conn, _ = server.accept()
    with conn:
        req = json.loads(conn.makefile("rb").readline())
        conn.sendall(b'not json\n{"jsonrpc": "2.0", "method": "event.log"}\n')
        if req["method"] == "state.get":
            out = {"result": {"platform": os.environ.get("QT_QPA_PLATFORM"), "params": req.get("params")}}
        elif req["method"] == "hang":
            continue
        elif req["method"] == "odd":
            out = {"error": "a text"}
        elif req["method"] == "null":
            out = {"error": None, "result": {"ok": 1}}
        else:
            out = {"error": {"code": -32601, "message": "method not found", "data": {"method": req["method"]}}}
        conn.sendall((json.dumps(dict(out, jsonrpc="2.0", id=req["id"])) + "\n").encode())
""".replace("PYTHON", sys.executable)


@unittest.skipUnless(hasattr(socket, "AF_UNIX") and Path("/tmp").is_dir(), "needs Unix sockets")
class TestApp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        exe = self.d / "VC3D"
        exe.write_text(APP)
        exe.chmod(0o755)
        self.argv, self.env = [str(exe)], dict(os.environ, QT_QPA_PLATFORM="offscreen")
        self.app = bridge.App(self.d / "home")

    def tearDown(self):
        self.app.stop(grace=1)
        self.tmp.cleanup()

    def test_start_call_and_stop(self):
        rec = self.app.start(self.argv, self.env, "demo", timeout=20)
        self.assertEqual((rec["name"], self.app.socket()), ("demo", rec["path"]))
        self.assertEqual(bridge.call(rec["path"], "state.get", {"a": 1}), {"platform": "offscreen", "params": {"a": 1}})
        with self.assertRaises(bridge.BridgeError) as err:
            bridge.call(rec["path"], "nope")
        self.assertEqual((err.exception.code, err.exception.data), (-32601, {"method": "nope"}))
        with self.assertRaisesRegex(bridge.BridgeError, "a text"):
            bridge.call(rec["path"], "odd")
        self.assertEqual(bridge.call(rec["path"], "null"), {"ok": 1})
        with self.assertRaisesRegex(bridge.BridgeError, "closed the connection during hang"):
            bridge.call(rec["path"], "hang")
        self.assertTrue(self.app.start(self.argv, self.env, "demo")["already_running"])
        self.assertEqual(bridge.App(self.d / "home").current(), rec)          # another process finds the same app
        self.assertEqual(self.app.stop(), {"stopped": True, "pid": rec["pid"]})
        self.assertFalse(self.app.record.exists())
        self.assertFalse(self.app.stop()["stopped"])

    def test_an_app_that_ignores_sigterm_is_killed(self):
        rec = self.app.start(self.argv, self.env, "stubborn", timeout=20)
        self.assertTrue(self.app.stop(grace=0.5)["stopped"])
        self.assertFalse(bridge._alive(rec["pid"]))

    def test_an_app_that_does_not_listen(self):
        with self.assertRaisesRegex(bridge.BridgeError, "exited with 1 before the bridge listened.*no display"):
            self.app.start(self.argv, self.env, "dies", timeout=20)
        with self.assertRaisesRegex(bridge.BridgeError, "no bridge handshake"):
            self.app.start(self.argv, self.env, "silent", timeout=1)
        self.assertEqual(subprocess.run(["pgrep", "-f", f"{self.argv[0]} --agent-bridge-name silent"],
                                        capture_output=True).stdout, b"")
        with self.assertRaisesRegex(ValueError, "use letters"):
            self.app.start(self.argv, self.env, "../out", timeout=1)

    def test_a_process_that_got_the_pid_later_is_not_stopped(self):
        rec = self.app.start(self.argv, self.env, "demo", timeout=20)
        os.killpg(rec["pid"], signal.SIGKILL)                                 # VC3D ends without kit
        bridge._started.pop(rec["pid"]).wait()
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
        try:
            self.app.record.write_text(json.dumps(dict(rec, pid=other.pid)))  # as if the system gave its pid away
            self.assertIsNone(self.app.current())
            self.assertFalse(self.app.stop()["stopped"])
            time.sleep(0.2)
            self.assertIsNone(other.poll())
        finally:
            other.kill()
            other.wait()

    def edited(self, **fields):
        """The record start() would write, with other fields in it."""
        self.app.dir.mkdir(parents=True, exist_ok=True)
        self.app.record.write_text(json.dumps(dict({"path": "/x", "name": "demo", "log": "", "started": ""}, **fields)))

    def test_an_edited_record_cannot_name_another_process(self):
        # our own `sleep` children, with their right start time in the record
        for own_session, command in ((False, ["sleep", "60"]), (True, ["sleep", "60"]),
                                     (False, [sys.executable, "-c", "import time; time.sleep(60)", "--agent-bridge-name", "demo"]),
                                     (True, [sys.executable, "-c", "import time; time.sleep(60)", "--agent-bridge-name", "demo2"])):
            other = subprocess.Popen(command, start_new_session=own_session)
            try:
                time.sleep(0.2)
                self.edited(pid=other.pid, born=bridge.born(other.pid))
                self.assertEqual((self.app.current(), self.app.stop(grace=0.5)["stopped"]), (None, False), command)
                self.assertIsNone(other.poll(), command)
            finally:
                other.kill()
                other.wait()

    def test_a_record_without_a_name_matches_nothing(self):
        for command in (["sleep", "60"], [sys.executable, "-c", "import time; time.sleep(60)", "--agent-bridge-name"]):
            other = subprocess.Popen(command, start_new_session=True)
            try:
                time.sleep(0.2)
                for name in (None, "", 0, ["demo"]):
                    self.edited(pid=other.pid, born=bridge.born(other.pid), name=name)
                    self.assertFalse(self.app.stop(grace=0.5)["stopped"], (command, name))
                    self.assertIsNone(other.poll(), (command, name))
            finally:
                other.kill()
                other.wait()

    def test_an_edited_record_never_reaches_a_group_of_processes(self):
        # nothing is signaled here: killpg, and kill with a signal, only record; everything else says "it is yours"
        sent, look = [], os.kill
        with mock.patch.object(bridge.os, "killpg", lambda pid, sig: sent.append(("killpg", pid, sig))), \
                mock.patch.object(bridge.os, "kill", lambda pid, sig: sent.append(("kill", pid, sig)) if sig else look(pid, sig)), \
                mock.patch.object(bridge, "_alive", return_value=True), mock.patch.object(bridge, "born", return_value="x"):
            try:
                for pid in (1, True, 0, -1, 2 ** 31, 2 ** 40, 12.0, "12", None):
                    self.edited(pid=pid, born="x")
                    self.assertFalse(self.app.stop(grace=0)["stopped"], pid)
            finally:
                self.app.record.unlink(missing_ok=True)       # before anything runs without these stand-ins
        self.assertEqual(sent, [])
        self.edited(pid=2 ** 40, born="x")                    # and with nothing in the way: no traceback
        self.assertFalse(self.app.stop()["stopped"])

    def running(self, name):
        return subprocess.run(["pgrep", "-f", f"{self.argv[0]} --agent-bridge-name {name}"], capture_output=True).stdout

    def test_no_app_is_left_when_start_is_interrupted(self):
        def ctrl_c(*_):
            raise KeyboardInterrupt
        with mock.patch.object(bridge.time, "sleep", ctrl_c), self.assertRaises(KeyboardInterrupt):
            self.app.start(self.argv, self.env, "silent", timeout=20)
        self.assertEqual((self.running("silent"), self.app.record.exists()), (b"", False))

    def test_no_app_is_left_when_the_record_cannot_be_written(self):
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk full")), self.assertRaisesRegex(OSError, "disk full"):
            self.app.start(self.argv, self.env, "nowrite", timeout=20)
        self.assertEqual((self.running("nowrite"), self.app.record.exists()), (b"", False))
        self.assertEqual([p.suffix for p in self.app.dir.iterdir()], [".log"])

    def test_a_record_that_is_a_link_is_refused(self):
        self.app.dir.mkdir(parents=True)
        (self.d / "mine.json").write_text("mine")
        for target in ("mine.json", "absent.json"):
            self.app.record.symlink_to(self.d / target)
            with self.assertRaisesRegex(FileExistsError, "not a record kit wrote"):
                self.app.start(self.argv, self.env, "demo", timeout=20)
            self.app.record.unlink()
        self.assertEqual(((self.d / "mine.json").read_text(), (self.d / "absent.json").exists()), ("mine", False))

    def test_other_files_in_the_folder_stay(self):
        self.app.dir.mkdir(parents=True)
        (self.app.dir / "demo.log").write_text("mine")
        for own in ("[1, 2]", "not json", '{"pid": 1}'):
            self.app.record.write_text(own)
            self.assertFalse(self.app.stop()["stopped"])
            with self.assertRaisesRegex(FileExistsError, "not a record kit wrote"):
                self.app.start(self.argv, self.env, "demo", timeout=20)
            self.assertEqual(self.app.record.read_text(), own)
        self.app.record.unlink()
        self.app.start(self.argv, self.env, "demo", timeout=20)
        self.assertEqual((self.app.dir / "demo.log").read_text(), "mine")


class TestDiscover(unittest.TestCase):
    def test_the_newest_live_record_wins(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(bridge.discover(Path(d) / "absent"))
            for name, rec in (("a", {"pid": os.getpid(), "path": "/old", "startedAt": 1}),
                              ("b", {"pid": os.getpid(), "path": "/new", "startedAt": "2"}),
                              ("c", {"pid": 2 ** 30, "path": "/dead", "startedAt": 3}), ("d", {"pid": os.getpid()})):
                (Path(d) / f"{name}.json").write_text(json.dumps(rec))
            for name, text in (("e", "not json"), ("f", "[1]"), ("g", '{"pid": 1180591620717411303424, "path": "/x"}')):
                (Path(d) / f"{name}.json").write_text(text)
            self.assertEqual(bridge.discover(d)["path"], "/new")

    def test_handshake(self):
        self.assertEqual(bridge.parse_handshake("x\nVC3D-AGENT-BRIDGE: listening name=a path=/tmp/s\n"), ("a", "/tmp/s"))
        self.assertIsNone(bridge.parse_handshake("starting"))

    @unittest.skipUnless(hasattr(socket, "AF_UNIX") and Path("/tmp").is_dir(), "needs Unix sockets")
    def test_a_bridge_that_never_answers_times_out(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d, socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(f"{d}/s")
            server.listen(1)
            held = []
            threading.Thread(target=lambda: held.append(server.accept()), daemon=True).start()
            with self.assertRaises(TimeoutError):
                bridge.call(f"{d}/s", "ping", timeout=0.3)
            held[0][0].close()


if __name__ == "__main__":
    unittest.main()
