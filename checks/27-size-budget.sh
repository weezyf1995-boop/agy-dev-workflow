#!/usr/bin/env bash
# Enforce two size budgets on workflow/*.md:
# 1. Hard Antigravity rule cap: every rule file in workflow/*.md MUST be strictly < 24,000 bytes
#    (Antigravity truncates single rule files past 24,000 bytes) and carry `trigger: always_on`
#    frontmatter so `.agents/rules/` and `~/.gemini/config/rules/` load it unconditionally.
# 2. Combined size budget in workflow/size-budget so prose stops growing unchecked.
set -euo pipefail
cd "${REPO_ROOT:-.}"

python3 -B - <<'PY'
import os
import re
import sys

HARD_CAP = 24_000
FILES = ["workflow/dev-workflow.md", "workflow/dev-workflow-tickets.md"]
BUDGET_FILE = "workflow/size-budget"

total = 0
for path in FILES:
    if not os.path.isfile(path):
        sys.exit(f"{path}: missing")
    raw = open(path, "rb").read()
    size = len(raw)
    total += size
    if size >= HARD_CAP:
        sys.exit(f"{path}: {size} bytes exceeds Antigravity's 24,000-byte per-rule limit!")
    text = raw.decode("utf-8")
    if not re.match(r"^---\n(?:.*\n)*?trigger:\s*always_on\n(?:.*\n)*?---\n", text):
        sys.exit(f"{path}: missing valid YAML frontmatter with `trigger: always_on`")
    print(f"{path}: {size} bytes (< {HARD_CAP} byte Antigravity cap)")

budget = int(open(BUDGET_FILE, encoding="utf-8").read().strip())
if total > budget:
    sys.exit(f"Combined workflow size {total} bytes exceeds budget {budget} by {total - budget} bytes")
print(f"Combined workflow size: {total} bytes, within budget {budget}.")
PY
