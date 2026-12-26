#!/usr/bin/env python3
"""Frozen tripwire for Google Antigravity (`hooks.json`).

Denies file-edit tools on files marked as frozen core (`# FROZEN CORE:`, `// FROZEN CORE:`,
`-- FROZEN CORE:`, or `; FROZEN CORE:`), and intercepts `frozen override ...` user prompts.

Antigravity Events (`hooks.json`):
  PreToolUse (matcher: `replace_file_content|multi_replace_file_content|write_to_file`):
    Reads `toolCall.name` and `toolCall.args.TargetFile` (or `file_path`). When the target
    resolves by file identity (`os.path.samefile`) to a frozen-core file in the repository
    without an active override, outputs `{"decision": "deny", "reason": "..."}`.
  PreInvocation:
    On `invocationNum == 0`, checks `lastUserInput` for `frozen override <path> [...]` or
    `frozen override clear`. Stores or clears the 8-hour override across all worktrees of the
    repository and outputs `{"injectSteps": [{"errorMessage": {"userMessage": "..."}}],
    "terminationBehavior": "terminate"}` so the command is handled directly without calling
    the model.

Deduplication: when invoked from `~/.gemini/config/scripts/` and the active workspace already
carries `.agents/hooks/frozen_tripwire.py`, the global copy exits 0 with `{}` so only the
workspace copy acts.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time

EDIT_TOOLS = (
    "replace_file_content",
    "multi_replace_file_content",
    "write_to_file",
    "Edit",
    "Write",
    "MultiEdit",
    "NotebookEdit",
)
MARKER = r"^[[:space:]]*(#|//|--|;)[[:space:]]*FROZEN CORE:"
OVERRIDE_HOURS = 8
STATE = os.environ.get("AGY_WORKFLOW_STATE") or os.path.expanduser("~/.gemini/config/state")
BUDGET = 8
DEADLINE = time.time() + BUDGET
PAYLOAD = {}
USAGE = (
    "Usage: `frozen override <path> [<path>...]`, with paths relative to the repository top level, "
    "or `frozen override clear`."
)


def done(obj=None):
    print(json.dumps(obj if obj is not None else {}))
    sys.exit(0)


def remaining():
    return max(0.1, DEADLINE - time.time())


def git(cwd, *args):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        universal_newlines=True,
        timeout=remaining(),
    )


def top_level(cwd):
    if not cwd or not os.path.isdir(cwd):
        return None
    r = git(cwd, "rev-parse", "--show-toplevel")
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def override_file(top):
    r = git(top, "rev-parse", "--git-common-dir")
    if r.returncode != 0:
        raise RuntimeError("git rev-parse --git-common-dir failed")
    common = os.path.realpath(os.path.join(top, r.stdout.strip()))
    key = hashlib.sha256(common.encode()).hexdigest()[:16]
    return os.path.join(STATE, f"frozen-override-{key}.json")


def frozen_files(top):
    r = subprocess.run(
        ["git", "grep", "-z", "-l", "-I", "-E", "--untracked", MARKER, "--"],
        cwd=top,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=remaining(),
    )
    if r.returncode == 1:
        return []
    if r.returncode != 0:
        raise RuntimeError("git grep failed: " + r.stderr.decode("utf-8", "replace").strip()[:200])
    return [p for p in r.stdout.decode("utf-8", "surrogateescape").split("\0") if p]


def same_file(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def overridden(top, path):
    try:
        with open(override_file(top), encoding="utf-8") as f:
            stored = json.load(f)
    except FileNotFoundError:
        return False
    if time.time() >= stored.get("expires", 0):
        return False
    return any(same_file(os.path.join(top, p), path) for p in stored.get("paths", ()))


def extract_tool_and_target(d):
    tc = d.get("toolCall") or {}
    name = tc.get("name") or d.get("tool_name") or ""
    args = tc.get("args") or d.get("tool_input") or {}
    target = (
        args.get("TargetFile")
        or args.get("target_file")
        or args.get("AbsolutePath")
        or args.get("file_path")
        or args.get("notebook_path")
    )
    return name, target


def pre_tool_use(d):
    name, target = extract_tool_and_target(d)
    if name not in EDIT_TOOLS or not target:
        done()
    cwd = d.get("cwd") or (d.get("workspacePaths") or [None])[0] or os.getcwd()
    target_abs = os.path.join(cwd, target)
    check_dir = os.path.dirname(target_abs) if os.path.isdir(os.path.dirname(target_abs)) else cwd
    top = top_level(check_dir) or top_level(cwd)
    if not top or not os.path.exists(target_abs):
        done()
    for rel in frozen_files(top):
        hit = os.path.join(top, rel)
        if same_file(target_abs, hit) and not overridden(top, hit):
            rel_norm = rel.replace(os.sep, "/")
            done({
                "decision": "deny",
                "reason": (
                    f"Frozen tripwire: {rel_norm} is marked as a frozen core, where correctness "
                    "outranks changeability. Changing it needs the full path (changeable-software) "
                    f"and a ruling from the user. Stop and ask; the user can type "
                    f"`frozen override {rel_norm}` to open it for {OVERRIDE_HOURS} hours."
                ),
            })
    done()


def terminate_with_notice(msg):
    done({
        "injectSteps": [{"errorMessage": {"userMessage": msg}}],
        "terminationBehavior": "terminate",
    })


def pre_invocation(d):
    if d.get("invocationNum", 0) != 0:
        done()
    prompt = d.get("lastUserInput") or d.get("prompt") or ""
    words = prompt.split()
    if words[:2] != ["frozen", "override"]:
        done()
    cwd = d.get("cwd") or (d.get("workspacePaths") or [None])[0] or os.getcwd()
    top = top_level(cwd)
    if not top:
        done()
    store = override_file(top)
    if words[2:] == ["clear"]:
        try:
            os.remove(store)
        except FileNotFoundError:
            pass
        terminate_with_notice("Frozen override cleared: every frozen file is denied again.")

    kept, dropped = [], []
    for p in words[2:]:
        rel = os.path.normpath(p)
        inside = not os.path.isabs(rel) and rel != ".." and not rel.startswith(".." + os.sep)
        (kept if inside and os.path.isfile(os.path.join(top, rel)) else dropped).append(p)
    kept = list(dict.fromkeys(os.path.normpath(p) for p in kept))
    note = f" Not found in this checkout, or not a file, so dropped: {', '.join(dropped)}." if dropped else ""
    if not kept:
        terminate_with_notice(f"Nothing stored.{note} {USAGE}")

    expires = time.time() + OVERRIDE_HOURS * 3600
    os.makedirs(STATE, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".frozen-override-", dir=STATE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"paths": kept, "expires": expires}, f)
        os.replace(tmp, store)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    until = time.strftime("%H:%M", time.localtime(expires))
    terminate_with_notice(
        f"Frozen override: {', '.join(kept)} editable in every worktree of this repository for "
        f"{OVERRIDE_HOURS} hours (until {until}). It replaces any earlier override; "
        f"`frozen override clear` ends it.{note}"
    )


def defers_to_project_copy(d):
    invoked = os.path.realpath(os.path.dirname(os.path.abspath(__file__)))
    global_scripts = os.path.realpath(os.path.expanduser("~/.gemini/config/scripts"))
    if invoked != global_scripts:
        return False
    roots = list(d.get("workspacePaths") or [])
    if d.get("cwd"):
        roots.append(d["cwd"])
    for root in roots:
        if not root:
            continue
        candidate = os.path.realpath(os.path.join(root, ".agents", "hooks", os.path.basename(__file__)))
        if os.path.isfile(candidate) and os.path.dirname(candidate) != invoked:
            return True
    return False


def main():
    stdin = sys.stdin.read()
    if not stdin.strip():
        done()
    d = json.loads(stdin)
    if not isinstance(d, dict):
        done()
    PAYLOAD.update(d)
    if defers_to_project_copy(d):
        done()
    ev = d.get("hookEventName") or d.get("hook_event_name")
    if ev == "PreToolUse":
        pre_tool_use(d)
    if ev in ("PreInvocation", "UserPromptSubmit"):
        pre_invocation(d)
    done()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        warning = f"Frozen tripwire failed ({type(e).__name__}) and is not protecting anything."
        ev = PAYLOAD.get("hookEventName") or PAYLOAD.get("hook_event_name")
        words = str(PAYLOAD.get("lastUserInput") or PAYLOAD.get("prompt") or "").split()
        if ev in ("PreInvocation", "UserPromptSubmit") and PAYLOAD.get("invocationNum", 0) == 0 and words[:2] == ["frozen", "override"]:
            done({
                "injectSteps": [{"errorMessage": {"userMessage": warning + " The override was not stored."}}],
                "terminationBehavior": "terminate",
            })
        elif ev in ("PreInvocation", "SessionStart", "PostInvocation"):
            done({"injectSteps": [{"systemMessage": {"systemMessage": warning}}]})
        else:
            done()
