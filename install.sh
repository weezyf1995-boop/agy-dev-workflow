#!/usr/bin/env bash
# Installs the agy-dev-workflow stack for Google Antigravity, either globally
# (~/.gemini/config) or into a specific project workspace (.agents/).
#
# Usage:
#   bash install.sh                    install globally (~/.gemini/config) at pinned commits
#   bash install.sh --update           install newest upstream skill commits & rewrite install/skills.lock
#   bash install.sh --project <dir>    install rules, changeable-software & hooks into <dir>/.agents/
#   bash install.sh --with-hooks       also merge/write hooks.json automatically
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
AGY_DIR="${AGY_CONFIG_DIR:-$HOME/.gemini/config}"
BACKUP="$AGY_DIR/workflow-backup/$(date +%Y%m%d-%H%M%S)"
REPO_LOCK="$HERE/install/skills.lock"
LOCK_DIR="$AGY_DIR/skills-lock"

UPDATE=0
WITH_HOOKS=0
PROJECT_DIR=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --update)     UPDATE=1; shift ;;
    --with-hooks) WITH_HOOKS=1; shift ;;
    --project)    PROJECT_DIR="${2:-}"; shift 2 ;;
    *) echo "Usage: bash install.sh [--update] [--with-hooks] [--project <dir>]" >&2; exit 2 ;;
  esac
done

command -v git >/dev/null || { echo "git is required: https://git-scm.com" >&2; exit 1; }
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
if [[ "$UPDATE" -eq 0 && ! -f "$REPO_LOCK" ]]; then
  echo "$REPO_LOCK is missing. Restore it from git, or run: bash install.sh --update" >&2
  exit 1
fi

# Matt Pocock's skills, by name, so in-progress and deprecated folders stay out.
POCOCK=(grill-with-docs grill-me grilling handoff to-spec to-tickets implement tdd code-review
  codebase-design domain-modeling diagnosing-bugs prototype research triage wayfinder
  improve-codebase-architecture setup-matt-pocock-skills wizard
  ask-matt to-questionnaire wait-what teach writing-for-agents)

# Only six of Addy Osmani's skills: the rest of his pack overlaps the Pocock flow.
ADDY=(shipping-and-launch observability-and-instrumentation security-and-hardening
  deprecation-and-migration ci-cd-and-automation performance-optimization)

if [[ -n "$PROJECT_DIR" ]]; then
  [[ -d "$PROJECT_DIR" ]] || { echo "Project directory not found: $PROJECT_DIR" >&2; exit 1; }
  AGENTS_DIR="$PROJECT_DIR/.agents"
  mkdir -p "$AGENTS_DIR/rules" "$AGENTS_DIR/skills" "$AGENTS_DIR/hooks"
  cp "$HERE/workflow/dev-workflow.md" "$AGENTS_DIR/rules/dev-workflow.md"
  cp "$HERE/workflow/dev-workflow-tickets.md" "$AGENTS_DIR/rules/dev-workflow-tickets.md"
  rm -rf "$AGENTS_DIR/skills/changeable-software"
  cp -R "$HERE/skills/changeable-software" "$AGENTS_DIR/skills/"
  for s in context_guard.py frozen_tripwire.py suite_tripwire.py secret_guard.py; do
    cp "$HERE/scripts/$s" "$AGENTS_DIR/hooks/$s"
  done
  if [[ "$WITH_HOOKS" -eq 1 || ! -f "$AGENTS_DIR/hooks.json" ]]; then
    cp "$HERE/templates/project-hooks.json" "$AGENTS_DIR/hooks.json"
  fi
  echo "Installed agy-dev-workflow into $AGENTS_DIR (rules, changeable-software skill, and hooks)."
  exit 0
fi

mkdir -p "$AGY_DIR/skills" "$AGY_DIR/rules" "$AGY_DIR/scripts"
TMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/agy-skills.XXXXXX")"
NEW_LOCK="$TMP_ROOT/skills.lock"
trap 'rm -rf "$TMP_ROOT"' EXIT

backup() {
  mkdir -p "$BACKUP"
  mv "$1" "$BACKUP/"
  echo "   backed up old $(basename "$1") to $BACKUP"
}

commit_for() {
  local c
  if [[ "$UPDATE" -eq 1 ]]; then
    c=$(git ls-remote "https://github.com/$1.git" HEAD | awk '$2 == "HEAD" { print $1 }')
  else
    c=$(awk -v r="$1" '!/^#/ && $2 == r { print $3; exit }' "$REPO_LOCK")
  fi
  if ! [[ "$c" =~ ^[0-9a-f]{40}$ ]]; then
    if [[ "$UPDATE" -eq 1 ]]; then
      echo "Could not read upstream HEAD of github.com/$1." >&2
    else
      echo "$REPO_LOCK has no commit for $1. Run: bash install.sh --update" >&2
    fi
    return 1
  fi
  echo "$c"
}

