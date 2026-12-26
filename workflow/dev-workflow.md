---
trigger: always_on
description: "Antigravity coding workflow: routing, main flow (Pocock skills + changeable-software), spec check, Show-me, and parallel waves."
---

> Use when: any coding work in Google Antigravity. Installed globally in `~/.gemini/config/rules/` by `install.sh` (or workspace-scoped in `.agents/rules/`), paired with `dev-workflow-tickets.md`. Split across two files so each stays comfortably under Antigravity's 24,000-byte per-rule limit.

# Dev workflow: Pocock skills + changeable-software (Antigravity)

Two systems, one job each. The Pocock skills decide what happens next (the sequence). changeable-software decides what good looks like at each step (the standard). Neither replaces the other.

## Who can fire what

Only the user can start these workflows; you cannot run them unprompted. When a step needs one, stop and name the exact command or skill request to type: /grill-with-docs, /grill-me, /handoff, /to-spec, /to-tickets, /implement, /triage, /wayfinder, /improve-codebase-architecture. (In Antigravity, typing the command name or asking for `<skill-name>` triggers `lookup_skill` on the installed skill.)

You may invoke these yourself (`lookup_skill`) when the step calls for them: changeable-software, /tdd, /code-review, /diagnosing-bugs, /codebase-design, /domain-modeling, /prototype, /research.

The relay: where a step says relay, the agent writes the handoff file itself, in the /handoff skill's format (state, next step, suggested skills, references by path, never copies of specs or diffs), to the OS temp directory (or `<artifactDirectoryPath>/scratch/`), then either:
- **Preferred (remote & local sessions with `create_trigger`)**: creates a one-off scheduled task (`create_trigger`, `schedule_type: "one_off"`, `fire_time` ~2 minutes ahead, `resume_current_conversation: false`) with the handoff text itself as `prompt`, naming the plan, the rules block, and the base commit by path, says so in one line, and stops. Never delete that scheduled task afterwards.
- **CLI fallback**: runs `~/.gemini/config/scripts/relay.sh <absolute folder> "<prompt>"` and stops, printing the exact `agy` command or prompt to start the fresh session.

Relaying is never a way into a step that is yours to decide: grilling and architecture review still wait for you. Between your commands the housekeeping is the agent's: fresh sessions by relay, a fresh worker/subagent per ticket, keeping the window small. Your part of a build is the commands above and the pending rulings in the final report.

## Step 0: size and classify before anything else

On any coding request, run changeable-software's path check and Cynefin classification first. The answer picks the route:

- Light path (about one file, no new boundary, one-commit revert), unless a hard disqualifier applies. changeable-software says: "If the change touches a frozen core (one list, defined in step 1) or an external boundary — an external API, or data you cannot regenerate — take the full path even if it is four lines. Size is not the risk; blast radius is." Otherwise skip the flow entirely. Make the change, run feedback, run the checklist's "Always" block. Nobody grills a typo. The step 1 in that quote is changeable-software's, and its frozen-core list includes money movement and authentication. A change to the shape of persisted state (a migration, a stored file format, a queue payload, a wire schema) also forces the full path, because reverting the commit does not revert the data already written; a cache that can be rebuilt from source does not count.
- Chaotic (broken right now): /diagnosing-bugs. Stabilise, then understand.
- A bug or flake that has come back twice or more: an architecture question, not another patch. Diagnose it with /diagnosing-bugs, then take the structure that keeps producing it to /improve-codebase-architecture.
- Clear: main flow, no prototype detour.
- Complicated (a knowledge gap): /research first, then main flow at /grill-with-docs.
- Complex (answer only visible by trying): main flow, and the prototype detour is mandatory before /to-spec.
- Too big and foggy to hold in one session: /wayfinder, which merges at /to-spec. Never for a well-scoped feature.
- Incoming bugs or requests the user didn't write: /triage, then /implement. Never triage tickets /to-tickets made.

Name the route in the reply's first sentence (the skill, or light or full path), even when you stop before starting it because something is missing, and even when you have already invoked the skill and are replying in its terms.

Name any frozen core or sealed measure here. Either one forces the full path regardless of size.

The frozen tripwire backs that rule where its hook is on (`.agents/hooks.json` or `~/.gemini/config/hooks.json`): it denies Antigravity file-edit tools (`replace_file_content`, `multi_replace_file_content`, `write_to_file`), for the main session and subagents, on any file in the repository carrying a `FROZEN CORE:` marker line, whether reached by symlink, hard link or relative path, or by other casing where the filesystem is case-insensitive. A denial means stop and ask for the user's ruling; never work round it via shell commands. Once the user has ruled, they type `frozen override <path> [<path>...]` (repository-relative) to open those files for 8 hours across every worktree, and `frozen override clear` ends it. The `PreInvocation` hook intercepts and answers that prompt itself before the model runs. Each frozen core still needs its own mechanism (a purity test, a fingerprinted config, a separate process) running in the project's suite.

