# Decisions

Architecture decision records. Append-only: a reversed decision gets a new
record that names the one it supersedes.

| # | Decision |
|---|---|
| [0001](0001-zero-trust.md) | Zero trust for every input, including maintainers and the hive itself |
| [0002](0002-think-act.md) | Separate thinking (AI) from acting (scripts) |
| [0003](0003-workload-identity-federation.md) | Workload identity federation for Claude; `GITHUB_TOKEN` for GitHub |
| [0004](0004-pinned-checkout.md) | Ship charters, schemas and scripts with the workflow at one pinned commit |
| [0005](0005-level-triggered.md) | Labels hold the state; events are only hints |
| [0006](0006-app-identity-for-act-jobs.md) | A GitHub App token for act jobs from the Builder onward |
| [0007](0007-shared-federation-rule.md) | One federation rule for every hive repository, listed explicitly |
| [0008](0008-pre-screen.md) | A scripted pre-screen that can only hold an issue back |
| [0009](0009-steward-creates-release-tags.md) | The steward App creates release tags; only admins move or delete them |
| [0010](0010-pre-screen-scope.md) | Content checks for everyone; author checks for outsiders; rate limit for everyone |
| [0011](0011-builder-container-and-handoff.md) | The Builder works in a container and hands a patch to a script |
| [0012](0012-rework-is-an-issue-state.md) | Rework is an issue state, with a two-round cap |
| [0013](0013-inspector.md) | The Inspector reviews independently, read-only, as its own App |
| [0014](0014-human-merge-paths.md) | Paths that only a person merges get `human-merge` |
| [0015](0015-judge-rules-on-merge.md) | The Judge rules on every Builder pull request; scripts keep a veto |
| [0016](0016-policy-file.md) | One policy file per repository, read from the default branch |
| [0017](0017-human-pr-review.md) | The Inspector reviews a human pull request on request, as a comment |
| [0018](0018-hive-on-hive.md) | hive runs its own roles on this repository, pinned to a release |
| [0019](0019-setup-hosts.md) | A repository lists the hosts its setup needs |
| [0020](0020-shared-skills.md) | Roles share skills that define a standard or run a check |
| [0021](0021-posts-standard-and-shape.md) | One writing standard for the content of posts; one shape, in code, for their frame |
| [0022](0022-reviewers-read-dependency-source.md) | Reviewers read dependency source, fetched as data and never run |
| [0023](0023-repository-stop-switch.md) | A repository label stops the hive on a whole repository |
| [0024](0024-maintainer-skills-plugin.md) | Maintainer skills ship in their own plugin, never in `plugin/` |
| [0025](0025-review-relay.md) | A maintainer's "Request changes" review starts a rework |
| [0026](0026-builder-pins-update-path.md) | The Builder's pins are bumped by a script, and a person merges each bump |
| [0027](0027-rework-merges-the-default-branch.md) | A rework merges the default branch first; the Builder resolves conflicts |
| [0028](0028-build-limit.md) | A repository limits how many builds are in flight |
| [0029](0029-dependency-bump-review.md) | The Inspector reviews a dependency bump against the repository's controls (its post: 0032) |
| [0030](0030-product-owner.md) | The Product owner ranks the backlog in one comment and never sets `ready` |
| [0031](0031-explorer-recommends-improvements.md) | The Explorer recommends improvements to its own repository |
| [0032](0032-bump-verdict-check-run.md) | A dependency bump review posts its verdict as a check run, with a token that can't write a pull request |
| [0033](0033-builder-credential-proxy.md) | The Builder's session holds no Claude token; a proxy adds it |
| [0034](0034-read-what-was-approved.md) | The Builder, the Inspector and the Judge read the issue as it stood when a person approved it |
