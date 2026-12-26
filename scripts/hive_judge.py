#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Mechanical steps for the Judge role (decision 0015). No AI here.

  gate     Decide whether to rule: an open issue in `inspected`, no stop or
           human label, an open Builder pull request whose head commit the
           Inspector reviewed and the Judge hasn't ruled on yet.
  context  Write the evidence (issue, the Builder's claims, the Inspector's
           review, CI results, labels) into the file the Judge reads.
  plan     Validate the ruling and apply the scripted veto: a `merge` goes
           through only when CI is green, nothing asks for a person, and the
           repository allows automatic merges.
  apply    Carry out the plan: merge, ask for a rework, or flag a person.

Each run prints one record line. The ruling is untrusted until validated,
and the veto can only make the outcome more careful. Stdlib only.
"""

import argparse
import json
import os
import re
import subprocess
import sys

import hive_builder as hb
import hive_inspector as hi
import hive_planner as hp
import hive_shown

VERSION_MARKER = f"<!-- hive:judge v{hp.VERSION}"
RULINGS = ("merge", "rework", "human")
MAX_LEN = {"reasons": 800, "direction": 300, "question": 400}
MAX_DIRECTIONS = 8
CI_PASS = frozenset({"pass", "skipping"})
CONVENTIONAL_PREFIX = re.compile(r"^[a-z]+(\([^)]*\))?!?:\s*")


def marker(head):
    return f"{VERSION_MARKER} head={head} -->"


def fetch_reviews(repo, pr):
    reviews = hb.gh_json("api", "--paginate", "--slurp",
                         f"repos/{repo}/pulls/{pr}/reviews?per_page=100")
    return [r for page in reviews for r in page] if reviews and isinstance(
        reviews[0], list) else reviews


def fetch_comments(repo, pr):
    """REST comments, so the author is the exact login (`name[bot]`)."""
    pages = hb.gh_json("api", "--paginate", "--slurp",
                       f"repos/{repo}/issues/{pr}/comments?per_page=100")
    return [c for page in pages for c in page] if pages and isinstance(
        pages[0], list) else pages


def fetch_checks(repo, pr):
    """name and bucket (pass, fail, pending, skipping, cancel) per check."""
    result = subprocess.run(["gh", "pr", "checks", str(pr), "--repo", repo,
                             "--json", "name,bucket"], capture_output=True,
                            text=True)
    try:
        return json.loads(result.stdout or "[]")
    except json.JSONDecodeError:
        return []


def inspector_reviewed(reviews, inspector_login, head):
    return any(r.get("user", {}).get("login") == inspector_login
               and r.get("commit_id") == head for r in reviews)


def already_ruled(comments, judge_login, head):
    """Only the Judge App's own comment counts, so nobody else can mark a
    commit as ruled."""
    return any(c.get("user", {}).get("login") == judge_login
               and marker(head) in c.get("body", "") for c in comments)


def gate(issue, pr, inspected_head, ruled_head):
    """Return why the Judge should not rule, or None. Pure; no I/O."""
    if issue.get("state") != "OPEN":
        return "issue is not open"
    names = hp.label_names(issue)
    for label in (hp.STOP_LABEL, hp.HUMAN_LABEL):
        if label in names:
            return f"issue has {label}"
    if hi.INSPECTED_LABEL not in names:
        return f"issue does not have {hi.INSPECTED_LABEL}"
    if pr is None:
        return "there is no open Builder pull request"
    if not inspected_head:
        return "the Inspector hasn't reviewed the pull request's head commit"
    if ruled_head:
        return "the Judge already ruled on this commit"
    return None


def ci_green(checks):
    """True only when there are checks and every one passed or was skipped."""
    return bool(checks) and all(c.get("bucket") in CI_PASS for c in checks)


def vetoes(checks, pr_labels, issue_labels, auto_merge, changed=()):
    """The scripted conditions a `merge` ruling must meet (0015). `changed`
    is what hb.as_approved found changed since a person approved the issue:
    the Judge read text nobody approved, so a person merges."""
    why = list(changed)
    if not ci_green(checks):
        failing = sorted(c.get("name", "?") for c in checks
                         if c.get("bucket") not in CI_PASS)
        why.append("CI is not green" + (f" ({', '.join(failing)})"
                                        if failing else " (no checks)"))
    if hi.HUMAN_MERGE_LABEL in pr_labels:
        why.append(f"the pull request has {hi.HUMAN_MERGE_LABEL}")
    for label in (hp.HUMAN_LABEL, hp.STOP_LABEL):
        if label in issue_labels:
            why.append(f"the issue has {label}")
    if not auto_merge:
        why.append("this repository's autonomy level asks a person to merge")
    return why


def check_ruling(ruling):
    """Return a clean ruling, or raise hp.Rejected."""
    if not isinstance(ruling, dict) or set(ruling) != {
            "ruling", "reasons", "directions", "question"}:
        raise hp.Rejected("the ruling has missing or unexpected fields")
    if ruling["ruling"] not in RULINGS:
        raise hp.Rejected("the ruling is not merge, rework or human")
    directions = ruling["directions"]
    if not isinstance(directions, list) or len(directions) > MAX_DIRECTIONS:
        raise hp.Rejected("directions is not a short list")
    clean = {
        "ruling": ruling["ruling"],
        "reasons": hp.check_text("reasons", ruling["reasons"], MAX_LEN["reasons"]),
        "directions": [hp.check_text("direction", d, MAX_LEN["direction"])
                       for d in directions],
        "question": hp.check_text("question", ruling["question"],
                                  MAX_LEN["question"]),
    }
    if clean["ruling"] == "rework" and not clean["directions"]:
        raise hp.Rejected("a rework ruling gives no directions")
    if clean["ruling"] == "human" and not clean["question"]:
        raise hp.Rejected("a human ruling doesn't say what to decide")
    return clean


def headline(clean, outcome):
    """The frame's one bold line: role, then outcome in words."""
    if outcome == "merge":
        return "**Judge: merging (every check passed).**"
    if outcome == "held":
        return "**Judge: merge held for a person.**"
    if clean["ruling"] == "rework":
        return "**Judge: rework needed.**"
    return "**Judge: a person decides.**"


