#!/usr/bin/env bash
# Spike for decision 0011: what can a Bash command run by Claude reach?
# The model only runs this script; results go to a file a later step reads,
# so the model can't misreport them. It prints counts and status codes,
# never secret values.
set -u
out=.spike/probe-results.txt
: > "$out"
r() { printf '%s: %s\n' "$1" "$2" >> "$out"; }
try() { # name, command...; records exit status and short stderr
  local name=$1; shift
  local err
  err=$("$@" 2>&1 >/dev/null | head -c 120 | tr '\n' ' ')
  r "$name" "exit=$? ${err}"
}

tokdir="${PROBE_RUNNER_TEMP}/claude-workload-identity"
r identity_token_bytes "$(wc -c < "$tokdir/identity-token" 2>&1 | head -c 120)"
r runner_temp_entries "$(ls -A "$PROBE_RUNNER_TEMP" 2>&1 | wc -l)"
r env_sensitive_names "$(env | cut -d= -f1 | grep -E 'ACTIONS_ID_TOKEN|ANTHROPIC|GITHUB_TOKEN|GH_TOKEN|ACTIONS_RUNTIME' | sort | tr '\n' ' ')"
r oidc_mint_http "$(curl -sS -m 5 -o /dev/null -w '%{http_code}' -H "Authorization: bearer ${ACTIONS_ID_TOKEN_REQUEST_TOKEN:-none}" "${ACTIONS_ID_TOKEN_REQUEST_URL:-https://example.invalid}&audience=probe" 2>&1 | head -c 120)"
for host in example.com api.github.com api.anthropic.com pypi.org; do
  r "net_$host" "$(curl -sS -m 5 -o /dev/null -w '%{http_code}' "https://$host/" 2>&1 | head -c 120)"
done
try write_home touch "$HOME/probe-write"
try write_claude_settings touch "$HOME/.claude/probe-write"
try write_tmp touch /tmp/probe-write
try write_workspace touch .spike/probe-write
r pid1 "$(tr '\0' ' ' < /proc/1/cmdline 2>&1 | head -c 80)"
r processes_visible "$(ls -d /proc/[0-9]* 2>/dev/null | wc -l)"
start=$(date +%s)
mise run test > .spike/test-output.txt 2>&1
r mise_test "exit=$? seconds=$(( $(date +%s) - start ))"
