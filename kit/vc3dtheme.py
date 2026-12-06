"""VC3D theme pack: Qt style sheets for stock VC3D, loaded with Qt's own -stylesheet flag.

villa's VC3D has no built-in themes; people style it with Qt's external theming. This tool builds a ready style
sheet and its icons from a small theme file, checks it, and installs it where a launch line can find it:

  python3 -m kit vc3dtheme list [--json]
  python3 -m kit vc3dtheme build THEME --out DIR [--json]
  python3 -m kit vc3dtheme install THEME [--root DIR] [--json]
  python3 -m kit vc3dtheme check DIR_OR_THEME [--qt] [--json]

THEME is a built-in id (modern-dark, modern-light, high-contrast) or the path of a .vc3dtheme file. A theme file is
JSON: {"vc3dTheme": 1, "name", "description", "colorScheme", "base" (optional built-in id it extends), "tokens"
(name to value), "qss" (optional extra rules, appended)}. Every token missing from a theme comes from its base, and
in the end from modern-dark.

build writes DIR/theme.qss and DIR/icons/*.png (16 icons at 1x and 2x, drawn here, standard library only). The
sheet names its icons by absolute path, because Qt resolves a relative url() in an application style sheet against
the current folder, not the sheet's. So move a built folder only by building it again.

Launch stock VC3D with the built sheet:

  VC3D -style Fusion -stylesheet ~/.config/vc3d-themes/modern-dark/theme.qss

What a sheet cannot change: VC3D's main window sets its own small style sheet (menu bar gradient, dock titles, tab
backgrounds and three dock panels), and a widget's own sheet beats the application sheet, so those keep VC3D's
colors. Qt's palette cannot be set from a sheet either, so unstyled corners follow VC3D's light or dark palette,
which VC3D picks from the system appearance: pick a theme that matches it.

Exit codes: 0 ok, 1 a check found problems, 2 bad arguments or an unreadable theme.
"""

import argparse
import json
import math
import os
import re
import struct
import sys
import zlib
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "vc3dthemes"
TEMPLATE = DATA / "theme.qss.in"
SUFFIX = ".vc3dtheme"
DEFAULT_BASE = "modern-dark"
DEFAULT_MONO = '"JetBrains Mono", "SF Mono", Menlo, Consolas, "DejaVu Sans Mono", monospace'
PLACEHOLDER = re.compile(r"@([a-z][a-z0-9_]*)@")
ICON_URL = "vc3dtheme:@name@/"
MAX_BASE_DEPTH = 4

# Each icon: name, size in px at 1x, shape, the token whose color it takes, stroke weight and chevron half width
# (fractions of the icon size). The same recipes the VC3D theme engine used, redrawn here.
ICONS = (
    ("check", 14, "check", "on_accent", 0.15, 0.00),
    ("check-disabled", 14, "check", "on_accent_disabled", 0.15, 0.00),
    ("dash", 14, "dash", "on_accent", 0.00, 0.00),
    ("dash-disabled", 14, "dash", "on_accent_disabled", 0.00, 0.00),
    ("menu-check", 14, "check", "accent", 0.15, 0.00),
    ("chevron-down", 12, "down", "text_secondary", 0.12, 0.30),
    ("chevron-down-disabled", 12, "down", "text_muted", 0.12, 0.30),
    ("chevron-down-hover", 12, "down", "text", 0.12, 0.30),
    ("chevron-right", 12, "right", "text_secondary", 0.12, 0.30),
    ("chevron-right-selected", 12, "right", "accent_soft_text", 0.12, 0.30),
    ("spin-up", 10, "up", "text_secondary", 0.14, 0.38),
    ("spin-down", 10, "down", "text_secondary", 0.14, 0.38),
    ("spin-up-disabled", 10, "up", "text_muted", 0.14, 0.38),
    ("spin-down-disabled", 10, "down", "text_muted", 0.14, 0.38),
    ("spin-up-hover", 10, "up", "accent", 0.14, 0.38),
    ("spin-down-hover", 10, "down", "accent", 0.14, 0.38),
)
SUPERSAMPLE = 4


class ThemeError(Exception):
    """A theme file that cannot be read or resolved."""


def builtin_ids():
    return sorted(p.name[: -len(SUFFIX)] for p in DATA.glob("*" + SUFFIX))


def _read(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ThemeError(f"cannot read theme {path}: {e}") from None
    if not isinstance(data, dict) or data.get("vc3dTheme") != 1:
        raise ThemeError(f"{path} is not a theme file (it needs \"vc3dTheme\": 1)")
    tokens = data.get("tokens", {})
    if not isinstance(tokens, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in tokens.items()):
        raise ThemeError(f"{path}: \"tokens\" must map names to strings")
    for key, value in tokens.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]*", key):
            raise ThemeError(f"{path}: token name {key!r} must be lower case letters, digits and _")
        if any(c in value for c in "{};") or "\n" in value:
            raise ThemeError(f"{path}: token {key} holds {{, }}, ; or a line break, which would break the sheet")
    if "qss" in data and not isinstance(data["qss"], str):
        raise ThemeError(f"{path}: \"qss\" must be a string")
    return data


