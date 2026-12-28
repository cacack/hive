#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Mechanical steps for the Product owner role (0030). No AI here.

  gate     Exit 3 when the role shouldn't run: the stop switch, no standing
           issue named, or a standing issue that is closed or has agent-stop.
  context  Fetch the triaged backlog, filtered, into the JSON file the
           Product owner reads. Exit 3 when there is nothing to rank.
  plan     Validate the ranking against freshly fetched state, render the
           comment, and compare it with the App's latest one on the standing
           issue. Writes a plan: skip, post, or reject.
  apply    Carry out a plan. Its one write is the comment on the standing
           issue; a skip or a rejection writes nothing.

The role never sets `ready`, and writes nothing but that comment. Everything
the ranking and the issues contain is untrusted. Stdlib only.
"""

import argparse
import json
import os
import re
import subprocess
import sys

import hive_builder as hb
import hive_planner as hp
import hive_shown

ROLE = "product-owner"
MARKER = f"<!-- hive:{ROLE} v{hp.VERSION} -->"
MARKER_PREFIX = f"<!-- hive:{ROLE} "
FOOTER = hp.FOOTER
PLANNER_MARKER = "<!-- hive:planner"
QUESTIONS_HEADING = "**Questions for the author**"
# The issue standard's way to state a dependency in words; GitHub's own
# "blocked by" links are read too.
BLOCKED_BY = re.compile(r"\bblocked by #(\d+)", re.IGNORECASE)
# Value, then effort, unsized last: the beekeeper's and the board's order.
VALUE_RANK = {"high": 0, "medium": 1, "low": 2}
EFFORT_RANK = {"low": 0, "medium": 1, "high": 2}
# The model sees at most this many issues, the top ones by labels.
MAX_ISSUES = 30
MAX_LEN = {"summary": 400, "reason": 200, "blocker": 200}
# The frame's reason for an issue the model left out of its ranking.
UNRANKED = "Not ranked by the Product owner."
# A ranked line, written only by the frame: "1. #12: ...". Model text never
# starts a line, so only the frame can write one.
RANKED_LINE = re.compile(r"^\d+\. #(\d+):", re.M)

QUERY = """query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    issues(states: OPEN, first: 100) {
      nodes {
        number title body labels(first: 30) { nodes { name } }
        comments(first: 100) { nodes { author { __typename } body } }
        blockedBy(first: 20) {
          nodes { number state repository { nameWithOwner } }
        }
      }
    }
    pullRequests(states: OPEN, first: 50) {
      nodes {
        number title
        files(first: 100) { nodes { path } }
        closingIssuesReferences(first: 5) { nodes { number } }
      }
    }
    nameWithOwner
  }
}"""


def size_of(labels, kind):
    return next((n.split(":", 1)[1] for n in sorted(labels)
                 if n.startswith(kind + ":")), None)


def rank(labels):
    """Where an issue sorts by its labels: value, then effort, unsized last."""
    value, effort = size_of(labels, "value"), size_of(labels, "effort")
    return (value is None and effort is None,
            VALUE_RANK.get(value, 3), EFFORT_RANK.get(effort, 3))


def names(labels):
    return {n["name"] for n in labels["nodes"]}


def eligible(issue, standing):
    """Whether the Product owner may rank this issue: `triaged` and no other
    state, not the standing issue, not stopped or held for a person."""
    labels = names(issue["labels"])
    return (issue["number"] != standing
            and labels & hp.STATE_LABELS == {hp.DONE_LABEL})


def unanswered_questions(comments):
    """How many questions the Planner's latest comment asked that no person
    has replied to yet. 0 when a person commented after it."""
    for at in range(len(comments) - 1, -1, -1):
        body = comments[at].get("body") or ""
        if body.startswith(PLANNER_MARKER):
            if any((c.get("author") or {}).get("__typename") == "User"
                   for c in comments[at + 1:]):
                return 0
            asked = body.partition(QUESTIONS_HEADING)[2]
            return sum(line.startswith("- ") for line in
                       asked.strip().split("\n\n")[0].splitlines())
    return 0


def blocked_by(issue, repo, still_open):
    """Open issues in this repository that block `issue`: GitHub's links,
    and the body's "Blocked by #N"."""
    linked = {n["number"] for n in issue["blockedBy"]["nodes"]
              if n["state"] == "OPEN"
              and n["repository"]["nameWithOwner"] == repo}
    named = {int(n) for n in BLOCKED_BY.findall(issue.get("body") or "")}
    return sorted(linked | (named & still_open))


