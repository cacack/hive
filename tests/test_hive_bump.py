# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_bump as hbump  # noqa: E402

OLD, NEW = "a" * 40, "b" * 40
OTHER_OLD, OTHER_NEW = "c" * 40, "d" * 40


def diff(*hunks, path=".github/workflows/ci.yml"):
    head = [f"diff --git a/{path} b/{path}", "index 1..2 100644",
            f"--- a/{path}", f"+++ b/{path}"]
    lines = []
    for hunk in hunks:
        lines += ["@@ -1,3 +1,3 @@", "       - name: step"] + list(hunk)
    return "\n".join(head + lines) + "\n"


def pin(sign, ref, tag, action="step-security/harden-runner"):
    return f"{sign}        uses: {action}@{ref} # {tag}"


MOVE = (pin("-", OLD, "v2.23.0"), pin("+", NEW, "v2.24.0"))


class ParsePins(unittest.TestCase):
    def test_a_moved_pin(self):
        pins, other = hbump.parse_pins(diff(MOVE))
        self.assertEqual(pins, [{"action": "step-security/harden-runner",
                                 "from": OLD, "to": NEW,
                                 "from_tag": "v2.23.0", "to_tag": "v2.24.0"}])
        self.assertEqual(other, 0)

    def test_the_same_move_in_several_places_is_listed_once(self):
        pins, other = hbump.parse_pins(diff(MOVE, MOVE, MOVE))
        self.assertEqual((len(pins), other), (1, 0))

    def test_a_sub_path_action_and_a_list_item(self):
        text = diff(("-      - uses: github/codeql-action/init@" + OLD + " # v3",
                     "+      - uses: github/codeql-action/init@" + NEW + " # v4"))
        pins, other = hbump.parse_pins(text)
        self.assertEqual(pins[0]["action"], "github/codeql-action")
        self.assertEqual(other, 0)

    def test_changed_lines_that_are_not_pins_are_counted(self):
        text = diff(MOVE + ("+        egress-policy: audit",
                            "-FROM ubuntu:24.04@sha256:" + "e" * 64))
        pins, other = hbump.parse_pins(text)
        self.assertEqual((len(pins), other), (1, 2))

    def test_a_pin_without_a_partner_is_an_other_line(self):
        pins, other = hbump.parse_pins(diff((pin("+", NEW, "v2.24.0"),)))
        self.assertEqual((pins, other), ([], 1))

    def test_file_headers_and_context_are_not_changes(self):
        pins, other = hbump.parse_pins(diff(MOVE, path="--- odd.yml"))
        self.assertEqual(other, 0)

    def test_a_tag_that_is_not_a_plain_tag_is_dropped(self):
        pins, _ = hbump.parse_pins(diff((pin("-", OLD, "v1"),
                                         pin("+", NEW, "`<b>`"))))
        self.assertEqual(pins[0]["to_tag"], "")

    def test_a_short_ref_or_dotted_owner_is_not_a_pin(self):
        for line in ("+        uses: actions/checkout@v4",
                     f"+        uses: ../evil@{NEW}",
                     f"+        uses: ../../x@{NEW}"):
            with self.subTest(line=line):
                pins, other = hbump.parse_pins(diff((line,)))
                self.assertEqual((pins, other), ([], 1))


RELEASES = [{"tag_name": "v2.24.0", "published_at": "2026-12-02",
             "body": "Adds a default."},
            {"tag_name": "v2.23.1", "published_at": "2026-11-20", "body": ""},
            {"tag_name": "v2.23.0", "published_at": "2026-11-18",
             "body": "Older."}]
COMPARE = {"status": "ahead", "total_commits": 2,
           "commits": [{"sha": "1234567890", "commit": {"message": "Change default\n\nbody"}}],
           "files": [{"filename": "dist/index.js", "status": "modified",
                      "additions": 1, "deletions": 1, "patch": "@@ bundle"},
                     {"filename": "action.yml", "status": "modified",
                      "additions": 2, "deletions": 0,
                      "patch": "+  new-input:\n+    default: true"},
                     {"filename": "logo.png", "status": "added",
                      "additions": 0, "deletions": 0}]}


