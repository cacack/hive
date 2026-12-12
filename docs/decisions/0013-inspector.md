# 0013: The Inspector reviews independently, read-only

Status: accepted, 2026-12-12.

## Context

The Builder reviews its own change once, but that review is a claim: the
same session is grading its own work
([0011](0011-builder-container-and-handoff.md)). Before any change can
merge without a maintainer, an independent review has to stand between the
Builder and the default branch. An outside reviewer (a port of an existing
review bot) was considered. It would add independence, but it needs its own
contract work first, and it can be added later as a second reviewer.

## Decision

The Inspector is a hive role, built like the Planner.

- **It wakes when an issue gets `in-review`.** The Builder App adds that
  label, and App-caused events start workflows
  ([0006](0006-app-identity-for-act-jobs.md)). It runs again after each
  rework, since the issue returns to `in-review`.
- **gate** (no AI): goes on only for an open issue in `in-review`, with no
  `agent-stop` or `needs-human`, an open Builder pull request, and no
  Inspector review yet of that pull request's head commit.
- **think** (AI, read-only token, Read, Glob and Grep only, like the
  Planner): it checks out the pull request's head and gets as context the
  issue, the acceptance criteria, the Builder's claims and the diff. It
  never runs code. It uses a different model from the Builder, so the
  review doesn't share the Builder's blind spots. It returns a verdict
  (`approve` or `request_changes`), a summary, a judgment per acceptance
  criterion, and findings with a severity (`blocking`, `major`, `minor`)
  and a location.
- **act** (no AI, its own App, `cacack-hive-inspector`):
  - validates the output with the same plain-text rules, and checks each
    finding's path is in the diff;
  - runs the path rule ([0014](0014-human-merge-paths.md));
  - posts a pull request review (approve or request changes), rendered
    from the fields;
  - on `request_changes` with a blocking or major finding, adds `rework`
    to the issue if the round cap allows ([0012](0012-rework-is-an-issue-state.md)),
    or `needs-human` if not.

## Consequences

- The Builder and the Inspector are different Apps, so a required review
  from the Inspector can never be satisfied by the Builder.
- A prompt injection in the diff can steer the Inspector's verdict. That's
  why the PR preflight and the path rule are scripts, and why an approval
  alone doesn't merge anything: the merge step adds its own conditions.
- The Inspector's key lives in a main-only `hive-inspector` environment,
  passed by name like the Builder's.
- An outside reviewer can join later as a second, independent review that
  follows the same contract.