def facts(issue, repo, still_open):
    """What the script knows blocks an issue, as frame text, or ""."""
    known = []
    asked = unanswered_questions(issue["comments"]["nodes"])
    if asked:
        known.append(f"{asked} Planner question{'' if asked == 1 else 's'} "
                     "unanswered")
    blockers = blocked_by(issue, repo, still_open)
    if blockers:
        known.append("blocked by " + ", ".join(f"#{n}" for n in blockers))
    return "; ".join(known)


def backlog(reply, standing):
    """The issues to rank from one QUERY reply, top ones by labels first,
    each with the script's own blocker facts."""
    repo = reply["data"]["repository"]
    here = repo["nameWithOwner"]
    issues = repo["issues"]["nodes"]
    still_open = {i["number"] for i in issues}
    picked = sorted((i for i in issues if eligible(i, standing)),
                    key=lambda i: (rank(names(i["labels"])), i["number"]))
    return [{"issue": i, "facts": facts(i, here, still_open)}
            for i in picked[:MAX_ISSUES]]


def in_flight(reply):
    return sorted(i["number"] for i in reply["data"]["repository"]["issues"]["nodes"]
                  if names(i["labels"]) & hb.IN_FLIGHT_LABELS)


def build_context(reply, standing, max_in_flight, protected):
    """What the Product owner reads. No author identity: under zero trust
    every issue is treated the same."""
    repo = reply["data"]["repository"]
    return {
        "issues": [{
            "number": b["issue"]["number"],
            "title": b["issue"]["title"],
            "body": b["issue"].get("body") or "",
            "labels": sorted(names(b["issue"]["labels"]) - hp.STATE_LABELS),
            "comments": [c.get("body") or ""
                         for c in b["issue"]["comments"]["nodes"]],
            "known_blockers": b["facts"],
        } for b in backlog(reply, standing)],
        "pull_requests": [{
            "number": p["number"], "title": p["title"],
            "files": [f["path"] for f in p["files"]["nodes"]],
            "closes": [i["number"] for i in p["closingIssuesReferences"]["nodes"]],
        } for p in repo["pullRequests"]["nodes"]],
        "in_flight": in_flight(reply),
        "max_in_flight": max_in_flight,
        "protected_paths": list(protected),
    }


def gate(standing_issue):
    """Return why the Product owner should not run, or None. `standing_issue`
    is the issue fetched from the number the policy names, or None."""
    if standing_issue is None:
        return ("no standing issue is named in .github/hive/hive.toml, so "
                "there is nowhere to post")
    if standing_issue.get("state") != "OPEN":
        return f"standing issue #{standing_issue['number']} is not open"
    if hp.STOP_LABEL in hp.label_names(standing_issue):
        return f"standing issue #{standing_issue['number']} has {hp.STOP_LABEL}"
    return None


def validate(ranking, rankable):
    """Return the clean entries in the model's order, or raise hp.Rejected.
    `rankable` maps each issue number the Product owner may rank to its
    labels. Re-checks everything the JSON schema promised."""
    if not isinstance(ranking, dict):
        raise hp.Rejected("ranking is not an object")
    if set(ranking) != {"summary", "ranking"}:
        raise hp.Rejected("ranking has missing or unexpected fields")
    entries = ranking["ranking"]
    if not isinstance(entries, list):
        raise hp.Rejected("ranking is not a list")
    if not entries:
        raise hp.Rejected("ranking is empty")
    if len(entries) > MAX_ISSUES:
        raise hp.Rejected("ranking has too many items")
    clean, seen = [], set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"number", "reason",
                                                         "blocker"}:
            raise hp.Rejected("a ranking entry is malformed")
        number = entry["number"]
        if not isinstance(number, int) or isinstance(number, bool):
            raise hp.Rejected("a ranked number is not an integer")
        if number not in rankable:
            raise hp.Rejected(f"#{number} is not an issue the Product owner "
                              "may rank")
        if number in seen:
            raise hp.Rejected(f"#{number} is ranked twice")
        seen.add(number)
        # Reason and blocker share a line, so no code-span exemption.
        clean.append({
            "number": number,
            "reason": hp.check_text("reason", entry["reason"],
                                    MAX_LEN["reason"]),
            "blocker": hp.check_text("blocker", entry["blocker"],
                                     MAX_LEN["blocker"]),
        })
    return {"summary": hp.check_text("summary", ranking["summary"],
                                     MAX_LEN["summary"], code_spans=True),
            "ranking": clean}


