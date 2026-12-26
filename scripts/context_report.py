#!/usr/bin/env python3
"""Context report for Antigravity (`agy-dev-workflow` Upkeep step).

Usage: python3 ~/.gemini/config/scripts/context_report.py [days=7]
Scans `~/.gemini/` (`antigravity`, `antigravity-cli`, `antigravity-ide`, `jetski`) for
`transcript.jsonl` logs modified in the last N days and reports peak/average/first-request
context estimates, subagent invocations, and oversized tool outputs.
"""
import datetime as dt
import glob
import json
import os
import statistics
import sys

DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 7
WARN, BIG = 400_000, 8_000
since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=DAYS)


def extract_tokens(obj):
    if not isinstance(obj, dict):
        return 0
    for key in ("usageMetadata", "usage_metadata", "tokenUsage", "token_usage"):
        u = obj.get(key)
        if isinstance(u, dict):
            val = u.get("promptTokenCount") or u.get("prompt_token_count") or u.get("totalTokenCount")
            if isinstance(val, int) and val > 0:
                return val
    msg = obj.get("message")
    if isinstance(msg, dict) and isinstance(msg.get("usage"), dict):
        u = msg["usage"]
        return sum(u.get(x) or 0 for x in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    return 0


sessions = []
base_dir = os.path.expanduser("~/.gemini")
for path in glob.glob(os.path.join(base_dir, "**", "transcript.jsonl"), recursive=True):
    try:
        mtime = os.path.getmtime(path)
        size = os.path.getsize(path)
    except OSError:
        continue
    if mtime < since.timestamp():
        continue
    ctx_list = []
    sub_calls = 0
    big_outs = 0
    reqs = 0
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                reqs += 1
                if "invoke_subagent" in line or '"swarm"' in line:
                    sub_calls += 1
                if len(line) >= BIG:
                    big_outs += 1
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                toks = extract_tokens(obj)
                if toks > 0:
                    ctx_list.append(toks)
    except OSError:
        continue
    if not ctx_list:
        ctx_list = [max(1, size // 4)]
    conv_name = os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(path)))) or os.path.basename(os.path.dirname(path))
    sessions.append({
        "when": dt.datetime.fromtimestamp(mtime, tz=dt.timezone.utc),
        "conv": conv_name[:20],
        "reqs": reqs,
        "sub": sub_calls,
        "ctx": ctx_list,
        "big": big_outs,
    })

sessions.sort(key=lambda s: -max(s["ctx"]))
k = lambda n: f"{round(n / 1000)}k"
print(f"Antigravity context report, last {DAYS} days: {len(sessions)} transcripts\n")
print(f"{'updated':<13}{'conversation':<22}{'lines':>6}{'sub':>6}{'peak':>7}{'avg':>7}{'first':>7}{'big outs':>10}")
for s in sessions[:20]:
    flag = " <" if max(s["ctx"]) >= WARN else ""
    print(
        f"{s['when']:%b %d %H:%M} {s['conv']:<22}{s['reqs']:>6}{s['sub']:>6}"
        f"{k(max(s['ctx'])):>7}{k(statistics.mean(s['ctx'])):>7}{k(s['ctx'][0]):>7}{s['big']:>10}{flag}"
    )
if sessions:
    over = [s for s in sessions if max(s["ctx"]) >= WARN]
    base = statistics.median(s["ctx"][0] for s in sessions)
    print(f"\n{len(over)} of {len(sessions)} sessions passed {k(WARN)} (marked <).")
    print(f"Median first record: {k(base)}.")
