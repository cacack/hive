# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import hashlib
import io
import pathlib
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_deps as hd  # noqa: E402

HOST = "https://files.pythonhosted.org/packages/aa/bb/"


def wheel_bytes(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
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
            manifest = hd.fetch_all(text, out, fetch=lambda u: data)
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


if __name__ == "__main__":
    unittest.main()
