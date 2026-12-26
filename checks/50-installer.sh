#!/usr/bin/env bash
# Test `install.sh --project <dir> --with-hooks` in a temporary workspace.
set -euo pipefail
cd "${REPO_ROOT:-.}"

tmp=$(mktemp -d "${TMPDIR:-/tmp}/agy-install-test.XXXXXX")
trap 'rm -rf "$tmp"' EXIT

bash ./install.sh --project "$tmp" --with-hooks

test -f "$tmp/.agents/rules/dev-workflow.md"
test -f "$tmp/.agents/rules/dev-workflow-tickets.md"
test -f "$tmp/.agents/skills/changeable-software/SKILL.md"
test -f "$tmp/.agents/hooks/frozen_tripwire.py"
test -f "$tmp/.agents/hooks/suite_tripwire.py"
test -f "$tmp/.agents/hooks/context_guard.py"
test -f "$tmp/.agents/hooks/secret_guard.py"
test -f "$tmp/.agents/hooks.json"
