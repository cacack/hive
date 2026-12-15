"""USAGE's license-exemption example lists every reusable workflow."""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class UsageLicenseExemption(unittest.TestCase):
    def test_example_lists_every_reusable_workflow(self):
        reusable = {p.name for p in (ROOT / ".github/workflows").glob("*.yml")
                    if re.search(r"^\s*workflow_call:", p.read_text(), re.M)}
        self.assertTrue(reusable)
        usage = (ROOT / "USAGE.md").read_text()
        line = re.search(r"^allow-dependencies-licenses:.*$", usage, re.M)
        self.assertIsNotNone(line)
        listed = set(re.findall(r"/\.github/workflows/([\w.-]+\.yml)", line.group(0)))
        self.assertEqual(reusable, listed)


if __name__ == "__main__":
    unittest.main()
