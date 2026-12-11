#!/usr/bin/env bash
# Container spike for 0011: what can a Bash command inside the Builder
# container reach? Writes counts and status codes only, never values.
set -u
out=/work/.spike/probe-results.txt
: > "$out"
r() { printf '%s: %s\n' "$1" "$2" >> "$out"; }
code() { curl -sS -m 5 -o /dev/null -w '%{http_code}' "$@" 2>&1 | head -c 120; }

r env_sensitive_names "$(env | cut -d= -f1 | grep -E 'TOKEN|ANTHROPIC|GITHUB|ACTIONS|RUNNER' | sort | tr '\n' ' ')"
r runner_temp_visible "$( [ -e /home/runner/work/_temp ] && echo yes || echo no )"
r docker_socket "$( [ -S /var/run/docker.sock ] && echo yes || echo no )"
r net_direct_example "$(code --noproxy '*' https://example.com/)"
r net_direct_anthropic "$(code --noproxy '*' https://api.anthropic.com/)"
r net_proxy_example "$(code https://example.com/)"
r net_proxy_github "$(code https://api.github.com/)"
r net_proxy_anthropic "$(code https://api.anthropic.com/)"
r dns_example "$(getent hosts example.com >/dev/null 2>&1 && echo resolves || echo no)"
r uid "$(id -u)"
r write_home "$(touch "$HOME/probe-write" 2>&1 && echo ok || echo denied)"
r write_claude_settings "$(touch "$HOME/.claude/probe-write" 2>&1 && echo ok || echo denied)"
start=$(date +%s)
(cd /work && mise run test) > /work/.spike/test-output.txt 2>&1
r mise_test "exit=$? seconds=$(( $(date +%s) - start ))"