install_repo_skills() {
  local repo="$1"; shift
  local commit; commit=$(commit_for "$repo")
  local clone_dir="$TMP_ROOT/$(echo "$repo" | tr '/' '_')"
  echo "   at commit $commit"
  git init -q "$clone_dir"
  git -C "$clone_dir" remote add origin "https://github.com/$repo.git"
  git -C "$clone_dir" fetch -q --depth 1 origin "$commit"
  git -C "$clone_dir" checkout -q FETCH_HEAD

  for s in "$@"; do
    local found=""
    for candidate in "$clone_dir/$s" "$clone_dir/skills/$s" "$clone_dir/.agents/skills/$s"; do
      if [[ -f "$candidate/SKILL.md" ]]; then
        found="$candidate"
        break
      fi
    done
    if [[ -z "$found" ]]; then
      found=$(find "$clone_dir" -maxdepth 4 -type f -path "*/$s/SKILL.md" -print -quit | xargs -r dirname || true)
    fi
    if [[ -z "$found" || ! -f "$found/SKILL.md" ]]; then
      echo "Skill '$s' not found in $repo@$commit" >&2
      return 1
    fi
    rm -rf "$AGY_DIR/skills/$s"
    cp -R "$found" "$AGY_DIR/skills/$s"
    printf '%s %s %s\n' "$s" "$repo" "$commit" >> "$NEW_LOCK"
  done
}

echo "1/6 Matt Pocock's skills (github.com/mattpocock/skills) -> $AGY_DIR/skills"
install_repo_skills mattpocock/skills "${POCOCK[@]}"

echo "2/6 Addy Osmani's post-commit skills (github.com/addyosmani/agent-skills) -> $AGY_DIR/skills"
install_repo_skills addyosmani/agent-skills "${ADDY[@]}"

echo "3/6 Lockfile -> $LOCK_DIR/skills.lock"
mkdir -p "$LOCK_DIR"
{
  echo "# Third-party skills installed by agy-dev-workflow's install.sh into ~/.gemini/config/skills."
  echo "# bash install.sh installs these commits. bash install.sh --update rewrites this file."
  echo "# skill repo commit"
  cat "$NEW_LOCK"
} > "$LOCK_DIR/skills.lock"
if [[ "$UPDATE" -eq 1 ]]; then
  cp "$LOCK_DIR/skills.lock" "$REPO_LOCK"
  echo "   updated $REPO_LOCK. Test the new skills, then commit it."
fi

echo "4/6 changeable-software -> $AGY_DIR/skills/changeable-software"
[[ -e "$AGY_DIR/skills/changeable-software" ]] && backup "$AGY_DIR/skills/changeable-software"
cp -R "$HERE/skills/changeable-software" "$AGY_DIR/skills/"

echo "5/6 Always-on workflow rules -> $AGY_DIR/rules/"
for r in dev-workflow.md dev-workflow-tickets.md; do
  [[ -e "$AGY_DIR/rules/$r" ]] && backup "$AGY_DIR/rules/$r"
  cp "$HERE/workflow/$r" "$AGY_DIR/rules/$r"
done

echo "6/6 Hook, cross-review, and relay scripts -> $AGY_DIR/scripts/"
for s in context_guard.py frozen_tripwire.py suite_tripwire.py secret_guard.py context_report.py relay.sh cross_review.sh; do
  [[ -e "$AGY_DIR/scripts/$s" ]] && backup "$AGY_DIR/scripts/$s"
  cp "$HERE/scripts/$s" "$AGY_DIR/scripts/$s"
done
chmod +x "$AGY_DIR/scripts/relay.sh" "$AGY_DIR/scripts/cross_review.sh"

if [[ "$WITH_HOOKS" -eq 1 ]]; then
  python3 - "$HERE/templates/global-hooks.json" "$AGY_DIR/hooks.json" <<'PY'
import json, os, sys
src, dst = sys.argv[1], sys.argv[2]
with open(src, encoding="utf-8") as f:
    incoming = json.load(f)
existing = {}
if os.path.isfile(dst):
    with open(dst, encoding="utf-8") as f:
        existing = json.load(f)
existing.update(incoming)
with open(dst, "w", encoding="utf-8") as f:
    json.dump(existing, f, indent=2)
    f.write("\n")
PY
  echo "   merged lifecycle hooks into $AGY_DIR/hooks.json"
else
  echo "   To activate lifecycle hooks globally, run: bash install.sh --with-hooks"
  echo "   (or merge templates/global-hooks.json into $AGY_DIR/hooks.json)."
fi

echo
echo "Done. Next, in each repo you build in, open Antigravity and run /setup-matt-pocock-skills once."
