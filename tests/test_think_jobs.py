"""What every think job that runs claude-code-action must hold to."""

import pathlib
import unittest

WORKFLOWS = pathlib.Path(__file__).resolve().parent.parent / ".github" / "workflows"
ACTION = "uses: anthropics/claude-code-action@"
SCREEN = "run: python3 .hive/scripts/hive_secrets.py screen "
READ_BLOCK = """settings: '{"permissions": {"blockReadsOutsideWorkingDirectories": true}}'"""


class ReadBoundary(unittest.TestCase):
    def test_every_action_step_blocks_reads_outside_the_workspace(self):
        found = 0
        for path in sorted(WORKFLOWS.glob("*.yml")):
            text = path.read_text()
            steps = text.count(ACTION)
            found += steps
            with self.subTest(workflow=path.name):
                # The session reads the workspace, nothing else on the runner.
                self.assertEqual(text.count(READ_BLOCK), steps)
        self.assertGreater(found, 0, "no workflow uses the action; this test checks nothing")


class OutputScreen(unittest.TestCase):
    def test_model_output_leaves_the_job_only_through_the_screen(self):
        for path in sorted(WORKFLOWS.glob("*.yml")):
            text = path.read_text()
            steps = text.count(ACTION)
            if not steps:
                continue
            with self.subTest(workflow=path.name):
                self.assertEqual(text.count(SCREEN), steps)
                # Not as a job output, and not through a step's `env:`.
                self.assertNotIn("outputs.structured_output", text)


if __name__ == "__main__":
    unittest.main()
