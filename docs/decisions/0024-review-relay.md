# 0024: A maintainer's "Request changes" review starts a rework

Status: accepted, 2026-12-15. Answers cacack/hive#76. Adds a way into the
`rework` state of [0012](0012-rework-is-an-issue-state.md); the state
machine and the round cap are unchanged.

## Context

A maintainer who wanted changes on a Builder pull request did two things:
reviewed it, then added `rework` to the issue (0012). The review already
says what the maintainer wants, from a verified identity.

Three constraints shape any relay:

- **State stays on issues** ([0005](0005-level-triggered.md), 0012). The
  pull request gets no state labels.
- **The federation rule grants tokens only for `issues` and
  `workflow_dispatch`** ([0007](0007-shared-federation-rule.md)). A
  `pull_request_review` event must not need it widened.
- **A label `GITHUB_TOKEN` sets starts no workflow, and the Builder's gate
  ignores `rework` from accounts it doesn't trust.** So a relay must start
  the Builder itself, and the gate needs a reason to trust that start.

## Decision

- **A review relay**, a reusable workflow (`review-relay.yml`) the caller
  runs on `pull_request_review: submitted`. One job, no AI,
  `GITHUB_TOKEN` with `issues: write` and `actions: write`, no
  `id-token`. Its script reads the review, the pull request, the
  reviewer's permission and the issue back from GitHub; the event's
  payload only says where to look.
- **What counts:** a review in state "changes requested", on an open pull
  request whose branch is `hive/issue-N` in the same repository, from a
  `User` account with write access. Anything else changes nothing.
- **When it counts:** the issue is open, has neither `agent-stop` nor
  `needs-human`, and is in `in-review` or `inspected`. A review while the
  issue is in `rework` or `in-progress` is ignored, because that round is
  already open; a review after the Builder pushes and the issue is back in
  review counts again. The stop switch ([0023](0023-repository-stop-switch.md))
  stops the relay as part of the Builder.
- **What it does:** swaps `in-review` or `inspected` for `rework` on the
  issue, then dispatches the caller's Builder workflow with the issue and
  the review's URL. If the dispatch fails, it puts the issue back in the
  state it found and fails the run, so no `rework` waits on a Builder run
  that never started.
- **How the gate trusts it: by re-checking the evidence, not the
  dispatcher** ([0001](0001-zero-trust.md)). The Builder's `review-url`
  input names the review. The gate fetches that review itself and applies
  the same checks, plus that its branch is this issue's. If they pass,
  the `rework` the relay set counts; if not, the gate treats that `rework`
  as before and an untrusted bot's `rework` is still ignored.
- **Rounds count the same.** The relay's `rework` is an entry in the
  issue's timeline like any other, so the third request gets
  `needs-human`.

## Consequences

- One step for a maintainer instead of two. Adding `rework` by hand still
  works.
- The federation rule is unchanged. The relay holds no Claude token, and
  the Builder's think job still runs on `workflow_dispatch`.
- `github-actions[bot]` sets the relay's `rework`; the reconciler already
  trusts it.
- A `pull_request_review` run uses the caller workflow from the pull
  request's merge commit. A Builder branch can't change anything under
  `.github/` ([0011](0011-builder-container-and-handoff.md)), and a fork's
  review gets a read-only token and fails the branch check.
- A review from the Inspector or Judge App doesn't count here: those Apps
  set `rework` themselves.
- Anyone who can dispatch the Builder can name a review, but only one
  that passes the checks above counts, and dispatching already needs
  write access.
