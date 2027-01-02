# vc3d: find, run and self-test VC3D's tools with no display

`python -m kit vc3d` finds villa's VC3D tools (a build, the release AppImage, an unpacked container or the Mac app), runs them with no display and a capped number of threads, and self-tests a build on made-up volumes whose right answer is known.

| Field | Value |
| --- | --- |
| Id | `vc3d` |
| Status | Current |
| Kind | kit command, kit module |
| Area | Pipeline and agents |
| Run | `python -m kit vc3d which`, `python -m kit vc3d env`, `python -m kit vc3d run`, `python -m kit vc3d selftest`, `python -m kit vc3d app-mcp`, `from kit import vc3d` |
| Code | `kit/vc3d.py` |
| Tests | `tests/test_vc3d.py` |
| Needs | Python 3.10 or newer, standard library only. VC3D's command line tools from villa: the Linux x86_64 release AppImage, a villa build's `build/bin`, an unpacked container root, or `/Applications/VC3D.app` on a Mac. `app-mcp` also needs a villa checkout (its `tools/vc3d-mcp/run.sh`) and bash |
| Runs on | Linux or macOS, any CPU, no display. `which` and `env` take under a second; `selftest` about 2 s on a real build (villa `e0bbb8b`, October 2026, 4-CPU cloud container), and 5 to 30 s with the test suite's stand-in tools, which are slow Python scripts |
| Network | None for `which`, `env` and `selftest`. `run` passes through whatever the tool does (a `vc_render_tifxyz` with a URL volume reads that URL). `app-mcp`: villa's `run.sh` installs the `mcp` package on its first start, as its help text says |
| Writes | `env`: nothing. With `VC_APPIMAGE` (or a `VC_BIN` or `PATH` folder inside an extracted AppImage), `which`, `run`, `selftest` and `app-mcp` unpack the AppImage once into `KIT_HOME/work/vc3d/appimage/LABEL/squashfs-root` and make links in `KIT_HOME/work/vc3d/appimage/LABEL/bin`. `selftest`: its fixture and outputs in `--work`, which must be new or empty (default a new `kit-vc3d-*` folder in the system temp folder, never removed). `run`: what the tool writes. `app-mcp`: what villa's server writes |
| Go-ahead | Not needed |
| Released | Public `main` from the change that adds this page (25 December 2026); earlier copies shipped inside the AutoPipeline releases and the vc3d-agent package |
| Checked | 2026-12-25 against commit `c945984`; on 2027-01-01 the options it uses of `vc_render_tifxyz` and `vc_grow_seg_from_seed` were read in villa's source at `9ee16ebe` (31 December 2026), and all are still there; no VC3D build of that commit was run |

## What it does

VC3D (Volume Cartographer 3D) is villa's application for viewing X-ray CT volumes and for tracing, rendering and flattening papyrus surfaces. It comes as one app (`VC3D`) and command line tools (`vc_render_tifxyz`, `vc_grow_seg_from_seed` and the other `vc_*`; 47 at villa `e0bbb8b`). The command line tools never open a window, and the app runs without one under Qt's offscreen platform. `kit vc3d` finds the tools, starts them with no display, and checks a build before its output is trusted.

Its five actions:

