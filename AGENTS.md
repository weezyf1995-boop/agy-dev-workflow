# agy-dev-workflow

## Git

Commit and push directly to `main`; don't open PRs unless I ask.

## Agent skills

### Issue tracker

Issues live in GitHub Issues on this repo, via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `CONTEXT.md` plus `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Design

- Vocabulary lives in `CONTEXT.md`.
- Cross-family invariant: Coordinator and Builders run on one model family (**Build family**), and all Reviewers (`Standards reviewer`, `Spec reviewer`, `Spec check`, `QA pass`, `Spec-drift`) run on the opposite model family (**Review family**). Enforced in `workflow/dev-workflow-tickets.md` and checked by `checks/24-model-names.sh`.
- Rule size mechanism: Antigravity truncates rule files over 24,000 bytes, so the workflow is split across `workflow/dev-workflow.md` and `workflow/dev-workflow-tickets.md`, enforced by `checks/27-size-budget.sh`.
