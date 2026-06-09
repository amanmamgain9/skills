---
name: ship-loop
description: >-
  Run a guarded external-agent shipping loop: turn a rough CEO requirement into
  one shippable story at a time through Senior PM, UX, architecture, developer,
  functional/UI/UX testing, and architecture-doc alignment gates.
---

# Ship Loop

Use this skill to recreate a traditional software shop with explicit role gates instead of letting one pass blur product, implementation, review, and acceptance.

The loop is:

1. CEO gives a vague requirement, business goal, or pressure signal.
2. Senior Product Manager handles story shaping end-to-end in one gate: translate CEO requirement + vision into backlog candidates, select execution order, finalize only the currently selected story (user outcome, scope/non-goals, acceptance criteria, risks), and mark it `ready_for_next`.
3. Product Leadership UX Reviewer reviews Senior Product Manager output for product clarity and UX behavior quality before architecture starts.
4. Architect Reviewer runs pre-implementation architecture pass and sets high-level technical direction.
5. Developer reviews architecture direction, then implements only the selected story.
6. Functional Tester runs the generic baseline and project testing skills.
7. UI Tester validates visual/design execution quality.
8. UX Tester validates usability and alignment with Senior PM UX expectations.
9. Architect Reviewer runs post-testing architecture documentation alignment (`architecture_docs_alignment`) to review developer adherence and update architecture docs to match final implemented code.
10. Rework routes back to the right role until Architect post-pass confirms docs are current.
11. Continue to the next story.

Run role gates as external Codex role agents by default through `scripts/story_loop.py run-role`, not through native parent-managed subagents. This follows the autoreview pattern: the Python helper builds the packet, launches `codex exec --ask-for-approval never`, validates the strict JSON report, and optionally advances state. Use blocking execution: exactly one active role process at a time (no concurrent role agents). Architect gates may be run as separate external role runs using the same contract.

Use `scripts/story_loop.py` to persist story status, discover project testing skills, generate strict role packets, run external Codex role agents, validate structured role reports, and advance gates when the loop spans more than one turn, more than one story, or more than one reviewer pass.

## Required Principles

- Treat CEO input as intentionally rough. Senior PM must refine it into concrete user-value slices before architecture or coding starts.
- Senior PM requires a canonical project vision doc at `docs/product-vision.md`. `story_loop.py packet/run-role` enforces this path and fails fast if missing.
- Senior PM writes in product language, not generic engineering language. Each story must include UX behavior requirements, not just functional output.
- Product Leadership UX Reviewer must approve Senior PM story output before architecture starts.
- Architect Reviewer runs two gates per story: `architecture_design` and `architecture_docs_alignment`.
- Architecture docs must track independent and important system components. If docs do not exist, Architect Reviewer must create thorough docs in post-pass (`architecture_docs_alignment`) only.
- Keyboard validation is project-specific and should run via project testing skills under `project-skills/testing-skill/*/SKILL.md`, not a dedicated global keyboard tester gate.
- Vision doc is mandatory shared context for every role gate, not only Senior PM.
- Git status/log/diff exchange is mandatory at each gate transition to prevent context drift.
- Use one blocking external role process at a time to avoid cross-role context pollution and write conflicts.
- Requirement intake is front-loaded. Do not repeatedly ask CEO/user to pick stories during normal loop execution.
- Escalate back to CEO/user only for hard blockers: conflicting business goals, missing mandatory constraints, or explicit reprioritization requests.
- `$autoreview` is not a loop gate. Run it once at final pre-push closeout.
- The user is not here to learn the product. They are here to do their tasks. Nothing about the product should get in their way.
- Keyboard centricity is app-wide. Every rendered surface, modal, chat artifact, route transition, task tree, timer, review view, and profile/settings flow must preserve predictable keyboard operation.
- The visible UI is the source of truth. Agent output should operate real app surfaces, not replace them with prose when an editable UI is the better result.
- Ship one user story at a time. Do not start story two while story one is still under review, test, or acceptance.
- Treat findings as routing decisions. Product confusion goes to Senior PM, code/architecture defects go to Developer/Architect Reviewer, and keyboard failures go to Developer after tester evidence.

## External Role Execution And Guardrails

Use the script-run external agent path for normal gates:

```bash
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py run-role \
  --id story-001 \
  --repo . \
  --advance
```

`run-role` does the following:

1. Builds the current role packet with story, git context, evidence, role harness, output schema, and local-only guardrails.
2. Refuses write-capable roles on protected branches (`main`, `master`, `production`, `prod`) unless `--allow-protected-branch` is explicitly passed.
3. Launches external Codex with `--ask-for-approval never`.
4. Uses role-specific sandbox defaults:
   - product/review pre-implementation roles: `read-only`
   - Developer: `workspace-write`
   - Functional/UI/UX testers: `workspace-write`
   - Architect post-pass (`architecture_docs_alignment`): `workspace-write`
