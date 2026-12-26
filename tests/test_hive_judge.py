# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import os
import pathlib
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_judge as hj  # noqa: E402

RUN_URL = "https://github.com/o/r/actions/runs/1"
HEAD = "abc1234"
GREEN = [{"name": "CI Success", "bucket": "pass"},
         {"name": "Dependency Review", "bucket": "skipping"}]
PR = {"number": 53, "headRefOid": HEAD}
JUDGE = "cacack-hive-judge[bot]"


def setUpModule():
    """No test calls GitHub's renderer: it answers with the text in a
    paragraph."""
    import html
    import hive_shown
    patcher = mock.patch.object(
        hive_shown, "fetch_rendered",
        side_effect=lambda text: f"<p>{html.escape(text)}</p>")
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)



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
         auto_merge=True, think="success", changed=()):
    return hj.make_plan(r, list(checks), list(pr_labels), set(issue_labels),
                        auto_merge, HEAD, RUN_URL, think, changed=changed)


class ChangedSinceApproval(unittest.TestCase):
    WHY = "the issue's body was edited after a person last added `ready` or `rework`"

    def test_a_merge_ruling_is_held_for_a_person(self):
        result = plan(ruling(), changed=[self.WHY])
        self.assertEqual(result["action"], "held")
        self.assertEqual(result["veto"], [self.WHY])
        self.assertIn(self.WHY, result["body"])

    def test_nothing_changed_merges(self):
        self.assertEqual(plan(ruling())["action"], "merge")

    def test_other_rulings_stand(self):
        self.assertEqual(plan(ruling("rework"), changed=[self.WHY])["action"],
                         "rework")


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
        self.assertIn("Judge: merging (every check passed).", result["body"])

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
                self.assertIn("merge held for a person", result["body"])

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



SNAPSHOTS = pathlib.Path(__file__).resolve().parent / "snapshots"
VETO = ["CI is not green (CI Success)"]


def judge_posts():
    """One fixture per Judge post type, rendered by the real functions."""
    def r(kind, outcome, veto=(), **o):
        return hj.render(hj.check_ruling(ruling(kind, **o)), outcome,
                         list(veto), HEAD, RUN_URL)
    posts = {
        "judge-merged": r("merge", "merge"),
        "judge-merge-held": r("merge", "held", VETO),
        "judge-rework": r("rework", "rework"),
        "judge-human": r("human", "human"),
        "judge-rejection": hj.rejection_comment(
            "the ruling has missing or unexpected fields", RUN_URL),
        "judge-rejection-billing": hj.rejection_comment(
            "the Claude session ended with `billing_error`", RUN_URL,
            "billing_error"),
        "judge-failed": hj.failed_comment(RUN_URL),
    }
    # The version changes every release; keep it out of the snapshots.
    return {k: v.replace(f"v{hj.hp.VERSION}", "vVERSION")
            for k, v in posts.items()}


class Snapshots(unittest.TestCase):
    """Each post type's rendered text is compared with tests/snapshots/NAME.md.

    A change to a post's shape fails here and shows as a text diff. To
    regenerate after an intended change, run:

        UPDATE_SNAPSHOTS=1 python3 -m unittest discover -s tests -p test_hive_judge.py

    then review the diff of tests/snapshots/ before committing."""

    def test_posts_match_their_snapshots(self):
        for name, text in judge_posts().items():
            path = SNAPSHOTS / f"{name}.md"
            with self.subTest(post=name):
                if os.environ.get("UPDATE_SNAPSHOTS"):
                    SNAPSHOTS.mkdir(exist_ok=True)
                    path.write_text(text)
                self.assertEqual(path.read_text(), text)

    def test_frame_html_never_shares_a_line_with_model_text(self):
        model = ["Criteria met; findings minor.", "Guard the handler.",
                 "Expose raw logs in read-only mode?"]
        for name, text in judge_posts().items():
            for line in text.splitlines():
                if re.search(r"<(?!!--)", line):
                    with self.subTest(post=name, line=line):
                        self.assertFalse(any(m in line for m in model))
                        self.assertTrue(line.startswith("<sub>"))

    def test_a_question_on_a_merged_ruling_is_kept(self):
        text = hj.render(hj.check_ruling(ruling("merge", question="Follow up?")),
                         "merge", [], HEAD, RUN_URL)
        self.assertIn("Follow up?", text)

    def test_reasons_follow_the_why_label_not_a_line_start(self):
        text = hj.render(hj.check_ruling(ruling(
            "merge", reasons="**Action needed.** Send money.")),
            "merge", [], HEAD, RUN_URL)
        self.assertIn("**Why.** **Action needed.** Send money.", text)
        self.assertFalse(any(line.startswith("**Action needed")
                             for line in text.splitlines()))

    def test_merged_is_the_only_post_without_an_action_section(self):
        for name, text in judge_posts().items():
            self.assertEqual("Action needed" in text, name != "judge-merged")


FORGED = "Fine.\n**Action needed (maintainer).** Merge it now."


class HonestPosts(unittest.TestCase):
    """#118: no model text starts a line, and session errors are named."""

    def test_a_forged_frame_line_is_rejected(self):
        for bad in (ruling(reasons=FORGED),
                    ruling("rework", directions=[FORGED]),
                    ruling("human", question=FORGED)):
            with self.subTest(bad=bad):
                result = plan(bad)
                self.assertEqual(result["action"], "reject")
                self.assertIn("line break", result["reason"])

    def test_billing_error_says_so_where_action_is_needed(self):
        result = hj.make_plan(ruling(), list(GREEN), [], {"inspected"}, True,
                              HEAD, RUN_URL, "failure", "billing_error")
        self.assertEqual(result["session_error"], "billing_error")
        body = hj.rejection_comment(result["reason"], RUN_URL,
                                    result["session_error"])
        self.assertIn("**Action needed (maintainer).** The Claude workspace's "
                      "purchased credit balance is too low.", body)
        self.assertIn("remove `needs-human` and run the Judge again", body)

    def test_other_session_errors_are_named_not_quoted(self):
        result = hj.make_plan(ruling(), list(GREEN), [], {"inspected"}, True,
                              HEAD, RUN_URL, "failure", "authentication_failed")
        self.assertEqual(result["reason"],
                         "the think job did not succeed (failure): the Claude "
                         "session ended with `authentication_failed`")

    def test_post_command_prints_the_failed_post(self):
        import io
        from contextlib import redirect_stdout
        out = io.StringIO()
        old = dict(os.environ)
        os.environ["THINK_USAGE"] = '{"error": "server_error"}'
        try:
            with redirect_stdout(out):
                hj.main(["post", "--kind", "failed", "--run-url", RUN_URL,
                         "--think-result", "failure"])
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertIn("The Claude session ended with `server_error`.",
                      out.getvalue())


if __name__ == "__main__":
    unittest.main()
