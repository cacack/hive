# 0030: The Product owner ranks the backlog in one comment and never sets `ready`

Status: accepted, 2026-12-16. Answers cacack/hive#135. Partly replaced by
[0033](0033-product-owner-keeps-state-on-issues.md): where the proposal
appears, what the act job may write, the comparison, the standing-issue
key and skips, the `beekeeper` section that reads the standing issue, and
the Consequences bullet that requires a standing issue. See "What this
replaces in 0030" there. The rest stands.

## Context

The overview lists a Product owner that "ranks the backlog and proposes
what's next", but only as a table row. A maintainer does this by hand with
the `beekeeper` skill (`plugins/beekeeper/`). The limit on the flow
is now the maintainer choosing what gets `ready`: on 2026-12-14 ten issues
were `triaged` and none was `ready`.

## Decision

**The Product owner is a scheduled role. Its think job ranks; its act job
writes one comment.**

- **Reads.** Open issues in the states before `ready` (`triaged`, with the
  Planner's proposal and any answers), their `value:` and `effort:` labels,
  blocked-by links, and the open pull requests that would conflict. It
  reads all of it as data, like every role
  ([0001](0001-zero-trust.md)).
- **Where the proposal appears.** One standing issue, with a new comment
  on each run. The maintainer gets one notification per ranking and can
  reply under it, and the history reads top to bottom. A new issue per run
  would clutter the backlog the role ranks.
- **How often.** On a schedule, once a day at most. A run whose ranking
  matches the last comment's posts nothing.
- **What the act job may write.** One comment on the standing issue, and
  nothing else: no label, no issue state, no other issue, no pull request.
  The comment is a short ranked list. Each entry gives the issue, the
  reason for its rank and any blocker. Two runs match when they list the
  same issues in the same order; reasons are ignored. The act script
  compares against the last comment its own App wrote. The comment follows the shape and
  writing standard in [0021](0021-posts-standard-and-shape.md). Like
  every act job, it checks `hive-stop`
  ([0023](0023-repository-stop-switch.md)) and `agent-stop` before it
  writes.

### Why the role never sets `ready`

The Builder's gate accepts `ready` only from an account with write access
that isn't a bot, read from the issue timeline. That check is what makes
"a person decided" true, and the constitution says "propose, people
decide". A role that set `ready` would need that check replaced by
something weaker, such as an allowlisted App. The cost would be that the
hive picks its own work, with no person between a model's ranking and a
build. Nothing is gained that a ranked list and one label click don't
already give: the maintainer reads a short list instead of the backlog.
The gate stays as it is.

### What needs no model

The status half of the beekeeper's work: stuck issues, pull requests
waiting on a person, a release due, a pin move due. These are lookups on
labels, ages and tags, so they need no judgment. This record doesn't
build them. Today the maintainer's board (`tools/board.py`, `mise run
board`) and the `beekeeper` skill cover them. Whether a script posts them
later, and whether that script is the reconciler
(`scripts/hive_reconcile.py`) or a new one, is left to a later issue. The
Product owner's comment doesn't carry a status report.

### The `beekeeper` skill

**Kept.** [0020](0020-shared-skills.md) keeps a skill that acts and waits
for a person with the maintainer, and the beekeeper adds `ready` on a
person's word. A repository that doesn't run the role still needs it. In
a repository that does, the skill drops its ranking step and reads the
standing issue's latest comment instead, and keeps its status gathering
until a script owns that. The skill itself is a maintainer's control and
is changed by a person, not by this record.

## First slice

Build the ranking and the comment, and nothing else:

- a `product-owner` charter and schema, read-only tools;
- a gate that reads `hive-stop`, `agent-stop` and the schedule, with
  `product-owner` added to the known roles in `ROLES` in
  `scripts/hive_planner.py` and to the role names in the
  [runbook](../operations/runbook.md) ([0023](0023-repository-stop-switch.md)
  itself stays as written), so `hive-stop:product-owner` stops only this
  role;
- an input filter that leaves out the standing issue, `agent-stop`
  issues and `needs-human` issues, and keeps the beekeeper's checks:
  the build limit ([0028](0028-build-limit.md)), unanswered Planner questions and paths the
  Builder can't push;
- a way to keep the Planner and reconciler from triaging the standing
  issue;
- an act job that posts one comment on the standing issue, named in the
  repository's policy file ([0016](0016-policy-file.md)), and posts
  nothing when the ranking is unchanged;
- a flows.md update for the trigger, the token's permissions and the
  trust check, as CONTRIBUTING requires.

It is filed as cacack/hive#180, since this record only decides.

## Consequences

- The maintainer approves a ranked short list and sets `ready` by hand.
- The role needs a standing issue in each repository that runs it. The
  policy file names it.
- Ranking is judgment, so a wrong rank costs only attention: a person
  still sets `ready`.
- The beekeeper skill and the role overlap on ranking until the first
  slice ships.
