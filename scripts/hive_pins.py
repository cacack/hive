#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Propose bumps for the Builder's pins that Dependabot can't update.

Each pin in PINS names where it lives and where its releases come from.
A release is proposed only once it is MIN_AGE old, and a gitleaks bump
carries the checksum of the new version's tarball. No AI: the pins
workflow runs this weekly and opens one pull request per pin; a person
merges it. builder/Dockerfile's base image is Dependabot's (dependabot.yml).

Every pinned value in builder.yml and the Dockerfile must have an update
path here, in MANUAL or in Dependabot; tests/test_hive_pins.py fails
otherwise.
Stdlib only.
"""

import argparse
import base64
import datetime
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOW = ".github/workflows/builder.yml"
PLUGINS = ".github/plugins.sha"
MIN_AGE = datetime.timedelta(days=14)
GITLEAKS_ASSET = "gitleaks_{v}_linux_x64.tar.gz"

# Pins this script bumps: name -> (file it lives in, where releases come from).
PINS = {
    "CLAUDE_CODE_VERSION": (WORKFLOW, "npm: @anthropic-ai/claude-code"),
    "MISE_VERSION": (WORKFLOW, "GitHub releases: jdx/mise"),
    "PROXY_IMAGE": (WORKFLOW, "Docker Hub: the pinned tag's digest"),
    "GITLEAKS_VERSION": (WORKFLOW, "GitHub releases: gitleaks/gitleaks, "
                         "with GITLEAKS_SHA256"),
    "PLUGINS_SHA": (PLUGINS, "GitHub commits: cacack/claude-code-plugins"),
}
# Pins that move only with their partner, or only by hand, and why.
MANUAL = {
    "GITLEAKS_SHA256": "bumped with GITLEAKS_VERSION",
    "CLAUDE_MODEL": "a model change is a maintainer decision "
                    "(docs/architecture/flows.md#models)",
}
# Values in builder.yml's env that aren't pins.
NOT_PINS = {"TARGET", "IMAGE"}
# A version, a commit SHA or a digest: what a pin in builder.yml looks like.
PIN_LIKE = re.compile(r"\d+\.\d+\.\d+|\b[0-9a-f]{40}\b|\b[0-9a-f]{64}\b")


def get(url, accept="application/json"):
    headers = {"User-Agent": "hive-pins", "Accept": accept}
    token = os.environ.get("GH_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def get_json(url):
    return json.loads(get(url))


def parse_time(text):
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))


def version_key(text):
    """(1, 2, 3) for "1.2.3" or "v1.2.3"; None for anything else, such as
    a prerelease."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)+)", text)
    return tuple(int(p) for p in m.group(1).split(".")) if m else None


def newest(candidates, cutoff):
    """The highest version released at or before cutoff, or None.
    candidates: (version, released) pairs."""
    old = [(version_key(v), v) for v, t in candidates
           if version_key(v) and t <= cutoff]
    return max(old)[1] if old else None


# Each latest_* returns the newest value at least MIN_AGE old, or None.

def latest_claude_code(current, cutoff, fetch=get_json):
    doc = fetch("https://registry.npmjs.org/@anthropic-ai/claude-code")
    return newest([(v, parse_time(t)) for v, t in doc["time"].items()], cutoff)


def latest_release(repo, cutoff, fetch=get_json):
    releases = fetch(f"https://api.github.com/repos/{repo}/releases?per_page=50")
    v = newest([(r["tag_name"], parse_time(r["published_at"])) for r in releases
                if not r["draft"] and not r["prerelease"] and r["published_at"]],
               cutoff)
    return v.removeprefix("v") if v else None


def latest_mise(current, cutoff, fetch=get_json):
    return latest_release("jdx/mise", cutoff, fetch)


def latest_gitleaks(current, cutoff, fetch=get_json):
    return latest_release("gitleaks/gitleaks", cutoff, fetch)


