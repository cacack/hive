#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Mechanical steps for the Builder role. No AI here.

  gate       Decide whether the Builder runs on an issue: open, `ready` added
             last by someone with write access, no stop or human label, no
             open Builder pull request, a mise.toml in the repository, and
             for a new build a free slot under builder.max_in_flight.
  context    Write the issue into the JSON file the Builder reads.
  preflight  Check the think job's patch and fields before anything is
             pushed (decision 0011). Writes a plan: pr or reject.
  apply      Carry out a plan: push the branch and open the pull request,
             or flag the issue for a human.
  merge      Rework, think job: merge the default branch into the pull
             request's branch before the session (decision 0027).
  unresolved Rework, think job: list the merged files still in conflict.
  remerge    Rework, act job: repeat that merge on the base commit.
  relay      Decide whether a pull request review starts a rework: a
             maintainer's "Request changes" on a Builder pull request whose
             issue is in review (decision 0025).

Each run prints one record line, as the Planner's do. Everything the think
job produced is untrusted. Stdlib only.
"""

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
import tempfile

import hive_planner as hp
import hive_secrets
import hive_shown

MARKER = f"<!-- hive:builder v{hp.VERSION} -->"
READY_LABEL = "ready"
REWORK_LABEL = "rework"
# A person adding either says "build this": the issue's text as it stood
# at that moment is what the Builder, the Inspector and the Judge read.
APPROVAL_LABELS = (READY_LABEL, REWORK_LABEL)
MAX_REWORK_ROUNDS = 2  # a third request goes to a person (decision 0012)
CAP_REASON = f"the pull request already had {MAX_REWORK_ROUNDS} rework rounds"
CLAIM_LABEL = "in-progress"
REVIEW_LABEL = "in-review"
INSPECTED_LABEL = "inspected"  # reviewed; the Judge rules next (0015)
CHANGES_REQUESTED = "CHANGES_REQUESTED"
# A review's web URL: the relay passes it, and the gate reads the review
# back from it (decision 0025).
REVIEW_URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/([1-9]\d*)"
                        r"#pullrequestreview-([1-9]\d*)")
WRITE_PERMISSIONS = frozenset({"admin", "write"})  # the API reports maintain as write
BRANCH_PREFIX = "hive/issue-"
# Claimed and not yet merged: each holds a slot under builder.max_in_flight.
IN_FLIGHT_LABELS = frozenset({CLAIM_LABEL, REWORK_LABEL, REVIEW_LABEL,
                              INSPECTED_LABEL})

# Paths the Builder may never change, in every repository. Callers add more.
# A pattern ending in "/" covers everything under it. `.mcp.json` and
# `.claude/` configure Claude Code itself, and other roles check out the
# Builder's branch (the Inspector reads it), so the Builder can't write them.
PROTECTED_FLOOR = (".github/", "mise.toml", ".mise.toml", ".mcp.json",
                   ".claude/")

MAX_FILES = 40
MAX_PATCH_BYTES = 200_000
MAX_CHANGED_LINES = 2_000

MAX_LEN = {"title": 72, "pr_title": 72, "summary": 600, "criterion": 300, "evidence": 300,
           "tests": 300, "finding": 300, "reason": 200, "question": 400}
MAX_ITEMS = {"criteria": 10, "addressed": 10, "declined": 10}
CRITERION_STATUS = ("met", "partly met", "not met")
# A conventional-commit prefix: `type: `, `type(scope): ` or `type!: `.
COMMIT_PREFIX = re.compile(r"[a-z]+(?:\([^()\n]*\))?!?: +(?=\S)")


def gh_json(*args):
    return hp.gh_json(*args)


def fetch_issue(repo, number):
    return gh_json("issue", "view", str(number), "--repo", repo, "--json",
                   "number,title,body,state,labels,comments")


def fetch_label_events(repo, number, label):
    """Every time `label` was added, oldest first: (login, account type)."""
    events = gh_json("api", "--paginate", "--slurp",
                     f"repos/{repo}/issues/{number}/timeline?per_page=100")
    flat = [e for page in events for e in page] if events and isinstance(
        events[0], list) else events
    return [(e.get("actor", {}).get("login"), e.get("actor", {}).get("type"))
            for e in flat if e.get("event") == "labeled"
            and e.get("label", {}).get("name") == label]


# When the issue's text changed and when each label was added. A page of
# 100 is the limit: what lies past it is left out, never let in.
ISSUE_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      title body lastEditedAt
      comments(first: 100) {
        nodes { body createdAt lastEditedAt isMinimized
                author { __typename login } }
      }
      timelineItems(last: 100, itemTypes: [LABELED_EVENT, RENAMED_TITLE_EVENT]) {
        nodes {
          __typename
          ... on LabeledEvent { createdAt label { name } actor { __typename login } }
          ... on RenamedTitleEvent { createdAt }
        }
      }
    }
  }
}
"""

PR_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      body
      comments(first: 100) {
        nodes { body createdAt lastEditedAt isMinimized
                author { __typename login } }
      }
      reviews(first: 100) {
        nodes {
          databaseId state body submittedAt lastEditedAt
          author { __typename login }
          comments(first: 100) {
            nodes { path line body createdAt publishedAt lastEditedAt
                    isMinimized author { __typename login } }
          }
        }
      }
    }
  }
}
"""


def graphql(query, repo, number):
    owner, name = repo.split("/", 1)
    return gh_json("api", "graphql", "-f", f"owner={owner}", "-f",
                   f"name={name}", "-F", f"number={number}", "-f",
                   f"query={query}")["data"]["repository"]


def fetch_history(repo, number, dry_run=False):
    """The issue's title, body and comments with their times, and its label
    and title events. Each label event gains `approves`: true when a person
    with write access added it, as the gate asks of `ready`. A dry run
    looks nobody up: it may read another repository, and it writes
    nothing."""
    history = graphql(ISSUE_QUERY, repo, number)["issue"]
    if dry_run:
        return history
    events = [e for e in history["timelineItems"]["nodes"]
              if e["__typename"] == "LabeledEvent"]
    people = {e["actor"]["login"] for e in events
              if e["label"]["name"] in APPROVAL_LABELS
              and (e.get("actor") or {}).get("__typename") == "User"}
    writers = {login for login in sorted(people)
               if fetch_permission(repo, login) in WRITE_PERMISSIONS}
    for e in events:
        actor = e.get("actor") or {}
        e["approves"] = (actor.get("__typename") == "User"
                         and actor.get("login") in writers)
    return history


def fetch_review(repo, pr):
    """The pull request's body, reviews and comments, each with its writer
    and its times: all data."""
    return graphql(PR_QUERY, repo, pr)["pullRequest"]


def approved_at(history, labels):
    """When a person with write access last added one of `labels`, or
    None. That moment is the approval: what the issue said then is what was
    approved."""
    times = [e["createdAt"] for e in history["timelineItems"]["nodes"]
             if e["__typename"] == "LabeledEvent"
             and e["label"]["name"] in labels and e.get("approves")]
    return max(times) if times else None


def late(item, pin):
    """True unless `item` was written, shown and last edited before `pin`.
    A review's inline comment is created when it is drafted, where only its
    writer sees it, so its `publishedAt` counts too. GitHub's times are UTC
    in one format, to the second, so they compare as text; the same second
    as the approval counts as late, since nobody read it first."""
    written = item.get("createdAt") or item.get("submittedAt")
    if not pin or not written:
        return True
    return max(written, item.get("publishedAt") or "",
               item.get("lastEditedAt") or "") >= pin


def is_bot(item):
    return (item.get("author") or {}).get("__typename") == "Bot"


def as_approved(history, dry_run=False):
    """(comments, stops). The issue's comments as they stood when a person
    last added `ready` or `rework`: later ones, ones edited since and ones
    a maintainer hid are left out, whoever wrote them. `stops` says what
    could not be left out, and so stops the run for a person: a title or
    body changed after the approval. A dry run writes nothing and is
    started by a person, so it reads every comment as it is. Pure; no
    I/O."""
    nodes = [c for c in history["comments"]["nodes"]
             if not c.get("isMinimized")]
    if dry_run:
        return [c.get("body") or "" for c in nodes], []
    pin = approved_at(history, APPROVAL_LABELS)
    if pin is None:
        return [], [f"there is no record of a person with write access "
                    f"adding `{READY_LABEL}`"]
    comments = [c.get("body") or "" for c in nodes if not late(c, pin)]
    changed = []
    if (history.get("lastEditedAt") or "") >= pin:
        changed.append("body was edited")
    if any(e["__typename"] == "RenamedTitleEvent" and e["createdAt"] >= pin
           for e in history["timelineItems"]["nodes"]):
        changed.append("title was changed")
    return comments, [f"the issue's {what} after a person last added "
                      f"`{READY_LABEL}` or `{REWORK_LABEL}`"
                      for what in changed]


def note_left_out(history, comments):
    """Say in the log how many comments the role does not read, so a
    comment left out is not a silent loss."""
    hidden = sum(1 for c in history["comments"]["nodes"] if c.get("isMinimized"))
    late_ones = len(history["comments"]["nodes"]) - hidden - len(comments)
    if late_ones or hidden:
        print(f"left out: {late_ones} comment(s) written or edited in the "
              f"same second as the approval or later, {hidden} hidden by a "
              "maintainer")


def stop(stops):
    """Say why a context step stops, where the run's page shows it."""
    why = "; ".join(stops)
    print(f"::error::The issue is not as it was approved: {why}")
    print(f"the issue is not as approved: {why}", file=sys.stderr)
    return 1