5. Writes packet/report artifacts under `.sdlc-loop/runs/<ceo_command_tag>/...` unless explicit paths are supplied.
6. Validates the report against the role schema.
7. Advances state only when `--advance` is provided and validation passes.
8. Enforces canonical doc locations: requires `docs/product-vision.md` for all role packets, and enforces `docs/architecture/` paths for architect post-pass docs alignment reports.
9. Emits periodic waiting heartbeats during external role execution and updates `.sdlc-loop/runs/<ceo_command_tag>/progress/current-gate.md` with running/failed/validated phase details.

Every external role prompt includes these guardrails:

- Work only in the local repository named in the packet.
- Do not push, deploy, publish, upload, rsync, ssh into production, or mutate any remote/prod system.
- Do not run production builds for deployment, production migrations, payment/billing mutations, or commands that touch production data.
- Do not run destructive git commands such as `git reset --hard`, `git clean`, forced checkout, force push, or branch deletion.
- Do not change branches unless the packet explicitly instructs it.
- Do not edit secrets or live credential files unless the story explicitly requires local-only example values.
- If the role cannot proceed without violating a guardrail, return the closest blocking/failing decision allowed by the output schema.

Manual native subagents are fallback only. Use them when `codex exec` is unavailable, when the user explicitly asks for native subagents, or when debugging the SDLC skill itself.

## Start Of Loop

When the user/CEO gives a vague requirement (no clean stories yet):

1. Capture the raw requirement in plain language, including stated business pressure or urgency.
2. Require the canonical project vision doc at `docs/product-vision.md`. If it does not exist yet, create it before role execution.
3. Ask the Senior Product Manager role to run one end-to-end product gate: translate requirement + vision into backlog candidates with product-language UX behavior requirements, choose the first story/execution order, and finalize only the selected story scope + acceptance criteria for this cycle.
4. Product Leadership UX Reviewer must approve the selected story before architecture starts.
5. Continue the loop without re-asking CEO/user unless a hard blocker requires escalation.

When the user has provided a specific story:

1. Restate the story in one sentence.
2. Write acceptance criteria.
3. Ask for confirmation only if the story is ambiguous or risky.
4. Senior Product Manager must finalize scope, acceptance criteria, and risks, then explicitly mark the story `ready_for_next`.
5. Product Leadership UX Reviewer must approve (`approved_for_architecture`) before architecture starts.

## Story Packet

Create this packet before implementation:

```text
CEO requirement:
Business intent:
Vision doc:
Senior PM context register path:
Developer context register path:
Story:
User:
Problem:
Current behavior:
Desired behavior:
Non-goals:
Acceptance criteria:
Keyboard requirements:
Data/state requirements:
Risk notes:
Verification plan:
```

Keep the packet short enough to stay useful. Do not turn it into a requirements document unless the user asks.

## Artifact Path Policy (CEO-Command Tagged)

Avoid `/tmp` for normal SDLC artifacts. Store run artifacts in-repo under a path tagged to the CEO command/feature.

Run tag convention:

- `story_loop.py init --feature "..."` now auto-creates:
  - `requirement_id` (for this loop run)
  - `ceo_command_tag` as `<feature-slug>-<requirement_id>`
  - `run_root` under `.sdlc-loop/runs/<ceo_command_tag>/`

Default run root:

- `.sdlc-loop/runs/<ceo_command_tag>/`

Write these artifacts under the run root:

- role packets: `packets/<story-id>/<role-or-gate>-packet.json`
- role reports: `reports/<story-id>/<role-or-gate>-report.json`
- handoff notes/evidence indexes: `handoffs/<story-id>/...`
- screenshots/log captures: `evidence/<story-id>/...`
- progress docs auto-created at init (resume support):
  - `progress/overview.md`
  - `progress/current-gate.md`
  - `progress/open-questions.md`
  - `progress/session-notes.md`
  - `progress/checkpoints.md`
  - `progress/run-manifest.json`

Explicit exceptions (do not relocate):

- architecture docs stay in `docs/architecture/`
- root `architecture.md` is not treated as architecture loop output; post-pass docs must live under `docs/architecture/`
- architecture context log stays in `.sdlc-loop/architecture-context-log.md`
- Senior PM context log stays in `.sdlc-loop/srpm-context-log.md`
- Developer context log stays in `.sdlc-loop/developer-context-log.md`
- discovered testing skills remain source-of-truth in `project-skills/testing-skill/*/SKILL.md`
- workflow state remains `.sdlc-loop/state.json`

