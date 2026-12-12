# 0016: One policy file per repository, read from the default branch

Status: accepted, 2026-12-12. Answers cacack/hive#39. Replaces the
consequence of [0014](0014-human-merge-paths.md) that the human-merge list
lives in the caller workflow.

## Context

A repository's policy was spread over the inputs of four caller workflows:
which Apps are the hive's, which paths the Builder may not push, which
paths only a person merges, and whether a merge ruling merges. The same App
was named in up to three workflows, in two spellings (slug and bot login),
and a role added later meant editing the callers of the earlier ones. The
callers mixed that policy with plumbing: identifiers, secrets, the issue
number.

Policy is also what a pull request must not be able to change for itself.
A change that takes its own path off the human-merge list, or turns on
automatic merges, must not be judged by the rules it proposes.

## Decision

- **One file, `.github/hive/hive.toml`, holds the policy.** The overlays
  already live in `.github/hive/`, and the Builder's preflight already
  refuses any change under `.github/`
  ([0011](0011-builder-container-and-handoff.md)). The schema is in
  [USAGE](../../USAGE.md#the-policy-file).
- **It is read only from the default branch.** A role looks up the default
  branch's head commit, reads the file at that commit, and prints the
  commit in its log. The loader takes no ref, so no caller can point it at
  a pull request's head.
- **Validation is strict.** An unknown table or key, a wrong type, or a
  value outside the allowed ones is an error, and an invalid file stops
  the run. Nothing is resolved from a file that is partly valid. A
  misspelled key would otherwise fall back to its default without a word.
- **Every default is the caller input's old default:** no trusted Apps,
  no extra paths, and merges wait for a person. A missing key never
  grants anything.
- **An App is named by its slug,** letters, digits and hyphens. A value
  ending in `[bot]`, which the old login inputs took, is an error, as is
  anything that could name two Apps.
- **The caller inputs work for one more release.** Without a file they
  pass through unchanged. With a file, the file wins for every key, and
  each input still set gets a warning.
- **The file never drops a path list silently.** For the two path lists,
  empty is the loose end. If a caller still passes `protected-paths` or
  `human-merge-paths` and the file leaves that list empty, the run fails
  instead of letting the file win.

## Consequences

- Caller workflows hold only plumbing. Adding a role means adding its
  caller and one line in the policy file, not editing the other callers.
- The human-merge list now lives in the policy file, not the caller
  workflow. It is still under `.github/`, which the Builder can't change.
- A change to policy takes effect when it reaches the default branch,
  through the repository's own review. A pull request that edits the file
  is judged by the file already there.
- Strict validation has a cost. Every role reads the same file, so one
  unknown key or wrong type stops all of them, including the Reconciler's
  sweep, until the file is fixed.
- Each caller workflow pins its own hive version, so a key added in a
  newer hive is unknown to a role still pinned to an older one. A
  repository moves all its pins before it adds a new key.
- The file wins even for keys it leaves out. A repository that adds a
  file with only some of its settings loses the rest until it adds them,
  with a warning for each input ignored. App trust and the merge level
  fail toward the strict end. The path lists would fail toward the loose
  end, which is why that one case is an error.
- A role on a pin older than this decision never reads the file. Until
  every pin moves, the Judge can honor `merge.ordinary` while an older
  Inspector still takes its human-merge paths from its caller input.
