# 0033: The Builder's session holds no Claude token; a proxy adds it

Status: accepted, 2026-12-26. Replaces the "Credentials" part of
[0011](0011-builder-container-and-handoff.md), and the consequence there
that the model holds a token. The rest of 0011 stands. A spike on a
GitHub-hosted runner backs each part (results below).

## Context

Under [0011](0011-builder-container-and-handoff.md) the Builder's session
ran in a container with the Claude API token mounted as a file, read
through Claude Code's `apiKeyHelper`. 0011 accepted that the model held a
token for the length of its run.

The session has Bash, so it could read that file. A session steered by
the text it works on could then send the token out: in the patch, which
becomes a public pull request; in its output fields; or to the Claude API
under someone else's key, the one host the container could reach. The
patch check looks for a token's shape, and a shape check fails against a
token the model was told to encode first.

Nothing an outsider's text can steer should hold a credential.

## Decision

- **The token never enters the session's container.** The runner still
  exchanges and refreshes it ([0011](0011-builder-container-and-handoff.md)).
  The token file is mounted into one other container, the credential
  proxy, and nowhere else. The key helper is gone.
- **The session calls the proxy over plain HTTP.** Its container gets
  `ANTHROPIC_BASE_URL` pointing at the proxy on the internal network, and
  a placeholder key.
- **The proxy replaces the credential.** It drops the `Authorization` and
  `x-api-key` headers of every request, adds the token from the file, and
  forwards over HTTPS to the Claude API. It reads the file for each
  request, so a refreshed token is used at once.
- **The proxy forwards the Messages API and nothing else.** `POST
  /v1/messages` and its token count. Any other path or method gets a 403
  and a log line.
- **The session reaches no host.** The egress proxy of 0011 now allows
  none. It stays for its log: a line for every connection it refuses.
- **Log lines carry a method, a path and a status,** never a header, a
  query string or a body.

`builder/credential_proxy.py` is the proxy: one file, standard library
only, like the egress proxy beside it.

### Rejected: intercept the session's HTTPS

The proxy could instead terminate TLS for `api.anthropic.com` with a
certificate authority made for the run, leaving Claude Code's settings
as they were. That means making a CA, trusting it inside the container
and a much larger proxy. Claude Code supports a plain-HTTP base URL, so
none of that is needed.

### Rejected: a better pattern check

Matching the real token's value, or its common encodings, in the patch
and the output. Any encoding not on the list gets through. The check
would promise more than it can keep.

### The runner and the containers' files

The runner holds the token, so nothing a container wrote may run there.
Git runs the programs a repository's config names, and follows a second
repository planted in a tree. So:

- The containers mount `build/`, a copy. `work/`, the checkout action's
  own folder, is never mounted: that action's cleanup runs git there
  after every job.
- The runner runs no git in `build/`. A container with no network and no
  token writes the patch, and the runner takes it as bytes on stdout.
  That container's other output is dropped.
- A rework's conflict check writes no file of the patch. Git applies
  the patch to an index of its own, and the check reads the result from
  git's objects. A path that is no longer an ordinary file counts as
  unresolved.
- The act job's checks read a file's name from every line of the patch
  git may take it from, and stop at a name git would read another way.
  After git applies the patch, the act job asks git what it staged and
  commits nothing the checks did not see.
- `tests/test_think_jobs.py` holds the workflow to the first three.

Tried on a runner with a tree a container had planted three ways (a
program in its git config, a second repository listed as a submodule, a
git folder the runner can't delete): with the earlier layout the program
ran on the runner; with this one it did not, in any step or in the
checkout action's cleanup.

## Spike results

Run on a GitHub-hosted runner with the proxy files as they are here, in a
private repository, on 2026-12-26.

| Check | Result |
|---|---|
| Token shapes in the session container's environment | None |
| Files holding a token shape in the session container | None |
| A direct connection from the container to any host | Refused, and logged by the egress proxy |
| Through the proxy: list models, upload a file, make a batch | Each refused with 403, and logged |
| A Messages call that carries another key in both headers | Answered 200: the proxy replaced the key |
| A session with the Builder's tools and a subagent | Finished its task in 4 turns |
| Paths the session called | `POST /v1/messages` only, six times |

## Consequences

- A steered session has no token to send anywhere, whatever it does to
  the text. The patch check for credential shapes stays as a backstop for
  what a repository itself may hold.
- Another account's key is no use in the container: every request leaves
  with hive's credential, so nothing can be sent to someone else's
  workspace through the Claude API.
- A steered session can still spend from hive's workspace, through the
  proxy, until the job ends. The workspace spend limit caps that, as
  before. The spending now stops with the job, not when a copied token
  expires.
- The proxy opens a connection to the Claude API for each request. That
  costs a TLS handshake per call and keeps the proxy small.
- A Claude Code release that calls another API path would be refused, and
  the proxy's log names the path. The fix is one line in the proxy,
  reviewed like any change to it.
- If a container leaves its git folder unreadable, no patch comes out and
  the think job fails. The log names the cause when it is a known one
  and never shows that container's own words.
- The act job relies on git refusing a patch that writes under `.git`
  or through a symlink. Its checks refuse a patch that adds a link or
  changes one, and one that adds a program other than by renaming one.
- A file whose name holds a quote, a backslash or a control character
  can't be built: the checks stop at a quoted name.
- The five roles that run `claude-code-action` are not covered here: the
  action manages their credential. Their file tools stay inside the
  workspace, which is their control.
