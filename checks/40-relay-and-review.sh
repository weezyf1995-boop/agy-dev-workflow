#!/usr/bin/env bash
# Test scripts/relay.sh and scripts/cross_review.sh argument validation.
set -euo pipefail
cd "${REPO_ROOT:-.}"

out=$(./scripts/relay.sh "$PWD" "Continue from /tmp/handoff.md")
echo "$out" | grep -q "agy "

# Relative folder must fail with exit 2
if ./scripts/relay.sh "relative/dir" "hi" >/dev/null 2>&1; then
  echo "relay.sh accepted relative folder"
  exit 1
fi

# cross_review.sh missing --model must fail with exit 2
if ./scripts/cross_review.sh >/dev/null 2>&1; then
  echo "cross_review.sh succeeded without arguments"
  exit 1
fi
