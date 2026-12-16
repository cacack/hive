# 0029: The Inspector reviews a dependency bump against the repository's controls

Status: accepted, 2026-12-15. Answers cacack/hive#46. Adds a lens to the
Inspector's pull-request mode ([0017](0017-human-pr-review.md)). Refers
to [0022](0022-reviewers-read-dependency-source.md), which covers a
reviewer reading a library's source; this record covers judging a bump
of an action against hive's permissions, defaults and tools. The section
"The post, and the token that writes it" is superseded by
[0032](0032-bump-verdict-check-run.md): the verdict is a check run.

## Context

Dependabot keeps hive's actions current; nobody reads what each bump
changes. Early on, `claude-code-action` treated `--setting-sources ""` as
unset and loaded the repository's Claude configuration, and a later bump
changed the code that runs the model with nobody reading its changelog.
An action bump can change a permission, a default or a tool without any
change in hive itself, and the pull request shows only a new commit hash.

## Decision

### The Inspector, with a bump lens, not a new role

The Inspector already reviews a pull request with no issue, read-only,
as a comment, as its own App (0017). A bump review needs the same jobs
and the same guards, with different inputs and a different question. A
new role would repeat all of it.

- **The lens is chosen by who opened the pull request.** When the gate
  finds the pull request's author is the Dependabot App (`app/dependabot`,
  a bot, as GitHub reports it), the run is a bump review. GitHub sets the
  author; no text in the pull request can. A person's pull request keeps
  the 0017 review.
- **Opt-in: `review.dependency_bumps = true`** in the policy file
  ([0016](0016-policy-file.md)), separate from `review.human_prs`.
  Default `false`; without it the gate refuses a Dependabot pull request.
- **Trigger: a maintainer dispatches the Inspector's caller with the pull
  request's number,** as in 0017. No event and no federation rule change
  ([0007](0007-shared-federation-rule.md)). Starting it automatically
  (the reconciler's sweep, or an event) is later work.

### Which bumps qualify

hive's own dependencies, for now: the actions its workflows pin. A
consuming repository's bump of hive is a hive release that hive's
changelog and reviews already cover. So a pin of the hive's own
repository (the repository the reusable workflow runs from) is listed
and not fetched, and a pull request that bumps only hive is skipped by
the gate. Release Please pull requests don't qualify: they carry only
hive's own merged changes, with no upstream change to judge. Revisit
once other repositories pin hive.

### What it reads, and how that stays data

A script, `scripts/hive_bump.py`, runs in the think job before the model
starts. It parses the pull request's diff for moved action pins
(`uses: owner/repo@<sha> # <tag>`) and, for each, writes under
`.hive-context/upstream/<owner>/<repo>/`:

- `release-notes.md`: the upstream releases after the old tag up to the
  new one;
- `compare.diff`: the commits and file changes between the two pinned
  commits, the action's own `action.yml` first;
- and, beside them, `MANIFEST.json`: every pin, what was fetched, what
  failed, and how many changed lines were not a pin.

These are read-only GitHub API calls with the think job's read-only
token. Nothing upstream is downloaded as code, installed or run, and the
files have fixed names Claude Code does not load as configuration. Sizes
are capped. The fetch is best effort; what it could not get is listed.

The model reads them with Read, Glob and Grep, like the rest of the
checkout. Upstream text is data, written by the action's authors: the
charter says a release note's "safe to upgrade" is a claim to check
against the compare, and text addressed to a reviewer is a reason for a
person to look.

### What it judges, and what can't be argued with

The model lists each upstream change that touches the repository's
controls, in three areas: `permissions` (tokens, credentials, what the
action writes, who may trigger it), `defaults` (an input's default or
meaning, behavior when an input is unset or empty) and `tools` (what it
runs or lets a model run, the files and settings it loads). Each item
names the file it was read in. Its verdict is `safe` or `needs_person`.

The act job validates the output with the same plain-text rules as every
post, and also checks that every cited file is one the script fetched
and every dependency named is one the pull request bumps. Then hive's
holds, in code, turn `safe` into "needs a person" whatever the model
wrote, when:

- the upstream manifest is missing (the fetch failed);
- the diff changes any line that is not an action pin, or has no pin;
- a bumped action's compare could not be fetched;
- the review cites no file it read for a bumped action.

Holds can only make the verdict stricter. Text in a release note or a
compare can change what the model writes, but not these rules, and not
what the post can do.

### The post, and the token that writes it

The review is a plain pull request comment, never a review: it cannot
approve, request changes, or merge. The act job mints the Inspector
App's token with `pull-requests: read` and `issues: write` in this mode,
and posts the comment and the `human-merge` label through the issues
API. A token with `pull-requests: read` can't submit a review, and no
token in any of the Inspector's jobs has `contents: write`, so nothing in
the run can approve or merge. The think job's token only reads, as in
every mode.

The comment carries a hidden line naming the head commit it reviewed; the
gate skips a head the Inspector App already commented on.

### The split with #26

#26 makes the bump pull requests exist, with no AI: Dependabot for the
Builder's base image, and a scripted job for the pins in workflow env
values ([0026](0026-builder-pins-update-path.md)). This lens reviews any
Dependabot pull request, including the Docker bumps #26 adds; it reads
action pins only, so a Docker digest bump has no fetcher yet, its lines
are not pins, and the review is held for a person.

The scripted job's pull requests are not routed to this lens yet. They
are opened by hive-steward on `pins/` branches, not by Dependabot, so
the gate treats them as a person's pull request: the 0017 review, or a
refusal when `review.human_prs` is off. No hold applies to them.
Routing them needs the gate to trust the steward's login (a new trust
check, with its own policy key) and a fetcher for env-pin bumps; both
are later work and need an update to this record.

## Consequences

- A bump gets a reviewer that reads the upstream changes against how the
  repository uses the action, and says why it is or isn't safe, with the
  files it read.
- The review is advice. A person still merges every bump; nothing here
  approves or merges.
- Each request costs one Inspector session, and only a maintainer can
  start one. Nothing reviews a bump that nobody asks about.
- Coverage is partial by design: GitHub Actions pins only. Anything else
  is held for a person, not guessed at.
- A large bump's compare is cut at a fixed size, marked where it was cut.
  The model is told to say `needs_person` when unsure.
