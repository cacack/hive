#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Load a repository's policy file and resolve each role's settings. No AI here.

  resolve  Read `.github/hive/hive.toml` from the default branch at one
           fixed commit, validate it, and write the role's settings as
           `name=value` lines ($GITHUB_OUTPUT).

The file is only ever read from the default branch, so a pull request can't
change the rules it is judged by. Without a file the legacy caller inputs
pass through unchanged. With one, the file wins and each legacy input that
is still set gets a warning. An invalid file fails the run. Stdlib only.
"""

import argparse
import base64
import re
import subprocess
import sys
import tomllib

import hive_builder as hb

POLICY_PATH = ".github/hive/hive.toml"
MERGE_MODES = ("human", "auto")
PR_TITLE_RULES = ("any", "plain")
APP_SLUG = re.compile(r"[A-Za-z0-9-]*")
# A lowercase DNS name: two labels or more, the last one letters only.
HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
HOST = re.compile(rf"(?:{HOST_LABEL}\.)+[a-z]{{1,63}}")
HOST_MAX = 253

# The schema's one home: table -> key -> (kind, default). A kind is `str`,
# `bool`, `int` (1 or more), `list` (of strings), or a tuple of the strings
# allowed. Every default equals the legacy input's default, or is the strict
# end for a key that never had an input. For the two path lists that default
# is empty, which protects nothing extra (see LOOSE_WHEN_EMPTY). For the
# setup hosts empty is the strict end: no egress beyond the Builder's fixed
# list. The build limit's default, 0, is no limit, as before the key existed.
# The standing issue's default, 0, is no standing issue.
SCHEMA = {
    "apps": {"builder": (str, ""), "inspector": (str, ""), "judge": (str, "")},
    "builder": {"protected_paths": (list, ()),  # beyond hb.PROTECTED_FLOOR
                "setup_hosts": (list, ()),  # egress the setup step also gets
                "max_in_flight": (int, 0),  # issues claimed and not merged
                "pr_title": (PR_TITLE_RULES, "any")},  # "plain": no type prefix
    "review": {"dependency_lockfile": (str, ""),
               "human_prs": (bool, False),  # review non-Builder pull requests
               "dependency_bumps": (bool, False)},  # review Dependabot bumps
    "merge": {"ordinary": (MERGE_MODES, "human"),
              "human_merge_paths": (list, ())},
    "product_owner": {"standing_issue": (int, 0)},  # the issue it ranks on
}


class PolicyError(Exception):
    """The policy file is invalid. Nothing is resolved from it."""


def check_string(where, value, in_list=False):
    if not isinstance(value, str):
        raise PolicyError(f"{where} is not a string")
    if "\n" in value or "\r" in value:
        raise PolicyError(f"{where} contains a line break")
    if in_list and "," in value:
        # Lists are written comma-separated (hb.read_list splits them again),
        # so a comma would split the item.
        raise PolicyError(f"{where} contains a comma; give each one its own "
                          f"item")
    if in_list and not value.strip():
        raise PolicyError(f"{where} is empty")
    return value


def check_slug(where, value):
    """An App is named by its slug. The legacy login inputs ended in `[bot]`,
    and a comma would name two Apps, so neither may pass."""
    if value.endswith("[bot]"):
        raise PolicyError(f'{where} is an App slug; drop the "[bot]"')
    if not APP_SLUG.fullmatch(value):
        raise PolicyError(f"{where} is not an App slug (letters, digits and "
                          f"hyphens only)")
    return value


def check_host(where, value):
    """A setup host opens network egress, so only a plain hostname passes.
    The port is hive's to choose, and a wildcard or an IP address would open
    more than one named host."""
    if len(value) > HOST_MAX or not HOST.fullmatch(value):
        raise PolicyError(
            f"{where} is not a hostname hive accepts: {value!r}. Write it "
            f"like proxy.golang.org: lowercase letters, digits, hyphens and "
            f"dots, at least two labels, the last one letters only; no "
            f"scheme, port, path, wildcard or IP address")
    return value


# (table, key) -> a further check on each item of that list.
ITEM_CHECKS = {("builder", "setup_hosts"): check_host}


def parse(text):
    """Return the full policy with defaults filled in, or raise PolicyError.
    Pure; no I/O."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise PolicyError(f"not valid TOML: {e}") from None
    for name in data:
        if name not in SCHEMA:
            raise PolicyError(f"unknown table {name!r}")
    policy = {}
    for table, keys in SCHEMA.items():
        given = data.get(table, {})
        if not isinstance(given, dict):
            raise PolicyError(f"{table} is not a table")
        for key in given:
            if key not in keys:
                raise PolicyError(f"unknown key {table}.{key!r}")
        policy[table] = {}
        for key, (kind, default) in keys.items():
            where = f"{table}.{key}"
            if key not in given:
                value = default
            elif kind is list:
                if not isinstance(given[key], list):
                    raise PolicyError(f"{where} is not a list")
                value = tuple(check_string(f"an item of {where}", item, True)
                              for item in given[key])
                if (table, key) in ITEM_CHECKS:
                    for item in value:
                        ITEM_CHECKS[table, key](f"an item of {where}", item)
            elif kind is bool:
                # Only a TOML boolean: "true" and 1 are not one.
                if not isinstance(given[key], bool):
                    raise PolicyError(f"{where} is not true or false")
                value = given[key]
            elif kind is int:
                # Only a TOML integer: true and "2" are not one. 0 would read
                # as no limit or no issue, so leave the key out for that.
                if (not isinstance(given[key], int)
                        or isinstance(given[key], bool) or given[key] < 1):
                    raise PolicyError(f"{where} is not a whole number of 1 "
                                      f"or more")
                value = given[key]
            else:
                value = check_string(where, given[key])
                if table == "apps":
                    check_slug(where, value)
                if kind is not str and value not in kind:
                    raise PolicyError(
                        f"{where} is not one of: {', '.join(kind)}")
            policy[table][key] = value
    return policy


