# hive

<img src="docs/brand/hive.svg" width="96" alt="The hive mark: a hexagon, half hollow and half solid">

Event-driven AI agent roles for GitHub repositories, built on zero trust.

A hive is a set of narrow roles (a Planner, a Builder, an Inspector, and
so on) that each wake on a GitHub event, do one job, and leave their
result as another event: a label, a comment, a pull request. No role calls
another; labels are the state machine.

Every role is split in two:

- **Think:** an AI with a read-only token produces a structured proposal.
- **Act:** a deterministic script with the write token validates the
  proposal and applies it, or rejects it and flags a human.

The AI never holds write access, and every input is treated as untrusted,
including the maintainer's own issues and the hive's own output.

## Status

Early. Six roles are available, plus two scripted helpers (the reconciler
and the pre-screen) that run no AI:

| Role | What it does | Status |
|---|---|---|
| Planner | On a new issue: proposes labels, acceptance criteria, possible duplicates and questions | v0.1 |
| Reconciler | On a schedule, no AI: restarts the Planner where an event was missed, flags stuck or invalid issues | v0.2 |
| Pre-screen | Before the Planner's AI runs, no AI: holds issues with mechanical signs of abuse for a maintainer, and rate-limits new issues | v0.2 |
| Builder | On `ready`: implements the issue in a container with no GitHub credentials, tests and reviews it once, then a script checks the patch and opens a pull request. On `rework`: addresses the review, at most twice | v0.3, rework v0.4 |
| Inspector | On a Builder pull request: reviews it independently, read-only, on a different model; requests a rework on serious findings and marks human-merge paths | v0.4 |
| Judge | On a reviewed pull request: weighs the claims, the review and CI on a third model and rules merge, rework or a person decides; scripted checks can stop a merge, never force one | v0.5 |
| Explorer | On a schedule: recommends tests the repository lacks, as issues labeled `source:explorer`, at most 3 per run; a script checks each recommendation and opens the issue | v0.5 |
| Product owner | On a schedule: ranks the `triaged` issues and proposes what to build next, as one comment on a standing issue; a script checks the ranking and posts it. It never sets `ready` | v0.5 |

Other roles are designed but not built. See
[the architecture overview](docs/architecture/overview.md).

## Quick look

A repository adopts a role with a small caller workflow that pins a hive
commit:

```yaml
jobs:
  planner:
    uses: cacack/hive/.github/workflows/planner.yml@<commit-sha> # v0.1.0
    permissions:
      contents: read
      issues: write
      id-token: write
    with:
      issue-number: ${{ github.event.issue.number }}
      anthropic-organization-id: <org-uuid>
      anthropic-federation-rule-id: fdrl_...
      anthropic-service-account-id: svac_...
```

Claude access uses workload identity federation, so there is no API key to
store or leak. A repository can run on a
[Claude Code seat](docs/guides/claude-code-seat.md) instead, which does
store a token. Full setup is in [USAGE.md](USAGE.md).

## Documentation

- [USAGE.md](USAGE.md): adopt a role in a repository
- [CONSTITUTION.md](CONSTITUTION.md): mission, principles, non-goals
- [docs/architecture/overview.md](docs/architecture/overview.md): roles, events, trust boundaries
- [docs/architecture/model.md](docs/architecture/model.md): the idea behind it: stigmergy and the beekeeper
- [docs/architecture/flows.md](docs/architecture/flows.md): who wakes whom, credentials, identities and models, with diagrams
- [docs/decisions/](docs/decisions/): why it's built this way
- [docs/brand/](docs/brand/README.md): the marks and colors for hive and its roles
- [docs/guides/workload-identity-federation.md](docs/guides/workload-identity-federation.md): Claude Console setup
- [docs/guides/claude-code-seat.md](docs/guides/claude-code-seat.md): running on a Claude Code subscription instead
- [docs/operations/runbook.md](docs/operations/runbook.md): stopping, retrying, reading rejections
- [docs/operations/rollout.md](docs/operations/rollout.md): bringing a repository onto hive, and moving it to a newer release
- [CONTRIBUTING.md](CONTRIBUTING.md): development and releases
- [SECURITY.md](SECURITY.md): reporting a vulnerability

## License

Copyright (C) 2026 Chris Clonch. Licensed under the
[GNU Affero General Public License v3.0 only](LICENSE) (`AGPL-3.0-only`).
If you modify hive and run it for others, including as a hosted service,
you must offer them the source of your modified version.
