---
trigger: always_on
description: "Antigravity coding workflow (part 2): cross-family Build vs Review models, ticket loop, context budget, upkeep, and remote VM rules."
---

# Building tickets & cross-family review: defaults for any repo

A repo's own loop can tighten these, not drop them.

## Models

**Core invariant — Cross-family Build & Review:** The Coordinator and all Builders run on **one model family** (**Build family**), and all Reviewers (Standards reviewer, Spec reviewer, Spec check, QA pass, and Spec-drift pass) run on **the opposite model family** (**Review family**). A model family never grades its own homework. If a high-risk builder fails a ticket twice in a row, the **Fallback** switches across families too.

Pick **Preset A (Gemini Build / Claude Review — default)** for native speed and included Gemini base quota on parallel builder waves, or **Preset B (Claude Build / Gemini Review)** when you prefer Claude to drive orchestration and code edits while Gemini audits specs and diffs. Never mix presets mid-build.

| Role | Family | Preset A: Gemini Build / Claude Review (default) | Preset B: Claude Build / Gemini Review | Effort |
|---|---|---|---|---|
| Coordinator | Build | `gemini-4-neon` (Gemini Neon) | `claude-opus-5-5` (Claude Opus 5.5) | `high` |
| High-risk builder | Build | `gemini-4-neon` (or `gemini-4-carbon`) | `claude-opus-5-5` | `medium` |
| Low-risk builder | Build | `gemini-helium` (Gemini Helium) | `claude-sonnet-5-5` (Claude Sonnet 5.5) | `high` |
| Helper subagent (exploration, /research, /prototype, DESIGN-IT-TWICE drafts, Show-me) | Build | `gemini-helium` (`invoke_subagent` `Model: "inherit"` or `"flash"`) | `claude-sonnet-5-5` | `high` |
| Standards reviewer | **Review** (opposite) | `claude-sonnet-5-5` | `gemini-helium` | `high` |
| Spec reviewer | **Review** (opposite) | `claude-sonnet-5-5`; `claude-opus-5-5` on high-risk tickets | `gemini-helium`; `gemini-4-neon` on high-risk tickets | `high` on low-risk, `medium` on high-risk |
| Spec check, QA pass & spec-drift reviewer | **Review** (opposite) | `claude-sonnet-5-5` | `gemini-helium` | `high` |
| Fallback (after 2 failed high-risk attempts) | **Opposite** of Build | `claude-opus-5-5` | `gemini-4-neon` (or `gemini-4-carbon`) | `high` |

- **How to dispatch cross-family workers in Antigravity:**
  1. **`swarm` workers (preferred when `/swarm` is active or enabled for wave builds):** Call `swarm` with `action: "models"` once to confirm exact model IDs on the user's plan, then pass `model: "<id>"` on every `swarm` `add` call — pinning Builders to the Build family and Reviewers (`standards-rev-<ticket>`, `spec-rev-<ticket>`, `qa-<ticket>`) to the Review family.
  2. **Headless `agy` CLI review runner (`scripts/cross_review.sh`) when `swarm` is not active:** `invoke_subagent` only accepts coarse tiers (`inherit`, `pro`, `flash`, `flash_lite`) within the session's active family and must keep `Model: "inherit"` unless the user requests another tier. To enforce true cross-family review without `swarm`, run `~/.gemini/config/scripts/cross_review.sh --model <review-model-id> --brief <brief-file>` via `run_command` (or if `agy` / third-party credits are unavailable in that environment, fall back to a fresh `invoke_subagent` reviewer and note `"Same-family fallback: <reason>"` in the commit and ticket report so cross-family coverage is never silently faked).
- **Risk rule:** A ticket that touches stored data, parsing, imports, exports, time zones, money or auth gets the high-risk builder and high-risk spec reviewer; narrow UI and copy get the low-risk builder.
- **Fallback rule:** Never a first choice. When the high-risk builder fails the same ticket twice in a row (two builds or fix rounds leaving a red suite or a blocking finding), a fresh **Fallback** worker from the opposite model family takes the next fix, briefed with the ticket, current diff, both failure reports and the rules block. Its review runs on the original Build family's frontier model so builder and reviewer stay cross-family! If the fallback fails too, the ticket parks.