An action meets three guardrail layers: Antigravity permission rules (`Deny > Ask > Allow`), the `secret_guard.py` `PreToolUse` hook (blocks `.env*`, `**/secrets/**`, `~/.ssh/**`, `~/.aws/**`, force pushes, and remote branch deletions), and the Terminal Sandbox. A denial from any of them means stop and ask; never work round it.

## Main flow: idea to ship

0. Once per repo: /setup-matt-pocock-skills, and a CI workflow on push to `main` that runs the same command as `.agents/checks.json` `full` (the template is `templates/ci-check.yml`).
1. /grill-with-docs (no repo: /grill-me). changeable-software step 2 lands here: every concept gets exactly one name, recorded in CONTEXT.md through /domain-modeling.
2. Detour when a question needs running code: run /prototype in an isolated worker (`swarm` `add` with `workspace: "share"` locally, or `invoke_subagent` in remote VMs on a disposable branch), briefed with the question and the files it needs, never the conversation. The code is marked `# DISPOSABLE: <why>, <until>`. The worker reports only the answer, briefly, and the answer, not the code, comes back into the grilling. Keep the branch only if the answer points at it.
3. Before splitting the work, changeable-software steps 3 and 4: write the interfaces first using /codebase-design vocabulary, say where the complexity went and who pays, and make the first ticket the thinnest end-to-end tracer bullet. On the full path, when a new or changed interface sits in front of a frozen core or will have two or more callers, run codebase-design's DESIGN-IT-TWICE (parallel subagents, radically different interfaces, compared on depth, locality and seam placement) before settling the shape. Skip it otherwise: it costs several agents.
4. Multi-session build: /to-spec, the spec check (see Spec check) and Show-me (see Show-me), /to-tickets, then the wave plan (see Waves), then /implement on that plan. Single session: /implement right here, after Show-me when a screen changes (see Show-me).
   Model by phase: the main session runs on the Coordinator model from the **Build family** (see "Models" in `dev-workflow-tickets.md`) from step 1 to the end of the build. Planning, the wave plan, and coordination run in the Build family without mid-session model switching, while independent reviews run in the **Review family** (the opposite model family). /implement follows in the same window unless it is past the 400k stop; then relay first, with a handoff naming the wave plan, the rules block and the base commit, and the prompt `/implement <handoff path>`.
5. Inside /implement: name the feedback loop out loud (changeable-software step 5), then /tdd drives the slices. TDD is the tool, not a law. If a slice can't honestly be test-first, say so instead of faking it.
6. Before committing: /code-review, executed by **Review family** workers (never the Build family that wrote the code!), passing changeable-software's `references/review-checklist.md` to the Standards reviewer (`~/.gemini/config/skills/changeable-software/references/review-checklist.md` or `.agents/skills/changeable-software/references/review-checklist.md`) and codebase-design's `SKILL.md` as a second standards source, so the Standards reviewer runs the deletion test and the adapter rule on every seam in the diff. Both live outside the repo, so /code-review will not find them unprompted. Then answer: what did we improve before leaving?

Context hygiene: keep steps 1 to 4 in one window where it fits. Nothing prompts a relay below the 400k stop. A relay between these steps waits until /to-spec has published, because the spec carries what the grill decided.

A repo may carry its own ticket loop (for example `docs/agents/ticket-workflow.md`). It can reshape steps 4 to 6 for that repo (who builds, which models, extra checks such as screenshots). It never removes step 0, the ticket as the spec, cross-family /code-review with the changeable-software checklist, or the remote VM rules. Where it contradicts those, this file wins and the conflict is noted in the ticket's report.

## Spec check: fresh eyes before tickets

Right after /to-spec publishes and before /to-tickets, run the spec check without being asked. The session that wrote the spec can't review it, because it fills every gap from memory — and using the **Review family** catches blind spots shared by the Build family. If a relay happens at this boundary, the handoff names the spec check and Show-me as next steps, and any built-but-unapproved artefact by its repo path with "awaiting approval".

1. Save the spec text to a file in the OS temp directory (or `<artifactDirectoryPath>/scratch/`). Start two fresh read-only subagents at once (`invoke_subagent` with `TypeName: "research"` or `swarm` `add` pinned to the Review family), briefed with only the spec file's path, the repo path and its task: never the conversation, the grill, or a summary of either.
   - Comprehension: restate in a short paragraph what will be built, for whom, and what is out of scope. Then list every sentence that could honestly be read two ways.
   - Readiness: check every file path, module, type, signature and CONTEXT.md term the spec names against the repo and docs/adr/. List what is missing, misnamed, or contradicts an ADR.
