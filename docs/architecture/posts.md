# Posts: the shape of what the hive writes

Decision [0021](../decisions/0021-posts-standard-and-shape.md) sets one
shape for every post. A script writes the frame; the model writes only the
summary, key points and its question or directions. [#103](https://github.com/cacack/hive/issues/103) covers every role: the
Judge, Builder, Inspector, Planner and Reconciler.

## The shape

1. **Marker:** hidden, first line, unchanged.
2. **Headline:** one bold line from the frame: role, then outcome in words.
3. **Action needed:** only when someone must act. It says who and what,
   with the choices.
4. **Summary:** one to three sentences from the model.
5. **Key points:** a short list.
6. **Details:** collapsed with `<details>`. Only the frame writes that
   HTML, never on a line with model text.
7. **Footer:** one short line with the run link.

Frame-written HTML (the footer's `<sub>`, a details block) always sits on
a line of its own, so the per-line plain-text checks see what renders.

**Model text never starts a line.** Every model-written field renders
inline after a fixed label, or as one list item, so none holds more than
one paragraph. `check_text` rejects a line break in any of them (anything
Python's `str.splitlines` splits on, such as `\n`, `\r`, U+2028 and
U+2029). A field with several points is a list in the schema, never line
breaks inside one string. Without this, a value could begin a second line
with frame text such as `**Action needed (maintainer).**`.

**Every post comes from a script.** A role workflow never writes post text
itself. Posts the workflow sends (the round cap, a failed run) come from
the role script's `post` command, so each has a render function, a
snapshot and a row below.

## Judge posts

The Judge has no details section. Its summary is the ruling's `reasons`,
written after a fixed `**Why.**` label on the same line, so model text can
never look like frame text at the start of a line. The label of an Action
needed line names who must act: `**Action needed (maintainer).**` or
`**Action needed (Builder).**`. Its key points are the `directions`.

| Post | Headline | Action needed |
| --- | --- | --- |
| Ruling: merge, merged | Judge: merging (every check passed). | None. The post goes up before the merge runs, so it says the merge is under way. |
| Ruling: merge, held for a person | Judge: merge held for a person. | Action needed (maintainer): review and merge. It names why the scripted checks held the merge, and adds the Judge's `question` if there is one. |
| Ruling: rework | Judge: rework needed. | Action needed (Builder): address the directions below. It adds the `question` if there is one. |
| Ruling: a person decides | Judge: a person decides. | Action needed (maintainer): decide. It carries the Judge's `question`. |
| Rejection (the ruling failed validation) | Judge: could not rule. | Action needed (maintainer): look; remove `needs-human` to retry, or decide the pull request. The reason follows as the summary. |
| Failed run (the act job failed) | Judge: failed before carrying out a ruling. | Action needed (maintainer): look at the run, then remove `needs-human` and run the Judge again. |

## Builder posts

The Builder's summary follows a fixed `**Summary.**` label on the same
line. Its key points are the acceptance criteria. A collapsed details
block holds the tests and the self-review (findings addressed and
declined). The pull request body ends with `Closes #N` (not on a rework or
a dry run) and the run link. Its `question` field renders as
`**Action needed (maintainer).**`.

| Post | Headline | Action needed |
| --- | --- | --- |
| Pull request | Builder: opened this pull request for #N. | None, because the Inspector reviews next on its own. Action needed (maintainer) only when the Builder asks a `question`. |
| Dry run (the run's preview only) | Builder: dry run; would open a pull request for #N. | As for a pull request. |
| Rework | Builder: rework round N of 2 pushed. | None. Action needed (maintainer) only when there is a `question`. |
| Rejection | Builder: stopped before pushing. | Action needed (maintainer): the reason, then how to retry. |
| Round cap | Builder: won't start another rework. | Action needed (maintainer): decide what happens next. |
| Failed run (the act job failed) | Builder: failed before pushing. | Action needed (maintainer): look at the run, then remove `needs-human` and add `ready` (or `rework`). The summary says nothing was pushed. |

## Inspector posts

The summary sits after a fixed `**Summary.**` label on the same line. The
key points are the findings, blocking first. A change to a human-merge
path adds one more key point: "Only a person merges this: it touches ...".
The acceptance criteria (or, on a person's pull request, the claims) sit
with their notes in a collapsed `<details>` section. The frame writes its
HTML on lines of its own. The Inspector's `question` is one question for
the maintainer, empty when there is none. It shows as `**Action needed
(maintainer).**` on any review.

A review of a dependency bump is the summary of a check run on the head
commit, not a comment ([0032](../decisions/0032-bump-verdict-check-run.md)).
Its key points are the upstream changes that touch permissions,
defaults or tools, each with the file it was read in, then any hold
hive's checks added. The pins and the files read sit in the collapsed
section.

| Post | Headline | Action needed |
| --- | --- | --- |
| Review: approve | Inspector: approves. | None, unless the Inspector asks a `question`. The Judge rules next on its own. |
| Review: request changes | Inspector: changes requested. | Action needed (Builder): address the blocking and major findings, which the hive's `rework` starts. |
| Review: comment only | Inspector: comments. | None, unless the Inspector asks a `question`. |
| Review of a person's pull request | Inspector: would approve, would request changes, or comments. Advice only: the post is a comment. | Action needed (author): consider the findings, only when there are any. |
| Review of a dependency bump | Inspector: dependency bump looks safe, or needs a person. A check run's summary ([0029](../decisions/0029-dependency-bump-review.md), [0032](../decisions/0032-bump-verdict-check-run.md)): it passes when safe and asks for action when it needs a person. | Action needed (maintainer): read the upstream changes, only when it needs a person. |
| Rejection (the review failed validation) | Inspector: could not review. | Action needed (maintainer): look, then retry. On a Builder pull request, remove `needs-human`. On a person's, dispatch the Inspector again. The reason follows as the summary. |
| Failed run (the act job failed) | Inspector: failed before posting a review. | Action needed (maintainer): look at the run, then run the Inspector again (after removing `needs-human`, on a Builder pull request). |

## When a session fails

A role whose Claude session fails gets a rejection or failed-run post as
above. The workflow reads Claude Code's error type, such as `rate_limit`,
from the session's last top-level message: the one that ended it, not an
error the session recovered from or a subagent's. It never reads message
text, and the script keeps the type only if it is a bare identifier. A
post names it only when the think job did not succeed, so a failure in the
act job is never blamed on the session: "the think job did not succeed
(failure): the Claude session ended with `rate_limit`". A `billing_error`
replaces the Action needed line instead, because the fix is outside the
hive:

> **Action needed (maintainer).** The Claude workspace's purchased credit
> balance is too low. Promotional credit doesn't cover Claude Code. Add
> credit, then retry: (the role's retry step).

See the [runbook](../operations/runbook.md) for the same case.

## Planner posts

The summary sits after a fixed `**Summary.**` label on the same line. The
key points are the proposed acceptance criteria, possible duplicates and
questions for the author. A collapsed details block holds the labels
added. The footer reads "Automated · a maintainer decides" with the run
link. The Planner's output has no `question` field: its `questions` list
is already the ask.

| Post | Headline | Action needed |
| --- | --- | --- |
| Proposal | Planner: proposed criteria for this issue. | Always. Action needed (author) when the Planner has questions: answer them, then a maintainer decides whether to add `ready`. Otherwise Action needed (maintainer): review the proposal and add `ready` to have the Builder build it. |
| Pre-screen hold | Planner: held by the pre-screen. | Action needed (maintainer): look at the issue, then remove `needs-human` and add `needs-triage` to run the Planner. |
| Rejection (the proposal failed validation) | Planner: could not make a proposal. | Action needed (maintainer): look, then remove `needs-human` and add `needs-triage`. A billing error replaces the line as described above. |

## Reconciler posts

The Reconciler is a script with no model, so it has no `question` field.
Its Action needed line is fixed text in its frame.

| Post | Headline | Action needed |
| --- | --- | --- |
| Flag (an issue waited too long for the Planner) | Reconciler: flagged this issue. | Action needed (maintainer): look, then remove `needs-human` and add `needs-triage` to retry. The reason follows as the summary. |

## Product owner posts

The Product owner posts only on its standing issue
([0030](../decisions/0030-product-owner.md)). The summary sits after a
fixed `**Summary.**` label. The key points are the ranked issues, one
numbered line each that the frame starts with `#N:`, then the model's
reason and, after a fixed `**Blocked:**` label, any blocker: the script's
own facts first, then the model's. A model clause, split at semicolons, that
only repeats a script fact is dropped, ignoring case and a final period. A
clause that says more stays whole. An issue the model left out is still
listed, with the frame's reason "Not ranked by the Product owner." The next run
reads those numbers back from the App's latest comment and posts nothing
when they match. A rejection posts nothing: the run fails instead.

| Post | Headline | Action needed |
| --- | --- | --- |
| Ranking | Product owner: N triaged issues, ranked. | Always. Action needed (maintainer): add `ready` to the issues to build, from the top. It names the build limit when it is reached. |

## Explorer issues

The Explorer's post is an issue its act script opens
([0031](../decisions/0031-explorer-recommends-improvements.md)), labeled
`source:explorer` and nothing else. It has no marker and no HTML at all,
because the pre-screen holds any body with an HTML comment and the
Explorer's issues get no exemption. The summary sits after a fixed
`**Summary.**` label. The key points are the kind, the file and the test
to add, each after a fixed label; the script parses the kind and the file
back for its duplicate check. A fixed closing line says the Planner
triages it and a maintainer decides.

| Post | Headline | Action needed |
| --- | --- | --- |
| Issue (one recommendation) | Explorer: recommends a test. | None. The Planner triages it next, like any issue. |

## Gallery

[`tests/snapshots/`](../../tests/snapshots/) holds one rendered sample of
each post type. A test fails when a render differs
from its snapshot; the
test file says how to regenerate them.