## The ticket loop

- Mechanical checks are commands, not agents: the full test run, lint, screenshot or snapshot diffs. Spend a reviewer only on judgement. Reviewers read the diff; they never run the full suite, lint, typecheck, build or the whole e2e suite, because the builder ran touched tests and the coordinator runs the full suite at landing. A reviewer may run one targeted test or probe outside the worktree only to prove a suspected bug. Say this in every reviewer brief.
- The builder runs touched tests (`.agents/checks.json` `touched`, when configured) plus a compile or build before handing back, so reviewers never see broken code. Review runs on the diff. The coordinator runs the full suite once (`.agents/checks.json` `full`), after review and any fix round, on the frozen commit that lands. The suite tripwire (`suite_tripwire.py`) backs `lint` on `PostToolUse` and `full` on `Stop`.
- A ticket that changes user-observable behaviour also needs runtime proof from its builder: a `curl` probe against the running service, an Antigravity `browser` subagent verification (`Model: "flash"`), or CLI output, included in the ticket report beside the tests run. A screen change includes a screenshot compared against the approved Show-me artefact.
- After review and before landing, user-observable tickets get a cross-family QA pass: a fresh Review-family worker (plus the `browser` subagent for web UI) given the ticket, the spec and a running copy of the app — never the diff or the builder's report. It tests acceptance criteria and obvious ways to break them on seeded or masked data. Failures count as blocking findings in `Fix-rounds`.
- Record the base commit before building and name it in every builder brief (alongside any approved Show-me artefact). The builder's first act is `git merge-base --is-ancestor <commit> HEAD`; if false, it stops and reports. Before landing, fetch: if `main` moved, rebase and rerun the full suite on the integrated result. Never force-push.
- Blocking findings and cheap, worthwhile advisories go back to the same builder in one round. Advisory-only reviews trigger a fix round only for type safety, dependency cycles or frozen-core boundaries; other polish is recorded as debt. Fixes adding no new logic are re-checked by the coordinator reading the diff; logic fixes go back to the cross-family reviewer. On a low-risk ticket, if a reviewer fails the same item twice, promote to the high-risk builder.
- Heavy test runs the machine can't run two of at once go through a lock (`flock`), not discipline.
- Nothing inside the loop waits on the user. A ticket needing a user ruling (outside changeable-software's unattended exception) parks: push its branch, record the ruling at the top of its report, release its areas, and keep dispatching unblocked tickets. Tickets touching a frozen core, money, auth or persisted state shape require user sign-off before production deployment ("Sign off before deploying"). End the final report with "Where I needed you".
- A ticket lands by merging to `main` and pushing, on every machine. Never open or wait on a pull request unless the user asked (or a sandbox policy blocks pushing to `main`, in which case stop or ask as required).
- One commit per ticket, its message naming each reviewer, its **model family + model ID**, and verdict, ending with:
  - `Build-model: <model-id>`
  - `Review-models: <role>=<model-id> (<verdict>), ...`
  - `Fix-rounds: <n>`
  - `Ticket-tokens: <n>` (when reported by workers, else `n/a`)
  - `Lesson: <id>` (only when landing an approved Proposal)
- Report each ticket in plain words: what it does on screen or in behaviour, not the diff. Open with Choices and any pending ruling, then tests run, runtime proof, and each cross-family reviewer's verdict.

## Context budget

Every request re-reads the conversation trajectory, so cost and latency scale with context size times calls. Keep the window small and cache-friendly:

- **Automated guard (`context_guard.py` via `.agents/hooks.json` / `~/.gemini/config/hooks.json`):**
  - Tracks transcript size/token usage across `PreInvocation`, `PreToolUse` (`invoke_subagent` / `swarm`), `PostToolUse` (`run_command`), and `SessionStart`.
  - Past 400k tokens, `PreInvocation` (`invocationNum == 0`) blocks new prompts unless the prompt is `relay`, `frozen override ...`, a housekeeping command, or starts with `override` (grants +100k tokens). `PreToolUse` denies spawning new subagents/swarm workers past 400k so an `/implement` run finishes in-flight workers and relays at the next ticket boundary.
- **Agent habits (always on, with or without hooks):**
  - One task per session. When a light-path change or `/implement` run lands and the next request is unrelated, offer or trigger a relay into a fresh session.
  - Loops: recurring multi-pass work goes into `create_trigger` (`cron` or `one_off` with `resume_current_conversation: false`), reading state from files in the repo rather than growing one transcript.
  - Filter shell output at the source (`| tail -40`, `| rg`, quiet flags, summary test reporters). Never dump whole logs or lockfiles.
  - Search with `rg` / `grep_search` first, then `view_file` by `StartLine`/`EndLine`.
  - Never switch the main session's model mid-task or edit `AGENTS.md` / `.agents/rules/*.md` mid-build (breaks prompt cache); test rule edits in a fresh session.
  - Subagent and swarm briefs carry the ticket, file paths or diff path, and checklist — never the conversation history. Reviewers work to a budget of ~40 tool calls.
- **Weekly upkeep:** Run `python3 ~/.gemini/config/scripts/context_report.py` to inspect conversation sizes, subagent share, and oversized outputs across `~/.gemini/` transcripts.

## One home for each thing

- Vocabulary: `CONTEXT.md` (do not duplicate into `AGENTS.md` / `GEMINI.md`). Where an installed skill says `GLOSSARY.md`, read that as `CONTEXT.md`.
- Hard-to-reverse decisions: `docs/adr/`.
- The project `AGENTS.md` `## Design` section holds, per frozen core, its enforcing mechanism and its sealed measures, plus named debt, and points to `CONTEXT.md` for terms.
- Code markers: `# FROZEN CORE: <why>` and `# DISPOSABLE: <why>, <until>`.
- Project checks: `.agents/checks.json` (`lint`, `touched`, `full`; `.claude/checks.json` is also read as a fallback for dual-tool repos).

## Upkeep

/improve-codebase-architecture → pick one candidate → /grill-with-docs → /codebase-design. Alongside it, run `context_report.py` and read "Where I needed you", then tighten one rule. /diagnosing-bugs post-mortems feed the same route.

A lesson lands on the highest rung that can hold it: (1) a deterministic check in `checks/` or lint rule, (2) a regression eval case or test, (3) a `changeable-software` invariant, and only last (4) an `AGENTS.md` or skill note.

After any edit to `workflow/dev-workflow*.md` or `skills/changeable-software/`, run `./check.sh` (which rebuilds/verifies `cloud/dev-workflow/SKILL.md` and `template.sha`) and run `python3 -B evals/run.py`.

Spec drift: a fresh **Review-family** read-only worker compares closed spec issues against current code and lists disagreements without picking a side; each goes to the user as either a code bug (`/triage`) or a stale spec.

## Any time

/research, /prototype, /tdd, /code-review, /wizard, /to-questionnaire, /wait-what, /teach, /writing-for-agents, /domain-modeling.

Library docs: use `npx ctx7@latest library <name> "<query>"` then `npx ctx7@latest docs <id> "<query>"` (via `find-docs` when installed) before general web search or training weights. For modern HTML/CSS/JS work, also activate `modern-web-guidance` when installed.

Past the commit: `shipping-and-launch`, `observability-and-instrumentation`, `security-and-hardening`, `deprecation-and-migration`, `ci-cd-and-automation`, `performance-optimization`.

## Remote VM & cloud sessions

Applies when running in an Antigravity remote Linux VM / cloud container:

- While the VM persists while paused, treat unpushed work as ephemeral: `dirty_stop_guard.py` (optional in `.agents/hooks.json`) or the coordinator checks `git status` and unpushed commits before ending a build turn.
- Because `invoke_subagent` requires `Workspace: "inherit"` in remote VMs, isolate parallel builders using explicit git worktrees (`git worktree add .agents/worktrees/<ticket> -b ticket/<ticket> <base-sha>`) with `.agents/worktrees/` in `.gitignore`. Never edit code directly in the main checkout while builders are running; merge reviewed commits cleanly into `main` and push in the same turn.
- Relaying uses `create_trigger` (`schedule_type: "one_off"`, `resume_current_conversation: false`).
- On the first coding reply when using the standalone `dev-workflow` skill copy, compare its `Template sha256` line against `template.sha` in `weezyf1995-boop/agy-dev-workflow` (`main`) if reachable, and note if stale.
