# Pre-screen

The Planner's gate job screens each issue before any AI reads it
([0008](../decisions/0008-pre-screen.md), scope in
[0010](../decisions/0010-pre-screen-scope.md)). It is a script with no AI
and uses only the issue and the GitHub API, with the gate's read-only
token. It has three verdicts:

| Verdict | When | What happens |
|---|---|---|
| run | Nothing fired | The think job runs as usual. A clean screen grants nothing |
| hold | Any check fired | No think job. The act job labels `needs-human` and comments which checks fired |
| defer | Too many new issues this hour, or a bot caused the event | Nothing now. The [reconciler](reconciler.md) picks the issue up after its grace period |

No screen result, and nothing about the author, reaches the model.

## Checks

Starting thresholds are cautious; hold records are how they get tuned.

| Check | Applies to | Holds when |
|---|---|---|
| Hidden characters | Title, body, comments; every writer | Zero-width, bidi, invisible operators, BOM, tag characters, control characters, the variation selectors that can carry bytes, blank fillers. Not the joiner inside a joined emoji |
| HTML comment | Same | Any `<!--` |
| Imitates hive | Same | A bold `Planner`, `Reconciler` or `Pre-screen` header |
| Oversized | Same | More than 20,000 characters |
| Links | Same | More than 10 |
| Attachment | Text by a writer without triage access | Any uploaded file or image |
| Account age | An issue author without triage access | Account newer than 30 days when the issue was opened |
| First timer | Same | GitHub marks the author `FIRST_TIMER` (no contributions anywhere) |
| Spam history | Same | Another issue of theirs here is labeled `spam` |
| Author burst | Same | More than 3 issues here in the 24 hours up to this one |

Comments by this repository's own workflows are skipped; they are hive's.

## Rate limit

Runs started by a newly opened issue (`issues` event, `opened`) count the
issues opened in the hour up to this one, by creation time, maintainers'
included. Past `max-new-issues-per-hour` (default 6) the run defers. The
count is fixed by creation order, so re-running the gate gives the same
answer. Runs from the reconciler, a dispatch or a maintainer's
`needs-triage` aren't rate limited; `max-dispatch` bounds the reconciler.

A batch of 50 new issues runs 6 at once and drains through the reconciler
at `max-dispatch` per sweep.

## Bot events

The think job refuses a run whose actor is a bot other than
`github-actions[bot]`, so an issue opened by a GitHub App would fail and
land in `needs-human`. The gate defers instead: when the event is `issues`
(any action) and the actor's login ends in `[bot]` and isn't
`github-actions[bot]`, the run defers. The reconciler then dispatches the
Planner, and that run's actor is `github-actions[bot]`.

A hold still wins: the checks run first. Dispatched runs (the reconciler's
or a manual retry) are never deferred for their actor.

## Release

A maintainer releases a held issue by removing `needs-human` and adding
`needs-triage`. When the latest `needs-triage` was added by a person with
triage access (not a bot), the screen stands aside for that run: the
release is the decision. A `needs-triage` added by the reconciler doesn't
count.

Two checks still hold a released issue: hidden or bidi characters, and
HTML comments. A person who looked at the issue did not see that text,
so their release cannot cover it. The hold names the title, the body or
the comment by number. Edit that text out, then release the issue. An
App's comments are not checked here: hive's own Apps start their posts
with an HTML comment.

These two are a first net, not the control: Markdown has more ways to
hide text than patterns can list. The Builder, the Inspector and the
Judge read every text as its page shows it
([0034](../decisions/0034-read-what-was-approved.md)).

If a bot caused the event on a released issue, the run defers without
re-screening. The release still stands, and the reconciler's dispatch
runs it.

If the screen can't read GitHub, it holds.

## Records

A deferral prints a `hive-record` from the gate; a hold prints one from
the act job, naming the checks that fired
([run records](overview.md#run-records)). With the issue's later history
(released, closed, labeled `spam`), that is what a maintainer, or later
the Chronicler, uses to tune thresholds.