def as_read(issue, history):
    """`issue` with the title and body from the same answer as their edit
    times, so what is checked is what is read."""
    return dict(issue, title=history.get("title", issue.get("title")),
                body=history.get("body", issue.get("body")))


def review_as_approved(number, review, history, own=(), review_id=None,
                       dry_run=False):
    """The reviews and comments a rework reads. Three kinds only: what
    hive's own reviewer Apps (`own`, their slugs) wrote, the one review a
    maintainer's request named (`review_id`, read back by the gate), and
    what stood on the pull request when a person last added `rework`. A
    dry run reads all that a maintainer has not hidden. Pure; no I/O."""
    pin = approved_at(history, (REWORK_LABEL,))

    def ours(item):
        return is_bot(item) and item["author"].get("login") in own

    def shown(item, parent=None):
        """Hive's own, or approved: there by the pin and not hidden by a
        maintainer."""
        if ours(item):
            return True
        if dry_run:
            return not item.get("isMinimized")
        return not (late(item, pin) or (parent and late(parent, pin))
                    or item.get("isMinimized"))

    reviews, inline = [], []
    for r in review["reviews"]["nodes"]:
        named = review_id is not None and r.get("databaseId") == review_id
        if named or shown(r):
            reviews.append({"state": r.get("state"), "body": r.get("body") or ""})
        inline += [{"path": c.get("path"), "line": c.get("line"),
                    "body": c.get("body") or ""}
                   for c in r["comments"]["nodes"] if named or shown(c, r)]
    return {
        "number": number,
        "body": review.get("body") or "",
        "reviews": reviews,
        "comments": [c.get("body") or "" for c in review["comments"]["nodes"]
                     if shown(c)],
        "review_comments": inline,
    }


def fetch_review_request(repo, url):
    """Read a review back from its URL: (issue, None) when it is a
    maintainer's request for changes on a Builder pull request, else
    (None, why). The URL only says where to look; GitHub's answer counts."""
    parsed = parse_review_url(url)
    if parsed is None:
        return None, "the review URL is not a pull request review's"
    url_repo, number, review_id = parsed
    if url_repo.lower() != repo.lower():
        return None, "the review is on another repository"
    review = gh_json("api", f"repos/{repo}/pulls/{number}/reviews/{review_id}")
    pr = gh_json("api", f"repos/{repo}/pulls/{number}")
    user = review.get("user") or {}
    permission = (fetch_permission(repo, user["login"])
                  if user.get("type") == "User" and user.get("login") else None)
    why = review_why(review, pr, repo, permission)
    return (None, why) if why else (issue_of_branch(pr["head"]["ref"]), None)


def fetch_permission(repo, login):
    return gh_json("api", f"repos/{repo}/collaborators/{login}/permission"
                   ).get("permission")


def fetch_open_builder_prs(repo, number, fields="number"):
    """The open pull requests from this repository's own branch for the
    issue. `gh pr list --head` matches a branch of that name in any fork
    too, and a fork's pull request is not the Builder's."""
    prs = gh_json("pr", "list", "--repo", repo, "--state", "open",
                  "--head", f"{BRANCH_PREFIX}{number}", "--limit", "100", "--json",
                  f"{fields},isCrossRepository")
    return [pr for pr in prs if not pr.get("isCrossRepository")]


def fetch_open_issues(repo):
    return gh_json("issue", "list", "--repo", repo, "--state", "open",
                   "--limit", "1000", "--json", "number,labels")


def has_mise_config(repo):
    for path in ("mise.toml", ".mise.toml"):
        result = subprocess.run(
            ["gh", "api", f"repos/{repo}/contents/{path}", "--silent"],
            capture_output=True)
        if result.returncode == 0:
            return True
    return False


def gate(issue, ready_by, permission, open_prs, has_mise):
    """Return why the Builder should not run, or None. Pure; no I/O.
    `ready_by` is (login, type) of whoever added `ready` last, or None."""
    if issue.get("state") != "OPEN":
        return "issue is not open"
    names = hp.label_names(issue)
    for label in (hp.STOP_LABEL, hp.HUMAN_LABEL):
        if label in names:
            return f"issue has {label}"
    if READY_LABEL not in names:
        return f"issue does not have {READY_LABEL}"
    if ready_by is None:
        return f"no record of who added {READY_LABEL}"
    login, account_type = ready_by
    if account_type != "User":
        return f"{READY_LABEL} was added by a {account_type or 'unknown'} account"
    if permission not in WRITE_PERMISSIONS:
        return f"{READY_LABEL} was added by an account without write access"
    if open_prs:
        return "a Builder pull request is already open"
    if not has_mise:
        return "the repository has no mise.toml"
    return None


def in_flight(issues, number=None):
    """The numbers of the issues in flight, leaving out `number`. Pure."""
    return sorted(i["number"] for i in issues if i["number"] != number
                  and hp.label_names(i) & IN_FLIGHT_LABELS)


def limit_reason(count, limit):
    """Why a new build waits, or None. Pure. A limit of 0 is no limit."""
    if limit and count >= limit:
        return (f"{count} issue{'' if count == 1 else 's'} in flight, at the "
                f"limit of {limit} (builder.max_in_flight)")
    return None


