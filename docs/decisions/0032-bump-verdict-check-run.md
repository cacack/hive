# 0032: A dependency bump review posts its verdict as a check run

Status: accepted, 2026-12-16. Answers cacack/hive#192. Supersedes the
section "The post, and the token that writes it" of
[0029](0029-dependency-bump-review.md); the rest of 0029 stands.

## Context

0029 had the bump review post a plain comment through the issues API,
with an Inspector App token that has `pull-requests: read`, so the token
could not approve or merge. The first live run, on PR #177 with
v0.5.14, reached its verdict and then failed to post it: `Resource not
accessible by integration (HTTP 403)`. GitHub needs pull requests write
to comment on a pull request, even through the issues endpoint. Every
other hive role that writes to a pull request has that permission; the
bump review was the only one without it.

Giving the token `pull-requests: write` would let it post, but also let
it approve. "Can't approve or merge" would then rest on the script, not
on the token, which is weaker than 0029 asked for.

## Decision

- **The verdict is a check run on the pull request's head commit,**
  named `Hive Inspector: dependency bump`, written by the Inspector App.
  `safe` concludes `success`; "needs a person", a rejected review and a
  failed run conclude `action_required`, with the workflow run as the
  details link. The check's output holds the same post as before: the
  headline, the upstream changes, hive's holds and the evidence.
- **The token, in bump mode:** `checks: write`, `pull-requests: read`
  and `issues: write`. With no pull request or contents write, it can't
  comment, approve, request changes or merge. The `human-merge` label
  still goes through the issues API. Other modes ask for no checks
  permission, so an Inspector App without it keeps working for them.
- **A reviewed commit is reviewed again on request.** The gate no longer
  looks for an earlier review of the head commit: finding a check run
  would need `checks: read` on the caller's token, which every
  repository running the Inspector would have to add. The lens runs only
  when a maintainer asks, so a second request is deliberate, and the
  latest check run is the verdict.
- **A repository that opts in grants its Inspector App the Checks
  (write) permission.**

## Consequences

- The verdict shows in the pull request's checks, where "needs a person"
  stands out as a check asking for action. A branch protection rule can
  require it, though hive doesn't ask for that.
- The posts' hidden head-commit line is gone; nothing reads it.
- Whether the issues API lets this token add the `human-merge` label to a
  pull request is not yet shown live. The label is added after the check
  run, and a failure there only warns in the run's log: failing the job
  would post a later "failed" check run over the verdict, which already
  names the paths only a person merges.
