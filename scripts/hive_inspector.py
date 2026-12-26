#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Mechanical steps for the Inspector role (decision 0013). No AI here.

Two modes, chosen per run. Issue mode (`--issue N`) reviews the Builder's
pull request for an issue in `in-review`. Pull-request mode (`--pr N`)
reviews, on request, a pull request with no hive issue behind it: one a
person or a local AI session opened. A Dependabot pull request takes the
bump lens instead (decision 0029): the Inspector reads what changed
upstream and judges it against the repository's controls, and the verdict
is a check run on the head commit, written with a token that can't write a
pull request, so it can't approve or merge.

  gate     Decide whether to review. Issue mode: an open issue in
           `in-review`, no stop or human label, an open Builder pull request
           whose head commit the Inspector hasn't reviewed yet. Pull-request
           mode: the repository opted in, and the pull request is open, from
           this repository, not the Builder's, without the stop label, and
           not yet reviewed at its head commit. A Dependabot pull request
           needs its own opt-in, and one that bumps only the hive itself
           is skipped; each request reviews it again. The gate writes the
           run's mode: issue, pr or bump.
  context  Write the issue (none in pull-request mode) and the pull request
           into the file the Inspector reads. Fails when the pull request's
           head is no longer the commit the gate fixed.
  plan     Validate the review, apply the human-merge path rule
           (decision 0014), and render the pull request review. A bump
           review also meets hive's holds, which can only turn "safe" into
           "needs a person".
  apply    Post the review and label the pull request. Issue mode also asks
           for a rework when the review has blocking or major findings.
           Pull-request mode always posts a comment review and never edits
           an issue. A bump review is a check run, never a review or a
           comment.

