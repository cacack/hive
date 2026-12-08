# Contributing

## Layout

```
plugin/                    Claude Code plugin holding the role charters
  agents/planner.md        Planner charter (the floor and the task)
schemas/planner.schema.json  Structured output the Planner must return
scripts/hive_planner.py    Mechanical steps: context, plan (validate), apply
tests/                     Unit tests for the scripts (stdlib unittest)
.github/workflows/
  planner.yml              Reusable workflow: gate, think, act
  ci.yml                   Tests, JSON checks, actionlint
docs/                      Architecture, decisions, guides, operations
```

## Develop

Python 3 standard library only.

```bash
python3 -m unittest discover -s tests -v
actionlint
```

Validator changes need tests for both the accept and the reject path.
Anything that touches what the AI can see or do needs a decision record in
`docs/decisions/`.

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
conventional title in the changelog a second time.

## Releases

Callers pin a commit SHA with the version tag in a comment. Releases are
`vMAJOR.MINOR.PATCH` tags. Release Please keeps a release PR open from
conventional commits; merging it bumps the versions, updates
`CHANGELOG.md`, and has the hive-steward App create the tag and release.
Only a repository admin can move or delete a tag
([0009](docs/decisions/0009-steward-creates-release-tags.md)).
