# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""The Product owner (#180, 0030): one ranked comment on a standing issue."""
import io
import json
import os
import pathlib
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import hive_planner as hp  # noqa: E402
import hive_product_owner as po  # noqa: E402

RUN_URL = "https://github.com/o/r/actions/runs/1"
APP = "hive-po[bot]"
STANDING = 50
PLANNER_ASKS = ("<!-- hive:planner v1 -->\n**Planner: proposed criteria.**\n\n"
                "**Questions for the author**\n- Split it?\n- Who owns it?\n")

def setUpModule():
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import render_stub
    render_stub.install()


def node(number, labels=("triaged",), body="", comments=(), blocked_by=()):
    return {"number": number, "title": f"issue {number}", "body": body,
            "labels": {"nodes": [{"name": n} for n in labels]},
            "comments": {"nodes": list(comments)},
            "blockedBy": {"nodes": [{"number": b, "state": "OPEN",
                                     "repository": {"nameWithOwner": "o/r"}}
                                    for b in blocked_by]}}


def reply(*issues, prs=()):
    return {"data": {"repository": {
        "nameWithOwner": "o/r",
        "issues": {"nodes": list(issues)},
        "pullRequests": {"nodes": list(prs)}}}}


BACKLOG = reply(
    node(1, ("triaged", "value:low", "effort:low")),
    node(2, ("triaged", "value:high", "effort:high")),
    node(3, ("triaged", "value:high", "effort:low")),
    node(4, ("triaged",)),
    node(5, ("triaged", "value:high", "effort:low")),
    node(STANDING, ("triaged",)),
    node(6, ("triaged", "agent-stop", "value:high")),
    node(7, ("triaged", "needs-human", "value:high")),
    node(8, ("ready", "value:high")),
    node(9, ("value:high",)),
)


def standing(labels=(), state="OPEN"):
    return {"number": STANDING, "state": state,
            "labels": [{"name": n} for n in labels]}


def entry(number, reason="Fits the roadmap.", blocker=""):
    return {"number": number, "reason": reason, "blocker": blocker}


def ranking(*entries, summary="Mark #3 ready first."):
    return {"summary": summary, "ranking": list(entries)}


ALL = ranking(entry(4), entry(1), entry(2), entry(5), entry(3))


def plan(r=ALL, data=BACKLOG, comments=(), **kw):
    return po.make_plan(r, data, kw.pop("standing", standing()), list(comments),
                        APP, RUN_URL, **kw)


def own_comment(body, login=APP):
    return {"user": {"login": login}, "body": body}


class Filter(unittest.TestCase):
    def test_only_triaged_issues_in_no_other_state(self):
        numbers = [b["issue"]["number"] for b in po.backlog(BACKLOG, STANDING)]
        self.assertEqual(sorted(numbers), [1, 2, 3, 4, 5])

    def test_standing_agent_stop_and_needs_human_never_appear(self):
        context = po.build_context(BACKLOG, STANDING, 0, ())
        numbers = {i["number"] for i in context["issues"]}
        self.assertFalse(numbers & {STANDING, 6, 7})
        for number in (STANDING, 6, 7):
            with self.subTest(number=number):
                result = plan(ranking(*ALL["ranking"], entry(number)))
                self.assertEqual(result["action"], "reject")
                self.assertIn(f"#{number} is not an issue", result["reason"])

    def test_context_is_ordered_by_labels_and_capped(self):
        context = po.build_context(BACKLOG, STANDING, 2, ("x/",))
        self.assertEqual([i["number"] for i in context["issues"]],
                         [3, 5, 2, 1, 4])
        self.assertEqual(context["max_in_flight"], 2)
        self.assertEqual(context["protected_paths"], ["x/"])
        many = reply(*(node(n) for n in range(1, po.MAX_ISSUES + 5)))
        self.assertEqual(len(po.build_context(many, 0, 0, ())["issues"]),
                         po.MAX_ISSUES)

    def test_context_leaves_out_state_labels(self):
        context = po.build_context(BACKLOG, STANDING, 0, ())
        self.assertEqual(context["issues"][0]["labels"],
                         ["effort:low", "value:high"])

    def test_known_blockers(self):
        data = reply(
            node(1, comments=[{"author": {"__typename": "Bot"},
                               "body": PLANNER_ASKS}]),
            node(2, comments=[{"author": {"__typename": "Bot"},
                               "body": PLANNER_ASKS},
                              {"author": {"__typename": "User"}, "body": "yes"}]),
            node(3, blocked_by=[1]),
            node(4, body="Blocked by #2 and blocked by #99."),
        )
        known = {i["number"]: i["known_blockers"]
                 for i in po.build_context(data, 0, 0, ())["issues"]}
        self.assertEqual(known, {1: "2 Planner questions unanswered", 2: "",
                                 3: "blocked by #1", 4: "blocked by #2"})

    def test_in_flight(self):
        data = reply(node(1), node(2, ("in-progress",)), node(3, ("rework",)))
        self.assertEqual(po.build_context(data, 0, 2, ())["in_flight"], [2, 3])