Use `/tmp` only for explicit short-lived debugging when the user asks for it.
`story_loop.py` emits a warning when packet/report paths point to `/tmp`.

## Role Harness And Context Contracts

Every role must receive enough context to make a real decision. Do not run a role on partial context and then pretend the gate passed.

Global context required for all roles:

- selected story packet
- canonical project vision doc at `docs/product-vision.md` (shared to every role)
- current story status
- latest handoff evidence
- changed files (if implementation exists)
- verification evidence collected so far
- known constraints (deadline/compliance/customer commitment)

### Context Distribution Policy (Prevent Context Pollution)

At each role gate, pass only:

- shared context: canonical vision doc (`docs/product-vision.md`) + selected story packet + current status + latest handoff
- role-scoped git context (`git_context_for_role`, defined below)
- role-specific required context from `role_harness`

Do not pass:

- full chat history
- full previous role reasoning
- unrelated stories or stale diffs

Main chat pollution rule:

- parent/orchestrator keeps only compact gate summaries and decisions
- detailed role reasoning stays inside the external role transcript/report artifacts

If context is too large, summarize older context into dated register entries and pass only the latest snapshot + delta.

### Role Quality And Rework Protocol (All Roles)

Every role gate should run with the same internal quality sequence even when only one gate is visible externally:

1. understand context and constraints
2. form a role-appropriate plan
3. execute/review against acceptance and role quality bars
4. self-critique for gaps, regressions, and contradictions
5. produce final decision/output matching contract

When status indicates rework (`needs_product_revision`, `needs_dev_rework`, failing tester gate, or `needs_docs_iteration`):

1. start from latest failure evidence/handoff (do not ignore prior findings)
2. map each finding to one of: `resolved`, `partially_resolved`, `unresolved`
3. explicitly state unresolved blockers in risks/failures/findings
4. do not return a passing/advance decision while critical findings remain unresolved

Role-specific output fields remain contract-driven, and each role must reflect this rework analysis in its required findings/risk fields.

Escalation question rule:

- if a role returns `ask_ceo` or `blocked`, it must include a non-empty `questions_for_user` array with concrete missing details/questions for the user

### Git Context Bundle (Required At Every Gate)

Before each role gate, collect this minimum git context:

- `git status --short`
- `git log --oneline -n 15`
- `git diff --name-status`
- `git diff --stat`
- story-focused diff summary for changed files relevant to this gate

Then pass a role-scoped view:

- Senior PM: `status_short`, `log_oneline_n15`, `diff_name_status`, warnings
- Developer/Architect/Functional/UI/UX: above plus `diff_stat`, `story_diff_summary`, `story_commit_log_n10`, `suggested_test_granularity`

At handoff, include:

- what changed in git since previous gate
- whether changes align with expected role output
- unresolved deltas to check next

Hard enforcement:

- `story_loop.py packet` automatically collects git context and injects `git_context_for_role` for every role packet (plus `git_context_audit` warnings/head commit).
- If git context cannot be collected (for example non-git repo), packet includes warnings; roles must treat missing git context as a blocker unless the user explicitly waives it.
- `story_loop.py` enforces single-story policy in normal flow: `packet`/`advance` require the selected story, and `select`/`status`/`handoff` prevent switching active stories unless explicit force flags are used.

### Commit Cadence (Required)

Use commits as context checkpoints:

- do not commit during uncertain/rework-in-progress states unless user explicitly requests it
- create a commit after a story is accepted (`docs_aligned_with_code`) or at another explicit user-requested checkpoint
- include story id and gate outcome in commit message intent

Before any requested commit or commit-ready handoff, attach:

- latest `git status --short`
- latest `git log --oneline -n 15`
- exact staged/unstaged diff summary for the story

If any required context is missing, route to the owner that can provide it, or mark `blocked` with a concrete missing-context list.

### Senior PM Context Register (Required)

Senior Product Manager must maintain a dated context register in the repo at:

- `.sdlc-loop/srpm-context-log.md`

This register is the source for product context continuity and must be updated by Senior PM every loop pass.

Each dated entry must include at minimum:

- timestamp/date
- active constraints and urgency
- current backlog + previously accepted stories snapshot
- latest test/review findings relevant to product decisions
- note of changes since last entry

Suggested format:

```text
- date: 2026-06-08T12:15:00Z
  constraints_and_urgency:
  backlog_snapshot:
  accepted_stories_snapshot:
  latest_findings:
  change_note:
```

Reset rule:

- if the register becomes stale, contradictory, or untrustworthy, Senior PM resets it directly and records the reset reason/date
- if Senior PM cannot safely reset due unresolved business conflict or missing direction, return `ask_ceo` with an explicit reset request

### Developer Context Register (Required)

