# 0018: hive runs its own roles on this repository, pinned to a release

Status: accepted, 2026-12-12. Answers cacack/hive#60.

## Context

hive's roles ran on other repositories but not on hive. Running them here
would make hive the first repository to exercise each release, before
anyone else pins it. It would also mean roles acting on the scripts,
charters and workflows that constrain them, which the trust model had not
been checked against. Principles 1, 2 and 6 of the
[constitution](../../CONSTITUTION.md) are the ones at stake.

What the check found:

- **A role never runs the target repository's copy of hive.** Every gate,
  think and act job checks out hive at `job.workflow_sha` and runs the
  scripts, charter and schema from that checkout
  ([0004](0004-pinned-checkout.md)). With a caller pinned to a release, a
  pull request that edits `scripts/` is checked by the released scripts,
  not by its own.
- **The Builder can't push anything under `.github/`.** The preflight
  refuses it, and the Builder App lacks the `workflows` permission
  ([0011](0011-builder-container-and-handoff.md)). The same floor covers
  `mise.toml`, `.mcp.json` and `.claude/`.
- **The rest of hive's controls are outside that floor:** the validators
  (`scripts/`), the charters (`plugin/`), the output schemas (`schemas/`),
  the Builder's container and proxy (`builder/`), and the tests CI counts
  on (`tests/`).
- **A merged change is not live until two more merges by a maintainer:**
  the release pull request
  ([0009](0009-steward-creates-release-tags.md)), and the pull request
  that moves hive's own pin.
- **The federation rule is looser on hive than anywhere else.** It
  accepts any workflow under `cacack/hive/.github/workflows/` on `main`
  ([0007](0007-shared-federation-rule.md)). In another repository only
  hive's reusable workflows match that. On hive, every workflow file on
  `main` does, including the caller files and role workflows not yet
  released.
- **hive has no `mise.toml`,** which the Builder needs. CI runs the tests
  directly.

## Decision

Every role that exists today may run on cacack/hive, under the limits
below.

| Role | Runs here | Reason |
|---|---|---|
| Reconciler | yes | A script with no AI. It reads labels and dispatches roles |
| Planner | yes | Its think job is read-only, and its act job writes only labels and a comment |
| Builder | yes | It works in the container and can't push `.github/` or `mise.toml`. Every control it can push here is a human-merge path |
| Inspector | yes | It is read-only and never runs the head it reviews. Its charter and scripts come from the pin, not from the pull request |
| Judge | yes | It rules, and merges nothing here: `merge.ordinary` stays `"human"` |

A role added later needs its own yes, in a new record or in the record
that introduces it.

- **Callers pin a published release by commit SHA.** They never use
  `./.github/workflows/...` and never `main`. Either would run role code
  that no release has fixed, with a Claude token, and would drop
  principle 6 for the one repository every other one depends on.
- **hive moves its own pin first.** After a release, hive's callers move
  to it and the upgrade checks in the
  [rollout runbook](../operations/rollout.md) pass here before another
  repository moves.
- **`merge.ordinary` is `"human"` on hive.** A merge here feeds a release
  that other repositories pin. Changing this needs a new decision record,
  not only an edit to the policy file.
- **Human-merge paths** ([0014](0014-human-merge-paths.md)): `scripts/`,
  `plugin/`, `schemas/`, `builder/`, `tests/`, `docs/decisions/`,
  `CONSTITUTION.md`, `SECURITY.md`, `CHANGELOG.md`,
  `release-please-config.json` and `.release-please-manifest.json`.
- **A Builder pull request that touches `.github/workflows/`** can't
  exist. The preflight stops the push, for anything under `.github/`.
  Those changes stay with people.
- **A Builder pull request that touches `scripts/`,** or any other
  human-merge path, can be pushed. It gets `human-merge`, and needs green
  CI and a maintainer's merge. It then changes nothing on hive, or
  anywhere else, until a release is cut and a pin moves, each by a
  maintainer's merge.
- **The federation rule's list gains `cacack/hive`.** Its condition is
  unchanged.
- **The Builder waits for a `mise.toml`** with `setup` and `test`, and for
  CI to run those tasks.
- **Roles are added in the order of the rollout runbook,** each after the
  checks of the stage before it.

The caller workflows, the policy file and `mise.toml` are separate work (cacack/hive#64).

## Consequences

- hive is the first repository to run each release, so a fault shows up
  here before another repository pins it. It can only show up after the
  release is tagged: the roles here always run the last release, never
  the change under review.
- On hive, the federation rule's workflow condition is only as strong as
  the rules on `main`. Any workflow a maintainer merges there can get a
  Claude token on an issue or dispatch event. The Builder can't add one,
  so this needs a person's merge. Nothing in the rule itself tells a
  role's caller from any other workflow.
- The repository's content is unusually close to what the roles obey:
  `plugin/agents/` holds the charters, written as instructions to each
  role. In the checkout a role works on, they are still data
  ([0001](0001-zero-trust.md)). A role's own charter loads from the pin,
  and the Inspector and the Judge read the head without running it. A role steered by that content would be a finding against
  hive, found here first.
- The Inspector and the Judge will review changes to their own charters
  and validators. Their reviews are evidence, as everywhere, and every
  such pull request carries `human-merge`.
- Most of what the Builder can change on hive is a human-merge path. Only
  the guides and the top-level documents are ordinary changes, and those
  wait for a person too.
- hive now has to keep its own callers, policy file and pins current. A
  release that breaks a role stops that role on hive until the pin goes
  back.
- The Builder, Inspector and Judge Apps are installed on hive, and their
  keys are stored in hive's environments. Until now hive held only the
  steward's key.
