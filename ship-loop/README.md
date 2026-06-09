# Ship Loop

`ship-loop` is a guarded SDLC orchestration skill for shipping one story at a time through explicit gates:

1. Senior Product Manager
2. Product Leadership UX Reviewer
3. Architect Reviewer (pre-pass)
4. Developer
5. Functional Tester
6. UI Tester
7. UX Tester
8. Architect Reviewer (docs alignment post-pass)

The loop is implemented by `scripts/story_loop.py` and documented in `SKILL.md`.

## What This Skill Enforces

- One active story at a time (`selected_story_id` guardrails).
- Canonical vision doc must exist at `docs/product-vision.md`.
- Architecture loop docs must be under `docs/architecture/` (root `architecture.md` is not closure output).
- Structured JSON role reports validated before state advancement.
- Escalation decisions (`ask_ceo`, `blocked`) must include non-empty `questions_for_user`.
- Local-only operational guardrails (no deploy/push/prod mutation/destructive git).

## Start A New Loop

```bash
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py init --feature "Your feature"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py add-story --title "Story title"
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py select --id story-001
```

`init` automatically creates run identity and progress artifacts:

- `requirement_id`
- `ceo_command_tag`
- `.sdlc-loop/runs/<ceo_command_tag>/...`

Including resume docs:

- `progress/overview.md`
- `progress/current-gate.md`
- `progress/open-questions.md`
- `progress/session-notes.md`
- `progress/checkpoints.md`
- `progress/run-manifest.json`

## Run Gates

Run next role gate externally:

```bash
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py run-role --id story-001 --repo . --advance
```

Inspect workflow status:

```bash
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py next
python3 /home/aman/.codex/skills/ship-loop/scripts/story_loop.py show
```

## Key Files

- Main policy and role contracts: `SKILL.md`
- Role prompt reference: `references/role-prompts.md`
- Orchestrator/runtime: `scripts/story_loop.py`
- Agent entry config: `agents/openai.yaml`
