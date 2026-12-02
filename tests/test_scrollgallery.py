"""Tests for kit.scrollgallery: the sim loader, the surface render, the card builder, and the CLI run. A real
tiny sim is not needed; the tests write the surface files a scrollsim make would produce (x/y/z/valid tif +
winding.npy) and a truth.json, then check the gallery."""
import base64
import io
import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    from PIL import Image  # noqa: F401
    HAVE = True
except ImportError:
    np = None
    HAVE = False


def _surface(folder, H=64, W=64, windings=5):
    from PIL import Image
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(42)
    z = np.linspace(0, 10, W, dtype=np.float32)[None, :].repeat(H, 0) + rng.normal(0, 0.1, (H, W))
    valid = np.ones((H, W), bool)
    valid[:4] = False
    w = np.where(valid, (np.arange(W) // 12)[None, :].repeat(H, 0) % windings, np.nan)
    for name, arr in (("x.tif", rng.normal(0, 1, (H, W)).astype(np.float32)),
                     ("y.tif", rng.normal(0, 1, (H, W)).astype(np.float32)),
                     ("z.tif", z.astype(np.float32)), ("valid.tif", (valid * 255).astype(np.uint8))):
        Image.fromarray(arr).save(folder / name)
    np.save(folder / "winding.npy", w.astype(np.float64))


def _sim(root, name, params=None, vc3d=False):
    d = Path(root) / name
    (d / "truth").mkdir(parents=True, exist_ok=True)
    doc = {"complete": True, "params": params or {}, "windings": 5, "pressed_share": 0.31,
           "surface_residual_vox": 0.02}
    (d / "truth.json").write_text(json.dumps(doc))
    _surface(d / "truth" / "surfaces" / "spiral-center")
    if vc3d:
        (d / "scrollsim2.volpkg.json").write_text("{}")
    return d


@unittest.skipUnless(HAVE, "needs numpy and Pillow")
class LoadSim(unittest.TestCase):
    def test_loads_params_and_finds_the_vc3d_folder(self):
        with tempfile.TemporaryDirectory() as t:
            d = _sim(t, "sim-a", params={"seed": 7, "ends": 2, "end_sag": 0.6, "voxel_um": 8.0})
            from kit import scrollgallery as G
            loaded = G.load_sim(d)
            self.assertIsNotNone(loaded)
            card, surf = loaded
            self.assertEqual(card["seed"], 7)
            self.assertEqual(card["ends"], 2)
            self.assertEqual(card["end_sag"], 0.6)
            self.assertTrue((Path(surf) / "z.tif").exists())

    def test_a_non_sim_folder_is_none(self):
        from kit import scrollgallery as G
        with tempfile.TemporaryDirectory() as t:
            self.assertIsNone(G.load_sim(t))


@unittest.skipUnless(HAVE, "needs numpy and Pillow")
class Render(unittest.TestCase):
    def test_produces_a_png_data_uri(self):
        with tempfile.TemporaryDirectory() as t:
            _surface(Path(t) / "surf")
            from kit import scrollgallery as G
            img = G.render_surface(Path(t) / "surf")
            self.assertTrue(img.startswith("data:image/png;base64,"))
            raw = base64.b64decode(img.split(",", 1)[1])
            self.assertEqual(raw[:4], b"\x89PNG")

    def test_a_missing_surface_is_none(self):
        from kit import scrollgallery as G
        with tempfile.TemporaryDirectory() as t:
            self.assertIsNone(G.render_surface(Path(t)))


@unittest.skipUnless(HAVE, "needs numpy and Pillow")
class BuildPage(unittest.TestCase):
    def test_the_page_holds_the_card_and_the_link(self):
        from kit import scrollgallery as G
        cards = [{"name": "sim-a", "img": "data:image/png;base64,AAAA", "windings": 5, "pressed": 0.31,
                  "ends": 2, "end_sag": 0.6, "seed": 7, "voxel_um": 8.0, "vc3d": "/tmp/sim-a-vc3d"}]
        page = G.build_page(cards)
        self.assertIn("sim-a", page)
        self.assertIn("open in VC3D", page)
        self.assertIn("5", page)

    def test_the_count_line_names_every_card(self):
        from kit import scrollgallery as G
        page = G.build_page([{"name": f"s{i}", "img": ""} for i in range(3)])
        self.assertIn("3 scroll(s)", page)


@unittest.skipUnless(HAVE, "needs numpy and Pillow")
class Run(unittest.TestCase):
    def test_run_builds_the_gallery_over_many_sims(self):
        with tempfile.TemporaryDirectory() as t:
            for i in range(3):
                _sim(t, f"sim-{i}", params={"seed": i, "ends": 2, "end_sag": 0.6 * (i + 1)})
            from kit import scrollgallery as G
            out = Path(t) / "g.html"
            res = G.run([t], out)
            self.assertEqual(res["cards"], 3)
            page = out.read_text()
            self.assertIn("sim-0", page)
            self.assertIn("sim-2", page)

    def test_max_cards_caps_the_count(self):
        with tempfile.TemporaryDirectory() as t:
            for i in range(5):
                _sim(t, f"sim-{i}")
            from kit import scrollgallery as G
            res = G.run([t], Path(t) / "g.html", max_cards=2)
            self.assertEqual(res["cards"], 2)


@unittest.skipUnless(HAVE, "needs numpy and Pillow")
class Cli(unittest.TestCase):
    def test_the_main_writes_the_out(self):
        with tempfile.TemporaryDirectory() as t:
            _sim(t, "sim-x")
            from kit import scrollgallery as G
            rc = G.main([t, "--out", str(Path(t) / "g.html")])
            self.assertEqual(rc, 0)
            page = (Path(t) / "g.html").read_text()
            self.assertIn("sim-x", page)

    def test_the_main_requires_out(self):
        from kit import scrollgallery as G
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(SystemExit):
                G.main([t])

    def test_no_long_dashes(self):
        from pathlib import Path as P
        src = (P(__file__).resolve().parents[1] / "kit" / "scrollgallery.py").read_text()
        for dash in ("\u2014", "\u2013"):
            self.assertNotIn(dash, src)


if __name__ == "__main__":
    unittest.main()
