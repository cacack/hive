#!/usr/bin/env bash
# Exchange a fresh GitHub OIDC token for a short-lived Claude API token and
# write it atomically to $1. Runs on the host, never in the container.
set -euo pipefail
out=$1
jwt=$(curl -sSf -H "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \
  "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=https://api.anthropic.com" | jq -r .value)
echo "::add-mask::$jwt"
body=$(jq -n --arg a "$jwt" '{
  grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer", assertion: $a,
  federation_rule_id: "fdrl_01PHskTYfepAJAS5mJD6c9S4",
  organization_id: "1ad87528-1f7c-4f9c-bf30-7f02422df021",
  service_account_id: "svac_01ADe242CbdQh5ReeoKruKJA",
  workspace_id: "wrkspc_01A9j6yLVqFZQREwhgaYEWqy"}')
resp=$(curl -sS -X POST https://api.anthropic.com/v1/oauth/token \
  -H 'Content-Type: application/json' \
  -H 'anthropic-beta: oauth-2025-04-20,oidc-federation-2026-04-01' -d "$body")
tok=$(jq -r '.access_token // empty' <<<"$resp")
[ -n "$tok" ] || { echo "exchange failed: $(jq -c '{error}' <<<"$resp" 2>/dev/null)" >&2; exit 1; }
echo "::add-mask::$tok"
umask 077
printf '%s' "$tok" > "$out.tmp"
chmod 644 "$out.tmp" # the container user reads it through the helper
mv -f "$out.tmp" "$out"
echo "exchanged at $(date -u +%T), expires_in $(jq -r .expires_in <<<"$resp")"
