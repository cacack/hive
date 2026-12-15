# Rollout runbook

Two procedures: bring a repository onto hive, and move one that is
already on hive to a newer release. [USAGE.md](../../USAGE.md) says what
each role needs; this page says in what order, and what to check before
going on. When something goes wrong, see [the runbook](runbook.md).

Replace `OWNER/REPO` with the repository, and `vOLD` and `vNEW` with
release tags such as `v0.5.3`.

## Read a run's record

Both procedures check runs the same way. Every run prints one
`hive-record:` line ([run records](../architecture/overview.md#run-records)):
a role's gate job prints it when the gate skips the run, otherwise its act
job does, and the reconciler's sweep job always does. Its `hive` field is
the version that ran, without the tag's `v` (`"hive": "0.5.3"`). A role's
`action` is what the run did; the reconciler lists one `action` per issue
under `decisions`.

```bash
gh run list --repo OWNER/REPO --workflow hive-ROLE.yml --status success --limit 1
gh run view RUN_ID --repo OWNER/REPO --log | grep 'hive-record: '
```

A run listed as skipped never started a job (the caller's `if:` didn't
match the event) and has no record. Each line starts with the job's name. Read the record only from a gate,
act or sweep job. A think job's log holds whatever the model printed, so
a `hive-record:` line there proves nothing.

## Bring a repository onto hive

Add one role at a time, in this order. Don't start a stage until the
checks of the one before it pass. The order follows the flow: each role
is started by the one before it, so a later role can't be tried without
the earlier ones.

| Stage | Set up | Checks before the next stage |
|---|---|---|
| 1. Planner and Reconciler | [USAGE steps 1 to 6](../../USAGE.md#1-set-up-claude-access) | A test issue gets a Planner comment and `triaged`. A run on an issue with `agent-stop` ends at the gate with nothing posted. A dry-run dispatch of the reconciler succeeds and its summary lists what you expect |
| 2. Builder | [USAGE step 7](../../USAGE.md#7-optional-add-the-builder), and `apps.builder` and `builder.setup_hosts` in [the policy file](../../USAGE.md#the-policy-file). Check the setup hosts before the first run (rule below) | `ready` on a triaged issue yields a pull request and `in-review`. CI on that pull request runs the same `mise` tasks the Builder ran, and passes. A dry-run dispatch of the reconciler after that lists no flag for the issue: the Builder doesn't read `apps.builder` itself, so a missing or misspelled slug shows up only as the reconciler flagging `in-review` |
| 3. Inspector | [USAGE step 8](../../USAGE.md#8-optional-add-the-inspector), `apps.inspector`, and `merge.human_merge_paths` | The Builder's `in-review` starts the Inspector by itself. A review appears from the Inspector App, with `inspected` or `rework`. A pull request touching a listed path gets `human-merge` |
| 4. Judge | [USAGE step 9](../../USAGE.md#9-optional-add-the-judge), `apps.judge`, and `merge.ordinary = "human"` | The Inspector's `inspected` starts the Judge by itself. A ruling comment appears from the Judge App, and nothing is merged. A merge ruling puts `human-merge` on the pull request; a rework ruling puts `rework` on the issue; a ruling that a person decides puts `needs-human` on the issue |

Rules that hold at every stage:

- **Pin every caller to one release.** Take the commit SHA the way
  [the upgrade procedure](#move-a-repository-to-a-newer-release) does.
- **Add the policy file with the Builder, and keep it complete.** A
  missing key grants nothing, so a role added without its `apps.*` key
  is ignored by the others. Watch the first run after each edit: an
  invalid file stops every role that reads it, which is all but the
  Planner.
- **Check the setup hosts before the first Builder run.** Every host
  that `mise install` and `mise run setup` reach must be on hive's fixed
  list or in `builder.setup_hosts`
  ([USAGE step 7](../../USAGE.md#7-optional-add-the-builder)). A dry-run
  dispatch of the Builder whose setup step passes shows it; the caller
  must pass hive's `dry-run` input through, and the run still pays for a
  session. A missing host fails the step with `Connection refused`
  ([runbook](runbook.md#egress)).
- **See one rejection before trusting a role.** A role is working when
  it has also refused something: an `agent-stop` skip, a `needs-human`
  hold, a `rework`, or a `human-merge`. The checks above include one for
  most stages; note the run that showed it.
- **Leave `merge.ordinary` at `"human"`.** Turning automatic merges on
  is a separate decision, made after the Judge's rulings have matched
  yours for a while.
- **If you collect run records, add each new caller workflow to the
  collector when you add the role.** Actions deletes logs, so a workflow
  added late loses its early records.

To back out a role, start from the last stage added: the Judge before
the Inspector, the Inspector before the Builder. A role left running
after the one that feeds it is gone has nothing to act on. Stop the role
with `hive-stop:ROLE`
([stop the hive](runbook.md#stop-the-hive-on-a-whole-repository)) or
disable its caller workflow with `gh workflow disable`, finish
or close the issues it has in flight, then remove its `apps.*` key, so
nothing trusts an App that no longer runs. Removing the key first has a
cost: the reconciler stops trusting the state labels that App already
set, and flags each open issue that carries one with `needs-human`.

## Move a repository to a newer release

One SHA in a caller pins a role's workflow, charter, schema and
validator together ([0004](../decisions/0004-pinned-checkout.md)). Each
caller has its own pin, so an upgrade is one pull request that moves all
of them.

cacack/hive moves first. It runs its own roles
([0018](../decisions/0018-hive-on-hive.md)), so a new release is tried
there before anywhere else. Move another repository once hive's
[After](#after) checks have passed on that release.

### Before

1. **Read what changed.** Open
   `https://github.com/cacack/hive/compare/vOLD...vNEW` and read
   `CHANGELOG.md` and `USAGE.md` in it. In USAGE, look at
   [the table of what each role needs](../../USAGE.md#what-each-role-needs)
   and each caller example. Sort what is new into two lists:
   - **Repository side:** labels, App permissions, environments and
     their secrets. These must exist before the new pin runs.
   - **Caller file:** a `permissions:` entry, a `with:` input or a
     `secrets:` line, and whether the new release requires it.
2. **Check for inputs on their way out.**
   [Moving from caller inputs](../../USAGE.md#moving-from-caller-inputs)
   lists the deprecated ones and the one case that stops a run.
3. **Get the commit SHA** the tag points to, and check the tag is a
   published release:

   ```bash
   gh api repos/cacack/hive/commits/vNEW --jq .sha
   gh release view vNEW --repo cacack/hive --json tagName,publishedAt
   ```

   The second command shows no SHA. What ties the tag to its commit is
   that only an admin can move a release tag
   ([0009](../decisions/0009-steward-creates-release-tags.md)).
4. **Note the current SHA** from one caller, and that the caller files
   as they are now work with it. Together they are the way back.

### Change

5. Create the repository-side list from step 1 first. A label, secret
   or App permission the old pin doesn't use is harmless to it.
6. In one pull request, set every `uses: cacack/hive/...@<sha> # vNEW`
   under `.github/workflows/` to the new SHA and tag:

   ```bash
   grep -rn "uses: cacack/hive/" .github/workflows/
   ```

   Every line must show the same SHA. The same pull request carries
   what the new release **requires** in a caller file: a required input
   or secret, or a `permissions:` entry. These can't go in earlier,
   because GitHub rejects a caller that passes an input or secret its
   pinned workflow doesn't declare. Change nothing else: no optional
   inputs, no removed inputs, no new policy keys, no new roles. If
   Dependabot opens one pull request per workflow, group them or make
   the change by hand, so no role is left on the old pin.
7. Merge. Issue and schedule events read workflows from the default
   branch, so the new pin runs from the next event.

### After

8. **Reconciler:** dispatch a dry run and read its summary. It is the
   first role to read the policy file on the new pin, so also find the
   policy line in its log (see
   [the policy file](../../USAGE.md#the-policy-file)). A repository with
   a policy file prints `policy: read .github/hive/hive.toml at <sha>`.
   A repository without one prints `policy: no .github/hive/hive.toml on
   the default branch at <sha>; using the caller inputs`. Expect the
   one that matches the repository. The `no` line on a repository that
   has a policy file means the file is not on the default branch yet,
   for example it is still on an unmerged branch. The `read` line on a
   repository that has none means a file is on the default branch that
   you did not expect.

   ```bash
   gh workflow run hive-reconciler.yml --repo OWNER/REPO -f dry-run=true
   ```

   A dry run is enough for this check. To see a real sweep on the new
   pin without waiting for the schedule, dispatch it with
   `-f dry-run=false` instead.

9. **Planner:** open a test issue, or wait for the next real one. It
   should end with a Planner comment and `triaged`.
10. **Each later role the repository runs:** watch its next run. Its log
    names the policy commit it read and warns about each ignored input.
    Don't dispatch the Judge by hand on a pull request it ruled on
    before the upgrade: it recognizes its own ruling by a marker that
    includes the hive version, so it would rule on that commit again.
11. **Version:** [the record](#read-a-runs-record) of each run above
    reports the new version, which is `vNEW` without the `v`.
12. Only now make the optional changes the new release brought, each in
    its own pull request: new policy keys, optional caller inputs,
    removing deprecated inputs, and new roles following
    [the onboarding stages](#bring-a-repository-onto-hive). Keep a list
    of these pull requests. Going back undoes them.

### Go back

Going back means restoring the caller files and the policy file to
what the old pin expects, not only the SHA. A caller that keeps an input
the old pin doesn't declare is rejected, and one that has lost an input
the old pin needs runs without it.

1. Revert every pull request from step 12, newest first. That puts back
   inputs you removed, takes out inputs you added, and removes policy
   keys the old pin doesn't know. Validation is strict, and a role on
   an older pin stops at an unknown key.
2. Revert the pull request from step 6, which restores the SHA noted in
   step 4.
3. Run the [After](#after) checks again. The record should report the
   old version.

Labels, secrets and App permissions added in step 5 can stay.

Going back to a release before v0.5.3 needs more care: those releases
never read the policy file. Paths in `builder.protected_paths` and
`merge.human_merge_paths` protect nothing there unless the callers pass
them again as `protected-paths` and `human-merge-paths`, and nothing
warns when they are missing. Check the reverted callers against
[the input table](../../USAGE.md#moving-from-caller-inputs) before
merging.

If runs are failing and the revert has to wait for review,
[stop the hive on the repository](runbook.md#stop-the-hive-on-a-whole-repository)
in the meantime.