Each run prints one record line. Everything the think job produced is
untrusted. Stdlib only.
"""

import argparse
import json
import os
import re
import subprocess
import sys

import hive_builder as hb
import hive_bump as hbump
import hive_planner as hp
import hive_shown

MARKER = f"<!-- hive:inspector v{hp.VERSION} -->"
HUMAN_MERGE_LABEL = "human-merge"
INSPECTED_LABEL = hb.INSPECTED_LABEL
SEVERITIES = ("blocking", "major", "minor")
MAX_LEN = {"summary": 600, "criterion": 300, "note": 300, "path": 200,
           "title": 120, "detail": 400, "question": 400, "dependency": 100,
           "change": 400, "evidence": 200}
MAX_ITEMS = {"criteria": 10, "findings": 15, "changes": 15, "evidence": 20}
# The bump lens (0029). GitHub sets a pull request's author; text can't.
DEPENDABOT = "app/dependabot"
BUMP_AREAS = ("permissions", "defaults", "tools")
BUMP_VERDICTS = ("safe", "needs_person")
# A bump review is a check run on the head commit (#192): a comment on a
# pull request needs pull requests write, which would let the token approve.
BUMP_CHECK = "Hive Inspector: dependency bump"
BUMP_CONCLUSIONS = {"safe": "success", "needs_person": "action_required"}
BUMP_TITLES = {"safe": "The dependency bump looks safe",
               "needs_person": "The dependency bump needs a person",
               "reject": "The Inspector could not review this bump",
               "failed": "The Inspector failed before posting a review"}
CHECK_SUMMARY_MAX = 65535
SHA = re.compile(r"[0-9a-f]{40}")
FAILED_TEXT = re.compile(r"[A-Za-z0-9 :._+()-]{1,120}")


def fetch_builder_pr(repo, number):
    """The open Builder pull request for an issue, or None."""
    prs = hb.gh_json("pr", "list", "--repo", repo, "--state", "open", "--head",
                     f"{hb.BRANCH_PREFIX}{number}", "--json",
                     "number,headRefOid,body,title,files")
    return prs[0] if prs else None


def fetch_pr(repo, number):
    """A pull request by number, or None when it does not exist. Any other
    failure (auth, network) raises: it is not a reason to skip quietly."""
    try:
        return hb.gh_json("pr", "view", str(number), "--repo", repo, "--json",
                          "number,state,headRefOid,headRefName,author,"
                          "isCrossRepository,labels,title,body,files")
    except subprocess.CalledProcessError as e:
        if "Could not resolve to a PullRequest" in (e.stderr or ""):
            return None
        raise


def fetch_reviewed_commits(repo, pr, reviewer_login):
    """The commits the Inspector reviewed, each with the state of its latest
    review there (APPROVED, CHANGES_REQUESTED, COMMENTED, ...). The API lists
    reviews oldest first, so a later review of a commit wins."""
    reviews = hb.gh_json("api", "--paginate", "--slurp",
                         f"repos/{repo}/pulls/{pr}/reviews?per_page=100")
    flat = [r for page in reviews for r in page] if reviews and isinstance(
        reviews[0], list) else reviews
    return {r.get("commit_id"): r.get("state") for r in flat
            if r.get("user", {}).get("login") == reviewer_login}


def fetch_pr_diff(repo, number):
    return subprocess.run(["gh", "pr", "diff", str(number), "--repo", repo],
                          check=True, capture_output=True, text=True).stdout


def is_dependabot(pr):
    author = (pr or {}).get("author") or {}
    return author.get("login") == DEPENDABOT and author.get("is_bot") is True


ALREADY_REVIEWED = "the Inspector already reviewed this commit"

def next_label(rework):
    """Where a review moves its issue: `rework` when it asks for changes,
    else `inspected`. The one rule for a first run and a retry alike."""
    return hb.REWORK_LABEL if rework else INSPECTED_LABEL


# The same rule, by the state GitHub stores for a posted review.
LABEL_FOR_REVIEW = {"CHANGES_REQUESTED": next_label(True),
                    "APPROVED": next_label(False),
                    "COMMENTED": next_label(False)}


def pending_label(reviewed_commits, pr):
    """The label a review already posted on the head commit still owes its
    issue, or None. Ask only after gate() says ALREADY_REVIEWED: its earlier
    checks mean the issue is still in review, so the run that posted the
    review never moved the label (#82)."""
    return LABEL_FOR_REVIEW.get(reviewed_commits.get(pr["headRefOid"]))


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
    # Keep this last: pending_label relies on the checks above having passed.
    if pr["headRefOid"] in reviewed_commits:
        return ALREADY_REVIEWED
    return None


def gate_pr(pr, enabled, reviewed_commits):
    """Return why the Inspector should not review a pull request that has no
    hive issue, or None. Pure; no I/O."""
    if not enabled:
        return ("this repository has not opted in to reviews of human pull "
                "requests (set review.human_prs to true in its policy file)")
    if pr is None:
        return "the pull request does not exist"
    if pr.get("state") != "OPEN":
        return "the pull request is not open"
    if pr.get("isCrossRepository"):
        return "the pull request comes from a fork"
    if pr.get("headRefName", "").startswith(hb.BRANCH_PREFIX):
        return ("this is a Builder pull request; use the issue path "
                "(--issue) for it")
    if hp.STOP_LABEL in hp.label_names(pr):
        return f"pull request has {hp.STOP_LABEL}"
    if pr["headRefOid"] in reviewed_commits:
        return ALREADY_REVIEWED
    return None


def gate_bump(pr, enabled, pins, hive_repo):
    """Return why the Inspector should not review a Dependabot pull request,
    or None. `pins` are the action pins its diff moves. A commit reviewed
    before is reviewed again: the lens runs only when a maintainer asks, and
    the latest check run is the verdict. Pure; no I/O."""
    if not enabled:
        return ("this repository has not opted in to reviews of dependency "
                "bumps (set review.dependency_bumps to true in its policy "
                "file)")
    if pr.get("state") != "OPEN":
        return "the pull request is not open"
    if pr.get("isCrossRepository"):
        return "the pull request comes from a fork"
    if hp.STOP_LABEL in hp.label_names(pr):
        return f"pull request has {hp.STOP_LABEL}"
    if pins and all(hbump.is_self(p, hive_repo) for p in pins):
        return ("the pull request bumps only the hive itself, which hive's "
                "changelog and reviews cover")
    return None


def build_context(issue, pr, comments=()):
    """`issue` is None in pull-request mode. `comments` are the issue's, as
    hb.as_approved lets them through."""
    # The pull request body is its author's claim: data to check, not trust.
    return {
        "issue": issue and {
            "number": issue["number"], "title": issue["title"],
            "body": issue.get("body") or "",
            "comments": list(comments)},
        "pull_request": {"number": pr["number"], "title": pr["title"],
                         "body": pr.get("body") or "",
                         "head": pr["headRefOid"],
                         "files": [f["path"] for f in pr.get("files", [])]},
    }


def human_merge_matches(paths, patterns):
    return sorted(p for p in paths if hb.is_protected(p, patterns))


def criterion_line(c):
    box = "x" if c["status"] == "met" else " "
    return f"- [{box}] {c['criterion']} ({c['status']}: {c['note']})"


def finding_line(f):
    where = f"`{f['path']}`" + (f" line {f['line']}" if f["line"] else "")
    return f"- **{f['severity']}** {where}: {f['title']}. {f['detail']}"


def check_review(review):
    """Return a clean review, or raise hp.Rejected."""
    if not isinstance(review, dict) or set(review) != {
            "verdict", "summary", "criteria", "findings", "question"}:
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
                                       MAX_LEN["criterion"], code_spans=True),
            "status": c["status"],
            "note": hp.check_text("note", c["note"], MAX_LEN["note"],
                                  code_spans=True)})
        hb.check_line(criterion_line(criteria[-1]))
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
            "title": hp.check_text("title", f["title"], MAX_LEN["title"],
                                   code_spans=True),
            "detail": hp.check_text("detail", f["detail"], MAX_LEN["detail"],
                                    code_spans=True)})
        hb.check_line(finding_line(findings[-1]))
    findings.sort(key=lambda f: SEVERITIES.index(f["severity"]))
    question = hp.check_text("question", review["question"],
                             MAX_LEN["question"])
    return {"verdict": review["verdict"],
            "summary": hp.check_text("summary", review["summary"],
                                     MAX_LEN["summary"]),
            "criteria": criteria, "findings": findings,
            "question": question}


