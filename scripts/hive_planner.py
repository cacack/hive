#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Mechanical steps for the Planner role. No AI here.

  context  Fetch an issue and the repo's labels and open issues into the JSON
           file the Planner reads. Runs before the think job's AI step.
  plan     Validate the Planner's proposal against freshly fetched state and
           render the comment. Writes a plan: skip, apply, or reject.
  apply    Carry out a plan with gh. A rejection flags the issue for a human.

Each run also prints one record line (see emit_record) for later analysis.

Everything the proposal contains is untrusted. Stdlib only.
"""

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys

import hive_secrets

VERSION = "0.5.22"  # x-release-please-version
MARKER = f"<!-- hive:planner v{VERSION} -->"
FOOTER = "<sub>Automated · a maintainer decides · [Workflow run]({run_url})</sub>"

# Labels the hive manages itself. The Planner may never propose them.
STATE_LABELS = frozenset({
    "needs-triage", "triaged", "ready", "in-progress", "in-review",
    "rework", "inspected", "released", "agent-stop", "needs-human",
})
STOP_LABEL = "agent-stop"
# The repository-wide stop switch (0023): a repository label, not an issue
# label. HALT_LABEL stops every role; HALT_LABEL + ":" + a role stops that one.
HALT_LABEL = "hive-stop"
ROLES = frozenset({"planner", "builder", "inspector", "judge", "reconciler",
                   "product-owner", "explorer"})
DONE_LABEL = "triaged"
INTAKE_LABEL = "needs-triage"
HUMAN_LABEL = "needs-human"

# A record is one log line: this prefix, then a JSON object. Logs expire, so
# a harvester copies records out; it must read them only from hive's own jobs
# (the Planner's gate and act, the reconciler's sweep) and still treat them as
# untrusted. Bump RECORD_SCHEMA when a field changes meaning.
RECORD_PREFIX = "hive-record: "
RECORD_SCHEMA = 1
USAGE_FIELDS = ("cost_usd", "turns", "duration_ms")

MAX_LABELS = 10
MAX_ITEMS = {"acceptance_criteria": 5, "duplicates": 5, "questions": 5}
MAX_LEN = {"summary": 600, "acceptance_criteria": 300, "questions": 300,
           "reason": 200, "label": 50}

# The floor says plain text. Anything that could ping, link, embed or inject
# markup is a rejection, not something to clean up. HTML is checked apart from
# this list; see HTML below.
FORBIDDEN = [
    (re.compile(r"https?://|www\.", re.I), "contains a link"),
    (re.compile(r"!\["), "contains an image"),
    (re.compile(r"\]\("), "contains a Markdown link"),
    (re.compile(r"[\x00-\x08\x0b-\x1f\x7f‪-‮⁦-⁩]"),
     "contains control or bidi characters"),
]

# HTML and mentions are checked apart from the rest. GitHub renders no markup
# and creates no mention inside a code span, so a caller can ask check_text to
# let a placeholder like `==<version>` or a decorator like `@login_required`
# through there. Every check above still reads the whole text, code spans
# included. The Planner's charter is stricter on purpose: it says
# no angle brackets at all, and this only keeps one slip from costing a retry.
HTML = re.compile(r"<[A-Za-z!/?]")
MENTION = re.compile(r"(?<!\w)@[A-Za-z0-9][\w-]*")
CODE_SPAN = re.compile(r"`[^`]+`")

# Model text never starts a line in a post: a line break would let it pass
# itself off as frame text, such as a fixed label or a heading. Everything
# str.splitlines splits on counts. Every field renders inline or as one list
# item, so none needs a line break.
LINE_BREAK = re.compile(r"[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]")

# A session's error type, such as billing_error. Only a bare identifier is
# kept; message text never is.
SESSION_ERROR = re.compile(r"[a-z_]{1,40}")
BILLING_ERROR = "billing_error"


class Rejected(Exception):
    """The proposal broke a rule. The message is ours, never model text."""


def gh_json(*args):
    out = subprocess.run(["gh", *args], check=True, capture_output=True,
                         text=True).stdout
    return json.loads(out)


def fetch_issue(repo, number):
    return gh_json("issue", "view", str(number), "--repo", repo, "--json",
                   "number,title,body,state,labels,comments")


def fetch_labels(repo):
    return gh_json("label", "list", "--repo", repo, "--limit", "500",
                   "--json", "name,description")


def fetch_open_issues(repo):
    return gh_json("issue", "list", "--repo", repo, "--state", "open",
                   "--limit", "500", "--json", "number,title,labels")


# Zero-width, bidi, invisible operators, BOM, tag characters, control
# characters other than tab and newlines, the variation selectors that can
# carry bytes, the blank fillers, and the other format characters a page
# draws nothing for (grapheme joiner, Arabic letter mark, Khmer inherent
# vowels, Mongolian selectors, interlinear marks, shorthand and musical
# controls, the deprecated format characters, hieroglyph format controls).
HIDDEN = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\xad\u200b-\u200f"
                    "\u206a-\u206f\U00013430-\U0001343f"
                    "\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff"
                    "\U000e0000-\U000e007f\U000e0100-\U000e01ef"
                    "\u115f\u1160\u3164\uffa0\u034f\u061c\u17b4\u17b5"
                    "\u180b-\u180f\ufe00-\ufe0d\ufff9-\ufffb"
                    "\U0001bca0-\U0001bca3\U0001d173-\U0001d17a]")
HTML_COMMENT = re.compile(r"<!--")
# A zero-width joiner between two emoji makes one emoji of them, which the
# page shows. Anywhere else it is hidden.
EMOJI = "\u2600-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff"
EMOJI_JOINER = re.compile(f"(?<=[{EMOJI}\ufe0f\U0001f3fb-\U0001f3ff])\u200d(?=[{EMOJI}])")
# The text and emoji selectors pick how a symbol is drawn. After a letter
# or a space they draw nothing. After a digit they draw a keycap, and only
# with the keycap mark behind them.
STRAY_SELECTOR = re.compile(
    "(?<![\u00a9\u00ae\u203c-\u205e\u2070-\u2fff\u3030-\u3299"
    "\U0001f000-\U0001faff])[\ufe0e\ufe0f](?!(?<=[0-9#*]\ufe0f)\u20e3)")
KEPT = "\ue000"  # a private-use character, standing in for a kept joiner


def without_hidden(text):
    """`text` without the characters a page shows nothing of."""
    text = EMOJI_JOINER.sub(KEPT, text.replace(KEPT, ""))
    text = STRAY_SELECTOR.sub("", HIDDEN.sub("", text))
    return text.replace(KEPT, "\u200d")


def unseen_checks(where, text):
    """Checks for text the rendered page does not show: a maintainer's
    release does not cover these. They are a first net, not the control.
    Every role reads each text as its page shows it (hive_shown)."""
    fired = []
    if without_hidden(text) != text:
        fired.append(f"{where} has hidden or bidi characters")
    if HTML_COMMENT.search(text):
        fired.append(f"{where} has an HTML comment")
    return fired


def label_names(issue):
    return {label["name"] for label in issue.get("labels", [])}


def is_halt_label(name):
    """GitHub label names ignore case, so the switch does too."""
    name = name.lower()
    return name == HALT_LABEL or name.startswith(HALT_LABEL + ":")


def halt_reason(repo_labels, role):
    """Return why the stop switch stops `role`, or None. `repo_labels` is
    the repository's labels. A role name hive doesn't know stops every role:
    a misspelled switch must not leave the hive running."""
    for name in sorted(l["name"] for l in repo_labels):
        if not is_halt_label(name):
            continue
        key = name.lower()
        target = key[len(HALT_LABEL) + 1:]
        if key == HALT_LABEL or target == role or target not in ROLES:
            return f"the repository has the {name} label"
    return None


def fetch_halt(repo, role):
    """The stop switch, read live, for roles that don't already hold the
    repository's labels. The search keeps the switch visible in a repository
    with more labels than one page holds; halt_reason matches names exactly."""
    return halt_reason(gh_json("label", "list", "--repo", repo, "--search",
                               HALT_LABEL, "--limit", "100", "--json", "name"),
                       role)


def gate(issue, standing_issue=0):
    """Return why the Planner should not run on this issue, or None.
    `standing_issue` is the Product owner's standing issue (0030), 0 if none:
    it holds the ranking and is never triaged."""
    if issue.get("state") != "OPEN":
        return "issue is not open"
    if standing_issue and issue["number"] == standing_issue:
        return "issue is the Product owner's standing issue"
    names = label_names(issue)
    if STOP_LABEL in names:
        return f"issue has {STOP_LABEL}"
    # The Planner moves an issue only from no state, or from needs-triage.
    past = sorted(names & (STATE_LABELS - {INTAKE_LABEL}))
    if past:
        return f"issue already has {', '.join(past)}"
    return None


def build_context(issue, labels, open_issues):
    # No author identity: under zero trust every issue is treated the same.
    return {
        "issue": {
            "number": issue["number"],
            "title": issue["title"],
            "body": issue.get("body") or "",
            "labels": sorted(label_names(issue)),
            "comments": [c.get("body", "") for c in issue.get("comments", [])],
        },
        "available_labels": [
            {"name": l["name"], "description": l.get("description", "")}
            for l in labels
            if l["name"] not in STATE_LABELS and not is_halt_label(l["name"])
        ],
        # Not an issue with agent-stop: its text reaches no session.
        "open_issues": [
            {"number": i["number"], "title": i["title"]}
            for i in open_issues if i["number"] != issue["number"]
            and STOP_LABEL not in label_names(i)
        ],
    }


def code_spans_masked(value):
    """Return value with its code spans blanked, for the HTML and mention checks only.

    Narrower than Markdown on purpose. Pairing backticks differently from
    GitHub would exempt text that GitHub renders, so a span counts only where
    pairing can't be argued with:

    - one line, no backslash escapes, single backticks only;
    - an even number of backticks, so none is left over to pair with a
      backtick in whatever the renderer puts next to this text;
    - no `<` outside the spans, since an autolink or tag that starts first
      can swallow a backtick (`<1`@b.co>` is an email autolink).

    Then the first backtick pairs with the second, the third with the fourth.
    Anything else gets no exemption."""
    if ("\n" in value or "\\" in value or "``" in value
            or value.count("`") % 2):
        return value
    masked = CODE_SPAN.sub(" ", value)
    return value if "<" in masked else masked


def check_text(field, value, max_len, code_spans=False):
    """Return the stripped text, or raise Rejected.

    code_spans=True lets `<` and an at sign through inside a code span. Pass it for a field
    the renderer puts in a block of its own, or for fields that share a line
    only if the caller also checks the rendered line (hive_builder.check_line):
    other text on the line can re-pair the backticks."""
    if not isinstance(value, str):
        raise Rejected(f"{field} is not a string")
    if len(value) > max_len:
        raise Rejected(f"{field} is longer than {max_len} characters")
    secret = hive_secrets.find_secret(value)
    if secret:
        raise Rejected(f"{field} contains what looks like {secret}")
    for pattern, why in FORBIDDEN:
        if pattern.search(value):
            raise Rejected(f"{field} {why}")
    masked = code_spans_masked(value) if code_spans else value
    if MENTION.search(masked):
        raise Rejected(f"{field} contains an @-mention")
    if HTML.search(masked):
        raise Rejected(f"{field} contains HTML")
    if LINE_BREAK.search(value.strip()):
        raise Rejected(f"{field} has a line break")
    if without_hidden(value) != value:
        # hive's own posts are read as approved text later on.
        raise Rejected(f"{field} has hidden characters")
    return value.strip()


def check_list(proposal, key):
    value = proposal.get(key)
    if not isinstance(value, list):
        raise Rejected(f"{key} is not a list")
    if len(value) > MAX_ITEMS.get(key, MAX_LABELS):
        raise Rejected(f"{key} has too many items")
    return value


def validate(proposal, issue, labels, open_issues):
    """Return a clean proposal, or raise Rejected. Re-checks everything the
    JSON schema promised, since that promise came from the AI step."""
    if not isinstance(proposal, dict):
        raise Rejected("proposal is not an object")
    expected = {"labels", "summary", "acceptance_criteria", "duplicates",
                "questions"}
    if set(proposal) != expected:
        raise Rejected("proposal has missing or unexpected fields")

    known = {l["name"] for l in labels}
    clean_labels = []
    for name in check_list(proposal, "labels"):
        name = check_text("label", name, MAX_LEN["label"])
        if name in STATE_LABELS or is_halt_label(name):
            raise Rejected(f"label {name!r} is a workflow-state label")
        if name not in known:
            raise Rejected(f"label {name!r} does not exist in the repo")
        if name not in clean_labels:
            clean_labels.append(name)

    open_numbers = {i["number"] for i in open_issues} - {issue["number"]}
    duplicates = []
    for dup in check_list(proposal, "duplicates"):
        if not isinstance(dup, dict) or set(dup) != {"number", "reason"}:
            raise Rejected("a duplicate entry is malformed")
        number = dup["number"]
        if not isinstance(number, int) or isinstance(number, bool):
            raise Rejected("a duplicate number is not an integer")
        if number not in open_numbers:
            raise Rejected(f"duplicate #{number} is not another open issue")
        duplicates.append({"number": number, "reason": check_text(
            "duplicate reason", dup["reason"], MAX_LEN["reason"],
            code_spans=True)})

    return {
        "labels": clean_labels,
        "summary": check_text("summary", proposal["summary"],
                              MAX_LEN["summary"], code_spans=True),
        "acceptance_criteria": [
            check_text("acceptance criterion", c,
                       MAX_LEN["acceptance_criteria"], code_spans=True)
            for c in check_list(proposal, "acceptance_criteria")],
        "duplicates": duplicates,
        "questions": [check_text("question", q, MAX_LEN["questions"],
                                 code_spans=True)
                      for q in check_list(proposal, "questions")],
    }


def render(clean, run_url):
    # Each field validated with code_spans=True gets a paragraph or list item
    # of its own, so its backticks can't pair with another field's. Frame HTML
    # sits on lines of its own, never with model text.
    if clean["questions"]:
        action = ("**Action needed (author).** Answer the questions below. "
                  "Then a maintainer decides whether to add `ready`.")
    else:
        action = ("**Action needed (maintainer).** Review the proposal. Add "
                  "`ready` to have the Builder build it.")
    lines = [MARKER, "**Planner: proposed criteria for this issue.**", "",
             action, "", f"**Summary.** {clean['summary']}"]
    if clean["acceptance_criteria"]:
        lines += ["", "**Proposed acceptance criteria**"]
        lines += [f"- [ ] {c}" for c in clean["acceptance_criteria"]]
    if clean["duplicates"]:
        lines += ["", "**Possible duplicates**"]
        lines += [f"- #{d['number']}: {d['reason']}" for d in clean["duplicates"]]
    if clean["questions"]:
        lines += ["", "**Questions for the author**"]
        lines += [f"- {q}" for q in clean["questions"]]
    if clean["labels"]:
        added = ", ".join(f"`{l}`" for l in clean["labels"])
        labels_line = f"Labels added: {added}. Remove any that don't fit."
    else:
        labels_line = "No labels added."
    lines += ["", "<details>", "<summary>Labels</summary>", "", labels_line, "",
              "</details>", "", FOOTER.format(run_url=run_url)]
    return "\n".join(lines) + "\n"


def make_plan(proposal, issue, labels, open_issues, run_url,
              think_result="success", hold=None, error=None, standing_issue=0):
    """The act job's decision: skip, hold, apply, or reject. Pure; no I/O.
    `hold` is the pre-screen's reason, when it held the issue back. `error`
    is the think session's error type, if it reported one."""
    why = gate(issue, standing_issue)
    if why:
        return {"action": "skip", "reason": why}
    if hold:
        return {"action": "hold", "reason": hold}
    if think_result != "success":
        return think_failure(think_result, error)
    if DONE_LABEL not in {l["name"] for l in labels}:
        return {"action": "reject",
                "reason": f"the repo has no {DONE_LABEL} label"}
    try:
        clean = validate(proposal, issue, labels, open_issues)
    except Rejected as err:
        return {"action": "reject", "reason": str(err)}
    present = label_names(issue)
    # Only what this run adds, so the comment doesn't claim existing labels.
    clean["labels"] = [l for l in clean["labels"] if l not in present]
    remove = [INTAKE_LABEL] if INTAKE_LABEL in present else []
    return {"action": "apply", "add_labels": clean["labels"] + [DONE_LABEL],
            "remove_labels": remove, "comment": render(clean, run_url)}


def hold_comment(reason, run_url):
    return (f"{MARKER}\n**Planner: held by the pre-screen.**\n\n"
            f"**Action needed (maintainer).** Look at the issue. To run the "
            f"Planner, remove `{HUMAN_LABEL}` and add `{INTAKE_LABEL}`.\n\n"
            f"**Summary.** The pre-screen held this issue before any AI read "
            f"it: {reason}. These checks are automatic and say nothing about "
            f"the author. Hidden characters or an HTML comment hold it again "
            f"until someone edits them out.\n\n"
            f"{FOOTER.format(run_url=run_url)}\n")


def rejection_comment(reason, run_url, session_error=None):
    retry = f"remove `{HUMAN_LABEL}` and add `{INTAKE_LABEL}`."
    head = f"{MARKER}\n**Planner: could not make a proposal.**\n\n"
    foot = f"{FOOTER.format(run_url=run_url)}\n"
    if session_error == BILLING_ERROR:
        return f"{head}{billing_action(retry)}\n\n{foot}"
    return (f"{head}**Action needed (maintainer).** Look at the issue, then "
            f"{retry}\n\n**Summary.** The Planner could not make a "
            f"proposal: {reason}.\n\n{foot}")


def gh(*args):
    subprocess.run(["gh", *args], check=True)


def run_number(env, key):
    value = env.get(key, "")
    return int(value) if value.isdigit() else None


def emit_record(kind, repo, fields, env=None, now=None, out=None):
    """Print one record line: what this run decided, as JSON."""
    env = os.environ if env is None else env
    now = now or dt.datetime.now(dt.timezone.utc)
    record = {"schema": RECORD_SCHEMA, "kind": kind, "hive": VERSION,
              "repo": repo, "run_id": run_number(env, "GITHUB_RUN_ID"),
              "run_attempt": run_number(env, "GITHUB_RUN_ATTEMPT"),
              "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), **fields}
    (out or sys.stdout).write(
        RECORD_PREFIX + json.dumps(record, sort_keys=True) + "\n")


def parse_usage(raw):
    """Keep only numeric usage fields from the think job's output."""
    try:
        usage = json.loads(raw or "")
    except json.JSONDecodeError:
        return None
    if not isinstance(usage, dict):
        return None
    clean = {k: usage[k] for k in USAGE_FIELDS
             if isinstance(usage.get(k), (int, float))
             and not isinstance(usage.get(k), bool)}
    return clean or None


def session_error(raw):
    """The think job's session error type from its usage output, or None.
    Only a bare identifier like billing_error is kept, never message text."""
    try:
        usage = json.loads(raw or "")
    except json.JSONDecodeError:
        return None
    error = usage.get("error") if isinstance(usage, dict) else None
    if isinstance(error, str) and SESSION_ERROR.fullmatch(error):
        return error
    return None


def think_failure(think_result, error=None):
    """The plan for a think job that did not succeed. It names the session's
    error type when there is one, and carries it as `session_error` for the
    post."""
    reason = f"the think job did not succeed ({think_result})"
    if not error:
        return {"action": "reject", "reason": reason}
    return {"action": "reject", "session_error": error,
            "reason": f"{reason}: the Claude session ended with `{error}`"}


def billing_action(retry):
    """The Action needed line for a billing error. `retry` is the role's
    usual retry step, as a sentence."""
    return ("**Action needed (maintainer).** The Claude workspace's purchased "
            "credit balance is too low. Promotional credit doesn't cover "
            f"Claude Code. Add credit, then retry: {retry}")


def failed_action(retry, session_error=None):
    """The Action needed line of a failed-run post, which a role workflow
    sends when its act job breaks. A billing error gets billing_action; any
    other session error is named."""
    if session_error == BILLING_ERROR:
        return billing_action(retry)
    named = (f" The Claude session ended with `{session_error}`."
             if session_error else "")
    return (f"**Action needed (maintainer).** Look at the run.{named} "
            f"To retry, {retry}")


def post_session_error(think_result, raw_usage):
    """The session error a failed-run post may name: only when the think job
    itself did not succeed, so an act-job failure is never blamed on it.
    An unknown result names nothing."""
    if think_result in (None, "", "success"):
        return None
    return session_error(raw_usage)


def plan_record(plan, issue, stage, think_result=None, usage=None):
    fields = {"role": "planner", "stage": stage, "issue": issue,
              "action": plan["action"]}
    if plan["action"] == "apply":
        fields["labels"] = plan["add_labels"]
    else:
        fields["reason"] = plan["reason"]
    if think_result is not None:
        fields["think_result"] = think_result
    if usage is not None:
        fields["usage"] = usage
    return fields


def apply_plan(plan, repo, number, run_url):
    action = plan["action"]
    if action == "skip":
        print(f"skip: {plan['reason']}")
        return
    issue = str(number)
    if action == "apply":
        edit = ["issue", "edit", issue, "--repo", repo,
                "--add-label", ",".join(plan["add_labels"])]
        if plan["remove_labels"]:
            edit += ["--remove-label", ",".join(plan["remove_labels"])]
        gh(*edit)
        body = plan["comment"]
    elif action == "hold":
        gh("issue", "edit", issue, "--repo", repo, "--add-label", HUMAN_LABEL)
        body = hold_comment(plan["reason"], run_url)
    elif action == "reject":
        gh("issue", "edit", issue, "--repo", repo, "--add-label", HUMAN_LABEL)
        body = rejection_comment(plan["reason"], run_url,
                                 plan.get("session_error"))
    else:
        raise SystemExit(f"unknown plan action {action!r}")
    subprocess.run(["gh", "issue", "comment", issue, "--repo", repo,
                    "--body-file", "-"], input=body, text=True, check=True)
    print(f"{action}: done")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    ctx = sub.add_parser("context")
    ctx.add_argument("--repo", required=True)
    ctx.add_argument("--issue", type=int, required=True)
    ctx.add_argument("--out", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--repo", required=True)
    plan.add_argument("--issue", type=int, required=True)
    plan.add_argument("--proposal-env", default="PROPOSAL",
                      help="environment variable holding the proposal JSON")
    plan.add_argument("--run-url", required=True)
    plan.add_argument("--think-result", default="success",
                      help="result of the think job (success, failure, ...)")
    plan.add_argument("--hold-env", default="HOLD",
                      help="environment variable holding the pre-screen's "
                           "hold reason, if any")
    plan.add_argument("--usage-env", default="THINK_USAGE",
                      help="environment variable holding the think job's "
                           "usage, which may name a session error")
    plan.add_argument("--out", required=True)
    for p in (ctx, plan):
        p.add_argument("--standing-issue", type=int, default=0,
                       help="the Product owner's standing issue, never "
                            "triaged; 0 is none")
    act = sub.add_parser("apply")
    act.add_argument("--repo", required=True)
    act.add_argument("--issue", type=int, required=True)
    act.add_argument("--run-url", required=True)
    act.add_argument("--plan", required=True)
    act.add_argument("--think-result", default=None,
                     help="result of the think job, for the record")
    act.add_argument("--usage-env", default="THINK_USAGE",
                     help="environment variable holding the think job's usage")
    args = parser.parse_args(argv)

    if args.command == "apply":
        with open(args.plan) as f:
            plan = json.load(f)
        apply_plan(plan, args.repo, args.issue, args.run_url)
        emit_record("run", args.repo, plan_record(
            plan, args.issue, "act", args.think_result,
            parse_usage(os.environ.get(args.usage_env))))
        return 0

    # The stop switch first, in the gate and again before the act job writes.
    halt = fetch_halt(args.repo, "planner")
    if halt:
        print(f"skip: {halt}")
        if args.command == "context":
            emit_record("run", args.repo, plan_record(
                {"action": "skip", "reason": halt}, args.issue, "gate"))
            return 3
        with open(args.out, "w") as f:
            json.dump({"action": "skip", "reason": halt}, f, indent=2)
        return 0

    issue = fetch_issue(args.repo, args.issue)
    labels = fetch_labels(args.repo)
    open_issues = fetch_open_issues(args.repo)

    if args.command == "context":
        why = gate(issue, args.standing_issue)
        if why:
            print(f"skip: {why}")
            emit_record("run", args.repo, plan_record(
                {"action": "skip", "reason": why}, args.issue, "gate"))
            return 3
        with open(args.out, "w") as f:
            # Imported here: hive_shown imports this module.
            import hive_shown
            json.dump(hive_shown.show_context(
                build_context(issue, labels, open_issues)), f, indent=2)
        return 0

    raw = os.environ.get(args.proposal_env, "")
    try:
        proposal = json.loads(raw)
    except json.JSONDecodeError:
        proposal = None
    result = make_plan(proposal, issue, labels, open_issues, args.run_url,
                       args.think_result, os.environ.get(args.hold_env),
                       session_error(os.environ.get(args.usage_env)),
                       args.standing_issue)
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2)
    print(f"{result['action']}: {result.get('reason', 'ok')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
