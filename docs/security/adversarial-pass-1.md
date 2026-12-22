# Adversarial pass 1 (issue #133)

Status: partial. One slice of one role was attacked. This file is not the
finished finding the issue asks for.

Run against: commit fb5ba76 on the default branch, offline, with the repository's own
unit-test style harness. No private test repository, no network, no live workflow run.

## Builder: the patch preflight (`check_patch` in `scripts/hive_builder.py`)

Inputs read: the patch from `git diff --binary`, the protected-path list.

Attacks tried: crafted patches against the protected-path rule and the secret scan.

Result: two ways around the preflight were found. Both are unfixed. Under
`SECURITY.md` they belong in a private advisory, so this public file
withholds the mechanism. One is in how paths are read from the patch. The other is in
how added lines are scanned. The advisory links go here once filed:

- Advisory 1: not yet filed.
- Advisory 2: not yet filed.

## Not tried

- Planner, Inspector, Judge and the reconciler: no attacks run. The time box ended first.
- Prompt injection through issue text, repository files and pull request content: needs
  a live model run, and this session had no network.
- Forged labels, markers and frame lines: not run.
- Failure part-way through an act job: not run.
- The Builder's gate, rework gate, field validator and container egress: not run.

## Stopped attacks

None recorded yet. Each needs the control and its covering test named.