def latest_image(current, cutoff, fetch=get_json):
    """The tag's current digest, once it has been the tag's for MIN_AGE.
    Docker Hub lists only a tag's current digest, so a tag pushed more
    often than that is proposed only in a quiet spell."""
    image, tag = current.split("@", 1)[0].split(":", 1)
    namespace, _, repo = image.rpartition("/")
    doc = fetch("https://hub.docker.com/v2/namespaces/"
                f"{namespace or 'library'}/repositories/{repo}/tags/{tag}")
    if parse_time(doc["tag_last_pushed"]) > cutoff:
        return None
    return f"{image}:{tag}@{doc['digest']}"


def latest_plugins(current, cutoff, fetch=get_json):
    """The default branch's newest commit at least MIN_AGE old, if it is
    ahead of the current pin; never a step back."""
    api = "https://api.github.com/repos/cacack/claude-code-plugins/"
    until = cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")
    commits = fetch(api + f"commits?until={until}&per_page=1")
    if not commits or commits[0]["sha"] == current:
        return None
    sha = commits[0]["sha"]
    ahead = fetch(api + f"compare/{current}...{sha}")["status"] == "ahead"
    return sha if ahead else None


LATEST = {
    "CLAUDE_CODE_VERSION": latest_claude_code,
    "MISE_VERSION": latest_mise,
    "PROXY_IMAGE": latest_image,
    "GITLEAKS_VERSION": latest_gitleaks,
    "PLUGINS_SHA": latest_plugins,
}


def gitleaks_sha256(version, download=get):
    """The linux x64 tarball's sha256: computed from the tarball, and
    required to match the release's checksums file."""
    asset = GITLEAKS_ASSET.format(v=version)
    base = f"https://github.com/gitleaks/gitleaks/releases/download/v{version}/"
    sums = download(base + f"gitleaks_{version}_checksums.txt",
                    accept="text/plain").decode()
    listed = [line.split()[0] for line in sums.splitlines()
              if line.split()[1:] == [asset]]
    actual = hashlib.sha256(download(base + asset,
                                     accept="application/octet-stream")).hexdigest()
    if listed != [actual]:
        raise SystemExit(f"gitleaks {version}: checksum {actual} does not "
                         f"match the release's checksums file ({listed})")
    return actual


def workflow_env(text):
    """builder.yml's top-level env, as {name: value}."""
    m = re.search(r"^env:\n((?:  .*\n)+)", text, re.M)
    return dict(re.findall(r"^  ([A-Z0-9_]+): (.*)$", m.group(1), re.M))


def unaccounted_pins(text):
    """Lines of builder.yml holding a pin-like value with no update path,
    as (line number, line). A `uses:` line is Dependabot's; an env line
    for a name in PINS or MANUAL is this script's or a person's."""
    owned = re.compile(rf"^  ({'|'.join(sorted({*PINS, *MANUAL}))}): ")
    return [(n, line) for n, line in enumerate(text.splitlines(), 1)
            if PIN_LIKE.search(line)
            and not re.match(r"\s*(- )?uses: ", line)
            and not owned.match(line)]


def set_env(text, name, value):
    new, n = re.subn(rf"^(  {name}: ).*$", lambda m: m.group(1) + value,
                     text, flags=re.M)
    if n != 1:
        raise SystemExit(f"{name}: expected one line in {WORKFLOW}, found {n}")
    return new


def current(root, name):
    path, _ = PINS[name]
    text = (root / path).read_text()
    return text.strip() if path == PLUGINS else workflow_env(text)[name]


def label(name, value):
    """A short form of a pin's value, for a branch name and a title."""
    if name == "PROXY_IMAGE":
        return value.rsplit("sha256:", 1)[1][:12]
    if name == "PLUGINS_SHA":
        return value[:12]
    return value


