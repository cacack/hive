"""USAGE's license-exemption example lists every reusable workflow."""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class UsageLicenseExemption(unittest.TestCase):
    def test_example_lists_every_reusable_workflow(self):
        files = (ROOT / ".github/workflows").glob("*.y*ml")
        reusable = {p.name for p in files
                    if re.search(r"^\s*workflow_call\s*:|\bon\s*:\s*\[[^\]]*\bworkflow_call\b",
                                 p.read_text(), re.M)}
        self.assertTrue(reusable)
        usage = (ROOT / "USAGE.md").read_text()
        line = re.search(r"^allow-dependencies-licenses:.*$", usage, re.M)
        self.assertIsNotNone(line)
        listed = set(re.findall(r"/\.github/workflows/([\w.-]+\.ya?ml)", line.group(0)))
        self.assertEqual(reusable, listed)


if __name__ == "__main__":
    unittest.main()
