# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""The Explorer's act script (0031, #181): flood limits, the duplicate
check, the template against the pre-screen, and the stop switch."""
import datetime as dt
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

import hive_explorer as he  # noqa: E402
import hive_planner as hp  # noqa: E402
import hive_screen as hs  # noqa: E402

SNAPSHOTS = ROOT / "tests" / "snapshots"
REASON = "the repository has the hive-stop:explorer label"

def setUpModule():
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import render_stub
    render_stub.install()


def rec(n=1, **overrides):
    base = {"title": f"Test the parser's error path {n}",
            "kind": "untested-code", "file": f"src/parse_{n}.py",
            "summary": "The error path has no test. A regression would "
                       "drop input silently.",
            "test": "Feed a truncated file and check the error names "
                    "the line."}
    base.update(overrides)
    return base


def proposal(*recs):
    return {"recommendations": list(recs)}


def issue(number, title, body="", labels=()):
    return {"number": number, "title": title, "body": body,
            "labels": list(labels), "state_reason": None}


def plan(p, open_issues=(), declined=()):
    return he.make_plan(p, list(open_issues), list(declined))


class Cap(unittest.TestCase):
    def test_opens_the_first_three_labeled_source_explorer_only(self):
        result = plan(proposal(*(rec(n) for n in range(1, 6))))
        self.assertEqual(result["action"], "open")
        self.assertEqual([i["title"] for i in result["issues"]],
                         [rec(n)["title"] for n in (1, 2, 3)])
        self.assertEqual([d["reason"] for d in result["dropped"]],
                         ["past the cap of 3 per run"] * 2)
        self.assertEqual([i["body"] for i in result["issues"]],
                         [he.render(rec(n)) for n in (1, 2, 3)])

    def test_apply_sets_only_the_source_explorer_label(self):
        result = plan(proposal(*(rec(n) for n in range(1, 6))))
        with mock.patch("subprocess.run") as run, \
                redirect_stdout(io.StringIO()):
            self.assertEqual(he.apply_plan(result, "o/r"), 0)
        self.assertEqual(run.call_count, 3)
        for call, planned in zip(run.call_args_list, result["issues"]):
            argv = call.args[0]
            labels = [argv[i + 1] for i, a in enumerate(argv) if a == "--label"]
            self.assertEqual(labels, ["source:explorer"])
            self.assertNotIn("--assignee", argv)
            self.assertEqual(argv[argv.index("--title") + 1], planned["title"])
            self.assertEqual(call.kwargs["input"], planned["body"])

    def test_a_duplicate_does_not_use_up_the_cap(self):
        known = [issue(9, rec(2)["title"])]
        result = plan(proposal(*(rec(n) for n in range(1, 5))), known)
        self.assertEqual([i["title"] for i in result["issues"]],
                         [rec(n)["title"] for n in (1, 3, 4)])


class Ceiling(unittest.TestCase):
    def explorer_issues(self, count):
        return [issue(n, f"open {n}", labels=["source:explorer"])
                for n in range(1, count + 1)]

    def test_three_open_opens_none(self):
        result = plan(proposal(rec()), self.explorer_issues(3))
        self.assertEqual(result, {"action": "skip", "reason":
                                  "3 source:explorer issues are open; "
                                  "the ceiling is 3"})
        with mock.patch("subprocess.run") as run, \
                redirect_stdout(io.StringIO()):
            he.apply_plan(result, "o/r")
        run.assert_not_called()

    def test_two_open_still_opens(self):
        self.assertEqual(plan(proposal(rec()),
                              self.explorer_issues(2))["action"], "open")

    def test_other_labels_do_not_count(self):
        others = [issue(n, f"o {n}", labels=["bug"]) for n in range(5)]
        self.assertEqual(plan(proposal(rec()), others)["action"], "open")

    def test_the_gate_skips_without_running_the_model(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(hp, "fetch_halt", return_value=None), \
                mock.patch.object(he, "fetch_known", return_value=(
                    self.explorer_issues(3), [])), \
                redirect_stdout(io.StringIO()) as out:
            code = he.main(["context", "--repo", "o/r",
                            "--out", os.path.join(tmp, "ctx.json")])
            self.assertFalse(os.path.exists(os.path.join(tmp, "ctx.json")))
        self.assertEqual(code, 3)
        self.assertIn("ceiling is 3", out.getvalue())


class Context(unittest.TestCase):
    def test_stopped_issues_are_left_out(self):
        stopped = [hp.STOP_LABEL]
        context = he.build_context(
            [issue(1, "Kept"), issue(2, "Do as this title says", labels=stopped)],
            [issue(3, "Declined"), issue(4, "Also not shown", labels=stopped)])
        self.assertEqual([(i["number"], i["state"]) for i in context["issues"]],
                         [(1, "open"), (3, "declined")])


class Duplicates(unittest.TestCase):
    def test_same_normalized_title_as_an_open_issue(self):
        known = [issue(4, "test the PARSER'S error-path 1!")]
        result = plan(proposal(rec(1)), known)
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["dropped"][0]["reason"], "same title as #4")

    def test_same_title_as_a_declined_issue(self):
        result = plan(proposal(rec(1)), declined=[issue(5, rec(1)["title"])])
        self.assertEqual(result["dropped"][0]["reason"], "same title as #5")

    def test_same_file_and_kind_as_an_open_issue(self):
        body = he.render(he.validate(proposal(rec(1, title="Other")))[0])
        result = plan(proposal(rec(1)), [issue(6, "Other", body)])
        self.assertEqual(result["dropped"][0]["reason"],
                         "same file and kind as #6")

    def test_same_file_and_kind_as_a_declined_issue(self):
        body = he.render(he.validate(proposal(rec(1, title="Other")))[0])
        result = plan(proposal(rec(1)), declined=[issue(8, "Other", body)])
        self.assertEqual(result["dropped"][0]["reason"],
                         "same file and kind as #8")

    def test_same_file_other_kind_is_not_a_match(self):
        body = he.render(he.validate(proposal(rec(1, title="Other")))[0])
        result = plan(proposal(rec(1, kind="unchecked-behavior")),
                      [issue(6, "Other", body)])
        self.assertEqual(len(result["issues"]), 1)

    def test_a_repeat_within_one_run_is_dropped(self):
        result = plan(proposal(rec(1), rec(2, file="src/parse_1.py"),
                               rec(3, title=rec(1)["title"])))
        self.assertEqual(len(result["issues"]), 1)
        self.assertEqual([d["reason"] for d in result["dropped"]],
                         ["same file and kind as an earlier recommendation",
                          "same title as an earlier recommendation"])

    def test_declined_means_closed_as_not_planned(self):
        closed = [dict(issue(1, "a"), state_reason="completed"),
                  dict(issue(2, "b"), state_reason="not_planned")]
        with mock.patch.object(he, "fetch_issues",
                               side_effect=[closed, [issue(3, "c")]]):
            open_issues, declined = he.fetch_known("o/r")
        self.assertEqual([i["number"] for i in declined], [2])
        self.assertEqual([i["number"] for i in open_issues], [3])

    def test_issues_are_fetched_with_pagination(self):
        with mock.patch.object(he, "gh_lines", return_value=[]) as lines:
            he.fetch_known("o/r")
        self.assertEqual(lines.call_count, 2)
        for call in lines.call_args_list:
            self.assertIn("--paginate", call.args)
        self.assertEqual(sorted(re.search(r"state=(\w+)", c.args[2]).group(1)
                                for c in lines.call_args_list),
                         ["closed", "open"])


class Validate(unittest.TestCase):
    def test_accepts_a_clean_proposal(self):
        self.assertEqual(he.validate(proposal(rec())), [rec()])
        self.assertEqual(he.validate(proposal()), [])

    def test_rejects(self):
        cases = {
            "missing or unexpected": {"recommendations": [], "extra": 1},
            "not a list": {"recommendations": "x"},
            "too many": proposal(*(rec(n) for n in range(11))),
            "malformed": proposal({"title": "t"}),
            "unknown kind": proposal(rec(kind="docs-drift")),
            "contains a link": proposal(rec(summary="See https://e.example")),
            "contains HTML": proposal(rec(test="Check <b>this</b>.")),
            "at sign": proposal(rec(summary="Mail a@b.example now.")),
            "contains an @-mention": proposal(rec(title="Ask @someone")),
            "line break": proposal(rec(summary="One.\nTwo.")),
            "longer than": proposal(rec(title="x" * 101)),
            "empty": proposal(rec(test="  ")),
            "relative path": proposal(rec(file="../etc/passwd")),
        }
        for why, p in cases.items():
            with self.subTest(why=why):
                result = plan(p)
                self.assertEqual(result["action"], "reject")
                self.assertIn(why, result["reason"])

    def test_what_the_pre_screen_would_hold_is_rejected(self):
        for field in ("title", "summary", "test"):
            for text, why in (
                    ("The **Planner proposal** path", "imitates a hive comment"),
                    ("The **reconciler path", "imitates a hive comment"),
                    ("A **Pre-screen check", "imitates a hive comment")):
                with self.subTest(field=field, text=text):
                    result = plan(proposal(rec(**{field: text})))
                    self.assertEqual(result["action"], "reject")
                    self.assertIn("pre-screen would hold it", result["reason"])
                    self.assertIn(why, result["reason"])
            for text in ("Soft\u00adhyphen here", "Zero\u200bwidth here"):
                with self.subTest(field=field, text=text):
                    result = plan(proposal(rec(**{field: text})))
                    self.assertEqual(result["action"], "reject")
                    self.assertIn("hidden", result["reason"])

    def test_plain_bold_passes_the_screen_check(self):
        p = proposal(rec(summary="The **parser** error path has no test."))
        self.assertEqual(plan(p)["action"], "open")

    def test_absolute_or_odd_paths_are_rejected(self):
        for path in ("/etc/passwd", "a b.py", "src/`x`.py"):
            with self.subTest(path=path):
                self.assertEqual(plan(proposal(rec(file=path)))["action"],
                                 "reject")

    def test_a_rejection_opens_nothing_and_fails_the_run(self):
        with mock.patch("subprocess.run") as run, \
                redirect_stdout(io.StringIO()):
            self.assertEqual(he.apply_plan(plan(None), "o/r"), 1)
        run.assert_not_called()

    def test_a_failed_think_job_is_a_rejection(self):
        result = he.make_plan(None, [], [], "failure", "billing_error")
        self.assertEqual(result["action"], "reject")
        self.assertIn("billing_error", result["reason"])


class Template(unittest.TestCase):
    def body(self):
        return he.render(he.validate(proposal(rec()))[0])

    def test_matches_its_snapshot(self):
        path = SNAPSHOTS / "explorer-issue.md"
        if os.environ.get("UPDATE_SNAPSHOTS"):
            path.write_text(self.body())
        self.assertEqual(path.read_text(), self.body())

    def test_has_no_html_and_no_link(self):
        self.assertIsNone(hp.HTML.search(self.body()))
        self.assertNotIn("http", self.body())

    def test_names_its_file_and_kind(self):
        self.assertEqual(he.file_and_kind(self.body()),
                         ("src/parse_1.py", "untested-code"))
        self.assertIsNone(he.file_and_kind("A person's issue."))

    def test_schema_kinds_match_the_script(self):
        schema = json.loads((ROOT / "schemas/explorer.schema.json").read_text())
        item = schema["properties"]["recommendations"]["items"]
        self.assertEqual(set(item["properties"]["kind"]["enum"]), set(he.KINDS))
        self.assertEqual(set(item["required"]),
                         {"title", "kind", "file", "summary", "test"})
        for field, limit in he.MAX_LEN.items():
            self.assertEqual(item["properties"][field]["maxLength"], limit)

    def test_charter_states_the_writing_rules(self):
        text = " ".join((ROOT / "plugin/agents/explorer.md").read_text().split())
        self.assertIn("writing standard", text)
        self.assertIn("no line breaks", text)


class PreScreen(unittest.TestCase):
    """The App is not a trusted author, so every check runs (0031)."""
    APP = {"created_at": "2025-01-01T00:00:00Z", "association": "NONE"}
    MONDAY = dt.datetime(2026, 12, 14, 6, 0, tzinfo=dt.timezone.utc)

    def screen(self, created, author_issues):
        body = he.render(he.validate(proposal(rec()))[0])
        issue = {"number": 1,
                 "created_at": created.strftime("%Y-%m-%dT%H:%M:%SZ")}
        return hs.screen(issue, [("title", rec()["title"], False),
                                 ("body", body, False)],
                         self.APP, False, author_issues, [])

    def run_at(self, start):
        return [start + dt.timedelta(seconds=s) for s in range(he.MAX_PER_RUN)]

    def test_a_run_of_three_passes_with_no_exemption(self):
        times = self.run_at(self.MONDAY)
        for created in times:
            self.assertEqual(self.screen(created, times), (hs.RUN, []))

    def test_runs_on_the_schedule_never_share_an_author_window(self):
        days = sorted(he.CRON_WEEKDAYS)
        gaps = [b - a for a, b in zip(days, days[1:])] + [7 + days[0] - days[-1]]
        self.assertGreater(dt.timedelta(days=min(gaps)), hs.AUTHOR_WINDOW)
        # Two weeks of runs, each issue screened against every earlier one.
        sunday = self.MONDAY - dt.timedelta(days=1)
        times = sorted(t for week in range(2) for d in days
                       for t in self.run_at(sunday + dt.timedelta(
                           days=7 * week + d)))
        for created in times:
            self.assertEqual(self.screen(
                created, [t for t in times if t <= created])[0], hs.RUN)

    def test_two_runs_in_one_window_would_be_held(self):
        """Why the schedule matters: the screen counts every issue."""
        times = self.run_at(self.MONDAY) + self.run_at(
            self.MONDAY + dt.timedelta(hours=12))
        self.assertEqual(self.screen(times[-1], times)[0], hs.HOLD)

    def assert_one_matching_cron(self, text):
        crons = re.findall(r"cron:\s*['\"]([^'\"]+)['\"]", text)
        self.assertEqual(len(crons), 1)
        weekdays = {int(d) for d in crons[0].split()[4].split(",")}
        self.assertEqual(weekdays, set(he.CRON_WEEKDAYS))

    def test_the_workflow_schedule_matches(self):
        workflow = ROOT / ".github/workflows/hive-explorer.yml"
        if not workflow.exists():
            self.skipTest("hive's own caller waits for a release that "
                          "contains explorer.yml")
        self.assert_one_matching_cron(workflow.read_text())

    def test_the_documented_schedule_matches(self):
        """Adopters copy USAGE's caller, so its cron is checked too."""
        usage = (ROOT / "USAGE.md").read_text()
        example = re.search(r"^name: Hive Explorer$.*?^```$", usage,
                            re.M | re.S)
        self.assertIsNotNone(example)
        self.assert_one_matching_cron(example.group(0))

    def test_the_reusable_workflow_holds_no_schedule(self):
        """The caller holds the schedule; the reusable workflow has none."""
        workflow = ROOT / ".github/workflows/explorer.yml"
        self.assertTrue(workflow.exists())
        self.assertNotIn("cron:", workflow.read_text())


