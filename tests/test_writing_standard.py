"""Every role writes to one standard (decision 0021): one file, passed to
every role's session by its workflow, and named by every charter."""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
STANDARD = "plugin/standards/writing.md"
ROLES = ("planner", "builder", "inspector", "judge")
# Where each workflow finds the hive checkout: the Builder's session runs in
# a container with .hive/plugin mounted at /hive/plugin.
PATHS = {"planner": ".hive/" + STANDARD, "inspector": ".hive/" + STANDARD,
         "judge": ".hive/" + STANDARD, "builder": "/hive/plugin/standards/writing.md"}


class WritingStandard(unittest.TestCase):
    def test_the_standard_exists(self):
        self.assertTrue((ROOT / STANDARD).is_file())

    def test_every_role_session_receives_it(self):
        for role in ROLES:
            with self.subTest(role=role):
                text = (ROOT / f".github/workflows/{role}.yml").read_text()
                passed = re.findall(r"--append-system-prompt-file\s+(\S+)", text)
                self.assertEqual(passed, [PATHS[role]])

    def test_every_charter_names_it(self):
        for role in ROLES:
            with self.subTest(role=role):
                text = (ROOT / f"plugin/agents/{role}.md").read_text()
                self.assertIn("writing standard", text)


if __name__ == "__main__":
    unittest.main()
