#!/usr/bin/env bash
# Enforce two invariants on model assignments:
# 1. Model identifiers (`gemini-4-neon`, `gemini-helium`, `gemini-4-carbon`, `claude-opus-5-5`,
#    `claude-sonnet-5-5`, `opus`, `sonnet`, `neon`, `helium`, `carbon`) only appear inside the
#    `## Models` block of `workflow/dev-workflow-tickets.md` — never hardcoded elsewhere in
#    `workflow/*.md`, `docs/workflow-guide.md`, or `README.md`.
# 2. Cross-family Build vs. Review invariant: in the `## Models` table, every Build-family role
#    uses Gemini in Preset A and Claude in Preset B, while every Review-family / Fallback role
#    uses Claude in Preset A and Gemini in Preset B — and `evals/run.py` DEFAULT_MODEL /
#    DEFAULT_EFFORT match the Coordinator row of Preset A.
set -euo pipefail
cd "${REPO_ROOT:-.}"

exec python3 -B - <<'PY'
import ast
import re
import sys

MODEL_NAMES = re.compile(
    r"\b(gemini-4-neon|gemini-helium|gemini-4-carbon|gemini-4-hydrogen|gemini-4-argon|"
    r"claude-opus-5-5|claude-sonnet-5-5|opus|sonnet|haiku|fable|neon|helium|carbon)\b",
    re.I,
)
HEADING = re.compile(r"^#{1,6}\s")
MODELS_HEADING = re.compile(r"^#{1,6}\s+Models\s*$")

FILES = [
    ("workflow/dev-workflow.md", False),
    ("workflow/dev-workflow-tickets.md", True),
    ("docs/workflow-guide.md", False),
    ("README.md", False),
]

bad = False
models_block = []

for path, allow_models_block in FILES:
    in_models = False
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            if allow_models_block and MODELS_HEADING.match(line):
                in_models = True
                continue
            if in_models and HEADING.match(line):
                in_models = False
            if in_models:
                models_block.append(line)
                continue
            for m in MODEL_NAMES.finditer(line):
                print(f"{path}:{lineno}: model name '{m.group(0)}' outside ## Models block")
                bad = True

if not models_block:
    sys.exit("workflow/dev-workflow-tickets.md: missing ## Models block")

def family_of(cell):
    c = cell.lower()
    has_g = "gemini-" in c
    has_c = "claude-" in c
    if has_g and not has_c:
        return "gemini"
    if has_c and not has_g:
        return "claude"
    return "mixed"

coord_model = None
coord_effort = None
build_rows = 0
review_rows = 0

for line in models_block:
    if not line.strip().startswith("|") or "---" in line:
        continue
    cols = [c.strip() for c in line.strip().strip("|").split("|")]
    if len(cols) < 5 or cols[0] == "Role":
        continue
    role, fam_col, preset_a, preset_b, effort_col = cols[:5]
    fam_a = family_of(preset_a)
    fam_b = family_of(preset_b)
    if fam_a == fam_b or "mixed" in (fam_a, fam_b):
        print(f"Models table row '{role}': Preset A ({fam_a}) and Preset B ({fam_b}) must be distinct single families")
        bad = True
    if "Review" in fam_col or "Opposite" in fam_col:
        review_rows += 1
        if fam_a != "claude" or fam_b != "gemini":
            print(f"Models table row '{role}': Review/Fallback row must use opposite family from Build (expected claude in A, gemini in B)")
            bad = True
    elif fam_col == "Build":
        build_rows += 1
        if fam_a != "gemini" or fam_b != "claude":
            print(f"Models table row '{role}': Build row must use gemini in Preset A and claude in Preset B")
            bad = True
    if role == "Coordinator":
        m_id = re.search(r"`([a-z0-9-]+)`", preset_a)
        m_eff = re.search(r"`([a-z0-9-]+)`", effort_col)
        coord_model = m_id.group(1) if m_id else None
        coord_effort = m_eff.group(1) if m_eff else None

if build_rows < 3 or review_rows < 3:
    print(f"Models table incomplete: found {build_rows} Build rows and {review_rows} Review/Fallback rows")
    bad = True

# Verify evals/run.py matches Coordinator Preset A
tree = ast.parse(open("evals/run.py", encoding="utf-8").read(), filename="evals/run.py")
assigns = {}
for node in tree.body:
    if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
        if isinstance(node.value, ast.Constant):
            assigns[node.targets[0].id] = node.value.value

if assigns.get("DEFAULT_MODEL") != coord_model or assigns.get("DEFAULT_EFFORT") != coord_effort:
    print(
        f"evals/run.py DEFAULT_MODEL/DEFAULT_EFFORT ({assigns.get('DEFAULT_MODEL')!r}, "
        f"{assigns.get('DEFAULT_EFFORT')!r}) != Coordinator row ({coord_model!r}, {coord_effort!r})"
    )
    bad = True

if bad:
    sys.exit(1)
PY
