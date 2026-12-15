# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""What the hive board shows: hive's labels sorted into Kanban columns.

Standard library only, so the unit tests run it without the board's
interface. board.py draws it.
"""
import datetime as dt
import json
import pathlib
import subprocess
import sys
from typing import NamedTuple

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import hive_planner as hp  # noqa: E402

DONE_HOURS = 24
IN_FLIGHT_LIMIT = 2  # the beekeeper's limit

TODO, DOING, VERIFY, DONE, HELD = "todo", "doing", "verify", "done", "held"
COLUMNS = [(TODO, "To Do"), (DOING, "In Progress"), (VERIFY, "Verify"),
           (DONE, "Done")]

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
    issues(states: OPEN, first: 100) {
      nodes { number title url labels(first: 30) { nodes { name } } }
    }
    pullRequests(states: OPEN, first: 50) {
      nodes {
        labels(first: 30) { nodes { name } }
        closingIssuesReferences(first: 5) { nodes { number } }
      }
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

    def column(self, name):
        return [c for c in self.cards if c.column == name]

    @property
    def in_flight(self):
        return sum(c.column in (TODO, DOING, VERIFY) for c in self.cards)


def names(labels):
    return {n["name"] for n in labels["nodes"]}


def classify(reply):
    """Sort one QUERY reply into a Board."""
    repo = reply["data"]["repository"]
    switch = [n for n in repo["labels"]["nodes"] if hp.is_halt_label(n["name"])]
    human_merge = {i["number"] for pr in repo["pullRequests"]["nodes"]
                   if "human-merge" in names(pr["labels"])
                   for i in pr["closingIssuesReferences"]["nodes"]}
    cards = []
    for issue in repo["issues"]["nodes"]:
        labels = names(issue["labels"])
        flow = next((f for f in FLOW if f[0] in labels), None)
        held = hp.HUMAN_LABEL in labels
        if not flow and not held:
            continue
        label, column, role = flow or ("", HELD, None)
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
        cards.append(Card(issue["number"], issue["title"], issue["url"], column,
                          STOP if stopped else YOU if held or merge_is_yours
                          else None,
                          " · ".join(n for n in notes if n)))
    for done in reply["data"]["search"]["nodes"]:
        if done.get("stateReason") == "COMPLETED":
            cards.append(Card(done["number"], done["title"], done["url"], DONE,
                              None, ""))
    return Board(cards, [n["name"] for n in switch])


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
