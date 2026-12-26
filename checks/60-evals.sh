#!/usr/bin/env bash
# Run eval judge and runner pure-function unit tests (no live model calls).
set -euo pipefail
cd "${REPO_ROOT:-.}"

PYTHONDONTWRITEBYTECODE=1 python3 -B - <<'PY'
import sys

sys.path.insert(0, "evals")
import judge  # noqa: E402
import run    # noqa: E402

doc = run.load_cases()
cases = doc["cases"]
assert len(cases) == 11, f"expected 11 sealed cases in evals/cases.json, got {len(cases)}"
assert run.verdict(3, 3) == "green"
assert run.verdict(1, 3) == "flaky"
assert run.verdict(0, 3) == "red"

cmd = run.command("fix typo", run.DEFAULT_MODEL, run.DEFAULT_EFFORT)
assert cmd[1:3] == ["-p", "fix typo"], f"unexpected command: {cmd}"
assert "--model" in cmd and run.DEFAULT_MODEL in cmd

sample_case = {
    "must_contain": ["light path", ["frozen", "sealed"]],
    "must_not_contain": ["/to-spec"],
    "no_edits": True,
}
snap_clean = {"files": {"a.py": "111"}, "commits": 1, "commit_files": {"abc": []}}
diff_clean = judge.compare(snap_clean, snap_clean)
assert judge.judge(sample_case, "Taking the light-path; no frozen core touched.", diff_clean) == []
problems = judge.judge(sample_case, "Run /to-spec now.", diff_clean)
assert len(problems) >= 2, f"expected judge to flag missing markers and forbidden command, got {problems}"
PY
