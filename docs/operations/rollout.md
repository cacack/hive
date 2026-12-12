# Rollout runbook

Two procedures: bring a repository onto hive, and move one that is
already on hive to a newer release. [USAGE.md](../../USAGE.md) says what
each role needs; this page says in what order, and what to check before
going on. When something goes wrong, see [the runbook](runbook.md).

Replace `OWNER/REPO` with the repository, and `vOLD` and `vNEW` with
release tags.

## Read a run's record

Both procedures check runs the same way. Every gate, act and sweep job
prints one `hive-record:` line
([run records](../architecture/overview.md#run-records)). Its `hive` field
is the version that ran, and `action` is what the run did:

```bash
gh run list --repo OWNER/REPO --workflow hive-planner.yml --limit 1
gh run view RUN_ID --repo OWNER/REPO --log | grep -o 'hive-record: .*'
```

## Bring a repository onto hive

Add one role at a time, in this order. Don't start a stage until the
checks of the one before it pass. The order follows the flow: each role
is started by the one before it, so a later role can't be tried without
the earlier ones.

| Stage | Set up | Checks before the next stage |
|---|---|---|
| 1. Planner and Reconciler | [USAGE steps 1 to 6](../../USAGE.md#1-set-up-claude-access) | A test issue gets a Planner comment and `triaged`. A run on an issue with `agent-stop` ends at the gate with nothing posted. A dry-run dispatch of the reconciler succeeds and its summary lists what you expect |
| 2. Builder | [USAGE step 7](../../USAGE.md#7-optional-add-the-builder), and `apps.builder` in [the policy file](../../USAGE.md#the-policy-file) | `ready` on a triaged issue yields a pull request and `in-review`. CI on that pull request runs the same `mise` tasks the Builder ran, and passes |
| 3. Inspector | [USAGE step 8](../../USAGE.md#8-optional-add-the-inspector), `apps.inspector`, and `merge.human_merge_paths` | The Builder's `in-review` starts the Inspector by itself. A review appears from the Inspector App, with `inspected` or `rework`. A pull request touching a listed path gets `human-merge` |
| 4. Judge | [USAGE step 9](../../USAGE.md#9-optional-add-the-judge), `apps.judge`, and `merge.ordinary = "human"` | The Inspector's `inspected` starts the Judge by itself. A ruling comment appears, and with `"human"` the pull request gets `human-merge` and is not merged |

Rules that hold at every stage:

- **Pin every caller to one release.** Take the commit SHA the way
  [the upgrade procedure](#move-a-repository-to-a-newer-release) does.
- **Add the policy file with the Builder, and keep it complete.** A
  missing key grants nothing, so a role added without its `apps.*` key
  is ignored by the others. Watch the first run after each edit: an
  invalid file stops every role.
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

To back out a role, disable its caller workflow
([stop the hive](runbook.md#stop-the-hive-on-a-whole-repository)) and
remove its `apps.*` key, so nothing trusts an App that no longer runs.

## Move a repository to a newer release

One SHA in a caller pins a role's workflow, charter, schema and
validator together ([0004](../decisions/0004-pinned-checkout.md)). Each
caller has its own pin, so an upgrade is one pull request that moves all
of them.

### Before

1. **Read what changed.** Open
   `https://github.com/cacack/hive/compare/vOLD...vNEW` and read
   `CHANGELOG.md` and `USAGE.md` in it. In USAGE, look at
   [the table of what each role needs](../../USAGE.md#what-each-role-needs)
   and each caller example: a new label, App permission, caller
   `permissions:` entry, input or secret is something the repository
   must have before the new pin runs.
2. **Check for inputs on their way out.**
   [Moving from caller inputs](../../USAGE.md#moving-from-caller-inputs)
   lists the deprecated ones and the one case that stops a run.
3. **Get the commit SHA** for the tag, and confirm it is the release's:

   ```bash
   gh api repos/cacack/hive/commits/vNEW --jq .sha
   gh release view vNEW --repo cacack/hive --json tagName,publishedAt
   ```

4. **Note the current SHA** from one caller. It is the way back.

### Change

5. Create whatever step 1 turned up (labels, permissions, secrets)
   first. Things the old pin doesn't use are harmless to it.
6. In one pull request, set every `uses: cacack/hive/...@<sha> # vNEW`
   under `.github/workflows/` to the new SHA and tag:

   ```bash
   grep -rn "cacack/hive/" .github/workflows/
   ```

   Every line must show the same SHA. Change nothing else in this pull
   request: no new policy keys, no new roles. If Dependabot opens one
   pull request per workflow, group them or make the change by hand, so
   no role is left on the old pin.
7. Merge. Issue and schedule events read workflows from the default
   branch, so the new pin runs from the next event.

### After

8. **Reconciler:** dispatch a dry run and read its summary.

   ```bash
   gh workflow run hive-reconciler.yml --repo OWNER/REPO -f dry-run=true
   ```

9. **Planner:** open a test issue, or wait for the next real one. It
   should end with a Planner comment and `triaged`.
10. **Each later role the repository runs:** watch its next run. Its log
    names the policy commit it read and warns about each ignored input.
11. **Version:** [the record](#read-a-runs-record) of each run above
    reports `"hive": "NEW"`.
12. Only now add policy keys or roles the new release brought, each in
    its own pull request, following
    [the onboarding stages](#bring-a-repository-onto-hive).

### Go back

Revert the pull request from step 6, which restores the SHA noted in
step 4. First remove any policy key added in step 12: validation is
strict, and a role on the older pin stops at a key it doesn't know.
Labels and permissions added in step 5 can stay.

If runs are failing and the revert has to wait for review,
[stop the hive on the repository](runbook.md#stop-the-hive-on-a-whole-repository)
in the meantime.