- `which` finds the tools, in this order: `VC_ROOTFS` (a container root filesystem unpacked without docker, started through its own dynamic loader), `VC_BIN`, `VC_APPIMAGE` (villa's release AppImage, a single-file Linux package, or the `squashfs-root` folder it extracts to), `PATH`, then `/Applications/VC3D.app/Contents/MacOS`. It lists the five tools the [AutoPipeline](autopipeline.md) release runs (`PIPELINE_TOOLS`) and names the pipeline stage that needs any missing one.
- `env` prints the shell exports of the **headless environment**: `QT_QPA_PLATFORM=offscreen`, `OMP_NUM_THREADS` capped to this container's CPU quota, `OPENBLAS_NUM_THREADS=1` and `OMP_WAIT_POLICY=PASSIVE`.
- `run` runs one tool with that environment and passes its exit code back.
- `selftest` writes tiny synthetic volumes and surfaces, renders and traces them with no display, and checks the median of each layer, and one row or column for registration. It reports whether the build knows `--flip-normals`, which way its layers run, whether it samples trilinearly, which point of the surface each output pixel samples, and, when the tracer is present, whether the tracer follows the **normal grids** it is given (villa's per-slice line files saying where sheets run), against a control that must miss.
- `app-mcp` starts villa's own MCP server for the VC3D app (`tools/vc3d-mcp`) with the app offscreen. It replaces the kit process with villa's `run.sh`. To drive the same app from Python, use [vc3d-bridge](vc3d-bridge.md).

What it does not do: it does not build or download VC3D (get the AppImage from [villa's releases](https://github.com/ScrollPrize/villa/releases/tag/latest)), and the self-test does not test real data. The agent tools that the [vc3d-agent](vc3d-agent.md) package adds to this command (`mcp`, `tools` and `call`) are only in that package. A self-test PASS means the build reproduces the conventions measured on villa `e0bbb8b`. It says nothing about any traced surface, render or ink map of a scroll. With its default loss weights villa's tracer reads nothing from the volume, so the tracer check covers the normal-grid reader only, not how the tracer uses a surface prediction. A traced surface is model output, and so is an ink map made from a render: it is not a reading.

## When to use it

- Setting VC3D up on a new machine or in a container: `which`, then `selftest`, before any run.
- Running one `vc_*` tool on a server with no display: `run`, or `eval "$(python -m kit vc3d env)"` in a shell script.
- Checking that a new villa build or AppImage still renders in the conventions your later steps assume (layer order, `--flip-normals`, trilinear sampling, pixel centers).
- Driving the VC3D app headless through villa's own MCP server: `app-mcp`.

Do not use it:

- To run the pipeline from a scan to scored maps: use the [autopipeline](autopipeline.md) release, which calls these tools.
- To give an agent the VC3D steps as tools: use the [vc3d-agent](vc3d-agent.md) package.
- To drive the VC3D app from Python: [vc3d-bridge](vc3d-bridge.md).
- To keep S3's false 404s out of a VC3D run on a remote volume: [vc3dfix](vc3dfix.md).
- To score an ink map: [auc](auc.md), with the reverse map as the control.
- On Windows: not supported or tested; `VC_ROOTFS` assumes a Linux loader.

## Quick start

```bash
export VC_BIN=VILLA/volume-cartographer/build/bin     # or: export VC_APPIMAGE=APPIMAGE
python -m kit vc3d which
python -m kit vc3d selftest
```

- `VILLA`: a villa checkout built with `build_from_src_debian.sh`; `build/bin` holds `vc_render_tifxyz` and the other tools.
- `APPIMAGE`: villa's release AppImage (`*-linux-x86_64.AppImage`, made executable), or the `squashfs-root` folder it extracts to.

The excerpt below comes from the test suite's stand-in tools (Python scripts in `tests/test_vc3d.py` that follow the conventions measured on villa `e0bbb8b`), run on 2026-12-25 and shortened; it shows the checker, not VC3D:

```
tools: VC_BIN: BIN (started directly)
display: none (QT_QPA_PLATFORM=offscreen, DISPLAY unset)
[PASS] render_starts: vc_render_tifxyz --help exit 0 with no display
[PASS] render_default: exit 0, shape [5, 32, 32], layer medians [110, 113, 116, 119, 122], expected [110, 113, 116, 119, 122] in either order
...
[PASS] render_trilinear: layers 0.5 voxels apart through a ramp of 8 per voxel: medians [122, 126, 130, 134]; trilinear gives [122, 126, 130, 134], nearest voxel [120, 128, 128, 136]
...
--flip-normals: supported
sampling: trilinear
...
verdict: PASS  (work files in WORK); the verdict covers the checks above, not the missing tools
```

It worked when `which` exits 0 (all five pipeline tools found) and `selftest` prints `verdict: PASS` and exits 0. On a real build every `[PASS]` line must be there, with `--flip-normals: supported`; `[MISSING]` lines mean AutoPipeline cannot run every stage on this build even though the self-test passed.

## Checks and controls

- **The self-test is the control of a build.** Each check fails on a build that gets it wrong, or reports what the build does where both ways are usable, and the test suite shows it with stand-ins: a renderer that returns one value everywhere fails `render_default`, nearest-voxel sampling fails `render_trilinear`, a renderer that maps pixels to corners is reported (`pixel_origin` 0.0, "pixel corners"), a binary without `--flip-normals` is reported (`--flip-normals: absent`), a tracer that ignores its grids fails `trace_follows_grids`, and a tracer that follows only the volume makes it VOID (`tests/test_vc3d.py`, `TestSelftest`).
- **The tracer check has its own control.** The same grow runs with normal grids for the mirror sheet (tilt negated, (-0.6, -0.3)). The check passes only when the grow with the sheet's grids has at least 9 vertices (`TRACE_MIN_VERTICES`), one at least 25 voxels from the seed (`TRACE_REACH`), and 90 % of them (`TRACE_SHARE`) within 2 voxels of the sheet (`TRACE_TOL`), while the control also grows but has under 90 % on the sheet. A control that stays on the sheet, or grows nothing, makes the check VOID, which is not a pass, because the check could then pass with grids the tracer ignores.
- **Numbers on a real build.** On villa `e0bbb8b` (9 October, nine runs at 1, 2, 4 and 8 threads): with the sheet's grids 16 of 16 vertices within 2 voxels (median 0.12 to 0.17); with the mirror sheet's grids 4 of 16 on the sheet (median 13.2 to 13.7) and 16 of 16 on the mirror sheet. An all-zero volume gave the same PASS, which is why the check claims nothing about the volume. Render conventions measured on the same build: layer index grows along +N without `--flip-normals`; the flag reverses the stack byte for byte; trilinear medians 122, 126, 130, 134 against nearest-voxel 120, 128, 128, 136; output pixel p samples (p + 0.5) / scale; the outer half grid cell of every surface edge renders empty (measured between 0.4375 and 0.5625).
- **Release AppImages.** villa's `latest` AppImages of 12 and 14 October 2026 (`4eecd08`, `5432721`) had all five pipeline tools and passed every check, `--flip-normals` included. The `stable` one of that month (`fc25b4d`) passed too, but lacks `vc_tifxyz_selfcross` and `vc_gen_umbilicus`. Not rerun on a build of December 2026.
- **`which` can fail.** It exits 1 when any of the five pipeline tools is missing.

Claim label: Sourced fact for the real-build numbers, which are our own runs of October 2026 on the named villa commits; None for the rest. The verdict checks a build, never a surface or an ink map.

## Commands and options

### `python -m kit vc3d which`

```
usage: python -m kit vc3d which [-h]
```

No options. It prints where the tools are and how they start, one line per pipeline tool, a line for the app, and a summary; exit 1 when a pipeline tool is missing.

### `python -m kit vc3d env`

```
usage: python -m kit vc3d env [-h] [--threads THREADS]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--threads THREADS` | none | OpenMP threads to export as `OMP_NUM_THREADS`. Without it: `VC_THREADS`, then an existing `OMP_NUM_THREADS`, then `cpu_limit()` (the smaller of the CPU affinity mask and the cgroup quota) |

`env` needs no tools: it never looks them up, so it never unpacks an AppImage and never fails on a bad `VC_APPIMAGE`.

### `python -m kit vc3d run`

```
usage: python -m kit vc3d run [-h] [--threads THREADS] tool [args ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--threads THREADS` | none | `OMP_NUM_THREADS` for the tool; without it `VC_THREADS`, then `OMP_NUM_THREADS`, then `cpu_limit()` |
| `tool` | required | The name of a program in the tools folder (no path), such as `vc_render_tifxyz`, `vc_grow_seg_from_seed` or `VC3D` |
| `args` | none | Passed to the tool unchanged; put `--` before the first one that starts with a dash |

`run` sets the headless environment but does not remove `DISPLAY`; with `QT_QPA_PLATFORM=offscreen` Qt does not use it.

### `python -m kit vc3d selftest`

```
usage: python -m kit vc3d selftest [-h] [--work WORK] [--threads THREADS]
                                   [--timeout TIMEOUT] [--json]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--work WORK` | none (a new temporary folder `kit-vc3d-*`) | Folder for the fixture and every output; created if missing, never removed. It must be new or empty: a folder that holds anything is refused with exit 2 and left as it is |
| `--threads THREADS` | `1` | `OMP_NUM_THREADS` for every tool call, and the tracer's `thread_limit` |
| `--timeout TIMEOUT` | `300` | Seconds each tool call may take; a call past it is recorded with exit `timeout` |
| `--json` | off | Print the report as JSON (the fields under Outputs) instead of text |

### `python -m kit vc3d app-mcp`

```
usage: python -m kit vc3d app-mcp [-h] [--villa VILLA] [args ...]
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--villa VILLA` | none | A villa checkout. Without it kit looks in `VILLA_DIR`, every folder above the VC3D tools folder, `~/villa`, then a `villa` folder beside this repository, for `volume-cartographer/tools/vc3d-mcp/run.sh` or `tools/vc3d-mcp/run.sh` |
| `args` | none | Passed to villa's `run.sh` after `--launch VC3D_PATH`, such as `-- --volpkg PATH`; a leading `--` is dropped |

### Environment variables

| Variable | Read by | Effect |
| --- | --- | --- |
| `VC_ROOTFS` | every action but `env` | An unpacked Debian or Ubuntu container root; tools in `usr/local/bin` start through its `usr/lib/TRIPLET/ld-linux-*.so.*` with its library folders. Checked first |
| `VC_BIN` | every action but `env` | A folder holding `vc_render_tifxyz`. A folder that is an extracted AppImage's `usr/bin` is routed through its `AppRun` |
| `VC_APPIMAGE` | every action but `env` | villa's `*-linux-x86_64.AppImage`, its `squashfs-root` folder, or a folder holding `squashfs-root` |
| `PATH` | every action but `env` | Searched for `vc_render_tifxyz` after the three above |
| `KIT_HOME` | the AppImage lookup | The kit home ([kithome](kithome.md)); AppImage links go in `KIT_HOME/work/vc3d/appimage/` |
| `VC_THREADS` | `env`, `run`, `app-mcp` | Default `OMP_NUM_THREADS` when `--threads` is not given |
| `OMP_NUM_THREADS` | `env`, `run`, `selftest`, `app-mcp` | Used when neither `--threads` nor `VC_THREADS` is set; always written into the tool's environment |
| `OPENBLAS_NUM_THREADS`, `OMP_WAIT_POLICY` | all that start a tool | Kept when set; otherwise set to `1` and `PASSIVE` |
| `QT_QPA_PLATFORM` | all that start a tool | Always set to `offscreen` |
| `DISPLAY`, `WAYLAND_DISPLAY` | `selftest`, `app-mcp` | Removed from the tools' environment; `env` prints `unset DISPLAY WAYLAND_DISPLAY` |
| `VILLA_DIR` | `app-mcp` | A villa checkout to search for `tools/vc3d-mcp/run.sh` |
| `VC3D_BINARY` | set by `app-mcp` | The VC3D app's path, for villa's `run.sh` |
| `LD_LIBRARY_PATH` | `tracer_libraries` | Searched first for the tracer's libraries |
| `KIT_MEMORY_BYTES` | `memory_limit` | The memory this process may use, for a container whose cgroup does not say it |
| `KIT_VILLA_PATCHES` | `tracer_features` | Comma-separated patch names a build carries (`growth-time-limit`, `grid-cache`) |
| `KIT_VC3D_SELFTEST` | `tests/test_vc3d.py` | `1` (with tools found) also runs the self-test against the real build |

## Python API

```python
from kit import vc3d
tools = vc3d.find_tools()                 # None when no tools are found
if tools is not None:
    report = vc3d.selftest(tools, "work/vc3d-selftest", threads=1)   # a new or empty folder
    print(report["verdict"], report["conventions"].get("sampling"))
    print(vc3d.format_report(report))
```

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `SetupError` | An exception class | Not applicable | VC3D's tools are named but cannot be used as given; the message says how to fix it |
| `new_folder(path)` | `path` as a Path, made if it was missing | `FileExistsError` when `path` holds anything, or is not a folder | The writers below and `selftest` go through it, so they never write over a file |
| `Tools(kind, bindir, rootfs=None, note=None, via=None)` | A tool set: `kind`, `bindir` (Path), `rootfs`, `note`, `via` (the program every tool starts through, an AppImage's `AppRun`) | Nothing | Methods: `path(name)` is `bindir/name`; `has(name)` is True when that file can be executed and, for an AppImage, its real `usr/bin/name` can too; `argv(name, *args)` is the command line as a list of str, through the rootfs loader when `rootfs` is set; `describe()` is the one line `which` prints |
| `rootfs_loader(rootfs, machine=None)` | `(loader, [library folders])` as Paths | Nothing | `aarch64` for machine `arm64` or `aarch64`, `x86-64` otherwise; folders `usr/local/lib`, `usr/lib/TRIPLET`, `lib/TRIPLET`, `usr/lib`, `usr/local/lib/TRIPLET` |
| `find_tools(env=None)` | The first usable `Tools`, or None | `SetupError` for a `VC_APPIMAGE` (or an AppImage folder in `VC_BIN` or `PATH`) that cannot be used | Order `VC_ROOTFS`, `VC_BIN`, `VC_APPIMAGE`, `PATH`, `MAC_BIN` (`/Applications/VC3D.app/Contents/MacOS`). `env` defaults to `os.environ` |
| `appimage_root(bindir)` | The `squashfs-root` Path when `bindir` is its `usr/bin` (an `AppRun` beside `usr`), else None | Nothing | |
| `appimage_tools(given, env=None, kind="VC_APPIMAGE", note=None)` | `Tools` whose `bindir` is the links folder and `via` is `AppRun` | `SetupError` when `given` does not exist, is not an extracted AppImage, or cannot be unpacked or linked | A file is unpacked once into `KIT_HOME/work/vc3d/appimage/LABEL/`, LABEL being the name plus a hash of its path, size and modification time |
| `extract_appimage(appimage, base, timeout=900)` | `base/squashfs-root` | `SetupError` when the file is not executable, cannot run, runs past `timeout` seconds, or exits without writing `squashfs-root/AppRun`; `OSError` when the final rename fails and no other process has finished the job | Runs `APPIMAGE --appimage-extract` (no FUSE needed) in a temporary folder under `base`; two processes may race, the first rename wins |
| `link_apprun(root, links)` | The `links` Path | `OSError`; `SetupError` when something that is not such a link has a program's name | One link to `root/AppRun` per executable in `root/usr/bin`, replaced atomically; links to an `AppRun` whose program is gone are removed; other files and links in the folder are left alone |
| `pipeline_tools(tools)` | A list of `{"tool", "stage", "what", "found"}` for the five tools in `PIPELINE_TOOLS` | Nothing | A tool villa removed also has `alternative`, what the pipeline runs in its place (`ALTERNATIVES`) |
| `missing_text(row)` | The `missing: AutoPipeline's STAGE stage runs it (...)` text for one row of `pipeline_tools` | `KeyError` for a row without `stage` or `what` | |
| `parse_cpu_max(text)` | CPUs allowed by a cgroup v2 `cpu.max` line, rounded up and at least 1, or None for `max` | `ValueError` for a quota that is not a number | |
| `cpu_limit()` | int, the smaller of the CPU affinity mask and the cgroup quota (v2 `cpu.max`, else v1 `cpu.cfs_quota_us` over `cpu.cfs_period_us`) | Nothing; unreadable cgroup files are ignored | Without a cap the tracer's OpenMP and OpenBLAS pools size themselves to the host, not the container |
| `headless_env(base=None, threads=None, grid_cache_bytes=None, grid_cache_entries=None)` | A copy of `base` (default `os.environ`) with `QT_QPA_PLATFORM=offscreen`, `OMP_NUM_THREADS`, and `OPENBLAS_NUM_THREADS=1` and `OMP_WAIT_POLICY=PASSIVE` unless already set; with `grid_cache_bytes`, `VC_GRID_CACHE_BYTES` (villa main's normal-grid cache budget, PR #2007); with `grid_cache_entries`, `VC_NORMAL_GRID_CACHE` (a grid count, for a villa `e0bbb8b` patched to read it) | Nothing | Does not remove `DISPLAY`; callers that need that pop it themselves |
| `parse_memory_max(text)` | int or `None` | `ValueError` for text that is not a number or `max` | Bytes in a cgroup memory limit file (v2 `memory.max`, v1 `memory.limit_in_bytes`); `None` for no limit (`max`, or v1's near-2^63 sentinel) |
| `memory_limit(env=None)` | int or `None` | Nothing | Bytes this process may use: `KIT_MEMORY_BYTES` when set (for a rented container whose memory request is not a limit), else the cgroup limit, else `MemTotal` of `/proc/meminfo`, else the page count times the page size |
| `tracer_libraries(tools, env=None)` | list of `Path` | `OSError` from the file system | The files the tracer's code is in, in the loader's order: `libvc_tracer` and `libvc_core` on `LD_LIBRARY_PATH` (a scratch build first), then beside the binary (`core/`, `lib/`, `lib64/`, `Frameworks/`), then the binary itself when it is ELF or Mach-O |
| `tracer_features(tools, env=None)` | `{"time_limit", "snapshots", "grid_cache", "how", "files"}` | Nothing | What the tracer can do: `KIT_VILLA_PATCHES` names `growth-time-limit` and `grid-cache` outright; otherwise the files are searched for the option names villa compiles in (`time_limit_s`, `snapshot-interval`, `VC_GRID_CACHE_BYTES`, `VC_NORMAL_GRID_CACHE`). `grid_cache` is `bytes` (villa main), `entries` (a build patched to read a grid count), `fixed` (plain `e0bbb8b`) or `unknown` (no file could be read). Results are cached by file size and time |
| `write_zarr_u8(path, shape, chunk, fill, axis="z", name="kit-vc3d-selftest")` | The zarr root Path | `FileExistsError` when `path` holds anything; `OSError` | Uncompressed zarr v2 OME-Zarr (multiscales 0.4), one level `0`, cubic chunks, `/` separator; voxel = `fill(z)`, `fill(y)` or `fill(x)` by `axis`, or `fill(z, y)` returns a whole x row with `axis="row"`. `name` names the multiscale |
| `read_tiff_u8(path)` | `(height, width, bytes)` | `ValueError` for a TIFF that is not one 8-bit sample per pixel, and what `kit.vc3d_io.read_tiff` raises | Reads `vc_render_tifxyz`'s tiled LZW with predictor, strips and PackBits ([vc3d-io](vc3d-io.md)) |
| `read_layers(tif_dir)` | `((layers, height, width), bytes)` from `00.tif`, `01.tif`, ... in numeric order | `ValueError` for a folder with no TIFFs, layers of different sizes, or a file name that is not a number | |
| `write_tiff_f32(path, rows)` | None | `OSError` | Writes over a file at `path`. One-strip uncompressed little-endian float32 TIFF, the layout tifxyz readers accept |
| `write_plane(path)` | The folder Path | `FileExistsError` when `path` holds anything; `OSError` | The self-test's flat tifxyz: 8 x 8 vertices 4 voxels apart from (16, 16) at z = 32, with `meta.json` scale 0.25 |
| `ramp(z)` | `20 + 3 z` (`RAMP_BASE`, `RAMP_STEP`) | Nothing | The first fixture's voxel value |
| `steep(z)` | `8 (z - 16)` clipped to 0..255 (`STEEP_STEP`, `STEEP_Z0`) | Nothing | Separates trilinear from nearest-voxel sampling |
| `xy_ramp(c)` | `min(255, 10 + 4 c)` (`XY_BASE`, `XY_STEP`) | Nothing | Shows which voxel each output pixel samples |
| `sheet_z(x, y, tilt=None)` | float, the tracer fixture's sheet height `64 + 0.6 (x - 64) + 0.3 (y - 64)` | Nothing | `tilt` replaces (0.6, 0.3) (`SHEET_TILT`) |
| `sheet_distance(point, tilt=None)` | float, voxels from (x, y, z) to the sheet | Nothing | |
| `sheet_value(z, y, x)` | 255 within 2 voxels (`SHEET_HALF`) of the sheet, else 0 | Nothing | |
| `sheet_row(z, y, n=SHEET_SIZE)` | `n` bytes of `sheet_value` along x | Nothing | Computes only near the sheet: 119,604 calls for the 128-voxel cube instead of 2,097,152 |
| `write_grid_store(path, lines, width, height, cell=GRID_CELL)` | None | `ValueError` (`a polyline step does not fit in int8`) | Writes over a file at `path`. One slice's polylines as a GridStore v3 file, laid out as villa's `GridStore::save` writes it (magic `0x56434753`, cell 64) |
| `sheet_grid_lines(plane, s, tilt=None)` | A list of integer polylines where the sheet cuts slice `s` of plane `xy`, `xz` or `yz` | Nothing | An untilted sheet gives none on the xy planes |
| `write_sheet_grids(root, tilt=None)` | The folder Path | `FileExistsError` when `root` holds anything; `OSError`, `ValueError` | 128 grid files per plane in `xy/`, `xz/`, `yz/` and `metadata.json` (`spiral-step` 20, `grid-step` 64, `sparse-volume` 1) |
| `tifxyz_points(path)` | A list of valid (x, y, z) vertices (villa writes -1 for the others) | `OSError`, `ValueError` from the TIFF reader | |
| `layer_medians(shape, data)` | A list, the median of each layer's nonzero pixels, None for an empty layer | Nothing | |
| `reverse_layers(shape, data)` | bytes, the stack with its layers reversed | Nothing | What `--flip-normals` should give |
| `read_order(medians)` | `"+N"` when the layers rise like the ramp along +z, `"-N"` when they fall, None otherwise (tolerance 1) | Nothing | |
| `read_sampling(medians, step=CONVENTION_SLICE_STEP)` | `"trilinear"`, `"nearest"` or None, in either layer order | Nothing | `step` is 0.5 voxel |
| `read_registration(line, scale)` | `{"linear", "pixel_origin", "edge_cells", "edge_bracket", "valid_pixels", "width"}`, or None under 4 valid pixels | Nothing | `pixel_origin` 0.5 means pixel centers, 0 pixel corners |
| `trace_fit(points, tilt=None)` | `{"vertices", "reach", "share", "median"}`: count, farthest distance from the seed (voxels), share within 2 voxels of the sheet, median distance | Nothing | |
| `trace_grew(fit)` | True for at least 9 vertices and a reach of at least 25 voxels | Nothing | |
| `mirror_tilt(tilt=None)` | `(-sx, -sy)` | Nothing | The control's sheet |
| `trace_verdict(rc, fit, rc_control, control)` | `"PASS"`, `"FAIL"` or `"VOID"` | Nothing | The rule under Checks and controls |
| `selftest(tools, work, threads=1, timeout=300)` | The report dict under Outputs | `FileExistsError` when `work` holds anything; `OSError` when it cannot be written | Removes `DISPLAY` and `WAYLAND_DISPLAY` from the tools' environment |
| `format_report(report)` | str, the text `selftest` prints | Nothing | |
| `build_parser(p)` | `p`, with the five actions added | Nothing | Called by `kit/cli.py` |
| `find_villa_mcp(tools, given=None, env=None)` | The Path of villa's `vc3d-mcp/run.sh`, or None | Nothing | Search order under `app-mcp` |
| `app_mcp(args, tools)` | `2` with a message on stderr when it cannot start; otherwise it does not return | `OSError` when bash cannot be started | Replaces the process with `bash run.sh --launch VC3D ARGS` (`os.execvpe`) |
| `cmd_vc3d(args)` | The exit code | Nothing of its own | The command's entry |

## Inputs

- **The VC3D tools**, found through the environment variables above: a villa build's `build/bin` (villa `e0bbb8b`'s install step drops `libvolcomp.so`, so run from the build tree), the release AppImage file (`VC3D-COMMIT-DATE-linux-x86_64.AppImage`, 120 to 126 MB, from [villa's releases](https://github.com/ScrollPrize/villa/releases/tag/latest)) or its `squashfs-root`, a container root, or the Mac app.
- **`run`**: the tool's own arguments, passed through unchanged.
- **`selftest`**: none; it writes its own fixtures. A 64-voxel uint8 cube whose value is `20 + 3 z`, an 8 x 8 flat tifxyz at z = 32 (x and y from 16 to 44, 4 voxels apart), a steep z ramp (8 per slice), x and y ramps (4 per voxel), and for the tracer a 128-voxel cube (chunks of 64) whose voxels within 2 of the plane z = 64 + 0.6 (x - 64) + 0.3 (y - 64) are 255, with normal grids for that sheet and for its mirror. Renders use `--scale 1` (and 2 for registration), `--group-idx 0`, `--cache-gb 1`, 5 layers (4 layers 0.5 voxel apart for sampling, 1 for registration) and `--tif-output`; grows use generations 3, `step_size` 20, `min_area_cm` 0, `voxelsize` 10.0, `use_cuda` false and the seed (64, 64, 64).
- **`app-mcp`**: a villa checkout with `tools/vc3d-mcp/run.sh`, and the VC3D app found by the lookup (not through `VC_ROOTFS`).

## Outputs

**`which`** prints `KIND: FOLDER (started HOW)`, then one line per pipeline tool (`  TOOL: found (STAGE stage)` or `  TOOL: missing: AutoPipeline's STAGE stage runs it (...)`), `  VC3D: found` or `missing` (the app; AutoPipeline does not need it), and `AutoPipeline: N of its 5 VC3D tools found` with `; missing ...` when any is.

**`env`** prints four `export NAME=VALUE` lines (`QT_QPA_PLATFORM`, `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `OMP_WAIT_POLICY`), quoted for the shell where a value needs it, and `unset DISPLAY WAYLAND_DISPLAY`, ready for `eval`.

**`run`** prints what the tool prints and returns its exit code.

**`selftest`** prints one `[PASS]`, `[FAIL]` or `[VOID]` line per check, the conventions it measured, `[MISSING]` lines for absent pipeline tools and `verdict: PASS` or `verdict: FAIL`. With `--json`:

| Field | Type | Meaning |
| --- | --- | --- |
| `tools` | str | The `which` line for the tool set |
| `work` | str | The folder holding the fixture and outputs |
| `checks` | list | One object per check: `check` (name), `pass` (bool), `detail` (str), and `void: true` for a VOID check |
| `pipeline_tools` | list | `tool`, `stage`, `what`, `found` for each of the five pipeline tools, and `alternative` for one villa removed |
| `flip_normals` | str | `supported` or `absent` (whether `--help` mentions `--flip-normals`); missing when the renderer did not start |
| `default_order` | str or null | `+N` when layer index grows along the normal N = d(point)/d(column) x d(point)/d(row) without the flag, `-N` the other way |
| `conventions.default_order` | str or null | The same |
| `conventions.sampling` | str or null | `trilinear` or `nearest` |
| `conventions.pixel_origin` | float | 0.5 when output pixel p samples grid point (p + 0.5) / scale (pixel centers), 0.0 for pixel corners |
| `conventions.edge_loss_cells`, `conventions.edge_loss_bracket` | float, [float, float] | Grid cells at each surface edge that render empty, and the range they were measured in |
| `trace.verdict` | str | `PASS`, `FAIL` or `VOID`; `trace` is there only when `vc_grow_seg_from_seed` is |
| `trace.tilt`, `trace.mirror_tilt` | [float, float] | The sheet's dz/dx and dz/dy, (0.6, 0.3), and the control's, (-0.6, -0.3) |
| `trace.grids`, `trace.mirror_grids`, `trace.no_grids` | object | `vertices` (int), `reach` (voxels from the seed), `share` (on the sheet within 2 voxels), `median` (voxels) for the grow with the sheet's grids, the control, and a grow without grids that is reported and not scored; `mirror_grids.share_on_mirror` is the control's share on its own sheet |
| `verdict` | str | `PASS` only when every check passed; a VOID check counts as not passed |

Check names, in order: `render_starts`, `render_default`, `render_flip_normals` (only when the flag exists), `flip_reverses`, `flip_equals_reversed_stack`, `render_trilinear`, `render_registration`, `trace_follows_grids` (only with the tracer).

Files in `--work`: `render-help.log`; the fixtures `ramp.zarr`, `steep.zarr`, `ramp-x.zarr`, `ramp-y.zarr`, `plane.tifxyz`, `sheet.zarr`, `sheet.normal-grids/`, `mirror.normal-grids/`; each render's layer folder and log (`render-default`, `render-flip_normals`, `render-steep`, `render-x-1`, `render-x-2`, `render-y-1`, `render-y-2`); each grow's parameters, log and surface (`grow-grids.json`, `grow-grids.log`, `grown-grids/`, and the same for `mirror` and `nogrids`).

**`app-mcp`** becomes villa's `run.sh`; what it prints is villa's.

| Exit code | Meaning |
| --- | --- |
| `0` | `which`: all five pipeline tools found. `env`: always. `run`: the tool exited 0. `selftest`: verdict PASS. `app-mcp`: whatever villa's `run.sh` returns |
| `1` | `which`: a pipeline tool is missing. `selftest`: verdict FAIL (a VOID check included). Any action: an error the command does not catch, with a Python traceback |
| `2` | No tools found, or a `VC_APPIMAGE` that cannot be used (message on stderr); `run`: the tool is not in the tools folder; `selftest`: `--work` holds something; `app-mcp`: no villa `run.sh`, or no runnable VC3D app; or a usage error from the argument parser |
| other | `run` passes the tool's own exit code through; a tool killed by a signal shows as 256 minus the signal number (245 for SIGSEGV) |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument, such as a tool argument starting with a dash without `--` before it | Check the command against Commands and options; put `--` before the tool's own options |
| `no VC3D tools found: set VC_APPIMAGE to villa's release AppImage (https://github.com/ScrollPrize/villa/releases/tag/latest) or the folder it extracts to, VC_BIN to a directory holding vc_render_tifxyz, VC_ROOTFS to an unpacked container root, or put the tools on PATH (docs/tools/vc3d.md)`, exit code 2 | None of the five lookups found `vc_render_tifxyz` | Set `VC_BIN` or `VC_APPIMAGE` (Quick start) |
| `error: VC_APPIMAGE is PATH, which does not exist: set it to villa's release AppImage (*-linux-x86_64.AppImage from https://github.com/ScrollPrize/villa/releases/tag/latest) or to the squashfs-root folder it extracts to`, exit code 2 | `VC_APPIMAGE` names nothing | Fix the path, or download the AppImage from villa's releases |
| `error: PATH is not executable: run chmod +x on it, then try again` | The AppImage file lacks its execute bit | `chmod +x PATH` |
| `error: PATH --appimage-extract could not run: ...` | The file cannot run here (another architecture, a broken download) or ran past 900 s | Check the file's sha256 and that it is the Linux x86_64 AppImage |
| `error: PATH --appimage-extract exited N without writing squashfs-root/AppRun: ...` | The extraction failed; the last 300 characters of its stderr follow | Download the AppImage again; check free disk space under `KIT_HOME` |
| `error: FOLDER is not an extracted AppImage (it needs AppRun and usr/bin): point VC_APPIMAGE at the .AppImage file, or at the squashfs-root folder its --appimage-extract writes` | `VC_APPIMAGE` is a folder without `AppRun` and `usr/bin` | Point it at the file, at `squashfs-root`, or at the folder holding `squashfs-root` |
| `error: could not unpack or link the AppImage under FOLDER: ...; set KIT_HOME to a folder you can write` | The kit home is read-only or full | Set `KIT_HOME` to a writable folder |
| `error: LINK is not a link kit made; move it, or set KIT_HOME to another folder` | Something else in the AppImage's links folder has a tool's name | Move it, or use another `KIT_HOME` |
| `error: FOLDER already holds files; name a new or empty folder`, exit code 2 | `selftest --work` names a folder that is not empty; nothing in it was touched | Leave `--work` out, or name a new folder |
| `TOOL not in FOLDER`, exit code 2 | `run` names a program the tool set does not have or that cannot be executed, or gives a path | `python -m kit vc3d which` shows the folder and the pipeline tools in it |
| `  TOOL: missing: AutoPipeline's STAGE stage runs it (...)`, exit code 1 | A build without that tool. villa removed `vc_tifxyz_selfcross` and `vc_flatten` on 29 October 2026 (`e1aa625a6`) | It matters only for the AutoPipeline release; the line names what it runs in place of a removed tool |
| `[FAIL] render_starts: vc_render_tifxyz --help exit N with no display` | The renderer cannot start: a missing library such as `libvolcomp.so: cannot open shared object file` (villa `e0bbb8b`'s install step), or a binary for another system | Run from the build tree or copy `libvolcomp.so`; read `render-help.log` in `--work` |
| `[FAIL] render_default: exit N; output unreadable: ...` | The render wrote no readable layer TIFFs | Read `render-default.log` in `--work` |
| `[FAIL] render_trilinear: ...` or `[FAIL] render_registration: ...` | The build samples or registers pixels differently from villa `e0bbb8b` | Do not trust its renders against the published ones; compare with the numbers under Checks and controls |
| `this binary cannot put layers in the team's order; build villa main or reverse the stack` | The renderer has no `--flip-normals` (the published container image) | Use a current build, or reverse the layer order before inference |
| `[VOID] trace_follows_grids: ... does not count as a pass` | The control (grids for the mirror sheet) did not grow and miss the sheet, so the check cannot show the tracer reads its grids | Read `grow-mirror.log`; the verdict is FAIL until the control misses |
| `[FAIL] trace_follows_grids: ... exit N, no surface` | The tracer did not run or wrote no surface | Read `grow-grids.log` in `--work` |
| `PATH: expected one 8-bit sample per pixel, found KIND` | A render layer is not 8-bit (`read_tiff_u8`) | The self-test reads 8-bit layers; check the build's `--tif-output` |
| `FOLDER: no layer TIFFs` | A render folder has no `*.tif` | Read that render's log |
| `FOLDER: layers differ in size {...}` | The layers of one render have different shapes | A broken build; read the log |
| `a polyline step does not fit in int8` | `write_grid_store` was given points more than 127 apart | Split the polyline into shorter steps |
| `villa's tools/vc3d-mcp not found: pass --villa or set VILLA_DIR to a villa checkout`, exit code 2 | No `run.sh` in any searched folder | `--villa PATH` to a villa checkout |
| `app-mcp needs the VC3D app runnable directly (VC_BIN, VC_APPIMAGE or PATH); kit.vc3d_bridge drives the app over the same bridge from Python`, exit code 2 | No tools, a tool set without `VC3D`, or `VC_ROOTFS` | Point `VC_BIN` or `VC_APPIMAGE` at a set with the app, or use [vc3d-bridge](vc3d-bridge.md) |

## How it works

1. **Lookup** (`find_tools`). The first of `VC_ROOTFS`, `VC_BIN`, `VC_APPIMAGE`, `PATH` (searched for `vc_render_tifxyz`, `PROBE`) and `MAC_BIN` wins. A `VC_ROOTFS` tool starts as `ROOT/usr/lib/TRIPLET/ld-linux-*.so.* --library-path DIRS ROOT/usr/local/bin/TOOL ARGS`.
2. **AppImages** (`appimage_tools`). An AppImage's programs need its bundled loader and libraries, which its `AppRun` sets up, choosing the program by the name it was started as; started directly they crash (exit 139, measured 12 October). So kit unpacks a file once with its own `--appimage-extract` (no FUSE) into the kit home, then makes a link to `AppRun` named after every executable in `usr/bin`, and starts every tool through those links. The unpack folder is named from the file's path, size and modification time, so a new download unpacks again. A `VC_BIN` or `PATH` entry inside an extracted AppImage gets the same links and a note saying so.
3. **The headless environment** (`headless_env`). Qt's offscreen platform; `OMP_NUM_THREADS` from `--threads`, `VC_THREADS`, `OMP_NUM_THREADS` or `cpu_limit()`, because a container often sees every host core and the tracer's pools would size themselves to the host; OpenBLAS's pool off (`OPENBLAS_NUM_THREADS=1`), because the tracer already parallelizes with OpenMP.
4. **`which`** asks `Tools.has` for each of `PIPELINE_TOOLS`: `vc_gen_umbilicus` (umbilicus stage), `vc_grow_seg_from_seed` (trace), `vc_tifxyz_selfcross` (qa), `vc_flatten` (flatten), `vc_render_tifxyz` (render). A missing tool that villa removed names its replacement (`ALTERNATIVES`: villa's census kernel for `vc_tifxyz_selfcross`, `flatboi` for `vc_flatten`).
5. **`selftest`** (`selftest`), in a new or empty folder and with `DISPLAY` and `WAYLAND_DISPLAY` removed:
   1. `vc_render_tifxyz --help` must mention `--volume` (`render_starts`); whether it mentions `--flip-normals` is recorded.
   2. The plane is rendered through the `20 + 3 z` cube with 5 layers, with and without the flag. Each layer's median must be within 1 of the ramp at its z, in one order or the other (`read_order`); the flagged stack must be the plain stack reversed byte for byte.
   3. Four layers 0.5 voxel apart through the steep ramp must give the interpolated values, not the nearest voxel's (`read_sampling`).
   4. One-layer renders through the x and y ramps at scales 1 and 2 must map pixels linearly (to a quarter voxel) onto the surface, with one pixel origin for all four; the empty edge is the midpoint of the measured bracket, rounded to an eighth of a cell.
   5. With the tracer: three grows from (64, 64, 64), with the sheet's grids, the mirror sheet's grids and none, each scored against the true sheet by `trace_fit`, then judged by `trace_verdict`. The folder starts empty, so a surface of an earlier run is never scored.
   6. The verdict is PASS only when every check passed.
6. **`app-mcp`** (`app_mcp`) finds villa's `run.sh`, builds the headless environment without `DISPLAY` and `WAYLAND_DISPLAY`, sets `VC3D_BINARY`, and replaces itself with `bash run.sh --launch VC3D ARGS`.

The TIFF reading is `kit.vc3d_io.read_tiff` ([vc3d-io](vc3d-io.md)); the kit home is `kit/kithome.py` ([kithome](kithome.md)). Standard library only.

## Cost and time

On real builds the self-test took about 2 s (villa `e0bbb8b` and the AppImages above, October 2026, 4-CPU cloud container). Against the stand-in tools it took 5 to 30 s (2026-12-25, a busy 4-core cloud container). The time to unpack an AppImage (120 to 126 MB, once per file) and the self-test's memory are Not measured. Nothing here rents compute.

## For agents

- **Command:** `python -m kit vc3d which`, then `python -m kit vc3d selftest --json`.
- **Parse:** `which`: the exit code and the `AutoPipeline: N of its 5 VC3D tools found` line. `selftest --json`: `verdict`, `flip_normals`, `default_order`, `conventions.sampling`, `conventions.pixel_origin`, each `checks[].pass` and `void`, `trace.verdict`, and `pipeline_tools[].found`.
- **Rerun:** Safe. `which` and `env` change nothing (an AppImage is unpacked only the first time). `selftest` needs a new or empty `--work` each time; the default makes one.
- **Success:** `which` exit 0; `selftest` exit 0 with `verdict` `PASS` and `flip_normals` `supported`.
- **Not a pass:** a VOID `trace_follows_grids`; a self-test PASS with `flip_normals` `absent` (layers come out in the wrong order unless reversed) or with pipeline tools missing; a self-test run against stand-in binaries (it shows the checker works, not that VC3D does); a PASS taken as evidence about a real surface or render, which the self-test never sees.
- **Go-ahead:** Nothing.
- **Never:** take a self-test PASS as evidence about a traced surface, or call an ink map made from a render a reading.

## Tests

`python3 -m unittest tests.test_vc3d -v`: 46 tests (one skipped), 12 s to two minutes depending on the machine, because the self-test runs many times against slow stand-ins. They cover the lookup order and the container loader, the CPU and memory limits, the headless environment, `env` with and without tools, `run` (arguments, environment, exit code, a path refused) and `app-mcp` (search and start) with shell scripts, the TIFF reader on a layer VC3D wrote, the fixture writers and their refusal of a used folder, every self-test check against stand-ins that get it right and wrong, the grid file layout, and the AppImage route with a stand-in `AppRun`.

They do not run VC3D: `TestRealBuild` runs only with `KIT_VC3D_SELFTEST=1` and tools found. Not covered: a real AppImage, the macOS app bundle, `VC_ROOTFS` beyond its command line, and the cgroup v1 files.

## History

- 2026-12-25: on public `main` (on top of `c945984`), from the copy in the AutoPipeline 0.1.12 release. Left out: `mcp`, `tools` and `call`, whose modules are only in the vc3d-agent package. Changed: the self-test and the fixture writers refuse a folder that holds anything, where they used to write over files and delete `grown-*` folders in it; links kit did not make are left alone; `run` takes a program's name, not a path.
- 2026-10-24: in the [vc3d-agent](vc3d-agent.md) package 1.1.1 (`9edcbf1`).

## Related

- [vc3d-agent](vc3d-agent.md): the package that serves these steps to AI agents over MCP.
- [vc3d-bridge](vc3d-bridge.md): the Python client for the VC3D app's agent bridge.
- [autopipeline](autopipeline.md): the release that runs the five tools `which` checks.
- [vc3d-catalog](vc3d-catalog.md): links to the volumes and segments to give these tools.
- [vc3d-io](vc3d-io.md) and [kithome](kithome.md): the TIFF reader and the kit home this command uses.
- [vc3dfix](vc3dfix.md): runs VC3D through a relay that keeps S3's false 404s out.
