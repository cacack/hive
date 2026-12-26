#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
#
# Exchange a fresh GitHub OIDC token for a short-lived Claude API token and
# write it atomically to $1. Runs on the runner, never in the Builder's
# container (decision 0011); the credential proxy reads the file (0033).
# Needs the job's id-token permission and the federation identifiers in
# ANTHROPIC_* variables.
set -euo pipefail
out=$1
jwt=$(curl -sSf -H "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \
  "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=https://api.anthropic.com" | jq -r .value)
echo "::add-mask::$jwt"
body=$(jq -n --arg a "$jwt" \
  --arg rule "$ANTHROPIC_FEDERATION_RULE_ID" --arg org "$ANTHROPIC_ORGANIZATION_ID" \
  --arg sa "$ANTHROPIC_SERVICE_ACCOUNT_ID" --arg ws "${ANTHROPIC_WORKSPACE_ID:-}" '
  {grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer", assertion: $a,
   federation_rule_id: $rule, organization_id: $org, service_account_id: $sa}
  + (if $ws == "" then {} else {workspace_id: $ws} end)')
resp=$(curl -sS -X POST https://api.anthropic.com/v1/oauth/token \
  -H 'Content-Type: application/json' \
  -H 'anthropic-beta: oauth-2025-04-20,oidc-federation-2026-04-01' -d "$body")
tok=$(jq -r '.access_token // empty' <<<"$resp")
if [ -z "$tok" ]; then
  echo "token exchange failed: $(jq -c '{error}' <<<"$resp" 2>/dev/null)" >&2
  exit 1
fi
echo "::add-mask::$tok"
umask 077
printf '%s' "$tok" > "$out.tmp"
chmod 644 "$out.tmp" # the credential proxy's container reads it
mv -f "$out.tmp" "$out"
echo "token exchanged at $(date -u +%T), expires in $(jq -r .expires_in <<<"$resp")s"