def fetch_limit_reason(repo, number, limit):
    """limit_reason for a new build of `number`, counted live. Nothing is
    read without a limit."""
    if not limit:
        return None
    return limit_reason(len(in_flight(fetch_open_issues(repo), number)), limit)


def rework_gate(issue, rework_by, permission, open_prs, rounds,
                trusted_apps=(), review_checked=False):
    """Decide a rework run: ("rework", None), ("cap", why) or ("skip", why).
    Pure; no I/O. `rounds` counts every time `rework` was added, this one
    included. `trusted_apps` are App slugs whose `rework` counts (0012).
    `review_checked` is true when the run names a review the gate read back
    and found to be a maintainer's request for changes (0025): then the
    relay's `rework` counts too."""
    if issue.get("state") != "OPEN":
        return "skip", "issue is not open"
    names = hp.label_names(issue)
    for label in (hp.STOP_LABEL, hp.HUMAN_LABEL):
        if label in names:
            return "skip", f"issue has {label}"
    if REWORK_LABEL not in names:
        return "skip", f"issue does not have {REWORK_LABEL}"
    if not open_prs:
        return "skip", "there is no open Builder pull request to rework"
    if rework_by is None:
        return "skip", f"no record of who added {REWORK_LABEL}"
    login, account_type = rework_by
    trusted = {f"{slug}[bot]" for slug in trusted_apps}
    if not (account_type == "Bot" and login in trusted) and not review_checked:
        if account_type != "User":
            return "skip", (f"{REWORK_LABEL} was added by a "
                            f"{account_type or 'unknown'} account that isn't "
                            f"a trusted reviewer")
        if permission not in WRITE_PERMISSIONS:
            return "skip", (f"{REWORK_LABEL} was added by an account without "
                            f"write access")
    if rounds > MAX_REWORK_ROUNDS:
        return "cap", CAP_REASON
    return "rework", None


def parse_review_url(url):
    """(repo, pull request, review id) from a review's web URL, or None."""
    m = REVIEW_URL.fullmatch(url or "")
    return (m.group(1), int(m.group(2)), int(m.group(3))) if m else None


def issue_of_branch(ref):
    """The issue number in a Builder branch name, or None."""
    m = re.fullmatch(rf"{re.escape(BRANCH_PREFIX)}([1-9]\d*)", ref or "")
    return int(m.group(1)) if m else None


def review_why(review, pr, repo, permission):
    """Return why a review isn't a maintainer's request for changes on an
    open Builder pull request, or None (decision 0025). Pure; no I/O.
    `review` and `pr` are the REST API's objects; `permission` is the
    reviewer's on `repo`."""
    if review.get("state") != CHANGES_REQUESTED:
        return "the review does not request changes"
    head = pr.get("head") or {}
    if ((head.get("repo") or {}).get("full_name") or "").lower() != repo.lower():
        return "the pull request's branch is in another repository"
    if issue_of_branch(head.get("ref")) is None:
        return f"the pull request's branch is not a {BRANCH_PREFIX}N branch"
    if pr.get("state") != "open":
        return "the pull request is not open"
    user = review.get("user") or {}
    if user.get("type") != "User":
        return f"the review is from a {user.get('type') or 'unknown'} account"
    if permission not in WRITE_PERMISSIONS:
        return "the review is from an account without write access"
    return None


def relay_why(issue):
    """Return why a maintainer's review should not move this issue to
    `rework`, or None. Pure; no I/O. A review while the issue is in `rework`
    or `in-progress` is ignored: that round is already open (decision 0025)."""
    if issue.get("state") != "OPEN":
        return "issue is not open"
    names = hp.label_names(issue)
    for label in (hp.STOP_LABEL, hp.HUMAN_LABEL):
        if label in names:
            return f"issue has {label}"
    if REWORK_LABEL in names or CLAIM_LABEL in names:
        return "a rework round is already open"
    if not names & {REVIEW_LABEL, INSPECTED_LABEL}:
        return f"issue has neither {REVIEW_LABEL} nor {INSPECTED_LABEL}"
    return None


def build_context(issue, comments, review=None):
    """`comments` and `review` are what as_approved and review_as_approved
    let through."""
    # No author identity, as for the Planner: content is data either way.
    context = {"issue": {
        "number": issue["number"],
        "title": issue["title"],
        "body": issue.get("body") or "",
        "comments": list(comments),
    }}
    if review is not None:
        context["pull_request"] = review
    return context


# --- preflight -------------------------------------------------------------

def is_protected(path, patterns):
    # Without regard to case: some file systems hold .GitHub and .github
    # as one folder.
    path = path.lower()
    for pattern in map(str.lower, patterns):
        if pattern.endswith("/"):
            if path.startswith(pattern):
                return True
        elif fnmatch.fnmatchcase(path, pattern):
            return True
    return False


def header_paths(rest):
    """The path in what follows `diff --git `, or None. Git reads a name
    there only when both halves agree (`a/X b/X`, and X may hold spaces).
    When they differ (a rename, a copy) it takes the names from the lines
    that follow, and so does `parse_patch`."""
    half = (len(rest) - 5) // 2
    if len(rest) >= 5 and rest == f"a/{rest[2:2 + half]} b/{rest[2:2 + half]}":
        return rest[2:2 + half]
    return None


