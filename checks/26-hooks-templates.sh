#!/usr/bin/env bash
# Verify templates/global-hooks.json and templates/project-hooks.json conform to Antigravity's
# hooks.json schema (grouped matchers for PreToolUse/PostToolUse, flat handler lists for
# SessionStart/PreInvocation/PostInvocation/Stop) and wire all four workflow hooks.
set -euo pipefail
cd "${REPO_ROOT:-.}"

python3 -B - <<'PY'
import json
import sys

REQUIRED_HOOKS = {
    "dev-workflow-secret-guard",
    "dev-workflow-frozen-tripwire",
    "dev-workflow-context-guard",
    "dev-workflow-suite-tripwire",
}
GROUPED = {"PreToolUse", "PostToolUse"}
FLAT = {"SessionStart", "PreInvocation", "PostInvocation", "Stop"}

for path in ("templates/global-hooks.json", "templates/project-hooks.json"):
    data = json.load(open(path, encoding="utf-8"))
    missing = REQUIRED_HOOKS - set(data.keys())
    if missing:
        sys.exit(f"{path}: missing required hooks: {sorted(missing)}")
    for name, spec in data.items():
        for key, val in spec.items():
            if key == "enabled":
                if not isinstance(val, bool):
                    sys.exit(f"{path} [{name}]: enabled must be bool")
                continue
            if key in GROUPED:
                if not isinstance(val, list) or not val:
                    sys.exit(f"{path} [{name}.{key}]: must be non-empty list of matcher groups")
                for grp in val:
                    if "matcher" not in grp or not isinstance(grp.get("hooks"), list):
                        sys.exit(f"{path} [{name}.{key}]: must have 'matcher' and 'hooks' list")
                    for h in grp["hooks"]:
                        if not isinstance(h.get("command"), str):
                            sys.exit(f"{path} [{name}.{key}]: handler missing command")
            elif key in FLAT:
                if not isinstance(val, list) or not val:
                    sys.exit(f"{path} [{name}.{key}]: must be non-empty flat handler list")
                for h in val:
                    if "hooks" in h or not isinstance(h.get("command"), str):
                        sys.exit(f"{path} [{name}.{key}]: flat event must list handler objects directly (no 'hooks' wrapper)")
            else:
                sys.exit(f"{path} [{name}]: unknown hook event '{key}'")
PY
