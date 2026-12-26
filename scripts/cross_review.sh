#!/usr/bin/env bash
# cross_review.sh: run an independent read-only review on a specific model (e.g., the opposite
# model family) via headless Antigravity CLI (`agy -p`) when `/swarm` is not active.
#
# Usage:
#   cross_review.sh --model <model-id> [--effort <level>] --brief <brief-file> [--cwd <repo-dir>]
#
# Enforces read-only verification by snapshotting `git status --porcelain` before and after
# the reviewer runs and failing if the reviewer mutated the checkout.
set -euo pipefail

model=""
effort="high"
brief=""
cwd="$(pwd)"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --model)  model="${2:-}"; shift 2 ;;
    --effort) effort="${2:-}"; shift 2 ;;
    --brief)  brief="${2:-}"; shift 2 ;;
    --cwd)    cwd="${2:-}"; shift 2 ;;
    *) echo "usage: cross_review.sh --model <model-id> [--effort <level>] --brief <brief-file> [--cwd <dir>]" >&2; exit 2 ;;
  esac
done

[[ -n "$model" ]] || { echo "cross_review.sh: --model is required" >&2; exit 2; }
[[ -n "$brief" && -f "$brief" ]] || { echo "cross_review.sh: --brief file not found: $brief" >&2; exit 2; }
[[ -d "$cwd" ]] || { echo "cross_review.sh: --cwd directory not found: $cwd" >&2; exit 2; }

if ! command -v agy >/dev/null 2>&1; then
  echo "cross_review.sh: 'agy' CLI is not on PATH in this environment." >&2
  echo "Use 'swarm' (action: add, model: \"$model\") for cross-family review, or fall back to invoke_subagent and record 'Same-family fallback: agy CLI unavailable' in the ticket report." >&2
  exit 3
fi

prompt="$(cat "$brief")"
before=""
if git -C "$cwd" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  before="$(git -C "$cwd" status --porcelain)"
fi

(
  cd "$cwd"
  agy -p "$prompt" --model "$model" --effort "$effort" </dev/null
)

if git -C "$cwd" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  after="$(git -C "$cwd" status --porcelain)"
  if [[ "$before" != "$after" ]]; then
    echo "cross_review.sh: reviewer modified the working tree; failing review." >&2
    exit 4
  fi
fi
