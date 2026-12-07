# 0003: Workload identity federation for Claude; GITHUB_TOKEN for GitHub

Status: accepted, 2026-12-07

## Context

A role needs two credentials: one for the Claude API and one for GitHub.
A long-lived API key in repository secrets is exactly what an injection
would try to exfiltrate. `claude-code-action` supports running on issues
from users without write access only with the job's `GITHUB_TOKEN`, not
with GitHub App authentication.

## Decision

Claude access uses workload identity federation: the job's GitHub OIDC
token is exchanged for a short-lived Anthropic token. The federation rule
matches the repository, its default branch, and the hive workflow
(`job_workflow_ref`). The service account sits in a dedicated workspace
with a spend limit. GitHub access uses `GITHUB_TOKEN`, scoped per job and
expiring with it.

## Consequences

- No Claude credential is stored anywhere.
- One-time Console setup per organization; one rule per repository.
- Comments post as `github-actions[bot]`. Separate identities per role
  (GitHub Apps) are deferred to the deciding roles, where branch
  protection needs to tell roles apart.
