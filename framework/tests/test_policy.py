"""The policy file names jobs and steps of ci.yml. A name that no longer matches would silently change a verdict."""

import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


class PolicyMatchesCi(unittest.TestCase):
    def setUp(self):
        self.checks = tomllib.loads((ROOT / "policy/checks.toml").read_text())["checks"]
        jobs = (ROOT / ".github/workflows/ci.yml").read_text().split("\njobs:\n")[1]
        parts = re.split(r"^  ([\w-]+):\n", jobs, flags=re.MULTILINE)[1:]
        self.jobs = {name: re.findall(r"^      - name: (.+)$", text, re.MULTILINE) for name, text in zip(parts[::2], parts[1::2])}

    def test_every_job_is_in_the_policy(self):
        self.assertEqual(set(self.checks), set(self.jobs))

    def test_every_verdict_step_exists(self):
        for name, check in self.checks.items():
            for step in check["verdict_steps"]:
                self.assertIn(step, self.jobs[name], name)


if __name__ == "__main__":
    unittest.main()