class Gate(unittest.TestCase):
    def test_no_standing_issue_named(self):
        self.assertIn("no standing issue is named", po.gate(None))

    def test_closed_or_stopped_standing_issue(self):
        self.assertIn("not open", po.gate(standing(state="CLOSED")))
        self.assertIn("agent-stop", po.gate(standing(["agent-stop"])))
        self.assertIsNone(po.gate(standing()))

    def test_plan_skips_without_a_standing_issue(self):
        result = plan(standing=None)
        self.assertEqual(result["action"], "skip")


class Rank(unittest.TestCase):
    def numbers(self, result):
        self.assertEqual(result["action"], "post", result)
        return result["ranking"]

    def test_labels_set_the_order(self):
        # value, then effort, unsized last, whatever order the model gave.
        self.assertEqual(self.numbers(plan()), [5, 3, 2, 1, 4])

    def test_the_model_breaks_ties(self):
        r = ranking(entry(3), entry(5), entry(1), entry(2), entry(4))
        self.assertEqual(self.numbers(plan(r)), [3, 5, 2, 1, 4])

    def test_blocked_issues_go_below_the_rest(self):
        r = ranking(entry(3, blocker="Waits on #2."), entry(5), entry(2),
                    entry(1), entry(4))
        self.assertEqual(self.numbers(plan(r)), [5, 2, 1, 4, 3])

    def test_known_blockers_count_even_if_the_model_misses_them(self):
        data = reply(node(1, ("triaged", "value:high"), blocked_by=[2]),
                     node(2, ("triaged", "value:low")))
        result = plan(ranking(entry(1), entry(2)), data)
        self.assertEqual(self.numbers(result), [2, 1])
        self.assertIn("2. #1: Fits the roadmap. **Blocked:** blocked by #2",
                      result["comment"])

    def test_model_blocker_never_hides_known_facts(self):
        data = reply(node(1, ("triaged", "value:high"), blocked_by=[2]),
                     node(2, ("triaged", "value:low")))
        result = plan(ranking(entry(1, blocker="Needs a design."), entry(2)),
                      data)
        self.assertIn("2. #1: Fits the roadmap. **Blocked:** blocked by #2; "
                      "Needs a design.", result["comment"])

    def blocked_line(self, blocker):
        """The rendered blocker of #1, which the script finds blocked by #2."""
        data = reply(node(1, blocked_by=[2]), node(2))
        result = plan(ranking(entry(1, blocker=blocker), entry(2)), data)
        return re.search(r"#1: .*\*\*Blocked:\*\* (.*)",
                         result["comment"]).group(1)

    def test_a_blocker_both_name_is_printed_once(self):
        for text in ("blocked by #2", "Blocked by #2.", "blocked by #2;"):
            with self.subTest(text):
                self.assertEqual(self.blocked_line(text), "blocked by #2")

    def test_the_models_fuller_text_follows_the_scripts_blocker(self):
        for text in ("blocked by #2, which changes the gate",
                     "blocked by #2 is already resolved",
                     "blocked by #21"):
            with self.subTest(text):
                self.assertEqual(self.blocked_line(text),
                                 f"blocked by #2; {text}")

    def test_only_the_repeated_clause_of_the_models_text_is_dropped(self):
        for text in ("blocked by #2; needs a design",
                     "needs a design; Blocked by #2."):
            with self.subTest(text):
                self.assertEqual(self.blocked_line(text),
                                 "blocked by #2; needs a design")

    def test_every_script_blocker_prints_once_when_the_model_repeats_one(self):
        data = reply(node(1, comments=[{"author": {"__typename": "Bot"},
                                        "body": PLANNER_ASKS}], blocked_by=[2]),
                     node(2))
        for text in ("blocked by #2", "2 planner questions unanswered."):
            with self.subTest(text):
                comment = plan(ranking(entry(1, blocker=text), entry(2)),
                               data)["comment"]
                self.assertIn("**Blocked:** 2 Planner questions unanswered; "
                              "blocked by #2\n", comment)

    def test_punctuation_is_kept_when_the_script_has_no_blocker(self):
        result = plan(ranking(entry(1, blocker="."), entry(2)),
                      reply(node(1), node(2)))
        self.assertIn("#1: Fits the roadmap. **Blocked:** .\n",
                      result["comment"])

    def test_an_issue_the_model_leaves_out_is_still_listed(self):
        # #5 (value:high) is missing; it lands in its label group, after the
        # tie the model did rank, with the frame's reason.
        result = plan(ranking(entry(4), entry(1), entry(2), entry(3)))
        self.assertEqual(self.numbers(result), [3, 5, 2, 1, 4])
        self.assertIn(f"2. #5: {po.UNRANKED}", result["comment"])
        self.assertIn("5 triaged issues, ranked", result["comment"])

    def test_comment_lists_each_issue_with_reason_and_blocker(self):
        r = ranking(entry(3, "Small and wanted."), entry(5),
                    entry(2, blocker="Waits on #1."), entry(1), entry(4))
        comment = plan(r)["comment"]
        lines = [l for l in comment.splitlines() if re.match(r"\d+\. ", l)]
        self.assertEqual(lines[0], "1. #3: Small and wanted.")
        self.assertEqual(lines[-1], "5. #2: Fits the roadmap. **Blocked:** "
                                    "Waits on #1.")
        self.assertEqual(po.ranked_numbers(comment), [3, 5, 1, 4, 2])

    def test_build_limit_is_named(self):
        data = reply(*BACKLOG["data"]["repository"]["issues"]["nodes"],
                     node(20, ("in-progress",)), node(21, ("in-review",)))
        comment = plan(data=data, max_in_flight=2)["comment"]
        self.assertIn("2 issues in flight, at the limit of 2", comment)
        self.assertNotIn("in flight", plan(max_in_flight=3)["comment"])


