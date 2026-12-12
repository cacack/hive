# 0017: The Inspector reviews a human pull request on request, as a comment

Status: accepted, 2026-12-12. Answers cacack/hive#40. Adds a second mode
to the Inspector ([0013](0013-inspector.md)); the review of a Builder pull
request is unchanged.

## Context

The Inspector reviewed only the Builder's pull requests. A pull request a
person opens, or one a person's local AI session opens under that person's
login, got no independent review, though the same reviewer was already
installed.

Everything the Inspector did was hung on an issue. The issue's label woke
it, the issue's acceptance criteria were what it checked, the issue's
labels carried the result to the Builder and the Judge. A human pull
request has none of that. It also has an author the hive doesn't control:
the Builder can't push anything under `.github/`
([0011](0011-builder-container-and-handoff.md)), but a person can, and
`.github/hive/` holds the reviewer's own overlay.

## Decision

A repository opts in with `review.human_prs = true` in its policy file
([0016](0016-policy-file.md)). The default is `false`, and without it the
gate refuses. How to opt in and ask for a review is in
[USAGE](../../USAGE.md#review-a-pull-request-on-request).

- **Trigger: a maintainer dispatches the Inspector's caller workflow with
  a pull request number.** Dispatching needs write access, so the request
  comes from a verified identity ([0001](0001-zero-trust.md)), and
  `workflow_dispatch` is already in the federation rule
  ([0007](0007-shared-federation-rule.md)), so no event is added. Nothing
  reviews a pull request automatically.
- **State: none on issues.** The Inspector's review of a head commit is
  the only state: the gate doesn't review the same commit twice. A new
  commit is reviewed when someone dispatches again. The pull request still
  gets `human-merge` when it touches human-merge paths
  ([0014](0014-human-merge-paths.md)). The run sets no `rework`,
  `inspected` or `needs-human`, because no role waits on this pull
  request.
- **Context: the pull request's title and body are the claim.** With no
  issue and no acceptance criteria, the Inspector lists what the pull
  request says it does and checks the diff against each claim. The claim
  is the author's, so it is data to check, not to trust.
- **Judge: it does not run.** A person opened the pull request and a
  person merges it. Nothing waits for a ruling, and nothing merges
  automatically.
- **The review is always a comment,** never an approval or a change
  request. Its first line says what the Inspector would have concluded
  (would approve, would request changes, comments). An approval from the Inspector
  App could satisfy a required review, and the model that writes it reads
  text the pull request's author shapes; a change request would block a
  person's pull request on a model's word. A comment can do neither. The
  act job posts a comment whatever the plan says.
- **Guards.** The gate, a script, refuses:
  - a pull request from a fork. Its author needs no access to the
    repository, which is a different threat model;
  - a Builder pull request. It goes through the issue path, with its
    labels and round cap;
  - a pull request that is closed, or that has `agent-stop`.

  The think job is the one the Inspector already had: a read-only token,
  Read, Glob and Grep only, the pull request's head checked out and never
  run, `.mcp.json` and `.claude` removed before the model starts. In this
  mode every `CLAUDE.md` and `CLAUDE.local.md` in the checkout is removed
  too, and the job fails if the head moved after the gate fixed it.
- **The overlay comes from the default branch.** In this mode
  `.github/hive/` is removed from the checkout and the Inspector's
  overlay is restored from the default branch's copy. Otherwise a pull
  request could rewrite the guidance of the reviewer that reviews it. The
  diff still shows any change the pull request makes there.

Later options, not built: a `review-me` label relayed to a dispatch;
automatic review of pull requests that touch human-merge paths; an
advisory ruling from the Judge.

## Consequences

- The Inspector App needs no new permission, and the caller needs no new
  event.
- The review is advice. It can't satisfy a required review and can't
  block a merge, so a repository's branch rules mean what they meant
  before.
- Nothing follows a human pull request. A push after the review gets no
  new review until a maintainer asks, and a missed request is not
  recovered by the reconciler.
- Each request costs one Inspector session. Only people with write access
  can spend it.
- Fork pull requests get no review from hive. Reviewing them needs its
  own decision.
- hive can't tell a person from a local AI session using that person's
  login. Both are "a human pull request" here; who opened it changes
  nothing, because the review is a comment either way.
