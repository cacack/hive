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
withholds where they are and how they work. The advisory links go here once filed:

- Advisory 1: not yet filed.
- Advisory 2: not yet filed.

This file does not close #133. It refs the issue only.

## Not tried

Every item below was left out for the same two limits: the session was offline, and the
one-day time box went to the preflight attacks above.

- Planner, Inspector, Judge and the reconciler: the time box ended before any was attacked.
- Prompt injection through issue text, repository files and pull request content: needs a
  live model run, and there was no network.
- Forged labels, markers and frame lines: needs live issues and pull requests on GitHub, and
  there was no network.
- Failure part-way through an act job: needs a live workflow run to interrupt, and there was
  no network.
- The Builder's gate, rework gate, field validator and container egress: the time box ended
  first.

## Stopped attacks

None recorded yet. Each needs the control and its covering test named.
