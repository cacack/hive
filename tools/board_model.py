# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""What the hive board shows: hive's labels sorted into Kanban columns.

Standard library only, so the unit tests run it without the board's
interface. board.py draws it.
"""
import datetime as dt
import json
import pathlib
import re
import subprocess
import sys
from typing import NamedTuple

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_planner as hp  # noqa: E402

DONE_HOURS = 24
IN_FLIGHT_LIMIT = 2  # the beekeeper's limit

TODO, DOING, VERIFY, DONE, HELD = "todo", "doing", "verify", "done", "held"
NEW, QUESTIONS, GROOMED = "new", "questions", "groomed"
# Two views of one board: the work before `ready` (product owner) and after
# it (development). Held issues show in both.
VIEWS = {
    "dev": ("development", [(TODO, "To Do"), (DOING, "In Progress"),
                            (VERIFY, "Verify"), (DONE, "Done")]),
    "po": ("product owner", [(NEW, "New"), (QUESTIONS, "Questions"),
                             (GROOMED, "Groomed")]),
}
COLUMNS = VIEWS["dev"][1]

# The Planner's comment, and the heading its questions sit under
# (hive_planner.render).
PLANNER_MARKER = "<!-- hive:planner"
QUESTIONS_HEADING = "**Questions for the author**"
# The issue standard's way to state a dependency in words; GitHub's own
# "blocked by" links are read too.
BLOCKED_BY = re.compile(r"\bblocked by #(\d+)", re.IGNORECASE)
# A merged pull request that only refers to an issue leaves it open: built,
# with its evidence still to post. Closing keywords close the issue instead.
REFS = re.compile(r"\brefs #(\d+)\b", re.IGNORECASE)
EVIDENCE_DUE = "built · evidence due"
# The beekeeper's ranking: high value and low effort first, unsized last.
VALUE_RANK = {"high": 0, "medium": 1, "low": 2}
EFFORT_RANK = {"low": 0, "medium": 1, "high": 2}

# A state label, in flow order, the column it puts an issue in, and the role
# that moves it next. The first match wins, so a later state outranks an
# earlier one left behind.
FLOW = [
    ("inspected", VERIFY, "judge"),
    ("in-review", VERIFY, "inspector"),
    ("rework", DOING, "builder"),
    ("in-progress", DOING, "builder"),
    ("ready", TODO, "builder"),
]

STOP, YOU = "stop", "you"  # the hive won't move it; only a person can

QUERY = """query($owner: String!, $name: String!, $since: String!) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
    issues(states: OPEN, first: 100) {
      nodes {
        number title url body labels(first: 30) { nodes { name } }
        comments(first: 50) { nodes { author { __typename } body } }
        blockedBy(first: 20) {
          nodes { number state repository { nameWithOwner } }
        }
      }
    }
    pullRequests(states: OPEN, first: 50) {
      nodes {
        labels(first: 30) { nodes { name } }
        closingIssuesReferences(first: 5) { nodes { number } }
      }
    }
    merged: pullRequests(states: MERGED, first: 50,
                         orderBy: {field: UPDATED_AT, direction: DESC}) {
      nodes { body }
    }
    labels(query: "hive-stop", first: 50) { nodes { name } }
  }
  search(query: $since, type: ISSUE, first: 30) {
    nodes { ... on Issue { number title url stateReason } }
  }
}"""


class Card(NamedTuple):
    number: int
    title: str
    url: str
    column: str
    tone: str | None
    note: str


class Board(NamedTuple):
    cards: list
    stops: list  # the stop-switch labels on the repository
    due: frozenset = frozenset()  # built, with evidence to post: not in flight

    def column(self, name):
        return [c for c in self.cards if c.column == name]

    @property
    def in_flight(self):
        return sum(c.column in (TODO, DOING, VERIFY) and c.number not in self.due
                   for c in self.cards)


def names(labels):
    return {n["name"] for n in labels["nodes"]}


def classify(reply):
    """Sort one QUERY reply into a Board."""
    repo = reply["data"]["repository"]
    switch = [n for n in repo["labels"]["nodes"] if hp.is_halt_label(n["name"])]
    human_merge = {i["number"] for pr in repo["pullRequests"]["nodes"]
                   if "human-merge" in names(pr["labels"])
                   for i in pr["closingIssuesReferences"]["nodes"]}
    this_repo = repo["issues"]["nodes"]
    still_open = {i["number"] for i in this_repo}
    here = repo.get("nameWithOwner", "")
    referred = {int(n) for pr in repo.get("merged", {}).get("nodes", [])
                for n in REFS.findall(pr.get("body") or "")}
    due = set()
    cards, order = [], {}
    for issue in this_repo:
        labels = names(issue["labels"])
        flow = next((f for f in FLOW if f[0] in labels), None)
        held = hp.HUMAN_LABEL in labels
        if held and not flow:
            label, column, role = "", HELD, None
        elif flow:
            label, column, role = flow
        elif issue["number"] in referred:
            due.add(issue["number"])
            cards.append(blocked(
                Card(issue["number"], issue["title"], issue["url"], VERIFY,
                     YOU, EVIDENCE_DUE),
                blockers(issue, still_open, here)))
            continue
        else:
            cards.append(blocked(intake_card(issue, labels, switch),
                                 blockers(issue, still_open, here)))
            order[issue["number"]] = rank(labels)
            continue
        stopped = (hp.STOP_LABEL in labels
                   or (role and hp.halt_reason(switch, role)))
        # Held by the hive, the merge isn't the next step yet.
        merge_is_yours = (label == "inspected" and not held
                          and issue["number"] in human_merge)
        notes = [{"rework": "↻ rework", "in-review": "inspector",
                  "inspected": "judge"}.get(label, ""),
                 "merge is yours" if merge_is_yours else "",
                 hp.HUMAN_LABEL if held else "",
                 hp.STOP_LABEL if hp.STOP_LABEL in labels else ""]
        cards.append(blocked(
            Card(issue["number"], issue["title"], issue["url"], column,
                 STOP if stopped else YOU if held or merge_is_yours else None,
                 " · ".join(n for n in notes if n)),
            blockers(issue, still_open, here)))
    for done in reply["data"]["search"]["nodes"]:
        if done.get("stateReason") == "COMPLETED":
            cards.append(Card(done["number"], done["title"], done["url"], DONE,
                              None, ""))
    # Questions and Groomed in the beekeeper's order; the rest as listed.
    cards.sort(key=lambda c: (order.get(c.number, ()), c.number)
               if c.column in (QUESTIONS, GROOMED) else ((), 0))
    return Board(cards, [n["name"] for n in switch], frozenset(due))


def blockers(issue, still_open, here):
    """The open issues this one waits on: GitHub's "blocked by" links, and
    "Blocked by #N" in the body for an open #N in this repository."""
    linked = {f"#{b['number']}" if b["repository"]["nameWithOwner"] == here
              else f"{b['repository']['nameWithOwner']}#{b['number']}"
              for b in (issue.get("blockedBy") or {}).get("nodes", [])
              if b["state"] == "OPEN"}
    written = {f"#{n}" for n in BLOCKED_BY.findall(issue.get("body") or "")
               if int(n) in still_open and int(n) != issue["number"]}
    return sorted(linked | written, key=lambda ref: (len(ref), ref))


