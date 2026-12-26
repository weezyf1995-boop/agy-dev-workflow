#!/usr/bin/env bash
# Check bash, python, and JSON syntax across the repository.
set -euo pipefail
cd "${REPO_ROOT:-.}"

for sh in check.sh install.sh scripts/*.sh checks/*.sh; do
  [ -f "$sh" ] || continue
  bash -n "$sh"
done

python3 -B - <<'PY'
import glob
import json
import py_compile
import sys

for py in glob.glob("scripts/*.py") + glob.glob("evals/*.py") + glob.glob("tests/*.py"):
    with open(py, "rb") as f:
        compile(f.read(), py, "exec")

for js in glob.glob("templates/*.json") + glob.glob(".agents/*.json") + glob.glob("evals/*.json"):
    with open(js, encoding="utf-8") as f:
        json.load(f)
PY
