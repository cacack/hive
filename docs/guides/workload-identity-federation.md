# Workload identity federation for hive

hive authenticates to the Claude API by exchanging the workflow's GitHub
OIDC token for a short-lived Anthropic token. No API key is stored, so
there is none for a prompt injection to steal.

Reference: Anthropic's
[workload identity federation docs](https://platform.claude.com/docs/en/manage-claude/workload-identity-federation)
and the [GitHub Actions provider guide](https://platform.claude.com/docs/en/manage-claude/wif-providers/github-actions).

## Steps (Claude Console, organization admin)

1. **Create a dedicated workspace** for hive and set a **spend limit** on
   it. Federated tokens use their workspace's quota, billing and rate
   limits, so this caps the cost of an issue flood.
2. **Connect the workload:** Settings → Workload identity → Connect
   workload → GitHub Actions. The wizard registers the issuer, creates a
   service account and creates a federation rule.
   - Issuer: `https://token.actions.githubusercontent.com`, JWKS via
     discovery.
   - Add the service account to the hive workspace (the workspace's
     members, Developer role). The wizard doesn't do this; without it
     every exchange fails as `sa_not_in_workspace`.
3. **Tighten the rule** (below).
4. **Record the IDs:** organization ID (Settings → Organization), rule ID
   (`fdrl_...`), service account ID (`svac_...`), workspace ID
   (`wrkspc_...`). They go in the caller workflow; none of them are
   secrets. Copy the workspace ID from Settings → Workspaces, not from the
   wizard's sample workflow, which can carry the Default workspace. A
   mismatch fails as `workspace_not_enabled` in the authentication events.

## The rule

Match the repository, its default branch, **and the hive workflow**, so
only hive's Planner workflow running for that repository can get a token,
even if another workflow in the repository asks.

| Field | Value |
|---|---|
| Audience | `https://api.anthropic.com` |
| Subject prefix | `repo:OWNER/REPO:ref:refs/heads/main` (exact, no `*`) |
| Condition (CEL) | see below |
| Workspace | the hive workspace |
| Token lifetime | `600` seconds |
| OAuth scope | the narrowest that works; try `workspace:inference` before the default `workspace:developer` |

```
claims.repository == "OWNER/REPO" &&
claims.ref == "refs/heads/main" &&
claims.job_workflow_ref.startsWith("cacack/hive/.github/workflows/planner.yml@")
```

`job_workflow_ref` is a standard GitHub OIDC claim for jobs in a reusable
workflow; it names the reusable workflow and the ref the caller pinned.

Issue and manual-dispatch events run on the default branch, so the
subject is the branch form. Pull-request subjects look different, which
this rule deliberately doesn't match.

## Checking it

A denied exchange returns an opaque `401 Authentication failed`. The
reason appears only in the Console's authentication history, for example
`match_subject_prefix` when the subject doesn't match. Check there first
when a think job fails to authenticate.

## Revoking

Disable or delete the federation rule. Every hive run for that repository
then fails at the think job and is flagged `needs-human`; nothing else
needs rotating.
