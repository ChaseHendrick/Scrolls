"""The kit home (kit/kithome.py): KIT_HOME, else the source folder when kit runs from one, else the working
directory; files that ship with the source; and the environment for a child process."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from kit import kithome

ROOT = Path(__file__).resolve().parent.parent


class TestHome(unittest.TestCase):
    def test_kit_home_wins(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(kithome.home({"KIT_HOME": d}), Path(d))
            self.assertEqual(kithome.path("work", "x", env={"KIT_HOME": d}), Path(d) / "work" / "x")

    def test_a_source_checkout_keeps_its_own_folder(self):
        # this repository has scripts/ beside kit/, so with no KIT_HOME the home is the repository, as before
        self.assertTrue(kithome.source_checkout())
        self.assertEqual(kithome.SOURCE, ROOT)
        self.assertEqual(kithome.home({}), ROOT)
        self.assertEqual(kithome.home({"KIT_HOME": "  "}), ROOT)

    def test_an_installed_kit_writes_in_the_working_directory(self):
        with tempfile.TemporaryDirectory() as site, tempfile.TemporaryDirectory() as cwd:
            (Path(site) / "kit").mkdir()                  # site-packages: kit/ with no scripts/ beside it
            old = os.getcwd()
            os.chdir(cwd)
            try:
                self.assertFalse(kithome.source_checkout(site))
                self.assertEqual(kithome.home({}, source=site).resolve(), Path(cwd).resolve())
            finally:
                os.chdir(old)

    def test_relative_kit_home_is_made_absolute(self):
        with tempfile.TemporaryDirectory() as cwd:
            old = os.getcwd()
            os.chdir(cwd)
            try:
                got = kithome.home({"KIT_HOME": "runs"})
            finally:
                os.chdir(old)
            self.assertTrue(got.is_absolute())
            self.assertEqual(got.resolve(), (Path(cwd) / "runs").resolve())

    def test_source_files_and_a_clear_message_when_missing(self):
        self.assertEqual(kithome.source_file("scripts/v8in_run.py"), ROOT / "scripts" / "v8in_run.py")
        with tempfile.TemporaryDirectory() as site:
            with self.assertRaises(kithome.MissingSource) as err:
                kithome.source_file("scripts/v8in_run.py", "the ink tool", source=site)
        self.assertIn("the ink tool needs it", str(err.exception))
        self.assertIn("pip install -e .", str(err.exception))
        self.assertIsInstance(err.exception, FileNotFoundError)

    def test_python_env_puts_this_kit_first(self):
        env = kithome.python_env({"PYTHONPATH": os.pathsep.join(["/a", str(kithome.SOURCE)])})
        self.assertEqual(env["PYTHONPATH"].split(os.pathsep), [str(kithome.SOURCE), "/a"])
        self.assertEqual(kithome.python_env({})["PYTHONPATH"], str(kithome.SOURCE))

    def test_a_child_away_from_the_source_imports_this_kit(self):
        with tempfile.TemporaryDirectory() as d:
            out = subprocess.run([sys.executable, "-c", "from kit import kithome; print(kithome.SOURCE); print(kithome.home())"],
                                 capture_output=True, text=True, cwd=d, check=True,
                                 env=kithome.python_env({"PATH": os.environ.get("PATH", ""), "KIT_HOME": d})).stdout.split()
        self.assertEqual(out, [str(ROOT), d])


if __name__ == "__main__":
    unittest.main()
