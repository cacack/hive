#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Give a reviewer the default branch's memory files, not the head's.

Claude Code loads `CLAUDE.md`, `CLAUDE.local.md` and `AGENTS.md` as
guidance on its own. In a pull request's head they are part of the change
under review, so a change could steer its own reviewer (#138). The
Inspector and the Judge run this before the model starts, in every mode:

  1. remove every such file from the checkout, any case, any depth, except
     hive's own checkout under `.hive/`;
  2. write back the copies on the default branch, so the repository's
     guidance still reaches the reviewer. The pull request's changes to
     them stay visible in the diff file. A copy with an `@path` import is
     not written back: what it imports would be the head's version.

Removal is the control and always runs. Restoring is best effort: if the
default branch can't be read, the review goes on without those files.
Stdlib only, plus `gh`.
"""

import argparse
import base64
import os
import pathlib
import re
import shutil
import sys

import hive_planner as hp

# Grow this when Claude Code loads another name (flows.md says so too).
NAMES = ("claude.md", "claude.local.md", "agents.md")
HIVE = ".hive"  # hive's own checkout, trusted
NOT_RESTORED = (".hive", ".hive-context")  # written by hive, not the repository
BLOB_MODES = ("100644", "100755")
# Claude Code expands `@path` in these files, reading the imported file
# from the checkout, which is the head. Broader than Claude Code's own
# parser (it skips code spans and blocks); a false match only costs the
# copy, never lets one through.
IMPORT = re.compile(r"(?:^|\s)@\S")


def is_memory(name):
    return name.lower() in NAMES


def shown(path):
    """A path for the log. A line break can't start a workflow command."""
    return str(path).replace("\n", "?").replace("\r", "?")


def strip(root):
    """Remove every memory file under root but `.hive/`. Returns their paths."""
    root = pathlib.Path(root)
    removed = []
    for dirpath, dirnames, filenames in os.walk(root):
        here = pathlib.Path(dirpath)
        if here == root and HIVE in dirnames:
            dirnames.remove(HIVE)
        for name in list(dirnames) + filenames:
            if not is_memory(name):
                continue
            path = here / name
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
                dirnames.remove(name)
            else:
                path.unlink()
            removed.append(path.relative_to(root).as_posix())
    return sorted(removed)


def wanted(entry):
    """A tree entry that is a regular memory file the repository owns."""
    parts = entry["path"].split("/")
    return (entry.get("type") == "blob" and entry.get("mode") in BLOB_MODES
            and is_memory(parts[-1]) and parts[0] not in NOT_RESTORED
            and "" not in parts and "." not in parts and ".." not in parts)


def write_inside(root, rel, data):
    """Write data at root/rel without following a link the head planted.
    Returns False, writing nothing, when the path isn't a plain one."""
    root = pathlib.Path(root)
    *dirs, name = rel.split("/")
    here = root
    for part in dirs:
        here = here / part
        if here.is_symlink() or (here.exists() and not here.is_dir()):
            return False
        here.mkdir(exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    try:
        fd = os.open(here / name, flags, 0o644)
    except FileExistsError:
        return False
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return True


def imports(data):
    return bool(IMPORT.search(data.decode("utf-8", errors="replace")))


def restore(root, entries, read_blob):
    """Write each memory file in a default-branch tree into root.
    Returns restored paths and (path, reason) for each one refused."""
    restored, refused = [], []
    for entry in sorted(entries, key=lambda e: e["path"]):
        if not wanted(entry):
            continue
        try:
            data = read_blob(entry["sha"])
        except Exception as err:  # the rest can still be restored and logged
            refused.append((entry["path"], f"could not be read: {type(err).__name__}"))
            continue
        if imports(data):
            refused.append((entry["path"], "imports other files"))
        elif write_inside(root, entry["path"], data):
            restored.append(entry["path"])
        else:
            refused.append((entry["path"], "not a plain path in the checkout"))
    return restored, refused


def default_tree(repo):
    """(branch, commit, tree entries, truncated) of the default branch."""
    branch = hp.gh_json("repo", "view", repo, "--json",
                        "defaultBranchRef")["defaultBranchRef"]["name"]
    commit = hp.gh_json("api", f"repos/{repo}/commits/{branch}")["sha"]
    tree = hp.gh_json("api", f"repos/{repo}/git/trees/{commit}?recursive=1")
    return branch, commit, tree["tree"], bool(tree.get("truncated"))


def gh_blob(repo):
    def read(sha):
        blob = hp.gh_json("api", f"repos/{repo}/git/blobs/{sha}")
        return base64.b64decode(blob["content"])
    return read


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    for path in strip(args.root):
        print(f"removed: {shown(path)}")
    try:
        branch, commit, entries, truncated = default_tree(args.repo)
        restored, refused = restore(args.root, entries, gh_blob(args.repo))
    except Exception as err:  # best effort: the removal above already held
        print(f"::warning::Memory files not restored from the default branch: "
              f"{shown(type(err).__name__)}")
        return 0
    if truncated:
        print("::warning::The default branch's tree was truncated; "
              "some memory files may not be restored.")
    for path in restored:
        print(f"restored: {shown(path)} from {branch} at {commit}")
    for path, reason in refused:
        print(f"refused: {shown(path)} ({reason})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
