"""What every think job that runs claude-code-action must hold to."""

import pathlib
import re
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


class BuilderBoundary(unittest.TestCase):
    """The Builder's containers write build/, and the runner runs no git
    there: git runs the programs a repository's config names."""

    def setUp(self):
        text = (WORKFLOWS / "builder.yml").read_text()
        self.think = text.split("\n  think:\n", 1)[1].split("\n  act:\n", 1)[0]
        self.assertIn("docker run", self.think)

    def test_no_container_mounts_the_checkout(self):
        mounts = re.findall(r'-v "\$PWD/([\w.-]+)[:/]', self.think)
        self.assertIn("build", mounts)
        self.assertNotIn("work", mounts)
        self.assertNotIn("out", mounts)

    def test_the_runner_runs_no_git_in_what_containers_wrote(self):
        for line in self.think.splitlines():
            if line.strip().startswith("#"):
                continue
            if re.search(r"\bgit\b.*\bbuild\b|--workdir build", line):
                self.fail(f"the runner runs git in build/: {line.strip()}")

    def test_the_patch_comes_from_a_container_with_no_network(self):
        step = self.think.split("- name: Collect the result", 1)[1]
        step = step.split("\n      - name:", 1)[0]
        self.assertIn('docker run --rm --network none -v "$PWD/build:/work"', step)
        self.assertIn("> out/builder.patch 2> /dev/null", step)


if __name__ == "__main__":
    unittest.main()
