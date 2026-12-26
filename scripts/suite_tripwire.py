#!/usr/bin/env python3
"""Suite tripwire for Google Antigravity (`hooks.json`).

Runs a repository's own checks declared in `.agents/checks.json` (with fallback to
`.claude/checks.json`): optional shell commands `lint`, `touched`, and `full`, executed
from the repository's top level.

Antigravity Events (`hooks.json`):
  Stop:
    - Only checks normal turn completion (`terminationReason` in `("", "NO_TOOL_CALL", None)`).
    - In a **linked git worktree** (builder worktree) that has changes against its merge-base
      with `main`: runs `touched` if configured. Red returns `{"decision": "continue", "reason": ...}`
      up to `MAX_BLOCKS` times before letting the stop through and recording `"gave_up": true`.
    - In the **main checkout** when `HEAD^{tree}` equals `main`'s tree and that tree is not yet
      recorded green: runs `full` if configured. Green on a clean checkout records the tree; red
      returns `{"decision": "continue", "reason": ...}` up to `MAX_BLOCKS` times.
  PostToolUse (matcher: `replace_file_content|multi_replace_file_content|write_to_file`):
    - Runs `lint` on the edited file (`$TRIPWIRE_FILE` = `./<relpath>`). Because Antigravity
      `PostToolUse` cannot inject steps without replacing the tool result, any lint failure is
      queued per `conversationId` and injected once as a `systemMessage` on the very next
      `PreInvocation` call!
  PreInvocation:
    - Flushes any queued `lint` failure or give-up notice for `conversationId` into `injectSteps`.
"""
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time

CHECKS_FILES = (
    os.path.join(".agents", "checks.json"),
    os.path.join(".claude", "checks.json"),
)
EDIT_TOOLS = (
    "replace_file_content",
    "multi_replace_file_content",
    "write_to_file",
    "Edit",
    "Write",
    "MultiEdit",
)
STATE = os.environ.get("AGY_WORKFLOW_STATE") or os.path.expanduser("~/.gemini/config/state")
KEEP_TREES = 50
MAX_BLOCKS = 2
TAIL_LINES = 40
CHECK_TIMEOUT = 540
GIT_BUDGET = 20
LINT_TIMEOUT = 90
DEADLINE = time.time() + GIT_BUDGET
LINT_FILE_VAR = "TRIPWIRE_FILE"


def done(obj=None):
    print(json.dumps(obj if obj is not None else {}))
    sys.exit(0)


def git(cwd, *args):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        universal_newlines=True,
        timeout=max(0.1, DEADLINE - time.time()),
    )


def top_level(cwd):
    if not cwd or not os.path.isdir(cwd):
        return None
    r = git(cwd, "rev-parse", "--show-toplevel")
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def trusted(path, d):
    roots = [p for p in (d.get("workspacePaths") or []) if p]
    env_root = os.environ.get("AGY_PROJECT_DIR") or os.environ.get("CLAUDE_PROJECT_DIR")
    if env_root:
        roots.append(env_root)
    if not roots:
        return True
    real_target = os.path.realpath(path)
    for root in roots:
        real_root = os.path.realpath(root)
        try:
            if os.path.commonpath([real_root, real_target]) == real_root:
                return True
        except ValueError:
            continue
    return False


def check_command(top, name):
    for rel in CHECKS_FILES:
        try:
            with open(os.path.join(top, rel), encoding="utf-8") as f:
                checks = json.load(f)
            if isinstance(checks, dict) and checks.get(name):
                return checks.get(name), rel
        except (FileNotFoundError, ValueError, OSError):
            continue
    return None, CHECKS_FILES[0]


def repo_key(top):
    r = git(top, "rev-parse", "--git-common-dir")
    if r.returncode != 0:
        raise RuntimeError("git rev-parse --git-common-dir failed")
    common = os.path.realpath(os.path.join(top, r.stdout.strip()))
    return hashlib.sha256(common.encode()).hexdigest()[:16]


