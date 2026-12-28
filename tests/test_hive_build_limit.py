# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""The build limit, builder.max_in_flight (#169, 0028): the gate, the claim
job's second count, and the reconciler's dispatch when a slot frees."""
import argparse
import datetime as dt
import io
import json
import pathlib
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_builder as hb  # noqa: E402
import hive_inspector as hi  # noqa: E402
import hive_planner as hp  # noqa: E402
import hive_reconcile as hr  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
NOW = dt.datetime(2026, 12, 15, 12, 0, tzinfo=dt.timezone.utc)


def issue(number, *names):
    return {"number": number, "createdAt": "2026-12-14T00:00:00Z",
            "labels": [{"name": n} for n in names]}


def flight(count, start=100):
    return [issue(start + i, "in-progress") for i in range(count)]


def record_of(stdout):
    lines = [l for l in stdout.splitlines() if l.startswith(hp.RECORD_PREFIX)]
    return json.loads(lines[-1][len(hp.RECORD_PREFIX):])


class InFlight(unittest.TestCase):
    def test_each_state_from_claim_to_merge_counts(self):
        for label in ("in-progress", "rework", "in-review", "inspected"):
            with self.subTest(label=label):
                self.assertEqual(hb.in_flight([issue(3, label)]), [3])

    def test_inspected_is_the_inspectors_label(self):
        self.assertIn(hi.INSPECTED_LABEL, hb.IN_FLIGHT_LABELS)

    def test_other_states_do_not_count(self):
        issues = [issue(n, label) for n, label in enumerate(
            ("needs-triage", "triaged", "ready", "needs-human", "released",
             "bug"))]
        self.assertEqual(hb.in_flight(issues), [])

    def test_an_issue_counts_once_and_never_for_itself(self):
        issues = [issue(3, "in-review", "rework"), issue(4, "in-progress")]
        self.assertEqual(hb.in_flight(issues), [3, 4])
        self.assertEqual(hb.in_flight(issues, 4), [3])


class LimitReason(unittest.TestCase):
    def test_at_or_over_the_limit_names_the_count(self):
        self.assertEqual(hb.limit_reason(2, 2), "2 issues in flight, at the "
                         "limit of 2 (builder.max_in_flight)")
        self.assertIn("1 issue in flight", hb.limit_reason(1, 1))
        self.assertIn("3 issues in flight", hb.limit_reason(3, 2))

    def test_under_the_limit_or_without_one_is_none(self):
        self.assertIsNone(hb.limit_reason(1, 2))
        self.assertIsNone(hb.limit_reason(50, 0))


class BuilderLimit(unittest.TestCase):
    """The gate and the claim job's count, through the command line, with
    every GitHub read faked."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.output = pathlib.Path(self.tmp.name) / "gate.out"
        self.open_issues = []
        for name, value in (
                ("fetch_issue", {"number": 7, "state": "OPEN", "labels": [
                    {"name": "ready"}], "title": "t", "body": "",
                    "comments": []}),
                ("fetch_open_builder_prs", []),
                ("fetch_label_events", [("maint", "User")]),
                ("fetch_permission", "write"),
                ("fetch_history", {
                    "lastEditedAt": None, "comments": {"nodes": []},
                    "timelineItems": {"nodes": [{
                        "__typename": "LabeledEvent",
                        "createdAt": "2026-12-01T10:00:00Z",
                        "label": {"name": "ready"}, "approves": True,
                        "actor": {"__typename": "User", "login": "maint"}}]}}),
                ("has_mise_config", True)):
            patcher = mock.patch.object(hb, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for patcher in (
                mock.patch.object(hb, "fetch_open_issues",
                                  side_effect=lambda repo: self.open_issues),
                mock.patch.object(hp, "fetch_halt", return_value=None),
                mock.patch.object(hb.subprocess, "run",
                                  side_effect=AssertionError)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_main(self, argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = hb.main(argv)
        return code, out.getvalue()

    def gate(self, limit=None):
        argv = ["gate", "--repo", "o/r", "--issue", "7",
                "--output", str(self.output)]
        if limit is not None:
            argv += ["--max-in-flight", str(limit)]
        return self.run_main(argv)

    def test_at_the_limit_the_gate_skips_and_names_the_count(self):
        self.open_issues = flight(2) + [issue(7, "ready")]
        code, out = self.gate(2)
        self.assertEqual(code, 3)
        self.assertIn("mode=skip", self.output.read_text())
        reason = record_of(out)["reason"]
        self.assertEqual(reason, "2 issues in flight, at the limit of 2 "
                                 "(builder.max_in_flight)")
        # The gate only reads: `ready` stays because nothing was written.
        hb.subprocess.run.assert_not_called()

    def test_under_the_limit_the_gate_builds(self):
        self.open_issues = flight(1) + [issue(7, "ready")]
        code, _ = self.gate(2)
        self.assertEqual(code, 0)
        self.assertIn("mode=build", self.output.read_text())

    def test_without_a_limit_every_ready_issue_builds(self):
        self.open_issues = flight(50)
        for limit in (None, 0):
            with self.subTest(limit=limit):
                self.output.write_text("")
                code, _ = self.gate(limit)
                self.assertEqual(code, 0)
                self.assertIn("mode=build", self.output.read_text())
        hb.fetch_open_issues.assert_not_called()

    def test_another_reason_to_skip_is_named_first(self):
        hb.has_mise_config.return_value = False
        self.open_issues = flight(5)
        _, out = self.gate(2)
        self.assertEqual(record_of(out)["reason"],
                         "the repository has no mise.toml")

    def claim_count(self, limit):
        return self.run_main(["halt", "--repo", "o/r", "--issue", "7",
                              "--stage", "claim", "--max-in-flight",
                              str(limit)])

    def test_the_claim_jobs_count_skips_at_the_limit(self):
        # Another gate passed and claimed since this run's gate counted.
        self.open_issues = flight(2)
        code, out = self.claim_count(2)
        self.assertEqual(code, 3)
        record = record_of(out)
        self.assertEqual((record["action"], record["stage"]), ("skip", "claim"))
        self.assertIn("2 issues in flight", record["reason"])

    def test_the_claim_jobs_count_passes_under_the_limit_or_without_one(self):
        self.open_issues = flight(1)
        self.assertEqual(self.claim_count(2), (0, ""))
        self.open_issues = flight(9)
        self.assertEqual(self.claim_count(0), (0, ""))


class ClaimWorkflow(unittest.TestCase):
    """The claim job's second count is the stop switch's step: exit 3 sets
    `stopped`, which skips the label swap and the think job. Only a new
    build counts; a rework is already in flight."""

    def test_the_halt_step_counts_only_for_a_new_build(self):
        text = (ROOT / ".github/workflows/builder.yml").read_text()
        self.assertIn("LIMIT: ${{ needs.gate.outputs.mode == 'build' && "
                      "needs.gate.outputs.max-in-flight || '0' }}", text)
        halt = re.search(r"hive_builder\.py halt .*?\n.*?\n", text).group(0)
        self.assertIn('--max-in-flight "$LIMIT"', halt)
        self.assertIn("if: steps.halt.outputs.stopped != 'true'", text)
        self.assertIn("needs.claim.outputs.stopped != 'true'", text)


class ReconcilerWaits(unittest.TestCase):
    def decide(self, *names):
        setters = {n: hr.Setter("maint", True, NOW) for n in names}
        cfg = hr.Config(NOW - dt.timedelta(days=30), dt.timedelta(minutes=30),
                        dt.timedelta(hours=6))
        return hr.decide(issue(7, *names), setters, NOW, cfg)

    def test_a_ready_issue_waits(self):
        self.assertEqual(self.decide("ready").action, hr.WAIT)

    def test_a_ready_issue_that_is_stopped_or_conflicting_does_not(self):
        self.assertEqual(self.decide("ready", "needs-human").action, hr.SKIP)
        self.assertEqual(self.decide("ready", "in-progress").action, hr.FLAG)

    def slots(self, waiting, in_flight, limit, workflow="hive-builder.yml"):
        decisions = [(n, hr.Decision(hr.WAIT, "has ready")) for n in waiting]
        issues = flight(in_flight) + [issue(n, "ready") for n in waiting]
        return dict(hr.apply_build_slots(decisions, issues, limit, workflow))

    def test_a_free_slot_dispatches_the_oldest_waiting_issue(self):
        rows = self.slots([12, 5, 9], in_flight=1, limit=2)
        self.assertEqual(rows[5].action, hr.BUILD)
        self.assertEqual(rows[9].action, hr.SKIP)
        self.assertEqual(rows[12].action, hr.SKIP)
        self.assertIn("at max-in-flight (2)", rows[9].reason)

    def test_one_dispatch_per_free_slot(self):
        rows = self.slots([12, 5, 9], in_flight=0, limit=2)
        self.assertEqual([n for n, d in sorted(rows.items())
                          if d.action == hr.BUILD], [5, 9])

    def test_no_slot_free_dispatches_nothing(self):
        rows = self.slots([5], in_flight=3, limit=2)
        self.assertEqual(rows[5].action, hr.SKIP)

    def test_without_a_limit_every_waiting_issue_is_dispatched(self):
        # An issue that waited under a limit since removed is not stranded.
        rows = self.slots([12, 5], in_flight=4, limit=0)
        self.assertEqual(rows[5].action, hr.BUILD)
        self.assertEqual(rows[12].action, hr.BUILD)

    def test_without_a_limit_or_a_builder_workflow_nothing_is_dispatched(self):
        rows = self.slots([5], in_flight=0, limit=0, workflow="")
        self.assertEqual(rows[5].action, hr.SKIP)
        self.assertIn("no builder workflow", rows[5].reason)

    def test_without_a_builder_workflow_nothing_is_dispatched(self):
        rows = self.slots([5], in_flight=0, limit=2, workflow="")
        self.assertEqual(rows[5].action, hr.SKIP)
        self.assertIn("no builder workflow", rows[5].reason)

    def test_builds_have_their_own_cap_apart_from_max_dispatch(self):
        decisions = [(3, hr.Decision(hr.DISPATCH, "has needs-triage")),
                     (5, hr.Decision(hr.WAIT, "has ready"))]
        issues = [issue(3, "needs-triage"), issue(5, "ready")]
        rows = dict(hr.apply_build_slots(hr.apply_cap(decisions, 0), issues,
                                         1, "hive-builder.yml"))
        self.assertEqual(rows[3].action, hr.SKIP)
        self.assertEqual(rows[5].action, hr.BUILD)


class ReconcilerSweep(unittest.TestCase):
    """A whole sweep after an in-flight issue left flight: it dispatches the
    caller's Builder workflow for the oldest waiting issue, and only that."""

    def test_a_freed_slot_dispatches_the_builder(self):
        issues = [issue(4, "in-review"), issue(8, "ready"), issue(6, "ready"),
                  issue(10, "released")]
        calls = []

        def gh(*args):
            calls.append(args)
            return ""

        def setters(repo, iss, role_of, apps=()):
            return {n: hr.Setter("maint", True, NOW)
                    for n in hp.label_names(iss) & hp.STATE_LABELS}

        args = argparse.Namespace(
            repo="o/r", planner_workflow="hive-planner.yml", since="2026-12-01",
            max_dispatch=5, grace_minutes=30, stuck_hours=6, dry_run=False,
            trusted_apps="", summary=None, builder_workflow="hive-builder.yml",
            max_in_flight=2, standing_issue=0)
        with mock.patch.object(hr, "fetch_halt", return_value=None), \
                mock.patch.object(hr, "fetch_open_issues", return_value=issues), \
                mock.patch.object(hr, "fetch_setters", side_effect=setters), \
                mock.patch.object(hr, "gh", side_effect=gh), \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(hr.sweep(args, now=NOW), 0)
        self.assertEqual(calls, [("workflow", "run", "hive-builder.yml",
                                  "--repo", "o/r", "-f", "issue=6")])
        self.assertIn("| #6 | build | has ready; a build slot is free |",
                      out.getvalue())
        self.assertEqual(record_of(out.getvalue())["config"]["max_in_flight"],
                         2)


if __name__ == "__main__":
    unittest.main()
