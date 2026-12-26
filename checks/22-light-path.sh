#!/usr/bin/env bash
# Verify that workflow/dev-workflow.md quotes changeable-software/SKILL.md's
# Hard disqualifiers verbatim so the two never drift.
set -euo pipefail
cd "${REPO_ROOT:-.}"

python3 -B - <<'PY'
import re
import sys

wf_path = "workflow/dev-workflow.md"
sk_path = "skills/changeable-software/SKILL.md"

wf = open(wf_path, "rb").read()
sk = open(sk_path, "rb").read()

m_sk = re.search(rb"\*\*Hard disqualifiers[^*]*\*\*\s+(.*)", sk)
if not m_sk:
    sys.exit(sk_path + ": Hard disqualifiers paragraph not found")
sentences = re.split(rb"(?<=[.!?])\s+", m_sk.group(1).strip())
if len(sentences) < 2:
    sys.exit(sk_path + ": fewer than two sentences in Hard disqualifiers")
want = b" ".join(sentences[:2])

m_wf = re.search(rb"^- Light path .*?says: \"(.*?)\" Otherwise", wf, re.M)
if not m_wf:
    sys.exit(wf_path + ": light-path bullet has no quotation")
quoted = m_wf.group(1)

if quoted not in sk or want not in wf:
    sys.exit(f"{wf_path} and {sk_path} Hard disqualifiers quote drifted")
PY