def order(entries, rankable, known):
    """The final order. Labels set it; the model's order breaks ties; a
    blocked issue (the model's blocker or the script's own facts) goes below
    every unblocked one. Python's sort is stable, so ties keep the model's
    order."""
    return sorted(entries, key=lambda e: (bool(e["blocker"] or known.get(e["number"])),
                                          rank(rankable[e["number"]])))


def blocker_text(script_facts, model_text):
    """The script's blocker facts, then the model's text without the
    ";"-separated clauses that only repeat a fact, ignoring case and a final
    period. A clause that says more than a fact stays whole."""
    def key(clause):
        return clause.strip().removesuffix(".").casefold()

    # No facts means nothing to repeat, not an empty one.
    fact_keys = {key(fact) for fact in script_facts.split("; ") if fact}
    said = ";".join(c for c in model_text.split(";") if key(c) not in fact_keys)
    return "; ".join(x for x in (script_facts, said.strip()) if x)


def limit_note(count, limit):
    why = hb.limit_reason(count, limit)
    return f" {why[0].upper()}{why[1:]}, so a new `ready` waits for a slot." if why else ""


def render(clean, known, run_url, in_flight_count=0, max_in_flight=0):
    """The ranked comment. Each entry is one numbered line the frame starts,
    so a later run can read the order back (ranked_numbers)."""
    count = len(clean["ranking"])
    lines = [MARKER,
             f"**Product owner: {count} triaged issue{'' if count == 1 else 's'}, "
             "ranked.**", "",
             "**Action needed (maintainer).** Add `ready` to the issues you "
             "want built, from the top. The Product owner never adds it."
             + limit_note(in_flight_count, max_in_flight), "",
             f"**Summary.** {clean['summary']}", ""]
    for at, e in enumerate(clean["ranking"], 1):
        # The script's verified facts first; the model's text cannot hide them.
        blocker = blocker_text(known.get(e["number"], ""), e["blocker"])
        tail = f" **Blocked:** {blocker}" if blocker else ""
        lines.append(f"{at}. #{e['number']}: {e['reason']}{tail}")
    lines += ["", FOOTER.format(run_url=run_url)]
    return "\n".join(lines) + "\n"


def ranked_numbers(body):
    return [int(n) for n in RANKED_LINE.findall(body or "")]


def latest_own(comments, app_login):
    """The body of the App's latest ranking comment, or None. Only the App's
    own comments count; edits by others are ignored, and a deleted comment
    is simply gone."""
    for c in reversed(comments):
        if ((c.get("user") or {}).get("login") == app_login
                and (c.get("body") or "").startswith(MARKER_PREFIX)):
            return c["body"]
    return None


def make_plan(ranking, reply, standing_issue, comments, app_login, run_url,
              think_result="success", max_in_flight=0):
    """The act job's decision: skip, post, or reject. Pure; no I/O."""
    why = gate(standing_issue)
    if why:
        return {"action": "skip", "reason": why}
    if think_result != "success":
        return {"action": "reject",
                "reason": f"the think job did not succeed ({think_result})"}
    picked = backlog(reply, standing_issue["number"])
    rankable = {b["issue"]["number"]: names(b["issue"]["labels"]) for b in picked}
    known = {b["issue"]["number"]: b["facts"] for b in picked if b["facts"]}
    try:
        clean = validate(ranking, rankable)
    except hp.Rejected as err:
        return {"action": "reject", "reason": str(err)}
    # An issue the model left out is still listed, so none silently drops.
    kept = {e["number"] for e in clean["ranking"]}
    clean["ranking"] += [{"number": n, "reason": UNRANKED, "blocker": ""}
                         for n in rankable if n not in kept]
    clean["ranking"] = order(clean["ranking"], rankable, known)
    numbers = [e["number"] for e in clean["ranking"]]
    if numbers == ranked_numbers(latest_own(comments, app_login)):
        return {"action": "skip",
                "reason": "the ranking lists the same issues in the same "
                          "order as the last comment"}
    return {"action": "post", "issue": standing_issue["number"],
            "ranking": numbers,
            "comment": render(clean, known, run_url, len(in_flight(reply)),
                              max_in_flight)}


def plan_record(plan, stage, standing, think_result=None, usage=None):
    fields = {"role": ROLE, "stage": stage, "issue": standing,
              "action": plan["action"]}
    if plan["action"] == "post":
        fields["ranking"] = plan["ranking"]
    else:
        fields["reason"] = plan["reason"]
    if think_result is not None:
        fields["think_result"] = think_result
    if usage is not None:
        fields["usage"] = usage
    return fields


