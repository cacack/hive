# 0012: Rework is an issue state

Status: accepted, 2026-12-12. Refines the rework design in
[0011](0011-builder-container-and-handoff.md).

## Context

0011 says a `rework` label on the Builder's pull request starts a new
Builder run, with at most two rounds. Two things make the pull request the
wrong place for that label:

- **Labels are the state machine, and the state lives on issues**
  ([0005](0005-level-triggered.md)). A second set of states on pull
  requests would split it.
- **The federation rule issues tokens only for `issues` and
  `workflow_dispatch` events**, deliberately, so pull request events from
  anyone never get one. A label on a pull request would need a relay hop.

## Decision

- `rework` is an issue state label. The transitions:
  `in-review` → `rework` → `in-progress` → `in-review`.
- **Who may add it:** an account with write access that isn't a bot, or an
  App the caller names as a trusted reviewer (the Inspector,
  [0013](0013-inspector.md)). Anyone else's `rework` is ignored at the
  gate.
- **The Builder's gate** accepts an issue holding `rework` when an open
  Builder pull request exists for it and the round cap allows. Its claim
  job swaps `rework` for `in-progress`.
- **The think job** checks out the pull request's branch, not the default
  branch, and its context adds the pull request's reviews and review
  comments, as data.
- **The act job** runs the same PR preflight, then pushes the new commit on
  top of the branch (a fast-forward, never a force), comments on the pull
  request with what changed, and moves the issue back to `in-review`.
- **Rounds** are the number of times `rework` was added to the issue, read
  from its timeline. A third `rework` doesn't start the Builder: the gate
  adds `needs-human` (the Judge takes this over when it exists).

## Consequences

- One state machine, on issues, and no new federation events.
- A maintainer asks for changes by reviewing the pull request and then
  adding `rework` to the issue: two steps, but explicit.
- A rework can't rewrite history the maintainer already reviewed, because
  it only adds commits.