def load_manifest(raw):
    """The upstream manifest hive_bump.py wrote in the think job, or None
    when it is missing or malformed. It arrives through a job output, so
    every value that can reach the post is checked again here."""
    try:
        manifest = json.loads(raw or "")
        other, pins = manifest["other_lines"], manifest["pins"]
        if not isinstance(other, int) or isinstance(other, bool) or other < 0:
            return None
        clean = []
        for p in pins:
            if not (isinstance(p["action"], str)
                    and re.fullmatch(hbump.REPO, p["action"])
                    and hbump.safe_repo(p["action"])
                    and all(isinstance(p[k], str) and SHA.fullmatch(p[k])
                            for k in ("from", "to"))
                    and all(p[k] == "" or (isinstance(p[k], str)
                                           and hbump.TAG.fullmatch(p[k]))
                            for k in ("from_tag", "to_tag"))
                    and isinstance(p["self"], bool)
                    and all(isinstance(f, str) for f in p["files"])
                    and all(isinstance(f, str) and FAILED_TEXT.fullmatch(f)
                            for f in p["failed"])):
                return None
            clean.append({k: p[k] for k in ("action", "from", "to",
                                            "from_tag", "to_tag", "self",
                                            "files", "failed")})
    except (ValueError, KeyError, TypeError):
        return None
    return {"other_lines": other, "pins": clean}


def change_line(c):
    return (f"- **{c['area']}** `{c['dependency']}`: {c['change']} "
            f"(read `{c['evidence']}`)")


def check_bump(review, manifest):
    """Return a clean bump review, or raise hp.Rejected. With a manifest,
    every file cited must be one hive fetched, and every dependency named
    one the pull request bumps."""
    if not isinstance(review, dict) or set(review) != {
            "verdict", "summary", "changes", "evidence", "question"}:
        raise hp.Rejected("the review has missing or unexpected fields")
    if review["verdict"] not in BUMP_VERDICTS:
        raise hp.Rejected("the verdict is not safe or needs_person")
    files = actions = None
    if manifest is not None:
        files = {f for p in manifest["pins"] for f in p["files"]}
        actions = {p["action"] for p in manifest["pins"]}

    def items(key):
        value = review[key]
        if not isinstance(value, list):
            raise hp.Rejected(f"{key} is not a list")
        if len(value) > MAX_ITEMS[key]:
            raise hp.Rejected(f"{key} has too many items")
        return value

    def evidence(value):
        path = hp.check_text("evidence", value, MAX_LEN["evidence"])
        path = path.removeprefix("./")
        if ".." in path.split("/") or path.startswith("/") or "`" in path:
            raise hp.Rejected("an evidence path is not a relative path")
        if files is not None and path not in files:
            raise hp.Rejected("the review cites a file hive did not fetch")
        return path

    # The manifest is hive's own index, not upstream text: drop a citation
    # of it rather than reject the review.
    read = list(dict.fromkeys(
        evidence(e) for e in items("evidence")
        if not (isinstance(e, str) and e.rsplit("/", 1)[-1] == hbump.MANIFEST)))
    changes = []
    for c in items("changes"):
        if not isinstance(c, dict) or set(c) != {"dependency", "area",
                                                 "change", "evidence"}:
            raise hp.Rejected("a change is malformed")
        if c["area"] not in BUMP_AREAS:
            raise hp.Rejected("a change area is not recognized")
        dependency = hp.check_text("dependency", c["dependency"],
                                   MAX_LEN["dependency"])
        if "`" in dependency or (actions is not None
                                 and dependency not in actions):
            raise hp.Rejected("a change names a dependency the pull request "
                              "does not bump")
        changes.append({
            "dependency": dependency, "area": c["area"],
            "change": hp.check_text("change", c["change"], MAX_LEN["change"],
                                    code_spans=True),
            "evidence": evidence(c["evidence"])})
        hb.check_line(change_line(changes[-1]))
    return {"verdict": review["verdict"],
            "summary": hp.check_text("summary", review["summary"],
                                     MAX_LEN["summary"]),
            "changes": changes, "evidence": read,
            "question": hp.check_text("question", review["question"],
                                      MAX_LEN["question"])}


