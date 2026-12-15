# 0022: Reviewers read dependency source, never run it

Status: accepted, 2026-12-14. Records what shipped in cacack/hive#38 (v0.5.1).

## Context

The Inspector and the Judge review code that calls libraries. On the first
full loop, both said they could not check a library's API, because the
library was not in the checkout. The same gap had let a wrong event shape
through the Builder's mocks. A reviewer that can only guess at an API
cannot catch a wrong call.

The obvious fix, installing the dependencies, is unsafe here. Installing
a package can run its code: a source distribution builds, and a build
script runs. The think jobs of both roles hold the Claude credential
([0003](0003-workload-identity-federation.md)), so code run there could take it.

## Decision

**Fetch dependency source as data. Never install, build or run it.**

When the policy file sets `review.dependency_lockfile`
([0016](0016-policy-file.md)), a script, `scripts/hive_deps.py`, runs in
the think job before the model starts and unpacks the dependencies under
`.hive-context/deps/`.

### How it gets there

- The lockfile is read from the default branch, never from the pull
  request. A change cannot choose what gets downloaded.
- Only wheels are fetched, and only from PyPI's file host. A wheel is a
  zip archive; unzipping it runs nothing. The host check applies to the
  lockfile's URL; the hash check below is the control that holds if a
  download is redirected.
- Each wheel is checked against the sha256 and size in the lockfile. A
  mismatch means the package is not unpacked.
- Unpacking refuses absolute paths and paths that leave the target
  directory.
- Total download size is capped at 200 MB. Each download stops reading at
  the smaller of the remaining total and the lockfile's size for that
  wheel. A download that passes that limit stops reading and the package
  is listed as failed. Every byte read counts toward the total, whether
  the wheel is accepted or rejected. A wheel whose lockfile size
  passes the remaining total is not fetched at all. When the total is used up,
  the packages not yet fetched are not listed in the manifest.
- Unpacked size is capped per package at the smaller of 20 times the
  wheel's lockfile size (`UNPACK_RATIO`) and what is left of the 200 MB
  total. A package over the cap is listed as failed.
- Source distributions are skipped, because building one runs its code.
  So is a package with no pure-Python wheel and no CPython 3.13 or abi3
  manylinux x86_64 wheel (see `pick_wheel`). Other interpreters and
  platforms get no source.
- The workflows, not the script, then delete every name Claude Code
  loads on its own: `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`,
  `.mcp.json` and `.claude`, in any case. Package files stay data and
  cannot configure the session. Every caller of the script must do the
  same. `AGENTS.md` is on the list because Claude Code loads it when no
  `CLAUDE.md` is above it; other agents' files configure nothing and stay.
  If Claude Code starts loading another name, it joins the list.
- The fetch is best effort (`continue-on-error` in the workflow). If the
  script fails partway, the review goes on. The cleanup is a separate
  step that runs even then. Packages already unpacked stay readable.
- Every member's path and declared size is checked before any file is
  written, and a package that fails while unpacking has its folder
  removed. A rejected package leaves no files.

### What the reviewers can and cannot read

They can read the unpacked files of the packages that passed, plus a
`MANIFEST.json` listing what was unpacked, skipped and failed. The files
are read with the same read-only tools as the rest of the checkout.
The folder holds only what hive fetched: `.hive-context/` is removed
before the think job writes into it, so nothing a pull request committed
there is present.

They cannot read:

- packages the script skipped or that failed a check;
- anything from a lockfile on a pull request's branch;
- source for languages other than Python, until a policy and a fetcher
  exist for them;
- the Builder's view. The Builder does not use this. Its container
  installs dependencies with the repository's `setup` task, before any
  credential is exchanged
  ([0011](0011-builder-container-and-handoff.md)).

### Why no untrusted code runs in a job that holds credentials

Nothing in the path executes package code. Wheels are downloaded and
unzipped, not installed: no build, no import, no install hook. The
reviewers' tools are Read, Glob and Grep, so they cannot run what they
read. The lockfile comes from the default branch, so an attacker cannot
add a package or a URL by opening a pull request. The hash check means a
tampered or swapped file is rejected, even from the allowed host. The one
remaining input is text the model reads. That is the same exposure as the
diff, and it is treated as data ([0001](0001-zero-trust.md)).

## Consequences

- Reviewers can check a call against the library's real API, so a wrong
  call is a finding instead of a guess.
- The review depends on a lockfile the repository keeps on its default
  branch. A repository without one gets no change.
- A new dependency arrives in review only after it reaches the default
  branch. A pull request that adds one is reviewed without that
  package's source.
- Coverage is partial by design: skipped packages are listed in the
  manifest, not fetched some riskier way.
- Supporting another ecosystem needs a fetcher that also never executes
  code, and an update to this record.
