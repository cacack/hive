"""How a role reaches Claude: federation or a seat, exactly one (0033)."""

import contextlib
import io
import pathlib
import re
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import hive_credential as hc  # noqa: E402

ROLES = ("planner", "builder", "inspector", "judge", "explorer", "product-owner")
IDS = {name: "x" for name in hc.REQUIRED}
SECRET = "secrets.CLAUDE_CODE_OAUTH_TOKEN"


class Choose(unittest.TestCase):
    def test_federation(self):
        self.assertEqual(hc.choose(IDS, False), "federation")
        self.assertEqual(hc.choose({**IDS, "anthropic-workspace-id": "w"}, False),
                         "federation")

    def test_seat(self):
        self.assertEqual(hc.choose({}, True), "seat")
        self.assertEqual(hc.choose({name: "" for name in IDS}, True), "seat")

    def test_neither_is_refused(self):
        with self.assertRaisesRegex(hc.CredentialError, "no Claude credential"):
            hc.choose({}, False)

    def test_any_identifier_beside_a_seat_is_refused(self):
        for name in (*hc.REQUIRED, *hc.OPTIONAL):
            with self.subTest(name=name):
                with self.assertRaisesRegex(hc.CredentialError, f"both.*{name}"):
                    hc.choose({name: "x"}, True)

    def test_partial_federation_names_what_is_missing(self):
        for name in hc.REQUIRED:
            with self.subTest(name=name):
                given = {k: v for k, v in IDS.items() if k != name}
                with self.assertRaisesRegex(hc.CredentialError, f"needs {name}$"):
                    hc.choose(given, False)
        with self.assertRaises(hc.CredentialError):
            hc.choose({"anthropic-workspace-id": "w"}, False)


class Main(unittest.TestCase):
    def run_check(self, env):
        out = io.StringIO()
        with tempfile.NamedTemporaryFile("r") as f, \
                contextlib.redirect_stdout(out):
            code = hc.main(["check", "--output", f.name], env)
            return code, f.read(), out.getvalue()

    def test_writes_the_choice(self):
        code, written, _ = self.run_check({"HAS_SEAT_TOKEN": "true"})
        self.assertEqual((code, written), (0, "claude-access=seat\n"))
        code, written, _ = self.run_check(
            {**{var: "x" for var in hc.REQUIRED.values()}, "HAS_SEAT_TOKEN": "false"})
        self.assertEqual((code, written), (0, "claude-access=federation\n"))

    def test_an_error_writes_nothing(self):
        code, written, out = self.run_check({"HAS_SEAT_TOKEN": "false"})
        self.assertEqual((code, written), (1, ""))
        self.assertTrue(out.startswith("::error::"))


class Workflows(unittest.TestCase):
    def jobs(self, role):
        text = (ROOT / f".github/workflows/{role}.yml").read_text()
        body = text.split("\njobs:\n", 1)[1]
        parts = re.split(r"(?m)^  ([a-z]+):\n", body)
        return text, dict(zip(parts[1::2], parts[2::2]))

    def test_every_gate_checks_the_credential(self):
        for role in ROLES:
            with self.subTest(role=role):
                _, jobs = self.jobs(role)
                self.assertIn("hive_credential.py check", jobs["gate"])

    def test_the_token_reaches_only_the_think_job(self):
        for role in ROLES:
            with self.subTest(role=role):
                _, jobs = self.jobs(role)
                for name, body in jobs.items():
                    uses = re.findall(r"\$\{\{ (secrets\.CLAUDE_CODE_OAUTH_TOKEN[^}]*?) \}\}", body)
                    expected = {"gate": [SECRET + " != ''"],
                                "think": [SECRET]}.get(name, [])
                    self.assertEqual(uses, expected, name)

    def test_action_roles_cannot_read_process_files(self):
        # The action puts the token in the session's environment.
        for role in set(ROLES) - {"builder"}:
            with self.subTest(role=role):
                _, jobs = self.jobs(role)
                self.assertIn("--disallowedTools 'Read(//proc/**)'", jobs["think"])

    def test_the_builder_gives_the_token_to_the_proxy_alone(self):
        _, jobs = self.jobs("builder")
        steps = re.split(r"(?m)^      - name: ", jobs["think"])
        holders = [s.split("\n", 1)[0] for s in steps if SECRET in s]
        self.assertEqual(holders, ["Start the seat proxy"])
        names = [s.split("\n", 1)[0] for s in steps]
        # The setup runs the repository's code on the proxy's outer network.
        self.assertLess(names.index("Set up tools and dependencies"),
                        names.index("Start the seat proxy"))
        self.assertLess(names.index("Start the seat proxy"), names.index("Build"))


if __name__ == "__main__":
    unittest.main()