def bump_holds(clean, manifest):
    """Why hive's checks send a bump to a person whatever the review says.
    The rules are code, so nothing the model read can change them, and they
    can only turn "safe" into "needs a person"."""
    if manifest is None:
        return ["the upstream changes could not be fetched"]
    holds = []
    if not manifest["pins"]:
        holds.append("hive found no action pin in the diff")
    if manifest["other_lines"]:
        holds.append(f"the diff changes {manifest['other_lines']} line(s) "
                     f"that are not an action pin")
    cited = set(clean["evidence"]) | {c["evidence"] for c in clean["changes"]}
    for p in manifest["pins"]:
        if p["self"]:
            continue
        if not any(f.endswith("/" + hbump.COMPARE) for f in p["files"]):
            holds.append(f"the compare for `{p['action']}` could not be "
                         f"fetched")
        elif not cited & set(p["files"]):
            holds.append(f"the review cites nothing it read for "
                         f"`{p['action']}`")
    return holds


def pin_line(p):
    line = (f"- `{p['action']}` `{p['from_tag'] or p['from'][:7]}` to "
            f"`{p['to_tag'] or p['to'][:7]}`")
    if p["self"]:
        return line + ": the hive itself, covered by its own changelog"
    if p["failed"]:
        return line + ": not fetched: " + "; ".join(p["failed"])
    return line


def render_bump(clean, holds, manifest, matches, run_url):
    """A bump review in the post shape of 0021. Returns (body, verdict); the
    verdict is "needs_person" when the review or any hold says so."""
    verdict = ("needs_person" if holds or clean["verdict"] == "needs_person"
               else "safe")
    words = {"safe": "looks safe", "needs_person": "needs a person"}[verdict]
    lines = [MARKER, f"**Inspector: dependency bump {words}.**"]
    if verdict == "needs_person":
        lines += ["", "**Action needed (maintainer).** Read the upstream "
                  "changes below before you merge this bump. This is advice; "
                  "it neither approves nor blocks."]
    if clean["question"]:
        lines += ["", f"**Action needed (maintainer).** {clean['question']}"]
    lines += ["", f"**Summary.** {clean['summary']}"]
    points = [change_line(c) for c in clean["changes"]] or [
        "- The Inspector found no upstream change that touches permissions, "
        "defaults or tools."]
    points += [f"- Held for a person by hive's checks: {h}." for h in holds]
    if matches:
        listed = ", ".join(f"`{p}`" for p in matches)
        points.append(f"- Only a person merges this: it touches {listed} "
                      f"(`{HUMAN_MERGE_LABEL}`).")
    lines += ["", "**Key points**"] + points
    details = [pin_line(p) for p in (manifest or {"pins": []})["pins"]]
    if clean["evidence"]:
        details.append("- Read: " + ", ".join(f"`{e}`"
                                              for e in clean["evidence"]))
    if details:
        lines += ["", "<details>", "<summary>Pins and evidence</summary>", ""]
        lines += details + ["", "</details>"]
    lines += ["", f"<sub>[Workflow run]({run_url})</sub>"]
    return "\n".join(lines) + "\n", verdict


def make_bump_plan(review, manifest, pr_files, human_merge, head, run_url,
                   think_result="success", error=None):
    """The act job's decision on a bump review. Pure; no I/O. The post is
    always a comment. `verdict` is safe or needs_person after the holds."""
    matches = human_merge_matches(pr_files, human_merge)
    if think_result != "success":
        return {**hp.think_failure(think_result, error), "matches": matches}
    if not SHA.fullmatch(head or ""):
        return {"action": "reject", "matches": matches,
                "reason": "the head commit is not a commit hash"}
    try:
        clean = check_bump(review, manifest)
    except hp.Rejected as err:
        return {"action": "reject", "matches": matches, "reason": str(err)}
    holds = bump_holds(clean, manifest)
    body, verdict = render_bump(clean, holds, manifest, matches,
                                run_url)
    return {"action": "review", "event": "COMMENT", "verdict": verdict,
            "rework": False, "matches": matches, "holds": holds,
            "body": body}


def review_event(clean):
    """APPROVE, REQUEST_CHANGES (blocking or major findings) or COMMENT."""
    serious = any(f["severity"] in ("blocking", "major")
                  for f in clean["findings"])
    if serious:
        return "REQUEST_CHANGES"
    return "APPROVE" if clean["verdict"] == "approve" else "COMMENT"


def headline(verdict, human_pr):
    """The frame's one bold line: role, then outcome in words."""
    if human_pr:
        words = {"APPROVE": "would approve",
                 "REQUEST_CHANGES": "would request changes",
                 "COMMENT": "comments"}[verdict]
    else:
        words = {"APPROVE": "approves",
                 "REQUEST_CHANGES": "changes requested",
                 "COMMENT": "comments"}[verdict]
    return f"**Inspector: {words}.**"