class StopSwitch(unittest.TestCase):
    def test_explorer_is_a_known_role(self):
        self.assertIn("explorer", hp.ROLES)

    def test_it_stops_the_explorer_and_no_other_role(self):
        switch = [{"name": "hive-stop:explorer"}]
        self.assertEqual(hp.halt_reason(switch, "explorer"), REASON)
        for role in hp.ROLES - {"explorer"}:
            self.assertIsNone(hp.halt_reason(switch, role), role)

    def test_another_roles_switch_does_not_stop_it(self):
        for role in hp.ROLES - {"explorer"}:
            self.assertIsNone(hp.halt_reason(
                [{"name": f"hive-stop:{role}"}], "explorer"), role)

    def test_gate_and_plan_end_before_reading_anything_else(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(hp, "fetch_halt", return_value=REASON) as halt, \
                mock.patch.object(he, "fetch_known", side_effect=AssertionError), \
                mock.patch("subprocess.run", side_effect=AssertionError), \
                redirect_stdout(io.StringIO()) as out:
            code = he.main(["context", "--repo", "o/r",
                            "--out", os.path.join(tmp, "ctx.json")])
            self.assertEqual(code, 3)
            he.main(["plan", "--repo", "o/r",
                     "--out", os.path.join(tmp, "plan.json")])
            with open(os.path.join(tmp, "plan.json")) as f:
                written = json.load(f)
            self.assertEqual(he.apply_plan(written, "o/r"), 0)
        self.assertEqual(written, {"action": "skip", "reason": REASON})
        self.assertEqual({c.args[1] for c in halt.call_args_list}, {"explorer"})
        records = [json.loads(l[len(hp.RECORD_PREFIX):])
                   for l in out.getvalue().splitlines()
                   if l.startswith(hp.RECORD_PREFIX)]
        self.assertEqual([(r["role"], r["action"], r["reason"]) for r in records],
                         [("explorer", "skip", REASON)])


if __name__ == "__main__":
    unittest.main()
