# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import contextlib
import io
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_memory as hm  # noqa: E402

WORKFLOWS = pathlib.Path(__file__).resolve().parents[1] / ".github" / "workflows"
STEP = "      - name: Take the memory files from the default branch"


def plant(root, paths, text="head"):
    for rel in paths:
        path = pathlib.Path(root, rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def files(root):
    return sorted(p.relative_to(root).as_posix()
                  for p in pathlib.Path(root).rglob("*") if p.is_file())


def blob(path):
    return {"path": path, "type": "blob", "mode": "100644", "sha": path}


class Strip(unittest.TestCase):
    def test_removes_every_memory_file_outside_hive(self):
        planted = ["CLAUDE.md", "AGENTS.md", "claude.local.md", "src/Agents.md",
                   "src/deep/CLAUDE.md", "docs/agents.MD", "AGENTS.md.d/AGENTS.md",
                   "x\n::error::y/AGENTS.md"]
        kept = ["README.md", "src/mod.py", "docs/agents-guide.md",
                ".hive/CLAUDE.md", ".hive/AGENTS.md", ".hive/scripts/x.py"]
        with tempfile.TemporaryDirectory() as tmp:
            plant(tmp, planted + kept)
            self.assertEqual(hm.strip(tmp), sorted(planted))
            self.assertEqual(files(tmp), sorted(kept))

    def test_removes_a_directory_or_link_by_that_name_without_following_it(self):
        with tempfile.TemporaryDirectory() as tmp, \
                tempfile.TemporaryDirectory() as outside:
            plant(tmp, ["CLAUDE.md/inner.txt"])
            plant(outside, ["keep.md"])
            os.symlink(pathlib.Path(outside, "keep.md"), pathlib.Path(tmp, "AGENTS.md"))
            self.assertEqual(hm.strip(tmp), ["AGENTS.md", "CLAUDE.md"])
            self.assertEqual(os.listdir(tmp), [])
            self.assertEqual(files(outside), ["keep.md"])

    def test_a_line_break_in_a_path_cannot_write_a_workflow_command(self):
        self.assertEqual(hm.shown("x\n::error::y\r/AGENTS.md"),
                         "x?::error::y?/AGENTS.md")


class Restore(unittest.TestCase):
    def test_writes_the_default_branchs_copies(self):
        entries = [blob("CLAUDE.md"), blob("src/Agents.md"), blob("new/dir/AGENTS.md"),
                   blob("README.md"),
                   {"path": "lib", "type": "tree", "mode": "040000", "sha": "t"}]
        with tempfile.TemporaryDirectory() as tmp:
            plant(tmp, ["CLAUDE.md", "src/Agents.md", "src/mod.py"])
            hm.strip(tmp)
            restored, refused = hm.restore(tmp, entries, lambda sha: f"main:{sha}".encode())
            self.assertEqual(restored, ["CLAUDE.md", "new/dir/AGENTS.md", "src/Agents.md"])
            self.assertEqual(refused, [])
            self.assertEqual(pathlib.Path(tmp, "src/Agents.md").read_text(),
                             "main:src/Agents.md")
            self.assertFalse(pathlib.Path(tmp, "README.md").exists())

    def test_skips_links_hive_paths_and_odd_paths(self):
        entries = [{"path": "AGENTS.md", "type": "blob", "mode": "120000", "sha": "l"},
                   blob(".hive/CLAUDE.md"), blob(".hive-context/CLAUDE.md"),
                   blob("../CLAUDE.md"), blob("a/./CLAUDE.md"), blob("a//CLAUDE.md")]
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(hm.restore(tmp, entries, lambda sha: b"x"), ([], []))
            self.assertEqual(files(tmp), [])

    def test_never_writes_through_a_link_the_head_planted(self):
        with tempfile.TemporaryDirectory() as tmp, \
                tempfile.TemporaryDirectory() as outside:
            os.symlink(outside, pathlib.Path(tmp, "docs"))
            plant(tmp, ["src"])  # a file where the default branch has a folder
            restored, refused = hm.restore(
                tmp, [blob("docs/CLAUDE.md"), blob("src/AGENTS.md")], lambda sha: b"x")
            reason = "not a plain path in the checkout"
            self.assertEqual((restored, refused),
                             ([], [("docs/CLAUDE.md", reason), ("src/AGENTS.md", reason)]))
            self.assertEqual(files(outside), [])

    def test_a_blob_that_cannot_be_read_is_refused_and_the_rest_still_restored(self):
        def read(sha):
            if sha == "a/CLAUDE.md":
                raise OSError("network")
            return b"x"
        with tempfile.TemporaryDirectory() as tmp:
            restored, refused = hm.restore(tmp, [blob("a/CLAUDE.md"), blob("b/CLAUDE.md")], read)
            self.assertEqual(restored, ["b/CLAUDE.md"])
            self.assertEqual(refused, [("a/CLAUDE.md", "could not be read: OSError")])

    def test_refuses_a_copy_that_imports_other_files(self):
        texts = {"CLAUDE.md": b"See @docs/conventions.md for style.",
                 "AGENTS.md": b"@AGENTS-extra.md",
                 "a/CLAUDE.local.md": b"Rules:\n\t@~/x.md\n",
                 "b/CLAUDE.md": b"Mail me at someone@example.com.\n",
                 "c/CLAUDE.md": b"Plain guidance, no imports.\n"}
        entries = [blob(path) for path in texts]
        with tempfile.TemporaryDirectory() as tmp:
            restored, refused = hm.restore(tmp, entries, lambda sha: texts[sha])
            self.assertEqual(restored, ["b/CLAUDE.md", "c/CLAUDE.md"])
            self.assertEqual(refused, [(p, "imports other files") for p in
                                       ("AGENTS.md", "CLAUDE.md", "a/CLAUDE.local.md")])
            self.assertEqual(files(tmp), ["b/CLAUDE.md", "c/CLAUDE.md"])


class Main(unittest.TestCase):
    def run_main(self, tmp, tree=None, error=None):
        def gh_json(*args):
            if error:
                raise error
            if args[0] == "repo":
                return {"defaultBranchRef": {"name": "main"}}
            if "/commits/" in args[1]:
                return {"sha": "abc123"}
            if "/git/trees/" in args[1]:
                return tree
            return {"content": "bWFpbg=="}  # "main"
        out = io.StringIO()
        with mock.patch.object(hm.hp, "gh_json", gh_json), \
                contextlib.redirect_stdout(out):
            self.assertEqual(hm.main(["--repo", "o/r", "--root", tmp]), 0)
        return out.getvalue()

    def test_removes_then_restores_and_logs_both(self):
        with tempfile.TemporaryDirectory() as tmp:
            plant(tmp, ["AGENTS.md", "pkg/CLAUDE.md"])
            out = self.run_main(tmp, {"tree": [blob("AGENTS.md")], "truncated": False})
            self.assertEqual(out, "removed: AGENTS.md\nremoved: pkg/CLAUDE.md\n"
                                  "restored: AGENTS.md from main at abc123\n")
            self.assertEqual(files(tmp), ["AGENTS.md"])
            self.assertEqual(pathlib.Path(tmp, "AGENTS.md").read_text(), "main")

    def test_logs_a_refused_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(hm, "gh_blob", lambda repo: lambda sha: b"@x.md"):
                out = self.run_main(tmp, {"tree": [blob("CLAUDE.md")], "truncated": False})
            self.assertEqual(out, "refused: CLAUDE.md (imports other files)\n")
            self.assertEqual(files(tmp), [])

    def test_still_removes_when_the_default_branch_cannot_be_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            plant(tmp, ["AGENTS.md"])
            out = self.run_main(tmp, error=OSError("network\n::error::x"))
            self.assertEqual(files(tmp), [])
            self.assertIn("::warning::Memory files not restored", out)
            self.assertNotIn("::error::", out)

    def test_warns_when_the_tree_is_truncated(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.run_main(tmp, {"tree": [], "truncated": True})
            self.assertIn("::warning::The default branch's tree was truncated", out)


class Workflows(unittest.TestCase):
    def test_both_reviewers_run_it_in_every_mode_before_the_think_step(self):
        for role in ("inspector", "judge"):
            with self.subTest(role=role):
                text = (WORKFLOWS / f"{role}.yml").read_text()
                lines = text.splitlines()
                start = lines.index(STEP)
                body = []
                for line in lines[start + 1:]:
                    if line.startswith("      - ") or not line.startswith("        "):
                        break
                    body.append(line.strip())
                self.assertFalse(any(b.startswith("if:") for b in body))
                self.assertIn('run: python3 .hive/scripts/hive_memory.py '
                              '--repo "$TARGET" --root .', body)
                self.assertLess(start, lines.index("      - name: Think"))
                self.assertLess(lines.index("      - name: Build context"), start)


if __name__ == "__main__":
    unittest.main()
