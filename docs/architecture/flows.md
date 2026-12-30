# Flows: who wakes whom, and as which identity

The [overview](overview.md) says what each role does and which labels
exist. This page follows one issue through the hive and shows, at each
step, what started the run, which credential it used, and which model
did the thinking.

## Who wakes whom

No role calls another. Each leaves a label, and the label event starts
the next role's caller workflow.

```mermaid
sequenceDiagram
    autonumber
    actor M as Maintainer
    participant I as Issue and pull request
    participant P as Planner
    participant R as Review relay
    participant B as Builder
    participant N as Inspector
    participant J as Judge
    participant CI as CI

    Note over I: Anyone opens an issue
    I->>P: issues.opened
    P->>I: proposal comment, triaged (GITHUB_TOKEN)
    Note over P,I: GITHUB_TOKEN labels wake nothing. The next step is a person.

    M->>I: ready
    I->>B: issues.labeled: ready
    B->>I: in-progress (claim job, GITHUB_TOKEN)
    B->>I: push hive/issue-N, open pull request, in-review (Builder App)
    I->>CI: pull_request
    I->>N: issues.labeled: in-review

    alt blocking or major findings
        N->>I: review: request changes, rework (Inspector App)
        I->>B: issues.labeled: rework (two rounds at most)
    else a maintainer requests changes
        M->>I: review: request changes
        I->>R: pull_request_review
        R->>I: rework (GITHUB_TOKEN)
        R->>B: workflow_dispatch: issue, review URL
    else no rework needed
        N->>I: review, inspected (Inspector App)
        I->>J: issues.labeled: inspected
    end

    J-->>CI: wait for checks on the head commit
    alt merge ruling, and the scripted veto allows it
        J->>I: merge (Judge App)
    else merge ruling, held by the veto
        J->>I: ruling comment, human-merge
    else rework ruling
        J->>I: rework
        I->>B: issues.labeled: rework
    else human ruling
        J->>I: question, needs-human
    end
```

| Role | Started by | The event exists because | Also started by |
|---|---|---|---|
| Planner | `issues.opened`, or `needs-triage` added | A person opened or relabeled the issue | The reconciler, through `workflow_dispatch` |
| Builder | `ready` or `rework` added | A maintainer set `ready`; a maintainer, the Inspector App or the Judge App set `rework` | The reconciler, through `workflow_dispatch`, when a slot frees under `builder.max_in_flight` ([0028](../decisions/0028-build-limit.md)); manual dispatch; the review relay, through `workflow_dispatch` |
| Review relay | `pull_request_review` submitted, "Request changes" on a `hive/issue-N` branch | A maintainer reviewed a Builder pull request ([0025](../decisions/0025-review-relay.md)) | — |
| Inspector | `in-review` added | The Builder App set it. Events an App causes start workflows; events `GITHUB_TOKEN` causes don't ([0006](../decisions/0006-app-identity-for-act-jobs.md)) | Manual dispatch |
| Judge | `inspected` added | The Inspector App set it | Manual dispatch |
| Reconciler | A schedule | — | Manual dispatch (a dry run by default) |
| Explorer | A schedule | — | Manual dispatch |
| Product owner | A schedule | — | Manual dispatch |

The relay's own `rework` is set with `GITHUB_TOKEN`, so it wakes
nothing; the relay dispatches the Builder itself, and the Builder's gate
reads the named review back before that `rework` counts.

The reconciler dispatches the Planner, and the Builder for a `ready`
issue that waited for a build slot. A missed `in-review` or `inspected`
event is recovered by dispatching that role's caller by hand.

Every gate re-reads the issue before going on, so a duplicate or late
event does nothing ([0005](../decisions/0005-level-triggered.md)).

