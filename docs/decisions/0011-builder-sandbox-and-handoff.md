# 0011: The Builder works in a sandbox and hands a patch to a script

Status: proposed, 2026-12-11. Accepted once the spike below confirms the
sandbox works on GitHub-hosted runners.

## Context

The Builder turns a `ready` issue into a pull request. Unlike the Planner,
it has to edit files and run the tests, so its think job needs Edit, Write
and Bash. Bash means the model, and anything that steers it through issue
text or repository content, can run arbitrary code on the runner.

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

The Builder is the Planner's three jobs plus a claim.

1. **gate** (no AI, read-only): goes on only if the issue is open, holds
   `ready`, has no `agent-stop` or `needs-human`, has no open pull request
   from the Builder, and the timeline shows `ready` was last added by an
   account with write access that isn't a bot. Then **claim** (no AI,
   `GITHUB_TOKEN` with issues write) swaps `ready` for `in-progress`.
   Labels set with `GITHUB_TOKEN` start no workflows, so nothing loops.
2. **think** (AI, read-only token):
   - Checks out the default branch and records its SHA as the base.
   - Runs the caller's `setup-command` (for example
     `uv sync --locked --extra dev`) **before** the AI starts. That's
     reviewed code from the default branch, and it's the only network
     access dependencies get.
   - Runs Claude Code with Read, Glob, Grep, Edit, Write and Bash. Bash
     runs inside Claude Code's sandbox: writes only inside the workspace,
     no reads under `RUNNER_TEMP`, no network.
   - Harden Runner blocks job egress except the Claude API and the hosts
     checkout and setup need. A sandbox escape still can't phone home.
   - A step after Claude, not the model, writes the patch with
     `git diff --binary <base>` and uploads it with the structured output
     (summary, the acceptance criteria it claims, tests it ran). The model
     never writes the patch file directly.
3. **act** (no AI, Builder App token):
   - Checks that the patch applies to the recorded base, has no binaries,
     symlinks or mode changes, and stays under size limits.
   - Checks that it touches no protected path. The floor is `.github/`,
     which covers the hive overlay; callers add their own, such as
     dependency manifests. The App also lacks the `workflows` permission,
     so GitHub itself refuses workflow edits.
   - Checks the structured fields with the Planner's plain-text rules.
   - Pushes `hive/issue-<n>` and opens a pull request with `Closes #<n>`
     and a body rendered from the fields. Moves the issue to `in-review`.
   - Any failure: `needs-human` with a reason the script wrote. To retry,
     a maintainer removes it and adds `ready` again.

**One App per role, shared by every hive repository.** `hive-builder` has
Contents, Pull requests and Issues write, and nothing else. A separate
Inspector App comes later, so a required review from it can never be
satisfied by the Builder. The key lives in a `hive-builder` environment in
each repository, so only jobs that name that environment can read it.

CI on the pull request is the test run that counts. A green run in the
think job is the Builder's claim, not proof.

**Out of scope for v0.3:** reworking a pull request after review (that's
for the Inspector, v0.4), merging, issues whose output isn't a patch
(spikes), and pull requests that span repositories.

## Spike before building

Each one is checked on a real GitHub-hosted runner, not assumed:

1. Claude Code's sandbox runs on `ubuntu-latest`. Ubuntu 24.04 restricts
   unprivileged user namespaces, which bubblewrap may need.
2. In the sandbox, Bash can't read the identity token file, can't reach
   the network, and fails cleanly when it tries.
3. With `uv sync` done first, the target repository's test suite passes in
   the sandbox.
4. Harden Runner in `block` mode with the allowlist still lets the action
   exchange the OIDC token and call the Claude API.

If (1) or (2) fails, the fallback is no Bash for the model. A separate job
with no AI and no secrets runs the tests on the patch, and the pull
request opens as a draft with the result. That's a weaker Builder, but the
same boundary.

## Consequences

- A prompt injection that steers the Builder can produce a bad patch. The
  act job's path and shape rules, CI, the Inspector and (until the gates
  exist) a maintainer's merge stand between it and the default branch.
- `.github/` can never change through the Builder. Those changes stay with
  people.
- Builder runs cost much more than Planner runs. Each run's cost goes into
  its record, and the workspace spend limit caps the total.
- The Builder App's key is a second stored secret, held per repository in
  an environment and used only in act jobs.
