# 0025: A rework merges the default branch first

Status: accepted, 2026-12-15. Answers cacack/hive#89. Refines
[0012](0012-rework-is-an-issue-state.md).

## Context

A rework checks out the Builder's pull request branch and only adds
commits. When the default branch has moved on and conflicts with the
branch, the Builder can't see the conflict, and its pull request stays
unmergeable. hive builds several issues at once, and they collide on
shared files such as the decision index and `CHANGELOG.md`: #86 needed a
person to merge the default branch by hand.

## Decision

- **The think job merges the default branch** into the rework's checkout
  before the session: a merge, never a rebase, so the commits already on
  the branch keep their hashes. The merge is committed locally, conflict
  markers and all, and is the base commit the session and the patch start
  from. The patch therefore holds only what the session wrote, and the PR
  preflight's rules (protected paths, size, secrets) apply to the
  resolution as to any other change.
- **The session resolves the conflicts.** The prompt lists the conflicted
  files; the Builder resolves them before the review points.
- **A conflict the session didn't resolve stops the push.** After the
  session, the runner lists the conflicted files that still hold a marker
  or that the session never changed from the merge commit: a
  modify/delete or binary conflict leaves no marker, and an untouched
  file there is git's pick, not a resolution. If any are listed, the
  preflight rejects: nothing is pushed, the issue gets `needs-human`, and
  the post names the files, even when the think job also failed. A
  half-merged branch is never pushed.
- **A default branch that changed a workflow file isn't merged.** GitHub
  refuses an App's push that updates `.github/workflows/`, a merge
  commit's included, and the Builder App has no `workflows` permission.
  When the default branch changed a file there since the branch forked,
  the think job skips the merge and the preflight rejects with
  `needs-human`, naming the files. Granting the permission would let the
  Builder's push change workflows, so a person merges instead.
- **The act job repeats the merge** on the base commit and checks that it
  gives the think job's tree before applying the patch. The commit it
  pushes is then a merge commit whose first parent is the branch head: a
  fast-forward, never a force.

## Consequences

- A rework ends with the branch up to date with the default branch, so a
  conflict between parallel builds no longer needs a person unless the
  session can't resolve it.
- The rework round's single commit is a merge commit that also carries
  the round's changes. `git log -p` hides a merge's diff by default; the
  pull request's diff and the Inspector's review still show it.
- A rework on a branch behind a workflow change always needs a person
  to merge first; hive's own repository changes its workflows often.
- A conflict in a protected path, such as `.github/`, can't be resolved
  by the Builder: the preflight rejects the resolution and a person takes
  over.
- The session sees the default branch's latest content, as any reviewer
  of the pull request would. It is data, as before.
