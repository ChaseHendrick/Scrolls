"""Drive the VC3D app with no display over its agent bridge (villa `apps/VC3D/agent_bridge/SPEC.md`).

VC3D started with `--agent-bridge-name NAME` under Qt's offscreen platform listens on a Unix socket
and prints `VC3D-AGENT-BRIDGE: listening name=NAME path=PATH`. The protocol is newline-delimited
JSON-RPC 2.0, one message per line; 120 methods cover projects, the data catalog, segments,
growth, rendering, flattening, points, fibers, screenshots and jobs (`rpc.describe` lists them).

This client is the standard library's AF_UNIX socket (POSIX only). Each call connects, sends one
request, reads lines until the matching response and disconnects, so the app can be driven from a
long-lived server or from one-shot commands alike. The app runs detached; its pid, start time, name
and socket are recorded in app/current.json under a folder you name, so later calls find it, and
stop() signals only a process that still fits that record: its start time, its own process group and
the bridge name on its command line.
"""

import json
import os
import re
import signal
import socket
import subprocess
import time
from pathlib import Path

HANDSHAKE = re.compile(r"VC3D-AGENT-BRIDGE: listening name=(\S+) path=(\S+)")
REGISTRY = Path.home() / ".vc3d" / "agent_bridge"
_started = {}  # pid: Popen of apps this process started, so stopping one also reaps it


class BridgeError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(f"[{code}] {message}" + (f" {json.dumps(data)}" if data else ""))
        self.code, self.message, self.data = code, message, data or {}


def parse_handshake(text):
    """(name, socket path) from VC3D's handshake line, or None."""
    m = HANDSHAKE.search(text)
    return (m.group(1), m.group(2)) if m else None


def call(path, method, params=None, timeout=60.0, _id=1):
    """One JSON-RPC request over the bridge socket; returns the result or raises BridgeError."""
    req = {"jsonrpc": "2.0", "id": _id, "method": method}
    if params is not None:
        req["params"] = params
    deadline = time.monotonic() + timeout
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(min(10.0, timeout))
        s.connect(str(path))
        s.sendall((json.dumps(req) + "\n").encode("utf-8"))
        buf = b""
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"bridge call {method} timed out after {timeout:.0f} s")
            s.settimeout(remaining)
            chunk = s.recv(1 << 20)
            if not chunk:
                raise BridgeError(-32010, f"bridge closed the connection during {method}")
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(msg, dict) and msg.get("id") == _id:
                    e = msg.get("error")
                    if e is not None:
                        e = e if isinstance(e, dict) else {"message": str(e)}
                        raise BridgeError(e.get("code", -1), e.get("message", ""), e.get("data"))
                    return msg.get("result", {})


def _alive(pid):
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError, TypeError, OverflowError):
        return False
    try:
        state = Path(f"/proc/{int(pid)}/stat").read_text().split(")")[-1].split()[0]
        return state != "Z"
    except OSError:
        return True


def born(pid):
    """When the process pid started, as text that a later process with the same pid does not share, or None."""
    try:        # Linux: clock ticks since boot, and the boot
        ticks = Path(f"/proc/{int(pid)}/stat").read_text().rpartition(")")[2].split()[19]
        return ticks + " " + Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except (OSError, ValueError, IndexError):
        pass
    try:        # macOS has no /proc
        return subprocess.run(["ps", "-o", "lstart=", "-p", str(int(pid))], capture_output=True, text=True,
                              env=dict(os.environ, LC_ALL="C")).stdout.strip() or None
    except (OSError, ValueError):
        return None


def bridge_name(pid):
    """The name after --agent-bridge-name in the command line of the process pid, or None."""
    try:
        words = Path(f"/proc/{int(pid)}/cmdline").read_bytes().decode("utf-8", "replace").split("\0")
    except (OSError, ValueError):       # macOS has no /proc
        try:
            words = subprocess.run(["ps", "-ww", "-o", "args=", "-p", str(int(pid))], capture_output=True, text=True).stdout.split()
        except (OSError, ValueError):
            return None
    at = words.index("--agent-bridge-name") if "--agent-bridge-name" in words else len(words)
    return words[at + 1] if at + 1 < len(words) else None


def discover(registry=REGISTRY):
    """The newest live bridge VC3D published in ~/.vc3d/agent_bridge, or None."""
    best = None
    for f in Path(registry).glob("*.json") if Path(registry).is_dir() else []:
        try:
            rec = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict):
            continue
        pid = rec.get("pid")
        path = rec.get("path")
        if not isinstance(path, str) or not path or not _alive(pid):
            continue
        try:
            started = float(rec.get("startedAt") or 0)  # epoch milliseconds
        except (TypeError, ValueError):
            started = 0.0
        if best is None or started > best[0]:
            best = (started, dict(rec, path=path))
    return best[1] if best else None


