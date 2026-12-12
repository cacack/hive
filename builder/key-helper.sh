#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-only
# Claude Code's apiKeyHelper inside the Builder container: print the token
# the runner keeps fresh in this read-only mount (decision 0011).
exec cat /run/hive/token
