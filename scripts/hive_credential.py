#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Decide how a role reaches Claude: federation or a Claude Code seat. No AI here.

  check  Read which credential the caller passed and write
         `claude-access=federation|seat` ($GITHUB_OUTPUT).

Exactly one must be passed (decision 0033). claude-code-action lets a seat
token silently win over federation, so passing both is an error, not a
preference. This never sees the seat token, only whether there is one.
Stdlib only.
"""

import argparse
import os
import sys

FEDERATION = "federation"
SEAT = "seat"
SECRET = "CLAUDE_CODE_OAUTH_TOKEN"
# Caller input -> the variable the gate passes it in.
REQUIRED = {
    "anthropic-organization-id": "ANTHROPIC_ORGANIZATION_ID",
    "anthropic-federation-rule-id": "ANTHROPIC_FEDERATION_RULE_ID",
    "anthropic-service-account-id": "ANTHROPIC_SERVICE_ACCOUNT_ID",
}
OPTIONAL = {"anthropic-workspace-id": "ANTHROPIC_WORKSPACE_ID"}


class CredentialError(Exception):
    """The caller passed no usable credential, or more than one."""


def choose(inputs, has_seat):
    """Return FEDERATION or SEAT, or raise CredentialError. Pure; no I/O.

    `inputs` maps caller input names to their values."""
    given = [name for name in (*REQUIRED, *OPTIONAL)
             if inputs.get(name, "").strip()]
    if has_seat:
        if given:
            raise CredentialError(
                f"the caller passes both the {SECRET} secret and "
                f"{', '.join(given)}. Pass one or the other")
        return SEAT
    if not given:
        raise CredentialError(
            f"the caller passes no Claude credential. Pass the anthropic-* "
            f"identifiers, or the {SECRET} secret (an unset secret counts "
            f"as not passed)")
    missing = [name for name in REQUIRED if name not in given]
    if missing:
        raise CredentialError(f"federation also needs {', '.join(missing)}")
    return FEDERATION


def main(argv=None, env=os.environ):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("--output", default=None,
                   help="file to append the choice to ($GITHUB_OUTPUT)")
    args = parser.parse_args(argv)
    inputs = {name: env.get(var, "")
              for name, var in {**REQUIRED, **OPTIONAL}.items()}
    try:
        access = choose(inputs, env.get("HAS_SEAT_TOKEN") == "true")
    except CredentialError as e:
        print(f"::error::{e}. See USAGE.md, step 1.")
        return 1
    line = f"claude-access={access}\n"
    sys.stdout.write(line)
    if args.output:
        with open(args.output, "a") as f:
            f.write(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
