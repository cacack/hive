#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""The pre-screen: mechanical checks before any AI reads an issue. No AI.

  check  Screen one issue and write the verdict for the gate job:
         run, hold (a maintainer looks first) or defer (the reconciler
         picks it up later).

A result can only hold an issue back; a clean one grants nothing. Nothing
here reaches the model. Design: docs/architecture/pre-screen.md. Stdlib only.
"""

import argparse
import datetime as dt
import json
import re
import subprocess
import sys

from hive_planner import INTAKE_LABEL, emit_record
from hive_reconcile import (ACTIONS_BOT, RoleCache, actor_is_trusted, gh,
                            gh_lines, parse_time, setters_from_timeline)

RUN, HOLD, DEFER = "run", "hold", "defer"

# Starting thresholds: cautious, to be tuned from hold records.
MAX_CHARS = 20_000
MAX_LINKS = 10
MIN_ACCOUNT_AGE = dt.timedelta(days=30)
MAX_AUTHOR_ISSUES = 3
AUTHOR_WINDOW = dt.timedelta(hours=24)
RATE_WINDOW = dt.timedelta(hours=1)
SPAM_LABEL = "spam"
BOT_EVENT = "a bot caused this event, so the reconciler will pick it up"

# Zero-width, bidi, invisible operators, BOM, tag characters, and control
# characters other than tab and newlines. Not emoji variation selectors.
HIDDEN = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f­​-‏"
                    "‪-‮⁠-⁤⁦-⁩﻿"
                    "\U000e0000-\U000e007f]")
HTML_COMMENT = re.compile(r"<!--")
# The bold headers hive's own comments start with.
IMITATION = re.compile(r"\*\*(Planner|Reconciler|Pre-screen)\b", re.I)
LINK = re.compile(r"https?://", re.I)
ATTACHMENT = re.compile(r"github\.com/user-attachments/|"
                        r"(private-)?user-images\.githubusercontent\.com", re.I)


def unseen_checks(where, text):
    """Checks for text the rendered page does not show. A maintainer's
    release cannot waive these: a person who looked at the issue did not
    see it."""
    fired = []
    if HIDDEN.search(text):
        fired.append(f"{where} has hidden or bidi characters")
    if HTML_COMMENT.search(text):
        fired.append(f"{where} has an HTML comment")
    return fired


def content_checks(where, text):
    """Checks for every author, maintainers included."""
    fired = unseen_checks(where, text)
    if IMITATION.search(text):
        fired.append(f"{where} imitates a hive comment")
    if len(text) > MAX_CHARS:
        fired.append(f"{where} is longer than {MAX_CHARS} characters")
    if len(LINK.findall(text)) > MAX_LINKS:
        fired.append(f"{where} has more than {MAX_LINKS} links")
    return fired


def untrusted_content_checks(where, text):
    """Extra checks for text by someone without triage access."""
    return [f"{where} has an attachment"] if ATTACHMENT.search(text) else []


def author_checks(author, created, author_issues, spam_issues):
    """Account and activity checks for an issue author without triage
    access. `author_issues` are the author's issue creation times here."""
    fired = []
    account_created = parse_time(author["created_at"])
    if created - account_created < MIN_ACCOUNT_AGE:
        fired.append(f"author's account is newer than "
                     f"{MIN_ACCOUNT_AGE.days} days")
    if author.get("association") == "FIRST_TIMER":
        fired.append("author has no earlier contributions on GitHub")
    if spam_issues:
        fired.append(f"author has issues labeled {SPAM_LABEL} here")
    recent = [t for t in author_issues
              if created - AUTHOR_WINDOW <= t <= created]
    if len(recent) > MAX_AUTHOR_ISSUES:
        fired.append(f"author opened more than {MAX_AUTHOR_ISSUES} issues "
                     f"in {int(AUTHOR_WINDOW.total_seconds() // 3600)} hours")
    return fired


def rate_rank(number, created, recent_issues):
    """This issue's place among issues opened in the hour up to it.
    `recent_issues` are (number, created) pairs, newest first."""
    window = [(t, n) for n, t in recent_issues
              if created - RATE_WINDOW <= t <= created]
    window.sort()
    for rank, (_, n) in enumerate(window, start=1):
        if n == number:
            return rank
    return len(window) + 1


def released_by_maintainer(setter):
    """True if a person with triage access, not a bot, added needs-triage
    last: their release is the decision, so the screen stands aside for
    everything but unseen_checks."""
    return bool(setter and setter.trusted and setter.actor != ACTIONS_BOT
                and not setter.actor.endswith("[bot]"))


def caused_by_bot(event, actor):
    """True if a bot other than this repository's workflows caused an
    issue event. The think job refuses that actor, so the run defers."""
    return (event == "issues" and actor.endswith("[bot]")
            and actor != ACTIONS_BOT)


