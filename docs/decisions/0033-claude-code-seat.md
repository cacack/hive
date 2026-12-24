# 0033: A repository may run its roles on a Claude Code seat

Status: proposed, 2026-12-23; parked until a leaked seat token can be
revoked. Adds an option to
[0003](0003-workload-identity-federation.md), whose "No Claude credential
is stored anywhere" now holds for federation only, and to
[0011](0011-builder-container-and-handoff.md), whose container and egress
rules stand.

## Context

Every role reached Claude through workload identity federation, billed to a
Claude API workspace. A maintainer who already pays for a Claude Code seat
(Pro, Max, Team or Enterprise) had no way to run the hive on it.

Claude Code signs in to a seat in automation with one credential: the token
`claude setup-token` prints. It is a poor fit for zero trust. It lasts a
year, it is tied to the person who made it, and it can't be limited to a
repository, a branch or a workflow. There is no exchange that would give a
job a short-lived one.

Two facts shaped the design:

- `claude-code-action` takes the seat token over federation when it gets
  both, with only a warning in the log.
- The Builder's session has Bash. Whatever its container holds, the session
  can read, encode past the secret scan, and put in a patch. For a
  ten-minute token that is a small loss; for a year-long one it is not.

## Decision

- **The caller chooses by what it passes:** the `anthropic-*` identifiers,
  or a `CLAUDE_CODE_OAUTH_TOKEN` secret. The gate fails on both, on
  neither, and on an incomplete set of identifiers, before any label
  changes (`scripts/hive_credential.py`). The gate learns only whether
  there is a token.
- **It is a caller setting, not a policy key.** It is plumbing, like the
  identifiers beside it ([0016](0016-policy-file.md)), and each role may
  choose for itself.
- **The Builder's session never holds the token.** It gets a placeholder
  and a plain HTTP address on its internal network. A proxy there
  (`builder/seat_proxy.py`) swaps in the real token and forwards to the
  Claude API. It replaces the usual egress proxy, so it is the only way
  out, and it passes two calls: create a message and count tokens.
- **That proxy starts after the repository's setup.** The setup runs the
  repository's code on the network the proxy's outer side is on.
- **The other roles hold the token in their session's environment,**
  because the action works that way. Their only tools are Read, Glob and
  Grep, and reading under `/proc` is now denied to them in both modes.
  Claude Code already refuses those files; the rule doesn't rely on that.
- **Federation stays the recommendation,** and hive's own repository keeps
  it.

## Consequences

- A repository on a seat stores a long-lived Claude credential. Any
  workflow in the repository can read it, so anyone who can push a branch
  there can take it. An environment can't narrow this: the think jobs have
  none. The [guide](../guides/claude-code-seat.md) says when that is
  acceptable.
- There is no workspace spend limit. The ceiling is the seat's usage
  limits, shared with whatever the person does on that seat: a flood of
  issues can lock them out, and their own work can stop the hive.
- `cost_usd` in the run records is Claude Code's estimate at API prices on
  a seat, not a charge.
- A Builder session on a seat can still spend the seat while it runs, as a
  federated one can spend the workspace. It can't take it away.
- Callers keep `id-token: write` in both modes: the reusable workflows ask
  for it, and GitHub refuses to start a run whose caller grants less.
- The proxy depends on Claude Code sending a seat's requests to
  `ANTHROPIC_BASE_URL`. It was checked with Claude Code 2.1.355 against a
  stand-in for the API. A run on a real seat is still to be done.
