#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Credential shapes, and the screen that keeps them inside a think job. No AI here.

  screen  Read the session's structured output from the execution file and
          write it to a step output as one line of JSON. If it holds a
          credential shape, write nothing and fail the job: the output
          never leaves it.

The patterns are a backstop. They catch a credential pasted as it is, not
one the model was talked into encoding. Stdlib only.
"""

import argparse
import json
import re
import sys

# Credentials a hive job handles or could reach, plus common key shapes. The
# one list: every role's validator, the Builder's patch check and the think
# jobs' screen read it.
SECRET_PATTERNS = [
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"), "a Claude API key or token"),
    (re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
     "a JWT"),
    (re.compile(r"\bgh[opsur]_[A-Za-z0-9]{30,}"), "a GitHub token"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{30,}"), "a GitHub token"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "a private key"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "an AWS access key"),
]


def find_secret(text):
    """What the first credential shape in text looks like, or None."""
    for pattern, what in SECRET_PATTERNS:
        if pattern.search(text):
            return what
    return None


def strings(value):
    """Every string in a JSON value, keys included."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from strings(item)


def screen(execution):
    """Return (line, what) for a session's execution log.

    line is the structured output as one line of JSON, or "" when the
    session returned none. what names a credential shape found in it, and
    then line is ""."""
    results = [m for m in execution
               if isinstance(m, dict) and m.get("type") == "result"]
    output = results[-1].get("structured_output") if results else None
    if output is None:
        return "", None
    line = json.dumps(output, separators=(",", ":"))
    # Each string as the model wrote it, then the whole line, which also
    # catches a shape split across nothing but JSON's own punctuation.
    for text in (*strings(output), line):
        what = find_secret(text)
        if what:
            return "", what
    return line, None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    scr = sub.add_parser("screen")
    scr.add_argument("--execution-file", required=True)
    scr.add_argument("--output", required=True,
                     help="the step's GITHUB_OUTPUT file; gets json=<line>")
    args = parser.parse_args(argv)

    with open(args.execution_file) as f:
        line, what = screen(json.load(f))
    if what:
        # A fixed message: never the text, never where in it.
        print(f"::error::The model's output holds what looks like {what}. "
              "It is withheld and this job fails.")
        return 1
    with open(args.output, "a") as f:
        f.write(f"json={line}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