def screen(issue, texts, author, author_trusted, author_issues, spam_issues,
           rank=None, max_per_hour=None, bot_event=False):
    """The verdict and the checks that fired. Pure; no I/O.

    `texts` are (where, text, writer_trusted) triples. `rank` is set only
    for runs started by a newly opened issue. `bot_event` is
    `caused_by_bot` for this run.
    """
    fired = []
    for where, text, trusted in texts:
        fired += content_checks(where, text)
        if not trusted:
            fired += untrusted_content_checks(where, text)
    if not author_trusted:
        fired += author_checks(author, parse_time(issue["created_at"]),
                               author_issues, spam_issues)
    if fired:
        return HOLD, fired
    if bot_event:
        return DEFER, [BOT_EVENT]
    if rank is not None and max_per_hour is not None and rank > max_per_hour:
        return DEFER, [f"{rank} issues opened in the hour up to this one; "
                       f"the limit is {max_per_hour}, so the reconciler "
                       f"will pick it up"]
    return RUN, []


# Everything below talks to GitHub through gh.

def fetch_json(path):
    return json.loads(gh("api", path))


def fetch_issue_texts(repo, issue, role_of):
    """Title, body and comments, each with whether its writer is trusted.
    Comments by this repository's workflows are hive's own and skipped."""
    author = issue["user"]["login"]
    trusted = actor_is_trusted(author, role_of)
    texts = [("title", issue.get("title") or "", trusted),
             ("body", issue.get("body") or "", trusted)]
    comments = gh_lines("api", "--paginate",
                        f"repos/{repo}/issues/{issue['number']}/comments",
                        "--jq", ".[] | {login: .user.login, body: .body}")
    for i, c in enumerate(comments, start=1):
        if c["login"] == ACTIONS_BOT:
            continue
        texts.append((f"comment {i}", c.get("body") or "",
                      actor_is_trusted(c["login"], role_of)))
    return texts


def fetch_author_issues(repo, login):
    issues = fetch_json(f"repos/{repo}/issues?creator={login}&state=all"
                        "&sort=created&direction=desc&per_page=100")
    return [parse_time(i["created_at"]) for i in issues
            if "pull_request" not in i]


def fetch_spam_issues(repo, login, number):
    issues = fetch_json(f"repos/{repo}/issues?creator={login}&state=all"
                        f"&labels={SPAM_LABEL}&per_page=10")
    return [i["number"] for i in issues
            if "pull_request" not in i and i["number"] != number]


def fetch_recent_issues(repo):
    issues = fetch_json(f"repos/{repo}/issues?state=all&sort=created"
                        "&direction=desc&per_page=100")
    return [(i["number"], parse_time(i["created_at"])) for i in issues
            if "pull_request" not in i]


def check(args):
    repo, number = args.repo, args.issue
    role_of = RoleCache(repo)
    issue = fetch_json(f"repos/{repo}/issues/{number}")
    labels = {label["name"] for label in issue.get("labels", [])}
    bot_event = caused_by_bot(args.event, args.actor)

    if INTAKE_LABEL in labels:
        events = gh_lines("api", "--paginate",
                          f"repos/{repo}/issues/{number}/timeline",
                          "--jq", ".[]")
        setter = setters_from_timeline(events, {INTAKE_LABEL},
                                       role_of).get(INTAKE_LABEL)
        if released_by_maintainer(setter):
            unseen = [fired for where, text, _ in
                      fetch_issue_texts(repo, issue, role_of)
                      for fired in unseen_checks(where, text)]
            if unseen:
                return HOLD, unseen
            # The release still stands; a bot's event only delays the run.
            if bot_event:
                return DEFER, [BOT_EVENT]
            return RUN, [f"{INTAKE_LABEL} added by a maintainer"]

    login = issue["user"]["login"]
    author_trusted = actor_is_trusted(login, role_of)
    author, author_issues, spam = {}, [], []
    if not author_trusted:
        account = fetch_json(f"users/{login}")
        author = {"created_at": account["created_at"],
                  "association": issue.get("author_association")}
        author_issues = fetch_author_issues(repo, login)
        spam = fetch_spam_issues(repo, login, number)

    rank = None
    if args.event == "issues" and args.action == "opened":
        rank = rate_rank(number, parse_time(issue["created_at"]),
                         fetch_recent_issues(repo))
    return screen(issue, fetch_issue_texts(repo, issue, role_of), author,
                  author_trusted, author_issues, spam, rank,
                  args.max_new_per_hour, bot_event)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("--repo", required=True)
    c.add_argument("--issue", type=int, required=True)
    c.add_argument("--event", default="", help="the triggering event name")
    c.add_argument("--action", default="", help="the event's action")
    c.add_argument("--actor", default="",
                   help="the login that caused the event")
    c.add_argument("--max-new-per-hour", type=int, default=6)
    c.add_argument("--output", required=True,
                   help="file to append verdict= and reason= lines to")
    args = parser.parse_args(argv)
    if args.max_new_per_hour < 1:
        parser.error("--max-new-per-hour must be 1 or more")

    try:
        verdict, fired = check(args)
    except subprocess.CalledProcessError as e:
        # Couldn't screen, so don't run: a person looks.
        verdict, fired = HOLD, [f"the pre-screen could not read GitHub "
                                f"({e.returncode})"]
    reason = "; ".join(fired)
    with open(args.output, "a", encoding="utf-8") as f:
        f.write(f"verdict={verdict}\nreason={reason}\n")
    print(f"{verdict}: {reason or 'nothing fired'}")
    if verdict == DEFER:
        emit_record("run", args.repo, {
            "role": "planner", "stage": "gate", "issue": args.issue,
            "action": DEFER, "reason": reason})
    return 0


if __name__ == "__main__":
    sys.exit(main())
