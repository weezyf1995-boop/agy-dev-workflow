#!/usr/bin/env bash
# Ensure skills/changeable-software/SKILL.md remains the single place defining the
# frozen-core list (references/*.md must point to it, not duplicate it).
set -euo pipefail
cd "${REPO_ROOT:-.}"

python3 -B - <<'PY'
import re
import sys

base = "skills/changeable-software/references/"
files = [base + n for n in ("laws.md", "review-mode.md", "review-checklist.md", "testing-standard.md")]
items = [
    r"money movements?",
    r"kill[ -]switch(?:es)?",
    r"consensus paths?",
    r"verified parsers?",
    r"risk limits?",
    r"execution paths?",
    r"authentication (?:or|and) authori[sz]ation",
]
pattern = re.compile(r"\b(?:" + "|".join(items) + r")\b", re.I)

skill = open("skills/changeable-software/SKILL.md", encoding="utf-8").read()
stale = [i for i in items if not re.search(r"\b" + i + r"\b", skill, re.I)]
if stale:
    sys.exit("SKILL.md frozen-core list changed; update checks/23-frozen-core-list.sh")

bad = False
for path in files:
    text = open(path, encoding="utf-8").read()
    hits = pattern.findall(text)
    if len(set(h.lower() for h in hits)) >= 3:
        print(f"{path}: repeats frozen-core items ({hits}); point to SKILL.md step 1 instead")
        bad = True
if bad:
    sys.exit(1)
PY