def render_review(clean, verdict, matches, run_url, human_pr=False):
    """The post shape of decision 0021, in order: marker, headline, Action
    needed (only when someone must act), summary, key points, details,
    footer. `verdict` is from `review_event`. On a human pull request the
    headline states what the Inspector would do, because the review itself
    is only a comment. Frame HTML sits on lines of its own."""
    lines = [MARKER, headline(verdict, human_pr)]
    if human_pr:
        if clean["findings"]:
            lines += ["", "**Action needed (author).** Consider the findings "
                      "below. This is advice on a pull request a person "
                      "opened and merges; it neither approves nor blocks."]
    elif verdict == "REQUEST_CHANGES":
        lines += ["", "**Action needed (Builder).** Address the blocking and "
                  "major findings below. The hive's `rework` starts."]
    if clean["question"]:
        lines += ["", f"**Action needed (maintainer).** {clean['question']}"]
    lines += ["", f"**Summary.** {clean['summary']}"]
    points = [finding_line(f) for f in clean["findings"]]
    if matches:
        listed = ", ".join(f"`{p}`" for p in matches)
        points.append(f"- Only a person merges this: it touches {listed} "
                      f"(`{HUMAN_MERGE_LABEL}`).")
    if points:
        lines += ["", "**Key points**"] + points
    if clean["criteria"]:
        label = "Claims" if human_pr else "Acceptance criteria"
        lines += ["", "<details>", f"<summary>{label}</summary>", ""]
        lines += [criterion_line(c) for c in clean["criteria"]]
        lines += ["", "</details>"]
    lines += ["", f"<sub>[Workflow run]({run_url})</sub>"]
    return "\n".join(lines) + "\n"


def make_plan(review, pr_files, human_merge, run_url, think_result="success",
              human_pr=False, error=None):
    """The act job's decision: review or reject. Pure; no I/O. The path rule
    applies whatever the review says. On a human pull request the review is
    always a comment and never asks for a rework, so the plan also carries
    the verdict: what the Inspector concluded. `error` is the think
    session's error type, if it reported one."""
    matches = human_merge_matches(pr_files, human_merge)
    if think_result != "success":
        return {**hp.think_failure(think_result, error), "matches": matches}
    try:
        clean = check_review(review)
    except hp.Rejected as err:
        return {"action": "reject", "matches": matches, "reason": str(err)}
    verdict = review_event(clean)
    event = "COMMENT" if human_pr else verdict
    plan = {"action": "review", "event": event, "matches": matches,
            "rework": event == "REQUEST_CHANGES",
            "body": render_review(clean, verdict, matches, run_url, human_pr)}
    if human_pr:
        plan["verdict"] = verdict
    return plan


def retry_step(human_pr):
    """How to retry the Inspector, as the end of a sentence."""
    if human_pr:
        return "run the Inspector again."
    return f"remove `{hp.HUMAN_LABEL}` and run the Inspector again."


def rejection_comment(reason, run_url, human_pr=False, session_error=None):
    if human_pr:
        advice = ("Dispatch the Inspector again to retry, or review the pull "
                  "request yourself.")
    else:
        advice = (f"Remove `{hp.HUMAN_LABEL}` to let it try again on the "
                  f"next push, or review the pull request yourself.")
    if session_error == hp.BILLING_ERROR:
        action = hp.billing_action(retry_step(human_pr))
    else:
        action = (f"**Action needed (maintainer).** A maintainer should look. "
                  f"{advice}")
    return (f"{MARKER}\n**Inspector: could not review.**\n\n{action}\n\n"
            f"The Inspector could not review: {reason}.\n\n"
            f"<sub>[Workflow run]({run_url})</sub>\n")


def failed_comment(run_url, human_pr=False, session_error=None):
    """The act job failed before it could post a review. Written by the
    workflow's failure step, through `post`."""
    action = hp.failed_action(retry_step(human_pr), session_error)
    return (f"{MARKER}\n**Inspector: failed before posting a review.**\n\n"
            f"{action}\n\n<sub>[Workflow run]({run_url})</sub>\n")


def post_json(path, payload):
    subprocess.run(["gh", "api", "--method", "POST", path, "--input", "-"],
                   check=True, text=True, input=json.dumps(payload),
                   capture_output=True)


def bump_check(head, run_url, kind, summary):
    """The check run a bump review posts on the head commit. `kind` is a
    verdict, "reject" or "failed"; anything but "safe" asks for a person."""
    if not SHA.fullmatch(head or ""):
        raise ValueError("a bump check needs the head commit's hash")
    return {"name": BUMP_CHECK, "head_sha": head, "status": "completed",
            "conclusion": BUMP_CONCLUSIONS.get(kind, "action_required"),
            "details_url": run_url,
            "output": {"title": BUMP_TITLES[kind],
                       "summary": summary[:CHECK_SUMMARY_MAX]}}


