# 0014: Paths that only a person merges

Status: accepted, 2026-12-12. Answers cacack/hive#22.

## Context

The PR preflight ([0011](0011-builder-container-and-handoff.md)) decides
what the Builder may push at all. Some changes must be pushable but never
merged without a person: dependency manifests and lockfiles, test and
coverage configuration (a Builder could weaken the test gate there without
touching a protected path), and code that commands real devices. A model
can't be the control for these, since a diff can talk a reviewer into
anything.

`actions/labeler` could label such pull requests, but its rules live under
`.github/` in each repository, with no link to the hive's state, and
nothing in the hive would read its label.

## Decision

- Each caller lists **human-merge paths** (paths or globs, like protected
  paths). The floor adds hive's own: none beyond what the preflight
  already refuses.
- The Inspector's act job, a script, compares the pull request's changed
  files with the list. Any match adds the **`human-merge`** label to the
  pull request and names the matching paths in the review.
- `human-merge` is sticky: a later rework doesn't remove it.
- It is separate from `needs-human`. `needs-human` means a hive run is held
  or failed. `human-merge` means the change is fine to review but only a
  person merges it.
- The merge step, when it exists, never merges a pull request with
  `human-merge`.

## Consequences

- The boundary is only as good as the repository's layout. Code that
  commands devices has to live in files the list can name; a repository
  where it's mixed in with read-only code gets `human-merge` on almost
  every change. mcp-server-zwave-js-ui splits its device-command code into
  its own modules for this reason.
- The list lives in the caller workflow, under `.github/`, which the
  Builder can't change.