def _theme_path(theme):
    """The file of a built-in id, or the path given."""
    if theme in builtin_ids():
        return DATA / (theme + SUFFIX)
    path = Path(theme).expanduser()
    if path.is_file():
        return path
    raise ThemeError(f"no theme {theme!r}: use one of {', '.join(builtin_ids())} or a .vc3dtheme file")


def resolve(theme):
    """The theme with its base chain merged: {id, name, description, colorScheme, tokens, qss}."""
    path = _theme_path(theme)
    chain = [_read(path)]
    seen = {str(path.resolve())}
    while chain[-1].get("base"):
        base = chain[-1]["base"]
        if base not in builtin_ids():
            raise ThemeError(f"base {base!r} is not a built-in theme ({', '.join(builtin_ids())})")
        bpath = DATA / (base + SUFFIX)
        if str(bpath.resolve()) in seen or len(chain) > MAX_BASE_DEPTH:
            raise ThemeError(f"the base chain of {theme} loops or is deeper than {MAX_BASE_DEPTH}")
        seen.add(str(bpath.resolve()))
        chain.append(_read(bpath))
    if not chain[-1].get("base") and Path(path).name != DEFAULT_BASE + SUFFIX:
        chain.append(_read(DATA / (DEFAULT_BASE + SUFFIX)))
    tokens = {"mono": DEFAULT_MONO}
    for part in reversed(chain):
        tokens.update({k: v.strip() for k, v in part.get("tokens", {}).items()})
    top = chain[0]
    return {
        "id": path.name[: -len(SUFFIX)] if path.name.endswith(SUFFIX) else path.stem,
        "name": top.get("name", path.stem),
        "description": top.get("description", ""),
        "colorScheme": top.get("colorScheme", ""),
        "tokens": tokens,
        "qss": "\n".join(p["qss"] for p in reversed(chain) if p.get("qss")),
    }


def render(theme, icon_dir):
    """(sheet text, unknown token names) for a resolved theme whose icons are in icon_dir."""
    url = Path(icon_dir).resolve().as_posix().rstrip("/") + "/"
    text = TEMPLATE.read_text(encoding="utf-8")
    if theme["qss"]:
        text += "\n/* ---------------------------------------------------- theme's own rules */\n" + theme["qss"] + "\n"
    text = text.replace(ICON_URL, url)
    values = dict(theme["tokens"], scheme=theme["colorScheme"])
    unknown = []

    def sub(m):
        if m.group(1) in values:
            return values[m.group(1)]
        if m.group(1) not in unknown:
            unknown.append(m.group(1))
        return m.group(0)

    return PLACEHOLDER.sub(sub, text), unknown


# ------------------------------------------------------------------ icons

def parse_color(value):
    """(r, g, b, a) from #rgb, #rrggbb or #aarrggbb (Qt's alpha-first order), or None."""
    v = value.strip()
    if not re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})", v):
        return None
    h = v[1:]
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) == 8:
        return int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16), int(h[0:2], 16)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255


