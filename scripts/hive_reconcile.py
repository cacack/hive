#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""The reconciler: a scheduled sweep that restarts work events missed. No AI.

  sweep  Read every open issue's labels, decide what is due, and act:
         queue and dispatch the Planner, dispatch the Builder when a build
         slot frees, or flag the issue for a human.

Design: docs/architecture/reconciler.md. Labels are the state; the
timeline says who set them and when. Stdlib only.
"""

import argparse
import datetime as dt
import json
import subprocess
import sys
from typing import NamedTuple

import hive_builder as hb
from hive_planner import (HUMAN_LABEL, INTAKE_LABEL, STATE_LABELS, STOP_LABEL,
                          VERSION, emit_record, fetch_halt, is_halt_label)

MARKER = f"<!-- hive:reconciler v{VERSION} -->"
ACTIONS_BOT = "github-actions[bot]"
TRUSTED_ROLES = frozenset({"triage", "write", "maintain", "admin"})

SKIP, QUEUE, DISPATCH, FLAG = "skip", "queue", "dispatch", "flag"
RUNS = (QUEUE, DISPATCH)  # Planner runs, under max_dispatch
# WAIT: `ready` and nothing else; apply_build_slots turns it into BUILD or SKIP.
WAIT, BUILD = "wait", "build"


class Config(NamedTuple):
    since: dt.datetime
    grace: dt.timedelta
    stuck_after: dt.timedelta
    standing_issue: int = 0  # the Product owner's (0030); 0 is none


class Setter(NamedTuple):
    """Who last added a label, whether they may, and when."""
    actor: str
    trusted: bool
    at: dt.datetime


class Decision(NamedTuple):
    action: str
    reason: str


def parse_time(value):
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def role_is_trusted(role_name):
    # Custom roles are unknown, so they don't count.
    return role_name in TRUSTED_ROLES


def actor_is_trusted(login, role_of, trusted_apps=()):
    """role_of(login) returns the actor's role_name on the repository.
    `trusted_apps` are the hive's own App slugs: they set state labels as
    part of their roles but hold no repository role."""
    if not login:
        return False
    if login == ACTIONS_BOT or login in {f"{a}[bot]" for a in trusted_apps}:
        return True
    return role_is_trusted(role_of(login) or "")


def setters_from_timeline(events, wanted, role_of, trusted_apps=()):
    """The latest `labeled` event for each label in `wanted`."""
    latest = {}
    for event in events:
        if event.get("event") != "labeled":
            continue
        name = (event.get("label") or {}).get("name")
        if name not in wanted:
            continue
        at = parse_time(event["created_at"])
        if name not in latest or at >= latest[name][1]:
            login = (event.get("actor") or {}).get("login")
            latest[name] = (login, at)
    return {name: Setter(login or "",
                         actor_is_trusted(login, role_of, trusted_apps), at)
            for name, (login, at) in latest.items()}


def decide(issue, setters, now, cfg):
    """What the sweep should do with one open issue.

    `setters` maps each state label on the issue to its Setter; a missing
    entry means the setter is unknown and so untrusted.
    """
    names = {label["name"] for label in issue.get("labels", [])}
    if cfg.standing_issue and issue["number"] == cfg.standing_issue:
        return Decision(SKIP, "the Product owner's standing issue")
    if STOP_LABEL in names:
        return Decision(SKIP, f"has {STOP_LABEL}")
    if HUMAN_LABEL in names:
        return Decision(SKIP, f"has {HUMAN_LABEL}")

    def trusted(name):
        s = setters.get(name)
        return bool(s and s.trusted)

    states = names & (STATE_LABELS - {STOP_LABEL, HUMAN_LABEL})
    for name in sorted(states - {INTAKE_LABEL}):
        if not trusted(name):
            return Decision(FLAG, f"state label {name} set by someone "
                                  "without triage access")
    intake_untrusted = INTAKE_LABEL in states and not trusted(INTAKE_LABEL)
    if intake_untrusted:
        states = states - {INTAKE_LABEL}
    if len(states) > 1:
        return Decision(FLAG, "conflicting state labels: "
                              + ", ".join(sorted(states)))
    if states == {hb.READY_LABEL}:
        return Decision(WAIT, f"has {hb.READY_LABEL}")
    if states and states != {INTAKE_LABEL}:
        return Decision(SKIP, f"has {next(iter(states))}; nothing due")

    if not states:
        # No state label, or only a needs-triage nobody trusted set.
        created = parse_time(issue["createdAt"])
        if created < cfg.since:
            return Decision(SKIP, "created before since")
        if now - created < cfg.grace:
            return Decision(SKIP, "in grace period")
        if not intake_untrusted:
            return Decision(QUEUE, "no state label; its event was missed")

    setter = setters.get(INTAKE_LABEL)
    queued = setter.at if setter else parse_time(issue["createdAt"])
    if now - queued >= cfg.stuck_after:
        stamp = queued.strftime("%Y-%m-%d %H:%M UTC")
        return Decision(FLAG, f"waiting for the Planner since {stamp}")
    return Decision(DISPATCH, f"has {INTAKE_LABEL}")


def apply_cap(decisions, max_dispatch):
    """Keep at most max_dispatch runs, oldest issues first."""
    out, runs = [], 0
    for number, d in sorted(decisions, key=lambda pair: pair[0]):
        if d.action in RUNS:
            if runs >= max_dispatch:
                d = Decision(SKIP, f"over max-dispatch ({max_dispatch}); "
                                   "next sweep")
            else:
                runs += 1
        out.append((number, d))
    return out


def apply_build_slots(decisions, issues, max_in_flight, builder_workflow):
    """Start the Builder for the oldest issues waiting with `ready`, one per
    slot free under builder.max_in_flight. Its own cap, apart from
    max_dispatch. Without a limit every slot is free, so an issue left
    waiting when the limit was removed still starts; the Builder's gate
    skips one that is already building."""
    if max_in_flight:
        free = max_in_flight - len(hb.in_flight(issues))
    else:
        free = len(decisions)
    out = []
    for number, d in sorted(decisions, key=lambda pair: pair[0]):
        if d.action == WAIT:
            if not builder_workflow:
                d = Decision(SKIP, f"has {hb.READY_LABEL}; no builder "
                                   "workflow to dispatch")
            elif free > 0:
                d = Decision(BUILD, f"has {hb.READY_LABEL}; a build slot "
                                    "is free")
                free -= 1
            else:
                d = Decision(SKIP, f"has {hb.READY_LABEL}; at max-in-flight "
                                   f"({max_in_flight}); next sweep")
        out.append((number, d))
    return out


def flag_comment(reason):
    return (f"{MARKER}\n**Reconciler: flagged this issue.**\n\n"
            f"**Action needed (maintainer).** Look at the issue. Remove "
            f"`{HUMAN_LABEL}` and add `{INTAKE_LABEL}` to retry.\n\n"
            f"**Summary.** {reason}.\n\n"
            "<sub>Automated · a maintainer decides</sub>")


# Everything below talks to GitHub through gh.

def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True,
                          text=True).stdout


def gh_lines(*args):
    return [json.loads(line) for line in gh(*args).splitlines() if line]


class RoleCache:
    def __init__(self, repo):
        self.repo, self.cache = repo, {}

    def __call__(self, login):
        if login not in self.cache:
            try:
                self.cache[login] = gh(
                    "api", f"repos/{self.repo}/collaborators/{login}/permission",
                    "--jq", ".role_name").strip()
            except subprocess.CalledProcessError:
                self.cache[login] = "none"
        return self.cache[login]


def fetch_open_issues(repo):
    return json.loads(gh("issue", "list", "--repo", repo, "--state", "open",
                         "--limit", "1000", "--json",
                         "number,createdAt,labels"))


def fetch_setters(repo, issue, role_of, trusted_apps=()):
    names = {label["name"] for label in issue["labels"]} & STATE_LABELS
    if not names:
        return {}
    events = gh_lines("api", "--paginate",
                      f"repos/{repo}/issues/{issue['number']}/timeline",
                      "--jq", ".[]")
    return setters_from_timeline(events, names, role_of, trusted_apps)


def act(repo, workflow, number, decision, labels, builder_workflow=""):
    n = str(number)
    if decision.action == QUEUE:
        gh("issue", "edit", n, "--repo", repo, "--add-label", INTAKE_LABEL)
    if decision.action in RUNS:
        gh("workflow", "run", workflow, "--repo", repo, "-f", f"issue={n}")
    if decision.action == BUILD:
        gh("workflow", "run", builder_workflow, "--repo", repo,
           "-f", f"issue={n}")
    if decision.action == FLAG:
        edit = ["issue", "edit", n, "--repo", repo, "--add-label", HUMAN_LABEL]
        if INTAKE_LABEL in labels:
            edit += ["--remove-label", INTAKE_LABEL]
        gh(*edit)
        gh("issue", "comment", n, "--repo", repo,
           "--body", flag_comment(decision.reason))


def summarize(rows, dry_run, errors):
    acted = [(n, d) for n, d in rows if d.action != SKIP]
    skipped = {}
    for _, d in rows:
        if d.action == SKIP:
            skipped[d.reason] = skipped.get(d.reason, 0) + 1
    lines = ["## Reconciler" + (" (dry run, nothing changed)" if dry_run else ""),
             ""]
    if acted:
        lines += ["| Issue | Action | Reason |", "|---|---|---|"]
        lines += [f"| #{n} | {d.action} | {d.reason} |" for n, d in acted]
    else:
        lines.append("Nothing due.")
    if skipped:
        lines += ["", "Skipped:", ""]
        lines += [f"- {reason}: {count}" for reason, count in
                  sorted(skipped.items())]
    if errors:
        lines += ["", "Errors:", ""]
        lines += [f"- #{n}: {msg}" for n, msg in errors]
    return "\n".join(lines) + "\n"


def sweep_record(rows, errors, args):
    """Every decision, skips included: the part no other log keeps."""
    return {"role": "reconciler", "dry_run": args.dry_run,
            "config": {"since": args.since, "max_dispatch": args.max_dispatch,
                       "max_in_flight": args.max_in_flight,
                       "grace_minutes": args.grace_minutes,
                       "stuck_hours": args.stuck_hours},
            "decisions": [{"issue": n, "action": d.action, "reason": d.reason}
                          for n, d in rows],
            "errors": [{"issue": n, "error": msg} for n, msg in errors]}


def sweep(args, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    halt = fetch_halt(args.repo, "reconciler")
    if halt:
        # The stop switch: no dispatch, no flag, no comment (0023).
        report = f"Reconciler stopped: {halt}.\n"
        if args.summary:
            with open(args.summary, "a", encoding="utf-8") as f:
                f.write(report)
        sys.stdout.write(report)
        emit_record("run", args.repo, {"role": "reconciler",
                                       "action": "skip", "reason": halt},
                    now=now)
        return 0
    cfg = Config(since=parse_time(args.since + "T00:00:00Z"),
                 grace=dt.timedelta(minutes=args.grace_minutes),
                 stuck_after=dt.timedelta(hours=args.stuck_hours),
                 standing_issue=args.standing_issue)
    role_of = RoleCache(args.repo)
    issues = {i["number"]: i for i in fetch_open_issues(args.repo)}
    decisions, errors = [], []
    for number, issue in issues.items():
        try:
            setters = fetch_setters(args.repo, issue, role_of,
                                    tuple(a.strip() for a in
                                          args.trusted_apps.split(",")
                                          if a.strip()))
            decisions.append((number, decide(issue, setters, now, cfg)))
        except subprocess.CalledProcessError as e:
            errors.append((number, f"could not read the issue ({e.returncode})"))
    rows = apply_build_slots(apply_cap(decisions, args.max_dispatch),
                             list(issues.values()), args.max_in_flight,
                             args.builder_workflow)
    if not args.dry_run:
        for number, d in rows:
            if d.action == SKIP:
                continue
            labels = {label["name"] for label in issues[number]["labels"]}
            try:
                act(args.repo, args.planner_workflow, number, d, labels,
                    args.builder_workflow)
            except subprocess.CalledProcessError as e:
                errors.append((number, f"{d.action} failed ({e.returncode})"))
    report = summarize(rows, args.dry_run, errors)
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write(report)
    sys.stdout.write(report)
    emit_record("run", args.repo, sweep_record(rows, errors, args), now=now)
    return 1 if errors else 0


def switch_change(action, label, was=""):
    """What a repository label event did to the stop switch, in words, or
    None when neither the label's name nor its earlier one is the switch.
    A rename counts: it can remove the switch or narrow it to one role."""
    if not any(name and is_halt_label(name) for name in (label, was)):
        return None
    if action == "edited" and was and was != label:
        return f"`{was}` was renamed to `{label}`"
    return f"`{label}` was {action}"


def switch(args):
    """Record a change to the stop switch. The run is the audit trail: who
    stopped or resumed the hive, and when. It decides nothing."""
    change = switch_change(args.action, args.label, args.was)
    if not change:
        print(f"skip: {args.label!r} is not the stop switch")
        return 0
    report = f"The stop switch changed: {change} by `{args.actor}`.\n"
    if args.summary:
        with open(args.summary, "a") as f:
            f.write(report)
    print(f"::warning::{report.strip()}")
    emit_record("switch", args.repo, {
        "role": "reconciler", "action": args.action, "label": args.label,
        "was": args.was or None, "actor": args.actor})
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    w = sub.add_parser("switch")
    w.add_argument("--repo", required=True)
    w.add_argument("--action", required=True,
                   choices=("created", "edited", "deleted"))
    w.add_argument("--label", required=True)
    w.add_argument("--was", default="", help="the name before a rename")
    w.add_argument("--actor", required=True)
    w.add_argument("--summary", help="file to append the report to")
    s = sub.add_parser("sweep")
    s.add_argument("--repo", required=True)
    s.add_argument("--planner-workflow", required=True)
    s.add_argument("--since", required=True, help="YYYY-MM-DD")
    s.add_argument("--max-dispatch", type=int, default=5)
    s.add_argument("--builder-workflow", default="",
                   help="the caller's Builder workflow file, to start a "
                   "waiting `ready` issue when a build slot frees")
    s.add_argument("--max-in-flight", type=int, default=0,
                   help="builder.max_in_flight; 0 is no limit")
    s.add_argument("--grace-minutes", type=int, default=30)
    s.add_argument("--stuck-hours", type=int, default=6)
    s.add_argument("--standing-issue", type=int, default=0,
                   help="the Product owner's standing issue, never "
                   "triaged; 0 is none")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--trusted-apps", default="",
                   help="comma-separated hive App slugs whose state labels count")
    s.add_argument("--summary", help="file to append the report to")
    args = parser.parse_args(argv)
    if args.command == "switch":
        return switch(args)
    if args.max_dispatch < 0:
        parser.error("--max-dispatch must be 0 or more")
    if args.max_in_flight < 0:
        parser.error("--max-in-flight must be 0 or more")
    return sweep(args)


if __name__ == "__main__":
    sys.exit(main())
