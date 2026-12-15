# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import hashlib
import io
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_deps as hd  # noqa: E402

HOST = "https://files.pythonhosted.org/packages/aa/bb/"


def wheel_bytes(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return buf.getvalue()


def lock(entries):
    out = ["version = 1"]
    for name, wheels in entries:
        out += ["", "[[package]]", f'name = "{name}"', 'version = "1.0"']
        if wheels:
            out.append("wheels = [")
            out += [f'  {{ url = "{u}", hash = "{h}", size = {s} }},'
                    for u, h, s in wheels]
            out.append("]")
    return "\n".join(out) + "\n"


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


class Plan(unittest.TestCase):
    def test_prefers_pure_python_and_skips_what_it_cannot_read(self):
        text = lock([
            ("purelib", [(HOST + "purelib-1.0-cp313-cp313-manylinux_2_17_x86_64.whl", "sha256:00", 1),
                         (HOST + "purelib-1.0-py3-none-any.whl", "sha256:11", 1)]),
            ("native", [(HOST + "native-1.0-cp313-cp313-manylinux_2_17_x86_64.whl", "sha256:22", 1)]),
            ("winonly", [(HOST + "winonly-1.0-cp313-cp313-win_amd64.whl", "sha256:33", 1)]),
            ("project", []),
            ("elsewhere", [("https://evil.example/x-1.0-py3-none-any.whl", "sha256:44", 1)]),
        ])
        todo, skipped = hd.plan(text)
        picked = {n: w["url"].rsplit("/", 1)[-1] for n, _, w in todo}
        self.assertEqual(picked, {"purelib": "purelib-1.0-py3-none-any.whl",
                                  "native": "native-1.0-cp313-cp313-manylinux_2_17_x86_64.whl"})
        self.assertEqual({n for n, _ in skipped}, {"winonly", "project", "elsewhere"})


class Fetch(unittest.TestCase):
    def run_fetch(self, data, recorded_hash=None, size=None):
        url = HOST + "lib-1.0-py3-none-any.whl"
        text = lock([("lib", [(url, recorded_hash or sha(data), size or len(data))])])
        with tempfile.TemporaryDirectory() as out:
            manifest = hd.fetch_all(text, out, fetch=lambda u, limit: data)
            files = sorted(str(p.relative_to(out)) for p in pathlib.Path(out).rglob("*.py"))
        return manifest, files

    def test_unpacks_a_verified_wheel(self):
        manifest, files = self.run_fetch(wheel_bytes({"lib/__init__.py": "x = 1\n"}))
        self.assertEqual(manifest["unpacked"], ["lib-1.0"])
        self.assertEqual(files, ["lib-1.0/lib/__init__.py"])

    def test_refuses_a_hash_mismatch(self):
        manifest, files = self.run_fetch(wheel_bytes({"lib/x.py": ""}),
                                         recorded_hash="sha256:" + "0" * 64)
        self.assertEqual(manifest["unpacked"], [])
        self.assertIn("sha256", manifest["failed"][0])
        self.assertEqual(files, [])

    def test_refuses_a_path_escape(self):
        manifest, _ = self.run_fetch(wheel_bytes({"../../escape.py": ""}))
        self.assertIn("unsafe path", manifest["failed"][0])

    def test_refuses_a_download_over_the_lockfile_size(self):
        data = wheel_bytes({"lib/x.py": "x = 1\n"})
        url = HOST + "lib-1.0-py3-none-any.whl"
        text = lock([("lib", [(url, sha(data), len(data))])])
        seen = []

        def fetch(u, limit):
            seen.append(limit)
            return data + b"0" * 10

        with tempfile.TemporaryDirectory() as out:
            manifest = hd.fetch_all(text, out, fetch=fetch)
            self.assertEqual(list(pathlib.Path(out).iterdir()), [])
        self.assertEqual(seen, [len(data)])
        self.assertEqual(manifest["unpacked"], [])
        self.assertIn("download passes the limit", manifest["failed"][0])

    def test_download_reads_no_more_than_the_limit_plus_one(self):
        reads = []

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n=-1):
                reads.append(n)
                return b"x" * n

        with mock.patch.object(hd.urllib.request, "urlopen", return_value=Resp()):
            with self.assertRaises(hd.Mismatch):
                hd.download(HOST + "x.whl", 100)
        self.assertEqual(reads, [101])

    def test_refuses_a_wheel_that_unpacks_past_the_limit(self):
        data = wheel_bytes({"lib/a.py": "0" * 100_000})
        self.assertLess(len(data) * hd.UNPACK_RATIO, 100_000)
        manifest, files = self.run_fetch(data)
        self.assertEqual(manifest["unpacked"], [])
        self.assertIn("unpacked size", manifest["failed"][0])
        self.assertEqual(files, [])

    def test_a_rejected_wheel_leaves_no_folder(self):
        data = wheel_bytes({"lib/a.py": "a", "lib/b.py": "b", "../../c.py": "c"})
        url = HOST + "lib-1.0-py3-none-any.whl"
        text = lock([("lib", [(url, sha(data), len(data))])])
        with tempfile.TemporaryDirectory() as out:
            manifest = hd.fetch_all(text, out, fetch=lambda u, limit: data)
            self.assertEqual([p.name for p in pathlib.Path(out).iterdir()], [])
        self.assertIn("unsafe path", manifest["failed"][0])

    def test_a_rejected_download_counts_toward_the_total(self):
        a = wheel_bytes({"a/x.py": "x = 1\n"})
        b = wheel_bytes({"b/x.py": "y = 2\n"})
        text = lock([("a", [(HOST + "a-1.0-py3-none-any.whl", sha(a), len(a))]),
                     ("b", [(HOST + "b-1.0-py3-none-any.whl", sha(b), len(b))])])
        limits = []

        def fetch(url, limit):
            limits.append(limit)
            if len(limits) == 1:
                raise hd.TooLarge("download passes the limit", limit + 1)
            return b

        budget = len(a) + len(b)
        with tempfile.TemporaryDirectory() as out, \
                mock.patch.object(hd, "MAX_TOTAL_BYTES", budget):
            manifest = hd.fetch_all(text, out, fetch=fetch)
        # The rejected read of len(a)+1 bytes leaves len(b)-1, too little for b.
        self.assertEqual(limits, [len(a)])
        self.assertIn("total size limit", manifest["failed"][-1])

    def test_download_error_carries_the_bytes_read(self):
        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n=-1):
                return b"x" * n

        with mock.patch.object(hd.urllib.request, "urlopen", return_value=Resp()):
            with self.assertRaises(hd.TooLarge) as ctx:
                hd.download(HOST + "x.whl", 100)
        self.assertEqual(ctx.exception.read, 101)

    def test_a_zip_that_understates_its_size_fails_and_leaves_no_folder(self):
        data = wheel_bytes({"lib/a.py": "a", "lib/b.py": "b" * 500})
        self.assertGreaterEqual(len(data) * hd.UNPACK_RATIO, 501)
        url = HOST + "lib-1.0-py3-none-any.whl"
        text = lock([("lib", [(url, sha(data), len(data))])])
        real_open = zipfile.ZipFile.open

        def lying_open(self, member, *a, **kw):
            name = getattr(member, "filename", member)
            if name == "lib/b.py":
                return io.BytesIO(b"b" * 1_000_000)
            return real_open(self, member, *a, **kw)

        with tempfile.TemporaryDirectory() as out, \
                mock.patch.object(zipfile.ZipFile, "open", lying_open):
            manifest = hd.fetch_all(text, out, fetch=lambda u, limit: data)
            self.assertEqual(list(pathlib.Path(out).iterdir()), [])
        self.assertEqual(manifest["unpacked"], [])
        self.assertIn("unpacked size", manifest["failed"][0])

    def test_refuses_a_package_folder_outside_the_output_folder(self):
        data = wheel_bytes({"lib/a.py": "a"})
        with tempfile.TemporaryDirectory() as out:
            victim = pathlib.Path(out) / "victim"
            victim.mkdir()
            (victim / "keep").write_text("x")
            root = pathlib.Path(out) / "deps"
            root.mkdir()
            with self.assertRaises(hd.Mismatch):
                hd.safe_extract(data, root / ".." / "victim", 1000, root)
            self.assertTrue((victim / "keep").exists())

    def test_a_wheel_larger_than_the_remaining_budget_is_not_fetched(self):
        data = wheel_bytes({"lib/x.py": ""})
        text = lock([("lib", [(HOST + "lib-1.0-py3-none-any.whl", sha(data), len(data))])])
        seen = []
        with tempfile.TemporaryDirectory() as out, \
                mock.patch.object(hd, "MAX_TOTAL_BYTES", 10):
            manifest = hd.fetch_all(text, out, fetch=lambda u, l: seen.append(l) or data)
        self.assertEqual(seen, [])
        self.assertIn("total size limit", manifest["failed"][0])


