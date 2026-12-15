# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""The hive board's columns (tools/board_model.py)."""
import datetime as dt
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))

import board_model as bm  # noqa: E402


def labels(*names):
    return {"nodes": [{"name": n} for n in names]}


def issue(number, *names):
    return {"number": number, "title": f"issue {number}",
            "url": f"https://github.com/o/r/issues/{number}",
            "labels": labels(*names)}


def reply(issues, prs=(), repo_labels=(), done=()):
    return {"data": {
        "repository": {
            "issues": {"nodes": list(issues)},
            "pullRequests": {"nodes": list(prs)},
            "labels": labels(*repo_labels)},
        "search": {"nodes": list(done)}}}


def where(board):
    return {c.number: (c.column, c.tone) for c in board.cards}


class Columns(unittest.TestCase):
    def test_each_state_label_has_a_column(self):
        board = bm.classify(reply([
            issue(1, "triaged"), issue(2, "ready"), issue(3, "in-progress"),
            issue(4, "rework"), issue(5, "in-review"), issue(6, "inspected")]))
        self.assertEqual(where(board), {
            2: (bm.TODO, None), 3: (bm.DOING, None), 4: (bm.DOING, None),
            5: (bm.VERIFY, None), 6: (bm.VERIFY, None)})
        self.assertEqual(board.in_flight, 5)

    def test_a_later_state_outranks_a_leftover_earlier_one(self):
        board = bm.classify(reply([issue(1, "ready", "in-review")]))
        self.assertEqual(where(board), {1: (bm.VERIFY, None)})

    def test_only_completed_issues_are_done(self):
        board = bm.classify(reply([], done=[
            {"number": 8, "title": "t", "url": "u", "stateReason": "COMPLETED"},
            {"number": 9, "title": "t", "url": "u", "stateReason": "NOT_PLANNED"},
            {}]))
        self.assertEqual(where(board), {8: (bm.DONE, None)})

    def test_done_looks_back_a_day(self):
        now = dt.datetime(2026, 12, 15, 12, tzinfo=dt.timezone.utc)
        self.assertEqual(bm.since_query("o/r", now),
                         "repo:o/r is:issue is:closed closed:>2026-12-14T12:00:00Z")


class Tones(unittest.TestCase):
    def test_needs_human_without_a_state_is_held_for_you(self):
        board = bm.classify(reply([issue(1, "triaged", "needs-human")]))
        self.assertEqual(where(board), {1: (bm.HELD, bm.YOU)})
        self.assertEqual(board.in_flight, 0)

    def test_a_human_merge_pull_request_is_yours_once_inspected(self):
        pr = {"labels": labels("human-merge"),
              "closingIssuesReferences": {"nodes": [{"number": 1}, {"number": 2}]}}
        board = bm.classify(reply([issue(1, "inspected"), issue(2, "in-review")],
                                  prs=[pr]))
        self.assertEqual(where(board), {1: (bm.VERIFY, bm.YOU),
                                        2: (bm.VERIFY, None)})

    def test_a_held_issue_is_not_waiting_on_a_merge(self):
        pr = {"labels": labels("human-merge"),
              "closingIssuesReferences": {"nodes": [{"number": 1}]}}
        board = bm.classify(reply([issue(1, "inspected", "needs-human")],
                                  prs=[pr]))
        self.assertEqual([(c.tone, c.note) for c in board.cards],
                         [(bm.YOU, "judge · needs-human")])

    def test_agent_stop_is_red(self):
        board = bm.classify(reply([issue(1, "ready", "agent-stop")]))
        self.assertEqual(where(board), {1: (bm.TODO, bm.STOP)})

    def test_the_switch_reddens_only_the_stopped_roles_cards(self):
        # The label search is fuzzy: it returns lookalikes the switch ignores.
        board = bm.classify(reply(
            [issue(1, "ready"), issue(2, "inspected", "needs-human")],
            repo_labels=["agent-stop", "Hive-Stop:Judge"]))
        self.assertEqual(board.stops, ["Hive-Stop:Judge"])
        self.assertEqual(where(board), {1: (bm.TODO, None),
                                        2: (bm.VERIFY, bm.STOP)})


if __name__ == "__main__":
    unittest.main()