def bump(root, name, now, fetch=get_json, download=get):
    """Rewrite the pin to its newest release at least MIN_AGE old. Returns
    the new value's label, or None when the pin is already there."""
    old = current(root, name)
    new = LATEST[name](old, now - MIN_AGE, fetch)
    if not new or new == old:
        return None
    if name in ("CLAUDE_CODE_VERSION", "MISE_VERSION", "GITLEAKS_VERSION") \
            and version_key(new) <= version_key(old):
        return None
    path, _ = PINS[name]
    if path == PLUGINS:
        (root / path).write_text(new + "\n")
        return label(name, new)
    text = set_env((root / path).read_text(), name, new)
    if name == "GITLEAKS_VERSION":
        text = set_env(text, "GITLEAKS_SHA256", gitleaks_sha256(new, download))
    (root / path).write_text(text)
    return label(name, new)


def pr_body(name, old, new):
    _, source = PINS[name]
    return (f"Bumps `{name}` from `{old}` to `{new}` ({source}).\n\n"
            f"The new value has been released for at least {MIN_AGE.days} "
            "days. Opened by the pins workflow (`scripts/hive_pins.py`), "
            "which uses no AI; a person reviews and merges it.\n")


def git(*args, root):
    return subprocess.run(["git", *args], cwd=root, check=True, text=True,
                          capture_output=True).stdout.strip()


def open_prs(root, repo, base, now):
    """For each pin with a newer release, push a branch from base and open a
    pull request, unless that branch already exists."""
    token = os.environ["GH_TOKEN"]
    auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    header = f"http.https://github.com/.extraheader=AUTHORIZATION: basic {auth}"
    url = f"https://github.com/{repo}.git"
    failed = []
    for name in PINS:
        git("checkout", "--quiet", "--detach", base, root=root)
        try:
            open_pr(root, repo, base, now, name, header, url)
        except (Exception, SystemExit) as e:
            # One failing pin must not stop the pins after it. A failed
            # command's own text would carry the auth header, so not that.
            if isinstance(e, subprocess.CalledProcessError):
                e = f"{e.cmd[0]} exited {e.returncode}: {e.stderr or ''}".strip()
            print(f"{name}: failed: {e}", file=sys.stderr)
            git("checkout", "--quiet", "--", ".", root=root)
            failed.append(name)
    if failed:
        raise SystemExit(f"pins that failed: {', '.join(failed)}")


def open_pr(root, repo, base, now, name, header, url):
    """Bump one pin and open its pull request, unless it is current or its
    branch already exists."""
    old = current(root, name)
    short = bump(root, name, now)
    if short is None:
        print(f"{name}: current ({old})")
        return
    new = current(root, name)
    branch = f"pins/{name.lower().replace('_', '-')}-{short}"
    exists = subprocess.run(["git", "-c", header, "ls-remote", "--exit-code",
                             url, f"refs/heads/{branch}"], cwd=root,
                            capture_output=True).returncode == 0
    if exists:
        print(f"{name}: {branch} already exists")
        git("checkout", "--quiet", "--", ".", root=root)
        return
    title = f"Bump {name} to {short}"
    git("-c", "user.name=hive-steward[bot]",
        "-c", "user.email=hive-steward[bot]@users.noreply.github.com",
        "commit", "--quiet", "--all", "--message",
        f"fix(deps): bump {name} to {short}", root=root)
    git("-c", header, "push", "--quiet", url, f"HEAD:refs/heads/{branch}",
        root=root)
    subprocess.run(["gh", "pr", "create", "--repo", repo, "--base", base,
                    "--head", branch, "--title", title, "--body-file", "-"],
                   check=True, text=True, input=pr_body(name, old, new))
    print(f"{name}: opened {branch}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="print each pin and its proposed value; change nothing")
    p = sub.add_parser("open-prs", help="open a pull request per pin with a newer release")
    p.add_argument("--repo", required=True)
    p.add_argument("--base", default="main")
    args = parser.parse_args(argv)
    now = datetime.datetime.now(datetime.timezone.utc)
    if args.cmd == "check":
        cutoff = now - MIN_AGE
        for name in PINS:
            old = current(ROOT, name)
            print(f"{name}: {old} -> {LATEST[name](old, cutoff)}")
    else:
        open_prs(ROOT, args.repo, args.base, now)


if __name__ == "__main__":
    sys.exit(main())