def is_not_found(error):
    return "HTTP 404" in (error.stderr or "")


def fetch(repo, gh_json=hb.gh_json):
    """Return (text, sha): the policy file on the default branch's head
    commit, and that commit. `text` is None when the file does not exist.

    There is no ref argument on purpose: a caller can't name a pull
    request's head. Only a 404 on the file itself means "missing"."""
    branch = gh_json("api", f"repos/{repo}")["default_branch"]
    sha = gh_json("api", f"repos/{repo}/git/ref/heads/{branch}")["object"]["sha"]
    try:
        found = gh_json("api", f"repos/{repo}/contents/{POLICY_PATH}?ref={sha}")
    except subprocess.CalledProcessError as e:
        if is_not_found(e):
            return None, sha
        raise
    if (not isinstance(found, dict) or found.get("type") != "file"
            or found.get("encoding") != "base64"):
        raise PolicyError(f"{POLICY_PATH} is not a readable file")
    try:
        return base64.b64decode(found["content"]).decode("utf-8"), sha
    except ValueError:
        raise PolicyError(f"{POLICY_PATH} is not UTF-8 text") from None


def join(items):
    return ",".join(items)


def bot_login(slug):
    return f"{slug}[bot]" if slug else ""


def flag(value):
    return "true" if value else "false"


def endpoints(hosts):
    """Harden Runner's `allowed-endpoints` form: host:port, space-separated.
    The port is fixed here; a policy file can't choose one."""
    return " ".join(f"{host}:443" for host in hosts)


# Role -> output name -> how to read it from a policy. The output names are
# the legacy caller input names, plus POLICY_ONLY. Both reviewers add the
# `rework` label (the Inspector on a failed review, the Judge on a rework
# ruling), so both are trusted reviewer Apps for the Builder (decision 0012).
ROLES = {
    "builder": {
        "protected-paths": lambda p: join(p["builder"]["protected_paths"]),
        "trusted-reviewer-apps": lambda p: join(
            s for s in (p["apps"]["inspector"], p["apps"]["judge"]) if s),
        "setup-hosts": lambda p: endpoints(p["builder"]["setup_hosts"]),
        "max-in-flight": lambda p: str(p["builder"]["max_in_flight"]),
        "pr-title": lambda p: p["builder"]["pr_title"],
    },
    "inspector": {
        "human-merge-paths": lambda p: join(p["merge"]["human_merge_paths"]),
        "dependency-lockfile": lambda p: p["review"]["dependency_lockfile"],
        "reviewer-login": lambda p: bot_login(p["apps"]["inspector"]),
        # The App whose `in-review` label starts the Inspector:
        # claude-code-action refuses bot actors not in its allowed_bots.
        "builder-login": lambda p: bot_login(p["apps"]["builder"]),
        "human-prs": lambda p: flag(p["review"]["human_prs"]),
        "dependency-bumps": lambda p: flag(p["review"]["dependency_bumps"]),
    },
    "judge": {
        "inspector-login": lambda p: bot_login(p["apps"]["inspector"]),
        "judge-login": lambda p: bot_login(p["apps"]["judge"]),
        "auto-merge": lambda p: flag(p["merge"]["ordinary"] == "auto"),
        "dependency-lockfile": lambda p: p["review"]["dependency_lockfile"],
    },
    "reconciler": {
        "trusted-apps": lambda p: join(s for s in p["apps"].values() if s),
        "max-in-flight": lambda p: str(p["builder"]["max_in_flight"]),
        "standing-issue": lambda p: str(p["product_owner"]["standing_issue"]),
    },
    "product-owner": {
        "standing-issue": lambda p: str(p["product_owner"]["standing_issue"]),
        "max-in-flight": lambda p: str(p["builder"]["max_in_flight"]),
        # The Builder's paths, for the ranking. Never a caller input here.
        "builder-protected-paths": lambda p: join(
            p["builder"]["protected_paths"]),
    },
}

