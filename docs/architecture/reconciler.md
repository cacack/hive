# Reconciler

Status: v0.2. Implements the sweep in
[0005](../decisions/0005-level-triggered.md).

Events start roles, but GitHub drops events during outages, and a run can
stop halfway. The reconciler is a scheduled script that reads every open
issue's labels, works out what is due, and starts it. A missed event then
only delays work until the next sweep. No AI runs in it.

## What it does each sweep

For every open issue (pull requests excluded), in order of issue number:

| Issue state | Action |
|---|---|
| `agent-stop` | Nothing. |
| More than one state label | Flag `needs-human`: "conflicting state labels" ([transitions](overview.md#transitions)). |
| No state label, created before `since` | Nothing. Older issues are backfilled only when asked. |
| No state label, younger than the grace period | Nothing. The event-triggered run may still be in flight. |
| No state label, past the grace period | **Queue:** add `needs-triage`, then dispatch the Planner. |
| `needs-triage`, set less than `stuck-after` ago | **Dispatch** the Planner (again). |
| `needs-triage`, set `stuck-after` ago or longer | Flag `needs-human`: "waiting for the Planner since ...". Don't dispatch. |
| `ready`, with `builder-workflow` named and a slot free | **Build:** dispatch the Builder, oldest issue first, one per free slot; without `builder.max_in_flight` every slot is free ([0028](../decisions/0028-build-limit.md)). |
| `ready`, otherwise | Nothing. With no `builder-workflow`, the summary says so. |
| Any other state | Nothing. Later roles add rows here. |

"Set ... ago" is read from the issue timeline: the most recent
`labeled needs-triage` event.

### Who set the label

A state label counts only if whoever last added it has triage access or
higher, or is this repository's own Actions token. The timeline records
the actor. This matters mostly for issue templates: a template's
`labels:` are applied for whoever opens the issue, so a state label in a
template would arrive set by someone without triage access.

Before the table above, the reconciler checks each state label's actor:

| Label set by someone without triage access | Action |
|---|---|
| `needs-triage` | Treat the issue as having no state label. Queuing it is harmless; anyone can already cause a Planner run by opening an issue. |
| Any other state label | Flag `needs-human`: "state label set by someone without triage access". Don't dispatch. |

`agent-stop` and `needs-human` from anyone still stop work; a fake one
can only delay. Labels that grant authority (`ready`) need a stricter
check, write access and not a bot ([0005](../decisions/0005-level-triggered.md)),
which comes with the Builder.

Queuing with `needs-triage` makes the waiting visible as a label, and
its timestamp is what makes "stuck" decidable without storing anything.
The reconciler's token is `GITHUB_TOKEN`, so its own label doesn't
trigger the caller's `labeled` event; it dispatches explicitly instead.

## Limits

- **`max-dispatch`** (default 5): Planner runs started per sweep. Due
  issues past the cap wait for the next sweep, oldest first.
- **`builder.max_in_flight`** (policy file, default no limit): Builder
  runs started per sweep are the slots free under it: the limit less the
  open issues with `in-progress`, `rework`, `in-review` or `inspected`.
  This cap is the Builder's own; it doesn't share `max-dispatch`. The
  caller names its Builder workflow in `builder-workflow`; without one,
  nothing is dispatched, and an issue that waited keeps `ready` until a
  maintainer adds it again. Without a limit every slot is free.
- **Grace period** (default 30 minutes) before an unlabeled issue counts
  as missed.
- **`stuck-after`** (default 6 hours) before a queued issue is flagged
  instead of retried. If the schedule ran hourly that would be about five
  attempts; see the next item.
- **`since`** (required, a date): issues created before it are left
  alone. Set it to the day the repository adopted hive.
- **Backfill** is the same sweep with an earlier `since`, run by hand, so
  `max-dispatch` caps it too.
- **Schedules run late.** GitHub creates scheduled runs late under load,
  and drops some. One consumer's hourly schedule has run as rarely as
  every 12 hours, and a nightly job 8 to 13 hours late. The delay is in
  GitHub's scheduler, before any runner is involved, so a self-hosted
  runner wouldn't help. Nothing is lost: labels are the state, so a late
  sweep only delays work. A stuck run may get one retry before
  `stuck-after` flags it, not five. If a repository ever needs sweeps on
  time, start the reconciler from an outside clock through
  `workflow_dispatch`.

The Planner's own gate stays the last word. Dispatching an issue that has
just been planned costs one gate job and stops there.

### Where it sits among the other limits

No single limit is trusted to hold alone. From outermost in:

| Layer | Bounds | Status |
|---|---|---|
| Workspace spend limit (on a Claude Code seat, its usage limits) | Total model cost, whatever goes wrong | v0.1 |
| [Pre-screen](pre-screen.md) | Spends nothing on issues that look abusive | v0.2 |
| Event-path rate limit | Planner runs per repository per hour from newly opened issues, so a flood queues instead of running | v0.2 |
| `max-dispatch` | Planner runs the reconciler starts per sweep | v0.2 |
| `builder.max_in_flight` | Issues between claim and merge; the Builder's gate and claim, and the sweep's Builder dispatch | [0028](../decisions/0028-build-limit.md) |
| `stuck-after` | Retries per issue before a person is asked | v0.2 |
| Concurrency group | One Planner run per issue at a time | v0.1 |
| Gate | No run on stopped, closed or finished issues | v0.1 |
| Turn limit, job timeouts | One run's cost and length | v0.1 |

The reconciler is also what lets the event-path rate limit be strict: an
issue held back by it isn't lost, it waits for a sweep.

## Why this matters past the Planner

The aim is roles that run unattended and ask for a person only when they
need one. That needs two things from the plumbing: work that stalls gets
noticed without anyone watching, and the only way out of the loop is a
clear `needs-human` with a reason. The reconciler provides both, so later
roles reuse it by adding rows to the table, not by adding their own
retry logic.

## Dry run

`dry-run: true` reports what the sweep would do and changes nothing. A
repository's first sweep should be a dry run.

## Report

Every sweep writes a job summary: each issue it acted on, the action and
the reason, plus counts of skipped issues by reason. It comments only
when it flags `needs-human`, with a fixed message of its own, like the act
jobs do.

## Shape

- `scripts/hive_reconcile.py`, stdlib only, beside `hive_planner.py`. It
  reuses the state labels and the gate from there, so the two can't
  disagree about what "due" means.
- `.github/workflows/reconciler.yml`, reusable, one job, no AI. It checks
  out hive at its own commit, like the Planner.
- Permissions: `issues: write` (labels, flags), `actions: write` (dispatch
  the caller's Planner and Builder workflows), `contents: read`. No
  `id-token`.
- Actor checks read `GET /repos/{owner}/{repo}/collaborators/{user}/permission`,
  cached per actor for the sweep. To verify before building: that
  `GITHUB_TOKEN` may call it with these permissions.
- The caller adds a schedule:

  ```yaml
  on:
    schedule:
      - cron: "17 * * * *"
    workflow_dispatch:
      inputs:
        dry-run: { type: boolean, default: true }
        since: { type: string, required: false }
  ```

  and passes `planner-workflow: hive-planner.yml` and its `since` date.

## Tests

Unit tests run the decision function on fixture issues and timelines:
each row of the table above, the caps, the clock edges and conflicting
labels. The sweep itself is a thin loop around that function and `gh`.

## Not in v0.2

- Roles other than the Planner.
- Checking who set a label that grants authority (`ready`); that comes
  with the Builder.
- Closing or editing issues. The reconciler only adds `needs-triage` and
  `needs-human`, and comments when it flags.
