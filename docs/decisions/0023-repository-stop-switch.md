# 0023: A repository label stops the hive on a whole repository

Status: accepted, 2026-12-14. Answers cacack/hive#132.

## Context

`agent-stop` stops the hive on one issue. Stopping it on a whole
repository meant disabling each caller workflow by hand, or removing the
repository from the federation rule in the Claude Console. A workflow left
out kept running, and a run already past its gate still wrote. The
federation rule stops think jobs, not the scripts around them, and lives
outside GitHub.

A stop switch has to be set in one step with no commit, be read by every
gate, and be read again by every act job just before it writes, so that a
run that started before the switch was set still writes nothing.

## Decision

**The switch is a repository label.**

- `hive-stop` stops every role.
- `hive-stop:ROLE` stops one role: `planner`, `builder`, `inspector`,
  `judge` or `reconciler`. A role name hive doesn't know stops every
  role, so a misspelled switch never leaves the hive running.
- Case doesn't matter, as it doesn't to GitHub: `Hive-Stop` is the
  switch too.
- The label's existence is the switch. It is never applied to an issue;
  it only needs to exist in the repository.

Every gate checks it first; the Builder's claim job, which writes labels
before the think job, and every act job check it again before writing;
and the reconciler checks it before a sweep. A stopped run writes nothing,
not even a label, and prints a run record whose reason names the label.
One function, `halt_reason` in `scripts/hive_planner.py`, decides; each
role calls it through `fetch_halt`.

Creating or deleting a repository label needs write access, the same
access that disables a workflow. Triage access can apply a label to an
issue but can't create or delete one.

### Not a policy key

The policy file is read from the default branch
([0016](0016-policy-file.md)), so changing it takes a commit and, under
branch protection, a pull request and a merge. That is too slow to stop
something going wrong, and the Planner doesn't read the policy file.

### Not an Actions variable

The issue proposed a repository variable such as `HIVE_STOP`. A probe on
2026-12-14, a workflow in a throwaway repository calling a reusable
workflow in hive, showed:

- a called workflow's `vars` are the caller repository's, so a gate could
  read the switch;
- `vars` is fixed when the run starts: a later job in the same run still
  saw the old value after the variable changed;
- `GITHUB_TOKEN` cannot read a variable through the API: it got
  `403 Resource not accessible by integration`.

So an act job could never see a switch set after its run began. Every job
can already list labels with the token it holds, and sees the current
labels, whenever it reads them.

## Consequences

- Stopping a repository is `gh label create hive-stop`, and resuming is
  `gh label delete hive-stop`. Neither needs a commit or anything outside
  GitHub.
- A think job already running when the switch is set runs to the end;
  only its write is stopped. Cancelling it is a separate step. The
  Planner's think job is the exception: it builds its context with the
  gate's own command, so it ends at that step and the run shows red,
  though its act job still writes nothing.
- A run that can't read the switch fails, as any failed API call does.
  The failure report that follows may still add `needs-human` and post,
  so a broken read leans toward a person looking, not toward silence.
- A run stopped in its act job leaves labels as they were. An issue the
  Builder had claimed stays `in-progress`, so after resuming, a person
  re-adds `ready` (see the runbook).
- `hive-stop` labels are state labels to the Planner: it never sees them
  in its context or proposes them.
- Each gate and act job makes one more API call to read the switch.
