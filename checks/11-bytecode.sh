#!/usr/bin/env bash
# Fail if any __pycache__ or .pyc/.pyo bytecode leaked into the repository.
set -euo pipefail
cd "${REPO_ROOT:-.}"

hits=$(find . -path './.git' -prune -o \( -name '__pycache__' -o -name '*.pyc' -o -name '*.pyo' \) -print)
if [ -n "$hits" ]; then
  echo "Bytecode artifacts found in repository:"
  echo "$hits"
  exit 1
fi
