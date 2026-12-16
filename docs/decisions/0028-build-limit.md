# 0028: A repository limits how many builds are in flight

Status: accepted, 2026-12-15. Answers cacack/hive#169.

## Context

Every `ready` label started a Builder run at once, however many were
already in flight. On 2026-12-15 a maintainer marked three issues `ready`
together, and three builds ran in parallel. Each is a model session of up
to 45 minutes. Parallel pull requests collide on shared files, such as the
decision index, and on a repository where a person merges every pull
request, extra builds only lengthen the queue.

A workflow `concurrency` group can't hold the limit: it keeps one run going
and one pending, and cancels the pending run when another is queued. With
three `ready` issues, one would build, one would wait, and one would be
dropped silently.

## Decision

- **A policy key, `builder.max_in_flight`, sets the limit.** A whole number
  of 1 or more in `.github/hive/hive.toml` ([0016](0016-policy-file.md)).
  Left out, there is no limit, as before the key existed. The Builder can't
  push under `.github/`, so it can't raise its own limit.
- **In flight is everything from claim to merge:** open issues with
  `in-progress`, `rework`, `in-review` or `inspected`. That limits
  collisions and the review queue, not only spend. An issue counts once,
  whatever its labels.
- **The gate counts.** For a new build, at the limit it skips with a reason
  that names the count, and writes nothing: `ready` stays. A rework doesn't
  count against the limit; its issue is already in flight.
- **The claim job counts again** just before it writes, in the step that
  reads the stop switch ([0023](0023-repository-stop-switch.md)). Two gates
  running together can both see a free slot. Over the limit, the claim
  skips like a stopped run: no label changes and no think job.
- **The reconciler starts what waits.** Labels hold the state
  ([0005](0005-level-triggered.md)), so a waiting issue is one with `ready`
  and needs no queue of its own. Each sweep counts the free slots and
  dispatches the caller's Builder workflow for the oldest waiting issues,
  by issue number, one per free slot. That is the Builder dispatch's own
  cap; it doesn't share `max-dispatch` with the Planner. The caller names
  its Builder workflow in the reconciler's `builder-workflow` input.
- **The Builder's gate stays the last word.** A dispatched run checks who
  added `ready` and everything else, as an event-started one does.

## Consequences

- A waiting issue starts at the next sweep after a slot frees, not at
  once. Sweeps run hourly at best, and late under load
  ([reconciler](../architecture/reconciler.md#limits)).
- The second count narrows the race between two gates but doesn't close
  it: two claim jobs counting in the same moment can still both pass. The
  limit is a budget, not a lock, and one build over it now and then is
  accepted.
- A `ready` issue whose gate skips for another reason (an open Builder pull
  request, no `mise.toml`) is dispatched again each sweep while a slot is
  free. Each costs one gate job and no model time.
- The gate and the claim job each list the open issues once more, only
  when the limit is set.
- The reconciler dispatches the Builder only with a `builder-workflow`
  named. Without a limit every slot is free, so it dispatches every
  issue with `ready`: one that waited under a limit since removed still
  starts, and a duplicate of a build already under way skips at the gate.
- With a limit set and no `builder-workflow`, a waiting issue keeps
  `ready` until a maintainer adds it again. The sweep summary lists it as
  "no builder workflow to dispatch".
