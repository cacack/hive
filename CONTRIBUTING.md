# Contributing

## Layout

```
plugin/agents/<role>.md    Role charters (the floor and the task), as a Claude Code plugin
plugins/beekeeper/         Maintainer skills, a separate plugin in hive's marketplace
                           (.claude-plugin/marketplace.json); never given to a role
schemas/<role>.schema.json Structured output each role must return
scripts/
  hive_<role>.py           A role's mechanical steps: gate, context, validate, apply
  hive_screen.py           The pre-screen
  hive_reconcile.py        The reconciler
  hive_deps.py             Dependency source for the reviewers to read
  hive_memory.py           The reviewers' memory files, from the default branch
builder/                   The Builder's container: Dockerfile, egress proxy,
                           federation token exchange and key helper
tests/                     Unit tests for the scripts (stdlib unittest)
.github/workflows/
  <role>.yml               Reusable workflows: gate, think, act
  reconciler.yml           Reusable workflow: the scheduled sweep
  review-relay.yml         Reusable workflow: a maintainer's review to rework
  ci.yml                   Tests, JSON checks, actionlint
docs/                      Architecture, brand, decisions, guides, operations
```

## Develop

Python 3 standard library only. [mise](https://mise.jdx.dev) pins the
Python version; CI and the hive Builder run the same tasks.

```bash
mise run test
actionlint
```

Validator changes need tests for both the accept and the reject path.
Anything that touches what the AI can see or do needs a decision record in
`docs/decisions/`. A change to a trigger, a token's permissions, a trust
check or a model also updates [docs/architecture/flows.md](docs/architecture/flows.md).

### Try a charter locally

Read-only; nothing is posted. Run from a checkout of a repository you
maintain:

```bash
mkdir -p .hive-context
python3 /path/to/hive/scripts/hive_planner.py context --repo OWNER/REPO --issue 123 --out .hive-context/context.json
echo "Run the Planner for issue #123. Context file: .hive-context/context.json. Overlay: .github/hive/planner.md (may not exist). Return the structured output." |
  claude -p --plugin-dir /path/to/hive/plugin --agent hive:planner \
    --model claude-sonnet-5-5 --max-turns 15 --setting-sources "" \
    --output-format json --json-schema "$(cat /path/to/hive/schemas/planner.schema.json)" \
    --tools Read,Glob,Grep
```

## License of contributions

hive is `AGPL-3.0-only`. By contributing, you agree your contribution is
licensed the same way.

## Commits and pull requests

Conventional commits (`feat:`, `fix:`, `docs:`, `ci:`, `test:`). Changes go
through pull requests with passing CI.

Pull request titles are plain sentences, not conventional commits. A merge
commit's message is the pull request title, and Release Please would list a
conventional title in the changelog a second time. The rule lives in
`builder.pr_title = "plain"` in `.github/hive/hive.toml`, which rewrites a
Builder pull request title that has a conventional-commit prefix.

## Releases

Callers pin a commit SHA with the version tag in a comment. Releases are
`vMAJOR.MINOR.PATCH` tags. Release Please keeps a release PR open from
conventional commits; merging it bumps the versions, updates
`CHANGELOG.md`, and has the hive-steward App create the tag and release.
Only a repository admin can move or delete a tag
([0009](docs/decisions/0009-steward-creates-release-tags.md)).
