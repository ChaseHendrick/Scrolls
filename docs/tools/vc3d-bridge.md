# vc3d-bridge: start the VC3D app with no display and call it from Python

`kit.vc3d_bridge` starts villa's VC3D app in the background with its agent bridge on, sends it one JSON-RPC request at a time over a Unix socket, and stops the app it started and no other.

| Field | Value |
| --- | --- |
| Id | `vc3d-bridge` |
| Status | Experimental |
| Kind | kit module |
| Area | Pipeline and agents |
| Run | `from kit import vc3d_bridge` |
| Code | `kit/vc3d_bridge.py` |
| Tests | `tests/test_vc3d_bridge.py` |
| Needs | Python 3.10 or newer, standard library only, on Linux or macOS (Unix sockets). The VC3D app from villa with its agent bridge (`apps/VC3D/agent_bridge/`) and Qt's offscreen platform plugin |
| Runs on | Linux or macOS, any CPU, no display. The client adds milliseconds to each call; the real app's start time is Not measured |
| Network | None of its own. The app contacts what a method asks it to, such as a remote volume |
| Writes | `App.start`: a new log `HOME/app/NAME-TIME.log` and the record `HOME/app/current.json`, HOME being the folder you name; `App.stop` deletes the record. The app writes its own socket, and a record in `~/.vc3d/agent_bridge/`; methods that edit or render write where their parameters point |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds this page (25 December 2026); earlier copies shipped inside the AutoPipeline releases and the vc3d-agent package |
| Checked | 2026-12-25 against commit `c945984` |

## What it does

VC3D is villa's app for viewing scans and for growing and editing surfaces. Started with `--agent-bridge-name NAME`, it listens on a Unix socket, prints `VC3D-AGENT-BRIDGE: listening name=NAME path=PATH`, and answers JSON-RPC 2.0 requests, one JSON object per line. Its methods cover projects, segments, growing, rendering, points, fibers and screenshots; `rpc.describe` lists them (120 at villa `e0bbb8b`). Under Qt's offscreen platform it needs no display.

This module is a small client. `App(home).start` starts the app detached, waits for that line in its log, and records the process, its start time and the socket in `home/app/current.json`, so a later program finds the same app. `call` sends one request and returns the result, or raises `BridgeError` with the app's own error code. `App.stop` ends the app that `start` started. It first checks that the process still fits the record: its start time, its own process group, and `--agent-bridge-name` with the same name on its command line. So neither a program that was later given the same process id nor one that somebody wrote into the record is signaled. Whoever can write in `home` can still pick another VC3D of the same bridge name.

It does not know the methods or check their parameters: those change between villa versions, so list them first. It does not check what the app returns: a surface it grows is model output.

Status is Experimental because this client is tested only against a stand-in app that follows villa's description of the protocol. We have no recorded run against the real app.

## When to use it

- A script should drive the VC3D app itself with no display: open a project, grow or edit a segment, take a screenshot.

Do not use it:

- To trace, render or flatten: the command line tools need no app ([vc3d](vc3d.md)).
- To give an AI agent the app's methods as tools: `python -m kit vc3d app-mcp` starts villa's own server ([vc3d](vc3d.md)).
- On Windows, where VC3D uses a named pipe.

## Quick start

On a machine where [vc3d](vc3d.md)'s lookup finds the VC3D app:

```python
from kit import vc3d, vc3d_bridge
tools = vc3d.find_tools()                         # None when no VC3D is found
env = vc3d.headless_env()
env.pop("DISPLAY", None)
app = vc3d_bridge.App("work/vc3d")
rec = app.start(tools.argv("VC3D"), env, "demo")  # waits up to 90 s for the bridge
print(vc3d_bridge.call(rec["path"], "ping"))
print(vc3d_bridge.call(rec["path"], "rpc.describe", {"prefix": "volume."}))
print(app.stop())
```

This was not run against the real app. Against the stand-in of `tests/test_vc3d_bridge.py`, `start` returned a record like the one under Outputs and `stop` returned `{'stopped': True, 'pid': PID}` (2026-12-25). It worked when `ping` is answered and `state.get`, where the build has it, names the platform `offscreen`.

## Checks and controls

- **A wrong method cannot look like an empty success.** An error reply raises `BridgeError` with the app's code, such as `-32601` for an unknown method.
- **Silence is an error.** No reply in `timeout` seconds raises `TimeoutError`; a closed connection raises code `-32010`.
- **Only the app it started is stopped.** A test gives the record another live process's id and checks that `stop` leaves that process alone, also when its right start time was written in by hand. A record with a process id of 1 or less is refused, because such a signal would reach many processes, and so is one without a name, which would match a process that has no bridge.