def apply_plan(plan, repo):
    """Carry out a plan. A post is the one write; a rejection returns 1 so
    the run fails where the maintainer sees it, and writes nothing."""
    action = plan["action"]
    if action == "skip":
        print(f"skip: {plan['reason']}")
        return 0
    if action == "reject":
        print(f"reject: {plan['reason']}")
        return 1
    if action != "post":
        raise SystemExit(f"unknown plan action {action!r}")
    subprocess.run(["gh", "issue", "comment", str(plan["issue"]), "--repo",
                    repo, "--body-file", "-"], input=plan["comment"],
                   text=True, check=True)
    print("post: done")
    return 0


# Everything below talks to GitHub through gh.

def fetch_standing(repo, number):
    if not number:
        return None
    return hp.gh_json("issue", "view", str(number), "--repo", repo, "--json",
                      "number,state,labels")


def fetch_backlog(repo):
    owner, name = repo.split("/", 1)
    return hp.gh_json("api", "graphql", "-f", f"query={QUERY}",
                      "-f", f"owner={owner}", "-f", f"name={name}")


def fetch_comments(repo, number):
    """REST comments, so the author is the exact login (`name[bot]`)."""
    out = subprocess.run(["gh", "api", "--paginate",
                          f"repos/{repo}/issues/{number}/comments",
                          "--jq", ".[]"], check=True, capture_output=True,
                         text=True).stdout
    return [json.loads(line) for line in out.splitlines() if line]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    commands = {name: sub.add_parser(name)
                for name in ("gate", "context", "plan", "apply")}
    for name, p in commands.items():
        p.add_argument("--repo", required=True)
        if name != "apply":
            p.add_argument("--standing-issue", type=int, default=0,
                           help="the standing issue the policy names; 0 is none")
    commands["context"].add_argument("--out", required=True)
    for name in ("context", "plan"):
        commands[name].add_argument("--max-in-flight", type=int, default=0,
                                    help="builder.max_in_flight; 0 is no limit")
    commands["context"].add_argument("--protected-paths", default="",
                                     help="builder.protected_paths, beyond "
                                          "the Builder's floor")
    plan = commands["plan"]
    plan.add_argument("--app-login", required=True,
                      help="the login that posts the ranking, e.g. NAME[bot]")
    plan.add_argument("--ranking-env", default="RANKING",
                      help="environment variable holding the ranking JSON")
    plan.add_argument("--run-url", required=True)
    plan.add_argument("--think-result", default="success")
    plan.add_argument("--out", required=True)
    act = commands["apply"]
    act.add_argument("--plan", required=True)
    act.add_argument("--think-result", default=None)
    act.add_argument("--usage-env", default="THINK_USAGE")
    args = parser.parse_args(argv)

    if args.command == "apply":
        with open(args.plan) as f:
            plan = json.load(f)
        code = apply_plan(plan, args.repo)
        hp.emit_record("run", args.repo, plan_record(
            plan, "act", plan.get("issue"), args.think_result,
            hp.parse_usage(os.environ.get(args.usage_env))))
        return code

    # The stop switch first, in the gate and again before the act job writes.
    halt = hp.fetch_halt(args.repo, ROLE)
    standing = None if halt else fetch_standing(args.repo, args.standing_issue)
    why = halt or gate(standing)
    if args.command == "plan":
        if why:
            result = {"action": "skip", "reason": why}
        else:
            try:
                ranking = json.loads(os.environ.get(args.ranking_env, ""))
            except json.JSONDecodeError:
                ranking = None
            result = make_plan(
                ranking, fetch_backlog(args.repo), standing,
                fetch_comments(args.repo, args.standing_issue), args.app_login,
                args.run_url, args.think_result, args.max_in_flight)
        with open(args.out, "w") as f:
            json.dump(result, f, indent=2)
        print(f"{result['action']}: {result.get('reason', 'ok')}")
        return 0

    if not why and args.command == "context":
        context = build_context(fetch_backlog(args.repo), args.standing_issue,
                                args.max_in_flight,
                                hb.read_protected(args.protected_paths))
        if not context["issues"]:
            why = "no triaged issues to rank"
        else:
            hive_shown.show_context(context)
    if why:
        print(f"skip: {why}")
        hp.emit_record("run", args.repo, plan_record(
            {"action": "skip", "reason": why}, args.command,
            args.standing_issue or None))
        return 3
    if args.command == "context":
        with open(args.out, "w") as f:
            json.dump(context, f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