HUNK = re.compile(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


def parse_patch(patch):
    """Paths, mode lines and added lines from `git diff --binary` output.
    `odd` names a line whose path this can't read the way git would. The
    paths come from every line git may take a name from, so the checks see
    each file git would write."""
    paths, modes, added = set(), [], []
    binary = False
    changed = 0
    odd = None
    old = new = 0  # lines the open hunk still holds
    # Split where git does: at a line feed, and nowhere else.
    for line in patch.split("\n"):
        if (old or new) and line[:1] in (" ", "+", "-", "\\", ""):
            # A line of a file's text, by the hunk's own count, as git
            # counts it. It is never a header, whatever it looks like.
            if line[:1] == "+":
                added.append(line[1:])
                changed += 1
                new -= 1
            elif line[:1] == "-":
                changed += 1
                old -= 1
            elif line[:1] != "\\":
                old, new = old - 1, new - 1
            old, new = max(old, 0), max(new, 0)
            continue
        old = new = 0
        hunk = HUNK.match(line)
        if hunk:
            old, new = (int(n) if n is not None else 1 for n in hunk.groups())
        elif line.startswith("diff --git "):
            rest = line[len("diff --git "):]
            found = header_paths(rest)
            if '"' in rest or not rest.startswith("a/"):
                odd = odd or "a file header git would read differently"
            if found is not None:
                paths.add(found)
        elif line.startswith(("--- ", "+++ ")):
            # Git takes the file's name from these lines when the header's
            # two names differ.
            name = line[4:].split("\t")[0]
            if name == "/dev/null":
                continue
            if name[:2] not in ("a/", "b/"):
                odd = odd or "a file name git would read differently"
                continue
            paths.add(name[2:])
        elif line.startswith(("rename from ", "rename to ", "copy from ",
                              "copy to ")):
            name = line.split(" ", 2)[2]
            if name.startswith('"'):
                odd = odd or "a file name git would read differently"
            paths.add(name)
        elif line.startswith(("old mode ", "new mode ", "new file mode ",
                              "deleted file mode ")):
            modes.append(line)
        elif line.startswith("GIT binary patch") or (
                line.startswith("Binary files ") and line.endswith(" differ")):
            binary = True
        elif line.startswith("+"):
            # Past the hunk's count git would not apply it; count it anyway.
            added.append(line[1:])
            changed += 1
        elif line.startswith("-"):
            changed += 1
    return {"paths": sorted(paths), "modes": modes, "added": added,
            "binary": binary, "changed": changed, "odd": odd}


def check_patch(patch, protected):
    """Return the first rule the patch breaks, or None. Pure; no I/O."""
    if not patch.strip():
        return "the patch is empty"
    if len(patch.encode()) > MAX_PATCH_BYTES:
        return f"the patch is larger than {MAX_PATCH_BYTES} bytes"
    parsed = parse_patch(patch)
    if parsed["odd"]:
        return f"the patch has {parsed['odd']}"
    if parsed["binary"]:
        return "the patch changes a binary file"
    for line in parsed["modes"]:
        mode = line.rsplit(" ", 1)[-1]
        if line.startswith(("old mode", "new mode")):
            return "the patch changes a file mode"
        if line.startswith("new file mode") and mode != "100644":
            kind = {"120000": "a symlink", "160000": "a submodule"}.get(
                mode, f"a file with mode {mode}")
            return f"the patch adds {kind}"
    if len(parsed["paths"]) > MAX_FILES:
        return f"the patch touches more than {MAX_FILES} files"
    if parsed["changed"] > MAX_CHANGED_LINES:
        return f"the patch changes more than {MAX_CHANGED_LINES} lines"
    for path in parsed["paths"]:
        if ".." in path.split("/") or path.startswith("/"):
            return "the patch has a path outside the repository"
        if is_protected(path, protected):
            return f"the patch touches a protected path ({path})"
    # A credential shape in an added line stops the push: the patch would
    # carry it to a public pull request. The pinned scanner in the workflow
    # covers the long tail.
    for line in parsed["added"]:
        what = hive_secrets.find_secret(line)
        if what:
            return f"the patch adds what looks like {what}"
    return None


def criterion_line(c):
    box = "x" if c["status"] == "met" else " "
    return f"- [{box}] {c['criterion']} ({c['status']}: {c['evidence']})"


def declined_line(d):
    return f"- Declined: {d['finding']} ({d['reason']})"


def check_line(line):
    """Reject HTML or a mention in a rendered line that joins validated fields. Each field
    passed code_spans=True alone, but backticks pair across the whole line, so
    the exemption holds only if the line as rendered passes too."""
    masked = hp.code_spans_masked(line)
    if hp.MENTION.search(masked):
        raise hp.Rejected("a rendered line contains an @-mention")
    if hp.HTML.search(masked):
        raise hp.Rejected("a rendered line contains HTML")
    return line


def check_fields(fields):
    """Return clean fields, or raise hp.Rejected. The think job's schema
    promise came from the AI step, so it is checked again here."""
    if not isinstance(fields, dict):
        raise hp.Rejected("the Builder's output is not an object")
    expected = {"title", "pr_title", "summary", "criteria", "tests", "findings_addressed",
                "findings_declined", "question"}
    if set(fields) != expected:
        raise hp.Rejected("the Builder's output has missing or unexpected fields")

    def items(key, limit):
        value = fields[key]
        if not isinstance(value, list):
            raise hp.Rejected(f"{key} is not a list")
        if len(value) > limit:
            raise hp.Rejected(f"{key} has too many items")
        return value

    title = hp.check_text("title", fields["title"], MAX_LEN["title"])
    if not title or "\n" in title:
        raise hp.Rejected("title is empty or more than one line")
    pr_title = hp.check_text("pr_title", fields["pr_title"],
                             MAX_LEN["pr_title"])
    if not pr_title or "\n" in pr_title:
        raise hp.Rejected("pr_title is empty or more than one line")
    criteria = []
    for c in items("criteria", MAX_ITEMS["criteria"]):
        if not isinstance(c, dict) or set(c) != {"criterion", "status",
                                                 "evidence"}:
            raise hp.Rejected("a criteria entry is malformed")
        if c["status"] not in CRITERION_STATUS:
            raise hp.Rejected("a criteria status is not one of "
                              + ", ".join(CRITERION_STATUS))
        criteria.append({
            "criterion": hp.check_text("criterion", c["criterion"],
                                       MAX_LEN["criterion"], code_spans=True),
            "status": c["status"],
            "evidence": hp.check_text("evidence", c["evidence"],
                                      MAX_LEN["evidence"], code_spans=True)})
        check_line(criterion_line(criteria[-1]))
    declined = []
    for d in items("findings_declined", MAX_ITEMS["declined"]):
        if not isinstance(d, dict) or set(d) != {"finding", "reason"}:
            raise hp.Rejected("a declined finding is malformed")
        declined.append({
            "finding": hp.check_text("finding", d["finding"],
                                     MAX_LEN["finding"], code_spans=True),
            "reason": hp.check_text("reason", d["reason"], MAX_LEN["reason"],
                                    code_spans=True)})
        check_line(declined_line(declined[-1]))
    return {
        "title": title,
        "pr_title": pr_title,
        "summary": hp.check_text("summary", fields["summary"],
                                 MAX_LEN["summary"]),
        "criteria": criteria,
        "tests": hp.check_text("tests", fields["tests"], MAX_LEN["tests"]),
        "findings_addressed": [
            hp.check_text("finding", f, MAX_LEN["finding"])
            for f in items("findings_addressed", MAX_ITEMS["addressed"])],
        "findings_declined": declined,
        "question": hp.check_text("question", fields["question"],
                                  MAX_LEN["question"]),
    }


def plain_title(title):
    """The title without a conventional-commit prefix, its first letter
    capitalized; unchanged when it has no prefix. For a repository whose
    policy sets `builder.pr_title = "plain"`."""
    match = COMMIT_PREFIX.match(title)
    if not match:
        return title
    rest = title[match.end():]
    return rest[:1].upper() + rest[1:]


def render_body(clean, number, run_url, dry_run=False, rework_round=None):
    """The post shape of decision 0021, in order: marker, headline, Action
    needed (only for a question), summary, key points, details, footer. The
    details tag lines are frame HTML on lines of their own."""
    if rework_round is not None:
        headline = (f"**Builder: rework round {rework_round} of "
                    f"{MAX_REWORK_ROUNDS} pushed.**")
    elif dry_run:
        headline = f"**Builder: dry run; would open a pull request for #{number}.**"
    else:
        headline = f"**Builder: opened this pull request for #{number}.**"
    lines = [MARKER, headline]
    if clean["question"]:
        lines += ["", f"**Action needed (maintainer).** {clean['question']}"]
    lines += ["", f"**Summary.** {clean['summary']}"]
    if clean["criteria"]:
        lines += ["", "**Acceptance criteria** (the Builder's claim; CI and "
                  "review are the check)"]
        for c in clean["criteria"]:
            lines.append(criterion_line(c))
    lines += ["", "<details>", "<summary>Tests and self-review</summary>", "",
              f"**Tests.** {clean['tests']}"]
    if clean["findings_addressed"] or clean["findings_declined"]:
        lines += ["", "**Self-review** (one panel review round)"]
        lines += [f"- Addressed: {f}" for f in clean["findings_addressed"]]
        lines += [declined_line(d) for d in clean["findings_declined"]]
    lines += ["", "</details>"]
    if not dry_run and rework_round is None:
        lines += ["", f"Closes #{number}"]
    lines += ["", f"<sub>[Workflow run]({run_url})</sub>"]
    return "\n".join(lines) + "\n"


def backticked(paths):
    return ", ".join(f"`{p}`" for p in paths)


def make_plan(patch, fields, number, protected, run_url, think_result="success",
              scanner_result="success", dry_run=False, rework_round=None,
              error=None, unresolved=(), workflow_changes=(),
              pr_title_rule="any"):
    """The act job's decision: pr or reject. Pure; no I/O. `error` is the
    think session's error type, if it reported one. `unresolved` lists the
    files a rework's merge left in conflict; `workflow_changes`, the
    workflow files that stopped the merge. `pr_title_rule` is the
    policy's `builder.pr_title`: under "plain" a prefixed pull request title
    is rewritten, and `retitled` keeps the title the Builder gave."""
    if workflow_changes:
        return {"action": "reject",
                "reason": "the default branch changed workflow files ("
                + backticked(workflow_changes) + "), and the Builder App "
                "can't push a merge that carries them: a person must merge "
                "the default branch into the pull request's branch"}
    conflicts = ("the merge of the default branch left conflicts in "
                 + backticked(unresolved)) if unresolved else None
    if think_result != "success":
        plan = hp.think_failure(think_result, error)
        if conflicts:
            plan["reason"] += f"; {conflicts}"
        return plan
    if conflicts:
        return {"action": "reject", "reason": conflicts}
    if scanner_result != "success":
        return {"action": "reject",
                "reason": "the secret scanner flagged the patch"}
    why = check_patch(patch, protected)
    if why:
        return {"action": "reject", "reason": why}
    try:
        clean = check_fields(fields)
    except hp.Rejected as err:
        return {"action": "reject", "reason": str(err)}
    pr_title = clean["pr_title"]
    if pr_title_rule == "plain":
        pr_title = plain_title(pr_title)
    plan = {"action": "pr", "title": clean["title"],
            "pr_title": pr_title,
            "branch": f"{BRANCH_PREFIX}{number}",
            "body": render_body(clean, number, run_url, dry_run, rework_round)}
    if pr_title != clean["pr_title"]:
        plan["retitled"] = clean["pr_title"]
    if rework_round is not None:
        plan["round"] = rework_round
    return plan


FAILED_RETRY = (f"remove `{hp.HUMAN_LABEL}` and add `{READY_LABEL}` (or "
                f"`{REWORK_LABEL}` for a rework).")


def rejection_comment(reason, run_url, retry_label=READY_LABEL,
                      session_error=None):
    if session_error == hp.BILLING_ERROR:
        action = hp.billing_action(
            f"remove `{hp.HUMAN_LABEL}` and add `{retry_label}`.")
    else:
        action = (f"**Action needed (maintainer).** The reason: {reason}. "
                  f"Then remove `{hp.HUMAN_LABEL}` and add `{retry_label}` to "
                  f"retry.")
    return (f"{MARKER}\n**Builder: stopped before pushing.**\n\n{action}\n\n"
            f"<sub>[Workflow run]({run_url})</sub>\n")


def changed_comment(reason, run_url):
    return (f"{MARKER}\n**Builder: stopped, the issue is not as it was "
            f"approved.**\n\n"
            f"**Action needed (maintainer).** Read the issue as it is now, "
            f"and edit out anything that should not be there. To go on, "
            f"remove `{hp.HUMAN_LABEL}` and add `{READY_LABEL}`, or "
            f"`{REWORK_LABEL}` if its pull request is open. "
            f"The reason: {reason}.\n\n"
            f"<sub>[Workflow run]({run_url})</sub>\n")


def cap_comment(reason, run_url):
    return (f"{MARKER}\n**Builder: won't start another rework.**\n\n"
            f"**Action needed (maintainer).** Decide what happens next. "
            f"The reason: {reason}.\n\n"
            f"<sub>[Workflow run]({run_url})</sub>\n")


def failed_comment(run_url, session_error=None):
    """The act job failed before it could push or report. Nothing was
    pushed. Written by the workflow's failure step, through `post`."""
    action = hp.failed_action(FAILED_RETRY, session_error)
    return (f"{MARKER}\n**Builder: failed before pushing.**\n\n{action}\n\n"
            f"**Summary.** Nothing was pushed.\n\n"
            f"<sub>[Workflow run]({run_url})</sub>\n")


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True)