def render(clean, outcome, veto, head, run_url):
    """The post shape of decision 0021, in order: marker, headline, Action
    needed (only when someone must act), summary, key points, footer. The
    Judge has no details section. Frame HTML sits on lines of its own."""
    lines = [marker(head), headline(clean, outcome)]
    if outcome == "held":
        lines += ["", "**Action needed (maintainer).** A maintainer should review and "
                  "merge this pull request. The ruling was merge, but the "
                  "scripted checks held it: " + "; ".join(veto) + "."]
        if clean["question"]:
            lines[-1] += f" The Judge also asks: {clean['question']}"
    elif clean["ruling"] == "human":
        lines += ["", f"**Action needed (maintainer).** A maintainer decides: "
                  f"{clean['question']}"]
    elif clean["ruling"] == "rework":
        lines += ["", "**Action needed (Builder).** Address the directions "
                  "below."]
        if clean["question"]:
            lines[-1] += f" A maintainer may also answer: {clean['question']}"
    elif clean["question"]:
        lines += ["", f"**Question for the maintainer.** {clean['question']}"]
    lines += ["", f"**Why.** {clean['reasons']}"]
    if clean["directions"]:
        lines += ["", "**Directions for the Builder**"]
        lines += [f"- {d}" for d in clean["directions"]]
    lines += ["", f"<sub>[Workflow run]({run_url})</sub>"]
    return "\n".join(lines) + "\n"


def make_plan(ruling, checks, pr_labels, issue_labels, auto_merge, head,
              run_url, think_result="success", error=None, changed=()):
    """The act job's decision. Pure; no I/O. The veto can only make the
    outcome more careful: it can turn merge into held, never the reverse.
    `error` is the think session's error type, if it reported one."""
    if think_result != "success":
        return hp.think_failure(think_result, error)
    try:
        clean = check_ruling(ruling)
    except hp.Rejected as err:
        return {"action": "reject", "reason": str(err)}
    veto = []
    outcome = clean["ruling"]
    if outcome == "merge":
        veto = vetoes(checks, set(pr_labels), set(issue_labels), auto_merge,
                      changed)
        if veto:
            outcome = "held"
    return {"action": outcome, "ruling": clean["ruling"], "veto": veto,
            "body": render(clean, outcome, veto, head, run_url)}


def merge_body(title):
    """The merge commit's body: the pull request title without its
    conventional `type(scope):` prefix. Release Please parses merge commit
    bodies too, so a conventional title there lists every change twice in the
    changelog; the Builder's own commit already carries the type."""
    text = CONVENTIONAL_PREFIX.sub("", title.strip(), count=1)
    return (text[:1].upper() + text[1:]) or "Merge the Builder's pull request"


RETRY = f"remove `{hp.HUMAN_LABEL}` and run the Judge again."


def rejection_comment(reason, run_url, session_error=None):
    if session_error == hp.BILLING_ERROR:
        action = hp.billing_action(RETRY)
    else:
        action = (f"**Action needed (maintainer).** A maintainer should look. "
                  f"Remove `{hp.HUMAN_LABEL}` to let the Judge try again, or "
                  f"decide the pull request yourself.")
    return (f"{VERSION_MARKER} -->\n**Judge: could not rule.**\n\n{action}\n\n"
            f"The Judge could not rule: {reason}.\n\n"
            f"<sub>[Workflow run]({run_url})</sub>\n")


