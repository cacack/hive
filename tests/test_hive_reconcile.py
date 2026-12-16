# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import datetime as dt
import os
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_reconcile as hr  # noqa: E402

NOW = dt.datetime(2026, 12, 8, 12, 0, tzinfo=dt.timezone.utc)
CFG = hr.Config(since=NOW - dt.timedelta(days=30),
                grace=dt.timedelta(minutes=30),
                stuck_after=dt.timedelta(hours=6))


def ago(**kw):
    return NOW - dt.timedelta(**kw)


def issue(labels=(), created=None, number=7):
    created = created or ago(days=1)
    return {"number": number, "createdAt": created.isoformat(),
            "labels": [{"name": n} for n in labels]}


def setter(trusted=True, at=None, actor="maintainer"):
    return hr.Setter(actor=actor, trusted=trusted, at=at or ago(hours=1))


def decide(labels=(), setters=None, created=None):
    return hr.decide(issue(labels, created), setters or {}, NOW, CFG)


class DecideTest(unittest.TestCase):
    def test_agent_stop_wins(self):
        d = decide(["agent-stop", "needs-triage", "triaged"],
                   {"needs-triage": setter(), "triaged": setter()})
        self.assertEqual(d.action, hr.SKIP)

    def test_agent_stop_from_anyone_stops(self):
        d = decide(["agent-stop"], {"agent-stop": setter(trusted=False)})
        self.assertEqual(d.action, hr.SKIP)

    def test_needs_human_waits_for_a_person(self):
        d = decide(["needs-human", "needs-triage"],
                   {"needs-triage": setter(at=ago(days=2))})
        self.assertEqual(d.action, hr.SKIP)

    def test_unlabeled_before_since_is_left_alone(self):
        d = decide(created=ago(days=31))
        self.assertEqual(d.action, hr.SKIP)
        self.assertIn("since", d.reason)

    def test_unlabeled_in_grace_period_waits(self):
        d = decide(created=ago(minutes=29))
        self.assertEqual(d.action, hr.SKIP)
        self.assertIn("grace", d.reason)

    def test_unlabeled_past_grace_is_queued(self):
        d = decide(created=ago(minutes=31))
        self.assertEqual(d.action, hr.QUEUE)

    def test_non_state_labels_do_not_count(self):
        d = decide(["type:bug", "priority:low"])
        self.assertEqual(d.action, hr.QUEUE)

    def test_needs_triage_recent_is_dispatched(self):
        d = decide(["needs-triage"], {"needs-triage": setter(at=ago(hours=5))})
        self.assertEqual(d.action, hr.DISPATCH)

    def test_needs_triage_on_old_issue_is_dispatched(self):
        # A maintainer's retry works whatever the issue's age.
        d = decide(["needs-triage"], {"needs-triage": setter()},
                   created=ago(days=400))
        self.assertEqual(d.action, hr.DISPATCH)

    def test_needs_triage_too_long_is_flagged(self):
        d = decide(["needs-triage"], {"needs-triage": setter(at=ago(hours=6))})
        self.assertEqual(d.action, hr.FLAG)
        self.assertIn("waiting for the Planner", d.reason)

    def test_untrusted_needs_triage_counts_as_no_state(self):
        # From an issue template: since and grace apply as for no label.
        early = setter(trusted=False, at=ago(minutes=5))
        d = decide(["needs-triage"], {"needs-triage": early},
                   created=ago(minutes=5))
        self.assertEqual(d.action, hr.SKIP)
        old = setter(trusted=False, at=ago(days=31))
        d = decide(["needs-triage"], {"needs-triage": old},
                   created=ago(days=31))
        self.assertEqual(d.action, hr.SKIP)

    def test_untrusted_needs_triage_past_grace_is_dispatched(self):
        s = setter(trusted=False, at=ago(hours=1))
        d = decide(["needs-triage"], {"needs-triage": s}, created=ago(hours=1))
        self.assertEqual(d.action, hr.DISPATCH)

    def test_untrusted_needs_triage_still_gets_stuck(self):
        s = setter(trusted=False, at=ago(hours=7))
        d = decide(["needs-triage"], {"needs-triage": s}, created=ago(hours=7))
        self.assertEqual(d.action, hr.FLAG)

    def test_needs_triage_with_unknown_setter_uses_creation_time(self):
        d = decide(["needs-triage"], {}, created=ago(hours=1))
        self.assertEqual(d.action, hr.DISPATCH)
        d = decide(["needs-triage"], {}, created=ago(hours=7))
        self.assertEqual(d.action, hr.FLAG)

    def test_untrusted_other_state_label_is_flagged(self):
        d = decide(["ready"], {"ready": setter(trusted=False)})
        self.assertEqual(d.action, hr.FLAG)
        self.assertIn("without triage access", d.reason)

    def test_state_label_with_unknown_setter_is_untrusted(self):
        d = decide(["triaged"], {})
        self.assertEqual(d.action, hr.FLAG)

    def test_conflicting_state_labels_are_flagged(self):
        d = decide(["triaged", "ready"],
                   {"triaged": setter(), "ready": setter()})
        self.assertEqual(d.action, hr.FLAG)
        self.assertIn("conflicting", d.reason)

    def test_untrusted_needs_triage_beside_trusted_state_is_ignored(self):
        d = decide(["needs-triage", "triaged"],
                   {"needs-triage": setter(trusted=False),
                    "triaged": setter()})
        self.assertEqual(d.action, hr.SKIP)

    def test_later_state_is_not_reconciled_yet(self):
        d = decide(["triaged"], {"triaged": setter()})
        self.assertEqual(d.action, hr.SKIP)