def git_out(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout


# --- the default branch, for a rework (decision 0027) ----------------------

# The think job's local merge commit never leaves the runner.
LOCAL_IDENTITY = {"GIT_AUTHOR_NAME": "hive", "GIT_AUTHOR_EMAIL": "hive@invalid",
                  "GIT_COMMITTER_NAME": "hive",
                  "GIT_COMMITTER_EMAIL": "hive@invalid"}
CONFLICT_MARKER = re.compile(rb"^(<<<<<<<|>>>>>>>)( |\r?$)", re.M)
# GitHub refuses a push from an App without the workflows permission when
# it updates a workflow file, a merge commit's included.
WORKFLOWS = ".github/workflows/"


def start_merge(workdir, sha):
    """Merge `sha` into HEAD without committing, as a merge and never a
    rebase, and stage the result, conflict markers and all. Returns the
    conflicted paths and the staged tree."""
    # Exit 1 means conflicts; MERGE_HEAD tells them from a failed merge.
    subprocess.run(["git", "merge", "--no-ff", "--no-commit", "--quiet", sha],
                   cwd=workdir, env={**os.environ, **LOCAL_IDENTITY})
    if subprocess.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"],
                      cwd=workdir, capture_output=True).returncode:
        raise SystemExit(f"could not merge {sha}")
    conflicts = sorted(set(filter(None, git_out(
        "diff", "--name-only", "-z", "--diff-filter=U", cwd=workdir
    ).split("\0"))))
    git("add", "-A", cwd=workdir)
    return conflicts, git_out("write-tree", cwd=workdir).strip()


def write_lines(path, lines):
    with open(path, "w") as f:
        f.write("".join(f"{line}\n" for line in lines))


def read_lines(path):
    try:
        with open(path) as f:
            return [line for line in f.read().splitlines() if line]
    except FileNotFoundError:
        return []


def merge_default(workdir, ref, out):
    """Think job: merge the default branch into the pull request's branch
    and commit it locally, so the session starts from the merge and its
    patch holds only its own changes. Writes merge-sha, merge-tree,
    conflicts and patch-base to `out`. Does nothing when the branch already
    holds the default branch. When the default branch changed a workflow
    file since the fork, it doesn't merge and writes the files to
    workflow-changes instead."""
    sha = git_out("rev-parse", "--verify", f"{ref}^{{commit}}",
                  cwd=workdir).strip()
    if subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"],
                      cwd=workdir).returncode == 0:
        print(f"up to date with {ref}")
        return
    workflows = sorted(set(filter(None, git_out(
        "diff", "--name-only", "-z", f"HEAD...{sha}", "--", WORKFLOWS,
        cwd=workdir).split("\0"))))
    if workflows:
        write_lines(os.path.join(out, "workflow-changes"), workflows)
        print(f"not merging {ref}: it changed {', '.join(workflows)}")
        return
    conflicts, tree = start_merge(workdir, sha)
    subprocess.run(["git", "commit", "--quiet", "--no-verify", "-m",
                    f"Merge {sha} (local to the think job)"],
                   cwd=workdir, check=True, env={**os.environ, **LOCAL_IDENTITY})
    write_lines(os.path.join(out, "merge-sha"), [sha])
    write_lines(os.path.join(out, "merge-tree"), [tree])
    write_lines(os.path.join(out, "conflicts"), conflicts)
    write_lines(os.path.join(out, "patch-base"),
                [git_out("rev-parse", "HEAD", cwd=workdir).strip()])
    print(f"merged {ref} ({sha})" + (
        f"; conflicts in {len(conflicts)} file(s)" if conflicts else ""))


