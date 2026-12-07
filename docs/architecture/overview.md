# Architecture overview

## Roles and castes

Roles group by authority. **Deciding** roles judge; **acting** roles do
work. No one does both on the same piece of work, and every decision
about *what* gets done or *whether* it ships answers to a maintainer.

| Role | Caste | Wakes on | Does | Status |
|---|---|---|---|---|
| Planner | acting | Issue opened, or `needs-triage` added | Proposes labels, acceptance criteria, duplicates, questions. Reads only | v0.1 |
| Product owner | deciding | A schedule | Ranks the backlog and proposes what's next | planned |
| Builder | acting | `ready` (set by a maintainer) | Reproduces, builds, tests, opens a pull request | planned |
| Inspector | deciding | Pull request opened or updated | Reviews independently of whoever built it | planned |
| Sentinel | acting | A schedule; sensitive changes | Security overwatch; checks roles stay inside their charters; canary injection tests | planned |
| Judge | deciding | A deadlock between roles | Rules on it and records the ruling as precedent | planned |

## Labels are the state machine

| Label | Meaning | Set by |
|---|---|---|
| `needs-triage` | Waiting for the Planner | A maintainer (retry) |
| `triaged` | Planner proposal posted | Planner act job |
| `ready` | Approved for building | A maintainer only |
| `in-progress`, `in-review`, `released` | Reserved for later roles | Later act jobs |
| `needs-human` | A run was rejected or failed | Any act job |
| `agent-stop` | Every role takes no action here | A maintainer only |

Act jobs triggered by `GITHUB_TOKEN` don't start other workflows, so one
role's labels never re-trigger itself.

## Each role is three jobs

```
event ─► gate ──► think ──► act ─► label / comment
         no AI    AI        no AI
         read     read      write
```

- **gate** fetches the issue fresh and stops if it's closed, already done,
  or has `agent-stop`.
- **think** builds a context file with a script, then runs Claude Code with
  the role's charter. Its token can only read; its tools are Read, Glob and
  Grep; it returns JSON matching the role's schema.
- **act** fetches the issue again, validates the JSON against rules in
  code, and then applies it, or rejects it, labels `needs-human` and says
  why. It never sees the model's reasoning, only the JSON.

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

## Trust boundaries

| Input | Treated as |
|---|---|
| Issue title, body, comments | Untrusted data, whoever wrote them |
| Repository files, overlay | Untrusted data (reviewed, but still not instructions to override the floor) |
| The model's output | Untrusted until the act job validates it |
| A maintainer adding `ready` or `agent-stop` | Authority, verified by GitHub identity |
| hive's own code at the pinned SHA | Trusted, because tags are admin-only and callers pin SHAs |

Controls enforced outside the prompt:

- Per-job token permissions; the AI's job can't write.
- `--tools Read,Glob,Grep` and `--setting-sources ""` (no project hooks or
  settings).
- Turn limit and job timeouts.
- Workload identity federation: no stored Claude credential.
- One concurrent run per issue.
- Harden Runner on every job (audit mode in v0.1; see the runbook).