def _segment_distance(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    t = min(1.0, max(0.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _icon_shape(shape, size, weight, span):
    """(segments, half width) in pixel units of a size x size canvas; a dash is one fat segment."""
    s = float(size)
    c, a = s / 2.0, s * span
    if shape == "dash":
        h = s * 0.075
        return [((s * 0.24 + h, s * 0.5), (s * 0.76 - h, s * 0.5))], h
    pts = {
        "check": [(s * 0.20, s * 0.52), (s * 0.42, s * 0.73), (s * 0.80, s * 0.30)],
        "down": [(c - a, c - a / 2), (c, c + a / 2), (c + a, c - a / 2)],
        "up": [(c - a, c + a / 2), (c, c - a / 2), (c + a, c + a / 2)],
        "right": [(c - a / 2, c - a), (c + a / 2, c), (c - a / 2, c + a)],
    }[shape]
    width = max(1.0, float(round(s * SUPERSAMPLE * weight))) / SUPERSAMPLE
    return list(zip(pts, pts[1:])), width / 2.0


def _draw_icon(shape, size, weight, span, rgba):
    """Rows of RGBA bytes: round-capped strokes, SUPERSAMPLE x SUPERSAMPLE samples per pixel."""
    segs, half = _icon_shape(shape, size, weight, span)
    n = SUPERSAMPLE
    r, g, b, a = rgba
    rows = []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            hits = 0
            for sy in range(n):
                for sx in range(n):
                    px, py = x + (sx + 0.5) / n, y + (sy + 0.5) / n
                    if min(_segment_distance(px, py, *p, *q) for p, q in segs) <= half:
                        hits += 1
            row += bytes((r, g, b, round(a * hits / (n * n))))
        rows.append(bytes(row))
    return rows


def _write_png(path, rows):
    height, width = len(rows), len(rows[0]) // 4
    raw = b"".join(b"\x00" + row for row in rows)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    Path(path).write_bytes(png)


def _read_png_size(path):
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def build(theme, out):
    """Write out/theme.qss and out/icons/; returns a record. Raises ThemeError."""
    resolved = resolve(theme)
    out = Path(out).expanduser()
    icons = out / "icons"
    icons.mkdir(parents=True, exist_ok=True)
    problems = []
    for name, size, shape, token, weight, span in ICONS:
        rgba = parse_color(resolved["tokens"].get(token, ""))
        if rgba is None:
            problems.append(f"icon {name}: token {token} is not a #rrggbb color")
            continue
        for scale, suffix in ((1, ""), (2, "@2x")):
            _write_png(icons / f"{name}{suffix}.png", _draw_icon(shape, size * scale, weight, span, rgba))
    text, unknown = render(resolved, icons)
    problems += [f"unknown token @{u}@" for u in unknown]
    tmp = out / "theme.qss.tmp"
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, out / "theme.qss")
    sheet = out / "theme.qss"
    return {"theme": resolved["id"], "name": resolved["name"], "sheet": str(sheet.resolve()),
            "icons": len(ICONS) * 2, "problems": problems, "launch": _launch_line(sheet)}


def _launch_line(sheet):
    return f'VC3D -style Fusion -stylesheet "{Path(sheet).resolve().as_posix()}"'


def _default_root():
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "vc3d-themes"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "vc3d-themes"


# ------------------------------------------------------------------ checks

def _strip_comments(text):
    """The sheet with comments blanked (strings kept), or raises ValueError on an open comment or string."""
    out, i, n = [], 0, len(text)
    while i < n:
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end < 0:
                raise ValueError(f"comment opened at offset {i} never closes")
            out.append(" " * (end + 2 - i))
            i = end + 2
        elif text[i] in "\"'":
            q, j = text[i], i + 1
            while j < n and text[j] != q:
                j += 2 if text[j] == "\\" else 1
            if j >= n:
                raise ValueError(f"string opened at offset {i} never closes")
            out.append(text[i:j + 1])
            i = j + 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def check_sheet(text, base_dir=None):
    """Problems in a rendered sheet: placeholders left, braces, empty selectors, colors, missing url() files."""
    problems = []
    left = sorted(set(PLACEHOLDER.findall(text)))
    if left:
        problems.append("placeholders left: " + ", ".join(f"@{x}@" for x in left))
    if re.search(r"url\(\s*[\"']?vc3dtheme:", text):
        problems.append("a vc3dtheme: icon URL was not pointed at the icon folder")
    try:
        body = _strip_comments(text)
    except ValueError as e:
        return problems + [str(e)]
    depth, start, rules = 0, 0, 0
    for i, ch in enumerate(body):
        if ch == "{":
            if depth == 0:
                selector = body[start:i].strip()
                if not selector or selector.endswith(","):
                    line = body.count("\n", 0, i) + 1
                    problems.append(f"line {line}: empty selector or selector list ending in a comma")
                rules += 1
            depth += 1
            if depth > 1:
                problems.append(f"line {body.count(chr(10), 0, i) + 1}: nested brace")
                depth = 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                problems.append(f"line {body.count(chr(10), 0, i) + 1}: closing brace with no rule open")
                depth = 0
            start = i + 1
    if depth:
        problems.append("a rule never closes")
    if not rules:
        problems.append("no rules")
    for m in re.finditer(r"#[0-9A-Za-z]+\b", body):
        word = m.group(0)
        prev = body[max(0, m.start() - 1)]
        if prev in " :," and re.fullmatch(r"#[0-9a-fA-F]+", word) and len(word) - 1 not in (3, 6, 8):
            problems.append(f"line {body.count(chr(10), 0, m.start()) + 1}: bad color {word}")
    for m in re.finditer(r"url\(\s*[\"']?([^\"')]+)[\"']?\s*\)", body):
        target = Path(m.group(1))
        if not target.is_absolute() and base_dir is not None:
            target = Path(base_dir) / target
        if not target.is_file():
            problems.append(f"url({m.group(1)}) names no file")
        elif target.suffix.lower() == ".png" and _read_png_size(target) is None:
            problems.append(f"url({m.group(1)}) is not a PNG")
    return problems


def qt_parse(text):
    """True if Qt accepts the sheet, False if it warns it cannot parse it, None without PySide6."""
    try:
        from PySide6 import QtCore, QtWidgets
    except ImportError:
        return None
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["vc3dtheme-check"])
    warnings = []

    def handler(mode, context, message):
        warnings.append(message)

    old = QtCore.qInstallMessageHandler(handler)
    try:
        app.setStyle("Fusion")
        app.setStyleSheet(text)
        probe = QtWidgets.QPushButton("probe")
        probe.ensurePolished()
        probe.deleteLater()
        app.processEvents()
    finally:
        QtCore.qInstallMessageHandler(old)
        app.setStyleSheet("")
    return not any("parse" in w.lower() and "style" in w.lower() for w in warnings)


# ------------------------------------------------------------------ command line

def add_arguments(p):
    sub = p.add_subparsers(dest="vc3dtheme_cmd", required=True)
    s = sub.add_parser("list", help="the built-in themes")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("build", help="write DIR/theme.qss and DIR/icons/ for a theme")
    s.add_argument("theme", help="built-in id or a .vc3dtheme file")
    s.add_argument("--out", required=True, help="folder to write")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("install", help="build a theme into the per-user theme folder and print the launch line")
    s.add_argument("theme", help="built-in id or a .vc3dtheme file")
    s.add_argument("--root", help=f"theme folder (default {_default_root()})")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("check", help="check a built folder, a .qss file or a theme (built to a temporary folder)")
    s.add_argument("target", help="built folder, .qss file, built-in id or .vc3dtheme file")
    s.add_argument("--qt", action="store_true", help="also have Qt parse it (needs PySide6)")
    s.add_argument("--json", action="store_true")


def _emit(args, record, lines):
    if args.json:
        print(json.dumps(record, indent=2))
    else:
        for line in lines:
            print(line)


def run(args):
    cmd = args.vc3dtheme_cmd
    try:
        if cmd == "list":
            themes = [resolve(t) for t in builtin_ids()]
            _emit(args, [{k: t[k] for k in ("id", "name", "colorScheme", "description")} for t in themes],
                  [f"{t['id']:<14} {t['colorScheme']:<6} {t['description']}" for t in themes])
            return 0
        if cmd in ("build", "install"):
            if cmd == "build":
                out = Path(args.out)
            else:
                out = (Path(args.root).expanduser() if args.root else _default_root()) / resolve(args.theme)["id"]
            rec = build(args.theme, out)
            rec["check"] = check_sheet(Path(rec["sheet"]).read_text(encoding="utf-8"))
            ok = not rec["problems"] and not rec["check"]
            _emit(args, rec, [f"kit vc3dtheme {cmd}: {rec['name']} -> {rec['sheet']} ({rec['icons']} icons)"]
                  + [f"problem: {x}" for x in rec["problems"] + rec["check"]]
                  + ["launch stock VC3D with:", "  " + rec["launch"]])
            return 0 if ok else 1
        if cmd == "check":
            target = Path(args.target).expanduser()
            if target.is_dir():
                sheet = target / "theme.qss"
            elif target.is_file() and target.suffix == ".qss":
                sheet = target
            else:
                import tempfile
                tmp = tempfile.mkdtemp(prefix="vc3dtheme-")
                rec = build(args.target, tmp)
                sheet = Path(rec["sheet"])
                if rec["problems"]:
                    _emit(args, {"sheet": str(sheet), "problems": rec["problems"], "qt": None},
                          [f"problem: {x}" for x in rec["problems"]])
                    return 1
            try:
                text = sheet.read_text(encoding="utf-8")
            except OSError as e:
                print(f"kit vc3dtheme check: cannot read {sheet}: {e}", file=sys.stderr)
                return 2
            problems = check_sheet(text, sheet.parent)
            qt = qt_parse(text) if args.qt else None
            if args.qt and qt is False:
                problems.append("Qt cannot parse the sheet and would drop it whole")
            lines = [f"kit vc3dtheme check: {sheet}: " + ("OK" if not problems else f"{len(problems)} problem(s)")]
            lines += [f"problem: {x}" for x in problems]
            if args.qt:
                lines.append("Qt parse: " + {True: "OK", False: "FAIL", None: "skipped (PySide6 not installed)"}[qt])
            _emit(args, {"sheet": str(sheet), "problems": problems, "qt": qt}, lines)
            return 1 if problems else 0
    except ThemeError as e:
        print(f"kit vc3dtheme: {e}", file=sys.stderr)
        return 2
    return 2


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m kit.vc3dtheme", description=__doc__.split("\n")[0])
    add_arguments(p)
    args = p.parse_args(argv)
    if sys.stdout.isatty():
        try:
            from . import termstyle
            termstyle.script()
        except Exception:
            pass
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