class TrustTest(unittest.TestCase):
    def test_roles(self):
        for role in ("triage", "write", "maintain", "admin"):
            self.assertTrue(hr.role_is_trusted(role), role)
        for role in ("read", "none", "", "custom-helper"):
            self.assertFalse(hr.role_is_trusted(role), role)

    def test_actions_token_is_trusted_without_lookup(self):
        def lookup(_):
            raise AssertionError("no lookup for the Actions token")
        self.assertTrue(hr.actor_is_trusted("github-actions[bot]", lookup))

    def test_lookup_is_used_for_others(self):
        self.assertTrue(hr.actor_is_trusted("m", lambda a: "triage"))
        self.assertFalse(hr.actor_is_trusted("x", lambda a: "read"))

    def test_setters_from_timeline_use_latest_add(self):
        events = [
            {"event": "labeled", "label": {"name": "needs-triage"},
             "actor": {"login": "outsider"}, "created_at": "2026-12-08T09:00:00Z"},
            {"event": "unlabeled", "label": {"name": "needs-triage"},
             "actor": {"login": "maintainer"}, "created_at": "2026-12-08T10:00:00Z"},
            {"event": "labeled", "label": {"name": "needs-triage"},
             "actor": {"login": "maintainer"}, "created_at": "2026-12-08T11:00:00Z"},
            {"event": "commented", "actor": {"login": "outsider"},
             "created_at": "2026-12-08T11:30:00Z"},
        ]
        roles = {"maintainer": "admin", "outsider": "read"}
        got = hr.setters_from_timeline(events, {"needs-triage"}, roles.get)
        s = got["needs-triage"]
        self.assertEqual((s.actor, s.trusted), ("maintainer", True))
        self.assertEqual(s.at, ago(hours=1))

    def test_setter_without_actor_is_untrusted(self):
        events = [{"event": "labeled", "label": {"name": "triaged"},
                   "actor": None, "created_at": "2026-12-08T11:00:00Z"}]
        got = hr.setters_from_timeline(events, {"triaged"}, lambda a: "admin")
        self.assertFalse(got["triaged"].trusted)


class CapTest(unittest.TestCase):
    def test_runs_past_the_cap_wait_oldest_first(self):
        decisions = [(n, hr.Decision(hr.QUEUE, "missed")) for n in (9, 3, 5)]
        decisions.append((1, hr.Decision(hr.FLAG, "stuck")))
        capped = dict(hr.apply_cap(decisions, max_dispatch=2))
        self.assertEqual(capped[3].action, hr.QUEUE)
        self.assertEqual(capped[5].action, hr.QUEUE)
        self.assertEqual(capped[9].action, hr.SKIP)
        self.assertIn("max-dispatch", capped[9].reason)
        self.assertEqual(capped[1].action, hr.FLAG)

    def test_zero_cap_runs_nothing(self):
        decisions = [(4, hr.Decision(hr.DISPATCH, "queued"))]
        capped = dict(hr.apply_cap(decisions, max_dispatch=0))
        self.assertEqual(capped[4].action, hr.SKIP)


class RecordTest(unittest.TestCase):
    def test_sweep_record_keeps_every_decision(self):
        args = hr.argparse.Namespace(since="2026-12-07", max_dispatch=5,
                                     grace_minutes=30, stuck_hours=6,
                                     max_in_flight=0, dry_run=True)
        rows = [(3, hr.Decision(hr.SKIP, "has triaged; nothing due")),
                (4, hr.Decision(hr.QUEUE, "no state label"))]
        record = hr.sweep_record(rows, [(5, "could not read the issue (1)")],
                                 args)
        self.assertTrue(record["dry_run"])
        self.assertEqual(record["config"]["since"], "2026-12-07")
        self.assertEqual([d["issue"] for d in record["decisions"]], [3, 4])
        self.assertEqual(record["decisions"][0]["action"], hr.SKIP)
        self.assertEqual(record["errors"],
                         [{"issue": 5, "error": "could not read the issue (1)"}])

    def test_summary_counts_after_reason(self):
        rows = [(3, hr.Decision(hr.SKIP, "has triaged; nothing due"))]
        self.assertIn("- has triaged; nothing due: 1",
                      hr.summarize(rows, True, []))


class TrustedApps(unittest.TestCase):
    def test_hive_apps_are_trusted_without_a_role(self):
        no_role = lambda login: None
        self.assertTrue(hr.actor_is_trusted("cacack-hive-builder[bot]", no_role,
                                            ("cacack-hive-builder",)))
        self.assertFalse(hr.actor_is_trusted("cacack-hive-builder[bot]", no_role))
        self.assertFalse(hr.actor_is_trusted("other[bot]", no_role,
                                             ("cacack-hive-builder",)))


class Snapshots(unittest.TestCase):
    """The flag post is compared with tests/snapshots/reconciler-flag.md.
    To regenerate after an intended change, run
    UPDATE_SNAPSHOTS=1 python3 -m unittest discover -s tests -p test_hive_reconcile.py
    then review the diff of tests/snapshots/ before committing."""

    def test_flag_matches_its_snapshot(self):
        text = hr.flag_comment("waiting for the Planner since 2026-12-08 05:00 UTC")
        text = text.replace(f"v{hr.VERSION}", "vVERSION")
        path = pathlib.Path(__file__).resolve().parent / "snapshots" / "reconciler-flag.md"
        if os.environ.get("UPDATE_SNAPSHOTS"):
            path.write_text(text)
        self.assertEqual(path.read_text(), text)
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("<!-- hive:reconciler"))
        self.assertTrue(lines[1].startswith("**Reconciler: "))
        self.assertIn("**Action needed (maintainer).**", text)


if __name__ == "__main__":
    unittest.main()