def read_state(path):
    try:
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
    except (OSError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def write_state(path, obj):
    os.makedirs(STATE, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".suite-", dir=STATE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def conv_id(d):
    return str(d.get("conversationId") or d.get("session_id") or "default")


def pending_notice_path(d):
    cid = hashlib.sha256(conv_id(d).encode()).hexdigest()[:16]
    return os.path.join(STATE, f"suite-notice-{cid}.json")


def queue_notice(d, msg):
    path = pending_notice_path(d)
    cur = read_state(path).get("messages")
    msgs = [m for m in cur if isinstance(m, str)] if isinstance(cur, list) else []
    msgs.append(msg)
    write_state(path, {"messages": msgs[-5:]})


def pop_notices(d):
    path = pending_notice_path(d)
    s = read_state(path)
    msgs = s.get("messages")
    if not msgs:
        return []
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    return [m for m in msgs if isinstance(m, str)]


class Greens:
    def __init__(self, top):
        self.path = os.path.join(STATE, f"suite-green-{repo_key(top)}.json")
        trees = read_state(self.path).get("trees")
        self.trees = [t for t in trees if isinstance(t, str)] if isinstance(trees, list) else []

    def __contains__(self, tree):
        return tree in self.trees

    def add(self, tree):
        write_state(self.path, {"trees": (self.trees + [tree])[-KEEP_TREES:]})


class Blocks:
    def __init__(self, d, key):
        who = f"{conv_id(d)}/{d.get('agent_id') or ''}"
        self.path = os.path.join(STATE, f"suite-blocks-{hashlib.sha256(who.encode()).hexdigest()[:16]}.json")
        self.key = key
        s = read_state(self.path)
        same = s.get("key") == key and isinstance(s.get("blocks"), int)
        self.count = s["blocks"] if same else 0
        self.failure = str(s.get("failure") or "") if same else ""
        self.gave_up = bool(s.get("gave_up")) if same else False

    def spent(self):
        return self.count >= MAX_BLOCKS

    def add(self, failure):
        self._write(blocks=self.count + 1, failure=failure, gave_up=False)

    def give_up(self):
        self._write(blocks=self.count, failure=self.failure, gave_up=True)

    def _write(self, **fields):
        write_state(self.path, dict(key=self.key, **fields))

    def clear(self):
        try:
            os.remove(self.path)
        except FileNotFoundError:
            pass


def run_check(top, command, env=None, timeout=CHECK_TIMEOUT):
    p = subprocess.Popen(
        command,
        shell=True,
        cwd=top,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
        errors="replace",
        start_new_session=True,
        env=dict(os.environ, **(env or {})),
    )
    try:
        out, _ = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        out, _ = p.communicate()
        return False, out or "", f"timed out after {timeout}s"
    return p.returncode == 0, out, f"exit {p.returncode}"


def tail(output):
    lines = output.rstrip("\n").splitlines()
    cut = lines[-TAIL_LINES:]
    head = f"[last {len(cut)} of {len(lines)} lines]\n" if len(lines) > len(cut) else ""
    return head + "\n".join(cut)


def checkout(path, d):
    if not path or not os.path.isdir(path) or not trusted(path, d):
        return None
    return top_level(path)


def default_branch(top):
    r = git(top, "for-each-ref", "--format=%(refname) %(symref)", "refs/remotes/origin/HEAD", "refs/heads/")
    if r.returncode != 0:
        return None
    heads, origin = set(), None
    for line in r.stdout.splitlines():
        ref, _, target = line.partition(" ")
        if ref == "refs/remotes/origin/HEAD" and target.startswith("refs/remotes/origin/"):
            origin = target[len("refs/remotes/origin/") :]
        elif ref.startswith("refs/heads/"):
            heads.add(ref[len("refs/heads/") :])
    for name in (origin, "main", "master"):
        if name and name in heads:
            return name
    return None


def linked_worktree(top):
    r = git(top, "rev-parse", "--git-dir", "--git-common-dir")
    dirs = r.stdout.split("\n")[:2]
    if r.returncode != 0 or len(dirs) != 2:
        return False
    git_dir, common = (os.path.realpath(os.path.join(top, p)) for p in dirs)
    return git_dir != common


def has_changes(top, base):
    if git(top, "diff", "--quiet", base, "--").returncode != 0:
        return True
    return bool(git(top, "ls-files", "--others", "--exclude-standard").stdout.strip())


def guarded_stop(d, key, top, name, command, checks_rel, blocked, fix, gave_up):
    blocks = Blocks(d, key)
    if blocks.gave_up:
        done({"decision": "allow"})
    if blocks.spent():
        blocks.give_up()
        queue_notice(
            d,
            f"Suite tripwire gave up after {MAX_BLOCKS} blocks and let the stop through: "
            f"{gave_up} {blocks.failure}",
        )
        done({"decision": "allow"})
    passed, output, ended = run_check(top, command)
    if passed:
        blocks.clear()
        return
    failure = f"`{name}` from {checks_rel} failed ({ended}).\n{tail(output)}"
    blocks.add(failure)
    done({
        "decision": "continue",
        "reason": f"Suite tripwire: {blocked} {failure}\n{fix}",
    })


def stop(d):
    reason = d.get("terminationReason")
    if reason and reason not in ("NO_TOOL_CALL",):
        done({"decision": "allow"})
    cwd = d.get("cwd") or (d.get("workspacePaths") or [None])[0]
    top = checkout(cwd, d)
    if not top:
        done({"decision": "allow"})
    branch = default_branch(top)
    if not branch:
        done({"decision": "allow"})

    # Linked worktree (builder worker stopping): run `touched` if configured.
    if linked_worktree(top):
        cmd, rel = check_command(top, "touched")
        if not cmd:
            done({"decision": "allow"})
        r = git(top, "merge-base", "HEAD", f"refs/heads/{branch}")
        base = r.stdout.strip()
        if r.returncode != 0 or not base or not has_changes(top, base):
            done({"decision": "allow"})
        guarded_stop(
            d,
            f"touched@{base}",
            top,
            "touched",
            cmd,
            rel,
            blocked="this worktree's changes are not green.",
            fix="Get `touched` green before finishing.",
            gave_up="the changes are still not green.",
        )
        done({"decision": "allow"})

    # Main checkout: run `full` when HEAD has main's tree and isn't recorded green yet.
    cmd, rel = check_command(top, "full")
    if not cmd:
        done({"decision": "allow"})
    r = git(top, "rev-parse", "--verify", "-q", f"refs/heads/{branch}^{{tree}}")
    tree = r.stdout.strip()
    if r.returncode != 0 or not tree:
        done({"decision": "allow"})
    if git(top, "rev-parse", "-q", "HEAD^{tree}").stdout.strip() != tree:
        done({"decision": "allow"})
    greens = Greens(top)
    if tree in greens:
        done({"decision": "allow"})
    guarded_stop(
        d,
        tree,
        top,
        "full",
        cmd,
        rel,
        blocked=f"{branch} holds commits not yet proven green.",
        fix=f"Fix {branch} and get `full` green before stopping.",
        gave_up=f"{branch} is still not proven green.",
    )
    if git(top, "diff", "--quiet", "HEAD", "--").returncode == 0:
        greens.add(tree)
    done({"decision": "allow"})


def post_tool_use(d):
    tc = d.get("toolCall") or {}
    name = tc.get("name") or d.get("tool_name") or ""
    if name not in EDIT_TOOLS:
        done()
    args = tc.get("args") or d.get("tool_input") or {}
    path = args.get("TargetFile") or args.get("target_file") or args.get("file_path")
    cwd = d.get("cwd") or (d.get("workspacePaths") or [None])[0]
    if not isinstance(path, str) or not cwd or not checkout(cwd, d):
        done()
    full_path = os.path.join(cwd, path)
    if not os.path.isfile(full_path):
        done()
    real_file = os.path.realpath(full_path)
    top = checkout(os.path.dirname(real_file), d)
    if not top:
        done()
    cmd, checks_rel = check_command(top, "lint")
    if not cmd:
        done()
    rel = "./" + os.path.relpath(real_file, os.path.realpath(top))
    passed, output, ended = run_check(top, cmd, {LINT_FILE_VAR: rel}, LINT_TIMEOUT)
    if not passed:
        queue_notice(
            d,
            f"Suite tripwire: `lint` from {checks_rel} failed on {rel} ({ended}). "
            f"The edit stands; fix what lint reports.\n{tail(output)}",
        )
    done()


def pre_invocation(d):
    notices = pop_notices(d)
    if not notices:
        done()
    done({
        "injectSteps": [{"systemMessage": {"systemMessage": "\n\n".join(notices)}}],
        "terminationBehavior": "",
    })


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


EVENTS = {
    "Stop": stop,
    "PostToolUse": post_tool_use,
    "PreInvocation": pre_invocation,
}


def main():
    stdin = sys.stdin.read()
    if not stdin.strip():
        done()
    d = json.loads(stdin)
    if not isinstance(d, dict) or defers_to_project_copy(d):
        done()
    ev = d.get("hookEventName") or d.get("hook_event_name")
    handler = EVENTS.get(ev)
    if handler:
        handler(d)
    done()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        done()
