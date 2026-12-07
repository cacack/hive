# 0005: Labels hold the state; events are only hints

Status: accepted, 2026-12-07

## Context

Roles wake on GitHub events, but GitHub doesn't guarantee a workflow runs
for every event. Runs are missed during outages and rate limiting; a
concurrency group keeps only one pending run and cancels older ones; a
role can fail halfway. If events were the only trigger, issues would get
stuck without anyone noticing.

Labels have their own limits. Adding one and removing another are
separate API calls, so two actors can leave an issue in a combination no
role expects. A label also carries no data: no attempt count, no reason,
no record of who set it.

## Decision

The design is level-triggered:

- **Labels are the state.** A role decides what to do from the issue's
  current labels, fetched fresh, never from the event that woke it.
- **Every role is idempotent.** Running twice on the same state does
  nothing the second time.
- **A reconciler** (planned for v0.2) runs on a schedule. It is a script,
  with no AI. It sweeps open issues, dispatches any role whose work is due,
  and flags anything stuck or invalid with `needs-human`.
- **A transition table in code** says which actor may move an issue from
  one label to the next. Act jobs and the reconciler enforce it. An issue
  with conflicting state labels isn't guessed at: `agent-stop` wins, then
  `needs-human`; otherwise it is flagged `needs-human`.
- **Data that labels can't hold** lives as JSON in the role's marker
  comment. Who set a label comes from the issue's timeline, which records
  the actor.

## Consequences

- A missed event only delays work until the next sweep.
- Callers must accept `workflow_dispatch` with an issue number, so the
  reconciler can start a role. `GITHUB_TOKEN` can trigger
  `workflow_dispatch`, so the reconciler needs no extra credential.
- The reconciler backfills existing issues when a repository adopts a role.
- Before a role acts on a label that grants authority (`ready`), it checks
  the timeline: the actor must have write access and must not be a bot.
- The transition table is one more thing to keep in sync with the
  architecture overview, which documents it.
