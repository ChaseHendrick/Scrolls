# kithome: one folder for what kit writes, moved with KIT_HOME

`kit.kithome` decides the kit home, the folder where a tool puts its caches and runs: `KIT_HOME` when it is set, else this repository when kit runs from it, else the working directory. It also finds files that ship with the source and not with the package.

| Field | Value |
| --- | --- |
| Id | `kithome` |
| Status | Current |
| Kind | kit module |
| Area | Releases and repository |
| Run | `from kit import kithome` (a library; set the environment variable `KIT_HOME` to move the folder) |
| Code | `kit/kithome.py` |
| Tests | `tests/test_kithome.py` |
| Needs | Python 3.10 or newer, standard library only |
| Runs on | Anything; a call takes microseconds |
| Network | None |
| Writes | Nothing. It only computes paths; the tools that use it write there |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds this page (25 December 2026); earlier copies shipped inside the AutoPipeline releases and the vc3d-agent package |
| Checked | 2026-12-25 against commit `c945984` |

## What it does

A tool that caches files needs a folder that works for a clone, for an installed package and for someone who wants the files on another disk. This module names that folder, the **kit home**, with one rule:

1. `KIT_HOME`, when it is set and not blank. `~` is expanded, and a relative value is made absolute against the current directory.
2. Otherwise the source folder, when kit runs from one: a clone or an editable install, recognized by `scripts/` beside `kit/`.
3. Otherwise the current working directory.

In this repository only `kit/vc3d.py` uses it, for villa's unpacked AppImage (`work/vc3d/appimage/`). Many other commands here still write where their own pages say, so `KIT_HOME` does not move them. The released [AutoPipeline](autopipeline.md) and [vc3d-agent](vc3d-agent.md) packages keep everything under it.

`source_file` finds a file that ships with the source folder but not with the package, such as one in `scripts/`, and says how to get it when it is missing. `python_env` gives a child process an environment in which `python -m kit` is this same kit.

It does not create the folder, check that it can be written, or guard any path.

## When to use it

- To keep [vc3d](vc3d.md)'s unpacked AppImage on another disk: set `KIT_HOME` before the command.
- In a new tool that caches files: build the default path with `kithome.path("work", ...)`.
- To start `python -m kit` from another folder: pass `env=kithome.python_env()`.

Do not use it:

- To move the experiment ledger here: use the `--root` option of [run-ledger](run-ledger.md).
- To decide whether a path is safe to write: check that yourself.

## Quick start

```bash
KIT_HOME=/tmp/kit-home python3 -c "from kit import kithome; print(kithome.home()); print(kithome.path('work', 'vc3d'))"
```

It printed (2026-12-25):

```
/tmp/kit-home
/tmp/kit-home/work/vc3d
```

It worked when the first line is the folder you meant. In a clone with no `KIT_HOME` it is the clone itself.

## Checks and controls

The module makes no claim, so there is no score to control. Its tests check each branch of the rule, and would fail if the order changed: `KIT_HOME` wins, a blank one is ignored, a relative one is made absolute, a checkout gives its own folder, and a kit with no `scripts/` beside it gives the working directory.

Claim label: None; the module only computes paths.

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `MissingSource()` | An exception, a subclass of `FileNotFoundError` | Nothing | Raised by `source_file` |
| `source_checkout(source=None)` | `True` when `source/scripts` is a folder, else `False` | Nothing | `source` defaults to `SOURCE`, the folder that holds `kit/` |
| `home(env=None, source=None)` | `Path`, the kit home | Nothing | `env` defaults to `os.environ`, read on each call. Symbolic links are kept, not resolved. It does not create the folder |
| `path(*parts, env=None)` | `Path`, `home(env)` joined with `parts` | Nothing | |
| `source_file(rel, need=None, source=None)` | `Path` of `source/rel` when it exists (a file or a folder) | `MissingSource` when it does not, naming `need` when given | |
| `python_env(env=None)` | A new dict: a copy of `env` with `SOURCE` first on `PYTHONPATH`, the other entries kept in order | Nothing | It does not set `KIT_HOME` |

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `KIT_HOME` | unset | The kit home |
| `PYTHONPATH` | as inherited | `python_env` puts the source folder first on it |

## Inputs

The environment, the place of the `kit` package on disk, whether `scripts/` sits beside it, and the current directory. No file is read.

## Outputs

Paths and an environment dict, as listed under Python API. Nothing is printed or written.

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `REL is not beside the kit package in SOURCE; NEED needs it. It ships with the source folder, not with the package: install from a copy of the source with `pip install -e .` and keep that folder.` (`MissingSource`) | kit was installed as a plain package, so `scripts/` and `docs/` are not beside it | Install from a copy of the source with `pip install -e .`, and keep that folder |
| Files land in the folder you started from | An installed kit with no `KIT_HOME` | Set `KIT_HOME` |
| A tool ignores `KIT_HOME` | It does not use this module | Use that tool's own option; see its page |

## How it works

`home` reads and strips `KIT_HOME` and returns its absolute path when it is not empty; else it returns the folder above `kit/` when that holds `scripts/`, else the current directory. `python_env` splits `PYTHONPATH`, drops empty entries and `SOURCE`, and puts `SOURCE` first.

## Cost and time

Microseconds: one environment lookup and at most one check of a folder. Nothing is rented.

## For agents

- **Command:** `python3 -c "from kit import kithome; print(kithome.home())"`
- **Parse:** The printed path is the kit home.
- **Rerun:** Safe; it writes nothing.
- **Success:** The printed path is the folder you meant.
- **Not a pass:** Expecting `KIT_HOME` to move a tool whose page does not name it.
- **Go-ahead:** Nothing.
- **Never:** Point `KIT_HOME` at a folder that is committed or synced to a public place.

## Tests

`python3 -m unittest tests.test_kithome -v`: 7 tests, under a second. They cover each branch of the rule, `source_file` and its message, `python_env`, and a child process started in another folder. They do not test a real `pip install`.

## History

- 2026-12-25: on public `main` (on top of `c945984`), the module of the AutoPipeline 0.1.12 release with a rewritten docstring.

## Related

- [vc3d](vc3d.md): unpacks and links villa's AppImage under the kit home.
- [vc3d-agent](vc3d-agent.md) and [autopipeline](autopipeline.md): the released packages that keep their runs there.
- [run-ledger](run-ledger.md): the experiment ledger, which here has its own `--root`.
