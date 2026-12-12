# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_inspector as hi  # noqa: E402

RUN_URL = "https://github.com/o/r/actions/runs/1"
HUMAN_MERGE = ("pyproject.toml", "uv.lock", "src/pkg/commands*.py")
PR = {"number": 53, "headRefOid": "abc1234", "title": "t", "body": "b",
      "files": [{"path": "src/pkg/client.py"}]}


def issue(labels=("in-review",), state="OPEN"):
    return {"number": 34, "title": "t", "body": "b", "state": state,
            "labels": [{"name": n} for n in labels], "comments": []}


def finding(severity="minor", **overrides):
    base = {"severity": severity, "path": "src/pkg/client.py", "line": 12,
            "title": "Handler ignores the level", "detail": "Filter is applied late."}
    base.update(overrides)
    return base


def review(verdict="approve", findings=(), **overrides):
    base = {"verdict": verdict, "summary": "Adds a bounded log capture.",
            "criteria": [{"criterion": "Bounded capture", "status": "met",
                          "note": "Tested."}],
            "findings": list(findings)}
    base.update(overrides)
    return base


class Gate(unittest.TestCase):
    def test_runs_on_a_new_head(self):
        self.assertIsNone(hi.gate(issue(), PR, {"older"}))

    def test_skips_a_reviewed_head(self):
        self.assertIn("already reviewed", hi.gate(issue(), PR, {"abc1234"}))

    def test_needs_in_review_and_a_pull_request(self):
        self.assertIn("in-review", hi.gate(issue(labels=()), PR, set()))
        self.assertIn("no open Builder", hi.gate(issue(), None, set()))

    def test_stop_and_human_labels_win(self):
        for label in ("agent-stop", "needs-human"):
            with self.subTest(label=label):
                self.assertIn(label, hi.gate(issue(("in-review", label)), PR, set()))


class Review(unittest.TestCase):
    def plan(self, r, files=("src/pkg/client.py",)):
        return hi.make_plan(r, list(files), HUMAN_MERGE, RUN_URL)

    def test_clean_approval(self):
        plan = self.plan(review())
        self.assertEqual((plan["event"], plan["rework"]), ("APPROVE", False))
        self.assertIn("Inspector** approves", plan["body"])

    def test_major_finding_requests_changes_and_rework(self):
        plan = self.plan(review("request_changes", [finding("major")]))
        self.assertEqual((plan["event"], plan["rework"]),
                         ("REQUEST_CHANGES", True))

    def test_serious_finding_overrides_an_approve_verdict(self):
        plan = self.plan(review("approve", [finding("blocking")]))
        self.assertEqual(plan["event"], "REQUEST_CHANGES")

    def test_minor_only_request_is_a_comment(self):
        plan = self.plan(review("request_changes", [finding("minor")]))
        self.assertEqual((plan["event"], plan["rework"]), ("COMMENT", False))

    def test_findings_sorted_by_severity(self):
        plan = self.plan(review("request_changes",
                                [finding("minor"), finding("blocking")]))
        body = plan["body"]
        self.assertLess(body.index("**blocking**"), body.index("**minor**"))

    def test_rejects_links_and_bad_paths(self):
        for bad in (finding(detail="see https://x.example"),
                    finding(path="../etc/passwd"),
                    finding(path="/abs"),
                    finding(line=0),
                    finding(severity="critical")):
            with self.subTest(bad=bad):
                plan = self.plan(review("request_changes", [bad]))
                self.assertEqual(plan["action"], "reject")

    def test_rejects_missing_fields(self):
        r = review()
        del r["criteria"]
        self.assertEqual(self.plan(r)["action"], "reject")

    def test_failed_think_rejects(self):
        plan = hi.make_plan(review(), ["a.py"], HUMAN_MERGE, RUN_URL,
                            think_result="failure")
        self.assertEqual(plan["action"], "reject")


class HumanMerge(unittest.TestCase):
    def test_matches_listed_paths(self):
        files = ["src/pkg/commands.py", "src/pkg/client.py", "uv.lock"]
        plan = hi.make_plan(review(), files, HUMAN_MERGE, RUN_URL)
        self.assertEqual(plan["matches"], ["src/pkg/commands.py", "uv.lock"])
        self.assertIn("only a person merges it", plan["body"])

    def test_no_match_no_label(self):
        plan = hi.make_plan(review(), ["src/pkg/client.py"], HUMAN_MERGE, RUN_URL)
        self.assertEqual(plan["matches"], [])
        self.assertNotIn("Human merge", plan["body"])

    def test_applies_even_when_the_review_is_rejected(self):
        plan = hi.make_plan(None, ["pyproject.toml"], HUMAN_MERGE, RUN_URL)
        self.assertEqual(plan["action"], "reject")
        self.assertEqual(plan["matches"], ["pyproject.toml"])


if __name__ == "__main__":
    unittest.main()
