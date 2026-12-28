# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import contextlib
import io
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import hive_secrets as hs  # noqa: E402

# Built at run time so no credential shape sits in this file.
TOKEN = "sk-ant-" + "oat01-" + "A" * 95
JWT = ".".join(["eyJ" + "a" * 20, "eyJ" + "b" * 20, "c" * 20])


def execution(output):
    return [{"type": "system", "subtype": "init"},
            {"type": "result", "num_turns": 3, "structured_output": output}]


class FindSecret(unittest.TestCase):
    def test_shapes(self):
        samples = {
            TOKEN: "a Claude API key or token",
            JWT: "a JWT",
            "ghp_" + "a" * 36: "a GitHub token",
            "github_pat_" + "a" * 40: "a GitHub token",
            "-----BEGIN RSA PRIVATE KEY-----": "a private key",
            "AKIA" + "A" * 16: "an AWS access key",
        }
        for text, what in samples.items():
            with self.subTest(what=what):
                self.assertEqual(hs.find_secret(f"x {text} y"), what)

    def test_plain_text(self):
        self.assertIsNone(hs.find_secret("The parser drops a tag; see sk-ant docs."))


class Screen(unittest.TestCase):
    def test_clean_output_is_one_line_of_the_same_json(self):
        output = {"summary": "Parser drops a tag.\nSecond line \u2028 é",
                  "labels": ["type:bug"]}
        line, what = hs.screen(execution(output))
        self.assertIsNone(what)
        self.assertNotIn("\n", line)
        self.assertTrue(line.isascii())
        self.assertEqual(json.loads(line), output)

    def test_credential_in_a_field_is_withheld(self):
        self.assertEqual(hs.screen(execution({"summary": f"it is {TOKEN}"})),
                         ("", "a Claude API key or token"))

    def test_credential_inside_pasted_json_is_withheld(self):
        pasted = json.dumps({"token": TOKEN})
        self.assertEqual(hs.screen(execution({"summary": pasted}))[1],
                         "a Claude API key or token")

    def test_nested_values_and_keys_are_read(self):
        self.assertEqual(hs.screen(execution({"a": [{"b": [JWT]}]}))[1], "a JWT")
        self.assertEqual(hs.screen(execution({TOKEN: 1}))[1],
                         "a Claude API key or token")

    def test_the_last_result_counts(self):
        log = execution({"summary": TOKEN}) + execution({"summary": "fine"})
        self.assertEqual(hs.screen(log), ('{"summary":"fine"}', None))

    def test_no_structured_output(self):
        self.assertEqual(hs.screen([{"type": "result"}]), ("", None))
        self.assertEqual(hs.screen([]), ("", None))


class Command(unittest.TestCase):
    def run_screen(self, output):
        with tempfile.TemporaryDirectory() as tmp:
            log = pathlib.Path(tmp, "execution.json")
            out = pathlib.Path(tmp, "output")
            log.write_text(json.dumps(execution(output)))
            out.touch()
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                code = hs.main(["screen", "--execution-file", str(log),
                                "--output", str(out)])
            return code, out.read_text(), printed.getvalue()

    def test_clean_output_becomes_the_step_output(self):
        code, written, _ = self.run_screen({"summary": "fine"})
        self.assertEqual((code, written), (0, 'json={"summary":"fine"}\n'))

    def test_a_credential_fails_the_step_and_writes_nothing(self):
        code, written, printed = self.run_screen({"summary": TOKEN})
        self.assertEqual((code, written), (1, ""))
        self.assertIn("::error::", printed)
        self.assertNotIn(TOKEN, printed)


if __name__ == "__main__":
    unittest.main()
