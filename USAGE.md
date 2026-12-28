# Using hive

How to adopt hive in a repository, one role at a time. Replace
`OWNER/REPO` with yours. Start with the Planner and the reconciler (steps
1 to 6); each later role is optional and builds on the ones before it.
[The rollout runbook](docs/operations/rollout.md) gives the order, the
checks between roles, and how to move to a newer release.

## What each role needs

| Role | Labels | GitHub App (repository permissions) | Environment and secrets | Caller workflow | Step |
|---|---|---|---|---|---|
| Planner | `needs-triage`, `triaged`, `needs-human`, `agent-stop`, `spam` | — | — | `hive-planner.yml` | 1–3 |
| Reconciler | — | — | — | `hive-reconciler.yml` | 4 |
| Builder | `ready`, `in-progress`, `in-review`, `rework` | Contents, Pull requests, Issues: write | `hive-builder`: `BUILDER_APP_ID`, `BUILDER_PRIVATE_KEY` | `hive-builder.yml`, plus `mise.toml` | 7 |
| Inspector | `human-merge`, `inspected`, `rework` | Pull requests, Issues: write; Contents: read | `hive-inspector`: `INSPECTOR_APP_ID`, `INSPECTOR_PRIVATE_KEY` | `hive-inspector.yml` | 8 |
| Judge | `inspected` (created in step 8) | Contents, Pull requests, Issues: write | `hive-judge`: `JUDGE_APP_ID`, `JUDGE_PRIVATE_KEY` | `hive-judge.yml` | 9 |
| Explorer | `source:explorer` | Issues: write | `hive-explorer`: `EXPLORER_APP_ID`, `EXPLORER_PRIVATE_KEY` | `hive-explorer.yml` | 10 |
| Product owner | — | — | — | `hive-product-owner.yml`, plus a standing issue | 11 |

Every role with an AI also needs Claude access (step 1). Each environment
allows deployments from the default branch only, and no App goes in a
ruleset's bypass list.

