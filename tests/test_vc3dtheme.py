"""Tests for kit/vc3dtheme.py: every built-in theme builds to a sheet that parses, with every icon present; the checker
catches broken sheets; theme files are validated. The Qt parse test runs only where PySide6 imports."""

import contextlib
import io
import json
import os
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from kit import vc3dtheme as vt


def _qt_available():
    try:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets  # noqa: F401
        return True
    except Exception:
        return False


def _png_pixels(path):
    """(width, height, rgba bytes) of a PNG written by write_png (one IDAT, filter 0)."""
    data = Path(path).read_bytes()
    width, height = struct.unpack(">II", data[16:24])
    idat = data.index(b"IDAT")
    length = struct.unpack(">I", data[idat - 4:idat])[0]
    raw = zlib.decompress(data[idat + 4:idat + 4 + length])
    stride = width * 4 + 1
    rows = [raw[i * stride + 1:(i + 1) * stride] for i in range(height)]
    return width, height, b"".join(rows)


class BuiltinThemes(unittest.TestCase):
    def test_three_builtins(self):
        self.assertEqual(vt.builtin_ids(), ["high-contrast", "modern-dark", "modern-light"])

    def test_every_builtin_builds_clean(self):
        for theme in vt.builtin_ids():
            with self.subTest(theme=theme), tempfile.TemporaryDirectory() as tmp:
                rec = vt.build(theme, tmp)
                self.assertEqual(rec["problems"], [])
                text = Path(rec["sheet"]).read_text(encoding="utf-8")
                self.assertEqual(vt.check_sheet(text), [])
                self.assertNotIn("@", "".join(vt.PLACEHOLDER.findall(text)))
                self.assertNotIn("vc3dtheme:@", text)
                icons = sorted(p.name for p in (Path(tmp) / "icons").iterdir())
                self.assertEqual(len(icons), 2 * len(vt.ICONS))
                self.assertIn('-stylesheet "', rec["launch"])

    def test_template_tokens_all_defined_in_base(self):
        text = vt.TEMPLATE.read_text(encoding="utf-8")
        base = vt.resolve("modern-dark")["tokens"]
        missing = set(vt.PLACEHOLDER.findall(text.replace(vt.ICON_URL, ""))) - set(base) - {"scheme"}
        self.assertEqual(missing, set())

    def test_high_contrast_inherits_and_adds_rules(self):
        hc = vt.resolve("high-contrast")
        dark = vt.resolve("modern-dark")
        self.assertEqual(hc["tokens"]["window"], "#000000")
        self.assertEqual(set(dark["tokens"]) - set(hc["tokens"]), set())
        self.assertIn("2px solid", hc["qss"])

    def test_icon_pixels_take_the_token_color(self):
        with tempfile.TemporaryDirectory() as tmp:
            vt.build("modern-dark", tmp)
            accent = vt.parse_color(vt.resolve("modern-dark")["tokens"]["accent"])
            w, h, px = _png_pixels(Path(tmp) / "icons" / "menu-check.png")
            self.assertEqual((w, h), (14, 14))
            opaque = [px[i:i + 4] for i in range(0, len(px), 4) if px[i + 3] > 200]
            self.assertTrue(opaque, "the check mark draws something")
            self.assertTrue(all(tuple(p[:3]) == accent[:3] for p in opaque))
            corner = px[0:4]
            self.assertEqual(corner[3], 0, "corners stay transparent")
            w2, _, _ = _png_pixels(Path(tmp) / "icons" / "menu-check@2x.png")
            self.assertEqual(w2, 28)


