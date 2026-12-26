#!/usr/bin/env bash
# Run unit tests for all four Antigravity lifecycle hooks.
set -euo pipefail
cd "${REPO_ROOT:-.}"
PYTHONDONTWRITEBYTECODE=1 exec python3 -B -m unittest -q tests/test_agy_hooks.py