class Validate(unittest.TestCase):
    def assertRejected(self, r, why):
        result = plan(r)
        self.assertEqual(result["action"], "reject", result)
        self.assertIn(why, result["reason"])

    def test_accepts_a_clean_ranking(self):
        self.assertEqual(plan()["action"], "post")

    def test_rejects_malformed(self):
        self.assertRejected(None, "not an object")
        self.assertRejected({"ranking": []}, "missing or unexpected")
        self.assertRejected(ranking(), "empty")
        self.assertRejected(ranking({"number": 3, "reason": "r"}), "malformed")
        self.assertRejected(ranking(entry(True)), "not an integer")
        self.assertRejected(ranking(entry(3), entry(3)), "ranked twice")
        self.assertRejected(ranking(entry(99)), "#99 is not an issue")
        # Leaving issues out is accepted (the frame lists them); naming an
        # issue outside the context is not, even alongside a partial list.
        self.assertEqual(plan(ranking(entry(3)))["action"], "post")
        self.assertRejected(ranking(entry(3), entry(99)), "#99 is not an issue")
        self.assertRejected(ranking(*[entry(3)] * (po.MAX_ISSUES + 1)),
                            "too many")

    def test_rejects_unsafe_text(self):
        self.assertRejected(ranking(entry(3, "see @someone")), "@-mention")
        self.assertRejected(ranking(entry(3, "a\nb")), "line break")
        self.assertRejected(ranking(entry(3, blocker="https://x.y")), "link")
        # Reason and blocker share a line, so a code span earns no exemption.
        self.assertRejected(ranking(entry(3, "`<b>`")), "HTML")
        self.assertEqual(plan(ranking(entry(3), summary="Keep `<b>` out."))
                         ["action"], "post")

    def test_failed_think_job_posts_nothing(self):
        self.assertEqual(plan(think_result="failure")["action"], "reject")

    def test_schema_and_check_agree(self):
        schema = json.loads((ROOT / "schemas/product-owner.schema.json")
                            .read_text())
        props = schema["properties"]
        self.assertEqual(props["ranking"]["maxItems"], po.MAX_ISSUES)
        self.assertEqual(props["summary"]["maxLength"], po.MAX_LEN["summary"])
        item = props["ranking"]["items"]["properties"]
        for key in ("reason", "blocker"):
            self.assertEqual(item[key]["maxLength"], po.MAX_LEN[key])


