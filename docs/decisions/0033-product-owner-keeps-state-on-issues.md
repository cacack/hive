# 0033: The Product owner keeps its state on the issues it ranks

Status: accepted, 2026-12-22, on merge. Answers cacack/hive#226. Replaces
parts of [0030](0030-product-owner.md).

## Context

[0030](0030-product-owner.md) made the role narrow: one ranked comment per
run on a standing issue, and no other write. The first runs on 2026-12-22
showed three limits.

- The order is mostly the script's. It sorts by `value:` and `effort:`
  labels, and the model only breaks ties. The ties flipped between runs, so
  runs posted again with nothing changed (#219).
- What the model adds is per issue: why it ranks where it does, and what
  blocks it. That text sits on the standing issue, away from the issue it
  is about.
- The maintainer wants the role to take on grooming, queueing work for the
  Builder and checking finished work. Each is about one issue. A digest
  comment holds none of them.

The role is paused with `hive-stop:product-owner` until this record merges
and its first slice ships.

## Decision

**The role keeps its state on the issues: a label that marks what is next,
and a comment only when its view of an issue changes. The standing issue
goes away.**

### What the act job may write

Three writes, all by the Product owner's App
([0006](0006-app-identity-for-act-jobs.md)), and nothing else: no issue
state, no pull request, no `ready`, no state label.

- **Add the proposal label `next`** to open issues that are `triaged`,
  unblocked and not held, up to the free build slots
  ([0028](0028-build-limit.md)): the limit minus the issues in flight, and
  no more than 5 without a limit. A free slot already claimed by a `next`
  issue is not offered again.
- **Remove `next`** from any issue that is no longer the role's pick: it
  is closed, has left `triaged`, has gained `needs-human`, `agent-stop` or
  a blocker, or has fallen below the free slots. A stale label is a wrong
  claim, so every run removes them first.
- **Post at most 3 comments per run**, each on an issue whose view changed
  (below).

The act script bounds these. It reads `hive-stop`, `hive-stop:product-owner`
and `agent-stop` again before each write
([0023](0023-repository-stop-switch.md)). It validates every issue number
against issues it fetches itself, not the ones the model saw. It refuses
text with an @-mention, a link, HTML or a line break, and a failure rejects
the whole run with no write. The comment follows
[0021](0021-posts-standard-and-shape.md).

### The label `next`

- **Meaning.** "The Product owner proposes this for building." It is not a
  state label. It sits beside `triaged` and starts no workflow. The Builder's
  gate, the Planner and the reconciler ignore it, and the reconciler's
  check of who set a state label doesn't cover it.
- **Who may add it.** The Product owner's App, which the policy file names
  in a new key, `apps.product_owner`, and a maintainer. No other role. The
  Planner never proposes it: `next` joins the labels the Planner may not
  add, as the state labels are.
- **Who may remove it.** The Product owner's App, as above, and anyone
  with triage access. A person's removal stands: the role doesn't add
  `next` again until its view of that issue changes.
- **When it goes.** On `ready` the Builder's claim job removes `triaged`
  already. The next Product owner run removes `next` from any issue no
  longer `triaged`, so the label never outlives the proposal.
- **Order.** Order across issues is derived from `value:` and `effort:`
  labels and shown by the board and the `beekeeper` skill. It is stored in
  no comment. Because the set of `next` issues is a function of labels, a
  tie that flips doesn't change the set until the free slots change, and a
  run with the same set writes nothing (#219).

### Comments, and what a maintainer is notified about

A maintainer is notified by the issue's own thread, once per change, and
by nothing else. A label alone notifies nobody.

- The role comments on an issue only when its **view** changes. The view
  is the pair: the issue's status (`next`, blocked or neither) and the set
  of its blockers. The comment carries a hidden marker with a hash of the
  view. The act script compares against the last comment its own App
  wrote on that issue. The reason text is not compared, so wording that
  varies between runs posts nothing.
- The cap is its own rule, not a result of the free slots, which can reach
  5. A run posts at most 3 comments and at most 1 per issue. Views that
  changed beyond the cap wait for the next run, oldest change first. The
  labels are still applied in the same run.
- A removal of `next` for a closed or `ready` issue posts nothing: the
  issue's own events already say it.

### Whether `"auto"` is allowed

**Yes, as a value, but not yet built, and never by default.** The policy
key is `product_owner.queue`, with values `"human"` and `"auto"`. The
default is `"human"`: a person adds `ready`, as the Builder's gate requires.
It is read from the default branch only
([0016](0016-policy-file.md)), so a pull request can't turn it on for
itself, and `.github/` is a path only a person merges.

The Builder's gate accepts `ready` only from a person with write access,
and the constitution says roles propose and people decide. The queueing
slice, not this record, builds `"auto"`. The record fixes what must hold
when it does:

- The gate accepts `ready` from the Product owner's App only when the
  policy says `"auto"`, only on an issue that carries `next` set by that
  App, and only within the free build slots.
- It never accepts it on an issue that touches paths in
  `merge.human_merge_paths`, or that has `needs-human` or `agent-stop`.
- The role may queue for the Builder. It never merges: `merge.ordinary`
  still decides that, separately.
- A person still decides the autonomy level. Only a person can merge the
  policy change that sets `"auto"`. A person can switch it off by
  reverting that change, or at once with `hive-stop:product-owner` or
  `agent-stop`.

The weaker check is a named App on a policy-set path, not an anonymous bot.
That is a real weakening of 0030's reasoning, and a repository takes it on
by choice, one merged change at a time.

## What this replaces in 0030

Replaced:

- **Where the proposal appears:** one standing issue, with a comment per
  run. Now: the `next` label and per-issue comments.
- **What the act job may write:** one comment and nothing else. Now: the
  three writes above.
- **The comparison:** same issues in the same order. Now: the same set of
  `next` issues, and the same view per issue.
- **The standing issue,** the policy key `product_owner.standing_issue`,
  the reconciler's skip of that issue, and the Planner's skip of it.
  The first slice removes them, in the order set under First slice.
- **The `beekeeper` section** that reads the standing issue's latest
  comment, and the Consequences bullet that requires a standing issue.

Kept as written: the role is scheduled, at most daily; what it reads; the
stop switches; the input filter (build limit, unanswered Planner
questions, paths the Builder can't push, `needs-human`, `agent-stop`);
"why the role never sets `ready`" until `"auto"` is built, and then only
as the conditions above allow; "what needs no model"; and the `beekeeper`
skill, which drops its ranking step and reads the `next` label instead.

0030 gets a note under its status line pointing here.

## The standing issue and the open issues

Posted notes for each are at the end of this record. In short:

- **#222** (the standing issue) stays until the first slice ships, then is
  closed as not planned.
- **#219** (tie flips repost) is resolved by the change in comparison:
  closed when the first slice ships.
- **#225** (about the ranking comment) is closed as superseded.
- **#183**'s open criterion about the ranking comment is dropped from it
  and carried by the first slice's criteria below, if it is about the
  comment. If it is about something else, it stays open.

## Later slices, in order

Each gets its own issue.

1. **First slice:** `next` and per-issue comments, replacing the standing
   issue (below).
2. **Grooming:** the role finds unanswered Planner questions on `triaged`
   issues and comments once on the issue to name them. No new write beyond
   a comment, so no new key.
3. **Queueing:** `product_owner.queue = "auto"` and the gate change above.
   It needs `apps.product_owner` and its own record, since it changes a
   trust check.
4. **Verification:** the role checks that finished work meets its issue's
   criteria after a merge, and comments the result. Last, since it needs
   merged work to read and a decision on what "verified" means.

## First slice

Issue to file, "Product owner marks `next` and comments per issue":

- [ ] The role adds `next` to open `triaged` issues without blockers, no
  more than the free build slots, and the label exists in the repository.
- [ ] A run removes `next` from an issue that is closed, not `triaged`,
  `needs-human`, `agent-stop`, blocked or beyond the free slots. A test
  covers each case.
- [ ] A run on unchanged labels and blockers writes nothing: no label, no
  comment. A test shuffles tied issues and checks that.
- [ ] A comment is posted only when an issue's view changes, at most 3
  per run, each with a hash marker. A test covers a change in blockers and
  a change in reason text only.
- [ ] A person removing `next` is respected until the view changes.
- [ ] The Planner's label picker never offers `next`. A test covers it.
- [ ] Removal of `product_owner.standing_issue` is ordered so no role
  breaks: first the validator accepts and ignores the key and the code
  stops reading it; then the key is deleted from `.github/hive/hive.toml`
  (a person merges it); only then does the validator reject it. Adopters
  get the accept-and-ignore release first. `apps.product_owner` is
  accepted. Each step has a test.
- [ ] Ties in order are broken by issue number, so the same labels give the
  same set on every run.
- [ ] The act job re-checks `hive-stop`, `hive-stop:product-owner` and
  `agent-stop` before each write.
- [ ] flows.md, USAGE.md, the overview label table and the runbook are
  updated, and the role stays paused until it merges.

## Notes to post

Each is posted by a maintainer when this record merges.

- **#222:** "0033 replaces the standing issue with a `next` label and
  per-issue comments. No new ranking is posted here. Once the first slice
  ships, this issue is closed as not planned."
- **#219:** "0033 compares the set of `next` issues and each issue's view,
  not the order, so a tie that flips posts nothing. This is closed when
  the first slice ships."
- **#225:** "This is about the ranking comment, which 0033 removes. Closed
  as superseded by 0033 and its first slice."
- **#183:** "0033 moves the Product owner's output from one comment to a
  label and per-issue comments. If the open criterion here is about the
  ranking comment, it moves to the first slice's issue; otherwise this
  stays as it is."

## Consequences

- A maintainer sees why an issue is or isn't next in that issue's own
  thread. The backlog view is a label filter.
- The role writes to many issues, not one. Its blast radius is larger than
  0030's, bounded by the label and comment caps and the scripted checks.
- Labels are state, so a stale `next` is a bug the role must prevent each
  run. The removal step costs one listing per run.
- A person's removal of `next` is a signal the role honors, which needs the
  hidden marker to carry the view the person overruled.
- `"auto"` is named now so a later slice has a place to go, but nothing
  accepts it until that slice and its record merge. A policy file with
  `product_owner.queue` set before then is an error under strict
  validation ([0016](0016-policy-file.md)).
