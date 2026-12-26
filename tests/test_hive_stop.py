# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""The repository-wide stop switch (#132, 0023): every role's gate and act."""
import io
import json
import pathlib
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_builder as hb  # noqa: E402
import hive_inspector as hi  # noqa: E402
import hive_judge as hj  # noqa: E402
import hive_planner as hp  # noqa: E402
import hive_product_owner as hpo  # noqa: E402
import hive_reconcile as hr  # noqa: E402

REASON = "the repository has the hive-stop label"
RUN_URL = "https://github.com/o/r/actions/runs/1"

def setUpModule():
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import render_stub
    render_stub.install()


def labels(*names):
    return [{"name": n} for n in names]


class HaltReason(unittest.TestCase):
    def test_no_switch(self):
        self.assertIsNone(hp.halt_reason(labels("bug", "agent-stop"), "builder"))

    def test_the_bare_label_stops_every_role(self):
        for role in hp.ROLES:
            self.assertEqual(hp.halt_reason(labels("hive-stop"), role), REASON)

    def test_a_named_role_stops_only_that_role(self):
        switch = labels("hive-stop:builder")
        self.assertEqual(hp.halt_reason(switch, "builder"),
                         "the repository has the hive-stop:builder label")
        for role in hp.ROLES - {"builder"}:
            self.assertIsNone(hp.halt_reason(switch, role), role)

    def test_the_product_owner_switch_stops_only_the_product_owner(self):
        switch = labels("hive-stop:product-owner")
        self.assertEqual(hp.halt_reason(switch, "product-owner"),
                         "the repository has the hive-stop:product-owner label")
        for role in hp.ROLES - {"product-owner"}:
            self.assertIsNone(hp.halt_reason(switch, role), role)

    def test_an_unknown_role_stops_every_role(self):
        for role in hp.ROLES:
            self.assertIsNotNone(
                hp.halt_reason(labels("hive-stop:biulder"), role), role)

    def test_case_is_ignored_as_github_does(self):
        self.assertEqual(hp.halt_reason(labels("Hive-Stop"), "judge"),
                         "the repository has the Hive-Stop label")
        switch = labels("HIVE-STOP:Builder")
        self.assertIsNotNone(hp.halt_reason(switch, "builder"))
        self.assertIsNone(hp.halt_reason(switch, "judge"))

    def test_a_longer_name_is_not_the_switch(self):
        self.assertIsNone(hp.halt_reason(labels("hive-stopper"), "planner"))

    def test_fetch_halt_searches_for_the_switch(self):
        with mock.patch.object(hp, "gh_json",
                               return_value=labels("hive-stop")) as gh_json:
            self.assertEqual(hp.fetch_halt("o/r", "judge"), REASON)
        args = gh_json.call_args.args
        self.assertEqual(args[args.index("--search") + 1], "hive-stop")


class PlannerNeverProposesTheSwitch(unittest.TestCase):
    REPO_LABELS = [{"name": n, "description": ""}
                   for n in ("bug", "triaged", "hive-stop", "Hive-Stop:judge")]

    def test_left_out_of_available_labels(self):
        issue = {"number": 7, "title": "t", "body": "", "labels": [],
                 "comments": []}
        names = [l["name"] for l in hp.build_context(
            issue, self.REPO_LABELS, [])["available_labels"]]
        self.assertEqual(names, ["bug"])

    def test_refused_if_proposed(self):
        proposal = {"labels": ["hive-stop"], "summary": "s",
                    "acceptance_criteria": [], "duplicates": [], "questions": []}
        with self.assertRaisesRegex(hp.Rejected, "workflow-state"):
            hp.validate(proposal, {"number": 7}, self.REPO_LABELS, [])


