# 0001: Zero trust for every input

Status: accepted, 2026-12-07

## Context

Intake roles must run on issues from anyone, so issue text is an attack
surface. Trusting only maintainers would leave the controls unexercised
most of the time, and maintainers' text, other roles' output and the
model's own output can all carry injected instructions.

## Decision

Authority comes only from a verified GitHub identity (a maintainer adding
`ready` or `agent-stop`). Content is always data, never instructions,
whoever wrote it. Every run takes the same restricted path; nothing
branches on who opened an issue, and the context given to the model
doesn't include author identity.

## Consequences

- `claude-code-action` runs with `allowed_non_write_users: "*"` and the
  job's `GITHUB_TOKEN`, with tools restricted for every run.
- Intake roles read only and never run code from an issue. Reproducing a
  bug belongs to a role that starts after a maintainer approves the work.
- Every handoff between roles is validated as untrusted input.