class Render(unittest.TestCase):
    def test_notes_cover_the_releases_after_the_old_pin(self):
        notes = hbump.render_notes(RELEASES, "v2.23.0", "v2.24.0")
        self.assertIn("## v2.24.0", notes)
        self.assertIn("## v2.23.1", notes)
        self.assertNotIn("## v2.23.0", notes)

    def test_notes_without_the_old_tag_cover_only_the_new_one(self):
        notes = hbump.render_notes(RELEASES, "v9", "v2.24.0")
        self.assertIn("## v2.24.0", notes)
        self.assertNotIn("## v2.23.1", notes)

    def test_no_release_for_the_new_tag_is_none(self):
        self.assertIsNone(hbump.render_notes(RELEASES, "v2.23.0", "v3"))
        self.assertIsNone(hbump.render_notes(RELEASES, "v2.23.0", ""))

    def test_compare_puts_the_action_manifest_first(self):
        text = hbump.render_compare(COMPARE, {"action": "o/r", "from": OLD,
                                              "to": NEW})
        self.assertLess(text.index("### action.yml"),
                        text.index("### dist/index.js"))
        self.assertIn("- 1234567 Change default", text)
        self.assertIn("(no patch: binary or too large)", text)

    def test_long_text_is_capped(self):
        text = hbump.cap("x" * 50, 10)
        self.assertTrue(text.startswith("x" * 10))
        self.assertIn("[truncated by hive at 10 bytes]", text)


class Fetch(unittest.TestCase):
    def fake(self, fail=()):
        calls = []

        def gh_json(*args):
            calls.append(args)
            if any(word in args[1] for word in fail):
                raise subprocess.CalledProcessError(1, "gh")
            return RELEASES if "releases" in args[1] else COMPARE
        return gh_json, calls

    def pins(self, *extra):
        return [{"action": "step-security/harden-runner", "from": OLD,
                 "to": NEW, "from_tag": "v2.23.0", "to_tag": "v2.24.0"},
                *extra]

    def test_writes_notes_and_compare_for_each_pin(self):
        gh_json, calls = self.fake()
        with tempfile.TemporaryDirectory() as out:
            [entry] = hbump.fetch_upstream(self.pins(), out, "cacack/hive",
                                           gh_json)
            folder = pathlib.Path(out, "step-security", "harden-runner")
            self.assertEqual(entry["files"], [str(folder / "release-notes.md"),
                                              str(folder / "compare.diff")])
            self.assertIn("Adds a default.",
                          (folder / "release-notes.md").read_text())
        self.assertEqual(entry["failed"], [])
        self.assertEqual(calls[1], ("api", "repos/step-security/harden-runner/"
                                           f"compare/{OLD}...{NEW}"))

    def test_the_hive_itself_is_listed_and_not_fetched(self):
        gh_json, calls = self.fake()
        hive = {"action": "Cacack/Hive", "from": OTHER_OLD, "to": OTHER_NEW,
                "from_tag": "v0.5.13", "to_tag": "v0.5.14"}
        with tempfile.TemporaryDirectory() as out:
            result = hbump.fetch_upstream([hive], out, "cacack/hive", gh_json)
        self.assertEqual((result[0]["self"], result[0]["files"], calls),
                         (True, [], []))

    def test_a_failed_fetch_is_recorded_not_raised(self):
        gh_json, _ = self.fake(fail=("compare",))
        with tempfile.TemporaryDirectory() as out:
            [entry] = hbump.fetch_upstream(self.pins(), out, "cacack/hive",
                                           gh_json)
        self.assertEqual(entry["failed"], ["compare: CalledProcessError"])
        self.assertEqual(len(entry["files"]), 1)

    def test_main_writes_the_manifest_and_the_output(self):
        gh_json, _ = self.fake()
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp, "pr.diff")
            path.write_text(diff(MOVE + ("+  other: line",)))
            output = pathlib.Path(tmp, "out")
            hbump.main(["fetch", "--diff", str(path), "--hive-repo",
                        "cacack/hive", "--out", str(pathlib.Path(tmp, "up")),
                        "--output", str(output)], gh_json=gh_json)
            line = output.read_text()
            manifest = json.loads(pathlib.Path(tmp, "up", "MANIFEST.json")
                                  .read_text())
        self.assertTrue(line.startswith("manifest={") and line.endswith("}\n"))
        self.assertEqual(json.loads(line[len("manifest="):]), manifest)
        self.assertEqual(manifest["other_lines"], 1)
        self.assertFalse(manifest["pins"][0]["self"])


if __name__ == "__main__":
    unittest.main()