def redo_merge(workdir, out):
    """Act job: repeat the think job's merge on the base commit, so the
    patch applies to the same tree and the commit becomes a merge commit."""
    shas = read_lines(os.path.join(out, "merge-sha"))
    if not shas:
        return
    _, tree = start_merge(workdir, shas[0])
    expected = read_lines(os.path.join(out, "merge-tree"))
    if [tree] != expected:
        raise SystemExit(f"the merge of {shas[0]} gave tree {tree}, not the "
                         f"think job's {expected}")


def unresolved(workdir, paths, base, patch_path):
    """The conflicted paths the session left unresolved: those that still
    hold a conflict marker, and those it never changed from `base`, the
    merge commit. A modify/delete or binary conflict leaves no marker, so
    an unchanged file there is git's pick, not the session's.

    The patch is the session's, so none of it becomes a file here. Git
    applies it to an index of its own, and the result is read from git's
    object store. A patch that does not apply leaves every path unresolved,
    and so does a path that is no longer an ordinary file."""
    with tempfile.TemporaryDirectory() as scratch:
        # A conflicted path is a name, not a pattern.
        env = {**os.environ, "GIT_INDEX_FILE": os.path.join(scratch, "index"),
               "GIT_LITERAL_PATHSPECS": "1"}

        def run(*args, text=True):
            return subprocess.run(["git", *args], cwd=workdir, env=env,
                                  capture_output=True, text=text)

        if (run("read-tree", base).returncode
                or run("apply", "--cached", "--whitespace=nowarn",
                       os.path.abspath(patch_path)).returncode):
            return list(paths)
        left = []
        for path in paths:
            entry = run("ls-files", "-s", "--", path).stdout.split()
            if not entry:
                continue  # deleted: the session's decision
            mode, blob = entry[0], entry[1]
            before = run("rev-parse", "-q", "--verify", f"{base}:{path}")
            if (mode not in ("100644", "100755")
                    or blob == before.stdout.strip()
                    or CONFLICT_MARKER.search(
                        run("cat-file", "blob", blob, text=False).stdout)):
                left.append(path)
        return left


def staged_beyond(workdir, patch_path, before):
    """What git staged that the patch's checks did not see, or None. The
    checks read the patch's text and git reads it its own way; this asks
    git what it did since the tree `before`, so a difference between the
    two stops the commit."""
    with open(patch_path, encoding="utf-8", errors="replace", newline="") as f:
        checked = set(parse_patch(f.read())["paths"])
    raw = git_out("diff", "--cached", "--raw", "--no-renames", "--no-abbrev",
                  "-z", before, cwd=workdir).split("\0")
    entries = [(*meta.lstrip(":").split(" ")[:2], path)
               for meta, path in zip(raw[0::2], raw[1::2])]
    # A renamed program shows here as one program gone and one added.
    programs = sum(new == "000000" and old == "100755" for old, new, _ in entries)
    for old_mode, new_mode, path in entries:
        if path not in checked:
            return "git staged a path the checks did not see"
        if new_mode in ("100644", "000000"):
            continue
        if new_mode == "100755" and old_mode == "000000" and programs:
            programs -= 1
        elif new_mode != "100755" or new_mode != old_mode:
            # A link or a submodule, also one that was there before, or a
            # new or changed mode.
            return f"git staged a file with mode {new_mode}"
    return None


