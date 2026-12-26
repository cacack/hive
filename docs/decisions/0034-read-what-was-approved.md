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
- **Every role reads each text as its page shows it.** A person
  approves by reading the page, and Markdown and HTML can hold text the
  page shows nothing of: comments, link definitions, attributes.
  Patterns can't find every form, and the same characters are ordinary
  inside a code block. So each context step asks GitHub's own renderer
  for the HTML of every body and comment and keeps what a reader of it
  sees (`scripts/hive_shown.py`): text, code, the marks that change a
  meaning (struck-out, quoted, list numbers), a link's address when the
  link has text, and no attributes. Hidden characters are dropped from
  that and from the title. What a `<details>` block folds away is kept,
  between two lines that say the page folds it. A block the page draws
  as a diagram or a map is marked as one. If the renderer doesn't
  answer after three tries, the step fails. This covers the Planner, the
  Explorer and the Product owner too, though they read before any
  approval.
- **The Builder's pull request comes from this repository.** A pull
  request from a fork whose branch has the Builder's branch name is not
  read as the Builder's.
- **A rework reads three kinds of text from the pull request:** what
  hive's own reviewer Apps wrote (`apps.inspector`, `apps.judge`), the
  one review a maintainer's request named
  ([0025](0025-review-relay.md)), and, when a person added `rework`,
  what stood on the pull request then. An inline comment counts from
  when its review was submitted, not from when it was drafted.

GitHub records when each comment, review and body was written and last
edited, and when each label was added and by what kind of account. The
scripts compare those times, which are to the second: text written in
the same second as the approval counts as later, and each context step
logs how many comments it left out. Nothing is stored.

A dry run is started by a person and writes nothing, so it reads the
issue and the pull request as they are, approved or not, still as the
page shows them.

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
- The roles read a plainer text than the source: an image is
  `[image]`, and a table is rows of cells.
- A script that edits the body and adds `ready` in one call stops the
  run, and a comment posted in the same second as the label is left
  out. Add the label as its own step.
- Zero-width joiners and direction marks are dropped everywhere but
  inside a joined emoji. Persian and Hindi words that need a joiner,
  and flags written with tag characters, lose it.
- Each context step calls the renderer once per body and comment, with
  the job's own read-only token. The Product owner reads every open
  issue, so a large backlog can reach the token's hourly limit, and the
  step then fails.
- A reply sent by email shows on the page with its quoted part folded.
  The roles read the whole reply.
- The source of a map or a 3D model block is read by the roles and not
  shown on the page. A line after the text says so.
- File names, check names and label names are read as written.
- Not covered: text written into the issue before the approval. That
  rests on the person who approves, the Inspector, the Judge and CI.
