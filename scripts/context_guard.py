#!/usr/bin/env python3
"""Context-budget guard hook for Google Antigravity (`hooks.json`).

Enforces the 400k-token context ceiling so sessions stay fast, cheap, and cache-warm:
  PreInvocation (on `invocationNum == 0`):
    - Below `HIGH` (400k tokens): silent `{}`.
    - Past `HIGH` (without an active `+100k` override): blocks new prompts via
      `{"injectSteps": [{"errorMessage": {"userMessage": ...}}], "terminationBehavior": "terminate"}`
      unless `lastUserInput` is `relay`, `frozen override ...`, a housekeeping slash command,
      or starts with `override` (which grants +100k tokens and injects a boundary reminder).
    - Refuses a given prompt once. A repeat is agy delivering a background message, so it goes
      through with an instruction to start no new work (see `already_refused`).
  PreToolUse (matcher: `invoke_subagent|swarm`):
    - Past `HIGH` (without override): denies spawning new subagents or `swarm` `add` workers
      (`{"decision": "deny", "reason": ...}`) so in-flight work finishes and the coordinator
      relays at the next ticket boundary.
  SessionStart:
    - Warns if resuming an already-oversized transcript.

Token count: the newest usage fields in `transcriptPath` (agy CLI, Gemini or Claude shapes),
falling back to file size // 4 only when no line carries any.
"""
import hashlib
import json
import os
import re
import sys

HIGH = 400_000
OVERRIDE_SPAN = 100_000
TAIL_BYTES = 2_000_000
STATE = os.environ.get("AGY_WORKFLOW_STATE") or os.path.expanduser("~/.gemini/config/state")
HOUSEKEEPING = {
    "clear",
    "compact",
    "handoff",
    "rewind",
    "recap",
    "usage",
    "credits",
    "context",
    "cost",
    "status",
    "exit",
    "quit",
    "resume",
    "model",
    "settings",
    "effort",
    "config",
    "help",
    "mcp",
    "memory",
    "fork",
    "permissions",
    "hooks",
    "doctor",
    "login",
    "logout",
}
RELAY_STEPS = (
    "write a handoff file (the /handoff skill's format: state, next step, and for a build the "
    "wave plan, the rules block, the base commit and anything still in flight) to the OS temp "
    "directory, create a one-off scheduled task (`create_trigger`, `schedule_type: \"one_off\"`, "
    "`resume_current_conversation: false`, ~2 minutes ahead) carrying that handoff prompt — or "
    "run `~/.gemini/config/scripts/relay.sh <cwd> \"Continue from <handoff path>\"` in CLI sessions "
    "— say so in one line, and stop."
)


def k(n):
    return f"{round(n / 1000)}k"


def done(obj=None):
    print(json.dumps(obj if obj is not None else {}))
    sys.exit(0)


def extract_usage_tokens(obj):
    """Extract input/context token count from known JSONL transcript entry shapes."""
    if not isinstance(obj, dict):
        return 0
    # Antigravity / Gemini usageMetadata shapes
    for key in ("usageMetadata", "usage_metadata", "tokenUsage", "token_usage"):
        u = obj.get(key)
        if isinstance(u, dict):
            total = u.get("promptTokenCount") or u.get("prompt_token_count") or u.get("totalTokenCount")
            if isinstance(total, int) and total > 0:
                return total
    # agy CLI transcript shape: top-level counts, where input_tokens leaves out the cached part
    val = sum(
        n for n in (obj.get(x) for x in ("input_tokens", "cache_read_tokens", "cache_creation_tokens"))
        if isinstance(n, int)
    )
    if val > 0:
        return val
    # Claude-compatible message.usage shape
    msg = obj.get("message")
    if isinstance(msg, dict) and isinstance(msg.get("usage"), dict):
        u = msg["usage"]
        val = sum(
            u.get(x) or 0
            for x in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        )
        if val > 0:
            return val
    return 0


def latest_usage(lines):
    for line in reversed(lines):
        try:
            toks = extract_usage_tokens(json.loads(line))
        except ValueError:
            continue
        if toks > 0:
            return toks
    return 0


def last_context(path):
    """Latest context token count in transcriptPath: the tail first, then the whole file.
    File size is only a guess, for transcripts that carry no token counts at all."""
    if not path or not isinstance(path, str):
        return 0
    try:
        size = os.path.getsize(path)
        for start in ((size - TAIL_BYTES, 0) if size > TAIL_BYTES else (0,)):
            with open(path, "rb") as f:
                f.seek(start)
                toks = latest_usage(f.read().decode("utf-8", "ignore").splitlines())
            if toks > 0:
                return toks
    except OSError:
        return 0
    return size // 4


def conv_id(d):
    return str(d.get("conversationId") or d.get("session_id") or "default")


def flag_path(session, name):
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", session)[:64]
    return os.path.join(STATE, f"ctx-{safe}-{name}")


