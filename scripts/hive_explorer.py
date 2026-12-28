#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Mechanical steps for the Explorer role (0031). No AI here.

  context  The gate: fetch the open issues and those closed as not planned
           into the JSON file the Explorer reads. Exits 3 when the role is
           stopped or the ceiling of open source:explorer issues is reached.
  plan     Validate the Explorer's recommendations against freshly fetched
           issues and apply the flood limits: drop duplicates, then keep at
           most MAX_PER_RUN. Writes a plan: skip, open, or reject.
  apply    Open each planned issue with gh, labeled source:explorer only.

The act script, not the model, holds the authority to open an issue.
Everything the recommendations contain is untrusted. Stdlib only.
"""

import argparse
import json
import os
import re
import subprocess
import sys

import hive_planner as hp
import hive_shown
import hive_screen as hs
from hive_reconcile import gh_lines

ROLE = "explorer"
LABEL = "source:explorer"
# The flood limits, fixed by 0031. A change needs a new record.
MAX_PER_RUN = 3
MAX_OPEN = 3
# The days the schedule in the Explorer's workflow runs, as cron weekdays
# (Sunday is 0): Monday and Thursday, so no two runs fall inside the
# pre-screen's 24-hour author window (hive_screen.AUTHOR_WINDOW).
CRON_WEEKDAYS = (1, 4)

# The kinds of recommendation, also the schema's enum. Each slice adds its own.
KINDS = {
    "untested-code": "code with no test",
    "unchecked-behavior": "a behavior no test checks",
}
MAX_ITEMS = 10
MAX_LEN = {"title": 100, "file": 200, "summary": 600, "test": 400}
FILE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]*")

# The template's own lines, parsed back from existing issues for the
# same-file-and-kind match.
KIND_LINE = re.compile(r"^- \*\*Kind:\*\* `([a-z-]+)`", re.M)
FILE_LINE = re.compile(r"^- \*\*File:\*\* `([^`\n]+)`", re.M)

# The template. No HTML at all, so no HTML comment for the pre-screen to
# hold, and model text only after a fixed label (0021).
TEMPLATE = """\
**Explorer: recommends a test.**

**Summary.** {summary}

- **Kind:** `{kind}`, {kind_text}.
- **File:** `{file}`
- **Test to add:** {test}

Opened by the hive Explorer on a schedule. The Planner triages it like any
other issue, and only a maintainer decides whether it is built.
"""


def fetch_issues(repo, state):
    """Every issue (not pull request) in `state`, fetched page by page."""
    return gh_lines(
        "api", "--paginate", f"repos/{repo}/issues?state={state}&per_page=100",
        "--jq", ".[] | select(.pull_request == null) | {number, title, "
        "body, state_reason, labels: [.labels[].name]}")


def fetch_known(repo):
    """Open issues, and closed issues declined as not planned."""
    declined = [i for i in fetch_issues(repo, "closed")
                if i.get("state_reason") == "not_planned"]
    return fetch_issues(repo, "open"), declined


def ceiling(open_issues):
    """Why no new issue may be opened, or None."""
    count = sum(LABEL in i.get("labels", []) for i in open_issues)
    if count >= MAX_OPEN:
        return f"{count} {LABEL} issues are open; the ceiling is {MAX_OPEN}"
    return None


def build_context(open_issues, declined):
    """The titles the Explorer reads. Not an issue with agent-stop: its text
    reaches no session. The duplicate check in `select` still knows it."""
    def shown(issues):
        return [i for i in issues if hp.STOP_LABEL not in i.get("labels", [])]
    return {"issues": (
        [{"number": i["number"], "title": i["title"], "state": "open"}
         for i in shown(open_issues)]
        + [{"number": i["number"], "title": i["title"], "state": "declined"}
           for i in shown(declined)])}


def normalize(title):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", title.lower()).split())


def file_and_kind(body):
    """The (file, kind) an issue from the template names, or None."""
    kind, path = KIND_LINE.search(body or ""), FILE_LINE.search(body or "")
    return (path.group(1), kind.group(1)) if kind and path else None


def check_field(field, value, max_len):
    """Plain text: the Planner's checks, and no at sign anywhere."""
    value = hp.check_text(field, value, max_len)
    if "@" in value:
        raise hp.Rejected(f"{field} contains an at sign")
    if not value:
        raise hp.Rejected(f"{field} is empty")
    return value


