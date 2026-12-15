# The model: stigmergy and the beekeeper

The [overview](overview.md) describes the mechanics. This page gives the
idea behind them, which is also where the project's name comes from. With
it, most of the rules below can be predicted instead of memorized.

## Stigmergy: coordination through marks

No role talks to another, and none holds a plan. Each reads the state
left on the issue or pull request, does its one job, and leaves its own
mark for whoever reads next. Like bees responding to what is already in
the comb, the roles coordinate through the work itself.

The marks, and where each is implemented:

- **Labels are the state.** An issue's label says whose turn it is; the
  [label state machine](overview.md#labels-are-the-state-machine) lists
  every transition and who may make it.
- **Marker comments identify a role's own comment**, as a version tag
  and, for the Judge, the commit it ruled on
  ([0005](../decisions/0005-level-triggered.md)). Counts and who-set-what
  come from the issue's timeline, so editing a comment resets nothing.
- **Events are only hints.** A label event says "look now", and each role
  re-reads the issue and is idempotent
  ([events are hints](overview.md#events-are-hints)). Because the state
  lives in the marks, a duplicate event does nothing and a missed one
  delays work rather than causing a wrong action.
- **The reconciler** is the level-triggered sweep that finds work whose
  mark says it is due, or stuck, and wakes the role. Today it sweeps only
  the Planner's queue; later roles are meant to add their own rows
  ([reconciler.md](reconciler.md)).

This is why roles never call each other
([flows.md](flows.md#who-wakes-whom)), and why a new role needs no
coordination code beyond a label to read, a label to leave, and a row in
the reconciler.

## The beekeeper: a maintainer outside the hive

The maintainer is not a queen issuing orders. The hive has no queen. The
maintainer stands outside it, sets its boundaries, and can stop it:

- **Boundaries.** The [policy file](../decisions/0016-policy-file.md)
  says which Apps are the hive's, which paths the Builder may not push,
  and which paths only a person merges. A pull request can't change
  these for itself.
- **Gates.** Only a maintainer sets `ready`, which is what lets the
  Builder start. Scripted checks keep a veto the Judge can't override
  ([0015](../decisions/0015-judge-rules-on-merge.md)).
- **Autonomy level.** Whether a ruling merges on its own is the
  repository's setting ([autonomy](flows.md#autonomy-is-the-repositorys-setting)).
- **Stepping in.** Any held, rejected or failed run becomes `needs-human`,
  and a person with triage access or higher clears it.
- **Stopping everything.** `agent-stop` makes every role take no action
  on that issue, and the `hive-stop` label on the whole repository
  ([runbook](../operations/runbook.md)).

Roles do work and make rulings inside these boundaries. The beekeeper
decides where the boundaries are.