Developer must maintain a dated, story-scoped implementation context register in the repo at:

- `.sdlc-loop/developer-context-log.md`

This register is the source for implementation continuity and must be updated by Developer each implementation pass.
Entries must be scoped to the currently selected story (by story id/title), not mixed across unrelated stories.

Each dated entry must include at minimum:

- timestamp/date
- selected story id/title
- planned implementation scope for the pass
- changed files summary
- verification commands + outcomes
- known risks, follow-ups, or deferred technical work
- change note since last entry

Story-scoping rules:

- keep updates tied to one selected story at a time
- include an explicit story id/title in every entry
- if a new story starts, start a new story section and do not carry stale implementation details forward
- do not use this register as a global mixed backlog note file

Reset rule:

- if the register becomes stale or misleading, Developer resets it directly and records the reset reason/date
- if reset requires product/architecture clarification, route to `needs_product_revision` or `blocked` with explicit missing context

### Architect Reviewer Architecture Register (Required)

Architect Reviewer must maintain architecture state in repo at:

- `.sdlc-loop/architecture-context-log.md`

Architecture docs location:

- `docs/architecture/`

This is mandatory for each selected story:

- pre-pass: identify entrypoints plus independent and important components, assess whether the selected story is already implemented in current code/git context, then either issue high-level `ready_for_dev` instructions or return `story_already_implemented`; do not modify `docs/architecture/*` in this pass
- post-pass: run exploration/verification first, then update architecture docs so they reflect current behavior and boundaries (documentation-only pass; do not change product code)
- if architecture docs do not exist, create thorough docs before closing the post-pass

Each dated architecture log entry must include at minimum:

- timestamp/date
- selected story id/title
- entrypoint map
- independent/important components map
- architectural boundaries and dependencies
- docs created/updated paths
- verified commit for docs alignment, when post-pass accepts
- change note since previous entry

Post-pass report shape rules:

- all array fields must be arrays of strings, not nested objects
- `architecture_docs` entries must be bare repo-relative paths under `docs/architecture/`, such as `docs/architecture/README.md`
- `component_doc_coverage` entries should map one important component to a doc path or section in one string

### Architecture Documentation Loop (Architect-Owned)

Architect must iterate until docs are correct, not just "present".

Run this loop during post-pass (`architecture_docs_alignment`):

1. Explore and verify current code first: identify current HEAD commit, entrypoints (route handlers, app bootstrap, workers, jobs, CLI commands, API edges), and independent/important components.
2. Build/refresh the component map (boundaries, dependencies, and doc coverage needed for each component).
3. Compare existing docs vs current code + latest commits for mismatch/gaps.
4. Generate or update `docs/architecture/*` and `.sdlc-loop/architecture-context-log.md`.
5. Read docs back and re-check component coverage against the exploration map.
6. Record `architecture_verified=true` and `verified_against_commit=<HEAD>` only when docs match the explored code snapshot.

Decision for each loop pass:

- `needs_docs_iteration`: another architect pass is required; remain in current architect status
- `docs_aligned_with_code`: post-pass is complete, architecture docs match shipped code, every important component has doc coverage, and `verified_against_commit` matches current HEAD
- `needs_dev_rework` / `needs_product_revision` / `blocked`: route to owner as needed

Minimum pass policy:

- at least one pre-pass and one post-pass are required
- if docs are missing, post-pass must include thorough doc generation plus one validation pass
- `docs_aligned_with_code` requires non-empty exploration notes, component doc coverage, docs generation summary, `architecture_verified=true`, and a verified commit

Pre-pass policy:

- Architect produces high-level implementation guidance only (principles/guardrails/trade-offs), not point-by-point coding steps.
- Developer is highly capable; guidance should preserve developer autonomy while keeping architecture intent clear.

### Harness: Senior Product Manager

Required context in:

- raw CEO requirement and business intent, plus canonical project vision doc at `docs/product-vision.md` (required)
- dated Senior PM context register from `.sdlc-loop/srpm-context-log.md`
- constraints and urgency
- current backlog and previously accepted stories
- latest test/review findings (if this is rework)

Must output:

- backlog candidates with product-language user stories and explicit UX behavior requirements
- selected story summary for the currently selected story only
- user intent map for the selected story
- step-by-step interaction flows for the selected story, including visible system responses
- keyboard and mouse/pointer operation paths for every interactive surface in the selected story
- experience quality bar describing what must feel effortless, fast, trustworthy, or unusually good
- acceptance criteria
- non-goals
- risks and open questions
- dated context register update written to `.sdlc-loop/srpm-context-log.md`
- decision: `ready_for_next` or `ask_ceo`
- when decision is `ask_ceo`: non-empty `questions_for_user`