def check_file(value):
    value = check_field("file", value, MAX_LEN["file"])
    if not FILE.fullmatch(value) or ".." in value.split("/"):
        raise hp.Rejected("file is not a relative path in the repository")
    return value


def validate(proposal):
    """Return the clean recommendations, in the Explorer's order, or raise
    Rejected. Re-checks everything the JSON schema promised."""
    if not isinstance(proposal, dict) or set(proposal) != {"recommendations"}:
        raise hp.Rejected("proposal has missing or unexpected fields")
    recs = proposal["recommendations"]
    if not isinstance(recs, list):
        raise hp.Rejected("recommendations is not a list")
    if len(recs) > MAX_ITEMS:
        raise hp.Rejected("recommendations has too many items")
    clean = []
    for rec in recs:
        if not isinstance(rec, dict) or set(rec) != {"title", "kind", "file",
                                                    "summary", "test"}:
            raise hp.Rejected("a recommendation is malformed")
        if rec["kind"] not in KINDS:
            raise hp.Rejected("a recommendation has an unknown kind")
        item = {
            "title": check_field("title", rec["title"], MAX_LEN["title"]),
            "kind": rec["kind"],
            "file": check_file(rec["file"]),
            "summary": check_field("summary", rec["summary"],
                                   MAX_LEN["summary"]),
            "test": check_field("test", rec["test"], MAX_LEN["test"]),
        }
        check_screen(item)
        clean.append(item)
    return clean


def check_screen(item):
    """The pre-screen's own content checks on the issue as it would open,
    so nothing the Explorer files is held (0031)."""
    for where, text in (("title", item["title"]), ("body", render(item))):
        fired = (hs.content_checks(where, text)
                 + hs.untrusted_content_checks(where, text))
        if fired:
            raise hp.Rejected(f"pre-screen would hold it: {fired[0]}")


def render(rec):
    return TEMPLATE.format(kind_text=KINDS[rec["kind"]], **rec)


def select(recs, known):
    """Drop each recommendation that matches a known issue, or one kept
    earlier in this run, then keep the first MAX_PER_RUN. Returns the kept
    and the dropped, each dropped with why."""
    titles = {normalize(i["title"]): f"#{i['number']}" for i in known}
    places = {}
    for i in known:
        key = file_and_kind(i.get("body"))
        if key:
            places.setdefault(key, f"#{i['number']}")
    keep, dropped = [], []
    for rec in recs:
        title, key = normalize(rec["title"]), (rec["file"], rec["kind"])
        if title in titles:
            why = f"same title as {titles[title]}"
        elif key in places:
            why = f"same file and kind as {places[key]}"
        elif len(keep) >= MAX_PER_RUN:
            why = f"past the cap of {MAX_PER_RUN} per run"
        else:
            keep.append(rec)
            titles[title] = places[key] = "an earlier recommendation"
            continue
        dropped.append({"title": rec["title"], "reason": why})
    return keep, dropped


def make_plan(proposal, open_issues, declined, think_result="success",
              error=None):
    """The act job's decision: skip, open, or reject. Pure; no I/O."""
    why = ceiling(open_issues)
    if why:
        return {"action": "skip", "reason": why}
    if think_result != "success":
        return hp.think_failure(think_result, error)
    try:
        recs = validate(proposal)
    except hp.Rejected as err:
        return {"action": "reject", "reason": str(err)}
    keep, dropped = select(recs, open_issues + declined)
    return {"action": "open", "label": LABEL, "dropped": dropped,
            "issues": [{"title": r["title"], "body": render(r)} for r in keep]}


