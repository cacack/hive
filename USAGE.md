# Using hive

How to adopt the Planner in a repository. Replace `OWNER/REPO` with yours.

## 1. Set up Claude access

Follow [the workload identity federation guide](docs/guides/workload-identity-federation.md).
You'll come away with four identifiers: organization ID, federation rule
ID (`fdrl_...`), service account ID (`svac_...`) and, optionally, workspace
ID (`wrkspc_...`). They are identifiers, not secrets.

If the hive rule already exists, add the repository to its list; the
identifiers stay the same.

## 2. Create the state labels

The hive manages these itself. The Planner can never propose them.

```bash
gh label create needs-triage --repo OWNER/REPO --color FBCA04 --description "Waiting for the Planner"
gh label create triaged      --repo OWNER/REPO --color 0E8A16 --description "Planner proposal posted"
gh label create needs-human  --repo OWNER/REPO --color D93F0B --description "A hive run needs a maintainer"
gh label create agent-stop   --repo OWNER/REPO --color 000000 --description "Hive roles take no action here"
gh label create spam         --repo OWNER/REPO --color 000000 --description "The pre-screen holds this author's later issues"
```

`ready`, `in-progress`, `in-review` and `released` are reserved for later
roles. If they exist, the Planner treats them as state labels too.

Give your other labels clear descriptions. The Planner chooses labels by
their descriptions.

## 3. Add the caller workflow

`.github/workflows/hive-planner.yml`:

```yaml
name: Hive Planner

on:
  issues:
    types: [opened, labeled]
  workflow_dispatch:
    inputs:
      issue:
        description: Issue number to plan
        type: number
        required: true

permissions: {}

jobs:
  planner:
    # New issues, or a maintainer asking for a retry with needs-triage.
    if: >-
      github.event_name == 'workflow_dispatch' ||
      github.event.action == 'opened' ||
      github.event.label.name == 'needs-triage'
    uses: cacack/hive/.github/workflows/planner.yml@<commit-sha> # v0.1.0
    permissions:
      contents: read
      issues: write
      id-token: write
    with:
      issue-number: ${{ fromJSON(github.event.issue.number || inputs.issue) }}
      anthropic-organization-id: <org-uuid>
      anthropic-federation-rule-id: fdrl_...
      anthropic-service-account-id: svac_...
      anthropic-workspace-id: wrkspc_...
```

Pin a full commit SHA, with the tag in a comment. Dependabot's
`github-actions` ecosystem keeps the pin current.

The pre-screen runs in the gate on every issue
([pre-screen](docs/architecture/pre-screen.md)). To change how many newly
opened issues run per hour (default 6; later ones wait for the
reconciler), add `max-new-issues-per-hour` under `with:`.

The permissions here are a ceiling. Inside hive, only the act job gets
`issues: write`; the job that runs the AI gets read-only access.

## 4. Add the reconciler

Events get missed during GitHub outages. The reconciler sweeps open issues
on a schedule, starts the Planner where an event was missed, and flags
issues that are stuck or carry a state label set by someone without triage
access ([design](docs/architecture/reconciler.md)). It runs no AI.

`.github/workflows/hive-reconciler.yml`:

```yaml
name: Hive Reconciler

on:
  schedule:
    - cron: "17 * * * *"
  workflow_dispatch:
    inputs:
      dry-run:
        description: Report only
        type: boolean
        default: true
      since:
        description: Backfill from this date (YYYY-MM-DD)
        type: string
        required: false

permissions: {}

jobs:
  reconciler:
    uses: cacack/hive/.github/workflows/reconciler.yml@<commit-sha> # v0.2.0
    permissions:
      contents: read
      issues: write
      actions: write
    with:
      planner-workflow: hive-planner.yml
      since: ${{ inputs.since || '<adoption date>' }}
      dry-run: ${{ github.event_name == 'workflow_dispatch' && inputs.dry-run }}
```

Run it by hand first; the dispatch form defaults to a dry run, whose job
summary lists what it would do. The schedule runs for real. To backfill
older issues, dispatch it with an earlier `since`; `max-dispatch`
(default 5) still caps each sweep.

## 5. Optional: add an overlay

`.github/hive/planner.md` adds repository-specific guidance on top of the
Planner's charter: which labels matter, what counts as evidence, links
between areas and directories. It can't loosen the charter's floor.

```markdown
# Planner overlay

- Every issue needs one `type:*` label and one `area:*` label.
- `area:parsing` covers `parser/` and `decoder/`.
- Prefer acceptance criteria that name a test fixture.
```

The overlay is read from the default branch, so changes go through your
normal review.

## 6. Try it

Open a test issue. Within a few minutes it should get a Planner comment
and the `triaged` label. Or run it on an existing issue:

```bash
gh workflow run hive-planner.yml --repo OWNER/REPO -f issue=123
```

Check the stop label works: add `agent-stop` to an issue, then run the
workflow on it. The run should end at the gate with nothing posted.

## What it costs

Each run is one Claude session capped at 15 turns and 10 minutes; a typical
run is a few turns. Put the service account in a dedicated workspace with a
spend limit, so a flood of issues has a hard ceiling.