Escalate only when:

- business goals conflict
- mandatory constraint is unknown
- explicit reprioritization is needed
- Senior PM cannot safely reset context register without CEO direction

### Harness: Product Leadership UX Reviewer

Required context in:

- selected story packet produced by Senior Product Manager
- canonical project vision doc at `docs/product-vision.md`
- Senior PM acceptance criteria, non-goals, and risks
- dated Senior PM context register from `.sdlc-loop/srpm-context-log.md`
- business constraints and urgency

Must output:

- product-leadership review findings (scope quality, prioritization quality, user-value coherence)
- UX behavior quality findings (clarity, testability, and expected user outcome quality)
- explicit review of the Senior PM user intent map, interaction flow steps, keyboard/mouse path, and experience quality bar
- decision: `approved_for_architecture`, `needs_product_revision`, or `ask_ceo`
- when decision is `ask_ceo`: non-empty `questions_for_user`

Escalate only when:

- business intent conflicts with selected story
- required UX behavior quality bar is impossible under current constraints
- resolving conflict requires CEO/user direction

### Harness: Architect Reviewer

Required context in:

- selected story with acceptance criteria and non-goals
- dated architecture register from `.sdlc-loop/architecture-context-log.md` (create if missing)
- existing architecture docs under `docs/architecture/` (if missing, create in post-pass only; do not use root `architecture.md` for loop output)
- keyboard requirements and state/data requirements
- repo context (relevant files/patterns)
- known performance constraints
- pre-pass architect guidance and resulting Developer diffs/commits (for post-pass adherence review)

Must output:

- entrypoint map for the selected story
- independent/important components map for the selected story
- technical direction (high-level, not step-by-step)
- abstraction limits
- extension points
- performance considerations
- architecture docs created/updated to latest code state (post-pass only)
- adherence review: whether Developer implementation followed pre-pass architect intent
- decision: `ready_for_dev`, `story_already_implemented`, `docs_aligned_with_code`, `needs_docs_iteration`, `needs_product_revision`, `needs_dev_rework`, or `blocked`
- when decision is `blocked`: non-empty `questions_for_user`

Escalate when:

- acceptance criteria are not implementable as written
- architecture trade-off requires product decision
- architectural state cannot be reconciled with implemented code without rework

### Harness: Developer

Required context in:

- selected story packet
- architecture direction
- dated story-scoped Developer context register from `.sdlc-loop/developer-context-log.md` (create if missing)
- relevant code paths and tests
- current regression risks

Must output:

- implementation limited to selected story scope
- changed-file summary
- verification commands and outcomes
- self-review findings against architecture direction before testing handoff
- known risks/incomplete parts
- commit plan (`per_commit` or `commit_batch`) with checkpoint boundaries for testers
- dated story-scoped developer context register update written to `.sdlc-loop/developer-context-log.md`
- decision: `ready_for_testing`, `needs_product_revision`, or `blocked`
- when decision is `blocked`: non-empty `questions_for_user`

Escalate when:

- required architecture direction is missing
- scope conflicts with acceptance criteria
- developer context register is missing/stale and cannot be reconciled safely

### Harness: Functional Tester

Required context in:

- selected story and acceptance criteria
- running build/environment instructions
- changed files and developer verification notes
- all discovered project testing skills

Must output:

- generic baseline result
- project testing skill pass/fail results
- exact repro steps for every failure
- likely owner for each failure
- failure reason (`failure_reason`) for each failed run
- validated commit scope tested (`validated_commit_scope`)
- decision: `pass` or `fail`

Escalate when:

- test environment is not runnable
- required test data/setup is unavailable

Fail routing (deterministic):

- if `result=fail`, route to `needs_dev_rework` and return `failure_reason` + likely owner
- Developer must re-enter the loop with the tester evidence, then hand off through the full testing pipeline again
- escalate to `blocked`/ask user only when the team cannot proceed without missing context, unavailable setup, or a product decision

### Harness: UI Tester

Required context in:

- running product surfaces or screenshots
- selected story acceptance criteria
- functional tester results

Must output:

- UI hierarchy/alignment findings
- design-system consistency findings
- failure reason (`failure_reason`) for each failed run
- validated commit scope tested (`validated_commit_scope`)
- optional `gate_applicability`: `applicable | not_applicable` (+ short reason when not applicable)
- decision: `pass` or `fail`

Escalate when:

- missing visual proof for changed surfaces

Skip policy:

- for backend/infrastructure/non-UI stories, set `gate_applicability=not_applicable`, include short reason, and return `pass`

### Harness: UX Tester

Required context in:

- running product surface
- selected story acceptance criteria
- Senior PM UX expectations
- UI tester results

Must output:

- usability/task-completion findings
- expectation-alignment findings
- failure reason (`failure_reason`) for each failed run
- validated commit scope tested (`validated_commit_scope`)
- optional `gate_applicability`: `applicable | not_applicable` (+ short reason when not applicable)
- decision: `pass` or `fail`

Escalate when:

- UX expectations are missing or unclear

Skip policy:

- for backend/infrastructure/no user-task-impact stories, set `gate_applicability=not_applicable`, include short reason, and return `pass`

## Role Gates

### CEO

Owns:

- business intent
- urgency and constraints
- escalation decisions when hard blockers are raised

Must provide:

- what problem matters now (even if vague)
- any hard constraints (deadline, compliance, budget, customer promise)
- answers only when escalation is required for blockers or explicit reprioritization

### Senior Product Manager

Owns:

- PM + product-behavior design quality (senior UX behavior ownership, not visual styling)
- refining vague CEO asks into concrete stories
- maintaining/resetting the dated Senior PM context register in repo
- story backlog
- story priority
- selecting the first story and sequence
- acceptance criteria
- final whole-feature coherence

Must reject:

- feature work that does not clearly help the user finish their real task
- UI that requires learning product concepts before action
- stories that do not specify how the product should behave for the user
- stories that do not map user intent into concrete interaction steps
- stories that omit keyboard and pointer operation paths for interactive work
- stories that settle for functional CRUD when the requirement calls for a high-quality experience
- shipping many half-finished stories instead of one completed story

Must produce for the selected story:

- backlog candidates for the feature cycle
- polished selected-story summary (currently selected story only) with UX behavior requirements
- user intent map
- interaction flow steps
- keyboard and mouse/pointer path
- experience quality bar
- acceptance criteria
- non-goals
- risks
- selected story order
- dated context register update (and reset note if reset occurred)
- decision: `ready_for_next` or `ask_ceo`

### Product Leadership UX Reviewer

Owns:

- review of Senior PM selected story quality before architecture starts
- product leadership quality bar (focus, sequencing logic, business/user value coherence)
- UX behavior quality bar (clarity, testability, and user-outcome quality)

Must produce:

- review findings for product quality and UX behavior quality
- explicit critique of whether Senior PM output is detailed enough for architecture and testing to reason about actual user steps
- explicit approval or rework rationale
- decision: `approved_for_architecture`, `needs_product_revision`, or `ask_ceo`

### Developer

Owns:

- implementation
- maintaining/resetting the dated Developer context register in repo
- focused tests
- preserving existing code patterns
- protecting existing keyboard behavior

Must produce:

- changed-file summary
- verification commands and results
- self-review findings against architecture direction before testing handoff
- known risks or incomplete parts
- dated Developer context register update (and reset note if reset occurred)

### Architect Reviewer

Owns:

- technical direction before implementation
- independent/important component identification
- architecture documentation currency in repo
- performance-sensitive design choices
- simple extension points
- local architecture fit
- abstraction limits

Must reject:

- premature abstractions
- generic framework thinking that does not fit the current codebase
- designs that make keyboard/focus state harder to reason about
- performance costs hidden behind convenience layers
- extensibility that is theoretical instead of tied to likely next stories

This role hates too many abstractions. It should allow an abstraction only when it removes real complexity, protects a repeated boundary, or clearly matches an established local pattern.

This role runs two architect gates per selected story:

- pre-pass (`architecture_design`): define high-level technical direction before development and determine if the story is already implemented (`story_already_implemented`) using current code/git context (no edits to `docs/architecture/*`)
- post-pass (`architecture_docs_alignment`): after tester gates pass (or immediately after pre-pass if Architect returned `story_already_implemented`), first explore/verify final code and current HEAD, then reconcile architecture docs with final implemented code; documentation-only, no product code edits

These gates may be run by the same persona or different personas, as long as they use the same Architect Reviewer contract.

If architecture docs are missing, this role must generate thorough docs in `docs/architecture/` during post-pass and log the action in `.sdlc-loop/architecture-context-log.md`.

In post-pass, this role may run multiple iterations until architecture docs match code reality, entrypoint/component mapping is accurate, and every important component has explicit doc coverage.

Must produce:

- entrypoint map
- independent/important components map
- architecture exploration/verification notes
- component-to-doc coverage map
- docs generation/update summary
- architecture verification boolean and verified commit
- technical direction (high-level guardrails, not point-by-point implementation steps)
- performance considerations
- extension points
- abstraction limits
- risks
- adherence review of Developer changes against architect intent
- docs touched/created
- decision: `ready_for_dev`, `story_already_implemented`, `docs_aligned_with_code`, `needs_docs_iteration`, `needs_product_revision`, `needs_dev_rework`, or `blocked`

