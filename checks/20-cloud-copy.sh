#!/usr/bin/env bash
# Fail if cloud/dev-workflow/SKILL.md or template.sha differs from scripts/build_cloud_skill.sh output.
set -euo pipefail
cd "${REPO_ROOT:-.}"

tmp=$(mktemp -d "${TMPDIR:-/tmp}/cloud-copy.XXXXXX")
trap 'rm -rf "$tmp"' EXIT

./scripts/build_cloud_skill.sh "$tmp"
diff -u "$tmp/cloud/dev-workflow/SKILL.md" cloud/dev-workflow/SKILL.md
diff -u "$tmp/template.sha" template.sha
