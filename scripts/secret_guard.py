#!/usr/bin/env python3
"""Secret & destructive-action guardrail hook for Google Antigravity (`hooks.json`).

Implements the workflow's deterministic deny list on `PreToolUse` so project and global
configs share one exact guardrail independent of UI permission presets:
  1. Blocks reading or editing `.env`, `.env.local`, `.env.*.local`, `.env.production`,
     `**/secrets/**`, `~/.ssh/**`, and `~/.aws/**` (while allowing `.env.example`,
     `.env.sample`, `.env.template`).
  2. Inspects `run_command` (`CommandLine`) to block force-pushes (`git push --force`,
     `-f`, `--force-with-lease`, `+refspec`), remote branch deletion (`git push --delete`,
     `git push <remote> :<branch>`), `--no-verify` on `git commit`/`git push`, and direct
     shell reads/writes of the denied secret paths.

Outputs strict Antigravity `PreToolUse` JSON: `{"decision": "deny", "reason": "..."}` or `{}`.
"""
import fnmatch
import json
import os
import re
import shlex
import sys

FILE_TOOLS = (
    "view_file",
    "view_file_outline",
    "view_code_item",
    "replace_file_content",
    "multi_replace_file_content",
    "write_to_file",
    "Read",
    "Edit",
    "Write",
    "MultiEdit",
)
ALLOWED_ENV_NAMES = {".env.example", ".env.sample", ".env.template"}


def done(obj=None):
    print(json.dumps(obj if obj is not None else {}))
    sys.exit(0)


def deny(reason):
    done({"decision": "deny", "reason": f"Guardrail deny: {reason}"})


def is_denied_path(raw_path, cwd):
    if not raw_path or not isinstance(raw_path, str):
        return None
    expanded = os.path.expanduser(raw_path)
    norm = os.path.normpath(os.path.join(cwd, expanded)) if not os.path.isabs(expanded) else os.path.normpath(expanded)
    base = os.path.basename(norm)
    if base in ALLOWED_ENV_NAMES:
        return None

    home = os.path.normpath(os.path.expanduser("~"))
    for secret_dir, label in ((os.path.join(home, ".ssh"), "~/.ssh/**"), (os.path.join(home, ".aws"), "~/.aws/**")):
        try:
            if os.path.commonpath([secret_dir, norm]) == secret_dir:
                return label
        except ValueError:
            pass

    parts = norm.replace("\\", "/").split("/")
    if "secrets" in parts[:-1] or base == "secrets":
        return "**/secrets/**"

    if base in (".env", ".env.local", ".env.production") or fnmatch.fnmatch(base, ".env.*.local"):
        return base
    return None


def check_git_tokens(tokens):
    """Inspect a single command's argv tokens for forbidden git flags."""
    if not tokens:
        return None
    exe = os.path.basename(tokens[0])
    if exe != "git":
        return None
    # Skip global git flags like -C <dir> or -c k=v
    i = 1
    while i < len(tokens):
        t = tokens[i]
        if t in ("-C", "-c", "--git-dir", "--work-tree"):
            i += 2
            continue
        if t.startswith("-"):
            i += 1
            continue
        break
    if i >= len(tokens):
        return None
    sub = tokens[i]
    rest = tokens[i + 1 :]

    if sub in ("commit", "push", "merge", "am", "rebase"):
        for t in rest:
            if t == "--no-verify" or (sub == "commit" and re.fullmatch(r"-[a-zA-Z]*n[a-zA-Z]*", t)):
                return "skipping git hooks (--no-verify / commit -n) is forbidden"

    if sub == "push":
        non_opts = []
        for t in rest:
            if t in ("-f", "--force", "--force-with-lease", "--force-if-includes") or t.startswith("--force-with-lease="):
                return f"force-pushing ({t}) is forbidden"
            if t in ("-d", "--delete"):
                return "deleting a remote branch (git push --delete) is forbidden"
            if not t.startswith("-"):
                non_opts.append(t)
        # First positional is remote, subsequent positionals are refspecs
        for refspec in non_opts[1:]:
            if refspec.startswith("+"):
                return f"force-push refspec ({refspec}) is forbidden"
            if refspec.startswith(":") and len(refspec) > 1:
                return f"deleting a remote ref ({refspec}) is forbidden"
    return None


def split_shell_segments(cmd):
    """Best-effort split of shell command lines across &&, ||, ;, |, and newlines."""
    segments = re.split(r"(?:&&|\|\||[;|\n])+", cmd)
    out = []
    for seg in segments:
        seg = seg.strip()
        if not seg:
            continue
        try:
            tokens = shlex.split(seg)
        except ValueError:
            tokens = seg.split()
        # Strip leading env assignments FOO=bar
        while tokens and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[0]):
            tokens.pop(0)
        if tokens:
            out.append(tokens)
    return out


def check_command(cmd, cwd):
    if not cmd or not isinstance(cmd, str):
        return
    for tokens in split_shell_segments(cmd):
        reason = check_git_tokens(tokens)
        if reason:
            deny(reason)
        for tok in tokens[1:]:
            # Strip common redirection or flag=path prefixes
            candidate = tok.split("=", 1)[-1] if tok.startswith("-") and "=" in tok else tok
            candidate = candidate.lstrip("<>")
            if not candidate or candidate.startswith("-"):
                continue
            hit = is_denied_path(candidate, cwd)
            if hit:
                deny(f"access to protected path `{hit}` via shell command is denied")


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
    if not isinstance(d, dict) or defers_to_project_copy(d):
        done()
    ev = d.get("hookEventName") or d.get("hook_event_name")
    if ev != "PreToolUse":
        done()

    cwd = d.get("cwd") or (d.get("workspacePaths") or [None])[0] or os.getcwd()
    tc = d.get("toolCall") or {}
    name = tc.get("name") or d.get("tool_name") or ""
    args = tc.get("args") or d.get("tool_input") or {}

    if name in FILE_TOOLS:
        for key in ("AbsolutePath", "TargetFile", "file_path", "target_file", "path"):
            val = args.get(key)
            hit = is_denied_path(val, cwd)
            if hit:
                deny(f"access to protected path `{hit}` is denied (`.env.example` remains readable)")

    if name in ("run_command", "Bash"):
        cmd = args.get("CommandLine") or args.get("command") or ""
        cmd_cwd = args.get("Cwd") or cwd
        check_command(cmd, cmd_cwd)

    done()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        done()
