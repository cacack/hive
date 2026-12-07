# 0009: The steward App creates release tags

Status: accepted, 2026-12-07. Replaces "only an admin creates tags" in
the contributing guide and the architecture overview.

## Context

Releases were cut by hand: bump two version strings, merge, tag, write
notes. Release Please automates that from conventional commits, but it
creates the tag itself, and only a repository admin could create a `v*`
tag. A release PR opened with `GITHUB_TOKEN` also never runs CI, so its
required checks would never report.

## Decision

- Release Please runs on pushes to `main` as **hive-steward**, a GitHub App
  installed on this repository only, with `Contents: write` and
  `Pull requests: write`.
- The tag rules split in two. **Creating** a `v*` tag: an admin or
  hive-steward. **Moving or deleting** one: an admin only.
- A maintainer still decides every release by merging the release PR. The
  tag follows from that merge.

## Consequences

- The steward's private key is hive's first stored secret. It is used only
  in the Release Please workflow, which runs only on `main`, and no AI runs
  there.
- A stolen steward token could create a new tag but not move an existing
  one. Callers pin commit SHAs, so a new tag changes nothing for them until
  they choose to update.
- Version strings in `scripts/hive_planner.py` and the plugin manifest are
  updated by Release Please, not by hand.
- Dependency bumps (`build(deps)`) show in the changelog and cut a patch
  release, so callers' Dependabot sees them.
