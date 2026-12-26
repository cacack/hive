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

    MOUNTS = {"$PWD/build", "mise-data", "uv-cache", "$PWD/.hive/plugin",
              "$PWD/.plugins", "$PWD/.hive/builder/proxy.py",
              "$PWD/.hive/builder/credential_proxy.py",
              "$RUNNER_TEMP/hive-run"}

    def code(self):
        return [line for line in self.think.splitlines()
                if not line.strip().startswith("#")]

    def test_containers_mount_only_what_is_listed(self):
        text = "\n".join(self.code())
        self.assertNotRegex(text, r"--mount|--volume|--volumes-from|docker\.sock")
        mounts = set(re.findall(r"""(?<![\w-])(?<!command )-v\s*["']?([^\s"':]+)""", text))
        self.assertEqual(mounts, self.MOUNTS)
        # The workspace itself, or the checkout, under any spelling.
        for source in mounts:
            self.assertNotRegex(source, r"^\$(PWD|GITHUB_WORKSPACE)/?(work|out)?$")

    def test_the_runner_touches_build_only_to_copy_and_mount_it(self):
        allowed = ('-v "$PWD/build:/work"', "run: cp -a work build")
        for line in self.code():
            if re.search(r"docker build\b|^\s*- name: ", line):
                continue
            if re.search(r"(?<![\w.-])build(?![\w.-])", line) \
                    and not any(a in line for a in allowed):
                self.fail(f"the runner uses build/: {line.strip()}")

    def test_the_patch_comes_from_a_container_with_no_network(self):
        step = self.think.split("- name: Collect the result", 1)[1]
        step = step.split("\n      - name:", 1)[0]
        self.assertIn('docker run --rm --init --network none -v "$PWD/build:/work"', step)
        self.assertIn('> out/builder.patch 2> "$RUNNER_TEMP/patch.err"', step)
        # The container's error output is counted and matched, never shown.
        for line in step.splitlines():
            if "patch.err" in line:
                self.assertRegex(line, r'2> "\$RUNNER_TEMP/patch\.err"|grep -qF "\$cause" '
                                       r'|wc -c < "\$RUNNER_TEMP/patch\.err"', line)
        # Names unquoted, so the checks read each as git will.
        self.assertIn("git -c core.quotePath=false diff --cached --binary", step)

    def test_the_runner_applies_the_patch_to_no_checkout(self):
        # The conflict check reads the patch through an index of its own.
        text = "\n".join(self.code())
        self.assertNotRegex(text, r"git[^\n]* apply|\bpatch -p")
        self.assertIn("hive_builder.py unresolved --workdir work --out out \\\n"
                      "              --patch out/builder.patch", text)

if __name__ == "__main__":
    unittest.main()
