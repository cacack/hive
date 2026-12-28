# A Claude Code seat for hive

hive can run its roles on a Claude Code subscription (a Pro, Max, Team or
Enterprise seat) instead of the Claude API. This is the alternative to
[workload identity federation](workload-identity-federation.md), which
stays the recommendation. Why it works the way it does:
[0033](../decisions/0033-claude-code-seat.md).

## Which to use

| | Federation (Claude API) | Seat (Claude Code) |
|---|---|---|
| Stored credential | None | A token that lasts a year |
| Who can use it | Only hive's workflows, on the default branch | Any workflow in the repository, on any branch |
| Billing | Per token, to a workspace | The subscription |
| Ceiling | The workspace's spend limit | The seat's usage limits, shared with its owner's own work |
| Tied to | A service account | The person who made the token |

Use a seat only where you trust everyone who can push a branch. Such a
person can add a workflow that prints the secret. GitHub does not give
secrets to pull requests from forks.

A seat belongs to one person. Use yours for repositories you maintain, and
check that your plan's terms allow the automation you intend. Anthropic
recommends an API service account for a credential an organization shares
([Claude Code's GitHub Actions docs](https://code.claude.com/docs/en/github-actions)).

## Steps

1. **Make the token.** On your own machine, signed in to the seat:

   ```bash
   claude setup-token
   ```

   It prints the token once and saves it nowhere.

2. **Store it** as a repository secret. The command asks for the value, so
   it stays out of your shell history:

   ```bash
   gh secret set CLAUDE_CODE_OAUTH_TOKEN --repo OWNER/REPO
   ```

   It must be a repository or organization secret, not one in an
   environment: the jobs that use it have no environment.

3. **Change each caller workflow.** Remove every `anthropic-*` line under
   `with:` and pass the secret by name:

   ```yaml
   jobs:
     planner:
       uses: cacack/hive/.github/workflows/planner.yml@<commit-sha> # vX.Y.Z
       permissions:
         contents: read
         issues: write
         id-token: write
       with:
         issue-number: ${{ fromJSON(github.event.issue.number || inputs.issue) }}
       secrets:
         CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
   ```

   A role with an App already has a `secrets:` block; add the line there.
   Keep `id-token: write`: GitHub refuses to start the run without it. If
   nothing is left under `with:`, remove it.

The pin must be a release that has this option. Roles choose separately, so
you can move one and watch it before the rest.

## Checking it

The gate's "Check the Claude credential" step prints
`claude-access=seat`. If the caller passes both credentials or neither, that
step fails and says which; an unset or misspelled secret counts as
neither.

## Renewing and revoking

- **Renew** before the year is out: run `claude setup-token` again and set
  the secret again. Nothing in hive warns you; an expired token shows up as
  `authentication_failed` in every role.
- **Stop the hive using it:** delete the secret, in every repository that
  has it. Every gate then fails, and no session starts.
- **If it leaked,** deleting the secret is not enough, since the token still
  works. Anthropic's docs don't say how to revoke a `setup-token` token on
  its own; look in your Claude account's settings, or ask Anthropic
  support.
