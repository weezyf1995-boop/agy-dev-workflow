#!/usr/bin/env bash
# Fail when workflow/*.md names a /command that a fresh install or Antigravity built-in
# does not provide.
set -euo pipefail
cd "${REPO_ROOT:-.}"

python3 -B - <<'PY'
import os
import re
import sys

BUILT_IN = {"swarm", "goal", "schedule", "browser", "plan", "learn", "teamwork", "agy-customizations"}
TOKEN = re.compile(r"(?:^|(?<=[\s(\[`\"']))/([a-z0-9-]+)(?![A-Za-z0-9_/-]|\.[A-Za-z0-9_])", re.M)

install_text = open("install.sh", encoding="utf-8").read()
installed = set()
for arr in re.findall(r"(?:POCOCK|ADDY)=\(([^)]+)\)", install_text, re.S):
    installed.update(arr.split())
if not installed:
    sys.exit("FAIL: could not parse POCOCK/ADDY skill arrays from install.sh")

local = {d for d in os.listdir("skills") if os.path.isfile(os.path.join("skills", d, "SKILL.md"))}
provided = installed | local | BUILT_IN

bad = False
for wf in ("workflow/dev-workflow.md", "workflow/dev-workflow-tickets.md"):
    text = open(wf, encoding="utf-8").read()
    for cmd in sorted(set(TOKEN.findall(text))):
        if cmd not in provided:
            print(f"FAIL: {wf} names /{cmd}, which is neither installed by install.sh nor an Antigravity built-in")
            bad = True
if bad:
    sys.exit(1)
PY
