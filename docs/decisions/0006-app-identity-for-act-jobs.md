# 0006: A GitHub App token for act jobs from the Builder onward

Status: accepted, 2026-12-07. Refines the deferral in
[0003](0003-workload-identity-federation.md).

## Context

GitHub doesn't start new workflow runs for events caused by
`GITHUB_TOKEN`, except `workflow_dispatch` and `repository_dispatch`. For
the Planner that's useful: its own labels can't re-trigger it. Past the
Planner it breaks the chain:

- A pull request opened with `GITHUB_TOKEN` doesn't run CI, so required
  checks never report and it can never merge.
- A label set with `GITHUB_TOKEN` doesn't wake the next role.

Cross-repository work and GitHub Projects fields also need more than one
repository's `GITHUB_TOKEN` can do.

## Decision

- **Think jobs keep `GITHUB_TOKEN`, read-only.** `claude-code-action`
  requires it for issues from users without write access.
- **Act jobs from the Builder onward use a GitHub App installation
  token**, minted inside the act job and scoped to the permissions that
  role needs. No AI runs in an act job, so the AI never holds it.
- **Where a handoff must happen,** the act job also dispatches the next
  role explicitly instead of relying on the label event.
- **The Planner stays on `GITHUB_TOKEN`.** Its next step is a person.

## Consequences

- The App's private key is the one stored secret. It lives only in act
  jobs, which run hive's own scripts at the pinned commit.
- Events the App causes do trigger workflows, so roles must not loop on
  their own output. Idempotent gates ([0005](0005-level-triggered.md))
  prevent this.
- One App for all roles, or one per role, is still open. Separate Apps let
  branch protection tell the Builder from the Inspector; decide when the
  Inspector is built.
- The same App opens the way to cross-repository roles and Projects fields
  if labels get too cramped.
