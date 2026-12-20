"""The beekeeper plugin ships apart from the role charters (decision 0024)."""

import ast
import inspect
import json
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/beekeeper"
SKILL = PLUGIN / "skills/beekeeper/SKILL.md"
BOARD = PLUGIN / "board"

sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(BOARD))

import hive_labels as hl  # noqa: E402
import hive_planner as hp  # noqa: E402


def load(path):
    return json.loads((ROOT / path).read_text())


class Marketplace(unittest.TestCase):
    def test_lists_beekeeper_and_not_the_role_charters(self):
        plugins = load(".claude-plugin/marketplace.json")["plugins"]
        self.assertEqual([p["name"] for p in plugins], ["beekeeper"])
        sources = {pathlib.PurePosixPath(p["source"]) for p in plugins}
        self.assertEqual(sources, {pathlib.PurePosixPath("plugins/beekeeper")})


class Versions(unittest.TestCase):
    def test_release_please_bumps_both_plugins(self):
        extra = load("release-please-config.json")["packages"]["."]["extra-files"]
        paths = {f["path"] for f in extra if isinstance(f, dict)}
        self.assertIn("plugin/.claude-plugin/plugin.json", paths)
        self.assertIn("plugins/beekeeper/.claude-plugin/plugin.json", paths)

    def test_plugin_versions_match_the_release(self):
        release = load(".release-please-manifest.json")["."]
        self.assertEqual(load("plugin/.claude-plugin/plugin.json")["version"], release)
        self.assertEqual(load("plugins/beekeeper/.claude-plugin/plugin.json")["version"], release)


class Skill(unittest.TestCase):
    def test_one_copy_linked_from_this_repository(self):
        link = ROOT / ".claude/skills/beekeeper"
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.resolve(), SKILL.parent.resolve())

    def test_links_are_absolute(self):
        targets = re.findall(r"\]\(([^)]+)\)", SKILL.read_text())
        self.assertTrue(targets)
        for target in targets:
            self.assertTrue(target.startswith("https://github.com/cacack/hive/"), target)

    def test_pin_check_reads_hive_releases(self):
        self.assertIn("gh release list -R cacack/hive", SKILL.read_text())


class Board(unittest.TestCase):
    """The board ships in the plugin and runs without a hive checkout (#187)."""

    def test_imports_nothing_outside_the_plugin(self):
        files = sorted(BOARD.glob("*.py"))
        self.assertEqual([f.name for f in files],
                         ["board.py", "board_model.py", "hive_labels.py"])
        allowed = (sys.stdlib_module_names | {f.stem for f in files}
                   | {"rich", "textual"})  # board.py's declared dependency
        for file in files:
            source = file.read_text()
            self.assertNotIn("sys.path", source, file.name)
            for node in ast.walk(ast.parse(source)):
                modules = ([a.name for a in node.names]
                           if isinstance(node, ast.Import)
                           else [node.module] if isinstance(node, ast.ImportFrom)
                           else [])
                for module in modules:
                    self.assertIn(module.split(".")[0], allowed, file.name)

    def test_labels_agree_with_the_planner(self):
        for name in ("STOP_LABEL", "HALT_LABEL", "ROLES", "DONE_LABEL",
                     "HUMAN_LABEL"):
            self.assertEqual(getattr(hl, name), getattr(hp, name), name)

    def test_stop_rules_agree_with_the_planner(self):
        for name in ("is_halt_label", "halt_reason", "gh_json"):
            self.assertEqual(inspect.getsource(getattr(hl, name)),
                             inspect.getsource(getattr(hp, name)), name)

    def test_skill_runs_the_installed_copy(self):
        skill = (PLUGIN / "skills/board/SKILL.md").read_text()
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/board/board.py", skill)
        self.assertTrue((BOARD / "board.py").is_file())

    def test_skill_asks_before_opening_a_pane(self):
        # A new tmux pane runs any program, so the skill never pre-approves it.
        skill = (PLUGIN / "skills/board/SKILL.md").read_text()
        allowed = re.search(r"^allowed-tools:(.*)$", skill, re.M).group(1)
        self.assertNotIn("tmux", allowed)
        self.assertNotIn("*", allowed)

    def test_mise_task_runs_the_plugin_copy(self):
        self.assertIn('run = "uv run plugins/beekeeper/board/board.py"',
                      (ROOT / "mise.toml").read_text())


if __name__ == "__main__":
    unittest.main()