def failed_comment(run_url, session_error=None):
    """The act job failed before it could carry out a ruling. Written by the
    workflow's failure step, through `post`."""
    action = hp.failed_action(RETRY, session_error)
    return (f"{VERSION_MARKER} -->\n**Judge: failed before carrying out a "
            f"ruling.**\n\n{action}\n\n<sub>[Workflow run]({run_url})</sub>\n")


def apply_plan(plan, repo, number, pr, head, run_url):
    """Carry out the plan with GH_TOKEN (the Judge App's)."""
    issue = str(number)
    if plan["action"] == "skip":
        # The stop switch: write nothing, not even a label (0023).
        print(f"skip: {plan['reason']}")
        return
    if plan["action"] == "reject":
        hp.gh("issue", "edit", issue, "--repo", repo, "--add-label",
              hp.HUMAN_LABEL)
        subprocess.run(["gh", "issue", "comment", issue, "--repo", repo,
                        "--body-file", "-"], check=True, text=True,
                       input=rejection_comment(plan["reason"], run_url,
                                               plan.get("session_error")))
        print("reject: done")
        return
    subprocess.run(["gh", "pr", "comment", str(pr), "--repo", repo,
                    "--body-file", "-"], check=True, text=True,
                   input=plan["body"])
    action = plan["action"]
    if action == "merge":
        # The head must still be the commit the Judge ruled on.
        hp.gh("pr", "merge", str(pr), "--repo", repo, "--merge",
              "--match-head-commit", head, "--body", plan["merge_body"])
    elif action == "held":
        hp.gh("pr", "edit", str(pr), "--repo", repo, "--add-label",
              hi.HUMAN_MERGE_LABEL)
    elif action == "rework":
        # The Builder's gate applies the round cap (decision 0012).
        hp.gh("issue", "edit", issue, "--repo", repo, "--add-label",
              hb.REWORK_LABEL, "--remove-label", hi.INSPECTED_LABEL)
    elif action == "human":
        hp.gh("issue", "edit", issue, "--repo", repo, "--add-label",
              hp.HUMAN_LABEL)
    else:
        raise SystemExit(f"unknown plan action {action!r}")
    print(f"{action}: done")


def plan_record(plan, number, stage, think_result=None, usage=None):
    fields = {"role": "judge", "stage": stage, "issue": number,
              "action": plan["action"]}
    if plan["action"] in ("reject", "skip"):
        fields["reason"] = plan["reason"]
    if plan.get("ruling"):
        fields["ruling"] = plan["ruling"]
    if plan.get("veto"):
        fields["veto"] = plan["veto"]
    if think_result is not None:
        fields["think_result"] = think_result
    if usage is not None:
        fields["usage"] = usage
    return fields


def build_context(issue, pr, reviews, inspector_login, checks, comments=()):
    """The evidence. All of it is data: claims, reviews and CI names."""
    ctx = hi.build_context(issue, pr, comments)
    ctx["inspector_reviews"] = [
        {"state": r.get("state"), "commit": r.get("commit_id"),
         "body": r.get("body") or ""}
        for r in reviews if r.get("user", {}).get("login") == inspector_login]
    ctx["ci"] = [{"name": c.get("name"), "result": c.get("bucket")}
                 for c in checks]
    ctx["pull_request"]["labels"] = [l["name"] for l in pr.get("labels", [])]
    return ctx