def apply_bump(plan, repo, pr, head, run_url):
    """A bump review writes a check run on the head commit, then the
    human-merge label through the issues API. Its token can't write a
    pull request, so it can't comment, approve or merge (0029, 0032). A
    failed label only warns: failing the job would post a later "failed"
    check run over the verdict, which already names the human-merge paths."""
    if plan["action"] == "reject":
        post_json(f"repos/{repo}/check-runs", bump_check(
            head, run_url, "reject", rejection_comment(
                plan["reason"], run_url, human_pr=True,
                session_error=plan.get("session_error"))))
    else:
        post_json(f"repos/{repo}/check-runs", bump_check(
            head, run_url, plan["verdict"], plan["body"]))
    if plan.get("matches"):
        try:
            post_json(f"repos/{repo}/issues/{pr}/labels",
                      {"labels": [HUMAN_MERGE_LABEL]})
        except subprocess.CalledProcessError as e:
            print(f"::warning::the verdict is posted, but adding "
                  f"{HUMAN_MERGE_LABEL} failed: "
                  f"{(e.stderr or '').strip() or e.returncode}")
    print("reject: done" if plan["action"] == "reject"
          else f"review: {plan['verdict']}")


def apply_plan(plan, repo, number, pr, head, run_url, human_pr=False,
               bump=False):
    """Post the review and labels with GH_TOKEN (the Inspector App's).
    `number` is the issue. Pull-request mode (`human_pr`) has none: it
    touches only the pull request and always posts a comment review. A
    bump review (`bump`, with `human_pr`) is a check run."""
    if plan["action"] == "skip":
        # The stop switch: write nothing, not even a label (0023).
        print(f"skip: {plan['reason']}")
        return
    if bump:
        if not human_pr:
            raise ValueError("a bump review has no issue")
        apply_bump(plan, repo, pr, head, run_url)
        return
    if plan["action"] == "relabel":
        # The review is already on the head commit; only its label move
        # failed. Finish it without a second review (#82). A pull request
        # with no issue has no label to move.
        if human_pr:
            raise ValueError("a relabel plan needs an issue")
        hp.gh("issue", "edit", str(number), "--repo", repo, "--add-label",
              plan["label"], "--remove-label", hb.REVIEW_LABEL)
        print(f"relabel: {plan['label']}")
        return
    if plan.get("matches"):
        hp.gh("pr", "edit", str(pr), "--repo", repo, "--add-label",
              HUMAN_MERGE_LABEL)
    if plan["action"] == "reject":
        if human_pr:
            subprocess.run(["gh", "pr", "comment", str(pr), "--repo", repo,
                            "--body-file", "-"], check=True, text=True,
                           input=rejection_comment(plan["reason"], run_url,
                                                   human_pr=True,
                                                   session_error=plan.get(
                                                       "session_error")))
            print("reject: done")
            return
        hp.gh("issue", "edit", str(number), "--repo", repo, "--add-label",
              hp.HUMAN_LABEL)
        subprocess.run(["gh", "issue", "comment", str(number), "--repo", repo,
                        "--body-file", "-"], check=True, text=True,
                       input=rejection_comment(plan["reason"], run_url,
                                               session_error=plan.get(
                                                   "session_error")))
        print("reject: done")
        return
    # The plan file is not what keeps a human pull request comment-only.
    event = "COMMENT" if human_pr else plan["event"]
    payload = json.dumps({"commit_id": head, "event": event,
                          "body": plan["body"]})
    subprocess.run(["gh", "api", "--method", "POST",
                    f"repos/{repo}/pulls/{pr}/reviews", "--input", "-"],
                   check=True, text=True, input=payload, capture_output=True)
    if human_pr:
        print(f"review: {event}")
        return
    # `rework` meets the Builder's round cap (0012); the App's `inspected`
    # label event wakes the Judge (0015).
    hp.gh("issue", "edit", str(number), "--repo", repo, "--add-label",
          next_label(plan["rework"]), "--remove-label", hb.REVIEW_LABEL)
    print(f"review: {plan['event']}")


def plan_record(plan, number, stage, think_result=None, usage=None,
                subject="issue"):
    """`subject` names what `number` is: "issue", or "pr" in pull-request
    mode, where the record has no issue field."""
    fields = {"role": "inspector", "stage": stage, subject: number,
              "action": plan["action"]}
    if plan["action"] in ("reject", "skip"):
        fields["reason"] = plan["reason"]
    if plan["action"] == "relabel":
        fields["label"] = plan["label"]
    if plan["action"] == "review":
        fields["event"] = plan["event"]
        if "verdict" in plan:  # pull-request mode, where event is COMMENT
            fields["verdict"] = plan["verdict"]
    if plan.get("matches"):
        fields["human_merge"] = plan["matches"]
    if think_result is not None:
        fields["think_result"] = think_result
    if usage is not None:
        fields["usage"] = usage
    return fields


