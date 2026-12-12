# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_judge as hj  # noqa: E402

RUN_URL = "https://github.com/o/r/actions/runs/1"
HEAD = "abc1234"
GREEN = [{"name": "CI Success", "bucket": "pass"},
         {"name": "Dependency Review", "bucket": "skipping"}]
PR = {"number": 53, "headRefOid": HEAD}
JUDGE = "cacack-hive-judge[bot]"


def issue(labels=("inspected",), state="OPEN"):
    return {"number": 34, "title": "t", "body": "b", "state": state,
            "labels": [{"name": n} for n in labels], "comments": []}


def ruling(kind="merge", **overrides):
    base = {"ruling": kind, "reasons": "Criteria met; findings minor.",
            "directions": ["Guard the handler."] if kind == "rework" else [],
            "question": "Expose raw logs in read-only mode?" if kind == "human" else ""}
    base.update(overrides)
    return base


def plan(r, checks=GREEN, pr_labels=(), issue_labels=("inspected",),
         auto_merge=True, think="success"):
    return hj.make_plan(r, list(checks), list(pr_labels), set(issue_labels),
                        auto_merge, HEAD, RUN_URL, think)


class Gate(unittest.TestCase):
    def test_runs_after_the_inspector_reviewed_the_head(self):
        self.assertIsNone(hj.gate(issue(), PR, True, False))

    def test_waits_for_the_inspector(self):
        self.assertIn("Inspector", hj.gate(issue(), PR, False, False))

    def test_rules_once_per_commit(self):
        self.assertIn("already ruled", hj.gate(issue(), PR, True, True))

    def test_needs_inspected_and_no_stop(self):
        self.assertIn("inspected", hj.gate(issue(labels=()), PR, True, False))
        for label in ("agent-stop", "needs-human"):
            with self.subTest(label=label):
                self.assertIn(label, hj.gate(issue(("inspected", label)), PR,
                                             True, False))

    def test_only_the_judge_app_marks_a_commit_ruled(self):
        body = hj.marker(HEAD) + "\nruling"
        self.assertTrue(hj.already_ruled([{"user": {"login": JUDGE},
                                           "body": body}], JUDGE, HEAD))
        self.assertFalse(hj.already_ruled([{"user": {"login": "someone"},
                                            "body": body}], JUDGE, HEAD))
        self.assertFalse(hj.already_ruled([{"user": {"login": JUDGE},
                                            "body": hj.marker("other")}],
                                          JUDGE, HEAD))


class Veto(unittest.TestCase):
    def test_merge_when_everything_holds(self):
        result = plan(ruling())
        self.assertEqual(result["action"], "merge")
        self.assertIn("Judge App merges it", result["body"])

    def test_held_by_each_condition(self):
        cases = {
            "CI is not green": dict(checks=[{"name": "Test", "bucket": "fail"}]),
            "no checks": dict(checks=[]),
            "pending": dict(checks=[{"name": "Test", "bucket": "pending"}]),
            "human-merge": dict(pr_labels=("human-merge",)),
            "needs-human": dict(issue_labels=("inspected", "needs-human")),
            "autonomy level": dict(auto_merge=False),
        }
        for why, kwargs in cases.items():
            with self.subTest(why=why):
                result = plan(ruling(), **kwargs)
                self.assertEqual(result["action"], "held")
                self.assertIn("Held for a person", result["body"])

    def test_veto_never_upgrades_a_ruling(self):
        self.assertEqual(plan(ruling("human"))["action"], "human")
        self.assertEqual(plan(ruling("rework"))["action"], "rework")

    def test_ci_names_the_failing_checks(self):
        result = plan(ruling(), checks=[{"name": "Lint", "bucket": "fail"},
                                        {"name": "CI Success", "bucket": "pass"}])
        self.assertIn("Lint", result["veto"][0])


class Ruling(unittest.TestCase):
    def test_rework_needs_directions(self):
        self.assertEqual(plan(ruling("rework", directions=[]))["action"], "reject")

    def test_human_needs_a_question(self):
        self.assertEqual(plan(ruling("human", question=""))["action"], "reject")

    def test_rejects_unknown_ruling_and_markup(self):
        for bad in (ruling(ruling="approve"), ruling(reasons="see https://x"),
                    ruling(reasons="<b>ok</b>"), {"ruling": "merge"}):
            with self.subTest(bad=bad):
                self.assertEqual(plan(bad)["action"], "reject")

    def test_failed_think_rejects(self):
        self.assertEqual(plan(ruling(), think="failure")["action"], "reject")


class MergeBody(unittest.TestCase):
    def test_drops_the_conventional_prefix(self):
        for title, want in {
            "feat: add zwave_capture_logs tool": "Add zwave_capture_logs tool",
            "fix(deps)!: migrate to the mcp 2.x API": "Migrate to the mcp 2.x API",
            "Plain title": "Plain title",
            "feat:": "Merge the Builder's pull request",
        }.items():
            with self.subTest(title=title):
                self.assertEqual(hj.merge_body(title), want)


if __name__ == "__main__":
    unittest.main()