def blocked(card, refs):
    """Red, with what it waits on first in the note, when anything blocks it."""
    if not refs:
        return card
    note = " · ".join(n for n in ("blocked by " + ", ".join(refs), card.note)
                      if n)
    return card._replace(tone=STOP, note=note)


def intake_card(issue, labels, switch):
    """A card for the product owner's view: an issue not yet `ready`."""
    asked = open_questions(issue["comments"]["nodes"])
    if hp.DONE_LABEL not in labels:
        column, note = NEW, ""
    elif asked:
        column, note = QUESTIONS, f"{asked} unanswered"
    else:
        column, note = GROOMED, sizing(labels)
    # The Planner moves New; Questions and Groomed wait on a person.
    stopped = hp.STOP_LABEL in labels or (
        column == NEW and hp.halt_reason(switch, "planner"))
    return Card(issue["number"], issue["title"], issue["url"], column,
                STOP if stopped else None, note)


def open_questions(comments):
    """How many questions the Planner's latest proposal asked that no person
    has replied to since; a reply is taken to answer them all."""
    for at in range(len(comments) - 1, -1, -1):
        body = comments[at]["body"]
        if body.startswith(PLANNER_MARKER):
            if any((c.get("author") or {}).get("__typename") == "User"
                   for c in comments[at + 1:]):
                return 0
            asked = body.partition(QUESTIONS_HEADING)[2]
            return sum(line.startswith("- ") for line in
                       asked.strip().split("\n\n")[0].splitlines())
    return 0


def size_of(labels, kind):
    return next((n.split(":", 1)[1] for n in labels if n.startswith(kind + ":")),
                None)


def sizing(labels):
    value, effort = size_of(labels, "value"), size_of(labels, "effort")
    return " · ".join(f"{k} {v}" for k, v in (("value", value),
                                               ("effort", effort)) if v)


def rank(labels):
    """Where an issue sorts among the groomed (the beekeeper's order)."""
    value, effort = size_of(labels, "value"), size_of(labels, "effort")
    return (value is None and effort is None,
            VALUE_RANK.get(value, 3), EFFORT_RANK.get(effort, 3))


def since_query(repo, now):
    """The search for issues completed within DONE_HOURS of `now`."""
    start = (now - dt.timedelta(hours=DONE_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return f"repo:{repo} is:issue is:closed closed:>{start}"


def fetch(repo, now=None):
    """Read the board for `repo` (OWNER/NAME) with one gh call."""
    now = now or dt.datetime.now(dt.timezone.utc)
    owner, name = repo.split("/", 1)
    out = subprocess.run(
        ["gh", "api", "graphql", "-f", f"query={QUERY}", "-f", f"owner={owner}",
         "-f", f"name={name}", "-f", f"since={since_query(repo, now)}"],
        capture_output=True, text=True, check=True).stdout
    return classify(json.loads(out))


def last_comment(repo, number):
    """The issue's latest comment, for the detail view."""
    comments = hp.gh_json("issue", "view", str(number), "--repo", repo,
                          "--json", "comments")["comments"]
    if not comments:
        return None
    last = comments[-1]
    return last["author"]["login"], last["createdAt"], last["body"]


def current_repo():
    return hp.gh_json("repo", "view", "--json", "nameWithOwner")["nameWithOwner"]
