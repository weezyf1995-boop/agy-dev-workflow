# agy-dev-workflow

One opinionated build workflow for **Google Antigravity** (`agy` CLI, Antigravity App, IDE extensions, and Remote Agents), adapted from [`dev-workflow`](https://github.com/weezyf1995-boop/dev-workflow) with **cross-family Build & Review** as a first-class invariant:

- **Matt Pocock's skills** decide *what happens next* (`/grill-with-docs`, `/to-spec`, `/to-tickets`, `/implement`, `/tdd`, `/code-review`, `/triage`, `/wayfinder`).
- **`changeable-software`** decides *what good looks like* at each step (Cynefin classification, deep modules, frozen cores, tracer bullets, review checklist).
- **Cross-family Build vs. Review**: the Coordinator and all Builders run on **one model family** (e.g. Gemini), while all Reviewers (Spec check, Standards reviewer, Spec reviewer, QA pass, Spec-drift) run on **the opposite model family** (e.g. Anthropic Claude) — or vice versa. A model family never grades its own homework.
- **Native Antigravity primitives**: split always-on rules under Antigravity's 24 KB per-file cap, camelCase protojson lifecycle hooks (`hooks.json`), `swarm` / git-worktree parallel ticket waves, interactive HTML Show-me artifacts, and `create_trigger` one-off relays.

Full walkthrough: [docs/workflow-guide.md](docs/workflow-guide.md).

---

## What's in the repo

| Path | What it is |
| --- | --- |
| `workflow/dev-workflow.md` | Always-on Antigravity rule (Part 1): routing (Step 0), main flow, cross-family spec check, Show-me HTML/Mermaid artefacts, and parallel ticket waves. |
| `workflow/dev-workflow-tickets.md` | Always-on Antigravity rule (Part 2): cross-family Build vs. Review [model table](workflow/dev-workflow-tickets.md#models), ticket loop, 400k context budget, upkeep, and remote VM rules. |
| `skills/changeable-software/` | The standards layer: 13 design laws, testing standard, review checklist, and review mode. |
| `cloud/dev-workflow/SKILL.md` | Combined standalone skill copy generated from both workflow files by `scripts/build_cloud_skill.sh` (verified by `checks/20-cloud-copy.sh`). |
| `scripts/frozen_tripwire.py` | Antigravity `PreToolUse` + `PreInvocation` hook blocking edits to `# FROZEN CORE:` files unless opened for 8h via `frozen override <path>`. |
| `scripts/suite_tripwire.py` | Antigravity `Stop` + `PostToolUse` + `PreInvocation` hook running `.agents/checks.json` (`lint` on edit, `touched` in builder worktrees, `full` on `main`). |
| `scripts/context_guard.py` | Antigravity `PreInvocation` + `PreToolUse` + `SessionStart` hook stopping new work and new subagents/swarm workers past 400k tokens. |
| `scripts/secret_guard.py` | Antigravity `PreToolUse` guardrail denying `.env*` (allowing `.env.example`), `**/secrets/**`, `~/.ssh/**`, `~/.aws/**`, force pushes, `--no-verify`, and remote branch deletions. |
| `scripts/cross_review.sh` | Runs a read-only cross-family review via headless `agy -p --model <review-model>` when `/swarm` is not active, verifying the working tree stays untouched. |
| `scripts/relay.sh` & `scripts/context_report.py` | CLI handoff helper and weekly `~/.gemini/**/transcript.jsonl` token/context analyzer. |
| `templates/` | `global-hooks.json` (`~/.gemini/config/hooks.json`), `project-hooks.json` (`.agents/hooks.json`), and `ci-check.yml` (`.github/workflows/check.yml`). |
| `install.sh` & `install/skills.lock` | Installs pinned commits of Matt Pocock's and Addy Osmani's skills, `changeable-software`, rules, and hooks globally (`~/.gemini/config`) or per-project (`.agents/`). |
| `evals/` & `checks/` | 11 sealed routing evals (`evals/run.py`, targeting `agy -p`) and deterministic repository checks (`./check.sh`). |

---

## Install

Requires `git`, `python3`, and Google Antigravity (`agy` CLI, App, or IDE extension).

### 1. Global install (applies to all projects on your machine)

```bash
git clone https://github.com/weezyf1995-boop/agy-dev-workflow.git
cd agy-dev-workflow
bash install.sh --with-hooks
```

This installs:
- Pinned commits from `install/skills.lock` (`mattpocock/skills` + 6 post-commit skills from `addyosmani/agent-skills`) and `changeable-software` into `~/.gemini/config/skills/`
- `dev-workflow.md` and `dev-workflow-tickets.md` into `~/.gemini/config/rules/`
- Hook, relay, and cross-review scripts into `~/.gemini/config/scripts/`, and merges `templates/global-hooks.json` into `~/.gemini/config/hooks.json`

### 2. Project-scoped install (for team sharing or Remote Agents / cloud VMs)

Remote VM sessions don't read your local laptop's `~/.gemini/config/`. To check the rules, `changeable-software`, and lifecycle hooks directly into a project repository's `.agents/` folder:

```bash
bash install.sh --project /path/to/your-repo --with-hooks
```

Then add `.agents/checks.json` (for example `{"lint": "...", "touched": "...", "full": "..."}`) and copy `templates/ci-check.yml` to `.github/workflows/check.yml`.

Once per repo, open Antigravity and run `/setup-matt-pocock-skills` to record your issue tracker and triage labels.

---

## Cross-Family Build & Review

All model assignments live in [`workflow/dev-workflow-tickets.md`](workflow/dev-workflow-tickets.md#models):

1. **Preset A (default):** Build family coordinates and implements tickets in parallel worktrees; the opposite Review family runs the Spec check, Standards review, Spec review, QA pass, and Spec-drift audit.
2. **Preset B:** Swaps the two families so the other family coordinates and builds while the first family reviews.
3. **Dispatching cross-family reviews in Antigravity:**
   - With `/swarm`: `swarm` `add` pins each builder and reviewer worker directly to its exact model ID (`model: "<id>"`, `workspace: "share"` for builders, `workspace: "inherit"` for read-only reviewers).
   - Without `/swarm`: `scripts/cross_review.sh` invokes `agy -p` with the opposite family's model ID and verifies `git status --porcelain` is unchanged.

---

## Guardrails

`scripts/secret_guard.py` (wired in both `templates/global-hooks.json` and `templates/project-hooks.json`) deterministically enforces the workflow deny list across Antigravity file tools and `run_command`, while keeping `.env.example` readable:

<!-- guardrails-deny-list:start -->
```text
Read(.env)
Edit(.env)
Read(.env.local)
Edit(.env.local)
Read(.env.*.local)
Edit(.env.*.local)
Read(.env.production)
Edit(.env.production)
Read(**/secrets/**)
Edit(**/secrets/**)
Read(~/.ssh/**)
Edit(~/.ssh/**)
Read(~/.aws/**)
Edit(~/.aws/**)
```
<!-- guardrails-deny-list:end -->

It also blocks `git push --force` / `-f` / `--force-with-lease` / `+refspec`, `git push --delete` / `:<branch>`, and `--no-verify` (`git commit -n`). Pair this with a GitHub branch ruleset on `main` blocking branch deletion and non-fast-forward pushes.

---

## Verification & Contributing

Run the deterministic check suite before pushing:

```bash
./check.sh
```

Edit only `workflow/dev-workflow.md` and `workflow/dev-workflow-tickets.md`, then run `scripts/build_cloud_skill.sh` so `cloud/dev-workflow/SKILL.md` and `template.sha` stay in sync (`checks/20-cloud-copy.sh` enforces this).

To run the 11 routing evals on a machine where `agy` is authenticated and `install.sh` has been run:

```bash
python3 -B evals/run.py --out evals/results/latest.txt
```

## Credits & Licence

Adapted from [`weezyf1995-boop/dev-workflow`](https://github.com/weezyf1995-boop/dev-workflow). Third-party skills are fetched directly from [Matt Pocock (`mattpocock/skills`)](https://github.com/mattpocock/skills) and [Addy Osmani (`addyosmani/agent-skills`)](https://github.com/addyosmani/agent-skills) at the commits pinned in [`install/skills.lock`](install/skills.lock) under their respective MIT licences. Files in this repository are MIT licensed ([LICENSE](LICENSE)).
