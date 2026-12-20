# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""The hive board's columns (plugins/beekeeper/board/board_model.py)."""
import datetime as dt
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "plugins/beekeeper/board"))

import board_model as bm  # noqa: E402


def labels(*names):
    return {"nodes": [{"name": n} for n in names]}


def issue(number, *names):
    return {"number": number, "title": f"issue {number}",
            "url": f"https://github.com/o/r/issues/{number}",
            "labels": labels(*names), "comments": {"nodes": []}}


def reply(issues, prs=(), repo_labels=(), done=(), merged=()):
    return {"data": {
        "repository": {
            "nameWithOwner": "o/r",
            "issues": {"nodes": list(issues)},
            "pullRequests": {"nodes": list(prs)},
            "merged": {"nodes": [{"body": b} for b in merged]},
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
            1: (bm.GROOMED, None),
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


def planner(*questions):
    body = "<!-- hive:planner v1 -->\n**Planner proposal**\n\n**Summary.** s"
    if questions:
        body += "\n\n**Questions for the author**\n" + "\n".join(
            f"- {q}" for q in questions)
    return {"author": {"__typename": "Bot"}, "body": body}


def person(body="answer"):
    return {"author": {"__typename": "User"}, "body": body}


def with_comments(item, *comments):
    return {**item, "comments": {"nodes": list(comments)}}


class ProductOwner(unittest.TestCase):
    def test_intake_columns(self):
        board = bm.classify(reply([
            with_comments(issue(1)),
            with_comments(issue(2, "needs-triage")),
            with_comments(issue(3, "triaged"), planner("a?", "b?")),
            with_comments(issue(4, "triaged"), planner("a?"), person()),
            with_comments(issue(5, "triaged"), planner()),
        ]))
        self.assertEqual(where(board), {
            1: (bm.NEW, None), 2: (bm.NEW, None), 3: (bm.QUESTIONS, None),
            4: (bm.GROOMED, None), 5: (bm.GROOMED, None)})
        self.assertEqual(board.column(bm.QUESTIONS)[0].note, "2 unanswered")

    def test_a_newer_proposal_asks_again(self):
        board = bm.classify(reply([with_comments(
            issue(1, "triaged"), planner("a?"), person(), planner("c?"))]))
        self.assertEqual(where(board), {1: (bm.QUESTIONS, None)})

    def test_groomed_sorts_by_value_then_effort_unsized_last(self):
        board = bm.classify(reply([
            with_comments(issue(1, "triaged")),
            with_comments(issue(2, "triaged", "value:low", "effort:low")),
            with_comments(issue(3, "triaged", "value:high", "effort:high")),
            with_comments(issue(4, "triaged", "value:high", "effort:low")),
        ]))
        groomed = board.column(bm.GROOMED)
        self.assertEqual([c.number for c in groomed], [4, 3, 2, 1])
        self.assertEqual(groomed[0].note, "value high · effort low")

    def test_a_stopped_planner_reddens_only_new(self):
        board = bm.classify(reply(
            [with_comments(issue(1)), with_comments(issue(2, "triaged"))],
            repo_labels=["hive-stop:planner"]))
        self.assertEqual(where(board), {1: (bm.NEW, bm.STOP),
                                        2: (bm.GROOMED, None)})


def blocked_by(item, *links, body=""):
    """`links` are (number, state, repository) for GitHub's own links."""
    return {**item, "body": body, "blockedBy": {"nodes": [
        {"number": n, "state": state, "repository": {"nameWithOwner": repo}}
        for n, state, repo in links]}}


class Blocked(unittest.TestCase):
    def test_an_open_linked_blocker_reddens_the_card(self):
        board = bm.classify(reply([
            blocked_by(issue(1, "ready"), (2, "OPEN", "o/r"),
                       (9, "CLOSED", "o/r"), (5, "OPEN", "x/y")),
            issue(2, "triaged")]))
        card = board.column(bm.TODO)[0]
        self.assertEqual((card.tone, card.note),
                         (bm.STOP, "blocked by #2, x/y#5"))

    def test_the_standards_phrase_counts_while_its_issue_is_open(self):
        board = bm.classify(reply([
            blocked_by(issue(1, "triaged"), body="Blocked by #2. Also #3."),
            blocked_by(issue(2, "triaged"), body="blocked by #7, now closed"),
            blocked_by(issue(4, "triaged"), body="x#1130: blocked by this")]))
        self.assertEqual({c.number: (c.tone, c.note) for c in board.cards}, {
            1: (bm.STOP, "blocked by #2"), 2: (None, ""), 4: (None, "")})

    def test_blocking_keeps_the_cards_own_note(self):
        board = bm.classify(reply([blocked_by(
            issue(1, "rework"), body="Blocked by #2"), issue(2, "triaged")]))
        self.assertEqual(board.column(bm.DOING)[0].note,
                         "blocked by #2 · ↻ rework")

    def test_questions_rank_like_groomed(self):
        board = bm.classify(reply([
            with_comments(issue(1, "triaged"), planner("a?")),
            with_comments(issue(2, "triaged", "value:high", "effort:low"),
                          planner("a?"))]))
        self.assertEqual([c.number for c in board.column(bm.QUESTIONS)], [2, 1])


class EvidenceDue(unittest.TestCase):
    def test_an_issue_a_merged_pr_refers_to_waits_on_its_evidence(self):
        board = bm.classify(reply([issue(1, "triaged"), issue(2, "triaged")],
                                  merged=["Builds the limit.\n\nRefs #1"]))
        self.assertEqual(where(board), {1: (bm.VERIFY, bm.YOU),
                                        2: (bm.GROOMED, None)})
        self.assertEqual(board.column(bm.VERIFY)[0].note, bm.EVIDENCE_DUE)
        self.assertEqual(board.in_flight, 0)

    def test_a_state_label_or_a_hold_outranks_a_merged_reference(self):
        board = bm.classify(reply(
            [issue(1, "ready"), issue(2, "triaged", "needs-human")],
            merged=["Refs #1, refs #2"]))
        self.assertEqual(where(board), {1: (bm.TODO, None),
                                        2: (bm.HELD, bm.YOU)})

    def test_only_refs_counts_not_a_mention_or_a_longer_number(self):
        board = bm.classify(reply([issue(1, "triaged"), issue(2, "triaged")],
                                  merged=["Filed as #1.", "Refs #23"]))
        self.assertEqual(where(board), {1: (bm.GROOMED, None),
                                        2: (bm.GROOMED, None)})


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