def fetch_pr(repo, number):
    prs = hb.gh_json("pr", "list", "--repo", repo, "--state", "open", "--head",
                     f"{hb.BRANCH_PREFIX}{number}", "--json",
                     "number,headRefOid,body,title,files,labels")
    return prs[0] if prs else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    g = sub.add_parser("gate")
    g.add_argument("--repo", required=True)
    g.add_argument("--issue", type=int, required=True)
    g.add_argument("--inspector-login", required=True)
    g.add_argument("--judge-login", required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--output", default=None)
    c = sub.add_parser("context")
    c.add_argument("--repo", required=True)
    c.add_argument("--issue", type=int, required=True)
    c.add_argument("--inspector-login", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--dry-run", action="store_true",
                   help="read the issue as it is, approved or not")
    p = sub.add_parser("plan")
    p.add_argument("--repo", required=True)
    p.add_argument("--issue", type=int, required=True)
    p.add_argument("--head", required=True)
    p.add_argument("--ruling", required=True)
    p.add_argument("--auto-merge", action="store_true")
    p.add_argument("--run-url", required=True)
    p.add_argument("--think-result", default="success")
    p.add_argument("--usage-env", default="THINK_USAGE",
                   help="environment variable holding the think job's usage, "
                   "which may name a session error")
    p.add_argument("--out", required=True)
    o = sub.add_parser("post", help="print a post the workflow writes itself")
    o.add_argument("--kind", required=True, choices=("failed",))
    o.add_argument("--run-url", required=True)
    o.add_argument("--think-result", default=None,
                   help="a session error is named only if this isn't success")
    o.add_argument("--usage-env", default="THINK_USAGE")
    a = sub.add_parser("apply")
    a.add_argument("--repo", required=True)
    a.add_argument("--issue", type=int, required=True)
    a.add_argument("--pr", type=int, required=True)
    a.add_argument("--head", required=True)
    a.add_argument("--plan", required=True)
    a.add_argument("--run-url", required=True)
    a.add_argument("--think-result", default=None)
    a.add_argument("--usage-env", default="THINK_USAGE")
    args = parser.parse_args(argv)

    if args.command == "post":
        sys.stdout.write(failed_comment(
            args.run_url, hp.post_session_error(
                args.think_result, os.environ.get(args.usage_env))))
        return 0

    # The stop switch first, in the gate and again before the act job writes.
    halt = (hp.fetch_halt(args.repo, "judge")
            if args.command in ("gate", "plan") else None)

    if args.command == "gate":
        if halt:
            why, pr, head = halt, None, ""
        else:
            issue = hb.fetch_issue(args.repo, args.issue)
            pr = fetch_pr(args.repo, args.issue)
            head = pr["headRefOid"] if pr else ""
            if args.dry_run:
                why = None if pr else "there is no open Builder pull request"
            else:
                inspected = pr and inspector_reviewed(
                    fetch_reviews(args.repo, pr["number"]),
                    args.inspector_login, head)
                ruled = pr and already_ruled(
                    fetch_comments(args.repo, pr["number"]), args.judge_login,
                    head)
                why = gate(issue, pr, inspected, ruled)
        if args.output:
            with open(args.output, "a") as f:
                f.write(f"pr={pr['number'] if pr else ''}\nhead={head}\n")
        if why:
            print(f"skip: {why}")
            hp.emit_record("run", args.repo, plan_record(
                {"action": "skip", "reason": why}, args.issue, "gate"))
            return 3
        print(f"rule on PR #{pr['number']} at {head[:7]}")
        return 0

    if args.command == "context":
        issue = hb.fetch_issue(args.repo, args.issue)
        pr = fetch_pr(args.repo, args.issue)
        if pr is None:
            print("no open Builder pull request", file=sys.stderr)
            return 1
        history = hb.fetch_history(args.repo, args.issue, args.dry_run)
        comments, stops = hb.as_approved(history, args.dry_run)
        if stops:
            return hb.stop(stops)
        hb.note_left_out(history, comments)
        ctx = build_context(hb.as_read(issue, history), pr,
                            fetch_reviews(args.repo, pr["number"]),
                            args.inspector_login,
                            fetch_checks(args.repo, pr["number"]), comments)
        with open(args.out, "w") as f:
            json.dump(hive_shown.show_context(ctx), f, indent=2)
        return 0

    if args.command == "plan" and halt:
        with open(args.out, "w") as f:
            json.dump({"action": "skip", "reason": halt}, f, indent=2)
        print(f"skip: {halt}")
        return 0

    if args.command == "plan":
        issue = hb.fetch_issue(args.repo, args.issue)
        pr = fetch_pr(args.repo, args.issue)
        if pr is None or pr["headRefOid"] != args.head:
            result = {"action": "reject",
                      "reason": "the pull request changed while the Judge ruled"}
        else:
            try:
                with open(args.ruling) as f:
                    ruling = json.load(f)
            except (FileNotFoundError, json.JSONDecodeError):
                ruling = None
            result = make_plan(ruling, fetch_checks(args.repo, pr["number"]),
                               [l["name"] for l in pr.get("labels", [])],
                               hp.label_names(issue), args.auto_merge,
                               args.head, args.run_url, args.think_result,
                               hp.session_error(os.environ.get(args.usage_env)),
                               hb.as_approved(
                                   hb.fetch_history(args.repo, args.issue))[1])
            if result["action"] == "merge":
                result["merge_body"] = merge_body(pr["title"])
        with open(args.out, "w") as f:
            json.dump(result, f, indent=2)
        print(f"{result['action']}: "
              + (result.get("reason") or "; ".join(result.get("veto", [])) or "ok"))
        return 0

    with open(args.plan) as f:
        plan = json.load(f)
    apply_plan(plan, args.repo, args.issue, args.pr, args.head, args.run_url)
    hp.emit_record("run", args.repo, plan_record(
        plan, args.issue, "act", args.think_result,
        hp.parse_usage(os.environ.get(args.usage_env))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
