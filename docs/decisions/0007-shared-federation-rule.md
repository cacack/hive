# 0007: One federation rule for every hive repository, listed explicitly

Status: accepted, 2026-12-07. Replaces "one rule per repository" in
[0003](0003-workload-identity-federation.md).

## Context

0003 planned one federation rule per repository. hive will run in several
repositories, and the rules would be copies of the same condition. Copies
drift, and a slightly looser one would be easy to miss. Matching every
repository the owner has would avoid the copies, but would hand tokens to
any repository that ever gains a hive caller, including ones where others
can merge.

## Decision

One rule covers every hive repository. Its condition lists the
repositories explicitly and matches the default branch, the issue and
`workflow_dispatch` events, and any workflow under
`cacack/hive/.github/workflows/`.

## Consequences

- Adding a repository is one edit to the list; removing it cuts that
  repository off alone.
- New roles need no new rule. Their think jobs get the same workspace-scoped
  token; what differs between roles is GitHub write access in act jobs,
  which never goes through this rule.
- All repositories share one workspace and spend limit. A repository that
  needs its own budget or usage view gets its own rule and workspace.
- Adding an event to the rule is a decision, made when a role that needs it
  ships.