def plan_record(plan, stage, think_result=None, usage=None):
    fields = {"role": ROLE, "stage": stage, "action": plan["action"]}
    if plan["action"] == "open":
        fields["opened"] = len(plan["issues"])
        fields["dropped"] = [d["reason"] for d in plan["dropped"]]
    else:
        fields["reason"] = plan["reason"]
    if think_result is not None:
        fields["think_result"] = think_result
    if usage is not None:
        fields["usage"] = usage
    return fields


def apply_plan(plan, repo):
    """Carry out a plan. A rejection opens nothing and fails the run, so a
    maintainer sees it."""
    action = plan["action"]
    if action == "skip":
        print(f"skip: {plan['reason']}")
        return 0
    if action == "reject":
        print(f"reject: {plan['reason']}")
        return 1
    if action != "open":
        raise SystemExit(f"unknown plan action {action!r}")
    for d in plan["dropped"]:
        print(f"dropped: {d['reason']}")
    for issue in plan["issues"]:
        subprocess.run(["gh", "issue", "create", "--repo", repo,
                        "--title", issue["title"], "--label", LABEL,
                        "--body-file", "-"],
                       input=issue["body"], text=True, check=True)
    print(f"open: {len(plan['issues'])} issues")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    ctx = sub.add_parser("context")
    ctx.add_argument("--repo", required=True)
    ctx.add_argument("--out", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--repo", required=True)
    plan.add_argument("--proposal-env", default="PROPOSAL",
                      help="environment variable holding the proposal JSON")
    plan.add_argument("--think-result", default="success",
                      help="result of the think job (success, failure, ...)")
    plan.add_argument("--usage-env", default="THINK_USAGE",
                      help="environment variable holding the think job's "
                           "usage, which may name a session error")
    plan.add_argument("--out", required=True)
    act = sub.add_parser("apply")
    act.add_argument("--repo", required=True)
    act.add_argument("--plan", required=True)
    act.add_argument("--think-result", default=None,
                     help="result of the think job, for the record")
    act.add_argument("--usage-env", default="THINK_USAGE",
                     help="environment variable holding the think job's usage")
    args = parser.parse_args(argv)

    if args.command == "apply":
        with open(args.plan) as f:
            plan = json.load(f)
        code = apply_plan(plan, args.repo)
        hp.emit_record("run", args.repo, plan_record(
            plan, "act", args.think_result,
            hp.parse_usage(os.environ.get(args.usage_env))))
        return code

    # The stop switch first, in the gate and again before the act job writes.
    halt = hp.fetch_halt(args.repo, ROLE)
    if halt:
        print(f"skip: {halt}")
        if args.command == "context":
            hp.emit_record("run", args.repo, plan_record(
                {"action": "skip", "reason": halt}, "gate"))
            return 3
        with open(args.out, "w") as f:
            json.dump({"action": "skip", "reason": halt}, f, indent=2)
        return 0

    open_issues, declined = fetch_known(args.repo)

    if args.command == "context":
        why = ceiling(open_issues)
        if why:
            print(f"skip: {why}")
            hp.emit_record("run", args.repo, plan_record(
                {"action": "skip", "reason": why}, "gate"))
            return 3
        with open(args.out, "w") as f:
            json.dump(hive_shown.show_context(
                build_context(open_issues, declined)), f, indent=2)
        return 0

    raw = os.environ.get(args.proposal_env, "")
    try:
        proposal = json.loads(raw)
    except json.JSONDecodeError:
        proposal = None
    result = make_plan(proposal, open_issues, declined, args.think_result,
                       hp.session_error(os.environ.get(args.usage_env)))
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2)
    print(f"{result['action']}: {result.get('reason', 'ok')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
