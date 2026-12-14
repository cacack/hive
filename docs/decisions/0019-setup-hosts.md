# 0019: A repository lists the hosts its setup needs

Status: accepted, 2026-12-13. Answers cacack/hive#79. Adds to
[0011](0011-builder-container-and-handoff.md); it does not supersede it.

## Context

The Builder's think job runs Harden Runner in block mode
([0011](0011-builder-container-and-handoff.md)). The runner reaches only a
fixed list of hosts written in hive's `builder.yml`: the Claude API,
GitHub, mise, PyPI and what the job itself needs. The setup step
(`mise install`, then `mise run setup`) runs under that list.

The list fits a Python repository and little else. On a Go repository,
`mise install` could not download the toolchain, and the setup step
failed with `Connection refused`. Go comes from `dl.google.com`, and its
modules from `proxy.golang.org` and `sum.golang.org`. None is on the list.

A caller had no way to change that. The list was the same for every
repository, whatever its toolchain.

## Decision

- **A policy key, `builder.setup_hosts`, lists the extra hosts.** It is a
  list of strings in `.github/hive/hive.toml`, default `[]`, read by the
  Builder. The schema is in [USAGE](../../USAGE.md#the-policy-file).
- **An item is a lowercase hostname and nothing else.** A port, a
  wildcard, a scheme, a path or an IP address is an error, under the
  strict validation of [0016](0016-policy-file.md). So is a name with one
  label, or one whose last label is not letters only, which rules out an
  internationalized top-level domain; none has been needed yet.
- **hive fixes the port.** Each host is allowed on HTTPS, port 443. A
  repository names where setup may go, never how.
- **It is read from the default branch only,** like the rest of the
  policy. The gate job resolves it, and the think job adds the hosts to
  Harden Runner's allowed endpoints.
- **The fixed list stays as the floor.** The key adds to it. No value
  removes a host from it.
- **The job checks that the block still holds.** After setup, a step
  tries a host that is on no list, and fails the job if the connection
  succeeds.

### Rejected: add each ecosystem's hosts to the fixed list

hive could keep one list in `builder.yml` and grow it: Go's hosts now,
npm's and Cargo's later. Then every ecosystem needs a hive release
before a repository can use the Builder, and every caller's runner can
reach hosts its repository never uses. A list per repository keeps each
one's egress as narrow as its toolchain.

## Consequences

- A repository with a toolchain outside the fixed list can run the
  Builder by listing its hosts, with no change to hive.
- The hosts are open to the runner for the whole think job, not only
  during the setup step. Harden Runner's policy is set once per job. From
  just after setup until the job ends, the runner also holds the Claude
  API token. So nothing from the repository may run on the runner itself
  after setup: the session runs in its container, and every later runner
  step is hive's own. A step that breaks this rule could reach these
  hosts with the token in hand.
- The session container's egress is unchanged. The AI still sits on an
  internal network whose proxy allows only the Claude API
  ([0011](0011-builder-container-and-handoff.md)); no host in the list is
  reachable from it.
- The Builder cannot change the list. The file is under `.github/`, which
  the PR preflight refuses, and it is read from the default branch, so a
  pull request never sets the hosts for its own run.
- Whoever can merge to the default branch can widen the runner's egress.
  The policy file deserves the same review as a workflow.
- A host that serves or fetches arbitrary content is a way out for data.
  A package index is one. So is a module proxy, which fetches any module
  path from the origin the path names. Setup runs the repository's tasks
  with the workspace mounted, and on a rework the workspace is the
  Builder's branch: `mise.toml` is protected, but a script its tasks call
  may be one the Builder wrote. Such a script can send out the workspace
  and the run's context file (the issue and review text). The setup
  container holds no token, so that is all it can send. On a public
  repository none of it is secret. A private repository that lists such a
  host accepts that a steered Builder could leak its contents.
- The check after setup shows only that a host on no list is refused. It
  says nothing about what a listed host passes on.
- The key is unknown to a role on an older pin, and an unknown key stops
  the run ([0016](0016-policy-file.md)). A repository moves all its pins
  before it adds the key.
- A setup that reaches a host on neither list still fails, with
  `Connection refused` in the setup step's log. The fix is one line in
  the policy file.
