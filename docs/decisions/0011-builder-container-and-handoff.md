# 0011: The Builder works in a container and hands a patch to a script

Status: accepted, 2026-12-11. A spike on GitHub-hosted runners backs each
part (results below). Built in v0.3; rework comes in a follow-up release.
[0033](0033-builder-credential-proxy.md) replaces the "Credentials" part:
the token no longer reaches the container.

## Context

The Builder turns a `ready` issue into a pull request, and reworks it
when a review asks for changes. Unlike the Planner, it has to edit files,
run the tests and review its own work, so its think job needs Edit,
Write, Bash and subagents. Bash means the model, and anything that steers
it through issue text, review comments or repository content, can run
arbitrary code.

Under [0002](0002-think-act.md) the AI must never hold a write token. On
the runner itself, code run through Bash could reach:

- the job's `GITHUB_TOKEN`, read-only;
- the GitHub OIDC identity token, which `claude-code-action` writes to a
  file under `RUNNER_TEMP`, and the `ACTIONS_ID_TOKEN_REQUEST_*` variables
  that mint new ones. Either buys Claude API spend under the federation
  rule;
- the network.

Claude Code's own Bash sandbox was tried first and doesn't hold on
GitHub-hosted runners. It needs a user namespace inside bubblewrap's,
which the runners refuse even with AppArmor's restrictions lifted. The
setting that makes it start, `enableWeakerNestedSandbox`, is documented by
Claude Code as letting a sandboxed command undo the write denies and as
exposing the host `/proc`. It works, but it isn't a boundary. Claude
Code's docs recommend a container or VM for CI.

## Decision

### The development environment is declared with mise

A repository that uses the Builder declares its toolchain and its tasks in
`mise.toml`:

- `[tools]` pins the tool versions (the language's own lockfile still
  pins dependencies).
- `setup` installs dependencies.
- `test` runs the test suite, with no network.
- `lint`, optional, runs the linter, with no network. The Builder runs it
  when the repository has it.

The Builder, CI and a maintainer's machine run the same tasks, so "how to
test this repository" has one definition. `mise.toml` is a protected path
(below), so the Builder can't redefine what passing means.

### Jobs

The Builder is the Planner's three jobs plus a claim.

1. **gate** (no AI, read-only): goes on only for one of these, with no
   `agent-stop` or `needs-human`:
   - **build:** an open issue holding `ready`, with no open pull request
     from the Builder, where the timeline shows `ready` was last added by
     an account with write access that isn't a bot;
   - **rework:** an open Builder pull request holding `rework`, added by an
     account with write access or by the Inspector App, under the round
     cap (below).

   Then **claim** (no AI, `GITHUB_TOKEN` with issues and pull requests
   write) swaps `ready` for `in-progress`, or removes `rework`. Labels set
   with `GITHUB_TOKEN` start no workflows, so nothing loops.
2. **think** (AI in a container; the runner holds a read-only token):
   see [The think job's container](#the-think-jobs-container).
3. **act** (no AI, Builder App token):
   - Runs the **PR preflight** (below). Any failure stops the push.
   - Pushes `hive/issue-<n>`. For a new build it opens a pull request with
     `Closes #<n>` and a body rendered from the fields, and moves the
     issue to `in-review`. For rework it comments on the pull request with
     what changed.
   - Any failure: `needs-human`, with a reason the script wrote. To retry,
     a maintainer removes it and adds `ready` or `rework` again.

### The think job's container

Scripts on the runner (no AI) prepare everything, and Claude runs only
inside a container:

- **Image:** a pinned base, a pinned Claude Code version and a pinned
  mise, running as a non-root user whose uid matches the runner's, with a
  git identity set (`hive-builder`).
- **Setup, before the AI:** the workspace is the default branch, or the
  pull request's branch for rework, with the base SHA recorded on the
  runner. A first container run, with network, does `mise install` and
  `mise run setup`. Tool and package caches live in volumes, so the AI's
  run needs no network for them. The image trusts the workspace's
  `mise.toml` for both runs, and a check before the AI starts fails the
  run if the session couldn't load it.
- **Network:** the AI's container sits on an internal Docker network with
  no route out and no DNS. Its only peer is hive's egress proxy (a short
  script), which allows HTTPS `CONNECT` to the Claude API and refuses
  everything else, with a log line for each request.
- **Credentials:** a script on the runner exchanges the job's OIDC token
  for a Claude API token (about ten minutes long), and re-exchanges every
  four minutes. The token reaches the container as a read-only mounted
  file, read through Claude Code's `apiKeyHelper`. The container never
  sees `GITHUB_TOKEN`, the OIDC request variables, `RUNNER_TEMP` or the
  Docker socket.
- **Tools:** Read, Glob, Grep, Edit, Write, Bash, Agent and Skill, with no
  sandbox inside the container. The container is the boundary.
- **Plugins:** hive's charter and the maintainer's public plugins from
  `cacack/claude-code-plugins`, at a commit pinned in hive
  ([0004](0004-pinned-checkout.md)), mounted read-only.
