# 0034: The Builder, the Inspector and the Judge read what a person approved

Status: accepted, 2026-12-25. Extends
[0001](0001-zero-trust.md) and [0012](0012-rework-is-an-issue-state.md).

## Context

Only the Planner's workflow runs the pre-screen. The Builder, the
Inspector and the Judge were given every comment on the issue, and a
rework every comment and review on the pull request, whoever wrote them
and whenever. A comment written after a maintainer added `ready` reached
all three roles, and no person had read it as part of the decision to
build. Where a repository lets the Judge merge, nothing between that
comment and the merge was a person.

Three answers were weighed and set aside:

- **Read only comments by people with access.** That trusts text for who
  typed it. A maintainer can paste someone else's words, and 0001 says
  authority never comes from text.
- **Pre-screen before every role.** The screen finds what a page hides. A
  plainly worded request passes it.
- **A classifier that reads the text first.** It is a model reading the
  writer's words, and the writer can write for it too. It may come later
  as one more reason to hold, never as the control.

## Decision

Authority is a person's approval, and an approval covers what the issue
said at that moment.

- **The approval is a person adding `ready` or `rework`,** per the
  issue's events. A bot's label approves nothing.
- **The three roles read the issue's comments as they stood then.** A
  comment written later, or edited later, is left out, whoever wrote it,
  the maintainer included. Adding the label again approves what is there
  now.
- **A title or body changed after the approval can't be left out,** so
  it stops the chain at its two scripted points: the Builder's gate
  refuses to build or rework, and the Judge's veto holds a merge ruling
  for a person.
- **A rework reads three kinds of text from the pull request:** what
  hive's own reviewer Apps wrote (`apps.inspector`, `apps.judge`), the
  one review a maintainer's request named
  ([0025](0025-review-relay.md)), and, when a person added `rework`,
  what stood on the pull request then.

GitHub records when each comment, review and body was written and last
edited, and when each label was added and by what kind of account. The
scripts compare those times. Nothing is stored.

## Consequences

- A reporter's clarification after `ready` reaches no role until a
  person adds `ready` or `rework` again.
- A maintainer's own later comment is left out too. Directions for a
  rework go in a review, or in a comment followed by `rework`.
- A late comment doesn't hold a merge: it was left out, so it changed
  nothing, and holding on it would let anyone stall a merge by
  commenting.
- Past 100 comments, reviews or label events, the rest are left out.
- Not covered: text written into the issue before the approval. That
  rests on the person who approves, the Inspector, the Judge and CI.
