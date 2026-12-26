# Dev workflow guide (Antigravity)

Your coding agent builds every task through one workflow with two layers. Matt Pocock's skills set the sequence: what happens next. The `changeable-software` skill sets the standard: what good looks like at each step. Two workflow rule files tie them together, enforce **cross-family Build vs. Review**, add parallel ticket waves, and hand post-commit work to six of Addy Osmani's skills.

Install instructions and credits are in the [README](../README.md).

## Step 0: pick the route

Before any work, the agent sizes the request and classifies it with `changeable-software`. The answer picks one of seven routes.

| The request is | Route |
| --- | --- |
| Small enough for the light path (the test and its hard disqualifiers are in Step 0) | Make the change, run feedback, run the checklist. No flow. |
| Chaotic: broken right now | `/diagnosing-bugs`. Stabilise, then understand. |
| Clear | Main flow, no prototype detour. |
| Complicated: a knowledge gap | `/research` first, then main flow at `/grill-with-docs`. |
| Complex: only trying will tell | Main flow, with the prototype detour mandatory. |
| Too big and foggy for one session | `/wayfinder`, which joins the main flow at `/to-spec`. |
| A bug or request you didn't write | `/triage`, then `/implement`. |

A frozen core or sealed measure forces the full path at any size.

## Cross-family Build & Review

The core rule of this Antigravity adaptation: **the Coordinator and all Builders run on one model family (the Build family), and every Reviewer runs on the opposite model family (the Review family).** A model family never grades its own work.

- **Preset A (default):** Build family builds and coordinates; Review family runs the spec check, `/code-review` (Standards + Spec reviewers), the user-observable QA pass, and spec-drift checks.
- **Preset B:** Flip the two families when you want the other family driving orchestration and edits.
- **Fallback:** If a high-risk builder fails a ticket twice in a row, the fallback switches across model families too (and its review flips back to the Build family's frontier model so builder and reviewer stay cross-family).

Every exact model ID and effort level lives in one place: the [model table](../workflow/dev-workflow-tickets.md#models).

## The main flow

Commands in bold are ones only you can start; the agent stops and names them when they're due.

1. **/setup-matt-pocock-skills**, once per repo. Records your issue tracker and label names.
2. **/grill-with-docs** (no repo yet: **/grill-me**). Questions the idea until it's sharp. Every concept gets one exact name in `CONTEXT.md`.
3. Prototype detour, when only running code can answer a question: `/prototype` runs in an isolated worker/worktree, and only the answer comes back into the grilling. Mandatory for complex problems.
4. Interfaces first. Before splitting the work, write the interfaces, name where the complexity went and who pays, and make the first ticket the thinnest end-to-end tracer bullet. Interfaces in front of a frozen core or with 2+ callers get `DESIGN-IT-TWICE` via parallel subagents.
5. **/to-spec**, then **/to-tickets**. Between them, two steps run automatically:
   - **Spec check** (on the **Review family**): two fresh read-only workers that never saw the grill restate the spec and check every path, symbol, and `CONTEXT.md` term against the repo and `docs/adr/`.
   - **Show-me**: a helper builds one compact artefact of what the spec settles (`<spec>-screen.html` surfaced as an interactive HTML artifact + committed to `docs/show-me/`, and/or `<spec>-model.md` with Mermaid diagrams and contract tables).
6. The wave plan, written automatically after `/to-tickets`.
7. **/implement**, once, against the plan. Runs every wave to completion (tracking progress live via `update_steps`), parking only tickets that genuinely require a user ruling.
8. Cross-family `/code-review` before every commit, passing `changeable-software/references/review-checklist.md` and `codebase-design/SKILL.md` to the Standards reviewer.

Keep steps 2 to 5 in one session where it fits. Past 400k tokens the session stops taking new work and relays to a fresh conversation via `create_trigger` (`one_off`) or `scripts/relay.sh`.

## Waves: tickets in parallel

- **Layering:** Wave 1 is every ticket with no blockers; Wave N is every ticket whose blockers sit in earlier waves.
- **Clashes:** Tickets sharing an area (migrations, shared types, config, lockfiles, `CONTEXT.md`) can't run concurrently; the later ticket drops a wave.
- **Builders:** Each ticket runs in its own isolated git worktree (`swarm` with `workspace: "share"` locally, or `.agents/worktrees/<ticket>` in remote VMs), up to three concurrent builders by default.
- **Frontier dispatch:** A ticket starts the moment its blockers land and its areas are free.
- **Serial landing:** Finished tickets land one at a time onto `main` — rebase, full suite (`.agents/checks.json` `full`), fast-forward merge, push, and CI check.

## Keeping context small & guarded

- `scripts/context_guard.py` enforces the 400k-token ceiling on `PreInvocation` and blocks new subagents/swarm workers past 400k on `PreToolUse`.
- `scripts/frozen_tripwire.py` blocks file-edit tools on `# FROZEN CORE:` files unless opened for 8 hours with `frozen override <path>`.
- `scripts/suite_tripwire.py` runs `lint` after file edits, `touched` when a linked-worktree builder stops, and `full` when the main checkout stops on an unproven `main` tree.
- `scripts/secret_guard.py` blocks `.env*` (keeping `.env.example` readable), `**/secrets/**`, `~/.ssh/**`, `~/.aws/**`, force pushes, `--no-verify`, and remote branch deletions.
