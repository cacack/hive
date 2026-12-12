#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Mechanical steps for the Inspector role (decision 0013). No AI here.

  gate     Decide whether to review: an open issue in `in-review`, no stop or
           human label, an open Builder pull request whose head commit the
           Inspector hasn't reviewed yet.
  context  Write the issue, the Builder's pull request and its diff into
           the files the Inspector reads.
  plan     Validate the review, apply the human-merge path rule
           (decision 0014), and render the pull request review.
  apply    Post the review, label the pull request, and ask for a rework
           when the review has blocking or major findings.

Each run prints one record line. Everything the think job produced is
untrusted. Stdlib only.
"""

import argparse
import json
import os
import subprocess
import sys

import hive_builder as hb
import hive_planner as hp

MARKER = f"<!-- hive:inspector v{hp.VERSION} -->"
HUMAN_MERGE_LABEL = "human-merge"
INSPECTED_LABEL = "inspected"  # reviewed; the Judge rules next (0015)
SEVERITIES = ("blocking", "major", "minor")
MAX_LEN = {"summary": 600, "criterion": 300, "note": 300, "path": 200,
           "title": 120, "detail": 400}
MAX_ITEMS = {"criteria": 10, "findings": 15}


def fetch_builder_pr(repo, number):
    """The open Builder pull request for an issue, or None."""
    override = os.environ.get("HIVE_PR_OVERRIDE")
    if override:  # spike only: review a human pull request
        return hb.gh_json("pr", "view", override, "--repo", repo, "--json",
                          "number,headRefOid,body,title,files")
    prs = hb.gh_json("pr", "list", "--repo", repo, "--state", "open", "--head",
                     f"{hb.BRANCH_PREFIX}{number}", "--json",
                     "number,headRefOid,body,title,files")
    return prs[0] if prs else None


def fetch_reviewed_commits(repo, pr, reviewer_login):
    reviews = hb.gh_json("api", "--paginate", "--slurp",
                         f"repos/{repo}/pulls/{pr}/reviews?per_page=100")
    flat = [r for page in reviews for r in page] if reviews and isinstance(
        reviews[0], list) else reviews
    return {r.get("commit_id") for r in flat
            if r.get("user", {}).get("login") == reviewer_login}


def gate(issue, pr, reviewed_commits):
    """Return why the Inspector should not run, or None. Pure; no I/O."""
    if issue.get("state") != "OPEN":
        return "issue is not open"
    names = hp.label_names(issue)
    for label in (hp.STOP_LABEL, hp.HUMAN_LABEL):
        if label in names:
            return f"issue has {label}"
    if hb.REVIEW_LABEL not in names:
        return f"issue does not have {hb.REVIEW_LABEL}"
    if pr is None:
        return "there is no open Builder pull request"
    if pr["headRefOid"] in reviewed_commits:
        return "the Inspector already reviewed this commit"
    return None


def build_context(issue, pr):
    # The Builder's pull request body is its claim: data to check, not trust.
    return {
        "issue": {"number": issue["number"], "title": issue["title"],
                  "body": issue.get("body") or "",
                  "comments": [c.get("body", "") for c in issue.get("comments", [])]},
        "pull_request": {"number": pr["number"], "title": pr["title"],
                         "body": pr.get("body") or "",
                         "head": pr["headRefOid"],
                         "files": [f["path"] for f in pr.get("files", [])]},
    }


def human_merge_matches(paths, patterns):
    return sorted(p for p in paths if hb.is_protected(p, patterns))


def check_review(review):
    """Return a clean review, or raise hp.Rejected."""
    if not isinstance(review, dict) or set(review) != {
            "verdict", "summary", "criteria", "findings"}:
        raise hp.Rejected("the review has missing or unexpected fields")
    if review["verdict"] not in ("approve", "request_changes"):
        raise hp.Rejected("the verdict is not approve or request_changes")

    def items(key):
        value = review[key]
        if not isinstance(value, list):
            raise hp.Rejected(f"{key} is not a list")
        if len(value) > MAX_ITEMS[key]:
            raise hp.Rejected(f"{key} has too many items")
        return value

    criteria = []
    for c in items("criteria"):
        if not isinstance(c, dict) or set(c) != {"criterion", "status", "note"}:
            raise hp.Rejected("a criteria entry is malformed")
        if c["status"] not in hb.CRITERION_STATUS:
            raise hp.Rejected("a criteria status is not recognized")
        criteria.append({
            "criterion": hp.check_text("criterion", c["criterion"],
                                       MAX_LEN["criterion"]),
            "status": c["status"],
            "note": hp.check_text("note", c["note"], MAX_LEN["note"])})
    findings = []
    for f in items("findings"):
        if not isinstance(f, dict) or set(f) != {"severity", "path", "line",
                                                 "title", "detail"}:
            raise hp.Rejected("a finding is malformed")
        if f["severity"] not in SEVERITIES:
            raise hp.Rejected("a finding severity is not recognized")
        line = f["line"]
        if line is not None and (not isinstance(line, int)
                                 or isinstance(line, bool) or line < 1):
            raise hp.Rejected("a finding line is not a positive integer")
        path = hp.check_text("path", f["path"], MAX_LEN["path"])
        if ".." in path.split("/") or path.startswith("/") or "`" in path:
            raise hp.Rejected("a finding path is not a repository path")
        findings.append({
            "severity": f["severity"], "path": path, "line": line,
            "title": hp.check_text("title", f["title"], MAX_LEN["title"]),
            "detail": hp.check_text("detail", f["detail"], MAX_LEN["detail"])})
    findings.sort(key=lambda f: SEVERITIES.index(f["severity"]))
    return {"verdict": review["verdict"],
            "summary": hp.check_text("summary", review["summary"],
                                     MAX_LEN["summary"]),
            "criteria": criteria, "findings": findings}


def review_event(clean):
    """APPROVE, REQUEST_CHANGES (blocking or major findings) or COMMENT."""
    serious = any(f["severity"] in ("blocking", "major")
                  for f in clean["findings"])
    if serious:
        return "REQUEST_CHANGES"
    return "APPROVE" if clean["verdict"] == "approve" else "COMMENT"


def render_review(clean, event, matches, run_url):
    heading = {"APPROVE": "approves", "REQUEST_CHANGES": "requests changes",
               "COMMENT": "comments"}[event]
    lines = [MARKER, f"**Inspector** {heading} (automated, independent of the "
             "Builder; a maintainer decides)", "", f"**Summary.** {clean['summary']}"]
    if clean["criteria"]:
        lines += ["", "**Acceptance criteria**"]
        for c in clean["criteria"]:
            box = "x" if c["status"] == "met" else " "
            lines.append(f"- [{box}] {c['criterion']} ({c['status']}: {c['note']})")
    if clean["findings"]:
        lines += ["", "**Findings**"]
        for f in clean["findings"]:
            where = f"`{f['path']}`" + (f" line {f['line']}" if f["line"] else "")
            lines.append(f"- **{f['severity']}** {where}: {f['title']}. "
                         f"{f['detail']}")
    if matches:
        listed = ", ".join(f"`{p}`" for p in matches)
        lines += ["", f"**Human merge.** This change touches {listed}, so only "
                  f"a person merges it (`{HUMAN_MERGE_LABEL}`)."]
    lines += ["", f"<sub>[Workflow run]({run_url})</sub>"]
    return "\n".join(lines) + "\n"


def make_plan(review, pr_files, human_merge, run_url, think_result="success"):
    """The act job's decision: review or reject. Pure; no I/O. The path rule
    applies whatever the review says."""
    matches = human_merge_matches(pr_files, human_merge)
    if think_result != "success":
        return {"action": "reject", "matches": matches,
                "reason": f"the think job did not succeed ({think_result})"}
    try:
        clean = check_review(review)
    except hp.Rejected as err:
        return {"action": "reject", "matches": matches, "reason": str(err)}
    event = review_event(clean)
    return {"action": "review", "event": event, "matches": matches,
            "rework": event == "REQUEST_CHANGES",
            "body": render_review(clean, event, matches, run_url)}


def rejection_comment(reason, run_url):
    return (f"{MARKER}\n**Inspector** could not review: {reason}.\n\n"
            f"A maintainer needs to look. Remove `{hp.HUMAN_LABEL}` to let it "
            f"try again on the next push, or review the pull request yourself."
            f"\n\n<sub>[Workflow run]({run_url})</sub>\n")


def apply_plan(plan, repo, number, pr, head, run_url):
    """Post the review and labels with GH_TOKEN (the Inspector App's)."""
    if plan.get("matches"):
        hp.gh("pr", "edit", str(pr), "--repo", repo, "--add-label",
              HUMAN_MERGE_LABEL)
    if plan["action"] == "reject":
        hp.gh("issue", "edit", str(number), "--repo", repo, "--add-label",
              hp.HUMAN_LABEL)
        subprocess.run(["gh", "issue", "comment", str(number), "--repo", repo,
                        "--body-file", "-"], check=True, text=True,
                       input=rejection_comment(plan["reason"], run_url))
        print("reject: done")
        return
    payload = json.dumps({"commit_id": head, "event": plan["event"],
                          "body": plan["body"]})
    subprocess.run(["gh", "api", "--method", "POST",
                    f"repos/{repo}/pulls/{pr}/reviews", "--input", "-"],
                   check=True, text=True, input=payload, capture_output=True)
    if plan["rework"]:
        # The Builder's gate applies the round cap (decision 0012).
        hp.gh("issue", "edit", str(number), "--repo", repo, "--add-label",
              hb.REWORK_LABEL, "--remove-label", hb.REVIEW_LABEL)
    else:
        # The App's label event wakes the Judge (decision 0015).
        hp.gh("issue", "edit", str(number), "--repo", repo, "--add-label",
              INSPECTED_LABEL, "--remove-label", hb.REVIEW_LABEL)
    print(f"review: {plan['event']}")


def plan_record(plan, number, stage, think_result=None, usage=None):
    fields = {"role": "inspector", "stage": stage, "issue": number,
              "action": plan["action"]}
    if plan["action"] in ("reject", "skip"):
        fields["reason"] = plan["reason"]
    if plan["action"] == "review":
        fields["event"] = plan["event"]
    if plan.get("matches"):
        fields["human_merge"] = plan["matches"]
    if think_result is not None:
        fields["think_result"] = think_result
    if usage is not None:
        fields["usage"] = usage
    return fields


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    g = sub.add_parser("gate")
    g.add_argument("--repo", required=True)
    g.add_argument("--issue", type=int, required=True)
    g.add_argument("--reviewer", default="",
                   help="the Inspector App's login, to skip reviewed commits")
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--output", default=None)
    c = sub.add_parser("context")
    c.add_argument("--repo", required=True)
    c.add_argument("--issue", type=int, required=True)
    c.add_argument("--out", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--repo", required=True)
    p.add_argument("--issue", type=int, required=True)
    p.add_argument("--review", required=True)
    p.add_argument("--human-merge", default="")
    p.add_argument("--run-url", required=True)
    p.add_argument("--think-result", default="success")
    p.add_argument("--out", required=True)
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

    if args.command == "gate":
        issue = hb.fetch_issue(args.repo, args.issue)
        pr = fetch_builder_pr(args.repo, args.issue)
        if args.dry_run:
            why = None if pr else "there is no open Builder pull request"
        else:
            reviewed = (fetch_reviewed_commits(args.repo, pr["number"],
                                               args.reviewer)
                        if pr and args.reviewer else set())
            why = gate(issue, pr, reviewed)
        if args.output:
            with open(args.output, "a") as f:
                f.write(f"pr={pr['number'] if pr else ''}\n"
                        f"head={pr['headRefOid'] if pr else ''}\n")
        if why:
            print(f"skip: {why}")
            hp.emit_record("run", args.repo, plan_record(
                {"action": "skip", "reason": why}, args.issue, "gate"))
            return 3
        print(f"review PR #{pr['number']} at {pr['headRefOid'][:7]}")
        return 0

    if args.command == "context":
        issue = hb.fetch_issue(args.repo, args.issue)
        pr = fetch_builder_pr(args.repo, args.issue)
        if pr is None:
            print("no open Builder pull request", file=sys.stderr)
            return 1
        with open(args.out, "w") as f:
            json.dump(build_context(issue, pr), f, indent=2)
        return 0

    if args.command == "plan":
        pr = fetch_builder_pr(args.repo, args.issue)
        files = [f["path"] for f in pr.get("files", [])] if pr else []
        try:
            with open(args.review) as f:
                review = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            review = None
        result = make_plan(review, files, hb.read_list(args.human_merge),
                           args.run_url, args.think_result)
        with open(args.out, "w") as f:
            json.dump(result, f, indent=2)
        print(f"{result['action']}: {result.get('event', result.get('reason'))}"
              + (f"; human-merge: {', '.join(result['matches'])}"
                 if result.get("matches") else ""))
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
