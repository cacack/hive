# 0020: Roles share skills that define a standard or run a check

Status: accepted, 2026-12-13. Answers cacack/hive#63.

## Context

hive's roles and the maintainer's own workflow do the same kinds of work.
Today they share one skill: the Builder's panel review
([0011](0011-builder-container-and-handoff.md) loads the maintainer's
plugins for it). Nothing written down says why only that skill, or what
would qualify another. The question came up of whether roles should run
the maintainer's `play`, `do` and `ship`, so that people and agents work
the same way.

## Decision

**A role may use a skill only if it neither acts on the repository nor
waits for a person.** Roles share the skills that define a standard or run a check.
They do not run the skills that orchestrate a person's workflow.

"Acts on the repository" means pushing, opening or merging pull requests,
or writing labels, comments or issues. Under
[0002](0002-think-act.md), acting belongs to scripts holding the write
token, never to the model. A skill that only reads, or edits the local
checkout the Builder already owns, doesn't act in this sense. "Waits for a
person" means asking for approval or input mid-run. A role's session has
nobody to answer.

This is the first test for the next proposal to add a skill to a role; the
role's tools must also allow it (below). A later
decision can change it, by superseding this record.

### Excluded

- **`play`** plans work and asks a person to approve the plan before it
  emits prompts. It waits for a person. Planning is also the Planner's job,
  which proposes and never acts (0002), and a maintainer decides.
- **`do`** dispatches a batch of prompts to sub-tasks and carries out a
  plan. It orchestrates the person's workflow: it runs what `play`, and a
  person, approved. A role has no approved plan to run, so `do` would
  either wait for one or invent one. The Builder's work is bounded by one
  issue and one panel review per session
  ([0011](0011-builder-container-and-handoff.md)). Dispatching sub-agents
  alone isn't the reason; the Builder already does it for the panel review.
- **`ship`** commits, pushes and opens the pull request. That is acting on
  the repository. In the Builder, pushing is the act job's alone: a script
  with the App token runs the PR preflight first (0011), and the container
  has no credentials or route to push (0002, 0011). `ship` also pauses for
  a person at its checks.

### Candidates

None is adopted by this record. Each would be adopted by its own change.

| Skill | Role it would serve | Why it qualifies |
|---|---|---|
| `issue-standards` | Planner | Defines what a well-formed issue and its acceptance criteria look like. The companion story is #62. |
| `issue-compliance` | Inspector (Builder pull requests only; a human pull request has no issue), Judge | Checks a diff against an issue's acceptance criteria. |
| `preflight-checks` | Builder | Runs the repository's lint, test and security targets. It is not the PR preflight of 0011, which stays a script in the act job; its output is a claim. |

### What a read-only role needs

The Planner, Inspector and Judge have `Read, Glob, Grep, StructuredOutput`
as tools: no Skill tool, no Bash, no network. Before one can use a
candidate:

- Its charter adds the Skill tool, and so do the role's workflow flags
  (`--tools` and `--allowedTools`), which set the tools that exist in the
  session. The charter alone is not enough.
- The skill's plugin is available to the role. Today the maintainer's
  plugins are pinned and mounted only for the Builder (0011); hive's own
  plugin is pinned by 0004. The read-only workflows would need the same
  pinned checkout and `--plugin-dir`, or the skill would be copied into
  hive's own plugin.
- The skill's steps are checked to need only reading. `issue-standards`
  is a document, so it fits as is. `issue-compliance` as written fetches
  the issue with a forge CLI, which these roles lack. It would have to
  work from the context file the gate prepares, which already holds the
  issue.
- `preflight-checks` runs Make targets and needs Bash, so a read-only role
  can't use it. Only the Builder qualifies, and it would have to run the
  repository's `mise run` tasks (0011), not Make. 0011 declares only
  `setup`, `test` and an optional `lint`, so security tasks would need a
  change to 0011 first.
- The result still reaches the repository only through the role's
  structured output and the act script (0002). A skill's output is the
  role's claim, not a check.

## Consequences

- A proposal to share a skill is checked against the rule, and the reasons
  `play`, `do` and `ship` don't fit aren't re-argued.
- People and agents share standards and checks, not orchestration. The
  roles' gates, round caps and handoffs stay in scripts.
- Adopting any candidate remains a separate change, with its own charter
  edit and tests.