class Checker(unittest.TestCase):
    def test_catches_broken_sheets(self):
        cases = {
            "QLabel, { color: red; }": "selector list ending in a comma",
            "QLabel { color: red; ": "never closes",
            "QLabel { color: #12; }": "bad color",
            "QLabel { color: @text@; }": "placeholders left",
            "QMenu::item { image: url(vc3dtheme:@name@/x.png); }": "not pointed",
            "/* open comment QLabel { }": "never closes",
            "QLabel { color: red; } }": "closing brace",
        }
        for sheet, expect in cases.items():
            with self.subTest(sheet=sheet):
                problems = vt.check_sheet(sheet)
                self.assertTrue(any(expect in p for p in problems), problems)

    def test_missing_icon_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            problems = vt.check_sheet(f'QMenu {{ image: url("{tmp}/nope.png"); }}')
            self.assertTrue(any("names no file" in p for p in problems))
            bad = Path(tmp) / "bad.png"
            bad.write_bytes(b"not a png")
            problems = vt.check_sheet(f'QMenu {{ image: url("{bad}"); }}')
            self.assertTrue(any("not a PNG" in p for p in problems))

    def test_good_sheet_passes(self):
        self.assertEqual(vt.check_sheet("/* c { */ QLabel#a, QPushButton:hover { color: #11aaff; }"), [])

    @unittest.skipUnless(_qt_available(), "PySide6 not installed")
    def test_qt_parses_builtins_and_refuses_broken(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = vt.build("modern-light", tmp)
            self.assertIs(vt.qt_parse(Path(rec["sheet"]).read_text(encoding="utf-8")), True)
        self.assertIs(vt.qt_parse("QLabel, { color: red; }"), False)


class ThemeFiles(unittest.TestCase):
    def _theme(self, tmp, **fields):
        data = {"vc3dTheme": 1, "name": "Mine", "tokens": {"accent": "#ff0000"}}
        data.update(fields)
        path = Path(tmp) / "mine.vc3dtheme"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_user_theme_falls_back_to_modern_dark(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._theme(tmp)
            res = vt.resolve(str(path))
            self.assertEqual(res["tokens"]["accent"], "#ff0000")
            self.assertEqual(res["tokens"]["window"], vt.resolve("modern-dark")["tokens"]["window"])
            rec = vt.build(str(path), Path(tmp) / "out")
            self.assertEqual(rec["problems"], [])

    def test_refuses_bad_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = [
                dict(vc3dTheme=2),
                dict(tokens={"Accent": "#fff"}),
                dict(tokens={"accent": "red; } QWidget { color: red"}),
                dict(tokens={"accent": 5}),
                dict(base="no-such-theme"),
                dict(qss=["x"]),
            ]
            for fields in bad:
                with self.subTest(fields=fields):
                    path = self._theme(tmp, **fields)
                    with self.assertRaises(vt.ThemeError):
                        vt.resolve(str(path))
            with self.assertRaises(vt.ThemeError):
                vt.resolve("no-such-theme")

    def test_bad_icon_color_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._theme(tmp, tokens={"accent": "red"})
            rec = vt.build(str(path), Path(tmp) / "out")
            self.assertTrue(any("menu-check" in p for p in rec["problems"]))

    def test_parse_color(self):
        self.assertEqual(vt.parse_color("#abc"), (0xAA, 0xBB, 0xCC, 255))
        self.assertEqual(vt.parse_color("#80112233"), (0x11, 0x22, 0x33, 0x80))
        self.assertIsNone(vt.parse_color("red"))


class CommandLine(unittest.TestCase):
    def _run(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = vt.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_install_check_and_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = self._run("install", "modern-light", "--root", tmp, "--json")
            self.assertEqual(code, 0)
            rec = json.loads(out)
            self.assertTrue(rec["sheet"].endswith("modern-light/theme.qss"))
            self.assertEqual(rec["check"], [])
            code, out, _ = self._run("check", str(Path(tmp) / "modern-light"))
            self.assertEqual(code, 0)
            self.assertIn("OK", out)
            broken = Path(tmp) / "broken.qss"
            broken.write_text("QLabel, { color: red; }")
            code, out, _ = self._run("check", str(broken))
            self.assertEqual(code, 1)
        code, out, _ = self._run("list", "--json")
        self.assertEqual([t["id"] for t in json.loads(out)], vt.builtin_ids())
        code, _, err = self._run("build", "nope", "--out", "/tmp/x")
        self.assertEqual(code, 2)
        self.assertIn("no theme", err)

    def test_check_a_theme_by_id(self):
        code, out, _ = self._run("check", "high-contrast")
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
