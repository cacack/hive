# Runbook

## Stop the hive on one issue

Add `agent-stop`. Every role checks it at the gate and again before
acting. Remove it to allow runs again.

## Stop the hive on a whole repository

Disable the caller workflow (`gh workflow disable hive-planner.yml`), or
remove the repository from the federation rule's list in the Claude
Console, which stops every think job for that repository. Disabling the
rule stops the hive everywhere.

## An issue got `needs-human`

The act job rejected the proposal or the think job failed. The hive
comment says why and links the run.

- **"label … does not exist"**: the model proposed a label the repository
  doesn't have. Usually harmless; consider clearer label descriptions or
  an overlay.
- **"… contains a link / @-mention / HTML"**: the proposal broke the
  plain-text floor. Read the issue for an injection attempt before
  retrying.
- **"the think job did not succeed"**: open the run. Authentication
  failures show their reason in the Console's authentication history.

To retry: remove `needs-human`, add `needs-triage`.

## Read what the model actually did

The think job's log includes the Claude Code session. Look for permission
denials (attempts to use tools outside Read, Glob, Grep) as a sign of
injection attempts.

## Egress

v0.1 runs Harden Runner in **audit** mode on every job, so it records
outbound connections without blocking them. After the first runs, collect
the endpoints from the Harden Runner insights, then switch the jobs to
`egress-policy: block` with that allow list in a release.

## Costs

Each run is capped at 15 turns and a 10-minute job timeout. The workspace
spend limit is the hard ceiling; check usage in the Console by workspace.
