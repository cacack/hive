# 0031: The Explorer recommends improvements to its own repository

Status: accepted, 2026-12-16. Answers cacack/hive#134.

## Context

Every role works on an issue or pull request someone else opened. None
looks at the repository itself and says what would improve it, such as
tests that are missing or documentation that has drifted. No role may open
an issue today. Opening one is new authority, so it needs a record.

## Decision

**The Explorer recommends improvements to the repository it runs in.** The
[overview](../architecture/overview.md#roles-and-castes) already plans an
Explorer that scouts on a schedule and hands survey issues to the Planner.
This record points it inward first. Scouting upstream changes stays a later
change.

### Why not the other candidates

- **Inspector.** It reviews one change, independently and read-only
  ([0013](0013-inspector.md)). It has no view of the whole repository, and
  adding one would blur its independence.
- **Chronicler.** It reads run records and proposes changes to hive's own
  charters, overlays and thresholds. Its subject is hive, not the
  repository's tests or docs.
- **Product owner.** It ranks what exists. It does not look for what is
  missing, and it is a deciding role, so it must not also author work.
- **Planner.** It triages one issue it is handed. It has no schedule and
  would be both author and triager of the same issue.

### What it reads

The Explorer is read-only, like the Planner, with `Read, Glob, Grep` and
`StructuredOutput`. It reads the repository checkout at the default branch,
the repository's `CLAUDE.md`, `CONTRIBUTING.md` and docs, and a list of the
repository's open issues and its recently closed issues that were declined
(closed as not planned), prepared by its gate script. It has no network and
no credentials.

### First kinds of recommendation

1. **Test improvements.** Code with no test, or a behavior a test does not
   check.
2. **Documentation improvements.** Documentation that disagrees with the
   code, or a feature that has none.

Other kinds need their own change.

### How a recommendation reaches a maintainer

The Explorer proposes in structured output; it never writes. A script, the
act job, using the hive App token ([0006](0006-app-identity-for-act-jobs.md)), opens each recommendation as an ordinary issue under
[0002](0002-think-act.md). The issue carries one label, `source:explorer`,
so a maintainer can filter these issues. If they prove to be noise,
`hive-stop` stops the whole hive, every role, at once
([0023](0023-repository-stop-switch.md)). Stopping only the Explorer needs
`hive-stop:explorer`, which works once the first slice adds `explorer` as a
known role. Until then, an unknown role name stops every role. The Planner triages the
issue like any other. A maintainer alone sets `ready`; the Builder's gate
already checks who set it. Nothing is built that a person did not choose.

### What stops a flood

- **A cap per run: 3 new issues.** It is fixed in this record. It starts
  tight and changes only by a new record if it proves too tight. The act
  script drops the rest, in the order the Explorer ranked them.
- **A ceiling on open issues: no new issues while 3 or more issues
  labeled `source:explorer` are open.** An ignored Explorer stops adding to
  the backlog. The schedule is set in the first slice, no more often than
  daily.
- **A check against open and declined issues, in the act script.** Before
  opening an issue the script compares its title and the files it names
  with every open issue and every issue closed as not planned, fetched with
  pagination. A match means the same normalized title, or the same file and
  kind of recommendation. A match is
  dropped, not filed. The Explorer also sees that list, but the script's
  check is the one that counts, since model output is not trusted.
- **The pre-screen's rate limit** ([pre-screen](../architecture/pre-screen.md))
  counts these issues like any other.

### How the pre-screen and the Planner treat its issues

An issue's text is model output, so it is untrusted data under
[0001](0001-zero-trust.md), like any issue.

- **Pre-screen.** The Explorer's issues get no exemption. The same checks
  and the rate limit apply, and a hold needs a maintainer's release. The
  App is not a trusted author in the screen today, so its account-age,
  first-timer and author-burst checks run against the App. The first slice
  must confirm that a run of 3 passes and change the screen if it does not. The
  act script writes the issue from a fixed template that contains no HTML
  comment, because the screen holds any issue body with one. The model supplies
  fields that are plain text, with no links, HTML or at signs, enforced the
  way the other roles' output is.
- **Planner.** It triages the issue as it would any other. It does not
  treat the Explorer's proposed criteria as accepted; it proposes its own,
  and a maintainer decides.
- **Authority.** The label `source:explorer` grants nothing. The act
  script sets no state label; the reconciler and the Planner do that.

## First slice to build

The follow-up issue, cacack/hive#181, builds the Explorer with test
improvements only. It adds the charter, a scheduled workflow with a gate, think and act job, the
issue template, the cap of 3 new issues per run and the duplicate check, and the
`source:explorer` label. It also includes:

- The stop-switch wiring, and `explorer` as a known role name, so that
  `hive-stop:explorer` stops only the Explorer.
- The ceiling of 3 open `source:explorer` issues, separate from the per-run
  cap.
- A check that a run of 3 issues passes the pre-screen's author-burst
  check, and a change to the screen if it does not. The burst window is 24
  hours and counts closed issues, so the check must also cover two runs
  inside one window, and the schedule must keep runs more than 24 hours
  apart or the screen must treat the hive App as trusted for that check.

Documentation improvements follow as the second
slice.

## Consequences

- A repository gets recommendations as ordinary issues, and a person
  still chooses what is built.
- The Explorer is the first role to open issues. The act script, not the
  model, holds that authority.
- The Explorer's upstream scouting remains planned and separate.

## Notes

2026-12-20. Building the Explorer's workflow (cacack/hive#184) settled two
things this record left open:

- **The federation rule gains the `schedule` event.** The Explorer's think
  job runs on a schedule and needs a Claude token.
  [0007](0007-shared-federation-rule.md) calls a new event a decision;
  this note records it.
- **The Planner defers issue events a bot caused.** The Explorer App opens
  the issues, and the think job refuses a bot actor. The Planner's gate
  defers an `issues` event whose actor is a bot other than
  `github-actions[bot]`, and the reconciler dispatches the Planner
  ([pre-screen](../architecture/pre-screen.md#bot-events)).
