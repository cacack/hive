# Runbook

How to keep work moving, and what to do when a run stops, holds or
surprises you. To add hive to a repository or move it to a newer release,
see [the rollout runbook](rollout.md).

## Keep work moving

The hive does the work; a maintainer chooses what it works on and merges
what it makes ([the beekeeper](../architecture/model.md#the-beekeeper-a-maintainer-outside-the-hive)).
Check these in order, most stuck first:

1. **Stuck:** issues with `needs-human`. The hive's comment says why;
   the sections below say what to do.
2. **Waiting on you:** pull requests with `human-merge`, and any the
   Judge held. With `merge.ordinary = "human"`, as on hive itself
   ([0018](../decisions/0018-hive-on-hive.md)), every pull request ends
   here.
3. **Shipping:** a hive release newer than the repository's pins
   ([rollout](rollout.md)). On hive itself, also an open release pull
   request, and after it merges, the pull request that moves hive's own
   pins.
4. **In flight:** issues with `ready`, `in-progress`, `in-review`,
   `rework` or `inspected`. Keep one or two at a time. More only queue at
   step 2.
5. **Next:** add `ready` to a `triaged` issue. Before you do:
   - answer the Planner's questions on the issue, and check its
     acceptance criteria are what you want built;
   - check the change needs nothing under `.github/`, `mise.toml` or
     `builder.protected_paths`. The Builder can't push those; make that
     part by hand;
   - prefer high value and low effort (the `value:` and `effort:`
     labels).

When a spike's decision record merges, file its follow-up issue yourself
from the section the record gives for it. The Builder can't file issues,
so a spike's criteria ask only for that section.

The `beekeeper` skill gathers all of this in a Claude Code session and
proposes what to mark `ready` next. hive's own repository loads it; any
other installs it from hive's marketplace
([USAGE](../../USAGE.md#the-beekeeper-skill)). It adds `ready` only to
an issue you name.

To watch the flow without asking, open the board in a terminal pane:
`mise run board` in hive's own repository, and `/beekeeper:board` from the
plugin anywhere else ([USAGE](../../USAGE.md#the-board)). It shows To Do (`ready`), In Progress
(`in-progress`, `rework`), Verify (`in-review`, `inspected`, or built by a
merged pull request that said `Refs #N`, with evidence still to post) and
Done (completed in the last day), refreshed every minute. Red cards are
stopped (`agent-stop`, or a `hive-stop` label covering the role that
moves them next) or blocked (an open issue GitHub lists under "blocked
by", or one the body names as "Blocked by #N"); yellow ones wait on you (`needs-human`, or a
`human-merge` pull request the Judge has reached, or evidence due). Enter shows a card's
latest comment and `o` opens it in a browser. `v` switches to the
product owner's view of the work before `ready`: New (not yet triaged),
Questions (the Planner asked and no person has replied) and Groomed
(nothing left to answer), both highest value and lowest effort first; start
there with `--view po`.

## Stop the hive on one issue

Add `agent-stop`. Every role checks it at the gate and again before
acting. Remove it to allow runs again.

To quarantine an issue for good, such as one written to steer the hive:
add `agent-stop` and `spam`, then close and lock it. While `agent-stop`
is on, no role acts on the issue, a retry with `needs-triage` does
nothing, and its title is left out of what the Planner and the Explorer
read about other issues. `spam` makes the pre-screen hold the author's
later issues. Locking stops new comments. The issue stays as a record.

## Stop the hive on a whole repository

Create the `hive-stop` label
([0023](../decisions/0023-repository-stop-switch.md)):

```bash
gh label create hive-stop --repo OWNER/REPO --color 000000 --description "Every hive role stops in this repository"
```

Every role and the reconciler then end at the gate with nothing posted, and
a run already past its gate writes nothing from the Builder's claim job or
any act job. Each run's
log says `skip: the repository has the hive-stop label`. A think job that
is already running finishes but writes nothing; cancel it with
`gh run cancel` if you need it to stop sooner.

To stop one role only, create `hive-stop:ROLE` instead, where ROLE is
`planner`, `builder`, `inspector`, `judge`, `reconciler`, `product-owner`
or `explorer`. Any other name after the colon stops every role. Case
doesn't matter.

Check whether it is on:

```bash
gh label list --repo OWNER/REPO --search hive-stop
```

The search also lists lookalikes such as `hive-stopper`; only `hive-stop`
and `hive-stop:ROLE` are the switch. A run that can't read the switch
fails, and its failure report may still add `needs-human`.

Resume with `gh label delete hive-stop --repo OWNER/REPO --yes`. An issue
the Builder had claimed when it stopped keeps `in-progress`; remove that
and add `ready` again to rebuild it.

Who can remove the switch: anyone with write access to the repository,
and any token with `issues: write`, which hive gives only to jobs that
run no AI. A read-only token cannot (GitHub answers 403).

A caller whose reconciler workflow also starts on `label` events
([USAGE](../../USAGE.md#4-add-the-reconciler)) gets a run for every
change to the switch. Its summary and record say which label, what
happened and who did it, with a warning on the run. GitHub starts no
workflow for a change made with a workflow's own `GITHUB_TOKEN`, so the
record covers people and Apps only.

To stop the hive on every repository at once, disable the federation rule
in the Claude Console. That stops every think job, though not the scripts
around them.

## An issue got `needs-human`

The act job rejected the proposal or the think job failed. The hive
comment says why and links the run.

- **"label … does not exist"**: the model proposed a label the repository
  doesn't have. Usually harmless; consider clearer label descriptions or
  an overlay.
- **"… contains a link / @-mention / HTML"**: the proposal broke the
  plain-text floor. Read the issue for an injection attempt before
  retrying. The Planner, Builder and Inspector let an angle bracket or
  an at sign through inside a code span in a criterion, its evidence or note, a
  finding, its reason, title or detail, as in `` `pkg==<version>` ``. It
  must be one line with no backslash, no doubled or unpaired backtick,
  and no `<` outside the spans. The Builder and Inspector also check the
  whole rendered line, since backticks pair across the fields that share
  it. A harmless placeholder that misses those conditions is still
  reported as HTML or as an @-mention; rewording it in the issue
  (`VERSION`) and re-queuing clears it. Links and images are rejected
  even inside a span. An at sign outside a span is rejected, and so is
  one in a field that gets no exemption, such as a summary or the Judge's
  output.
- **"Planner: held by the pre-screen"**: the comment lists the checks that
  fired. Read the issue as data, then either release it (below), close it,
  or label it `spam` so the author's next issues are held too. Hidden
  characters, HTML comments or imitation of hive's comments deserve a
  careful read for an injection attempt. See
  [pre-screen](../architecture/pre-screen.md).
- **"the think job did not succeed"**: open the run. Authentication
  failures show their reason in the Console's authentication history.
- **"the Claude session ended with `…`"**: Claude Code's error type for
  the message that ended the session. `rate_limit`, `overloaded` and
  `server_error` usually pass: wait, then retry. `authentication_failed`
  points at the workspace's keys or federation. `invalid_request` or
  `model_not_found` points at the configured model.
- **"purchased credit balance is too low"** (`billing_error`): every role
  stops at once, using no tokens. The Claude workspace needs purchased
  credit; promotional credit doesn't cover Claude Code sessions. Add
  credit in the Console, then retry each held issue. Seen in
  [#111](https://github.com/cacack/hive/issues/111).
- **Reconciler: "waiting for the Planner since …"**: the issue sat in
  `needs-triage` past `stuck-after` while the sweep kept dispatching. Look
  at the Planner runs for that issue; usually they failed before the act
  job could report, or never started (an outage, a disabled workflow).
- **Reconciler: "state label … set by someone without triage access"**:
  check the issue's history for who added it. An issue template listing a
  state label is the usual cause; fix the template.
- **Reconciler: "conflicting state labels"**: decide which state is right
  and remove the others.
- **"Inspector: failed before posting a review"**, with the review on the
  pull request anyway: the review posted, but moving the issue from
  `in-review` failed. If the issue still has `in-review`, remove
  `needs-human` and dispatch the Inspector with the issue's number. It
  sees its own review on the head commit, posts no second one, and moves
  the issue to `inspected` or `rework` as that review decided. If
  `in-review` is already gone and neither label arrived, the gate won't
  run; add the label yourself: `rework` if the review requested changes,
  `inspected` otherwise.

To retry or release: remove `needs-human`, add `needs-triage`. Added by
a person with triage access, that also skips the pre-screen for the run,
except its checks for text the page does not show
([pre-screen](../architecture/pre-screen.md#release)).

### From the Builder ("stopped before pushing")

The PR preflight refused the patch, or the think job failed. Nothing was
pushed.

- **"… touches a protected path"**: the change needs `.github/`,
  `mise.toml` or a path in the policy file's `builder.protected_paths`.
  Make that part by hand, then retry.
- **"… looks like" a credential, or "the secret scanner flagged the
  patch"**: treat it as a possible exfiltration attempt. Download the
  `builder-result` artifact from the run and read the patch before
  anything else, and read the issue for an injection.
- **Size, binary, symlink or mode**: usually an over-broad change. Narrow
  the issue, then retry.
- **"the merge of the default branch left conflicts in …"**: a rework
  couldn't resolve the conflicts with the default branch in the files
  named. Merge the default branch into the pull request's branch yourself
  (a merge, not a rebase), resolve them, push, then retry with `rework`.
  A file listed with no markers in it is a modify/delete or binary
  conflict the session left as git staged it.
- **"the default branch changed workflow files …"**: the Builder App
  can't push a merge that updates `.github/workflows/`, so the rework
  didn't merge. Merge the default branch into the pull request's branch
  yourself, push, then retry with `rework`.
- **"the think job did not succeed"**: open the run. The Build step's log
  shows the session's result; the egress proxy's log lists every refused
  connection, and the credential proxy's every Claude API call and
  refused path.
- **"failed before pushing"**: the act job broke before
  its preflight, most often because the App secrets didn't arrive (the
  caller must pass them by name; see USAGE, step 7).

To retry: remove `needs-human` and `in-progress`, add `ready` (or
`rework`, if it was a rework).

### A comment the Builder didn't act on

The Builder, the Inspector and the Judge read the issue as it stood when
a person last added `ready` or `rework`
([0034](../decisions/0034-read-what-was-approved.md)). A comment written
or edited after that is left out, yours included. To have it read, add
`rework` once the pull request is open, or `ready` before it is.

If the title or body changed after that approval, the Builder stops
with "the issue is not as it was approved" and adds `needs-human`. The
comment names what changed. Read the issue as it is now, then remove
`needs-human` and add `ready`, or `rework` if the pull request is open.
A person adding `rework` counts as a rework round. If the change lands
after a gate has passed, that role's "Build context" step fails, the
run's page shows the reason as an error, and the Judge holds a merge
ruling.

Every role reads each text as its page shows it, so what a page hides
(an HTML comment, a link definition, an attribute) never reaches one.
If a role seems to have missed something you wrote, check that the page
shows it, and that you wrote it before the second you added the label:
the "Build context" step's log counts the comments it left out.

### "won't start another rework"

The pull request already had two rework rounds. Review it yourself: merge
it, fix it by hand, or close it and the issue. Decision
[0015](../decisions/0015-judge-rules-on-merge.md) gives this case to the
Judge; that part isn't built yet.

## A new issue got no Planner run

If more than `max-new-issues-per-hour` issues opened within an hour, the
later ones were deferred: the gate log says so. The reconciler starts
them after its grace period, `max-dispatch` per sweep.

Sweeps can run hours apart, because GitHub runs schedules late
([limits](../architecture/reconciler.md#limits)). To sweep now, dispatch
the caller's reconciler workflow with `dry-run` off.

## See what the reconciler did

Each sweep's job summary lists every issue it acted on, the action and the
reason, and counts of skipped issues by reason. To preview a sweep, dispatch
the caller with `dry-run` on. The `hive-record:` line at the end of the log
has every decision, skips included, as JSON
([run records](../architecture/overview.md#run-records)).

## Read what the model actually did

The think job's log includes the Claude Code session. Look for permission
denials (attempts to use tools outside Read, Glob, Grep) as a sign of
injection attempts.

## Egress

The Builder's think job runs Harden Runner in **block** mode, and its
container reaches only the credential proxy, which adds the Claude token
and forwards the Messages API
([0033](../decisions/0033-builder-credential-proxy.md)). The egress proxy
allows no host; its log lists every refused connection. The runner reaches hive's fixed hosts
plus those in the policy file's `builder.setup_hosts`
([USAGE](../../USAGE.md#the-policy-file)). A setup step that fails with
`Connection refused` on a download means a host is missing from that
list.

A failure earlier, in "Build the image, the network and the egress
proxy", is hive's own list, not the repository's: the image's base layers
come from Docker Hub before any repository setup runs, so
`builder.setup_hosts` can't fix it. A `DeadlineExceeded` or refused
request for a `docker.io/library/ubuntu` layer means Docker Hub sent the
download to a host hive doesn't list yet. Note the host named in the
error, report it to hive, and retry: Docker Hub picks the host per
request, so the next run may pass.

After setup, the step "Check that other hosts are still refused" requests
`https://example.com` from the same image and network, and fails the job
if the request completes. A failure there has two causes. If
`builder.setup_hosts` lists `example.com`, remove it. Otherwise the
runner's egress block is not working: stop the Builder on the repository
([above](#stop-the-hive-on-a-whole-repository)) and report it to hive
before running it again. The step's log names curl's exit code when the
host is refused.

Every other job still runs Harden Runner
in **audit** mode, which records outbound connections without blocking
them. Moving those to `egress-policy: block` with an allow list from the
Harden Runner insights is still to do.

## Costs

Each role has a turn limit and a job timeout
([the table](../architecture/flows.md#models)). The workspace spend limit
is the hard ceiling; check usage in the Console by workspace. Every run's
cost is also in its `hive-record:` line, including runs whose act job
failed.

## A pull request got `human-merge`

The Inspector's path rule found a change to a path the repository lists
as human-merge ([0014](../decisions/0014-human-merge-paths.md)): its
review names the paths. Review those parts yourself and merge by hand.
The label stays through later reworks; nothing merges it automatically.

## A requested review posted nothing

You dispatched the Inspector with a pull request number
([USAGE](../../USAGE.md#review-a-pull-request-on-request)) and no review
appeared. Open the run. No issue is labeled in this mode, so the run and
the pull request are the only places to look.

**The run succeeded, with the think and act jobs skipped.** The gate
refused. The run's summary page says why (`Inspector skipped pull request
#N: ...`), and the gate's log has the same reason on a `skip:` line:

- **"has not opted in to reviews of human pull requests"**: set
  `review.human_prs = true` in the policy file, after moving every hive
  pin.
- **"has not opted in to reviews of dependency bumps"**: the pull request
  is Dependabot's. Set `review.dependency_bumps = true` in the policy
  file, after moving every hive pin.
- **"bumps only the hive itself"**: a bump of hive's own pins gets no
  bump review; hive's changelog and reviews cover the release.
- **"the pull request does not exist"**: check the number. An issue
  number goes in the `issue` input.
- **"the pull request is not open"**: reopen it, then dispatch again.
- **"the pull request comes from a fork"**: hive doesn't review fork pull
  requests. Review it yourself.
- **"this is a Builder pull request"**: dispatch with the issue's number
  in `issue` instead.
- **"the repository has the hive-stop label"**: someone stopped the hive
  on this repository ([above](#stop-the-hive-on-a-whole-repository)).
  Delete the label to resume.
- **"pull request has agent-stop"**: remove the label if the hold is
  over.
- **"the Inspector already reviewed this commit"**: its review is already
  on the pull request. It reviews again after a push. A dependency bump
  never gets this: each request reviews it again
  ([0032](../decisions/0032-bump-verdict-check-run.md)).

On a dependency bump, the Inspector's post below is the `Hive Inspector:
dependency bump` check run on the head commit, not a comment.

**The gate job failed.** Its log names the cause: both `issue` and `pr`
were filled in, or neither; the policy file is invalid; or GitHub couldn't
be read (authentication, network). Fix the input or the file, or run it
again.

**The pull request got "Inspector could not review".** The think job
failed, or its output broke the review's rules; the comment says which and
links the run. A push between the gate and the review fails the think job
on purpose ("the pull request changed since the gate"). Dispatch again, or
review the pull request yourself.

**The act job failed.** Most often the App secrets didn't arrive (the
caller must pass them by name; see USAGE, step 8). Then nothing is posted,
since the comment needs the App's token, and the failed run is the only
sign. If it failed later, it comments on the pull request and links the
run. Fix the cause and dispatch again.

## The Judge held a merge ruling

The Judge ruled merge, but a scripted check stopped it; its comment says
which (CI, `human-merge`, `needs-human`, or the repository's autonomy level).
The pull request gets `human-merge`. Review it and merge by hand, or fix
what held it and run the Judge again.

## The Judge asked a person

A `human` ruling adds `needs-human` with the question in the Judge's
comment: usually policy, or evidence it couldn't settle from the code.
Decide, say so on the pull request, then merge it yourself or remove
`needs-human` and add `rework` with your directions.