# Outputs that never had a caller input. `--input` refuses them, and without
# a file each one is its schema default.
POLICY_ONLY = frozenset({"human-prs", "dependency-bumps", "setup-hosts",
                         "max-in-flight",
                         "pr-title", "standing-issue",
                         "builder-protected-paths"})

# LEGACY: the caller inputs these three tables describe are deprecated
# (cacack/hive#39). When the inputs are removed from the workflows, delete
# the tables, `read_inputs`, `--input` and the legacy half of `resolve`.
LEGACY_DEFAULTS = {"auto-merge": "false"}  # every other input defaults to ""
# Inputs that hold a comma-separated list. Their readers strip whitespace
# around each item, so a line break in one (a folded YAML scalar) is harmless.
LIST_INPUTS = frozenset({"protected-paths", "trusted-reviewer-apps",
                         "human-merge-paths", "trusted-apps"})
# Path lists where empty is the loose end: the policy key each one moved to.
LOOSE_WHEN_EMPTY = {"protected-paths": "builder.protected_paths",
                    "human-merge-paths": "merge.human_merge_paths"}


def resolve(role, policy, inputs):
    """Return (settings, warnings) for a role. Pure; no I/O.

    `settings` maps each output name to the string written for it. `policy`
    is None when there is no file: the legacy inputs come back unchanged,
    and a POLICY_ONLY output is its default. With a file, the file wins. The
    one exception raises PolicyError: a path list the caller still sets and
    the file leaves empty, because letting the file win there would silently
    drop a protection."""
    outputs = ROLES[role]
    unknown = sorted(set(inputs) - (set(outputs) - POLICY_ONLY))
    if unknown:
        raise ValueError(f"{role} has no input named {', '.join(unknown)}")
    legacy = {name: inputs.get(name, LEGACY_DEFAULTS.get(name, ""))
              for name in outputs if name not in POLICY_ONLY}
    if policy is None:
        defaults = parse("")
        return {name: legacy[name] if name in legacy else read(defaults)
                for name, read in outputs.items()}, []
    settings = {name: read(policy) for name, read in outputs.items()}
    for name, key in LOOSE_WHEN_EMPTY.items():
        if name in legacy and hb.read_list(legacy[name]) and not settings[name]:
            raise PolicyError(
                f"the caller's `{name}` input lists paths, but {POLICY_PATH} "
                f"has no {key}. Move the paths into the file, or remove the "
                f"input if they should no longer apply")
    warnings = [
        f"{POLICY_PATH} sets this repository's policy, so the "
        f"`{name}` input is ignored; remove it from the caller workflow"
        for name in legacy if legacy[name] != LEGACY_DEFAULTS.get(name, "")]
    return settings, warnings


def read_inputs(pairs):
    inputs = {}
    for pair in pairs:
        name, sep, value = pair.partition("=")
        if not sep:
            raise ValueError(f"--input {pair!r} is not name=value")
        if name in LIST_INPUTS:
            value = " ".join(value.split())
        if "\n" in value or "\r" in value:
            raise ValueError(f"--input {name} contains a line break")
        inputs[name] = value
    return inputs


def main(argv=None, gh_json=hb.gh_json):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("resolve")
    r.add_argument("--role", required=True, choices=sorted(ROLES))
    r.add_argument("--repo", required=True)
    r.add_argument("--input", action="append", default=[], metavar="NAME=VALUE",
                   help="a legacy caller input; repeat for each one")
    r.add_argument("--output", default=None,
                   help="file to append the settings to ($GITHUB_OUTPUT)")
    args = parser.parse_args(argv)

    try:
        inputs = read_inputs(args.input)
        text, sha = fetch(args.repo, gh_json)
        try:
            policy = None if text is None else parse(text)
        except PolicyError as e:
            raise PolicyError(f"{POLICY_PATH} is invalid: {e}") from None
        settings, warnings = resolve(args.role, policy, inputs)
    except PolicyError as e:
        print(f"::error::{e}")
        return 1
    except ValueError as e:
        print(f"::error::{e}")
        return 2
    except subprocess.CalledProcessError as e:
        print(f"::error::could not read the policy for {args.repo}: "
              f"{' '.join((e.stderr or '').split()) or e}")
        return 1
    if policy is None:
        print(f"policy: no {POLICY_PATH} on the default branch at {sha}; "
              f"using the caller inputs")
    else:
        print(f"policy: read {POLICY_PATH} at {sha}")
    for warning in warnings:
        print(f"::warning::{warning}")
    lines = "".join(f"{name}={value}\n" for name, value in settings.items())
    sys.stdout.write(lines)
    if args.output:
        with open(args.output, "a") as f:
            f.write(lines)
    return 0


if __name__ == "__main__":
    sys.exit(main())