class Unchanged(unittest.TestCase):
    def test_same_issues_same_order_posts_nothing(self):
        first = plan()
        again = plan(comments=[own_comment(first["comment"])])
        self.assertEqual(again["action"], "skip")
        self.assertIn("same order", again["reason"])

    def test_reasons_are_ignored(self):
        first = plan()
        r = ranking(*(entry(e["number"], "Other words.") for e in ALL["ranking"]),
                    summary="Different.")
        self.assertEqual(plan(r, comments=[own_comment(first["comment"])])
                         ["action"], "skip")

    def test_a_new_order_posts(self):
        r = ranking(entry(4), entry(1), entry(2), entry(3), entry(5))
        first = plan(r)
        self.assertEqual(plan(comments=[own_comment(first["comment"])])
                         ["action"], "post")

    def test_only_the_apps_latest_comment_counts(self):
        same = plan()["comment"]
        older = plan(ranking(entry(3), entry(5)))["comment"]
        # Someone else's copy of the same ranking doesn't count.
        self.assertEqual(plan(comments=[own_comment(same, "someone")])
                         ["action"], "post")
        # The latest of the App's own comments is the one compared.
        self.assertEqual(plan(comments=[own_comment(same), own_comment(older)])
                         ["action"], "post")
        self.assertEqual(plan(comments=[own_comment(older), own_comment(same),
                                        own_comment("thanks", "maintainer")])
                         ["action"], "skip")

    def test_no_earlier_comment_posts(self):
        self.assertEqual(plan()["action"], "post")


class Apply(unittest.TestCase):
    """The act job's only write is one comment on the standing issue."""

    def test_post_is_one_comment_on_the_standing_issue(self):
        result = plan()
        with mock.patch("subprocess.run") as run, redirect_stdout(io.StringIO()):
            self.assertEqual(po.apply_plan(result, "o/r"), 0)
        self.assertEqual(run.call_count, 1)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[:4], ["gh", "issue", "comment", str(STANDING)])
        self.assertNotIn("--add-label", cmd)
        self.assertEqual(run.call_args.kwargs["input"], result["comment"])

    def test_skip_and_reject_write_nothing(self):
        with mock.patch("subprocess.run", side_effect=AssertionError), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(po.apply_plan({"action": "skip", "reason": "x"},
                                           "o/r"), 0)
            self.assertEqual(po.apply_plan({"action": "reject",
                                            "reason": "x"}, "o/r"), 1)

    def test_main_apply_writes_only_the_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "plan.json"
            path.write_text(json.dumps(plan()))
            with mock.patch("subprocess.run") as run, \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(po.main(["apply", "--repo", "o/r",
                                          "--plan", str(path)]), 0)
        self.assertEqual([c.args[0][:3] for c in run.call_args_list],
                         [["gh", "issue", "comment"]])


