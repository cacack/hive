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

- **The approval is a person with write access adding `ready` or
  `rework`,** per the issue's events. A bot's label approves nothing, and
  neither does one from an account with less than write access.
- **The three roles read the issue's comments as they stood then.** A
  comment written later, edited later, or hidden by a maintainer is left
  out, whoever wrote it, the maintainer included. Adding the label again
  approves what is there now.
- **A title or body changed after the approval can't be left out,** so
  it stops the run for a person. The Builder's gate moves the issue to
  `needs-human` with a comment that says why. Each role's context step
  fails if the change came after its gate, and reads the title and body
  from the same answer as their edit times. The Judge's veto holds a
  merge ruling as a last check.
- **An approval does not cover text the rendered page hides.** Hidden
  characters, an HTML comment and the like in the title, the body or an
  approved comment stop the run the same way: the person who approved
  did not see them. An App's comments are not checked: hive's own posts
  start with an HTML comment, and only an App installed on the
  repository can comment as one.
- **A rework reads three kinds of text from the pull request:** what
  hive's own reviewer Apps wrote (`apps.inspector`, `apps.judge`), the
  one review a maintainer's request named
  ([0025](0025-review-relay.md)), and, when a person added `rework`,
  what stood on the pull request then. An inline comment counts from
  when its review was submitted, not from when it was drafted, and one
  with hidden text is left out.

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
- A person adding `rework` again after a stop counts as a rework round.
- An App installed on the repository that repeats outside text in its
  own comments is read as written.
- Not covered: text written into the issue before the approval. That
  rests on the person who approves, the Inspector, the Judge and CI.
