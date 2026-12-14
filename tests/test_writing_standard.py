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

    def test_the_single_line_rule_is_stated_where_the_model_reads(self):
        """check_text rejects a line break in any field (#118), so every role
        must be told before it writes one."""
        sources = [STANDARD] + [f"plugin/agents/{r}.md" for r in ROLES]
        for path in sources:
            with self.subTest(path=path):
                text = " ".join((ROOT / path).read_text().split())
                self.assertIn("no line breaks", text)


class PostsComeFromScripts(unittest.TestCase):
    """A role workflow never writes post text itself (#118): every post has
    a render function, a snapshot and a row in docs/architecture/posts.md.
    A post marker in a workflow is the sign of an inline post."""

    def test_no_role_workflow_writes_a_post_marker(self):
        for role in ROLES:
            with self.subTest(role=role):
                text = (ROOT / f".github/workflows/{role}.yml").read_text()
                self.assertNotIn("<!-- hive:", text)

    def test_failure_posts_go_through_the_post_command(self):
        for role in ("builder", "inspector", "judge"):
            with self.subTest(role=role):
                text = (ROOT / f".github/workflows/{role}.yml").read_text()
                self.assertIn(f"hive_{role}.py post --kind failed", text)


if __name__ == "__main__":
    unittest.main()