### Functional Tester

Owns baseline functional confidence for the selected story before specialized testing.

Run the generic baseline first:

- changed behavior works for the selected story
- no obvious regression in adjacent workflows
- error, loading, empty, and recovery states remain coherent
- data created or mutated by the story is visible in the expected source of truth
- tests/proof match actual user-facing behavior

Then load project-shipped testing skills:

1. Search the current repo for `project-skills/testing-skill/*/SKILL.md`.
2. Read every matching file.
3. Run each baseline that applies to the changed story.
4. Report pass/fail per project testing skill.

Functional tester must report exact repro steps, expected result, actual result, and likely owner.

### UI Tester

Owns design execution quality on changed surfaces:

- visual hierarchy
- spacing/alignment consistency
- component/system consistency
- state clarity (loading, empty, error, success feedback)

### UX Tester

Owns usability quality and expectation fit:

- obvious first action
- task completion without confusion
- recovery from mistakes
- alignment with Senior PM UX expectations for the story

Story moves to Architect post-pass (`architecture_docs_alignment`) either after Functional/UI/UX testers pass, or directly from Architect pre-pass when decision is `story_already_implemented`.

## State Machine

Use these statuses:

```text
backlog -> selected -> product_ux_review -> architecture_design -> in_dev -> testing -> ui_testing -> ux_testing -> architecture_docs_alignment -> accepted
```

Architect loop note:

- `architecture_docs_alignment` may self-loop with `needs_docs_iteration` until docs converge.

Rework statuses:

```text
needs_product_revision
needs_dev_rework
blocked
```

Full decision-to-status routing map (all gates):

This map is canonical for manual operation and mirrors `story_loop.py` `next_status_from_report()`.

- `selected` (Senior Product Manager gate)
  - `ready_for_next` -> `product_ux_review`
  - `ask_ceo` -> `blocked`
- `product_ux_review` (Product Leadership UX Reviewer gate)
  - `approved_for_architecture` -> `architecture_design`
  - `needs_product_revision` -> `needs_product_revision`
  - `ask_ceo` -> `blocked`
- `architecture_design` (Architect Reviewer pre-pass)
  - `ready_for_dev` -> `in_dev`
  - `story_already_implemented` -> `architecture_docs_alignment`
  - `needs_product_revision` -> `needs_product_revision`
  - `blocked` -> `blocked`
- `in_dev` or `needs_dev_rework` (Developer gate)
  - `ready_for_testing` -> `testing`
  - `needs_product_revision` -> `needs_product_revision`
  - `blocked` -> `blocked`
- `needs_product_revision` (Senior Product Manager rework gate)
  - `ready_for_next` -> `product_ux_review`
  - `ask_ceo` -> `blocked`
- `testing` (Functional Tester gate)
  - `pass` -> `ui_testing`
  - `fail` -> `needs_dev_rework` (report `failure_reason` + likely owner)
- `ui_testing` (UI Tester gate)
  - `pass` -> `ux_testing`
  - `fail` -> `needs_dev_rework` (report `failure_reason` + likely owner)
  - `gate_applicability=not_applicable` -> treat as pass -> `ux_testing`
- `ux_testing` (UX Tester gate)
  - `pass` -> `architecture_docs_alignment`
  - `fail` -> `needs_dev_rework` (report `failure_reason` + likely owner)
  - `gate_applicability=not_applicable` -> treat as pass -> `architecture_docs_alignment`
- `architecture_docs_alignment` (Architect Reviewer post-pass)
  - `docs_aligned_with_code` -> `accepted`
  - `needs_docs_iteration` -> remain `architecture_docs_alignment`
  - `needs_dev_rework` -> `needs_dev_rework`
  - `needs_product_revision` -> `needs_product_revision`
  - `blocked` -> `blocked`

Rework return-path policy:

- if routed to `needs_product_revision`, flow must re-enter through Senior Product Manager -> Product Leadership UX Reviewer -> Architect pre-pass before development/testing resume
- if routed to `needs_dev_rework`, flow must re-enter through Developer, then re-run testing gates (`testing -> ui_testing -> ux_testing`) before returning to `architecture_docs_alignment`
- `blocked` is a hard stop until missing context/dependency is resolved; do not force-forward statuses while blocked

Never mark a story accepted until Architect Reviewer completes post-pass documentation alignment with `docs_aligned_with_code`. In normal flow this follows tester gates; exception: Architect pre-pass may route directly to post-pass with `story_already_implemented`.

## SDLC Script

Use the bundled script as the deterministic SDLC helper:

```bash
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py --help
```

Typical flow:

