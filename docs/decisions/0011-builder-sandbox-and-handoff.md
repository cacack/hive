# 0011: The Builder works in a sandbox and hands a patch to a script

Status: proposed, 2026-12-11. Accepted once the spike below confirms the
sandbox works on GitHub-hosted runners.

## Context

The Builder turns a `ready` issue into a pull request, and reworks it
when a review asks for changes. Unlike the Planner, it has to edit files,
run the tests and review its own work, so its think job needs Edit,
Write, Bash and subagents. Bash means the model, and anything that steers
it through issue text, review comments or repository content, can run
arbitrary code on the runner.

Under [0002](0002-think-act.md) the AI must never hold a write token. In
the think job, code run through Bash could reach:

- the job's `GITHUB_TOKEN`, read-only;
- the GitHub OIDC identity token, which `claude-code-action` writes to a
  file under `RUNNER_TEMP`, and the `ACTIONS_ID_TOKEN_REQUEST_*` variables
  that mint new ones. Either buys Claude API spend under the federation
  rule;
- the network.

The App key that can push never enters the think job
([0006](0006-app-identity-for-act-jobs.md)), so the risks are spend,
exfiltration of what the job can read, and a harmful patch.

## Decision

### The development environment is declared with mise

A repository that uses the Builder declares its toolchain and two tasks in
`mise.toml`:

- `[tools]` pins the tool versions (the language's own lockfile still
  pins dependencies).
- `setup` installs dependencies.
- `test` runs the test suite, with no network.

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
2. **think** (AI, read-only token):
   - Checks out the default branch, or the pull request's branch for
     rework, and records the base SHA.
   - Installs the toolchain with mise and runs `mise run setup` **before**
     the AI starts. This is reviewed code from the default branch, and
     it's the only network access tools and dependencies get.
   - Runs Claude Code with Read, Glob, Grep, Edit, Write, Bash, Agent and
     Skill. Bash, including every subagent's, runs inside Claude Code's
     sandbox: writes only inside the workspace, no reads under
     `RUNNER_TEMP`, no network.
   - Loads the charter from hive and the maintainer's public plugins from
     `cacack/claude-code-plugins` at a commit pinned in hive, the same way
     hive pins itself ([0004](0004-pinned-checkout.md)).
     `--setting-sources user` stays, so the repository's `.claude/`
     settings and hooks can't loosen the sandbox or the tool list.
   - The session builds, runs `mise run test`, runs one panel review, and
     addresses the valid findings that aren't nitpicks. That's one review
     round per run. The self-review is for quality, and is a claim, not a
     check: the session is grading its own work.
   - For rework, the context also holds the pull request's review
     comments, as data.
   - Harden Runner blocks job egress except the Claude API and the hosts
     checkout and setup need. A sandbox escape still can't phone home.
   - A step after Claude, not the model, writes the patch with
     `git diff --binary <base>` and uploads it with the structured output
     (summary, the acceptance criteria it claims, tests run, review
     findings addressed and declined). The model never writes the patch
     file directly.
3. **act** (no AI, Builder App token):
   - Runs the **PR preflight** (below). Any failure stops the push.
   - Pushes `hive/issue-<n>`. For a new build it opens a pull request with
     `Closes #<n>` and a body rendered from the fields, and moves the
     issue to `in-review`. For rework it comments on the pull request with
     what changed.
   - Any failure: `needs-human`, with a reason the script wrote. To retry,
     a maintainer removes it and adds `ready` or `rework` again.

### PR preflight

The PR preflight is a script, with no AI, that runs before anything is
pushed. It checks security, not quality: whether the change is good is the
Inspector's and CI's question. The checks:

- The patch applies to the recorded base.
- It has no binaries, symlinks, submodules or mode changes, and stays
  under size limits.
- It touches no protected path. The floor is `.github/` (which covers the
  hive overlay) and `mise.toml`; callers add their own, such as
  dependency manifests.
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

## Spike before building

Each one is checked on a real GitHub-hosted runner, not assumed:

1. Claude Code's sandbox runs on `ubuntu-latest`. Ubuntu 24.04 restricts
   unprivileged user namespaces, which bubblewrap may need.
2. In the sandbox, Bash, including a subagent's, can't read the identity
   token file, can't reach the network, and fails cleanly when it tries.
3. After `mise install` and `mise run setup`, `mise run test` passes in
   the sandbox with no network, and mise doesn't try to download anything.
4. The panel review runs in the sandbox, and the run's cost and turns are
   recorded.
5. Harden Runner in `block` mode with the allowlist still lets the action
   exchange the OIDC token and call the Claude API, and lets mise install.

If (1) or (2) fails, the fallback is no Bash for the model. A separate job
with no AI and no secrets runs the tests on the patch, and the pull
request opens as a draft with the result. That's a weaker Builder, but the
same boundary.

## Consequences

- A prompt injection that steers the Builder can produce a bad patch. The
  PR preflight, CI, the Inspector and (until the gates exist) a
  maintainer's merge stand between it and the default branch.
- `.github/` and `mise.toml` can never change through the Builder. Those
  changes stay with people.
- Each repository that adopts the Builder adds a `mise.toml` first, and
  its CI moves onto the same tasks.
- Builder runs cost much more than Planner runs, more so with a panel
  review. Each run's cost goes into its record, and the workspace spend
  limit caps the total.
- The Builder App's key is a second stored secret, held per repository in
  an environment and used only in act jobs.