The Explorer starts from no issue. Its reusable workflow has no trigger of
its own: the caller holds the schedule
([setup](../../USAGE.md#10-optional-add-the-explorer)). The Explorer App
opens each recommendation as an issue. The Planner's gate defers that
`issues.opened` event, because a bot caused it, and the reconciler
dispatches the Planner on its next sweep
([pre-screen](pre-screen.md#bot-events)).

The Product owner starts the same way: its caller holds the schedule
([setup](../../USAGE.md#11-optional-add-the-product-owner)). It opens no
issue. Its comment on the standing issue is posted with `GITHUB_TOKEN`,
so it wakes nothing.

### A pull request with no issue

A pull request a person opened has no issue and no label to wake anyone.
In a repository that sets `review.human_prs`, a maintainer dispatches the
Inspector's caller with the pull request's number
([0017](../decisions/0017-human-pr-review.md),
[how to](../../USAGE.md#review-a-pull-request-on-request)).

```mermaid
sequenceDiagram
    autonumber
    actor M as Maintainer
    participant PR as Pull request
    participant N as Inspector

    M->>N: workflow_dispatch: pr
    Note over N: gate: opted in, open, same repository, not the Builder's, head not yet reviewed
    N->>PR: comment review, human-merge if the paths match (Inspector App)
    Note over N,PR: No issue label changes, so nothing wakes. A person merges.
```

The jobs, credentials and model are the Inspector's usual ones. Three
things differ: the pull request's title and body stand in for the issue
as the claim to check; the review is always a comment; and the
Inspector's overlay under `.github/hive/` is taken from the default
branch, not from the pull request's head. So are its memory files, in
every mode ([what the reviewers can read](#what-the-reviewers-can-read)).

### A dependency bump

The same dispatch on a Dependabot pull request takes the bump lens, in a
repository that sets `review.dependency_bumps`
([0029](../decisions/0029-dependency-bump-review.md),
[how to](../../USAGE.md#review-a-dependency-bump)). The gate chooses it
from the pull request's author, which GitHub sets.

```mermaid
sequenceDiagram
    autonumber
    actor M as Maintainer
    participant PR as Pull request
    participant N as Inspector

    M->>N: workflow_dispatch: pr
    Note over N: gate: author is Dependabot, opted in, open, same repository, not only a hive bump
    Note over N: think: a script fetches release notes and the compare between pins; the model reads them
    N->>PR: check run on the head commit: success (looks safe) or action required (needs a person) (Inspector App)
    N->>PR: human-merge if the paths match (Inspector App, issues API)
    Note over N,PR: The App token has checks: write and pull-requests: read, so it can't comment, approve or merge (0032). A person merges.
```

Scripted holds in the act job turn "safe" into "needs a person" when the
upstream fetch failed, a changed line is not an action pin, or the review
cites nothing it read for a bumped action.

## Label states

```mermaid
stateDiagram-v2
    [*] --> needs_triage: reconciler, missed event
    [*] --> triaged: Planner
    needs_triage --> triaged: Planner
    triaged --> ready: maintainer
    ready --> in_progress: Builder claim
    in_progress --> in_review: Builder act
    in_review --> rework: Inspector, a maintainer, or the review relay
    in_review --> inspected: Inspector
    rework --> in_progress: Builder claim, rounds 1 and 2
    rework --> needs_human: Builder claim, round 3
    inspected --> rework: Judge, or the review relay
    inspected --> needs_human: Judge
    inspected --> [*]: Judge merges, or a maintainer does
    needs_human --> needs_triage: maintainer, retry
```

Any state can also move to `needs-human` (a hold, a rejection or a
failure), and `agent-stop` halts every role in any state. The full table
is in the [overview](overview.md#transitions).

## Credentials

A run uses two kinds of credential, and they never meet in one job: the
job that talks to Claude can't write to GitHub, and the job that writes
to GitHub runs no AI ([0002](../decisions/0002-think-act.md)).

### Claude: workload identity federation

No API key is stored. Each think job trades its GitHub identity for a
short-lived Claude token
([0003](../decisions/0003-workload-identity-federation.md),
[setup guide](../guides/workload-identity-federation.md)).

```mermaid
sequenceDiagram
    participant T as Think job
    participant G as GitHub OIDC
    participant A as Claude platform
    participant C as Claude API

    T->>G: request an identity token (id-token: write)
    G-->>T: signed token: repository, ref, event, job_workflow_ref
    T->>A: exchange it, naming the rule and service account
    A->>A: check the claims against the federation rule
    A-->>T: token for the hive workspace, 10 minutes
    T->>C: run the role's session
```

The rule only passes a listed repository, on the default branch, on an
`issues`, `workflow_dispatch` or `schedule` event, from a job inside one
of hive's reusable workflows. `schedule` is there for the Explorer and
the Product owner. Anything else gets no token
([0007](../decisions/0007-shared-federation-rule.md)). The workspace's
spend limit is the ceiling on cost.

The Builder differs because its session has Bash. The runner makes the
exchange and writes the token to a file, and re-exchanges every four
minutes. Only the credential proxy's container mounts that file. The
session's container holds no token of any kind and no way to request
one: it sends its Claude API calls to that proxy, which adds the token
and forwards the Messages API alone, and it has no other route out
([0011](../decisions/0011-builder-container-and-handoff.md),
[0033](../decisions/0033-builder-credential-proxy.md)).

### GitHub: a job token to read, an App token to write

```mermaid
sequenceDiagram
    participant Act as Act job (no AI)
    participant E as Environment (default branch only)
    participant GH as GitHub

    Act->>E: read the role's App ID and private key
    Note over Act,E: The caller passes the secrets by name
    Act->>GH: mint an installation token: one repository, named permissions
    GH-->>Act: token, expires with the job
    Act->>GH: validated action: push, review, label, or merge
```

Gate and think jobs use the workflow's `GITHUB_TOKEN`, read-only. The
Planner's act job uses it too, with `issues: write`, since nothing needs
to wake after it. The Product owner's act job does the same, since
nothing needs to wake after its comment. From the Builder on, each act
job mints a token for its own App. The Explorer's act job does too, so
that the issues it opens start the Planner's workflow.

## Identities

| Role | Job | AI | GitHub credential | Can write | Claude |
|---|---|---|---|---|---|
| Planner | gate | no | `GITHUB_TOKEN` | nothing | — |
| | think | yes | `GITHUB_TOKEN` | nothing | federation |
| | act | no | `GITHUB_TOKEN` | issues | — |
| Builder | gate | no | `GITHUB_TOKEN` | nothing | — |
| | claim | no | `GITHUB_TOKEN` | issues (the label swap) | — |
| | think | yes, in a container | none inside the container | nothing | federation, exchanged on the runner |
| | act | no | Builder App, `hive-builder` environment | contents, pull requests, issues | — |
| Inspector | gate | no | `GITHUB_TOKEN` | nothing | — |
| | think | yes | `GITHUB_TOKEN` | nothing | federation |
| | act | no | Inspector App, `hive-inspector` environment | pull requests, issues; on a dependency bump, issues only ([0029](../decisions/0029-dependency-bump-review.md)) | — |
| Judge | gate | no | `GITHUB_TOKEN`, with `checks: read` | nothing | — |
| | think | yes | `GITHUB_TOKEN` | nothing | federation |
| | act | no | Judge App, `hive-judge` environment | contents (the merge), pull requests, issues | — |
| Explorer | gate | no | `GITHUB_TOKEN` | nothing | — |
| | think | yes | `GITHUB_TOKEN` | nothing | federation |
| | act | no | Explorer App, `hive-explorer` environment | issues (opening them, with `source:explorer`) | — |
| Product owner | gate | no | `GITHUB_TOKEN` | nothing | — |
| | think | yes | `GITHUB_TOKEN` | nothing | federation |
| | act | no | `GITHUB_TOKEN` | issues (the ranking comment on the standing issue) | — |
| Reconciler | sweep | no | `GITHUB_TOKEN` | issues, and dispatching the Planner and the Builder | — |
| Review relay | relay | no | `GITHUB_TOKEN` | issues (`rework`), and dispatching the Builder | — |

Each App is separate, so branch rules can tell the roles apart: a review
the Builder needs can't come from the Builder, and only the Judge App
merges. None of them belongs in a ruleset's bypass list. The Builder App
has no Workflows permission, so GitHub refuses any push of its that
changes a workflow. App act jobs also hold `GITHUB_TOKEN` with
`issues: write`, used only to report a failure that happens before the
App token exists. The Explorer's act job is the exception: its
`GITHUB_TOKEN` only reads (`contents` and `issues`), and its App token
holds `issues: write` on the one repository and no other permission. A
failed Explorer run labels nothing; the run fails.

Dry runs replace the act job with a read-only `preview` job that prints
what would have happened.

## Whose word counts

Authority comes from a verified identity, never from text
([0001](../decisions/0001-zero-trust.md)). These are the identity checks,
and where they run:

| Signal | Counts when it comes from | Checked by |
|---|---|---|
| `ready` | An account with write access that isn't a bot, per the issue timeline | Builder gate |
| `rework` | An account with write access, or the App the policy file names in `apps.inspector` or `apps.judge`; or anyone, when the run names a review the gate reads back as a write-access account's "Request changes" on this issue's open `hive/issue-N` pull request ([0025](../decisions/0025-review-relay.md)) | Builder gate |
| A review that starts a rework | A `User` account with write access, "Request changes", on an open same-repository `hive/issue-N` pull request whose issue is in `in-review` or `inspected` | Review relay |
| Any state label | An account with triage access or above, `github-actions[bot]`, or an App the policy file names under `[apps]`. Otherwise the issue is flagged `needs-human` | Reconciler |
| `needs-triage` as a retry | A person with triage access; that run skips the pre-screen | Planner gate |
| The review the Judge weighs | The App the policy file names in `apps.inspector` | Judge gate |
| A pull request is a dependency bump | The Dependabot App as its author, as GitHub reports it | Inspector gate |
| An issue event that starts the Planner's AI | A person, or `github-actions[bot]`. A run that another bot's event started defers to the reconciler ([pre-screen](pre-screen.md#bot-events)) | Planner gate |
| A recommendation that becomes an issue | The Explorer's act script, after its checks ([below](#the-explorers-issues)). The model's output opens nothing by itself | Explorer act job |
| A ranking that becomes a comment | The Product owner's act script, after its checks ([below](#the-product-owners-ranking)). The model's output posts nothing by itself | Product owner act job |
| A merge | The Judge App, after the scripted veto, under the repository's own branch rules | Judge act job and GitHub |
| A comment on the issue, for the Builder, the Inspector and the Judge | One written, and last edited, before a person with write access last added `ready` or `rework`, and not hidden since. Later ones are left out, whoever wrote them ([0034](../decisions/0034-read-what-was-approved.md)) | Each role's context step |
| A review or comment on the pull request, for a rework | The App the policy file names in `apps.inspector` or `apps.judge`; the review a maintainer's request named; or anything that stood there when a person added `rework` | Builder context step |
| A title or body changed after that approval | Nothing: the Builder's gate moves the issue to `needs-human`, a context step fails, and a merge ruling is held for a person | Builder gate, each role's context step, Judge act job |
| A federation token | A listed repository, default branch, allowed event, hive workflow | The federation rule |

Two things follow that are easy to miss:

- **The policy file is part of the control surface.** Naming an App under
  `[apps]` lets it move work forward. Change the file the way you would
  change a ruleset.
- **A maintainer's own tools are the maintainer.** If a local agent or
  script uses a maintainer's GitHub login, its `ready` or merge is that
  maintainer's, as far as GitHub and hive can tell. hive's Apps can never
  pass the "account with write access that isn't a bot" check; what a
  maintainer's own tools may do is decided by that maintainer's local
  permissions, not by hive.

### The Explorer's issues

The Explorer is the only role that opens issues
([0031](../decisions/0031-explorer-recommends-improvements.md)). Its model
proposes recommendations as structured output and holds no write token.
These checks are scripted:

- **Gate.** The run skips when `hive-stop` or `hive-stop:explorer` exists,
  or when 3 or more open issues carry `source:explorer`. The act job
  checks both again before it writes.
- **Validate.** The act script rejects the whole proposal if any field
  fails: an unknown kind, a file that isn't a relative path, text with an
  at sign, or text the pre-screen's content checks would hold. A rejection
  opens nothing and fails the run.
- **De-duplicate.** It drops a recommendation with the same normalized
  title, or the same file and kind, as an open issue, an issue closed as
  not planned, or one kept earlier in the run.
- **Cap.** It opens the first 3 that remain and drops the rest.

The script writes each issue from a fixed template and sets one label,
`source:explorer`. That label grants nothing: it is not a state label,
and the script sets no state label. The Planner triages the issue like
any other, and only a maintainer sets `ready`.

Two limits to know:

- The think job sets no `allowed_bots`. A run whose actor is a bot fails
  at the think job until a hive release allows that bot. The actor is
  normally the person who set the schedule or started the run.
- On the reconciler's dispatch, the pre-screen's author checks still run
  against the Explorer App; it has no exemption. One check holds an
  author's issue after more than 3 in 24 hours, so the caller's schedule
  keeps runs more than 24 hours apart.

### The Product owner's ranking

The Product owner ranks the `triaged` issues and proposes the order in one
comment on a standing issue; it never sets `ready`
([0030](../decisions/0030-product-owner.md)). Its model returns the
ranking as structured output and holds no write token. These checks are
scripted:

- **Gate.** The run skips when `hive-stop` or `hive-stop:product-owner`
  exists, when the policy file names no standing issue, when that issue
  is closed or has `agent-stop`, or when no issue is there to rank. A
  number that names no issue fails the run.
- **Re-check.** The act script reads the stop switch and the standing
  issue again before it writes, and skips on the same conditions.
- **Validate.** It checks the ranking against issues it fetches itself,
  not the ones the model saw. Each entry must name an open issue that is
  `triaged` and in no other state, and is not the standing issue, once
  only. Text with an @-mention, a link, HTML or a line break is refused.
  Any failure rejects the whole ranking: nothing is posted and the run
  fails.
- **Order.** Labels set the order: `value:`, then `effort:`, with blocked
  issues last. The model's order only breaks ties. An issue the model
  left out is still listed.
- **Compare.** A ranking that lists the same issues in the same order as
  the role's last comment posts nothing.

The one write is that comment, built from a fixed frame
([posts](posts.md#product-owner-posts)). The script sets no label and
touches no other issue. The reconciler skips the standing issue.

As with the Explorer, the think job sets no `allowed_bots`, so a run
whose actor is a bot fails there.

## Models

| Role | Model | Why this one | Tools | Turn limit | Job timeout |
|---|---|---|---|---|---|
| Planner | `claude-sonnet-5-5` | — | Read, Glob, Grep | 15 | 10 min |
| Builder | `claude-sonnet-5-6` | — | Read, Glob, Grep, Edit, Write, Bash, Agent, Skill | 60 (`max-turns`) | 45 min |
| Inspector | `claude-opus-5-5` | Different from the Builder's, so the review doesn't share its blind spots ([0013](../decisions/0013-inspector.md)) | Read, Glob, Grep | 30 | 20 min |
| Explorer | `claude-sonnet-5-5` | — | Read, Glob, Grep | 30 | 20 min |
| Product owner | `claude-sonnet-5-5` | — | Read, Glob, Grep | 30 | 20 min |
| Judge | `claude-fable-5-2` | Different from both, so an automatic merge needs two independent models to agree ([0015](../decisions/0015-judge-rules-on-merge.md)) | Read, Glob, Grep | 30 | 20 min |

The reconciler, the pre-screen and every gate and act job use no model.

Models are set in hive's workflows, not by the caller, so a model change
is a hive release and reaches a repository only when it moves its pin.
The Claude Code version is pinned the same way. If the Builder's model
changes, check that the Inspector's and the Judge's still differ from it
and from each other.

## The Builder's pins

The Claude Code version, mise, the egress proxy's image, gitleaks and the
plugins commit are bumped by the pins workflow (`pins.yml`), and the
container's base image by Dependabot. The pins workflow runs weekly on a
schedule or by `workflow_dispatch`, uses no AI, and opens one pull request
per pin as hive-steward, with `contents`, `pull-requests` and `workflows`
write (a bump to `builder.yml` changes a workflow). It never merges; a
person does. The model is not among them
([0026](../decisions/0026-builder-pins-update-path.md),
[CONTRIBUTING](../../CONTRIBUTING.md#the-builders-pins)).

## Releases

Release Please runs on pushes to `main` as hive-steward, with `contents`
and `pull-requests` write and no AI
([0009](../decisions/0009-steward-creates-release-tags.md)).

## What the Planner reads

The Planner gets the issue and the repository's labels and open issues in
a context file, the overlay, and a checkout of the repository. It also
reads the "Acceptance Criteria" section of the maintainer's issue
standard, from `cacack/claude-code-plugins` at the commit in
`.github/plugins.sha`, the same pin as the Builder's review plugins. It
reads the standard as a file, so its tools stay Read, Glob and Grep, with
no Skill tool ([0020](../decisions/0020-shared-skills.md)).

## What the reviewers can read

The Inspector and the Judge get the issue, the Builder's claims, the diff
and a checkout of the pull request's head. They read; they never run code.

Before the model starts, in every mode, every `CLAUDE.md`,
`CLAUDE.local.md` and `AGENTS.md` in the head is removed, in any case and
at any depth, and the default branch's copies are written back in their
place (`scripts/hive_memory.py`). Claude Code loads those names as
guidance on its own, so the head's copies would let a change steer its
own review; the default branch's are the repository's settled guidance,
on the same footing as the overlay. A copy that imports another file
(`@path`) is not written back, because Claude Code would read the
imported file from the head; a repository that relies on imports gives
its reviewers guidance through the overlay instead. A copy is never
written through a link or onto a file the head put in its way, and if
the default branch can't be read the review goes on without them. The diff file still shows
what the pull request changed in them, and the charters say to look
there. If Claude Code starts loading another name, it joins the list in
that script.

A change often calls a library, and without the library's source a
reviewer can only guess at its API. When the policy file sets
`review.dependency_lockfile` (Python with uv today), a script in the think job
fetches that source before the model starts:

- the lockfile is read from the default branch, never the pull request,
  so a change can't choose what gets downloaded;
- only wheels from PyPI's file host are fetched, each checked against the
  lockfile's hash, then unpacked. Source distributions are skipped,
  because building one runs its code. Nothing is installed or executed;
- the `.hive-context/` folder is emptied first, so nothing a pull request
  committed there passes for library source;
- any `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `.mcp.json` or
  `.claude` inside a package is removed, in any case and even when the
  fetch failed partway, so package files stay data and can't configure
  the session.

The step is best effort: if it fails, the review goes on without it. The
Builder doesn't use this; its container installs dependencies with the
repository's own `setup` task before the model starts.

## Autonomy is the repository's setting

hive doesn't decide how much a repository lets it do. The repository sets
that, per kind of action, in its policy file, `.github/hive/hive.toml`
([schema](../../USAGE.md#the-policy-file),
[0016](../decisions/0016-policy-file.md)):

| Policy key | What it controls |
|---|---|
| `merge.ordinary` (Judge, default `"human"`) | Whether a merge ruling on ordinary code merges, or waits for a person |
| `merge.human_merge_paths` (Inspector) | Paths whose changes only a person merges, whatever the Judge rules ([0014](../decisions/0014-human-merge-paths.md)) |
| `builder.protected_paths` (Builder) | Paths the Builder may never push at all |
| `builder.max_in_flight` (Builder, Reconciler) | How many issues may be between claim and merge at once ([0028](../decisions/0028-build-limit.md)) |
| `product_owner.standing_issue` (Product owner, Reconciler) | The issue the Product owner posts its ranking on. Left out, the role posts nothing ([0030](../decisions/0030-product-owner.md)) |

The file is read from the default branch only, so a pull request can't
change the rules it is judged by.

A useful rule for raising a level: turn it up only once the control that
makes it safe exists. For example, allow automatic merges after CI
enforces a coverage floor, and take a path off `merge.human_merge_paths` after
CI exercises it against the real thing instead of a mock. Whatever the
settings, hive never merges past a failing required check, and it never
changes its own caller workflows.