def commit_patch(workdir, patch_path, title, number, author):
    """Apply the patch in the base checkout and commit it as the Builder.
    The patch path may be relative to the caller's directory, not workdir.
    With a merge in progress (a rework), the commit is a merge commit."""
    name, email = author
    before = git_out("write-tree", cwd=workdir).strip()
    git("apply", "--index", "--whitespace=nowarn", os.path.abspath(patch_path),
        cwd=workdir)
    why = staged_beyond(workdir, patch_path, before)
    if why:
        raise SystemExit(f"the patch was not committed: {why}")
    message = f"{title}\n\nBuilt by the hive Builder for #{number}.\n"
    merging = subprocess.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"],
                             cwd=workdir, capture_output=True, text=True)
    if merging.returncode == 0:
        message += (f"Merges the default branch at {merging.stdout.strip()}, "
                    f"with any conflicts resolved.\n")
    # Git's identity variables beat `-c`, so set them in the subprocess env
    # to make the result independent of the caller's environment.
    env = {**os.environ,
           "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
           "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email}
    subprocess.run(["git", "commit", "--quiet", "-F", "-"],
                   cwd=workdir, check=True, text=True, input=message, env=env)


def apply_plan(plan, repo, number, run_url, workdir, patch_path, author,
               pr=None, rework=False):
    """Push and open (or update) the pull request, or flag a human. Uses
    GH_TOKEN (the Builder App's token) for gh and for the push."""
    issue = str(number)
    if plan["action"] == "skip":
        # The stop switch: write nothing, not even a label (0023).
        print(f"skip: {plan['reason']}")
        return
    if plan["action"] == "reject":
        hp.gh("issue", "edit", issue, "--repo", repo, "--add-label",
              hp.HUMAN_LABEL, "--remove-label", CLAIM_LABEL)
        retry = REWORK_LABEL if rework else READY_LABEL
        subprocess.run(["gh", "issue", "comment", issue, "--repo", repo,
                        "--body-file", "-"], check=True, text=True,
                       input=rejection_comment(plan["reason"], run_url, retry,
                                               plan.get("session_error")))
        print("reject: done")
        return
    if plan["action"] != "pr":
        raise SystemExit(f"unknown plan action {plan['action']!r}")
    commit_patch(workdir, patch_path, plan["title"], number, author)
    token = os.environ["GH_TOKEN"]
    auth = subprocess.run(["base64", "-w0"], input=f"x-access-token:{token}",
                          capture_output=True, text=True, check=True).stdout
    # A new build owns its branch; a rework only adds commits (0012), so a
    # branch that moved since the think job began makes the push fail.
    force = [] if "round" in plan else ["--force"]
    git("-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {auth}",
        "push", *force, f"https://github.com/{repo}.git",
        f"HEAD:refs/heads/{plan['branch']}", cwd=workdir)
    if "round" in plan:
        subprocess.run(["gh", "pr", "comment", str(pr), "--repo", repo,
                        "--body-file", "-"], check=True, text=True,
                       input=plan["body"])
    else:
        subprocess.run(["gh", "pr", "create", "--repo", repo, "--head",
                        plan["branch"], "--title", plan["pr_title"],
                        "--body-file", "-"],
                       check=True, text=True, input=plan["body"])
    hp.gh("issue", "edit", issue, "--repo", repo, "--add-label", REVIEW_LABEL,
          "--remove-label", CLAIM_LABEL)
    print("pr: done")


def plan_record(plan, number, stage, think_result=None, usage=None):
    fields = {"role": "builder", "stage": stage, "issue": number,
              "action": plan["action"]}
    if plan["action"] in ("reject", "skip", "cap", "failed"):
        fields["reason"] = plan["reason"]
    if think_result is not None:
        fields["think_result"] = think_result
    if usage is not None:
        fields["usage"] = usage
    return fields


def permission_of(repo, actor):
    login, account_type = actor if actor else (None, None)
    return fetch_permission(repo, login) if login and account_type == "User" \
        else None


def run_gate(args):
    """Decide build, rework, cap or skip, and write mode, pr and round for the
    workflow. Exit 3 means skip."""
    halt = hp.fetch_halt(args.repo, "builder")
    if halt:
        if args.output:
            with open(args.output, "a") as f:
                f.write("mode=skip\npr=\nround=0\n")
        print(f"skip: {halt}")
        hp.emit_record("run", args.repo, plan_record(
            {"action": "skip", "reason": halt}, args.issue, "gate"))
        return 3
    issue = fetch_issue(args.repo, args.issue)
    names = hp.label_names(issue)
    prs = fetch_open_builder_prs(args.repo, args.issue)
    pr = prs[0]["number"] if prs else None
    rounds = 0
    if REWORK_LABEL in names and READY_LABEL not in names:
        events = fetch_label_events(args.repo, args.issue, REWORK_LABEL)
        rounds = len(events)
        if args.dry_run:
            mode, why = ("rework", None) if pr else (
                "skip", "there is no open Builder pull request to rework")
        else:
            by = events[-1] if events else None
            review_issue, review_bad = (
                fetch_review_request(args.repo, args.review_url)
                if args.review_url else (None, None))
            if args.review_url and not review_bad and review_issue != args.issue:
                review_bad = "the review is on another issue's pull request"
            mode, why = rework_gate(issue, by, permission_of(args.repo, by),
                                    prs, rounds, read_list(args.trusted_apps),
                                    bool(args.review_url) and not review_bad)
            if mode == "skip" and review_bad:
                why = f"{why}; the review doesn't count: {review_bad}"
            if mode == "rework":
                stops = as_approved(fetch_history(args.repo, args.issue))[1]
                if stops:
                    mode, why = "changed", "; ".join(stops)
    elif args.dry_run:
        mode, why = ("build", None) if issue.get("state") == "OPEN" else (
            "skip", "issue is not open")
    else:
        events = fetch_label_events(args.repo, args.issue, READY_LABEL)
        by = events[-1] if events else None
        why = gate(issue, by, permission_of(args.repo, by), prs,
                   has_mise_config(args.repo))
        mode = "skip" if why else "build"
        if not why:
            why = "; ".join(as_approved(
                fetch_history(args.repo, args.issue))[1])
            if why:
                mode = "changed"
            else:
                why = fetch_limit_reason(args.repo, args.issue,
                                         args.max_in_flight)
                mode = "skip" if why else "build"
    if args.output:
        with open(args.output, "a") as f:
            f.write(f"mode={mode}\npr={pr or ''}\nround={rounds}\n")
            if mode == "changed":
                f.write(f"why={why}\n")
    if mode == "changed":
        # Not a quiet skip: the claim job moves the issue to a person.
        print(f"changed: {why}")
        hp.emit_record("run", args.repo, plan_record(
            {"action": "changed", "reason": why}, args.issue, "gate"))
        return 0
    if mode == "skip":
        print(f"skip: {why}")
        hp.emit_record("run", args.repo, plan_record(
            {"action": "skip", "reason": why}, args.issue, "gate"))
        return 3
    if mode == "cap":
        print(f"cap: {why}")
        hp.emit_record("run", args.repo, plan_record(
            {"action": "cap", "reason": why}, args.issue, "gate"))
        return 0
    print(f"{mode}" + (f" round {rounds} of PR #{pr}" if mode == "rework" else ""))
    return 0


def run_relay(args):
    """Decide whether a review moves its issue to `rework`, and write the
    issue and the state labels it leaves (`from`, which the workflow puts
    back if the Builder dispatch fails) for the workflow. Exit 3 means
    nothing to do."""
    number, why, issue = None, hp.fetch_halt(args.repo, "builder"), None
    if not why:
        number, why = fetch_review_request(args.repo, args.review_url)
    if not why:
        issue = fetch_issue(args.repo, number)
        why = relay_why(issue)
    if why:
        print(f"skip: {why}")
        hp.emit_record("run", args.repo, plan_record(
            {"action": "skip", "reason": why}, number, "relay"))
        return 3
    if args.output:
        with open(args.output, "a") as f:
            leaves = sorted(hp.label_names(issue) & {REVIEW_LABEL,
                                                     INSPECTED_LABEL})
            f.write(f"issue={number}\nfrom={','.join(leaves)}\n")
    print(f"relay: issue #{number} to {REWORK_LABEL}")
    hp.emit_record("run", args.repo, plan_record(
        {"action": "relay"}, number, "relay"))
    return 0


def read_list(text):
    return tuple(p.strip() for p in (text or "").split(",") if p.strip())


def read_protected(extra):
    return PROTECTED_FLOOR + read_list(extra)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    g = sub.add_parser("gate")
    g.add_argument("--repo", required=True)
    g.add_argument("--issue", type=int, required=True)
    g.add_argument("--dry-run", action="store_true",
                   help="skip the label and author checks (development runs)")
    g.add_argument("--trusted-apps", default="",
                   help="comma-separated App slugs whose rework label counts")
    g.add_argument("--review-url", default="",
                   help="the review a relay dispatch names; read back and "
                   "checked before its rework counts")
    g.add_argument("--output", default=None,
                   help="file to append mode, pr and round to ($GITHUB_OUTPUT)")
    g.add_argument("--max-in-flight", type=int, default=0,
                   help="skip a new build while this many issues are in "
                   "flight; 0 is no limit")
    v = sub.add_parser("relay", help="exit 3 unless a review moves its "
                       "issue to rework")
    v.add_argument("--repo", required=True)
    v.add_argument("--review-url", required=True)
    v.add_argument("--output", default=None,
                   help="file to append the issue to ($GITHUB_OUTPUT)")
    c = sub.add_parser("context")
    c.add_argument("--repo", required=True)
    c.add_argument("--issue", type=int, required=True)
    c.add_argument("--pr", type=int, default=None,
                   help="for a rework: the pull request whose review to include")
    c.add_argument("--trusted-apps", default="",
                   help="comma-separated slugs of hive's reviewer Apps: a "
                   "rework reads what they wrote")
    c.add_argument("--review-url", default="",
                   help="for a rework a maintainer's review started: that "
                   "review's web URL")
    c.add_argument("--dry-run", action="store_true",
                   help="read the issue as it is, approved or not")
    c.add_argument("--out", required=True)
    p = sub.add_parser("preflight")
    p.add_argument("--repo", default=None,
                   help="read the stop switch here before anything is written; "
                   "required unless --dry-run")
    p.add_argument("--issue", type=int, required=True)
    p.add_argument("--patch", required=True)
    p.add_argument("--fields", required=True)
    p.add_argument("--protected", default="",
                   help="comma-separated extra protected paths or globs")
    p.add_argument("--pr-title", default="any", choices=("any", "plain"),
                   help="the policy's builder.pr_title rule")
    p.add_argument("--run-url", required=True)
    p.add_argument("--think-result", default="success")
    p.add_argument("--scanner-result", default="success")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--round", type=int, default=None,
                   help="the rework round, for a rework run")
    p.add_argument("--unresolved", default=None,
                   help="file listing the files a rework's merge left in "
                   "conflict")
    p.add_argument("--workflow-changes", default=None,
                   help="file listing the workflow files that stopped a "
                   "rework's merge")
    p.add_argument("--usage-env", default="THINK_USAGE",
                   help="environment variable holding the think job's usage, "
                   "which may name a session error")
    p.add_argument("--out", required=True)
    o = sub.add_parser("post", help="print a post the workflow writes itself")
    o.add_argument("--kind", required=True,
                   choices=("cap", "changed", "failed"))
    o.add_argument("--reason", default="", help="for changed: the gate's why")
    o.add_argument("--run-url", required=True)
    o.add_argument("--think-result", default=None,
                   help="a session error is named only if this isn't success")
    o.add_argument("--usage-env", default="THINK_USAGE")
    r = sub.add_parser("record", help="print a record for a failed act job, "
                       "so the think job's cost is never lost")
    r.add_argument("--repo", required=True)
    subject = r.add_mutually_exclusive_group(required=True)
    subject.add_argument("--issue", type=int)
    subject.add_argument("--pr", type=int,
                         help="for an Inspector run on a pull request that "
                         "has no issue")
    r.add_argument("--role", required=True,
                   choices=("builder", "inspector", "judge"))
    r.add_argument("--reason", required=True)
    r.add_argument("--think-result", default=None)
    r.add_argument("--usage-env", default="THINK_USAGE")
    h = sub.add_parser("halt", help="exit 3 if the stop switch stops the "
                       "Builder, for a job that writes before the act job")
    h.add_argument("--repo", required=True)
    h.add_argument("--issue", type=int, required=True)
    h.add_argument("--stage", required=True)
    h.add_argument("--max-in-flight", type=int, default=0,
                   help="for a new build: also exit 3 while this many issues "
                   "are in flight; 0 is no limit")
    m = sub.add_parser("merge", help="merge the default branch into a "
                       "rework's checkout, before the session")
    m.add_argument("--workdir", required=True)
    m.add_argument("--ref", required=True, help="the default branch's ref")
    m.add_argument("--out", required=True)
    u = sub.add_parser("unresolved", help="write the merged files that "
                       "still hold conflict markers to OUT/unresolved")
    u.add_argument("--workdir", required=True)
    u.add_argument("--out", required=True)
    u.add_argument("--patch", required=True)
    rm = sub.add_parser("remerge", help="repeat the think job's merge on "
                        "the base commit")
    rm.add_argument("--workdir", required=True)
    rm.add_argument("--out", required=True)
    a = sub.add_parser("apply")
    a.add_argument("--repo", required=True)
    a.add_argument("--issue", type=int, required=True)
    a.add_argument("--plan", required=True)
    a.add_argument("--patch", required=True)
    a.add_argument("--workdir", required=True)
    a.add_argument("--author-name", required=True)
    a.add_argument("--author-email", required=True)
    a.add_argument("--run-url", required=True)
    a.add_argument("--pr", type=int, default=None)
    a.add_argument("--rework", action="store_true")
    a.add_argument("--think-result", default=None)
    a.add_argument("--usage-env", default="THINK_USAGE")
    args = parser.parse_args(argv)
    if args.command == "preflight" and not args.repo and not args.dry_run:
        parser.error("preflight needs --repo to read the stop switch, "
                     "unless --dry-run")

    if args.command == "gate":
        return run_gate(args)

    if args.command == "relay":
        return run_relay(args)

    if args.command == "halt":
        why = hp.fetch_halt(args.repo, "builder") or fetch_limit_reason(
            args.repo, args.issue, args.max_in_flight)
        if not why:
            return 0
        print(f"skip: {why}")
        hp.emit_record("run", args.repo, plan_record(
            {"action": "skip", "reason": why}, args.issue, args.stage))
        return 3

    if args.command == "merge":
        merge_default(args.workdir, args.ref, args.out)
        return 0

    if args.command == "unresolved":
        conflicts = read_lines(os.path.join(args.out, "conflicts"))
        left = unresolved(args.workdir, conflicts, read_lines(
            os.path.join(args.out, "patch-base"))[0],
            args.patch) if conflicts else []
        write_lines(os.path.join(args.out, "unresolved"), left)
        print(f"unresolved: {', '.join(left) or 'none'}")
        return 0

    if args.command == "remerge":
        redo_merge(args.workdir, args.out)
        return 0

    if args.command == "post":
        if args.kind == "cap":
            body = cap_comment(CAP_REASON, args.run_url)
        elif args.kind == "changed":
            body = changed_comment(args.reason, args.run_url)
        else:
            body = failed_comment(args.run_url, hp.post_session_error(
                args.think_result, os.environ.get(args.usage_env)))
        sys.stdout.write(body)
        return 0

    if args.command == "record":
        fields = plan_record({"action": "failed", "reason": args.reason},
                             args.issue, "act", args.think_result,
                             hp.parse_usage(os.environ.get(args.usage_env)))
        fields["role"] = args.role
        if args.pr is not None:
            del fields["issue"]
            fields["pr"] = args.pr
        hp.emit_record("run", args.repo, fields)
        return 0

    if args.command == "context":
        history = fetch_history(args.repo, args.issue, args.dry_run)
        review = None
        if args.pr:
            # The named review counts only if GitHub's answer says it is a
            # maintainer's request for changes on this issue's pull request.
            named = None
            if args.review_url:
                review_issue, bad = fetch_review_request(args.repo,
                                                         args.review_url)
                if not bad and review_issue == args.issue:
                    named = parse_review_url(args.review_url)[2]
            review = review_as_approved(
                args.pr, fetch_review(args.repo, args.pr), history,
                read_list(args.trusted_apps), named, args.dry_run)
        comments, stops = as_approved(history, args.dry_run)
        if stops:
            # The gate checked this too; the issue changed since.
            return stop(stops)
        note_left_out(history, comments)
        # The session reads each text as its page shows it.
        context = hive_shown.show_context(build_context(
            as_read(fetch_issue(args.repo, args.issue), history),
            comments, review))
        with open(args.out, "w") as f:
            json.dump(context, f, indent=2)
        return 0

    if args.command == "preflight":
        try:
            # newline="": a carriage return in a file's text stays one.
            with open(args.patch, encoding="utf-8", errors="replace",
                      newline="") as f:
                patch = f.read()
        except FileNotFoundError:
            patch = ""
        try:
            with open(args.fields) as f:
                fields = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            fields = None
        # Only a dry run, which writes nothing, may leave the switch unread.
        halt = hp.fetch_halt(args.repo, "builder") if args.repo else None
        if halt:
            result = {"action": "skip", "reason": halt}
        else:
            result = make_plan(patch, fields, args.issue,
                               read_protected(args.protected), args.run_url,
                               args.think_result, args.scanner_result,
                               args.dry_run, args.round,
                               hp.session_error(os.environ.get(args.usage_env)),
                               read_lines(args.unresolved) if args.unresolved
                               else (),
                               read_lines(args.workflow_changes)
                               if args.workflow_changes else (),
                               args.pr_title)
        with open(args.out, "w") as f:
            json.dump(result, f, indent=2)
        if "retitled" in result:
            print(f"pr_title: rewrote {result['retitled']!r} as "
                  f"{result['pr_title']!r} (builder.pr_title is plain)")
        print(f"{result['action']}: {result.get('reason', 'ok')}")
        return 0

    with open(args.plan) as f:
        plan = json.load(f)
    apply_plan(plan, args.repo, args.issue, args.run_url, args.workdir,
               args.patch, (args.author_name, args.author_email), args.pr,
               args.rework)
    hp.emit_record("run", args.repo, plan_record(
        plan, args.issue, "act", args.think_result,
        hp.parse_usage(os.environ.get(args.usage_env))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
