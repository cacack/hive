# 0002: Separate thinking from acting

Status: accepted, 2026-12-07

## Context

Under 0001, the model's own output is untrusted. If the model held a write
token, a successful prompt injection could act directly.

## Decision

Each role runs as separate jobs. The think job runs the model with a
read-only token and read-only tools, and returns JSON matching a schema.
The act job is a deterministic script with the write token: it re-fetches
current state, re-checks everything the schema promised, applies the
result or rejects it, and flags a human on rejection. GitHub token
permissions are per job, so the boundary is enforced by GitHub, not by
the prompt.

## Consequences

- The worst a successful injection can produce is JSON that the validator
  rejects.
- Each role's limits live in testable code (`scripts/`), with tests for
  accept and reject paths.
- Comments are rendered by the script from structured fields; the model
  never writes free-form Markdown to the repository.
