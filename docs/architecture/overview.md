# Architecture overview

## Roles and castes

Roles group by authority. **Deciding** roles judge; **acting** roles do
work. No one does both on the same piece of work, and every decision
about *what* gets done or *whether* it ships answers to a maintainer.

| Role | Caste | Wakes on | Does | Status |
|---|---|---|---|---|
| Planner | acting | Issue opened, or `needs-triage` added | Proposes labels, acceptance criteria, duplicates, questions. Reads only | v0.1 |
| Product owner | deciding | A schedule | Ranks the backlog and proposes what's next as one comment on a standing issue; never sets `ready` ([0030](../decisions/0030-product-owner.md)) | v0.5 |
| Builder | acting | `ready` (set by a maintainer) | Builds, tests and reviews once in a container; a script checks the patch and opens a pull request ([0011](../decisions/0011-builder-container-and-handoff.md)) | v0.3 |
| Inspector | deciding | A Builder pull request reaches `in-review` | Reviews independently, read-only, on a different model; posts the review as its own App ([0013](../decisions/0013-inspector.md)) | v0.4 |
| Sentinel | acting | A schedule; sensitive changes | Security overwatch; checks roles stay inside their charters; canary injection tests | planned |
| Judge | deciding | A Builder pull request reaches `inspected` | Rules merge, rework or human on a third model; scripts keep a veto it can't override ([0015](../decisions/0015-judge-rules-on-merge.md)) | v0.5 |
| Explorer | acting | A schedule | Recommends tests the repository lacks, as issues labeled `source:explorer`, at most 3 per run; a script checks each one and opens it ([0031](../decisions/0031-explorer-recommends-improvements.md)) | v0.5 |

The Explorer recommends test improvements today. Documentation
improvements, then scouting for upstream changes and ideas, are planned.

