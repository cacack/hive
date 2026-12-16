#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""What a dependency bump changed upstream, fetched as data (decision 0029).

The Inspector reviews a Dependabot pull request against the repository's
controls. It can only read files, so this script fetches what it reads
before the model starts:

  fetch  Read the pull request's diff, list the action pins it moves, and
         for each one write the upstream release notes and the compare
         between the two pinned commits under --out, with a MANIFEST.json.
         A pin of the hive's own repository is listed and not fetched: a
         hive release is covered by hive's own changelog and reviews.

Nothing here runs upstream code: it reads text from GitHub's API and writes
it to files. Everything it writes is untrusted text for the model to read.
Stdlib only.
"""

import argparse
import json
import os
import re
import subprocess
import sys

import hive_planner as hp

# `uses: owner/repo[/path]@<40-hex sha> # <tag>`, on a changed diff line.
REPO = r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
PIN = re.compile(rf"^([+-])\s*(?:-\s+)?uses:\s*[\"']?({REPO})(?:/[^@\s\"']*)?"
                 r"@([0-9a-f]{40})[\"']?\s*(?:#\s*(\S+))?\s*$")
TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,39}")
MAX_RELEASES = 20
MAX_NOTES_BYTES = 200_000
MAX_COMPARE_BYTES = 1_000_000
MAX_PATCH_BYTES = 100_000
NOTES, COMPARE = "release-notes.md", "compare.diff"
MANIFEST = "MANIFEST.json"


def safe_repo(name):
    """`owner/repo` with no part that walks out of a directory."""
    return all(part not in (".", "..") for part in name.split("/"))


def parse_pins(diff):
    """Return (pins, other): the action pins the diff moves, and how many
    changed lines are not a pin. Pure; no I/O.

    Each pin is {action, from, to, from_tag, to_tag}. A removed pin pairs
    with the next added pin of the same action, in diff order; a pin moved
    the same way in several places is listed once. A pin with no partner
    counts as an other line, so it is never silently dropped."""
    removed, added, other, in_hunk = {}, {}, 0, False
    for line in diff.splitlines():
        if line.startswith("diff --git"):
            in_hunk = False
            continue
        if line.startswith("@@"):
            in_hunk = True
            continue
        if not in_hunk or line[:1] not in ("+", "-"):
            continue
        match = PIN.match(line)
        if not match or not safe_repo(match[2]):
            other += 1
            continue
        side = removed if match[1] == "-" else added
        tag = match[4] if match[4] and TAG.fullmatch(match[4]) else ""
        side.setdefault(match[2], []).append((match[3], tag))
    pins, seen = [], set()
    for action in sorted(set(removed) | set(added)):
        old, new = removed.get(action, []), added.get(action, [])
        other += abs(len(old) - len(new))
        for (frm, from_tag), (to, to_tag) in zip(old, new):
            if (action, frm, to) in seen:
                continue
            seen.add((action, frm, to))
            pins.append({"action": action, "from": frm, "to": to,
                         "from_tag": from_tag, "to_tag": to_tag})
    return pins, other


def is_self(pin, hive_repo):
    return pin["action"].lower() == (hive_repo or "").lower()


def render_notes(releases, from_tag, to_tag):
    """The releases after `from_tag` up to `to_tag`, newest first, as the
    API lists them. None when `to_tag` has no release."""
    tags = [r.get("tag_name") for r in releases]
    if not to_tag or to_tag not in tags:
        return None
    start = tags.index(to_tag)
    end = tags.index(from_tag) if from_tag in tags[start:] else start + 1
    parts = [f"# Release notes, {from_tag or 'unknown'} to {to_tag}\n"]
    for r in releases[start:end][:MAX_RELEASES]:
        parts.append(f"\n## {r.get('tag_name')} ({r.get('published_at')})\n\n"
                     f"{r.get('body') or '(no notes)'}\n")
    return cap("".join(parts), MAX_NOTES_BYTES)


def file_order(f):
    """The action's own manifest first, generated bundles last."""
    name = f.get("filename", "")
    manifest = name in ("action.yml", "action.yaml")
    generated = name.startswith("dist/") or name.endswith(".map")
    return (not manifest, generated, name)


