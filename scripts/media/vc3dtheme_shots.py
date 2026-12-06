"""Screenshots of stock VC3D with each kit vc3dtheme sheet, for docs/assets/vc3dtheme/.

Runs villa's VC3D (an AppImage's extracted squashfs-root) under Xvfb with no volume loaded, so the pictures show only
the interface. Dark themes run with the system color scheme set to dark (a KDE color file in a scratch home, which Qt
reads on Linux), light ones with the default light scheme, because VC3D picks its palette from the system. It opens
the Viewer Controls panel from the status bar and grabs the screen, then writes a 2 x 2 crop of that panel.

  python3 scripts/media/vc3dtheme_shots.py --vc3d SQUASHFS_ROOT [--out docs/assets/vc3dtheme]

Needs Linux with Xvfb, xdotool and ImageMagick (import, convert, montage). Nothing is downloaded.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import common  # noqa: E402
from kit import vc3dtheme  # noqa: E402

KDE_DARK = """[General]
ColorScheme=BreezeDark

[Colors:Window]
BackgroundNormal=32,35,38
ForegroundNormal=252,252,252

[Colors:View]
BackgroundNormal=20,22,24
ForegroundNormal=252,252,252

[Colors:Button]
BackgroundNormal=41,44,48
ForegroundNormal=252,252,252

[Colors:Selection]
BackgroundNormal=61,174,233
ForegroundNormal=252,252,252
"""

SHOTS = (  # name, theme (None: stock), system scheme
    ("stock-dark", None, "dark"),
    ("modern-dark", "modern-dark", "dark"),
    ("modern-light", "modern-light", "light"),
    ("high-contrast", "high-contrast", "dark"),
)
SIZE = (1440, 900)
PANEL = "560x450+60+420"  # the Viewer Controls panel once opened
DOCK_BUTTON = (100, 884)  # Viewer Controls in the status bar at 1440 x 900


def shoot(vc3d, sheet, scheme, out_png, display=97):
    home = Path(tempfile.mkdtemp(prefix="vc3dshot-"))
    (home / ".VC3D").mkdir()
    (home / ".VC3D" / "VC3D.ini").write_text("[project]\nshow_open_data_catalog_on_startup=false\n")
    env = dict(os.environ, HOME=str(home), DISPLAY=f":{display}")
    env.pop("QT_QPA_PLATFORM", None)
    if scheme == "dark":
        (home / ".config").mkdir()
        (home / ".config" / "kdeglobals").write_text(KDE_DARK)
        env.update(XDG_CURRENT_DESKTOP="KDE", KDE_SESSION_VERSION="5", KDE_FULL_SESSION="true")
    xvfb = subprocess.Popen(["Xvfb", f":{display}", "-screen", "0", f"{SIZE[0]}x{SIZE[1]}x24"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1)
    args = [str(Path(vc3d) / "AppRun"), "VC3D"] + (["-style", "Fusion", "-stylesheet", str(sheet)] if sheet else [])
    app = subprocess.Popen(args, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(14)
        x = ["xdotool"]
        win = subprocess.run(x + ["search", "--onlyvisible", "--class", "VC3D"], env=env, capture_output=True,
                             text=True).stdout.split()[0]
        subprocess.run(x + ["windowsize", win, str(SIZE[0]), str(SIZE[1])], env=env, check=True)
        time.sleep(2)
        subprocess.run(x + ["mousemove", str(DOCK_BUTTON[0]), str(DOCK_BUTTON[1]), "click", "1"], env=env, check=True)
        time.sleep(2.5)
        subprocess.run(x + ["mousemove", "720", "300"], env=env, check=True)
        time.sleep(0.5)
        subprocess.run(["import", "-window", "root", str(out_png)], env=env, check=True)
    finally:
        app.terminate()
        try:
            app.wait(5)
        except subprocess.TimeoutExpired:
            app.kill()
        xvfb.terminate()
        shutil.rmtree(home, ignore_errors=True)


def _record(path):
    width, height = common.media_size(path)[:2]
    return common.output_record(path, width, height, kind="still", format="png")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--vc3d", required=True, help="extracted VC3D AppImage (squashfs-root)")
    p.add_argument("--build", default="villa VC3D AppImage", help="what VC3D build it is, for the sidecars")
    p.add_argument("--out", default=str(ROOT / "docs" / "assets" / "vc3dtheme"))
    args = p.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="vc3dtheme-"))
    full = {}
    for name, theme, scheme in SHOTS:
        sheet = None
        if theme:
            sheet = vc3dtheme.build(theme, scratch / theme)["sheet"]
        full[name] = scratch / f"{name}.png"
        shoot(args.vc3d, sheet, scheme, full[name])
    scripts = ["common.py", "vc3dtheme_shots.py"]
    command = (f"python3 scripts/media/vc3dtheme_shots.py --vc3d SQUASHFS_ROOT ({args.build}, under Xvfb, "
               "no volume loaded; dark themes with the system color scheme set to dark)")
    for name, theme, scheme in SHOTS[1:]:
        dest = out / f"vc3d-{name}.png"
        subprocess.run(["convert", str(full[name]), "-strip", str(dest)], check=True)
        common.size_guard(dest)
        title = vc3dtheme.resolve(theme)["name"]
        common.write_sidecar(dest.with_suffix(".json"), {
            "label": "Synthetic demo",
            "alt": f"Stock VC3D with the {title} theme pack loaded through -stylesheet, no volume open: the menu "
                   "bar, workspace tabs, empty viewers and the Viewer Controls panel.",
            "caption": f"Synthetic demo: stock VC3D with the {title} sheet from kit vc3dtheme, in the system's "
                       f"{scheme} color scheme, no volume loaded. Interface only, no scan data.",
            "license": "Apache-2.0"},
            [_record(dest)], command=command, scripts=scripts)
    tiles = []
    for name, _theme, _scheme in SHOTS:
        tile = scratch / f"tile-{name}.png"
        subprocess.run(["convert", str(full[name]), "-crop", PANEL, "+repage", str(tile)], check=True)
        tiles.append(str(tile))
    grid = out / "vc3d-themes-compare.png"
    subprocess.run(["montage", *tiles, "-tile", "2x2", "-geometry", "+8+8", "-background", "#888888", "-strip",
                    str(grid)], check=True)
    common.size_guard(grid)
    common.write_sidecar(grid.with_suffix(".json"), {
        "label": "Synthetic demo",
        "alt": "Four crops of VC3D's Viewer Controls panel: stock VC3D in dark mode, then the Modern Dark, Modern "
               "Light and High Contrast sheets from kit vc3dtheme.",
        "caption": "Synthetic demo: VC3D's Viewer Controls panel, stock (top left) and with the Modern Dark, Modern "
                   "Light and High Contrast sheets. Interface only, no scan data.",
        "license": "Apache-2.0"},
        [_record(grid)], command=command, scripts=scripts)
    shutil.rmtree(scratch, ignore_errors=True)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