- **The session** builds, runs `mise run test` and any `lint` task, runs
  one panel review, and addresses the valid findings that aren't nitpicks. That's one review
  round per run. The self-review is for quality, and is a claim, not a
  check: the session is grading its own work. For rework, the context
  also holds the pull request's review comments, as data.
- **The patch:** after the container exits, a script on the runner, not
  the model, writes `git diff --binary <base>` and uploads it with the
  structured output (summary, the acceptance criteria it claims, tests
  run, review findings addressed and declined).
- **Harden Runner** blocks the runner's own egress except the hosts that
  setup and the token exchange need.

### PR preflight

The PR preflight is a script, with no AI, that runs before anything is
pushed. It checks security, not quality: whether the change is good is the
Inspector's and CI's question. The checks:

- The patch applies to the recorded base.
- It has no binaries, symlinks, submodules or mode changes, and stays
  under size limits.
- It touches no protected path. The floor is `.github/` (which covers the
  hive overlay), `mise.toml`, and Claude Code's own configuration
  (`.mcp.json`, `.claude/`), since other roles check out the Builder's
  branch; callers add their own, such as dependency manifests.
- **No secrets in its content.** Anything the model can read, it can write
  into a file, so the patch is an exfiltration channel to a public pull
  request. A pinned secret scanner runs on the patch, plus patterns for
  the tokens this job handles (Claude API tokens, JWTs, GitHub tokens).
- The structured fields pass the Planner's plain-text rules.

Pushing is the point of no return: once a branch exists, CI runs its code
with the repository's CI permissions. So these rules live in code, before
the push. A model reviewer, who can be talked into approving by text in a
diff, never enforces them. As a second guard, the App lacks the
`workflows` permission, so GitHub itself refuses workflow edits.

### Rework and the round cap

A pull request gets at most **two rework rounds** from the Builder. On a
third `rework`, the gate doesn't start the Builder. It hands the pull
request to the Judge, who rules either for one more round or for a
maintainer. Until the Judge exists, the third request adds `needs-human`.
Rounds are counted from the pull request's timeline, not stored.

### Identity

**One App per role, shared by every hive repository.** `hive-builder` has
Contents, Pull requests and Issues write, and nothing else. GitHub
enforces the permissions, so a Builder can't act beyond them even if
steered. A separate Inspector App comes with v0.4, so a required review
from it can never be satisfied by the Builder. The key lives in a
`hive-builder` environment in each repository, so only jobs that name
that environment can read it.

CI on the pull request is the test run that counts. A green run in the
think job is the Builder's claim, not proof.

**Out of scope for v0.3:** the Inspector itself (its own decision: hive's
own role, or an outside reviewer that follows hive's contract), merging,
issues whose output isn't a patch (spikes), and pull requests that span
repositories.

## Spike results

Run on `ubuntu-latest` from a spike branch, under a federation rule that
allows only that branch and workflow, building mcp-server-zwave-js-ui
issue #45 without pushing anything.

| Check | Result |
|---|---|
| Claude Code's sandbox | Fails closed: every Bash call refused ("nested userns is capability-restricted"); with dependencies missing, Claude refused to start |
| Read tool on the identity token, with a deny rule | Denied |
| `enableWeakerNestedSandbox` | Runs, but documented as undoing write denies; rejected |
| Harden Runner `block` with an allowlist | Token exchange, Claude API and mise installs work |
| Exchanged token in the container | Accepted through `apiKeyHelper`; lifetime about ten minutes |
| A session longer than one token | 875 s, re-exchanged every four minutes; the last call used a refreshed token |
| Container environment | No tokens, no `GITHUB_*` or `ACTIONS_*`, no `RUNNER_TEMP`, no Docker socket |
| Container network | No DNS, no direct route; the proxy allowed only the Claude API and refused GitHub, PyPI and others |
| `mise run test` in the container, offline | 70 passed |
| Full build with one panel review | Implemented, tests run in the session, committed as `hive-builder`; six reviewers ran, one finding addressed and one declined with a reason; about $0.37 |

## Consequences

- A prompt injection that steers the Builder can produce a bad patch. The
  PR preflight, CI, the Inspector and (until the gates exist) a
  maintainer's merge stand between it and the default branch.
- The model holds a Claude API token for the length of its run. A steered
  model could spend it, through the proxy, until the run ends and the
  token expires. The workspace spend limit caps that. The proxy can't see
  inside TLS, so the Claude API is also a way out for data, but the only
  data inside is the public repository and that token.
- `.github/` and `mise.toml` can never change through the Builder. Those
  changes stay with people.
- Each repository that adopts the Builder adds a `mise.toml` first, and
  its CI moves onto the same tasks.
- The think job no longer uses `claude-code-action`. hive runs `claude -p`
  itself, and owns the image, the proxy and the token exchange.
- Builder runs cost much more than Planner runs, more so with a panel
  review. Each run's cost goes into its record.
- The Builder App's key is a second stored secret, held per repository in
  an environment and used only in act jobs.
- Later hardening, not needed for v0.3: publish the image with a
  provenance attestation instead of building it each run, and sign the
  patch in the think job so the act job can verify where it came from.
