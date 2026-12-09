# 0010: Who the pre-screen's checks apply to

Status: accepted, 2026-12-08

## Context

[0008](0008-pre-screen.md) set out the pre-screen's checks but not whom
each applies to. Maintainers open issues in large batches (dozens in an
hour), attach files, and sometimes have issues that need a retry after a
hold. Holding a maintainer's issues on account or activity signals would
cost their time and catch nothing.

## Decision

- **Content checks apply to everyone**, maintainers included: hidden
  characters, HTML comments, imitation of hive comments, size and links.
- **Author and attachment checks apply only to writers without triage
  access** (and not to this repository's workflows). This exempts no one
  from the restricted path; it only skips signals that can't mean
  anything for them.
- **The rate limit applies to everyone.** A maintainer's batch defers like
  anyone's and drains through the reconciler. It also bounds cost if a
  maintainer's account is misused.
- **A maintainer's release skips the screen for that run**: when a person
  with triage access, not a bot, added the latest `needs-triage`.
- **Attachments are held** while thresholds are new, though the Planner
  can't open them; loosening that is a tuning decision with evidence.

## Consequences

- Real outside contributors will sometimes be held (one in gedcom-go's
  history opened five issues in a day). That costs a maintainer a label
  change, never the contributor their place in the normal path.
- A maintainer's 50-issue batch takes hours to plan instead of minutes.
- Exemptions depend on a live role lookup, so losing triage access takes
  effect on the next run.
