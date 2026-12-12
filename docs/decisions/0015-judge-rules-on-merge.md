# 0015: The Judge rules on every Builder pull request; scripts keep a veto

Status: accepted, 2026-12-12. Widens the Judge from "a deadlock between
roles" (architecture overview) to the ruling after every review. Replaces
the plan for a merge step that is only a script.

## Context

After the Inspector ([0013](0013-inspector.md)), the open question was who
decides whether a pull request merges. The plan was a script: merge when
CI is green, the Inspector approved, there's no `human-merge`, and the
repository's autonomy level allows it. A script can enforce conditions but
can't weigh evidence, and the evidence often disagrees. On
mcp-server-zwave-js-ui #53, the Builder declined a finding (entries with an
unknown log level are dropped when filtering), and the Inspector raised the
same point again as minor. Nobody rules on that disagreement; the script
would let it through.

The castes already separate acting from deciding. The Builder acts. The
Inspector's review is evidence about the Builder's work, not a ruling.

## Decision

- **The Judge rules on every Builder pull request** once the Inspector has
  reviewed it and CI has finished. It weighs the issue's acceptance
  criteria, the Builder's claims and declined findings, the Inspector's
  review, and the CI result. Its ruling is one of:
  - **merge**: the evidence is enough;
  - **rework**: with directions for the Builder;
  - **human**: flag a maintainer, with the reason.
- **It also takes the cases already meant for it:** a third rework request
  ([0012](0012-rework-is-an-issue-state.md)), and any other disagreement
  between roles.
- **Scripts keep a veto the Judge can't override.** A `merge` ruling goes
  through only when all of these hold:
  - CI is green on the head commit the Judge ruled on;
  - the pull request has no `human-merge`, and the issue has no
    `needs-human` or `agent-stop`;
  - the repository's autonomy level allows automatic merges for this kind
    of change.

  The Judge can make the outcome more careful, never less. It is a model
  reading text that a diff can shape.
- **The Judge uses a model different from both the Builder's and the
  Inspector's,** so an automatic merge needs two independent models to
  agree, and the scripts to pass.
- **It is built like the Inspector:** a read-only think job and a scripted
  act job under its own App, which merges or labels. Its rulings are
  recorded as precedent the Chronicler can mine.
- **Until the Judge exists,** the Inspector's act job maps severities to
  `rework` (0013), and a maintainer merges.

## Consequences

- The Judge's App is the only identity that can merge. It isn't in any
  ruleset bypass list, so it can't merge past a failing required check.
- Every automatic merge costs one more model call.
- Repositories that never allow automatic merges can still use the Judge
  for its `rework` and `human` rulings.
