# Workload identity federation for hive

hive authenticates to the Claude API by exchanging the workflow's GitHub
OIDC token for a short-lived Anthropic token. No API key is stored, so
there is none for a prompt injection to steal. To run on a Claude Code
subscription instead, see [the seat guide](claude-code-seat.md).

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

Use **one rule for every repository that runs hive**, with the
repositories listed explicitly. Adding a repository is one edit to the
list; removing it cuts that repository off without touching the others.

| Field | Value |
|---|---|
| Audience | `https://api.anthropic.com` |
| GitHub organization | The owner of the repositories, with its numeric ID |
| Repository | Blank; the condition lists the repositories |
| Branch / ref | `refs/heads/main` |
| Allowed events | Advanced match options, with the condition below |
| Workspace | the hive workspace |
| Token lifetime | `600` seconds |
| OAuth scope | `workspace:developer`, the narrower of the two offered; never `org:admin` |

```
claims.repository in ["OWNER/REPO-A", "OWNER/REPO-B"] &&
claims.ref == "refs/heads/main" &&
claims.event_name in ["issues", "workflow_dispatch", "schedule"] &&
claims.job_workflow_ref.startsWith("cacack/hive/.github/workflows/")
```

- **Repositories:** an explicit list, never every repository the owner
  has. Each one opts in on purpose. A typo fails closed: that repository
  gets no token.
- **Events:** roles run on issue events and `workflow_dispatch` (retries
  and the reconciler). The Explorer and the Product owner run on a
  schedule, so `schedule` is listed too; leave it out if no listed
  repository runs either.
  Pull-request events, including from forks, never get a token. Add an
  event only when a role that needs it ships.
- **Workflow:** `job_workflow_ref` is a standard GitHub OIDC claim for jobs
  in a reusable workflow; it names the reusable workflow and the ref the
  caller pinned. Matching hive's workflows directory covers every role, so
  another workflow in a listed repository can't get a token, even on
  `main`. The one exception is
  [hive's own repository](#hives-own-repository).
- Issue and manual-dispatch events run on the default branch, and a
  scheduled run always uses the default branch, so `ref` is
  `refs/heads/main`.

A separate rule and workspace for one repository is only worth it when it
needs its own spend limit or usage view.

### hive's own repository

hive runs its own roles ([0018](../decisions/0018-hive-on-hive.md)), so
its rule lists `cacack/hive` beside the other repositories:

```
claims.repository in ["cacack/hive", "OWNER/REPO-A", "OWNER/REPO-B"] &&
```

The rest of the condition is unchanged, and on this one repository it
checks less. Every workflow file in hive lives under
`cacack/hive/.github/workflows/`, so any of them on `main` passes the
workflow check on an issue, dispatch or schedule event, not only the
roles. What
stands in for it there is the ruleset on `main`: a workflow gets there
only through a maintainer's merge, and the Builder can't push anything
under `.github/`.

## Checking it

A denied exchange returns an opaque `401 Authentication failed`. The
reason appears only in the Console's authentication history, for example
`match_subject_prefix` when the subject doesn't match. Check there first
when a think job fails to authenticate.

## Revoking

- **One repository:** remove it from the rule's list. Its think jobs then
  fail authentication and its issues are flagged `needs-human`.
- **Everything:** disable the rule.

Nothing else needs rotating; no credential is stored.
