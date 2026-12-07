# 0004: Ship charters, schemas and scripts with the workflow at one pinned commit

Status: accepted, 2026-12-07

## Context

A role's workflow, charter, output schema and validator must match. A
reusable workflow doesn't bring its own repository's files to the runner,
and installing the charter from a plugin marketplace would let it float
separately from the pinned workflow.

## Decision

Each job checks out hive at `job.workflow_sha`, the commit of the workflow
the caller pinned. The think job loads charters from that checkout with
`claude --plugin-dir .hive/plugin --agent hive:<role>`.

## Consequences

- One SHA in the caller pins everything.
- `job.workflow_sha` and `job.workflow_repository` are github.com-only, so
  GitHub Enterprise Server isn't supported.
- actionlint 1.7.12 doesn't know those properties yet;
  `.github/actionlint.yaml` ignores exactly that message.
- A role's charter must list `StructuredOutput` in its `tools:`, or the
  agent can't return structured output.
