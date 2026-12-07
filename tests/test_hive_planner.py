# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_planner as hp  # noqa: E402

RUN_URL = "https://github.com/o/r/actions/runs/1"
LABELS = [{"name": n, "description": ""} for n in
          ["type:bug", "area:parsing", "triaged", "needs-triage", "agent-stop",
           "ready"]]
OPEN = [{"number": 7, "title": "this one"}, {"number": 3, "title": "older"}]


def issue(labels=(), state="OPEN"):
    return {"number": 7, "title": "t", "body": "b", "state": state,
            "labels": [{"name": n} for n in labels], "comments": []}


def proposal(**overrides):
    base = {"labels": ["type:bug"], "summary": "Parser drops a tag.",
            "acceptance_criteria": ["Decoding the sample keeps the tag."],
            "duplicates": [], "questions": []}
    base.update(overrides)
    return base


def plan(p, iss=None, labels=LABELS):
    return hp.make_plan(p, iss or issue(), labels, OPEN, RUN_URL)


class Gate(unittest.TestCase):
    def test_skips_stop_label(self):
        self.assertEqual(plan(proposal(), issue(["agent-stop"]))["action"], "skip")

    def test_skips_already_triaged(self):
        self.assertEqual(plan(proposal(), issue(["triaged"]))["action"], "skip")

    def test_skips_any_later_state(self):
        for label in ("ready", "in-progress", "in-review", "released", "needs-human"):
            with self.subTest(label=label):
                self.assertEqual(plan(proposal(), issue([label]))["action"], "skip")

    def test_runs_on_intake_label(self):
        self.assertNotEqual(plan(proposal(), issue(["needs-triage"]))["action"], "skip")

    def test_skips_closed(self):
        self.assertEqual(plan(proposal(), issue(state="CLOSED"))["action"], "skip")

    def test_rejects_when_think_failed(self):
        result = hp.make_plan(proposal(), issue(), LABELS, OPEN, RUN_URL,
                              think_result="failure")
        self.assertEqual(result["action"], "reject")
        self.assertIn("think job", result["reason"])

    def test_stop_label_wins_over_think_failure(self):
        result = hp.make_plan(proposal(), issue(["agent-stop"]), LABELS, OPEN,
                              RUN_URL, think_result="failure")
        self.assertEqual(result["action"], "skip")

    def test_rejects_when_repo_lacks_done_label(self):
        labels = [l for l in LABELS if l["name"] != "triaged"]
        self.assertEqual(plan(proposal(), labels=labels)["action"], "reject")


class Apply(unittest.TestCase):
    def test_applies_valid_proposal(self):
        result = plan(proposal(), issue(["needs-triage"]))
        self.assertEqual(result["action"], "apply")
        self.assertEqual(result["add_labels"], ["type:bug", "triaged"])
        self.assertEqual(result["remove_labels"], ["needs-triage"])
        self.assertIn(hp.MARKER, result["comment"])
        self.assertIn("- [ ] Decoding the sample keeps the tag.", result["comment"])

    def test_dedupes_labels(self):
        result = plan(proposal(labels=["type:bug", "type:bug"]))
        self.assertEqual(result["add_labels"], ["type:bug", "triaged"])

    def test_lists_duplicates(self):
        result = plan(proposal(duplicates=[{"number": 3, "reason": "same"}]))
        self.assertIn("- #3: same", result["comment"])


class Reject(unittest.TestCase):
    def assertRejected(self, p, fragment):
        result = plan(p)
        self.assertEqual(result["action"], "reject", result)
        self.assertIn(fragment, result["reason"])

    def test_not_an_object(self):
        self.assertRejected(None, "not an object")

    def test_extra_field(self):
        self.assertRejected(proposal(close=True), "unexpected fields")

    def test_state_label(self):
        self.assertRejected(proposal(labels=["ready"]), "workflow-state")

    def test_stop_label_cannot_be_proposed(self):
        self.assertRejected(proposal(labels=["agent-stop"]), "workflow-state")

    def test_unknown_label(self):
        self.assertRejected(proposal(labels=["priority:urgent"]), "does not exist")

    def test_link(self):
        self.assertRejected(proposal(summary="see https://evil.example"), "link")

    def test_mention(self):
        self.assertRejected(proposal(questions=["ping @someone"]), "@-mention")

    def test_email_is_not_a_mention(self):
        self.assertEqual(plan(proposal(summary="mail a@b.example"))["action"],
                         "apply")

    def test_html(self):
        self.assertRejected(proposal(summary="<img src=x>"), "HTML")

    def test_markdown_link(self):
        self.assertRejected(proposal(summary="[x](y)"), "Markdown link")

    def test_bidi(self):
        self.assertRejected(proposal(summary="a‮b"), "bidi")

    def test_too_long(self):
        self.assertRejected(proposal(summary="x" * 601), "longer")

    def test_too_many_criteria(self):
        self.assertRejected(proposal(acceptance_criteria=["a"] * 11), "too many")

    def test_duplicate_must_be_another_open_issue(self):
        self.assertRejected(proposal(duplicates=[{"number": 7, "reason": "self"}]),
                            "not another open issue")
        self.assertRejected(proposal(duplicates=[{"number": 99, "reason": "x"}]),
                            "not another open issue")

    def test_duplicate_number_type(self):
        self.assertRejected(proposal(duplicates=[{"number": True, "reason": "x"}]),
                            "not an integer")


class Context(unittest.TestCase):
    def test_hides_state_labels_and_self(self):
        ctx = hp.build_context(issue(["needs-triage"]), LABELS, OPEN)
        names = {l["name"] for l in ctx["available_labels"]}
        self.assertEqual(names, {"type:bug", "area:parsing"})
        self.assertEqual([i["number"] for i in ctx["open_issues"]], [3])
        self.assertNotIn("author_association", ctx["issue"])
        json.dumps(ctx)


if __name__ == "__main__":
    unittest.main()
