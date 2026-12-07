# 0008: A scripted pre-screen that can only hold an issue back

Status: accepted, 2026-12-07

## Context

New issues come from anyone. Some signals of a bad actor or a flood are
mechanical: hidden characters, oversized bodies, a brand-new account, a
burst of issues. Using them to grant trust would undo
[0001](0001-zero-trust.md): a "cleared" author is easy to fake with an
aged or compromised account. Researching an author's wider Internet
presence would need an AI with web access reading text the author
controls, gives a weak signal, and intrudes on people for opening an
issue.

## Decision

The gate job runs a pre-screen. It is a script, with no AI, and uses only
the issue and the GitHub API:

- **Content:** hidden Unicode or bidi characters, HTML comments, oversized
  bodies, many links, attachments, text that imitates hive markers or
  state labels.
- **Account and activity:** account age, prior activity in the repository
  (including issues closed as spam), bursts of issues.

Its result can only hold an issue back. A hit labels `needs-human` before
any think job runs, and the comment says which check fired. A clean result
grants nothing: the issue takes the same path as every other. No screen
result, and nothing about the author, is ever passed to the model.

The pre-screen doesn't search the web or read profiles beyond the GitHub
API's account fields.

## Consequences

- Floods and obvious bad actors cost no tokens.
- False positives cost a maintainer's time, never an outsider's access to
  the normal path. The goal is to take work off the maintainer, so the
  screen starts cautious and is tuned down as evidence builds.
- Each hold records which check fired and what the maintainer did next
  (released it, closed it as spam, edited it). That history is how
  thresholds get tuned: the Chronicler proposes changes as pull requests,
  and a maintainer approves them.
- The Sentinel stays after the fact: auditing runs, rejections, permission
  denials and canary issues, not people.
- Outside reputation, if added later, must be a deterministic lookup (such
  as a known-bad domain list), never an AI reading the open web.