Claim label: None. A surface or map the app returns is Model output.

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `BridgeError(code, message, data=None)` | An exception; its text is `[CODE] MESSAGE` and the data as JSON | Not applicable | `.code`, `.message`, `.data`. Code `-32010` is this client's own: the app ended, closed the connection or never listened |
| `parse_handshake(text)` | `(name, socket path)` or `None` | Nothing | Searches any text for the app's listening line |
| `call(path, method, params=None, timeout=60.0, _id=1)` | The reply's `result`, `{}` when it has none | `BridgeError`, `TimeoutError`, and `OSError` when nobody listens at `path` | One connection per request; lines that are not JSON and notifications are skipped |
| `born(pid)` | Text naming when the process started, or `None` | Nothing | Linux: `/proc`; macOS: `ps` |
| `bridge_name(pid)` | The name after `--agent-bridge-name` in the process's command line, or `None` | Nothing | Linux: `/proc`; macOS: `ps` |
| `discover(registry=REGISTRY)` | The newest live record the app itself published in `~/.vc3d/agent_bridge`, or `None` | Nothing | It can be a VC3D that a person opened |
| `App(home)` | An object for the app recorded in `home/app` | Nothing | Methods below |
| `App.current()` | The record, while that same process is alive, else `None` | Nothing | |
| `App.socket()` | The socket of `current()`, else of `discover()`, else `None` | Nothing | So a call can reach a VC3D you opened by hand; use `current()` when you do not want that |
| `App.start(argv, env, name, timeout=90.0)` | The new record, or the running one with `already_running: True` | `ValueError` for a name with other characters than letters, digits, dots, dashes and underscores; `FileExistsError` when `current.json` is something else; `BridgeError`; `OSError` when `argv[0]` cannot run | `--agent-bridge-name NAME` is added to `argv`. When it does not listen in time, the record cannot be written, or you press Ctrl-C, the app is killed and the error is raised |
| `App.stop(grace=10.0)` | `{"stopped": True, "pid": PID}`, or `{"stopped": False, "detail": "no VC3D started here is running"}` | Nothing in normal use | SIGTERM to the app's process group, then SIGKILL after `grace` seconds. Unsaved work in the app is lost |

## Inputs

- The VC3D command line, from `vc3d.find_tools().argv("VC3D")`, and an environment, from `vc3d.headless_env()`.
- A method name and a JSON object of parameters, as `rpc.describe` lists them.

## Outputs

`call` returns the method's JSON unchanged. The record, also the content of `current.json`:

| Field | Type | Meaning |
| --- | --- | --- |
| `pid` | int | The app's process id and process group |
| `born` | str | When that process started, as `born` gives it |
| `name`, `path` | str | The bridge's name and its socket |
| `log` | str | The file with the app's output |
| `started` | str | Local time the bridge listened |
| `already_running` | bool | Only on a `start` that found the app running |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `[-32010] VC3D exited with N before the bridge listened; log LOG: ...` | The app could not start, or the build has no bridge | Read the log |
| `[-32010] no bridge handshake from VC3D within N s; log LOG` | It started and never listened; it was killed | Read the log; raise `timeout` |
| `[-32010] bridge closed the connection during METHOD` | The app ended or dropped the request | Read the log |
| `bridge call METHOD timed out after N s` (`TimeoutError`) | No reply in time; the app may still be working | Raise `timeout` |
| `[-32601] ...` | No such method in this build | List them with `rpc.describe` |
| `FILE is not a record kit wrote; name another folder` (`FileExistsError`) | `HOME/app/current.json` is another program's file, or a link | Use another `home` |
| `bridge name 'NAME': use letters, digits, dots, dashes and underscores` (`ValueError`) | The name goes into a file name | Rename it |
| `{"stopped": False, "detail": "no VC3D started here is running"}` | It ended by itself, or it was not started here | Close a VC3D you opened by hand yourself |

## How it works

`start` runs the command in its own session with its output in a new log file and reads that file every 0.2 s for the listening line. The record holds the process's start time: clock ticks since boot and the boot id on Linux, `ps -o lstart=` on macOS. `current` returns the record only while the process lives, leads its own process group, and its start time and bridge name match. `call` opens the socket, sends one line, and reads lines until one has the request's id.

## Cost and time

Against the stand-in, a start took about 0.2 s and a stop about 0.2 s (2026-12-25, 4-core cloud container). The real app: Not measured. Nothing is rented.

## For agents

- **Command:** from Python only: `App(HOME).start(...)`, `call(rec["path"], METHOD, PARAMS)`, `App(HOME).stop()`.
- **Parse:** `rec["path"]` is the socket; `call` returns the method's result.
- **Rerun:** `start` is safe: it returns the running app. A repeated `call` does what the method does again.
- **Success:** `ping` is answered, and `stop` returns `stopped` true.
- **Not a pass:** `already_running` when you wanted other arguments; a result from a VC3D found by `discover`, which may be a person's own window.
- **Go-ahead:** Nothing.
- **Never:** send editing methods to a socket you did not start without asking its owner.

## Tests

`python3 -m unittest tests.test_vc3d_bridge -v`: 14 tests, about 7 s, on a stand-in app: start, call, errors and stop; an app that ignores SIGTERM, one that exits and one that never listens; a process id that was given away, and records edited to name another process; a start that is interrupted or cannot write its record; other files and links in the folder; the choice of the newest live record; and a timeout. Not covered: the real VC3D app, and macOS.

## History

- 2026-12-25: on public `main` (on top of `c945984`), from the AutoPipeline 0.1.12 release. Changed: `stop` checks the process's start time, group and bridge name, where the released copy signaled whatever process had the recorded id; no app is left running when `start` fails; a log is a new file each time; a `current.json` that is something else is refused.

## Related

- [vc3d](vc3d.md): finds the app, sets the environment, and starts villa's own MCP server for it.
- [vc3d-agent](vc3d-agent.md): the package that wraps this client as tools for AI agents.
- [vc3dtheme](vc3dtheme.md): style sheets for the same app.