class Main(unittest.TestCase):
    def run_main(self, argv, env=None):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.dict(os.environ, env or {}):
            code = po.main(argv)
        return code, out.getvalue()

    def test_gate_skips_without_a_standing_issue(self):
        with mock.patch.object(hp, "fetch_halt", return_value=None), \
                mock.patch.object(hp, "gh_json", side_effect=AssertionError):
            code, out = self.run_main(["gate", "--repo", "o/r"])
        self.assertEqual(code, 3)
        self.assertIn("skip: no standing issue is named", out)

    def test_context_skips_with_nothing_to_rank(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(hp, "fetch_halt", return_value=None), \
                mock.patch.object(po, "fetch_standing", return_value=standing()), \
                mock.patch.object(po, "fetch_backlog", return_value=reply(node(9, ()))):
            code, out = self.run_main(["context", "--repo", "o/r",
                                       "--standing-issue", str(STANDING),
                                       "--out", f"{tmp}/c.json"])
        self.assertEqual(code, 3)
        self.assertIn("no triaged issues to rank", out)

    def test_plan_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(hp, "fetch_halt", return_value=None), \
                mock.patch.object(po, "fetch_standing", return_value=standing()), \
                mock.patch.object(po, "fetch_backlog", return_value=BACKLOG), \
                mock.patch.object(po, "fetch_comments", return_value=[]):
            code, _ = self.run_main(
                ["plan", "--repo", "o/r", "--standing-issue", str(STANDING),
                 "--app-login", APP, "--run-url", RUN_URL,
                 "--out", f"{tmp}/plan.json"],
                {"RANKING": json.dumps(ALL)})
            result = json.loads(pathlib.Path(f"{tmp}/plan.json").read_text())
        self.assertEqual(code, 0)
        self.assertEqual((result["action"], result["issue"]), ("post", STANDING))


class PlannerAndReconcilerLeaveTheStandingIssueAlone(unittest.TestCase):
    def test_planner_gate(self):
        issue = {"number": STANDING, "state": "OPEN", "labels": []}
        self.assertEqual(hp.gate(issue, STANDING),
                         "issue is the Product owner's standing issue")
        self.assertIsNone(hp.gate(issue))
        self.assertIsNone(hp.gate(issue, STANDING + 1))

    def test_planner_plan_skips_it(self):
        issue = {"number": STANDING, "title": "t", "body": "", "state": "OPEN",
                 "labels": [{"name": "needs-triage"}], "comments": []}
        result = hp.make_plan({}, issue, [{"name": "triaged"}], [], RUN_URL,
                              standing_issue=STANDING)
        self.assertEqual(result["action"], "skip")

    def test_reconciler_skips_it(self):
        import datetime as dt
        import hive_reconcile as hr
        now = dt.datetime(2026, 12, 8, tzinfo=dt.timezone.utc)
        issue = {"number": STANDING, "createdAt": "2026-12-01T00:00:00Z",
                 "labels": []}
        cfg = hr.Config(since=now - dt.timedelta(days=30),
                        grace=dt.timedelta(minutes=30),
                        stuck_after=dt.timedelta(hours=6))
        self.assertEqual(hr.decide(issue, {}, now, cfg).action, hr.QUEUE)
        cfg = cfg._replace(standing_issue=STANDING)
        self.assertEqual(hr.decide(issue, {}, now, cfg),
                         hr.Decision(hr.SKIP, "the Product owner's standing issue"))

    def test_the_reconciler_workflow_names_it(self):
        workflow = (ROOT / ".github/workflows/reconciler.yml").read_text()
        self.assertIn('--standing-issue "$STANDING_ISSUE"', workflow)
        self.assertIn(
            "STANDING_ISSUE: ${{ steps.policy.outputs.standing-issue }}",
            workflow)


class Schedule(unittest.TestCase):
    """0030: the role runs once a day at most."""

    def test_the_documented_schedule_is_at_most_daily(self):
        """Adopters copy USAGE's caller, so its cron is checked."""
        usage = (ROOT / "USAGE.md").read_text()
        example = re.search(r"^name: Hive Product owner$.*?^```$", usage,
                            re.M | re.S)
        self.assertIsNotNone(example)
        crons = re.findall(r"cron:\s*['\"]([^'\"]+)['\"]", example.group(0))
        self.assertEqual(len(crons), 1)
        minute, hour = crons[0].split()[:2]
        self.assertTrue(minute.isdigit() and hour.isdigit(), crons[0])

    def test_the_reusable_workflow_holds_no_schedule(self):
        """The caller holds the schedule; the reusable workflow has none."""
        workflow = ROOT / ".github/workflows/product-owner.yml"
        self.assertTrue(workflow.exists())
        self.assertNotIn("cron:", workflow.read_text())


SNAPSHOTS = ROOT / "tests" / "snapshots"


def product_owner_posts():
    r = ranking(entry(3, "Small, wanted, and unblocks #2."),
                entry(5, "Same size as #3; less urgent."),
                entry(2, "High value but large.", "Waits on an answer in #2."),
                entry(1), entry(4, "Unsized; size it before building."))
    posts = {"product-owner-ranking": plan(r)["comment"]}
    return {k: v.replace(f"v{hp.VERSION}", "vVERSION") for k, v in posts.items()}


class Snapshots(unittest.TestCase):
    """Each post type's rendered text is compared with tests/snapshots/NAME.md.

    To regenerate after an intended change, run:

        UPDATE_SNAPSHOTS=1 python3 -m unittest discover -s tests -p test_hive_product_owner.py

    then review the diff of tests/snapshots/ before committing."""

    def test_posts_match_their_snapshots(self):
        for name, text in product_owner_posts().items():
            path = SNAPSHOTS / f"{name}.md"
            with self.subTest(post=name):
                if os.environ.get("UPDATE_SNAPSHOTS"):
                    path.write_text(text)
                self.assertEqual(path.read_text(), text)

    def test_headline_is_the_first_visible_line(self):
        for text in product_owner_posts().values():
            lines = text.splitlines()
            self.assertTrue(lines[0].startswith("<!-- hive:product-owner"))
            self.assertTrue(lines[1].startswith("**Product owner: "))


if __name__ == "__main__":
    unittest.main()
