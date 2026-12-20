# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""The hive labels and stop rules the board reads.

A copy of what scripts/hive_planner.py defines, because the plugin ships
without hive's scripts. tests/test_beekeeper_plugin.py fails when the two
disagree, so change both together. Standard library only.
"""
import json
import subprocess

STOP_LABEL = "agent-stop"
# The repository-wide stop switch (0023): a repository label, not an issue
# label. HALT_LABEL stops every role; HALT_LABEL + ":" + a role stops that one.
HALT_LABEL = "hive-stop"
ROLES = frozenset({"planner", "builder", "inspector", "judge", "reconciler",
                   "product-owner", "explorer"})
DONE_LABEL = "triaged"
HUMAN_LABEL = "needs-human"


def gh_json(*args):
    out = subprocess.run(["gh", *args], check=True, capture_output=True,
                         text=True).stdout
    return json.loads(out)


def is_halt_label(name):
    """GitHub label names ignore case, so the switch does too."""
    name = name.lower()
    return name == HALT_LABEL or name.startswith(HALT_LABEL + ":")


def halt_reason(repo_labels, role):
    """Return why the stop switch stops `role`, or None. `repo_labels` is
    the repository's labels. A role name hive doesn't know stops every role:
    a misspelled switch must not leave the hive running."""
    for name in sorted(l["name"] for l in repo_labels):
        if not is_halt_label(name):
            continue
        key = name.lower()
        target = key[len(HALT_LABEL) + 1:]
        if key == HALT_LABEL or target == role or target not in ROLES:
            return f"the repository has the {name} label"
    return None