class App:
    """A VC3D process with the bridge on, started detached and recorded in the folder `home`/app."""

    def __init__(self, home):
        self.dir = Path(home) / "app"
        self.record = self.dir / "current.json"

    def _read(self):
        """The record start() wrote, None when there is no file, or False for a file that is something else."""
        if self.record.is_symlink():
            return False
        try:
            rec = json.loads(self.record.read_text())
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            return False
        pid = rec.get("pid") if isinstance(rec, dict) else None
        # a pid of 1 or less names a group of other processes, or all of them; True is an int to isinstance
        ours = type(pid) is int and 1 < pid < 2 ** 31 and {"path", "name", "born"} <= set(rec)
        # without a name, a process with no bridge on its command line would seem to match
        return rec if ours and isinstance(rec["name"], str) and rec["name"] else False

    def _runs(self, rec):
        """Whether the process of a record is alive and is what start() makes: the leader of its own process group,
        started when the record says, with the record's bridge name on its command line."""
        pid = rec["pid"]
        try:
            return bool(rec["born"] and _alive(pid) and os.getpgid(pid) == pid and born(pid) == rec["born"]
                        and bridge_name(pid) == rec["name"])
        except OSError:                 # it ended meanwhile
            return False

    def current(self):
        """The record of the app start() started, while that same process is alive, or None."""
        rec = self._read()
        return rec if rec and self._runs(rec) else None

    def socket(self):
        """The bridge socket of the app started here, else of the newest VC3D that published one (it may be one a
        person opened), or None."""
        rec = self.current()
        if rec:
            return rec["path"]
        found = discover()
        return found["path"] if found else None

    def start(self, argv, env, name, timeout=90.0):
        """argv: how to start VC3D (from Tools.argv), without the bridge flag. The app's output goes to a new log file
        app/NAME-TIME.log, and app/current.json is written once the bridge listens."""
        if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
            raise ValueError(f"bridge name {name!r}: use letters, digits, dots, dashes and underscores")
        rec = self.current()
        if rec:
            return dict(rec, already_running=True)
        if self._read() is False:
            raise FileExistsError(f"{self.record} is not a record kit wrote; name another folder")
        self.dir.mkdir(parents=True, exist_ok=True)
        log = self.dir / f"{name}-{time.strftime('%Y%m%dT%H%M%S')}-{time.time_ns() % 10 ** 9:09d}.log"
        with open(log, "xb") as fh:
            proc = subprocess.Popen([*argv, "--agent-bridge-name", name], stdout=fh, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, env=env, start_new_session=True)
        try:
            path = self._listening(proc, log, timeout)
            rec = {"pid": proc.pid, "born": born(proc.pid), "name": name, "path": path, "log": str(log),
                   "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
            part = self.dir / f".{log.name}.part"
            try:
                part.write_text(json.dumps(rec, indent=1))
                os.replace(part, self.record)
            finally:
                part.unlink(missing_ok=True)
        except BaseException:           # also Ctrl-C: no app is left running without a record
            if proc.returncode is None:
                os.killpg(proc.pid, signal.SIGKILL)     # the app and what it started, in the session made for it
                proc.wait()
            raise
        _started[proc.pid] = proc
        return rec

    @staticmethod
    def _listening(proc, log, timeout):
        """Wait until the app's log says that its bridge listens; returns the socket path."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise BridgeError(-32010, f"VC3D exited with {proc.returncode} before the bridge listened; "
                                          f"log {log}: {log.read_text(errors='replace')[-800:]}")
            found = parse_handshake(log.read_text(errors="replace"))
            if found:
                return found[1]
            time.sleep(0.2)
        raise BridgeError(-32010, f"no bridge handshake from VC3D within {timeout:.0f} s; log {log}")

    def stop(self, grace=10.0):
        """End the app start() started: SIGTERM to its process group, SIGKILL after grace seconds. An app that was only
        found by discover() is never stopped."""
        rec = self.current()
        if not rec:
            return {"stopped": False, "detail": "no VC3D started here is running"}
        pid = rec["pid"]
        try:
            os.killpg(pid, signal.SIGTERM)
        except ProcessLookupError:      # it ended meanwhile
            pass
        deadline = time.monotonic() + grace
        while time.monotonic() < deadline and _alive(pid):
            try:
                os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                pass
            time.sleep(0.2)
        if self._runs(rec):
            try:
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                pass
        proc = _started.pop(pid, None)
        if proc is not None:
            try:
                proc.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                pass
        try:
            self.record.unlink()
        except OSError:
            pass
        return {"stopped": True, "pid": pid}
