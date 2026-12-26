"""The routines workflow (.github/workflows/routines.yml): after every merge and by hand, read-only, no
secrets, and it runs the routines marked ci. No workflow runs on a clock."""

import re
import unittest
from pathlib import Path

from kit import routines

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "routines.yml"


class RoutinesWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")

    def test_runs_after_every_merge_and_by_hand(self):
        self.assertRegex(self.text, r"(?m)^  push:\n    branches: \[main\]$")
        self.assertIn("workflow_dispatch:", self.text)

    def test_no_workflow_runs_on_a_clock(self):
        for path in sorted(WORKFLOW.parent.glob("*.y*ml")):
            with self.subTest(path.name):
                self.assertNotRegex(path.read_text(encoding="utf-8"), r"(?m)^\s*-?\s*(schedule|cron)\s*:")

    def test_read_only_and_no_secrets(self):
        self.assertRegex(self.text, r"(?m)^permissions:\n  contents: read\n\n")
        self.assertEqual(re.findall(r"(?m)^\s+[a-z-]+: write\b", self.text), [])
        self.assertNotIn("secrets.", self.text)
        self.assertNotIn("pull_request_target", self.text)
        self.assertIn("persist-credentials: false", self.text)

    def test_runs_the_ci_routines_strictly_and_the_tests_run_beside_it(self):
        self.assertIn("python -m kit routines run --ci --strict", self.text)
        check = (WORKFLOW.parent / "check.yml").read_text(encoding="utf-8")
        self.assertRegex(check, r"(?m)^  push:\n    branches: \[main\]$")
        self.assertIn("python -m unittest discover -s tests", check)

    def test_some_routines_are_marked_ci_and_none_needs_state(self):
        ci = [r["name"] for r in routines.load(routines.REGISTRY) if r["ci"]]
        self.assertIn("prize-page", ci)
        # A runner keeps no state, so the watcher would report every volume as new each time.
        self.assertNotIn("autopipeline-watch", ci)


if __name__ == "__main__":
    unittest.main()
