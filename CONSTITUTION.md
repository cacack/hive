# Constitution

## Mission

Let AI agents do real work on a repository's routine flow (intake,
planning, building, reviewing) without ever trusting them, or anyone else,
more than the job needs.

## Audience

Maintainers of a handful of repositories who want agents to keep work
moving, and want every agent action to be bounded, visible and reversible.

## Principles

1. **Zero trust, for everyone.** Authority comes from a verified identity.
   Content is data, never instructions, whoever wrote it: an outsider, a
   maintainer, or another hive role. Every run takes the same restricted
   path.
2. **Think apart from act.** Judgment (an AI or a person) produces a
   proposal. A deterministic script validates and applies it. The AI never
   holds a write token.
3. **Propose, people decide.** Roles that decide what gets done, or that
   approve work, answer to a maintainer.
4. **Least privilege, enforced by the runner.** Token permissions, tools,
   turn limits and timeouts live in workflow configuration, not in prompts.
5. **Everything leaves a trace.** Every action is a label, comment or pull
   request on the repository, linked to the run that made it.
6. **Pin everything.** Actions by commit SHA, hive by commit SHA, the model
   by ID. Release tags can only be moved by an admin.
7. **Small, verified steps.** A role ships when it has been exercised end
   to end, including its rejection paths.

## Non-goals

- A general agent platform or framework.
- Merging without a repository's opt-in. Automatic merges are off unless
  the caller turns them on, and scripted checks can always stop one.
- Autonomous releases in the 0.x series.
- GitHub Enterprise Server (the workflows rely on github.com-only contexts).
- Running code from an issue in any intake role.

## Success criteria

- Every hive write to a repository is traceable to a run and a validated
  proposal.
- A proposal that breaks a rule is rejected and flagged, never applied.
- Adding `agent-stop` to an issue stops all roles on it.
- A new role can be added without changing an existing one.