class ReviewerWorkflows(unittest.TestCase):
    """The Inspector's and Judge's steps around .hive-context/deps (#130)."""

    ROOT = pathlib.Path(__file__).resolve().parents[1] / ".github" / "workflows"
    CLEANUP = "Remove guidance files from dependency source"

    @staticmethod
    def step(text, name):
        """The step's `if:` and its run script, dedented."""
        lines = text.splitlines()
        start = lines.index(f"      - name: {name}")
        cond, script, in_run = "", [], False
        for line in lines[start + 1:]:
            if in_run:
                if line.strip() and not line.startswith(" " * 10):
                    break
                script.append(line[10:])
            elif line.startswith("      - "):
                break
            elif line.startswith("        if: "):
                cond = line[len("        if: "):]
            elif line == "        run: |":
                in_run = True
        return cond, "\n".join(script)

    def roles(self):
        for role in ("inspector", "judge"):
            yield role, (self.ROOT / f"{role}.yml").read_text()

    def test_context_folder_is_emptied_before_hive_writes_to_it(self):
        for role, text in self.roles():
            with self.subTest(role=role):
                _, script = self.step(text, "Build context")
                uses = [line for line in script.splitlines()
                        if ".hive-context" in line and not line.startswith("#")]
                self.assertEqual(uses[:2],
                                 ["rm -rf .hive-context", "mkdir -p .hive-context"])

    def test_cleanup_runs_even_when_the_fetch_failed(self):
        for role, text in self.roles():
            with self.subTest(role=role):
                cond, _ = self.step(text, self.CLEANUP)
                self.assertTrue(cond.startswith("always() && "))
                _, fetch = self.step(text, "Fetch dependency source")
                self.assertNotIn("find ", fetch)

    def test_cleanup_removes_every_name_claude_code_loads(self):
        planted = ["pkg/CLAUDE.md", "pkg/sub/claude.local.md", "pkg/Agents.md",
                   "pkg/.MCP.json", "pkg/.claude/settings.json",
                   "pkg/sub/.claude/CLAUDE.md"]
        kept = ["pkg/mod.py", "pkg/sub/README.md"]
        for role, text in self.roles():
            with self.subTest(role=role), tempfile.TemporaryDirectory() as tmp:
                deps = pathlib.Path(tmp, ".hive-context", "deps")
                for rel in planted + kept:
                    (deps / rel).parent.mkdir(parents=True, exist_ok=True)
                    (deps / rel).write_text("x")
                _, script = self.step(text, self.CLEANUP)
                subprocess.run(["bash", "-e", "-c", script], cwd=tmp, check=True)
                left = sorted(str(f.relative_to(deps)) for f in deps.rglob("*")
                              if f.is_file())
                self.assertEqual(left, sorted(kept))

    def test_cleanup_passes_when_nothing_was_fetched(self):
        for role, text in self.roles():
            with self.subTest(role=role), tempfile.TemporaryDirectory() as tmp:
                _, script = self.step(text, self.CLEANUP)
                subprocess.run(["bash", "-e", "-c", script], cwd=tmp, check=True)


if __name__ == "__main__":
    unittest.main()