def add_subject(parser):
    """`--issue` or `--pr`, exactly one: the mode of the run."""
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--issue", type=int,
                       help="issue mode: the issue the Builder worked on")
    group.add_argument("--pr", type=int,
                       help="pull-request mode: a pull request with no issue")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    g = sub.add_parser("gate")
    g.add_argument("--repo", required=True)
    add_subject(g)
    g.add_argument("--human-prs", choices=("true", "false"), default="false",
                   help="with --pr: the repository's review.human_prs policy")
    g.add_argument("--dependency-bumps", choices=("true", "false"),
                   default="false",
                   help="with --pr: the repository's review.dependency_bumps "
                        "policy, for a Dependabot pull request")
    g.add_argument("--hive-repo", default="",
                   help="the hive's own repository: a bump of only it is "
                        "skipped")
    g.add_argument("--reviewer", default="",
                   help="the Inspector App's login, to skip reviewed commits")
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--output", default=None)
    g.add_argument("--summary", default=None,
                   help="with --pr: file to append a skip's reason to "
                        "($GITHUB_STEP_SUMMARY)")
    c = sub.add_parser("context")
    c.add_argument("--repo", required=True)
    add_subject(c)
    c.add_argument("--head", default=None,
                   help="the head commit the gate fixed; fail if it moved")
    c.add_argument("--out", required=True)
    c.add_argument("--dry-run", action="store_true",
                   help="read the issue as it is, approved or not")
    p = sub.add_parser("plan")
    p.add_argument("--repo", required=True)
    add_subject(p)
    p.add_argument("--review", default=None,
                   help="the think job's review; not with --relabel")
    p.add_argument("--relabel", default=None,
                   choices=sorted(set(LABEL_FOR_REVIEW.values())),
                   help="the gate's label for a review already posted")
    p.add_argument("--human-merge", default="")
    p.add_argument("--run-url", required=True)
    p.add_argument("--think-result", default="success")
    p.add_argument("--usage-env", default="THINK_USAGE",
                   help="environment variable holding the think job's usage, "
                   "which may name a session error")
    p.add_argument("--bump", action="store_true",
                   help="with --pr: the gate chose the bump lens")
    p.add_argument("--head", default=None,
                   help="with --bump: the head commit the gate fixed")
    p.add_argument("--upstream-env", default="UPSTREAM",
                   help="with --bump: environment variable holding the "
                        "think job's upstream manifest")
    p.add_argument("--out", required=True)
    o = sub.add_parser("post", help="print a post the workflow writes itself")
    o.add_argument("--kind", required=True, choices=("failed",))
    o.add_argument("--human-pr", action="store_true",
                   help="the run was on a pull request with no issue")
    o.add_argument("--check-head", default=None,
                   help="a bump review: print the check run for this head "
                        "commit as JSON instead of a comment")
    o.add_argument("--run-url", required=True)
    o.add_argument("--think-result", default=None,
                   help="a session error is named only if this isn't success")
    o.add_argument("--usage-env", default="THINK_USAGE")
    a = sub.add_parser("apply")
    a.add_argument("--repo", required=True)
    # --pr is the pull request to post on in both modes, so it cannot select
    # the mode here: exactly one of --issue and --human-pr does.
    a.add_argument("--issue", type=int, default=None,
                   help="issue mode: the issue the Builder worked on")
    a.add_argument("--human-pr", action="store_true",
                   help="pull-request mode: --pr has no issue")
    a.add_argument("--bump", action="store_true",
                   help="with --human-pr: post the bump review as a check "
                        "run")
    a.add_argument("--pr", type=int, required=True)
    a.add_argument("--head", required=True)
    a.add_argument("--plan", required=True)
    a.add_argument("--run-url", required=True)
    a.add_argument("--think-result", default=None)
    a.add_argument("--usage-env", default="THINK_USAGE")
    args = parser.parse_args(argv)
    if args.command == "post":
        body = failed_comment(
            args.run_url, args.human_pr,
            hp.post_session_error(args.think_result,
                                  os.environ.get(args.usage_env)))
        if args.check_head is not None:
            body = json.dumps(bump_check(args.check_head, args.run_url,
                                         "failed", body))
        sys.stdout.write(body)
        return 0
    if args.command == "apply":
        if (args.issue is None) != args.human_pr:
            a.error("give exactly one of --issue N and --human-pr")
        human_pr = args.human_pr
    else:
        human_pr = args.issue is None
    number, subject = (args.pr, "pr") if human_pr else (args.issue, "issue")

    if args.command == "plan" and (args.review is None) == (
            args.relabel is None):
        p.error("give exactly one of --review FILE and --relabel LABEL")
    if args.command == "plan" and args.relabel and human_pr:
        p.error("--relabel needs --issue: a pull request with no issue has "
                "no label to move")
    if args.command == "plan" and args.bump and not (human_pr and args.head):
        p.error("--bump needs --pr and --head")
    if args.command == "apply" and args.bump and not human_pr:
        a.error("--bump needs --human-pr")

    # The stop switch first, in the gate and again before the act job writes.
    halt = (hp.fetch_halt(args.repo, "inspector")
            if args.command in ("gate", "plan") else None)

    if args.command == "gate":
        relabel = None
        mode = "pr" if human_pr else "issue"
        if halt:
            why, pr = halt, None
        elif human_pr and is_dependabot(pr := fetch_pr(args.repo, args.pr)):
            # GitHub sets the author, so this is the one place the bump
            # lens is chosen (0029).
            mode = "bump"
            enabled = args.dependency_bumps == "true"
            pins = (hbump.parse_pins(fetch_pr_diff(args.repo, args.pr))[0]
                    if enabled else [])
            why = gate_bump(pr, enabled, pins, args.hive_repo)
        elif human_pr:
            reviewed = (fetch_reviewed_commits(args.repo, args.pr,
                                               args.reviewer)
                        if pr and args.reviewer and not args.dry_run
                        else {})
            why = gate_pr(pr, args.human_prs == "true", reviewed)
        else:
            issue = hb.fetch_issue(args.repo, args.issue)
            pr = fetch_builder_pr(args.repo, args.issue)
            if args.dry_run:
                why = None if pr else "there is no open Builder pull request"
            else:
                reviewed = (fetch_reviewed_commits(args.repo, pr["number"],
                                                   args.reviewer)
                            if pr and args.reviewer else {})
                why = gate(issue, pr, reviewed)
                if why == ALREADY_REVIEWED:
                    relabel = pending_label(reviewed, pr)
                    why = None if relabel else why
        if args.output:
            with open(args.output, "a") as f:
                f.write(f"pr={pr['number'] if pr else ''}\n"
                        f"head={pr['headRefOid'] if pr else ''}\n"
                        f"relabel={relabel or ''}\n"
                        f"mode={mode}\n")
        if why:
            print(f"skip: {why}")
            if human_pr and args.summary:
                with open(args.summary, "a") as f:
                    f.write(f"Inspector skipped pull request #{args.pr}: "
                            f"{why}\n")
            hp.emit_record("run", args.repo, plan_record(
                {"action": "skip", "reason": why}, number, "gate",
                subject=subject))
            return 3
        if relabel:
            print(f"relabel: the review on {pr['headRefOid'][:7]} is posted; "
                  f"move the issue to {relabel}")
        else:
            lens = " (dependency bump)" if mode == "bump" else ""
            print(f"review PR #{pr['number']} at {pr['headRefOid'][:7]}"
                  f"{lens}")
        return 0

    if args.command == "context":
        comments = ()
        if human_pr:
            issue = None
            pr = fetch_pr(args.repo, args.pr)
        else:
            history = hb.fetch_history(args.repo, args.issue, args.dry_run)
            issue = hb.as_read(hb.fetch_issue(args.repo, args.issue), history)
            pr = fetch_builder_pr(args.repo, args.issue)
            comments, stops = hb.as_approved(history, args.dry_run)
            if stops:
                return hb.stop(stops)
            hb.note_left_out(history, comments)
        if pr is None:
            print("no such pull request" if human_pr
                  else "no open Builder pull request", file=sys.stderr)
            return 1
        if args.head and pr["headRefOid"] != args.head:
            print("the pull request changed since the gate; dispatch again",
                  file=sys.stderr)
            return 1
        with open(args.out, "w") as f:
            json.dump(hive_shown.show_context(
                build_context(issue, pr, comments)), f, indent=2)
        return 0

    if args.command == "plan" and halt:
        with open(args.out, "w") as f:
            json.dump({"action": "skip", "reason": halt}, f, indent=2)
        print(f"skip: {halt}")
        return 0

    if args.command == "plan" and args.relabel:
        result = {"action": "relabel", "label": args.relabel}
        with open(args.out, "w") as f:
            json.dump(result, f, indent=2)
        print(f"relabel: {args.relabel}")
        return 0

    if args.command == "plan":
        pr = (fetch_pr(args.repo, args.pr) if human_pr
              else fetch_builder_pr(args.repo, args.issue))
        files = [f["path"] for f in pr.get("files", [])] if pr else []
        try:
            with open(args.review) as f:
                review = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            review = None
        error = hp.session_error(os.environ.get(args.usage_env))
        if args.bump:
            result = make_bump_plan(
                review, load_manifest(os.environ.get(args.upstream_env)),
                files, hb.read_list(args.human_merge), args.head,
                args.run_url, args.think_result, error)
        else:
            result = make_plan(review, files, hb.read_list(args.human_merge),
                               args.run_url, args.think_result,
                               human_pr=human_pr, error=error)
        with open(args.out, "w") as f:
            json.dump(result, f, indent=2)
        print(f"{result['action']}: {result.get('event', result.get('reason'))}"
              + (f"; human-merge: {', '.join(result['matches'])}"
                 if result.get("matches") else ""))
        return 0

    with open(args.plan) as f:
        plan = json.load(f)
    apply_plan(plan, args.repo, args.issue, args.pr, args.head, args.run_url,
               human_pr=human_pr, bump=args.bump)
    hp.emit_record("run", args.repo, plan_record(
        plan, number, "act", args.think_result,
        hp.parse_usage(os.environ.get(args.usage_env)), subject=subject))
    return 0


if __name__ == "__main__":
    sys.exit(main())
