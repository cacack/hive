# 0024: Maintainer skills ship in their own plugin, never in `plugin/`

Status: accepted, 2026-12-15. Answers cacack/hive#141.

## Context

The `beekeeper` skill lived in hive's own `.claude/skills/`, so only this
repository had it. Every repository that runs hive needs it, and later
maintainer skills too. The skill knows hive's labels and flow, so it
versions with hive, not with the maintainer's other plugins.

hive already ships one plugin, `plugin/`: the role charters. The
workflows load it into every role with `--plugin-dir`
([0004](0004-pinned-checkout.md)).

## Decision

**Maintainer skills ship in `plugins/beekeeper/`, a plugin of their own,
listed in hive's marketplace (`.claude-plugin/marketplace.json`). They
never go in `plugin/`, and the marketplace never lists `plugin/`.**

- A skill in `plugin/` would be available to every role. The beekeeper
  writes labels and comments and waits for the maintainer, so under
  [0020](0020-shared-skills.md) no role may have it.
- The reverse holds too: installing `plugin/` in a maintainer's session
  would add the four role charters as subagents. Role charters and
  maintainer skills ship separately.
- Release Please bumps both plugins' versions together, so a repository
  that installs the marketplace at a tag gets the skill that matches the
  workflows pinned to that tag.

Another repository adds the marketplace and installs `beekeeper@hive`
(USAGE.md). A plugin can't ship rules, so that repository also copies the
routing rule in `.claude/rules/beekeeper.md`.

### Loading it in this repository

hive's own sessions load the skill through a symlink,
`.claude/skills/beekeeper`, to the plugin's copy. A directory marketplace
in the project's `.claude/settings.json` was tried first and rejected:

- In a fresh session, declaring the marketplace and enabling the plugin
  in project settings loaded nothing. The plugin had to be installed by
  hand first (`claude plugin install`, or the prompt an interactive
  session shows).
- Once installed, the plugin ran from a copy in the user's plugin cache,
  keyed by version. An edit to the skill in the working tree didn't reach
  the session until the plugin was reinstalled. The maintainer would run
  a stale copy of the skill they were changing.

The symlink loads the working tree's copy in every fresh session, under
the same name, so `.claude/rules/beekeeper.md` keeps working unchanged.
There is still one copy of the skill.

## Consequences

- Later maintainer skills (adopting hive in a new repository, moving the
  pins) go in `plugins/beekeeper/`, and this repository links each one
  from `.claude/skills/`.
- The skill can't link into hive's docs with a relative path, or read
  the current repository's releases as hive's: it links to the docs on
  GitHub and asks for cacack/hive's releases by name.
- CI checks both plugin manifests and the marketplace file are valid
  JSON.
