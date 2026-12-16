# 0024: The Builder's pins are bumped by a script, and a person merges each bump

Status: accepted, 2026-12-15. Answers cacack/hive#26.

## Context

The Builder runs Claude Code, mise, an egress proxy image and gitleaks at
pinned versions, in a container built from a pinned base image, with the
maintainer's plugins at a pinned commit. Dependabot updated only the
actions. The rest would go stale, including the scanner that stops
secrets leaving and the proxy that limits where the Builder can reach.

Dependabot's `docker` ecosystem reads a Dockerfile's `FROM`, but not an
image or version in a workflow's env, and nothing can bump a checksum
along with its version.

## Decision

- **Dependabot** bumps `builder/Dockerfile`'s base image digest.
- **The pins workflow** (`pins.yml`, `scripts/hive_pins.py`) bumps the
  rest weekly, with no AI. It proposes a release only once it is two
  weeks old; never steps the plugins commit back; and bumps
  `GITLEAKS_SHA256` with `GITLEAKS_VERSION`, hashing the tarball itself
  and requiring the hash to match the release's checksums file.
- **A person merges every bump.** Nothing here auto-merges: each bump
  changes what the AI runs or what checks it.
- **The model is pinned by hand.** A model change is a maintainer
  decision ([flows](../architecture/flows.md#models)).
- **Every pin has an update path.** `tests/test_hive_pins.py` fails when
  `builder.yml` (anywhere but a `uses:` line) or the Dockerfile gains a
  version, commit SHA or digest that the script,
  Dependabot or the manual list doesn't cover, or that CONTRIBUTING.md
  doesn't list.

The workflow opens its pull requests as hive-steward, as Release Please
does, so CI runs on them. Its token adds `workflows` write, since a bump
to `builder.yml` changes a workflow file.

## Consequences

- Docker Hub lists only a tag's current digest, so a proxy image tag that
  is pushed more often than every two weeks waits for a quiet spell.
- hive-steward needs the Workflows permission. Without it the token
  request fails and the run says so.
- The cacack/workflows mise refresh proposal could take over the mise pin
  later; it doesn't cover a workflow's env or a checksum.
