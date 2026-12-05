# vc3dtheme: theme stock VC3D with a Qt style sheet

`python -m kit vc3dtheme` builds, installs and checks Qt style sheets (Modern Dark, Modern Light, High Contrast, or your own theme file) that restyle stock VC3D from outside, through Qt's own `-stylesheet` flag; no VC3D change or rebuild.

| Field | Value |
| --- | --- |
| Id | `vc3dtheme` |
| Status | Current |
| Kind | kit command, kit module |
| Area | Viewers and apps |
| Run | `python -m kit vc3dtheme list`, `python -m kit vc3dtheme build`, `python -m kit vc3dtheme install`, `python -m kit vc3dtheme check`, `python -m kit.vc3dtheme`, `from kit import vc3dtheme` |
| Code | `kit/vc3dtheme.py`, `kit/data/vc3dthemes/theme.qss.in`, `kit/data/vc3dthemes/modern-dark.vc3dtheme`, `kit/data/vc3dthemes/modern-light.vc3dtheme`, `kit/data/vc3dthemes/high-contrast.vc3dtheme`, `kit/cli.py` (`build_parser`), `scripts/media/vc3dtheme_shots.py` |
| Tests | `tests/test_vc3dtheme.py` |
| Needs | Python 3.10 or newer, standard library only. `check --qt` also needs PySide6 (tested with PySide6-Essentials 6.12.1). To use a sheet: any VC3D build with Qt 6 (checked with villa's Linux AppImage `7154682`, Qt 6.10.2) |
| Runs on | Any CPU: `build` takes 0.5 s for one theme with its 32 icons (measured 2026-12-05, 4-core cloud container) |
| Network | None |
| Writes | `build`: `DIR/theme.qss` and `DIR/icons/*.png`. `install`: the same under `~/.config/vc3d-themes/THEME/` (`$XDG_CONFIG_HOME/vc3d-themes`, or `%APPDATA%\vc3d-themes` on Windows, or `--root`). `check` of a theme id builds into a temporary folder. Nothing else |
| Go-ahead | Not needed: it writes only your own theme folder |
| Released | Public `main` from the change that adds it, in the Scrolls kit release entry |
| Checked | 2026-12-05 against commit `fbf3687` |

## What it does

VC3D is villa's viewer and tracing app. Its command palette and settings search were merged in villa PR [#2688](https://github.com/ScrollPrize/villa/pull/2688) (5 Dec 2026) after the PR's built-in theme engine was taken out of it (commit `71ad7acbb`, "VC3D: remove the built-in theme support"). Stock VC3D has no theme menu, but it is a Qt app, and every Qt app accepts an application style sheet with `-stylesheet FILE` and a widget style with `-style NAME`. This tool turns the removed engine's themes into plain files for those flags.

A theme is a small JSON file (`.vc3dtheme`) of named colors and sizes, the tokens. `build` fills the tokens into one style sheet template (`kit/data/vc3dthemes/theme.qss.in`, 880 lines covering menus, tabs, buttons, fields, spin boxes, sliders, lists, trees, tables, scroll bars, dock panels and tool tips), draws the 16 small icons the sheet uses (check marks, dashes and chevrons in the theme's colors, at 1x and 2x) and writes the sheet with each icon's absolute path. `install` does the same into a per-user folder and prints the launch line. `check` reads a sheet the way Qt would and reports what would break it; `check --qt` also has Qt itself parse it.

The sheet styles the application chrome only. Viewer canvases, overlays and anything else that sets its own style sheet keep their colors, because a widget's own sheet wins over the application sheet.

Two limits come from stock VC3D, not from the sheet. VC3D's main window sets a small style sheet of its own (the menu bar's colored gradient, dock title and tab backgrounds and three dock panels), and Qt prefers it over the application sheet, so those keep VC3D's colors. Qt's palette cannot be set from a style sheet, and VC3D picks a light or dark palette from the system's color scheme, so a few unstyled corners follow the system: run a dark theme when the system is dark and Modern Light when it is light.

## When to use it

- You want VC3D to look modern, or need a high-contrast look, without patching or rebuilding it.
- You made your own `.vc3dtheme` file and want a sheet and a check before you launch with it.
- You edited a `.qss` by hand and want to know whether Qt will take it (Qt drops a sheet whole on one parse error).

Do not use it:

- To change a viewer's colors (the CT, overlays, the 5 mm bar): use VC3D's own viewer settings.
- On VC3D builds older than Qt 6: not tested.

## Quick start

```bash
python3 -m kit vc3dtheme install modern-dark
VC3D -style Fusion -stylesheet "$HOME/.config/vc3d-themes/modern-dark/theme.qss"
```

With villa's AppImage, name the app first: `./VC3D-....AppImage VC3D -style Fusion -stylesheet ...`. On macOS: `/Applications/VC3D.app/Contents/MacOS/VC3D -style Fusion -stylesheet ...`.

What `install` printed (2026-12-05):

```
kit vc3dtheme install: Modern Dark -> /root/.config/vc3d-themes/modern-dark/theme.qss (32 icons)
launch stock VC3D with:
  VC3D -style Fusion -stylesheet "/root/.config/vc3d-themes/modern-dark/theme.qss"
```

It worked when VC3D opens with slate panels, rounded fields and a cyan accent. If VC3D looks unchanged, Qt dropped the sheet: run `python3 -m kit vc3dtheme check ~/.config/vc3d-themes/modern-dark --qt`.

![VC3D's Viewer Controls panel, stock and with the three sheets](../assets/vc3dtheme/vc3d-themes-compare.png)

Synthetic demo: VC3D's Viewer Controls panel, stock (top left) and with the Modern Dark, Modern Light and High Contrast sheets. Interface only, no scan data. Full windows: [Modern Dark](../assets/vc3dtheme/vc3d-modern-dark.png), [Modern Light](../assets/vc3dtheme/vc3d-modern-light.png), [High Contrast](../assets/vc3dtheme/vc3d-high-contrast.png).

## Checks and controls

The control is the checker refusing broken sheets: `tests/test_vc3dtheme.py` feeds it seven broken sheets (a selector list ending in a comma, a rule that never closes, a stray closing brace, a three-hex-digit-short color, a placeholder left in, an icon URL not pointed at a file, an open comment) and each must be caught, and Qt itself must refuse one (`check --qt`, exit 1). Each built-in theme must then build with no problem, pass the same checker and parse in Qt.

On 2026-12-05 all three built-in sheets passed `check --qt` with PySide6 6.12.1, and villa's stock Linux AppImage `7154682` (Qt 6.10.2), run under Xvfb with each sheet, drew the themed chrome in the screenshots above (`scripts/media/vc3dtheme_shots.py`). Not checked: macOS and Windows builds of VC3D, and every VC3D panel (the screenshots show the main window and Viewer Controls).

Claim label: None. The tool restyles an app; it makes no scientific claim.

## Commands and options

### `python -m kit vc3dtheme list`

```
usage: python -m kit vc3dtheme list [-h] [--json]
```

Prints each built-in theme: id, color scheme, description.

| Option | Default | Meaning |
| --- | --- | --- |
| `--json` | off | Print a JSON list of `id, name, colorScheme, description` |

### `python -m kit vc3dtheme build`

```
usage: python -m kit vc3dtheme build [-h] --out OUT [--json] theme
```

| Option | Default | Meaning |
| --- | --- | --- |
| `theme` | required | A built-in id (`modern-dark`, `modern-light`, `high-contrast`) or the path of a `.vc3dtheme` file |
| `--out OUT` | required | Folder to write `theme.qss` and `icons/` into; made if missing, files in it replaced |
| `--json` | off | Print the record as JSON |

### `python -m kit vc3dtheme install`

```
usage: python -m kit vc3dtheme install [-h] [--root ROOT] [--json] theme
```

| Option | Default | Meaning |
| --- | --- | --- |
| `theme` | required | As for `build` |
| `--root ROOT` | None, meaning `~/.config/vc3d-themes` (`$XDG_CONFIG_HOME/vc3d-themes`; `%APPDATA%\vc3d-themes` on Windows) | Theme folder; the theme goes into `DIR/THEME-ID/` |
| `--json` | off | Print the record as JSON |

### `python -m kit vc3dtheme check`

```
usage: python -m kit vc3dtheme check [-h] [--qt] [--json] target
```

| Option | Default | Meaning |
| --- | --- | --- |
| `target` | required | A built folder (reads `theme.qss` in it), a `.qss` file, a built-in id or a `.vc3dtheme` file (built into a temporary folder first) |
| `--qt` | off | Also have Qt parse the sheet; needs PySide6, else reported as skipped |
| `--json` | off | Print `{sheet, problems, qt}` as JSON |

### `scripts/media/vc3dtheme_shots.py`

Remakes the screenshots under `docs/assets/vc3dtheme/` from an extracted VC3D AppImage, under Xvfb, with xdotool and ImageMagick (Linux only).

| Option | Default | Meaning |
| --- | --- | --- |
| `--vc3d` | required | The AppImage's extracted `squashfs-root` folder (`APPIMAGE --appimage-extract`) |
| `--build` | `villa VC3D AppImage` | Which VC3D build it is, written into the sidecars |
| `--out` | `docs/assets/vc3dtheme` | Where the PNGs and sidecars go |

## Python API

| Function | Returns | Raises | Notes |
| --- | --- | --- | --- |
| `builtin_ids()` | sorted list of built-in theme ids | | |
| `resolve(theme)` | dict `id, name, description, colorScheme, tokens, qss` with the base chain merged | `ThemeError` | Missing tokens come from `base`, then from `modern-dark` |
| `render(resolved, icon_dir)` | `(sheet text, unknown token names)` | | Does not write anything |
| `build(theme, out)` | record (see Outputs) | `ThemeError` | Writes the sheet and icons |
| `check_sheet(text, base_dir=None)` | list of problem strings, empty when fine | | Standard library only |
| `qt_parse(text)` | `True`, `False`, or `None` without PySide6 | | Sets `QT_QPA_PLATFORM=offscreen` when it is unset |
| `add_arguments(parser)`, `run(args)` | `run`: exit code | | How `kit/cli.py` wires the subcommand |
| `main(argv=None)` | exit code | | `python -m kit.vc3dtheme` |
| `parse_color(value)` | `(r, g, b, a)` or `None` | | `#rgb`, `#rrggbb`, `#aarrggbb` (alpha first, as Qt reads it) |

## Inputs

A theme file is UTF-8 JSON:

| Field | Type | Meaning |
| --- | --- | --- |
| `vc3dTheme` | 1 | Format version; anything else is refused |
| `name`, `description`, `author` | string | Shown by `list` |
| `colorScheme` | `dark` or `light` | Which system color scheme it is meant for |
| `base` | built-in id, optional | Theme to take missing tokens from |
| `tokens` | object, name to string | Colors (`#rrggbb`), lengths (`6px`) and the `mono` font list; names are lower case letters, digits and `_`; a value may not hold `{`, `}`, `;` or a line break |
| `qss` | string, optional | Extra rules appended after the template; may use the tokens |

The token names are those of `modern-dark.vc3dtheme` (52 of them, such as `window`, `text`, `accent`, `border`, `radius`). The 16 icons take their color from `on_accent`, `on_accent_disabled`, `accent`, `text`, `text_secondary`, `text_muted` and `accent_soft_text`, which must be `#rrggbb` (or `#rgb`, `#aarrggbb`).

## Outputs

`build` and `install` print the sheet path, the icon count and the launch line. Files: `DIR/theme.qss` (about 25 KB) and `DIR/icons/NAME.png` and `NAME@2x.png` for 16 names (10 to 28 px RGBA PNGs). The sheet names each icon by absolute path, because Qt resolves a relative `url()` in an application sheet against the current folder, so rebuild rather than move a built folder.

| Field | Type | Meaning |
| --- | --- | --- |
| `theme` | string | Theme id |
| `name` | string | Theme name |
| `sheet` | string | Absolute path of `theme.qss` |
| `icons` | int | Icon files written (32) |
| `problems` | list | Build problems: an icon token that is not a color, an unknown `@token@` |
| `check` | list | What `check_sheet` found in the written sheet |
| `launch` | string | The launch line |

| Exit code | Meaning |
| --- | --- |
| `0` | Built or checked with no problems |
| `1` | Written or read, but a problem was found (listed) |
| `2` | Bad arguments, an unknown theme, an unreadable or invalid theme file |

## Failure modes

| What you see | Why | What to do |
| --- | --- | --- |
| `usage: ...` then `error: ...` on stderr, exit code 2 | A missing or wrong argument | Check the command against Commands and options |
| `kit vc3dtheme: no theme 'X': use one of high-contrast, modern-dark, modern-light or a .vc3dtheme file` | Not a built-in id and no such file | `list`, or give the file's path |
| `... is not a theme file (it needs "vc3dTheme": 1)` | Wrong JSON | Start from a copy of `kit/data/vc3dthemes/modern-dark.vc3dtheme` |
| `problem: icon NAME: token T is not a #rrggbb color` | An icon token holds a name or `rgba()` | Give that token a hex color |
| `problem: unknown token @x@` | Your `qss` uses a token no theme defines | Add the token or fix the name |
| `kit vc3dtheme: cannot read theme PATH: ...` | Not a file, or not JSON | Fix the path or the JSON |
| `PATH: "tokens" must map names to strings` or `PATH: "qss" must be a string` | Wrong type in the theme file | Use strings |
| `PATH: token name 'X' must be lower case letters, digits and _` | A token name with capitals or dashes | Rename it (`accent_soft`, not `accent-soft`) |
| `PATH: token X holds {, }, ; or a line break, which would break the sheet` | A value that could end a rule early | Put extra rules under `qss`, not in a token |
| `kit vc3dtheme: base 'X' is not a built-in theme (...)` | `base` names an unknown theme | Use `modern-dark`, `modern-light` or `high-contrast` |
| `the base chain of X loops or is deeper than 4` | Built-in bases point at each other | Not reachable with the shipped files; report it |
| `problem: comment opened at offset N never closes` or `string opened at offset N never closes` | A `/*` or quote with no end | Close it |
| `kit vc3dtheme check: cannot read PATH: ...` (exit 2) | The folder has no `theme.qss`, or the file is unreadable | Build it first, or point at the `.qss` |
| VC3D starts but looks unchanged; Qt prints `Could not parse application stylesheet` | Qt dropped the sheet | `check DIR --qt`, fix what it lists |
| Menu bar still has VC3D's gradient | VC3D's main window sets it in its own sheet, which wins | Expected; see What it does |
| Dark theme with dark text in a few labels | The system is in light mode, so VC3D used its light palette | Switch the system to dark mode, or use Modern Light |
| AppImage: `unknown tool '-style'` | The AppImage picks the tool by its first argument | Put `VC3D` first: `APPIMAGE VC3D -style Fusion -stylesheet ...` |

## How it works

1. `resolve` reads the theme file, follows `base` (at most 4 deep, no loops) and falls back to `modern-dark`, so every token the template uses has a value; `mono` defaults to a monospace font list.
2. `render` points every `url(vc3dtheme:@name@/X.png)` at the icon folder and replaces each `@token@` (pattern `@([a-z][a-z0-9_]*)@`) with its value.
3. Icons: each of the 16 recipes in `ICONS` (shape, size 10, 12 or 14 px, color token, stroke weight, chevron span as fractions of the size) is drawn as round-capped strokes, sampled 4 x 4 per pixel (`SUPERSAMPLE`) for smooth edges, and written as an RGBA PNG with `zlib`. The recipes are the ones VC3D's removed theme engine used.
4. `check_sheet` blanks comments, then walks braces: every rule needs a selector that does not end in a comma, braces must balance and not nest; hex colors must have 3, 6 or 8 digits; every `url()` must name an existing PNG; no `@token@` or `vc3dtheme:` URL may be left.
5. `qt_parse` sets the sheet on an offscreen `QApplication` with the Fusion style, polishes one widget and fails if Qt logs that it cannot parse the style sheet.

## Cost and time

`build` of one theme: 0.5 s; the unit tests: about 2 s (measured 2026-12-05, 4-core cloud container). Runs anywhere; rents nothing.

## For agents

- **Command:** `python3 -m kit vc3dtheme install modern-dark --json`; to check: `python3 -m kit vc3dtheme check DIR --qt --json`.
- **Parse:** `sheet` and `launch` from `install`; `problems` (empty list) and `qt` (`true`) from `check`.
- **Rerun:** Safe; a rerun replaces the sheet and icons in the same folder.
- **Success:** Exit 0 with `problems: []`, and `qt: true` when `--qt` ran.
- **Not a pass:** `qt: null` (PySide6 missing: Qt never parsed it); a sheet checked in one folder and then moved (its icon paths break).
- **Go-ahead:** Nothing.
- **Never:** Copy VC3D's own source into a theme; edit `theme.qss.in` without running the tests.

## Tests

`python3 -m unittest tests.test_vc3dtheme -v`: every built-in theme builds, passes the checker and has all 32 icons; the template uses no token the base lacks; icon pixels take their token's color and corners stay transparent; seven broken sheets are each caught; bad theme files are refused; the command line's exit codes. The Qt parse test runs only where PySide6 imports (skipped otherwise). Not tested here: a live VC3D window (see `scripts/media/vc3dtheme_shots.py`).

## History

- 2026-12-05: first version. The template, the three themes and the icon recipes are Chase Hendrick's own work from his villa branch `vc3d-palette-theme-offsets-oct22` (before commit `71ad7acbb` removed them from villa PR #2688), now Apache-2.0 here and turned into external files for stock VC3D.

## Related

- [vc3d-plugins](vc3d-plugins.md): VC3D Plugins menu manifests.
- [GLOSSARY: VC3D theme pack](../../GLOSSARY.md).
- [Release media](../assets/README.md): the screenshots' rows and sidecars.
