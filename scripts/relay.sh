#!/usr/bin/env bash
# Hands work to a fresh Antigravity session when the context guard calls for a relaunch at a boundary.
# In App/Web/Remote sessions, prefer the built-in `create_trigger` tool (`schedule_type: "one_off"`,
# `resume_current_conversation: false`). In CLI sessions, this helper prints the exact `agy` launch
# command (and copies it to macOS pbcopy when on Darwin).
#
# Usage: relay.sh <absolute folder> <prompt...>
set -euo pipefail

[[ $# -ge 2 ]] || { echo "usage: relay.sh <absolute folder> <prompt...>" >&2; exit 2; }
folder="$1"; shift; prompt="$*"
[[ "$folder" == /* && -d "$folder" ]] || { echo "relay: not an absolute folder: $folder" >&2; exit 2; }
(( ${#prompt} <= 5000 )) || { echo "relay: prompt over 5,000 characters; put it in the handoff file and pass the path" >&2; exit 2; }

cmd=$(python3 -c 'import shlex, sys; print(f"cd {shlex.quote(sys.argv[1])} && agy {shlex.quote(sys.argv[2])}")' "$folder" "$prompt")

copied=""
if [[ "$(uname)" == "Darwin" ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "$cmd" | pbcopy >/dev/null 2>&1 && copied=" (copied to clipboard)" || true
fi

echo "relay: start a fresh Antigravity session in $folder${copied}:"
echo "  $cmd"