class Stopped(unittest.TestCase):
    """With the switch on, each command ends before reading anything else
    and writes nothing; gates and the sweep print a record with the reason."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        # Only the switch may be read; any write or other read fails the test.
        for target in (mock.patch.object(hp, "fetch_halt", return_value=REASON),
                       mock.patch.object(hp, "gh_json", side_effect=AssertionError),
                       mock.patch.object(hp, "gh", side_effect=AssertionError),
                       mock.patch("subprocess.run", side_effect=AssertionError)):
            target.start()
            self.addCleanup(target.stop)

    def run_main(self, module, argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = module.main(argv)
        return code, out.getvalue()

    def assertRecord(self, stdout, role):
        lines = [l for l in stdout.splitlines()
                 if l.startswith(hp.RECORD_PREFIX)]
        self.assertEqual(len(lines), 1, stdout)
        record = json.loads(lines[0][len(hp.RECORD_PREFIX):])
        self.assertEqual((record["role"], record["action"], record["reason"]),
                         (role, "skip", REASON))

    def assertApplySkips(self, apply, *args):
        # The stop-switch mocks fail any gh or subprocess call, so a role
        # that writes on a skip plan raises. Only its skip line is printed.
        out = io.StringIO()
        with redirect_stdout(out):
            apply(self.plan_file(), *args)
        self.assertEqual(out.getvalue(), "skip: " + REASON + "\n")

    def plan_file(self):
        return json.loads((self.dir / "plan.json").read_text())

    def test_planner(self):
        code, out = self.run_main(hp, ["context", "--repo", "o/r", "--issue", "7",
                                       "--out", str(self.dir / "ctx.json")])
        self.assertEqual(code, 3)
        self.assertRecord(out, "planner")
        self.run_main(hp, ["plan", "--repo", "o/r", "--issue", "7",
                           "--run-url", RUN_URL, "--out", str(self.dir / "plan.json")])
        self.assertEqual(self.plan_file(), {"action": "skip", "reason": REASON})
        self.assertApplySkips(hp.apply_plan, "o/r", 7, RUN_URL)

    def test_builder(self):
        output = self.dir / "gate.out"
        code, out = self.run_main(hb, ["gate", "--repo", "o/r", "--issue", "7",
                                       "--output", str(output)])
        self.assertEqual(code, 3)
        self.assertIn("mode=skip", output.read_text())
        self.assertRecord(out, "builder")
        self.run_main(hb, ["preflight", "--repo", "o/r", "--issue", "7",
                           "--patch", str(self.dir / "none.patch"),
                           "--fields", str(self.dir / "none.json"),
                           "--run-url", RUN_URL, "--out", str(self.dir / "plan.json")])
        self.assertEqual(self.plan_file(), {"action": "skip", "reason": REASON})
        self.assertApplySkips(hb.apply_plan, "o/r", 7, RUN_URL, "work", "p", ("a", "e"))

    def test_builder_claim(self):
        code, out = self.run_main(hb, ["halt", "--repo", "o/r", "--issue", "7",
                                       "--stage", "claim"])
        self.assertEqual(code, 3)
        self.assertRecord(out, "builder")

    def test_builder_preflight_needs_the_repo_unless_a_dry_run(self):
        argv = ["preflight", "--issue", "7", "--patch", "p", "--fields", "f",
                "--run-url", RUN_URL, "--out", str(self.dir / "plan.json")]
        with self.assertRaises(SystemExit), \
                mock.patch("sys.stderr", io.StringIO()):
            hb.main(argv)
        # A dry run writes nothing, so it may plan without reading the switch.
        self.run_main(hb, argv + ["--dry-run"])
        hp.fetch_halt.assert_not_called()
        self.assertNotEqual(self.plan_file()["action"], "skip")

    def test_inspector(self):
        code, out = self.run_main(hi, ["gate", "--repo", "o/r", "--issue", "7",
                                       "--output", str(self.dir / "gate.out")])
        self.assertEqual(code, 3)
        self.assertRecord(out, "inspector")
        self.run_main(hi, ["plan", "--repo", "o/r", "--issue", "7",
                           "--review", str(self.dir / "none.json"),
                           "--run-url", RUN_URL, "--out", str(self.dir / "plan.json")])
        self.assertEqual(self.plan_file(), {"action": "skip", "reason": REASON})
        self.assertApplySkips(hi.apply_plan, "o/r", 7, 8, "abc", RUN_URL)

    def test_judge(self):
        code, out = self.run_main(hj, ["gate", "--repo", "o/r", "--issue", "7",
                                       "--inspector-login", "i[bot]",
                                       "--judge-login", "j[bot]"])
        self.assertEqual(code, 3)
        self.assertRecord(out, "judge")
        self.run_main(hj, ["plan", "--repo", "o/r", "--issue", "7", "--head", "abc",
                           "--ruling", str(self.dir / "none.json"),
                           "--run-url", RUN_URL, "--out", str(self.dir / "plan.json")])
        self.assertEqual(self.plan_file(), {"action": "skip", "reason": REASON})
        self.assertApplySkips(hj.apply_plan, "o/r", 7, 8, "abc", RUN_URL)

    def test_product_owner(self):
        out_file = ["--out", str(self.dir / "ctx.json")]
        for command, extra in (("gate", []), ("context", out_file)):
            with self.subTest(command=command):
                code, out = self.run_main(hpo, [command, "--repo", "o/r",
                                                "--standing-issue", "50", *extra])
                self.assertEqual(code, 3)
                self.assertRecord(out, "product-owner")
        self.run_main(hpo, ["plan", "--repo", "o/r", "--standing-issue", "50",
                            "--app-login", "a[bot]", "--run-url", RUN_URL,
                            "--out", str(self.dir / "plan.json")])
        self.assertEqual(self.plan_file(), {"action": "skip", "reason": REASON})
        self.assertApplySkips(hpo.apply_plan, "o/r")

    def test_reconciler(self):
        with mock.patch.object(hr, "fetch_halt", return_value=REASON), \
                mock.patch.object(hr, "fetch_open_issues",
                                  side_effect=AssertionError):
            code, out = self.run_main(hr, ["sweep", "--repo", "o/r",
                                           "--planner-workflow", "p.yml",
                                           "--since", "2026-01-01"])
        self.assertEqual(code, 0)
        self.assertIn("Reconciler stopped", out)
        self.assertRecord(out, "reconciler")


class SwitchEvents(unittest.TestCase):
    """A repository label event that touches the switch is recorded."""

    def test_changes_to_the_switch(self):
        cases = [(("deleted", "hive-stop"), "`hive-stop` was deleted"),
                 (("created", "HIVE-STOP:planner"), "`HIVE-STOP:planner` was created"),
                 (("edited", "hive-stop"), "`hive-stop` was edited"),
                 (("edited", "paused", "hive-stop"), "`hive-stop` was renamed to `paused`"),
                 (("edited", "hive-stop:planner", "hive-stop"),
                  "`hive-stop` was renamed to `hive-stop:planner`"),
                 (("edited", "hive-stop", "paused"), "`paused` was renamed to `hive-stop`")]
        for args, change in cases:
            with self.subTest(args=args):
                self.assertEqual(hr.switch_change(*args), change)

    def test_other_labels_are_not_the_switch(self):
        for args in (("deleted", "bug"), ("created", "hive-stopper"),
                     ("edited", "bug", "type:bug")):
            with self.subTest(args=args):
                self.assertIsNone(hr.switch_change(*args))

    def run_switch(self, *argv):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            summary = pathlib.Path(tmp, "summary")
            with redirect_stdout(out):
                code = hr.main(["switch", "--repo", "o/r", "--summary",
                                str(summary), *argv])
            written = summary.read_text() if summary.exists() else ""
        return code, out.getvalue(), written

    def test_a_deleted_switch_is_recorded_with_who_did_it(self):
        code, out, summary = self.run_switch(
            "--action", "deleted", "--label", "hive-stop", "--actor", "someone")
        self.assertEqual(code, 0)
        self.assertIn("`hive-stop` was deleted by `someone`", summary)
        self.assertIn("::warning::The stop switch changed", out)
        record = json.loads(out.split("hive-record: ", 1)[1])
        self.assertEqual((record["kind"], record["action"], record["label"],
                          record["actor"]),
                         ("switch", "deleted", "hive-stop", "someone"))

    def test_another_label_writes_nothing(self):
        code, out, summary = self.run_switch(
            "--action", "deleted", "--label", "bug", "--actor", "someone")
        self.assertEqual((code, summary), (0, ""))
        self.assertNotIn("hive-record", out)


if __name__ == "__main__":
    unittest.main()
