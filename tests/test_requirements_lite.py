"""requirements-lite.txt and the pages that tell people to install it name the same oldest Python, and it is one that the
pinned versions accept."""
import re
import unittest
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLDEST = {"torch==2.15.0": (3, 11), "numpy==2.5.5": (3, 12), "numcodecs==0.17.1": (3, 12), "zarr==3.4.2": (3, 12),
          "huggingface_hub==2.8.0": (3, 10), "scipy==1.18.1": (3, 12)}       # requires_python on PyPI, 26 December 2026
SAYS = re.compile(r"Python (3)\.(\d+) or newer")


def said(text):
    m = SAYS.search(text)
    return m and (int(m[1]), int(m[2]))


class RequirementsLite(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "requirements-lite.txt").read_text(encoding="utf-8")
        self.pins = [line.strip() for line in self.text.splitlines() if line.strip() and not line.startswith("#")]

    def test_the_file_names_a_python_its_pins_accept(self):
        self.assertEqual(sorted(self.pins), sorted(OLDEST), "a pin changed: look up its requires_python for OLDEST")
        self.assertEqual(said(self.text), max(OLDEST.values()))

    def test_pages_name_the_same_python(self):
        pages = [p for p in sorted((ROOT / "docs" / "tools").glob("*.md"))
                 if "install -r requirements-lite.txt" in p.read_text(encoding="utf-8")]
        self.assertGreaterEqual(len(pages), 2)
        for p in pages:
            needs = next(x for x in p.read_text(encoding="utf-8").splitlines() if x.startswith("| Needs |"))
            self.assertEqual(said(needs), max(OLDEST.values()), p.name)

    def test_installed_pins_agree_with_the_table(self):
        for pin, oldest in OLDEST.items():
            name, version = pin.split("==")
            try:
                meta = metadata.metadata(name)
            except metadata.PackageNotFoundError:
                continue
            if meta["Version"] == version and meta["Requires-Python"]:
                m = re.search(r">=\s*3\.(\d+)", meta["Requires-Python"])
                self.assertEqual((3, int(m[1])), oldest, pin)


if __name__ == "__main__":
    unittest.main()