The roles name each other, and the repository sets how much they may do,
in one place: [the policy file](#the-policy-file),
`.github/hive/hive.toml`. The caller workflows below hold only plumbing.

[docs/architecture/flows.md](docs/architecture/flows.md) shows how the
pieces connect.

## 1. Set up Claude access

There are two ways, and a caller workflow uses exactly one:

- **The Claude API, through workload identity federation** (recommended).
  Nothing is stored, and a workspace spend limit caps the cost.
- **A Claude Code seat** (Pro, Max, Team or Enterprise). It uses your
  subscription, but stores a token that lasts a year. Follow
  [the seat guide](docs/guides/claude-code-seat.md). In every caller
  workflow below, leave out the `anthropic-*` lines and pass the
  `CLAUDE_CODE_OAUTH_TOKEN` secret instead.

For federation, follow [the workload identity federation guide](docs/guides/workload-identity-federation.md).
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

The later roles add their own labels (steps 7 to 10), and `released` is
reserved. The Planner treats the labels from steps 7 to 9 as state labels
and never proposes them, and the same goes for the `hive-stop` switch
below. The Explorer's `source:explorer` (step 10) is not a state label.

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

With the Builder (step 7), add `builder-workflow: hive-builder.yml`. The
sweep then starts each issue waiting with `ready`, oldest first, one per
slot free under a build limit, `builder.max_in_flight` in
[the policy file](#the-policy-file); without a limit, every one.

The Planner drafts acceptance criteria to the maintainer's issue standard
(the `issue-standards` skill in `cacack/claude-code-plugins`), read as a
file at the commit in hive's `.github/plugins.sha`. The Builder's review
plugins come from the same commit. A proposal has at most five criteria,
the standard's limit.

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

To stop every role on the whole repository, create the `hive-stop`
label; to stop one role, create `hive-stop:planner` (or `builder`,
`inspector`, `judge`, `reconciler`, `explorer`, `product-owner`). Deleting the label resumes. Only an
account with write access can create or delete a label. The
[runbook](docs/operations/runbook.md#stop-the-hive-on-a-whole-repository)
has the commands and how to check it is on.

## 7. Optional: add the Builder

The Builder turns an issue a maintainer marks `ready` into a pull request
([0011](docs/decisions/0011-builder-container-and-handoff.md)). It needs:

- **`mise.toml`** with `setup` (install dependencies) and `test` (run the
  tests with no network) tasks. Add a `lint` task if CI lints: the Builder
  runs it before it reports, so lint errors don't cost a rework round. It
  too must run with no network, so pin the linter in `[tools]`, which
  setup installs. CI should run the same tasks. The Builder
  can never change `mise.toml`, `.mcp.json`, or anything under `.github/`
  or `.claude/`.

  Setup runs with network, but only to hive's fixed hosts (mise, PyPI,
  GitHub). A toolchain that downloads from anywhere else lists its hosts
  in `builder.setup_hosts` in [the policy file](#the-policy-file)
  ([0019](docs/decisions/0019-setup-hosts.md)). A Go repository needs its
  toolchain's host and the two module hosts:

  ```toml
  [builder]
  setup_hosts = ["dl.google.com", "proxy.golang.org", "sum.golang.org"]
  ```

  Anyone who can merge to the default branch can change the list. The
  Builder never can, and a pull request never sets it for its own run.
  Move every hive pin to a release that knows the key before adding it
  ([the policy file](#the-policy-file)). On a private repository, weigh
  each host: a package index or module proxy can carry the repository's
  contents out during setup
  ([0019](docs/decisions/0019-setup-hosts.md#consequences)).

  Setup and the session share the workspace, `~/.local/share/mise` and
  `~/.cache`, and nothing else. A download outside those is gone when the
  session starts, so a Go repository sets `GOMODCACHE` under `~/.cache`
  in `mise.toml`. An untracked file that setup leaves in the workspace
  ends up in the pull request unless `.gitignore` covers it.
- **The labels** `ready`, `in-progress` and `in-review`:

  ```bash
  gh label create ready       --repo OWNER/REPO --color 0E8A16 --description "Approved for the Builder (maintainers only)"
  gh label create in-progress --repo OWNER/REPO --color FBCA04 --description "The Builder is working on it"
  gh label create in-review   --repo OWNER/REPO --color 1D76DB --description "A Builder pull request is open"
  gh label create rework      --repo OWNER/REPO --color D93F0B --description "The Builder addresses the pull request's review (maintainers or the Inspector)"
  ```

- **A Builder App** with Contents, Pull requests and Issues write and
  nothing else (no Workflows), installed on the repository. GitHub App
  names are global, so prefix yours.
- **A `hive-builder` environment** that only the default branch can
  deploy to, holding `BUILDER_APP_ID` and `BUILDER_PRIVATE_KEY`.

`.github/workflows/hive-builder.yml`:

```yaml
name: Hive Builder

on:
  issues:
    types: [labeled]
  workflow_dispatch:
    inputs:
      issue:
        description: Issue number to build
        type: number
        required: true

permissions: {}

jobs:
  builder:
    if: github.event_name == 'workflow_dispatch' || github.event.label.name == 'ready'
    uses: cacack/hive/.github/workflows/builder.yml@<commit-sha> # v0.3.0
    permissions:
      contents: read
      issues: write
      pull-requests: read
      id-token: write
    with:
      issue-number: ${{ fromJSON(github.event.issue.number || inputs.issue) }}
      anthropic-organization-id: <org-uuid>
      anthropic-federation-rule-id: fdrl_...
      anthropic-service-account-id: svac_...
      anthropic-workspace-id: wrkspc_...
    secrets:
      BUILDER_APP_ID: ${{ secrets.BUILDER_APP_ID }}
      BUILDER_PRIVATE_KEY: ${{ secrets.BUILDER_PRIVATE_KEY }}
```

To ask for changes on a Builder pull request, review it, then add
`rework` to the issue. The Builder adds commits to the same branch and
moves the issue back to `in-review`. After two rounds, a third `rework`
gets `needs-human` instead ([0012](docs/decisions/0012-rework-is-an-issue-state.md)).
A rework first merges the default branch into the branch, never a
rebase, and the Builder resolves any conflict; one it can't resolve gets
`needs-human` and nothing is pushed ([0027](docs/decisions/0027-rework-merges-the-default-branch.md)).

### Optional: start a rework from your review

With the review relay, a "Request changes" review on a Builder pull
request is enough: no label by hand
([0025](docs/decisions/0025-review-relay.md)). The relay moves the issue
from `in-review` or `inspected` to `rework` and dispatches the Builder's
caller with the review's URL; the Builder's gate reads that review back
and checks it before the `rework` counts. Rounds count the same as a
hand-added `rework`. A review from an account without write access, on
another branch, or while a round is already open changes nothing.

Give the Builder's caller a `review` dispatch input and pass it on:

```yaml
  workflow_dispatch:
    inputs:
      issue:
        description: Issue number to build
        type: number
        required: true
      review:
        description: Set by the review relay
        type: string
        required: false
# ...
    with:
      issue-number: ${{ fromJSON(github.event.issue.number || inputs.issue) }}
      review-url: ${{ inputs.review || '' }}
```

Add the `review` input before the relay's caller: without it, the
dispatch fails. Then the relay puts the issue back in the state it found
and its run fails.

`.github/workflows/hive-review-relay.yml`:

```yaml
name: Hive Review Relay

on:
  pull_request_review:
    types: [submitted]

permissions: {}

jobs:
  relay:
    if: github.event.review.state == 'changes_requested' && startsWith(github.event.pull_request.head.ref, 'hive/issue-')
    uses: cacack/hive/.github/workflows/review-relay.yml@<commit-sha> # vX.Y.Z
    permissions:
      contents: read
      issues: write
      pull-requests: read
      actions: write
    with:
      builder-workflow: hive-builder.yml
```

The relay holds no Claude token and no App token, so it needs no
federation event and no environment.

The secrets exist only in the `hive-builder` environment. GitHub gives a
reusable workflow environment secrets only when the caller passes them by
name; hive's act job, which names the environment, receives them. Left
out, they arrive empty, and the act job stops with an error. Add `ready` to a triaged issue to start it.
A repository states its pull request title rule in its `CLAUDE.md` or
`CONTRIBUTING.md`, which the Builder reads. The Builder commits with the
commit convention and titles the pull request by that rule (for example,
no conventional-commit prefix). With no rule stated, the title equals
the commit subject. A repository that wants plain titles also sets
`builder.pr_title = "plain"` in [the policy file](#the-policy-file), and
the act job strips a `type:`, `type(scope):` or `type!:` prefix the
Builder left in, then capitalizes the first letter.
To limit how many issues the Builder has in flight at once, set
`builder.max_in_flight` in [the policy file](#the-policy-file). An issue
marked `ready` at the limit waits with `ready`; its run skips and says how
many are in flight. The reconciler starts it when a slot frees, if its
caller names `builder-workflow` (step 4); without that input it keeps
`ready` until you add it again
([0028](docs/decisions/0028-build-limit.md)).

Changes the Builder must never push belong in `builder.protected_paths`
in [the policy file](#the-policy-file); changes it may push but that need a
human before merging belong in `merge.human_merge_paths` (step 8). Name the
Builder App in `apps.builder`, so the reconciler trusts the state labels it
sets.

If your repository runs GitHub's dependency review with a license
allowlist, note that hive is AGPL-3.0. It runs only as CI reusable
workflows and never ships in your package, so a scoped exemption fits:

```yaml
allow-dependencies-licenses: pkg:githubactions/cacack/hive/.github/workflows/planner.yml, pkg:githubactions/cacack/hive/.github/workflows/reconciler.yml, pkg:githubactions/cacack/hive/.github/workflows/builder.yml, pkg:githubactions/cacack/hive/.github/workflows/inspector.yml, pkg:githubactions/cacack/hive/.github/workflows/judge.yml, pkg:githubactions/cacack/hive/.github/workflows/review-relay.yml, pkg:githubactions/cacack/hive/.github/workflows/explorer.yml, pkg:githubactions/cacack/hive/.github/workflows/product-owner.yml
```

The list names every reusable workflow in `.github/workflows/` that
declares `workflow_call`. Drop the entries for roles you don't call.

## 8. Optional: add the Inspector

The Inspector reviews each Builder pull request independently, on a
different model, without running code
([0013](docs/decisions/0013-inspector.md)). It approves, comments, or
requests changes; on blocking or major findings it adds `rework`, so the
Builder addresses the review (two rounds at most). It also applies the
human-merge rule ([0014](docs/decisions/0014-human-merge-paths.md)).

It needs:

- **An Inspector App** with Pull requests and Issues write (Contents
  read), installed on the repository, separate from the Builder's.
- **A `hive-inspector` environment** that only the default branch can
  deploy to, holding `INSPECTOR_APP_ID` and `INSPECTOR_PRIVATE_KEY`.
- **The `human-merge` label:**

  ```bash
  gh label create human-merge --repo OWNER/REPO --color 5319E7 --description "Only a person merges this pull request"
  ```

- **The `inspected` label**, which the Inspector adds on an approve or
  comment verdict (the Judge reacts to it). The Inspector also adds
  `rework`, created in step 7:

  ```bash
  gh label create inspected --repo OWNER/REPO --color 0E8A16 --description "The Inspector reviewed the Builder's pull request; the Judge rules next"
  ```

`.github/workflows/hive-inspector.yml`:

```yaml
name: Hive Inspector

on:
  issues:
    types: [labeled]
  workflow_dispatch:
    inputs:
      issue:
        description: Issue whose Builder pull request to review
        type: number
        required: false
      pr:
        description: Or a pull request with no hive issue to review
        type: number
        required: false

permissions: {}

jobs:
  inspector:
    if: github.event_name == 'workflow_dispatch' || github.event.label.name == 'in-review'
    uses: cacack/hive/.github/workflows/inspector.yml@<commit-sha> # v0.4.0
    permissions:
      contents: read
      issues: write
      pull-requests: read
      id-token: write
    with:
      # Exactly one of the two is set; the other is 0.
      issue-number: ${{ fromJSON(github.event.issue.number || inputs.issue || '0') }}
      pr-number: ${{ fromJSON(inputs.pr || '0') }}
      anthropic-organization-id: <org-uuid>
      anthropic-federation-rule-id: fdrl_...
      anthropic-service-account-id: svac_...
      anthropic-workspace-id: wrkspc_...
    secrets:
      INSPECTOR_APP_ID: ${{ secrets.INSPECTOR_APP_ID }}
      INSPECTOR_PRIVATE_KEY: ${{ secrets.INSPECTOR_PRIVATE_KEY }}
```

A label event sets `issue-number`. A dispatch sets whichever of `issue`
and `pr` you fill in; fill in both or neither and the gate fails with an
error. `pr` is for
[a pull request with no hive issue](#review-a-pull-request-on-request).

In [the policy file](#the-policy-file), name the Inspector App in
`apps.inspector` and list the paths only a person merges (dependencies,
test configuration, device code) in `merge.human_merge_paths`. To let the
reviewer read your libraries' source (Python, uv), set
`review.dependency_lockfile`.

So that the Inspector's `rework` starts the Builder, the Builder's caller
must react to `rework` as well as `ready`
(`contains(fromJSON('["ready","rework"]'), github.event.label.name)`), and
`apps.inspector` must be set: the Builder accepts `rework` only from a
maintainer or from the Apps named there and in `apps.judge`.

### Review a pull request on request

The Inspector can also review a pull request that has no hive issue: one
you opened, or one your local AI session opened
([0017](docs/decisions/0017-human-pr-review.md)). It is off until the
repository opts in.

1. Move every hive pin to a release that knows the key
   ([why](#the-policy-file): a new key is unknown to a role on an older
   pin), and give the Inspector's caller the `pr` input shown above.
2. Opt in, in [the policy file](#the-policy-file):

   ```toml
   [review]
   human_prs = true
   ```

3. Ask for a review:

   ```bash
   gh workflow run hive-inspector.yml --repo OWNER/REPO -f pr=N
   ```

The review is a pull request comment from the Inspector App, never an
approval or a change request, so it neither satisfies nor blocks a
required review. Its first line says what the Inspector concluded
(would approve, would request changes, or comments). Below that come a summary, the
claims the pull request's title and body make with each one checked
against the diff, and any findings. A change to a path in
`merge.human_merge_paths` also gets the `human-merge` label. No issue is
touched and the Judge doesn't run: you merge it.

Each request reviews the head commit once. After a push, run the command
again. The Inspector recognizes its own earlier review by `apps.inspector`;
with that key unset, every request reviews again.

The gate refuses, and the run ends with nothing posted, when:

- the repository hasn't opted in;
- the pull request comes from a fork;
- it is a Builder pull request (dispatch with `-f issue=N` instead);
- it is closed, doesn't exist, or has `agent-stop`;
- the Inspector already reviewed its head commit (a dependency bump is
  reviewed again each time you ask).

The gate job's log gives the reason
([runbook](docs/operations/runbook.md#a-requested-review-posted-nothing)).

### Review a dependency bump

The same request on a Dependabot pull request gets a different review:
the Inspector reads what changed upstream between the old and new pin of
each action, and judges it against how your workflows use that action
([0029](docs/decisions/0029-dependency-bump-review.md)). It is off until
the repository opts in, separately from `human_prs`.

1. Move every hive pin to a release that knows the key, and give the
   Inspector's caller the `pr` input, as above. Grant the Inspector App
   the **Checks** (write) repository permission: the verdict is a check
   run.
2. Opt in, in [the policy file](#the-policy-file):

   ```toml
   [review]
   dependency_bumps = true
   ```

3. Ask for a review of the bump:

   ```bash
   gh workflow run hive-inspector.yml --repo OWNER/REPO -f pr=N
   ```

hive knows the pull request is a bump because GitHub reports Dependabot
as its author. Before the model starts, a script fetches each bumped
action's release notes and the compare between the two pinned commits.
The model reads them, and the workflows that use the action, and lists
each upstream change that touches permissions, defaults or tools, with
the file it read it in. The verdict is a check run named `Hive
Inspector: dependency bump` on the pull request's head commit: it passes
when the bump looks safe and asks for action when it needs a person. Its
details hold the upstream changes and what was read.

hive's own checks hold the bump for a person, whatever the model says,
when the upstream changes couldn't be fetched, the diff changes a line
that isn't an action pin, or the review cites nothing it read for a
bumped action. Only GitHub Actions pins are read today, so any other
bump is always held for a person.

The check run is written with an Inspector App token that has
`checks: write`, `pull-requests: read` and `issues: write`, so it can't
comment, approve, request changes or merge
([0032](docs/decisions/0032-bump-verdict-check-run.md)). You merge the
bump. Asking again reviews the same commit again; the latest check run
is the verdict. A bump of only hive's own pins is skipped: hive's
changelog and reviews cover a hive release.

## 9. Optional: add the Judge

The Judge rules on each pull request the Inspector reviewed: merge, rework,
or a person decides ([0015](docs/decisions/0015-judge-rules-on-merge.md)).
It weighs the acceptance criteria, the Builder's claims and declined
findings, the Inspector's review and CI, on a third model. A merge ruling
goes through only if scripted checks also pass: CI green, no `human-merge`
or `needs-human`, and `merge.ordinary = "auto"` in
[the policy file](#the-policy-file). Otherwise the ruling is posted and the
pull request gets `human-merge`.

It needs:

- **A Judge App** with Contents, Pull requests and Issues write, installed on
  the repository and in no ruleset's bypass list, so it can't merge past a
  failing required check.
- **A `hive-judge` environment** that only the default branch can deploy
  to, holding `JUDGE_APP_ID` and `JUDGE_PRIVATE_KEY`.
- **The `inspected` label**, already created in step 8.

`.github/workflows/hive-judge.yml`:

```yaml
name: Hive Judge

on:
  issues:
    types: [labeled]
  workflow_dispatch:
    inputs:
      issue:
        description: Issue whose reviewed Builder pull request to rule on
        type: number
        required: true

permissions: {}

jobs:
  judge:
    if: github.event_name == 'workflow_dispatch' || github.event.label.name == 'inspected'
    uses: cacack/hive/.github/workflows/judge.yml@<commit-sha> # v0.5.0
    permissions:
      contents: read
      issues: write
      pull-requests: read
      checks: read
      id-token: write
    with:
      issue-number: ${{ fromJSON(github.event.issue.number || inputs.issue) }}
      anthropic-organization-id: <org-uuid>
      anthropic-federation-rule-id: fdrl_...
      anthropic-service-account-id: svac_...
      anthropic-workspace-id: wrkspc_...
    secrets:
      JUDGE_APP_ID: ${{ secrets.JUDGE_APP_ID }}
      JUDGE_PRIVATE_KEY: ${{ secrets.JUDGE_PRIVATE_KEY }}
```

Name the Judge App in `apps.judge`, so its rework rulings start the
Builder. By now `[apps]` names all three Apps; the reconciler trusts the
state labels they set, since they hold no repository role. `merge.ordinary`
is your autonomy level for ordinary code: leave it at `"human"` and a merge
ruling waits for a person.

## 10. Optional: add the Explorer

The Explorer reads the repository on a schedule and recommends tests it
lacks. A script checks each recommendation and opens it as an ordinary
issue labeled `source:explorer`, at most 3 per run
([0031](docs/decisions/0031-explorer-recommends-improvements.md)). The
Planner triages each issue like any other, and nothing is built until you
mark one `ready`. A run opens nothing while 3 or more `source:explorer`
issues are open, so close or build the ones you have to get more.

It needs steps 1 to 4 (the reconciler starts the Planner on the
Explorer's issues) and a hive release that contains `explorer.yml`. Move
every caller's pin to that release first, the Planner's above all: an
older Planner fails on an issue an App opened and leaves it in
`needs-human`. From that release on, the Planner's gate defers any issue
event a bot caused, whichever bot, and the issue waits for the reconciler
([bot events](docs/architecture/pre-screen.md#bot-events)). It also needs:

- **An Explorer App** with Issues write and nothing else, installed on
  the repository, separate from the other roles' Apps. Issues an App
  opens start the Planner's workflow; issues opened with `GITHUB_TOKEN`
  would not.
- **A `hive-explorer` environment** that only the default branch can
  deploy to, holding `EXPLORER_APP_ID` (the App's numeric App ID, not its
  client ID) and `EXPLORER_PRIVATE_KEY`.
- **The `source:explorer` label.** The act job fails without it:

  ```bash
  gh label create source:explorer --repo OWNER/REPO --color C5DEF5 --description "Opened by the hive Explorer"
  ```

- **The `schedule` event on the federation rule**
  ([guide](docs/guides/workload-identity-federation.md#the-rule)).
  Without it the scheduled run's think job gets no Claude token.

`.github/workflows/hive-explorer.yml`:

```yaml
name: Hive Explorer

on:
  schedule:
    - cron: "43 9 * * 1,4"
  workflow_dispatch:

permissions: {}

jobs:
  explorer:
    uses: cacack/hive/.github/workflows/explorer.yml@<commit-sha> # vX.Y.Z
    permissions:
      contents: read
      issues: read
      id-token: write
    with:
      anthropic-organization-id: <org-uuid>
      anthropic-federation-rule-id: fdrl_...
      anthropic-service-account-id: svac_...
      anthropic-workspace-id: wrkspc_...
    secrets:
      EXPLORER_APP_ID: ${{ secrets.EXPLORER_APP_ID }}
      EXPLORER_PRIVATE_KEY: ${{ secrets.EXPLORER_PRIVATE_KEY }}
```

Pass both secrets by name, as in step 7; left out, they arrive empty and
the act job stops with an error.

The schedule is 09:43 UTC on Monday and Thursday. Keep the runs more than
24 hours apart. The [pre-screen](docs/architecture/pre-screen.md) holds
an author's issue once that author has opened more than 3 in 24 hours,
and it applies that check to the Explorer App. Two runs inside one window
could open 6. The pre-screen also holds issues from an account newer than
30 days. If it holds an Explorer issue, release it as you would any held
issue ([release](docs/architecture/pre-screen.md#release)).

Start a run by hand with:

```bash
gh workflow run hive-explorer.yml --repo OWNER/REPO
```

Start it yourself, from the default branch, not from another workflow: a
run whose actor is a bot fails at the think job.

To stop the Explorer alone, create the `hive-stop:explorer` label; delete
it to resume (step 6). The Explorer App sets no state label, so it goes
in no `[apps]` key of [the policy file](#the-policy-file).

`.github/hive/explorer.md` is the Explorer's optional overlay, read from
the default branch like the Planner's (step 5).
[flows.md](docs/architecture/flows.md#the-explorers-issues) lists each
job's token and the checks a recommendation passes.

## 11. Optional: add the Product owner

The Product owner reads the `triaged` issues on a schedule and ranks them.
A script checks the ranking and posts it as one comment on a standing
issue ([0030](docs/decisions/0030-product-owner.md)). You read a short
list and add `ready` yourself. The role never sets `ready`, sets no other
label, and writes nothing but that comment. A run whose ranking lists the
same issues in the same order as its last comment posts nothing.

It needs steps 1 to 4 and a hive release that contains
`product-owner.yml`. It needs no App, environment or secret: the comment
is posted with the workflow's own token, as `github-actions[bot]`. It
also needs:

- **The `schedule` event on the federation rule**
  ([guide](docs/guides/workload-identity-federation.md#the-rule)).
  Without it the scheduled run's think job gets no Claude token.
- **A standing issue.** Open an ordinary issue for the rankings, such as
  "Product owner: what to build next", and keep it open. The Planner
  triages it once when you open it; remove that `triaged` label if you
  like. The reconciler leaves the issue alone once the policy file names
  it.
- **The `[product_owner]` table** in [the policy file](#the-policy-file),
  with the standing issue's number:

  ```toml
  [product_owner]
  standing_issue = 123
  ```

  Move every caller's hive pin to that release before you add the key. A
  role pinned to an older release rejects the key and stops.

`.github/workflows/hive-product-owner.yml`:

```yaml
name: Hive Product owner

on:
  schedule:
    - cron: "43 11 * * *"
  workflow_dispatch:

permissions: {}

jobs:
  product-owner:
    uses: cacack/hive/.github/workflows/product-owner.yml@<commit-sha> # vX.Y.Z
    permissions:
      contents: read
      issues: write
      pull-requests: read
      id-token: write
    with:
      anthropic-organization-id: <org-uuid>
      anthropic-federation-rule-id: fdrl_...
      anthropic-service-account-id: svac_...
      anthropic-workspace-id: wrkspc_...
```

The schedule is 11:43 UTC every day. The caller grants `issues: write`
because the act job posts the comment; the gate and think jobs only read.
`pull-requests: read` lets every job see the open pull requests a ranked
issue would conflict with.

Start a run by hand with:

```bash
gh workflow run hive-product-owner.yml --repo OWNER/REPO
```

Start it yourself, from the default branch, not from another workflow: a
run whose actor is a bot fails at the think job.

A run ends at the gate, with the reason in its log, when the policy file
names no standing issue, when the standing issue is closed or has
`agent-stop`, or when no `triaged` issue waits. A `standing_issue` number
that names no issue fails the run.

To stop the Product owner alone, create the `hive-stop:product-owner`
label; delete it to resume (step 6).

`.github/hive/product-owner.md` is the Product owner's optional overlay,
read from the default branch like the Planner's (step 5).
[flows.md](docs/architecture/flows.md#the-product-owners-ranking) lists
each job's token and the checks a ranking passes, and
[posts.md](docs/architecture/posts.md#product-owner-posts) shows the
comment's shape.

## The beekeeper skill

The `beekeeper` skill is the maintainer's status check: what is stuck,
what waits on you, whether a release or pin move is due, and which
`triaged` issues to mark `ready` next. It ships in hive's marketplace as
its own plugin, never loaded into a role
([0024](docs/decisions/0024-maintainer-skills-plugin.md)). Releases after
v0.5.13 carry it. Install it at the release your workflows pin, from the
repository's root, with `<tag>` set to that release (later than v0.5.13):

```bash
claude plugin marketplace add cacack/hive@<tag> --scope project
claude plugin install beekeeper@hive --scope project
```

This writes `extraKnownMarketplaces` and `enabledPlugins` to
`.claude/settings.json`; commit it. When you move the workflow pins, move
the `ref` there to the same tag.

A plugin can't ship rules, so add the routing rule yourself: copy hive's
[`.claude/rules/beekeeper.md`](.claude/rules/beekeeper.md) to the same
path and commit it. It sends "what's next" to the skill instead of a
general what's-next or todo skill. Then ask "what's next" in a new session.

### The board

The plugin also carries the board: a Kanban view of the hive's work for a
terminal pane, read from the repository's labels and refreshed every
minute. Releases after v0.5.15 carry it. It needs
[uv](https://docs.astral.sh/uv/) and `gh`; uv fetches the one library it
uses on the first run. In a Claude Code session in your repository:

```
/beekeeper:board
```

Inside tmux this opens the board in a pane above Claude Code. Outside
tmux it prints the `uv run` command, with the installed plugin's path
filled in, to paste into another terminal. Add `--view po` to start in the
product owner's view, or `--repo OWNER/NAME` for another repository. The
[runbook](docs/operations/runbook.md#keep-work-moving) says what the
columns and colors mean.

## The policy file

`.github/hive/hive.toml` holds the repository's policy: which Apps are the
hive's, what the Builder may not touch, and what merges without a person.
Every role except the Planner and the Explorer reads it
([0016](docs/decisions/0016-policy-file.md)). It needs hive pins at a
release that reads the file; the caller examples in steps 7 to 9 assume one.

```toml
[apps]
builder = "my-hive-builder"
inspector = "my-hive-inspector"
judge = "my-hive-judge"

[builder]
protected_paths = ["docs/security/"]
setup_hosts = ["dl.google.com", "proxy.golang.org", "sum.golang.org"]
max_in_flight = 2
pr_title = "plain"

[review]
dependency_lockfile = "uv.lock"
human_prs = false
dependency_bumps = false

[merge]
ordinary = "human"
human_merge_paths = ["pyproject.toml", "uv.lock"]

[product_owner]
standing_issue = 123
```

Every key is optional. A missing key grants nothing: no App is trusted
and merges wait for a person. The two path lists default to empty, which
adds no paths beyond the floor, so list every path you rely on. The host
list defaults to empty too, which opens no host beyond hive's fixed ones.
Without a build limit, every `ready` issue starts at once. Without a
standing issue, the Product owner posts nothing:

| Key | Type | Default | Read by | What it sets |
|---|---|---|---|---|
| `apps.builder` | string | `""` | Inspector, Reconciler | The Builder App's slug. Its `in-review` label may start the Inspector, and the reconciler trusts the state labels it sets |
| `apps.inspector` | string | `""` | Builder, Inspector, Judge, Reconciler | The Inspector App's slug. The Builder accepts its `rework`, the Inspector skips commits it already reviewed, its `inspected` label may start the Judge, the Judge weighs its review, and the reconciler trusts its state labels |
| `apps.judge` | string | `""` | Builder, Judge, Reconciler | The Judge App's slug. The Builder accepts its `rework`, the Judge rules once per commit, and the reconciler trusts its state labels |
| `builder.protected_paths` | list of strings | `[]` | Builder, Product owner | Paths the Builder may never push, beyond the floor (`.github/`, `.claude/`, `mise.toml`, `.mise.toml`, `.mcp.json`). The Product owner reads them to name an issue the Builder can't build |
| `builder.setup_hosts` | list of strings | `[]` | Builder | Hosts the Builder's runner may reach over HTTPS while it sets up the toolchain, beyond hive's fixed ones ([0019](docs/decisions/0019-setup-hosts.md)) |
| `builder.max_in_flight` | whole number, 1 or more | no limit | Builder, Reconciler, Product owner | How many issues may be in flight at once: open issues with `in-progress`, `rework`, `in-review` or `inspected`, from claim to merge. A new build waits at the limit with `ready`, and the reconciler starts the oldest waiting issue when a slot frees ([0028](docs/decisions/0028-build-limit.md)) |
| `builder.pr_title` | `"any"` or `"plain"` | `"any"` | Builder | Whether the Builder's pull request title is used as given (`"any"`) or has a conventional-commit prefix stripped and its first letter capitalized (`"plain"`). The run's log names each rewrite |
| `review.dependency_lockfile` | string | `""` | Inspector, Judge | Path to a `uv.lock` whose wheels are unpacked for the reviewer to read. Empty: off |
| `review.human_prs` | boolean | `false` | Inspector | Whether the Inspector reviews, [on request](#review-a-pull-request-on-request), a pull request that has no hive issue ([0017](docs/decisions/0017-human-pr-review.md)) |
| `review.dependency_bumps` | boolean | `false` | Inspector | Whether the Inspector reviews, [on request](#review-a-dependency-bump), a Dependabot pull request against the repository's controls ([0029](docs/decisions/0029-dependency-bump-review.md)) |
| `merge.ordinary` | `"human"` or `"auto"` | `"human"` | Judge | Whether a merge ruling on ordinary code merges (`"auto"`) or waits for a person (`"human"`) |
| `merge.human_merge_paths` | list of strings | `[]` | Inspector | Paths whose changes only a person merges ([0014](docs/decisions/0014-human-merge-paths.md)) |
| `product_owner.standing_issue` | whole number, 1 or more | none | Product owner, Reconciler | The number of the open issue the Product owner posts its ranking on ([step 11](#11-optional-add-the-product-owner)). The reconciler skips that issue. Left out, the Product owner's gate skips every run ([0030](docs/decisions/0030-product-owner.md)) |

- An App's slug is its name as it appears in the App's URL: letters,
  digits and hyphens, without `[bot]`. hive adds `[bot]` where it needs
  the login, and a slug that ends in `[bot]` is an error. Leave an App's
  key out until that role is installed; nothing trusts an App that isn't
  named.
- A path is a path or a glob; one ending in `/` covers everything under it.
- A host is a lowercase hostname and nothing else: no port, wildcard,
  scheme, path or IP address. It has at least two labels, and the last is
  letters only (`proxy.golang.org`; not `localhost`, and not an
  internationalized top-level domain). hive allows HTTPS (port 443) to
  each. Don't list `example.com`: the Builder uses it to check that
  unlisted hosts are refused. The
  hosts stay open to the runner for the whole think job; the session's
  container still reaches only the Claude API.
- A list item may not be empty or contain a comma (give each path or host
  its own item), and no string may contain a line break.

The file is read from the default branch only, never from a pull request,
so a pull request can't change the rules it is judged by. Change it through
your normal review. Each run's log names the commit it read:
`policy: read .github/hive/hive.toml at <sha>`.

Validation is strict. An unknown table or key, a wrong type, or a value
outside the allowed ones is an error, and the run stops there. Every role
reads the same file, so one mistake stops all of them, including the
reconciler's sweep, until the file is fixed. Two habits keep that rare:

- **Move every hive pin before adding a new key.** Each caller workflow
  pins its own hive version, and a key added in a newer hive is unknown to
  a role still pinned to an older one.
- **Watch the first run after any edit to the file.** A run that fails
  with `.github/hive/hive.toml is invalid` names the key.

### Moving from caller inputs

Earlier releases took policy as caller workflow inputs. They are
deprecated and work for one more release. Without a policy file they
behave as before. Once the file exists it wins for every key, including
keys it leaves at their defaults, and each input still set to something
other than its default is ignored with a warning. So move every setting at
once: a file holding only `[merge]` leaves the App slugs empty, whatever
the callers still pass.

One case stops the run instead of warning: a caller still passes
`protected-paths` or `human-merge-paths`, and the file leaves that list
empty. Letting the file win there would drop a protection without a word,
so the run fails until the paths are in the file or the input is gone.

| Caller input | Policy key |
|---|---|
| `protected-paths` (Builder) | `builder.protected_paths` |
| `trusted-reviewer-apps` (Builder) | `apps.inspector`, `apps.judge` |
| `human-merge-paths` (Inspector) | `merge.human_merge_paths` |
| `reviewer-login` (Inspector) | `apps.inspector`, without `[bot]` |
| `inspector-login`, `judge-login` (Judge) | `apps.inspector`, `apps.judge`, without `[bot]` |
| `auto-merge` (Judge) | `merge.ordinary`: `true` is `"auto"`, `false` is `"human"` |
| `dependency-lockfile` (Inspector, Judge) | `review.dependency_lockfile` |
| `trusted-apps` (Reconciler) | `apps.builder`, `apps.inspector`, `apps.judge` |

1. Move every caller workflow's hive pin to a release that reads the file.
   Do this first: a role on an older pin never reads the file. An
   Inspector left behind would ignore `merge.human_merge_paths` while the
   Judge already honors `merge.ordinary`.
2. Add `.github/hive/hive.toml` with every setting, in one pull request.
3. Watch the next run of each role. Its log names the commit it read and
   warns about each input still set to something other than its default.
4. Remove those inputs from the caller workflows.

## What it costs

A Planner run is one Claude session capped at 15 turns and 10 minutes; a
typical run costs a few cents. A Builder run is longer: it builds, tests and
runs a six-reviewer panel, and a small feature cost about $1 in testing. An
Inspector review of that change cost about $0.25 and the Judge's ruling
about $0.30. Put
the service account in a dedicated workspace with a spend limit, so a flood
of issues has a hard ceiling. On a [Claude Code seat](docs/guides/claude-code-seat.md)
these runs count against the seat's usage limits instead.
