"""The beekeeper plugin ships apart from the role charters (decision 0024)."""

import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/beekeeper"
SKILL = PLUGIN / "skills/beekeeper/SKILL.md"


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


if __name__ == "__main__":
    unittest.main()
