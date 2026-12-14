# Posts: the shape of what the hive writes

Decision [0021](../decisions/0021-posts-standard-and-shape.md) sets one
shape for every post. A script writes the frame; the model writes only the
summary, key points and its question or directions. Parts 1 to 3 of
[#103](https://github.com/cacack/hive/issues/103) cover the Judge, the
Builder and the Inspector.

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
| Rework | Builder: rework round N of 2 pushed. | None. Action needed (maintainer) only when there is a `question`. |
| Rejection | Builder: stopped before pushing. | Action needed (maintainer): the reason, then how to retry. |
| Round cap | Builder: won't start another rework. | Action needed (maintainer): decide what happens next. |

## Inspector posts

The summary sits after a fixed `**Summary.**` label on the same line. The
key points are the findings, blocking first. A change to a human-merge
path adds one more key point: "Only a person merges this: it touches ...".
The acceptance criteria (or, on a person's pull request, the claims) sit
with their notes in a collapsed `<details>` section. The frame writes its
HTML on lines of its own. The Inspector's `question` is one question for
the maintainer, empty when there is none. It shows as `**Action needed
(maintainer).**` on any review.

| Post | Headline | Action needed |
| --- | --- | --- |
| Review: approve | Inspector: approves. | None, unless the Inspector asks a `question`. The Judge rules next on its own. |
| Review: request changes | Inspector: changes requested. | Action needed (Builder): address the blocking and major findings, which the hive's `rework` starts. |
| Review: comment only | Inspector: comments. | None, unless the Inspector asks a `question`. |
| Review of a person's pull request | Inspector: would approve, would request changes, or comments. Advice only: the post is a comment. | Action needed (author): consider the findings, only when there are any. |
| Rejection (the review failed validation) | Inspector: could not review. | Action needed (maintainer): look, then retry. On a Builder pull request, remove `needs-human`. On a person's, dispatch the Inspector again. The reason follows as the summary. |

## Other roles

To do, tracked in [#103](https://github.com/cacack/hive/issues/103):

- Planner posts: to do.

## Gallery

[`tests/snapshots/`](../../tests/snapshots/) holds one rendered sample of
each Judge, Builder and Inspector post. A test fails when a render differs
from its snapshot; the
test file says how to regenerate them.