Two more roles are designed and not built. An **Oracle** (deciding) answers whether a proposal
serves the maintainer's stated goals; it never adds to them. A
**Chronicler** (acting) reads the [run records](#run-records) and proposes
changes to charters, overlays and thresholds, which a maintainer approves.

[flows.md](flows.md) follows one issue through the roles, with the
credential and model used at each step.

## Labels are the state machine

| Label | Meaning | Set by |
|---|---|---|
| `needs-triage` | Waiting for the Planner | A maintainer (retry), or the reconciler |
| `triaged` | Planner proposal posted | Planner act job |
| `ready` | Approved for building | A maintainer only |
| `in-progress`, `in-review` | Building, and pull request open | Builder claim and act jobs |
| `rework` | The Builder should address its pull request's review | A maintainer, a trusted reviewer App, or the review relay |
| `inspected` | Reviewed; the Judge rules next | Inspector act job |
| `released` | Reserved for a later role | A later act job |
| `needs-human` | A run was held, rejected or failed | Any act job, or the reconciler |
| `agent-stop` | Every role takes no action here | A maintainer only |
| `hive-stop`, `hive-stop:ROLE` | A repository label, never on an issue: every role, or the one named, takes no action in this repository ([0023](../decisions/0023-repository-stop-switch.md)) | An account with write access |

### Transitions

| From | To | Who may move it | Checked |
|---|---|---|---|
| (none) | `needs-triage` | The reconciler, for an issue whose event was missed | v0.2 |
| (none) or `needs-triage` | `triaged` | Planner act job | v0.1 |
| `triaged` | `ready` | A maintainer (write access, not a bot) | v0.3, by the Builder's gate |
| `ready` | `in-progress` | Builder claim job, after its gate checks who set `ready`; it removes `triaged` too, so one state label remains | v0.3 |
| `in-progress` | `in-review` | Builder act job, when it opens or updates a pull request | v0.3 |
| `in-review` | `rework` | A maintainer, or the Inspector act job on blocking or major findings ([0012](../decisions/0012-rework-is-an-issue-state.md)) | v0.4 |
| `in-review` or `inspected` | `rework` | The review relay, on a maintainer's "Request changes" review ([0025](../decisions/0025-review-relay.md)) | the next release |
| `rework` | `in-progress` | Builder claim job, within two rounds; it removes any `triaged` left from before | v0.4 |
| `rework` | `needs-human` | Builder claim job, on a third round | v0.4 |
| `in-review` | `inspected` | Inspector act job, when it doesn't ask for a rework | v0.5 |
| `inspected` | `rework` | Judge act job, on a rework ruling | v0.5 |
| `inspected` | `needs-human` | Judge act job, on a human ruling | v0.5 |
| `inspected` | (merged) | Judge act job, on a merge ruling the scripted checks allow | v0.5 |
| `in-review` | `released` | Release act job | planned |
| any | `needs-human` | Any act job (including a pre-screen hold), or the reconciler | v0.1 |
| `needs-triage` | `needs-human` | The reconciler, when the Planner hasn't finished in time | v0.2 |
| `needs-human` | `needs-triage` | A maintainer (retry) | v0.1 |

An issue holds one state label at a time. If it holds conflicting ones,
`agent-stop` wins, then `needs-human`; any other conflict is flagged
`needs-human` rather than guessed at.

### Events are hints

Labels are the state; an event only says "look now"
([0005](../decisions/0005-level-triggered.md)). Each role re-reads the
issue and is idempotent, so a duplicate run does nothing. A scheduled
reconciler (a script, no AI) sweeps open issues, dispatches roles
whose work is due, and flags stuck or invalid issues, so a missed event
only delays work. The design is in [reconciler.md](reconciler.md).

Events caused by `GITHUB_TOKEN` don't start other workflows, so the
Planner's labels never re-trigger it. From the Builder onward, act jobs use
a GitHub App token so their pull requests run CI and their labels wake the
next role ([0006](../decisions/0006-app-identity-for-act-jobs.md)).

## Each role is three jobs

```
event ─► gate ──► think ──► act ─► label / comment
         no AI    AI        no AI
         read     read      write
```

- **gate** fetches the issue fresh and stops if it's closed, already done,
  or has `agent-stop`. Then the [pre-screen](pre-screen.md) holds it for a
  maintainer on mechanical signs of abuse, or defers it when too many
  issues opened this hour.
- **think** builds a context file with a script, then runs Claude Code with
  the role's charter. Its token can only read; its tools are Read, Glob and
  Grep; it returns JSON matching the role's schema.
- **act** fetches the issue again, validates the JSON against rules in
  code, and then applies it, or rejects it, labels `needs-human` and says
  why. It never sees the model's reasoning, only the JSON.

The Builder's think job differs: it needs Bash, so Claude runs inside a
container with no credentials at all, behind a proxy that adds the Claude
token to its API calls, and the runner writes the patch after it exits.
Its act job runs the PR preflight before pushing
([0011](../decisions/0011-builder-container-and-handoff.md),
[0033](../decisions/0033-builder-credential-proxy.md)).

## Where each layer of a role lives

1. **Charter** (`plugin/agents/<role>.md` in hive): the role's floor and
   task, the same in every repository.
2. **Overlay** (`.github/hive/<role>.md` in the consumer repository): local
   guidance. It can add, never loosen.
3. **The run:** the issue or pull request at hand.

The reusable workflow checks out hive at its own commit
(`job.workflow_sha`) and loads the charter from that checkout with
`--plugin-dir`, so one pinned SHA fixes the workflow, charter, schema and
validator together.

## Run records

Every role run (gate skip or deferral, or act) and every reconciler sweep
prints one line to its job log: `hive-record: ` followed by a JSON object.
It holds what the run decided and why, including the reconciler's skips and
the think job's cost, turns and duration; never issue text or the model's
transcript. When an act job fails before its normal record, its failure
step still prints one (`action: failed`) with the think job's cost, so no
spend goes unrecorded.
Labels and comments already live on the issue; records keep the rest, which
Actions deletes with the logs (at most 90 days for public repositories).

Common fields: `schema` (now 1), `kind` (`run`), `role`, `hive` (version),
`repo`, `run_id`, `run_attempt`, `at`. An Inspector record carries `issue`,
or `pr` and `verdict` in pull-request mode. A harvester that copies records out
reads them only from hive's own jobs (each role's `gate` and `act`, the
reconciler's `sweep`; never a think job, whose log the model could shape), and treats them as untrusted data like any other
input. Nothing in the hive reads a record back to decide anything: labels
stay the only state.

## Trust boundaries

| Input | Treated as |
|---|---|
| Issue title, body, comments | Untrusted data, whoever wrote them |
| Comments and reviews written after a person approved the work | Not read by the Builder, the Inspector or the Judge ([0034](../decisions/0034-read-what-was-approved.md)) |
| Repository files, overlay | Untrusted data (reviewed, but still not instructions to override the floor) |
| Dependency source fetched for a reviewer | Untrusted data: hash-checked against the default branch's lockfile, read, never run ([flows](flows.md#what-the-reviewers-can-read)) |
| The model's output | Untrusted until the act job validates it |
| A maintainer adding `ready` or `agent-stop` | Authority, verified by GitHub identity |
| hive's own code at the pinned SHA | Trusted, because callers pin SHAs and tags can't be moved ([0009](../decisions/0009-steward-creates-release-tags.md)) |

Controls enforced outside the prompt:

- Per-job token permissions; the AI's job can't write.
- `--tools Read,Glob,Grep` and `--setting-sources user` (none of the
  repository's Claude settings or hooks).
- `permissions.blockReadsOutsideWorkingDirectories` on every think job
  that runs `claude-code-action`: the file tools refuse paths outside the
  workspace, symlinks included. A test holds every such step to it.
- The model's output leaves a think job only through a screen
  (`hive_secrets.py`) that withholds it and fails the job if it holds a
  credential shape, so the act job's log, which echoes that output, never
  shows one. Every role's validator rejects the same shapes, from the same
  list. This is a backstop: it catches a credential pasted as it is, not
  one the model was talked into encoding.
- The reviewers replace the head's `CLAUDE.md`, `CLAUDE.local.md` and
  `AGENTS.md` with the default branch's copies before the model starts,
  in every mode; the list grows if Claude Code loads another name
  ([flows](flows.md#what-the-reviewers-can-read)).
- Turn limit and job timeouts.
- Workload identity federation: no stored Claude credential.
- One concurrent run per issue.
- The [pre-screen](pre-screen.md) and a rate limit on new issues, before
  any token is spent.
- Harden Runner on every job (block mode on the Builder's think job, audit
  mode elsewhere; see the runbook).