```bash
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py init --feature "Agent-first workspace"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py add-story --title "Show requested workspace UI inside chat"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py select --id story-001
CEO_TAG="<ceo_command_tag printed by init>"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py packet --id story-001 --owner "Senior Product Manager" --repo . --output ".sdlc-loop/runs/$CEO_TAG/packets/story-001/senior-product-manager-packet.json"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py status --id story-001 --status product_ux_review --owner "Product Leadership UX Reviewer"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py packet --id story-001 --owner "Product Leadership UX Reviewer" --repo . --output ".sdlc-loop/runs/$CEO_TAG/packets/story-001/product-leadership-ux-reviewer-packet.json"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py packet --id story-001 --owner "Architect Reviewer" --repo . --output ".sdlc-loop/runs/$CEO_TAG/packets/story-001/architecture-design-packet.json"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py status --id story-001 --status in_dev --owner Developer
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py packet --id story-001 --owner Developer --repo . --output ".sdlc-loop/runs/$CEO_TAG/packets/story-001/developer-packet.json"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py status --id story-001 --status testing --owner "Functional Tester"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py status --id story-001 --status ui_testing --owner "UI Tester"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py status --id story-001 --status ux_testing --owner "UX Tester"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py status --id story-001 --status architecture_docs_alignment --owner "Architect Reviewer"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py packet --id story-001 --owner "Architect Reviewer" --repo . --output ".sdlc-loop/runs/$CEO_TAG/packets/story-001/architecture-docs-alignment-packet.json"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py next
```

Default state is written to `.sdlc-loop/state.json` in the current repo. Do not commit that state file unless the user explicitly wants the workflow record committed.

The script supports these orchestration commands:

- `init --feature "..."`: starts a new loop run, assigns `requirement_id` + `ceo_command_tag`, and auto-creates run workspace/progress docs under `.sdlc-loop/runs/<ceo_command_tag>/`.
  Use these progress docs as the first resume source in later sessions instead of restarting story context from scratch.
- `discover-testing-skills --repo . --json`: list every `project-skills/testing-skill/*/SKILL.md`.
- `packet --id story-001 --owner "Functional Tester" --repo .`: emit a strict role packet with prompt, output schema, project testing skills, guardrails, and an external Codex request.
- `run-role --id story-001 --repo . --advance`: build the role packet, run the next external Codex role with `--ask-for-approval never`, validate its JSON report, and advance state when valid.
- `validate-report --owner "Functional Tester" --report ".sdlc-loop/runs/<ceo_command_tag>/reports/story-001/functional-tester-report.json"`: reject malformed role reports before advancing.
- `validate-report --owner "Architect Reviewer" --status architecture_design --report ".sdlc-loop/runs/<ceo_command_tag>/reports/story-001/architecture-design-report.json"`: validate architect reports using status-specific contract rules.
- `advance --id story-001 --owner "Functional Tester" --report ".sdlc-loop/runs/<ceo_command_tag>/reports/story-001/functional-tester-report.json"`: validate the report, update story status, record the handoff, and print the next owner.
- `select --id story-002 --force-switch` and `status/handoff --force-manual`: explicit escape hatches for manual overrides when single-story policy checks must be bypassed intentionally.

The Python script may still include `subagent_request` for fallback compatibility, but normal execution should use `run-role` so the role process runs outside the parent Codex session like autoreview.

## Handoff Format

Use this compact handoff between roles:

```text
Story:
Current status:
Evidence:
Findings:
Decision:
Next owner:
Next action:
```

Evidence should include file paths, screenshots when available, command output summaries, role-scoped git context snapshots, and exact interaction steps for failures.

## External Role Prompts

Role gates should run through `story_loop.py run-role` by default, including Developer. Use blocking execution: run one external role process, wait for its report, validate/advance, then run the next role. Do not run concurrent role processes for the same story. Prefer `run-role`; use `packet` only when you need to inspect or debug the prompt before execution. Pass screenshots and verification evidence through `--evidence` or packet artifacts. Do not pass your intended conclusion.

Visibility rule for long-running gates:

- during external role waits, surface explicit heartbeat updates (gate, elapsed time, report target) instead of generic "still running" prose
- read `.sdlc-loop/runs/<ceo_command_tag>/progress/current-gate.md` when diagnosing stalls

After the external role returns, `run-role` writes its strict JSON report under `.sdlc-loop/runs/<ceo_command_tag>/reports/<story-id>/` by default. If `--advance` was not used, run `story_loop.py validate-report`, then run `story_loop.py advance` only if validation passes and the finding has been verified or accepted.

## Closeout

After each accepted story, report:

- story accepted
- important changes
- verification run
- residual risks
- next story options

At release closeout, report:

- stories completed
- stories deferred
- product-level risks
- final `$autoreview` result (run once right before push/PR)
- recommended next branch or PR action
