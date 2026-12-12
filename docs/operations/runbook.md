# Runbook

## Stop the hive on one issue

Add `agent-stop`. Every role checks it at the gate and again before
acting. Remove it to allow runs again.

## Stop the hive on a whole repository

Disable the caller workflows (`gh workflow disable hive-planner.yml`, and
`hive-reconciler.yml` so it stops dispatching), or
remove the repository from the federation rule's list in the Claude
Console, which stops every think job for that repository. Disabling the
rule stops the hive everywhere.

## An issue got `needs-human`

The act job rejected the proposal or the think job failed. The hive
comment says why and links the run.

- **"label … does not exist"**: the model proposed a label the repository
  doesn't have. Usually harmless; consider clearer label descriptions or
  an overlay.
- **"… contains a link / @-mention / HTML"**: the proposal broke the
  plain-text floor. Read the issue for an injection attempt before
  retrying.
- **"Pre-screen held this issue"**: the comment lists the checks that
  fired. Read the issue as data, then either release it (below), close it,
  or label it `spam` so the author's next issues are held too. Hidden
  characters, HTML comments or imitation of hive's comments deserve a
  careful read for an injection attempt. See
  [pre-screen](../architecture/pre-screen.md).
- **"the think job did not succeed"**: open the run. Authentication
  failures show their reason in the Console's authentication history.
- **Reconciler: "waiting for the Planner since …"**: the issue sat in
  `needs-triage` past `stuck-after` while the sweep kept dispatching. Look
  at the Planner runs for that issue; usually they failed before the act
  job could report, or never started (an outage, a disabled workflow).
- **Reconciler: "state label … set by someone without triage access"**:
  check the issue's history for who added it. An issue template listing a
  state label is the usual cause; fix the template.
- **Reconciler: "conflicting state labels"**: decide which state is right
  and remove the others.

To retry or release: remove `needs-human`, add `needs-triage`. Added by
a person with triage access, that also skips the pre-screen for the run.

### From the Builder ("stopped before pushing")

The PR preflight refused the patch, or the think job failed. Nothing was
pushed.

- **"… touches a protected path"**: the change needs `.github/`,
  `mise.toml` or a path in the policy file's `builder.protected_paths`.
  Make that part by hand, then retry.
- **"… looks like" a credential, or "the secret scanner flagged the
  patch"**: treat it as a possible exfiltration attempt. Download the
  `builder-result` artifact from the run and read the patch before
  anything else, and read the issue for an injection.
- **Size, binary, symlink or mode**: usually an over-broad change. Narrow
  the issue, then retry.
- **"the think job did not succeed"**: open the run. The Build step's log
  shows the session's result; the egress proxy's log lists every refused
  connection.
- **"failed before it could push or report"**: the act job broke before
  its preflight, most often because the App secrets didn't arrive (the
  caller must pass them by name; see USAGE, step 7).

To retry: remove `needs-human` and `in-progress`, add `ready` (or
`rework`, if it was a rework).

### "won't start another rework"

The pull request already had two rework rounds. Review it yourself: merge
it, fix it by hand, or close it and the issue. Decision
[0015](../decisions/0015-judge-rules-on-merge.md) gives this case to the
Judge; that part isn't built yet.

## A new issue got no Planner run

If more than `max-new-issues-per-hour` issues opened within an hour, the
later ones were deferred: the gate log says so. The reconciler starts
them after its grace period, `max-dispatch` per sweep.

Sweeps can run hours apart, because GitHub runs schedules late
([limits](../architecture/reconciler.md#limits)). To sweep now, dispatch
the caller's reconciler workflow with `dry-run` off.

## See what the reconciler did

Each sweep's job summary lists every issue it acted on, the action and the
reason, and counts of skipped issues by reason. To preview a sweep, dispatch
the caller with `dry-run` on. The `hive-record:` line at the end of the log
has every decision, skips included, as JSON
([run records](../architecture/overview.md#run-records)).

## Read what the model actually did

The think job's log includes the Claude Code session. Look for permission
denials (attempts to use tools outside Read, Glob, Grep) as a sign of
injection attempts.

## Egress

The Builder's think job runs Harden Runner in **block** mode, and its
container reaches only the Claude API through the egress proxy, whose log
lists every refused connection. Every other job still runs Harden Runner
in **audit** mode, which records outbound connections without blocking
them. Moving those to `egress-policy: block` with an allow list from the
Harden Runner insights is still to do.

## Costs

Each role has a turn limit and a job timeout
([the table](../architecture/flows.md#models)). The workspace spend limit
is the hard ceiling; check usage in the Console by workspace. Every run's
cost is also in its `hive-record:` line, including runs whose act job
failed.

## A pull request got `human-merge`

The Inspector's path rule found a change to a path the repository lists
as human-merge ([0014](../decisions/0014-human-merge-paths.md)): its
review names the paths. Review those parts yourself and merge by hand.
The label stays through later reworks; nothing merges it automatically.

## The Judge held a merge ruling

The Judge ruled merge, but a scripted check stopped it; its comment says
which (CI, `human-merge`, `needs-human`, or the repository's autonomy level).
The pull request gets `human-merge`. Review it and merge by hand, or fix
what held it and run the Judge again.

## The Judge asked a person

A `human` ruling adds `needs-human` with the question in the Judge's
comment: usually policy, or evidence it couldn't settle from the code.
Decide, say so on the pull request, then merge it yourself or remove
`needs-human` and add `rework` with your directions.