def overridden(session, ctx):
    try:
        with open(flag_path(session, "override"), encoding="utf-8") as f:
            return ctx < int(f.read().strip()) + OVERRIDE_SPAN
    except (OSError, ValueError):
        return False


def already_refused(session, prompt):
    """True when this prompt was the last one refused here; otherwise records it as refused.
    agy also starts a turn to deliver a background worker's message, with `lastUserInput`
    unchanged. Terminating that turn leaves the message undelivered, so agy starts it again
    every few seconds, forever. One refusal per prompt is the most that can be safe."""
    digest = hashlib.sha256(prompt.encode("utf-8", "replace")).hexdigest()
    path = flag_path(session, "refused")
    try:
        with open(path, encoding="utf-8") as f:
            if f.read().strip() == digest:
                return True
    except OSError:
        pass
    with open(path, "w", encoding="utf-8") as f:
        f.write(digest)
    return False


def inject_system(msg):
    done({
        "injectSteps": [{"systemMessage": {"systemMessage": msg}}],
        "terminationBehavior": "",
    })


def terminate_error(msg):
    done({
        "injectSteps": [{"errorMessage": {"userMessage": msg}}],
        "terminationBehavior": "terminate",
    })


def pre_invocation(d, ctx):
    session = conv_id(d)
    os.makedirs(STATE, exist_ok=True)
    if not overridden(session, ctx):
        prompt = (d.get("lastUserInput") or d.get("prompt") or "").strip()
        word = prompt.split(None, 1)[0].lower().rstrip(".,:;!") if prompt else ""
        if word.startswith("/") and word[1:].split(":")[-1] in HOUSEKEEPING:
            done()
        if prompt.split()[:2] == ["frozen", "override"]:
            done()  # handled by frozen_tripwire.py
        if word == "relay":
            inject_system(
                f"Context budget (dev workflow): the user asked for a relay at {k(ctx)} tokens. "
                "Do no other work first: " + RELAY_STEPS
            )
        if word == "override":
            with open(flag_path(session, "override"), "w", encoding="utf-8") as f:
                f.write(str(ctx))
            inject_system(
                f"Context budget (dev workflow): override granted until ~{k(ctx + OVERRIDE_SPAN)} tokens. "
                "Treat the rest of the user's message after `override` as the request, and relay at "
                "the next step or ticket boundary."
            )
        if already_refused(session, prompt):
            inject_system(
                f"Context budget (dev workflow): {k(ctx)} tokens, past the {k(HIGH)} stop. This turn only "
                "delivers a background message. Take it in, start no new work, call no tools, and do not "
                "relay on your own. Say in one line what came back and that the user can send `relay` or "
                "`override`, then stop."
            )
        terminate_error(
            f"Context {k(ctx)}, past the {k(HIGH)} stop. Send `relay` to hand off to a fresh "
            f"session, or start your message with `override` to carry on for another {k(OVERRIDE_SPAN)}."
        )

    flag = flag_path(session, "high")
    if not os.path.exists(flag):
        open(flag, "w", encoding="utf-8").close()
        inject_system(
            f"Context budget (dev workflow): conversation is at ~{k(ctx)} tokens under an override. "
            "Keep tool output short and relay at the next step or ticket boundary: " + RELAY_STEPS
        )
    done()


def pre_tool_use(d):
    tc = d.get("toolCall") or {}
    name = tc.get("name") or d.get("tool_name") or ""
    args = tc.get("args") or d.get("tool_input") or {}
    if name == "swarm" and args.get("action") != "add":
        done()  # allow swarm status/kill/models even past 400k
    if name not in ("invoke_subagent", "swarm", "Agent", "Task"):
        done()
    ctx = last_context(d.get("transcriptPath") or d.get("transcript_path"))
    if ctx < HIGH or overridden(conv_id(d), ctx):
        done()
    done({
        "decision": "deny",
        "reason": (
            f"Context budget (dev workflow): session is at {k(ctx)} tokens, past the {k(HIGH)} stop, "
            "so it starts no new subagents or swarm workers. Let in-flight workers finish or park, "
            "then relay: " + RELAY_STEPS
        ),
    })


def session_start(d):
    ctx = d.get("contextTokens") or last_context(d.get("transcriptPath") or d.get("transcript_path"))
    if ctx >= HIGH:
        done({
            "injectSteps": [{
                "systemMessage": {
                    "systemMessage": (
                        f"Context budget: this session opened at ~{k(ctx)} tokens. If the previous "
                        "task is done, start a fresh conversation from a /handoff file instead."
                    )
                }
            }]
        })
    done()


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
    if ev in ("PreInvocation", "UserPromptSubmit"):
        if d.get("invocationNum", 0) != 0:
            done()
        ctx = last_context(d.get("transcriptPath") or d.get("transcript_path"))
        if ctx < HIGH:
            done()
        pre_invocation(d, ctx)
    if ev == "PreToolUse":
        pre_tool_use(d)
    if ev == "SessionStart":
        session_start(d)
    done()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        done()
