# Decisions

Architecture decision records. Append-only: a reversed decision gets a new
record that names the one it supersedes.

| # | Decision |
|---|---|
| [0001](0001-zero-trust.md) | Zero trust for every input, including maintainers and the hive itself |
| [0002](0002-think-act.md) | Separate thinking (AI) from acting (scripts) |
| [0003](0003-workload-identity-federation.md) | Workload identity federation for Claude; `GITHUB_TOKEN` for GitHub |
| [0004](0004-pinned-checkout.md) | Ship charters, schemas and scripts with the workflow at one pinned commit |