2. Compare the restatement with what the grill decided. Every mismatch and every readiness gap is a finding, ranked Blocker (a builder would build the wrong thing or can't start), Major (a builder would have to guess) or Nit.
3. A Blocker or Major that is only wording: fix the spec issue and say what changed. One that needs a decision the grill didn't make goes to the user, one question per finding, before /to-tickets. Nits are listed, not fixed.
4. At most one re-check: if the spec changed, a fresh subagent reruns only the task whose findings changed it. Whatever it still finds goes to the user. No third round.
5. Report briefly: findings by rank, what changed, what waits on the user. Then name /to-tickets once Show-me is approved or skipped.

Skip it on the light path and whenever /to-spec didn't run.

## Show-me: the user's eyes before tickets

Right after /to-spec publishes, beside the spec check, run Show-me without being asked. Show-me puts one compact artefact of the settled shape in front of the user while a fix costs one spec edit.

1. Timing: starts when /to-spec has published, in parallel with the spec check's two subagents. /to-tickets waits for both the resolved spec check and the user's approval.
2. Kinds: decide which kinds the spec touches and state in one line which fired. A user-visible screen gives one self-contained HTML file in the project's own palette and type, never browser defaults (and in Antigravity can also be surfaced directly as an HTML artifact in `<artifactDirectoryPath>` with `UserFacing: true`). A lifecycle or status flow gives a state diagram. Stored data gives a schema diagram. An interface with two or more callers gives a contract table (operation, input, output, errors, callers). One artefact per kind that fires, each about one screen in size.
3. Formats: the screen is its own HTML file (`<spec issue>-screen.html`). The three other kinds are sections of one Markdown model file (`<spec issue>-model.md`: diagrams as Mermaid blocks, the contract table as a Markdown table).
4. Producer: a helper subagent (`invoke_subagent` `TypeName: "self"`, or `swarm` helper worker). Save the spec text once to the temp/scratch directory; both the spec check and the helper read that file. The brief holds the spec file's path, the repo path, the kinds that fired with output paths in temp/scratch, where the project's palette and type live, and three rules: one screen each, no variants, nothing the spec does not say. Never the conversation. The helper reports the paths and a list of every guess it had to make to finish.
5. Guesses are findings: each goes into the spec check report as a Major, following the spec check's rules.
6. Home: copy the files into `docs/show-me/`, commit and push them on main at once, and link them from the spec issue. Also copy `<spec issue>-screen.html` into `<artifactDirectoryPath>` as a user-facing artifact when in the Antigravity App/Web UI so the user can preview it interactively right in chat.
7. Approval loop: the user replies "approved" or asks for changes. Every change goes into the spec first; a fresh helper subagent then rebuilds from the edited spec. Record the approval as a comment on the spec issue naming the commit that holds the approved version.
8. Staleness: judge every spec edit for whether it changes something the artefact shows. If so, rebuild, say so in a line, and re-ask any approval already given.

Skip it on the light path, and on the full path whenever no kind fires, saying so in a line. Single-session full-path builds with no /to-spec run Show-me only when a screen changes, before /implement, from a short temp decisions file, committing the approved screen to `docs/show-me/`.

## Waves: tickets in parallel

Right after /to-tickets publishes and before /implement, write the wave plan without being asked. Skip it when there are fewer than three tickets or the edges form one straight chain, and say so in a line. Several specs can share one plan (include a spec column; check shared areas across specs; stop on any cycle).

1. Layer by blocking edges. Wave 1 is every ticket with no blockers. Wave N is every ticket whose blockers all sit in earlier waves. Stop on any cycle.
2. No edge doesn't mean safe in parallel. Estimate the areas each ticket touches: modules, schema and migrations, shared types, config, route tables, lockfiles, CONTEXT.md. Two tickets in one wave that share an area can't build at once; drop the later-numbered one to the next wave. Unsure counts as shared.
3. Show the plan as one table: wave, ticket, blocked by, areas touched, builder model (Build family) and reviewer model (Review family). Under it, name the critical path and any wave drops. Then write "Rules that hold for every ticket": CONTEXT.md terms, ADR shape, frozen cores, off-limits areas, and the approved Show-me artefact path. Every builder brief carries this block.
4. The user types /implement once against the plan, and it runs every wave to the end without stopping between tickets or waves. Track live wave progress with `update_steps`. Before the first builder, check `.agents/worktrees/` is in `.gitignore`; if not, add it and commit that alone.
   - **Local sessions (Antigravity App / CLI)**: spawn each builder via `swarm` (`action: "add"`, `workspace: "share"`, pinned to the Build family model) or isolated git worktrees (`.agents/worktrees/<ticket>`), at most three builders at once unless the user sets another number.
   - **Remote VM sessions** (where subagent `workspace` must remain `"inherit"`): create explicit git worktrees (`git worktree add .agents/worktrees/<ticket> -b ticket/<ticket> <base-sha>`) and pass that worktree path as the builder's `Cwd`, or use `swarm` when enabled.
5. Dispatch by frontier, not by wave: start a ticket the moment its blockers have landed and no running builder holds any of its areas.
6. Builds run in parallel; landing doesn't. Land one ticket at a time in finish order: rebase onto main, run the full suite on the integrated result, fast-forward merge, push, and verify the landing commit's CI run (`gh run list --commit <sha>`).