def render_compare(compare, pin):
    lines = [f"# Compare {pin['action']} {pin['from']}...{pin['to']}",
             f"status: {compare.get('status')}, "
             f"commits: {compare.get('total_commits')}", "", "## Commits", ""]
    for c in compare.get("commits", []):
        message = ((c.get("commit") or {}).get("message") or "").splitlines()
        lines.append(f"- {c.get('sha', '')[:7]} {message[0] if message else ''}")
    lines += ["", "## Files"]
    for f in sorted(compare.get("files", []), key=file_order):
        lines += ["", f"### {f.get('filename')} ({f.get('status')}, "
                      f"+{f.get('additions')} -{f.get('deletions')})", ""]
        patch = f.get("patch")
        lines.append(cap(patch, MAX_PATCH_BYTES) if patch
                     else "(no patch: binary or too large)")
    return cap("\n".join(lines) + "\n", MAX_COMPARE_BYTES)


def cap(text, limit):
    data = text.encode()
    if len(data) <= limit:
        return text
    return (data[:limit].decode(errors="ignore")
            + f"\n\n[truncated by hive at {limit} bytes]\n")


def fetch_upstream(pins, out, hive_repo, gh_json=hp.gh_json):
    """Write each pin's evidence under `out` and return the manifest's pins:
    each one with `self`, `files` (written) and `failed` (why not)."""
    result = []
    for pin in pins:
        entry = {**pin, "self": is_self(pin, hive_repo), "files": [],
                 "failed": []}
        result.append(entry)
        if entry["self"]:
            continue
        folder = os.path.join(out, *pin["action"].split("/"))
        os.makedirs(folder, exist_ok=True)

        def write(name, text):
            path = os.path.join(folder, name)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            entry["files"].append(path)

        try:
            notes = render_notes(gh_json(
                "api", f"repos/{pin['action']}/releases?per_page=100"),
                pin["from_tag"], pin["to_tag"])
            if notes is None:
                entry["failed"].append(
                    f"release notes: no release named {pin['to_tag'] or '(none)'}")
            else:
                write(NOTES, notes)
        except (subprocess.CalledProcessError, ValueError) as e:
            entry["failed"].append(f"release notes: {type(e).__name__}")
        try:
            write(COMPARE, render_compare(gh_json(
                "api", f"repos/{pin['action']}/compare/"
                       f"{pin['from']}...{pin['to']}"), pin))
        except (subprocess.CalledProcessError, ValueError) as e:
            entry["failed"].append(f"compare: {type(e).__name__}")
    return result


def main(argv=None, gh_json=hp.gh_json):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--diff", required=True, help="the pull request's diff")
    f.add_argument("--hive-repo", required=True,
                   help="the hive's own repository, whose pins aren't fetched")
    f.add_argument("--out", required=True)
    f.add_argument("--output", default=None,
                   help="file to append manifest=<json> to ($GITHUB_OUTPUT)")
    args = parser.parse_args(argv)
    with open(args.diff, encoding="utf-8") as fh:
        pins, other = parse_pins(fh.read())
    os.makedirs(args.out, exist_ok=True)
    manifest = {"other_lines": other,
                "pins": fetch_upstream(pins, args.out, args.hive_repo,
                                       gh_json)}
    with open(os.path.join(args.out, MANIFEST), "w") as fh:
        json.dump(manifest, fh, indent=2)
    if args.output:
        with open(args.output, "a") as fh:
            fh.write(f"manifest={json.dumps(manifest, separators=(',', ':'))}\n")
    for pin in manifest["pins"]:
        state = ("hive itself, not fetched" if pin["self"] else
                 ", ".join(pin["failed"]) or "fetched")
        print(f"{pin['action']} {pin['from_tag'] or pin['from'][:7]} -> "
              f"{pin['to_tag'] or pin['to'][:7]}: {state}")
    print(f"other changed lines: {other}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
