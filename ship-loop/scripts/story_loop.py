#!/usr/bin/env python3
"""State and packet helper for the sdlc loop skill.

This script does deterministic orchestration work: story state, next-owner
selection, project testing-skill discovery, role packet generation, report
validation, gate advancement, and optional external Codex role execution.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from typing import Any


STATUSES = {
    "backlog",
    "selected",
    "product_ux_review",
    "architecture_design",
    "in_dev",
    "testing",
    "ui_testing",
    "ux_testing",
    "architecture_docs_alignment",
    "accepted",
    "needs_product_revision",
    "needs_dev_rework",
    "blocked",
}
TERMINAL_STORY_STATUSES = {"accepted"}

DEFAULT_STATE_PATH = Path(".sdlc-loop/state.json")
TESTING_SKILL_GLOB = "project-skills/testing-skill/*/SKILL.md"
WRITE_CAPABLE_SANDBOXES = {"workspace-write", "danger-full-access"}
PROTECTED_BRANCHES = {"main", "master", "production", "prod"}
CANONICAL_VISION_DOC = Path("docs/product-vision.md")
ARCHITECTURE_DOCS_DIR = Path("docs/architecture")
SHARED_REQUIRED_CONTEXT = [
    "project_vision_doc",
    "selected_story_packet",
    "latest_handoff_summary",
    "git_context_for_role",
]

OWNER_BY_STATUS = {
    "selected": "Senior Product Manager",
    "product_ux_review": "Product Leadership UX Reviewer",
    "architecture_design": "Architect Reviewer",
    "in_dev": "Developer",
    "testing": "Functional Tester",
    "ui_testing": "UI Tester",
    "ux_testing": "UX Tester",
    "architecture_docs_alignment": "Architect Reviewer",
    "needs_product_revision": "Senior Product Manager",
    "needs_dev_rework": "Developer",
    "blocked": "User or external dependency",
    "accepted": "Senior PM should choose the next story.",
}

LOCAL_ONLY_GUARDRAILS = [
    "Work only in the local repository named in the packet.",
    "Do not push, deploy, publish, upload, rsync, ssh into production, or mutate any remote/prod system.",
    "Do not run vercel deploys, production builds for deployment, production migrations, payment/billing mutations, or commands that touch production data.",
    "Do not run destructive git commands such as git reset --hard, git clean, forced checkout, force push, or branch deletion.",
    "Do not change branches unless the packet explicitly instructs you to; if write access is needed on a protected branch, return a blocking report instead of changing code.",
    "Do not edit secrets or environment files containing live credentials unless the selected story explicitly requires local-only example values.",
    "If a requested action conflicts with these guardrails, return the closest blocking/failing decision allowed by output_schema and explain the guardrail conflict in the required risk/failure field.",
]

ROLE_ALIASES = {
    "senior-product-manager": "Senior Product Manager",
    "sr-pm": "Senior Product Manager",
    "senior pm": "Senior Product Manager",
    "product-leadership-ux-reviewer": "Product Leadership UX Reviewer",
    "product leadership ux reviewer": "Product Leadership UX Reviewer",
    "product leadership + ux lead": "Product Leadership UX Reviewer",
    "product leadership and ux lead": "Product Leadership UX Reviewer",
    "ux-lead-reviewer": "Product Leadership UX Reviewer",
    "ux lead reviewer": "Product Leadership UX Reviewer",
    "developer": "Developer",
    "dev": "Developer",
    "senior-developer-architect": "Architect Reviewer",
    "senior developer architect": "Architect Reviewer",
    "sr-dev-architect": "Architect Reviewer",
    "architect": "Architect Reviewer",
    "architect-reviewer": "Architect Reviewer",
    "architect reviewer": "Architect Reviewer",
    "tech-lead": "Architect Reviewer",
    "senior-developer-reviewer": "Architect Reviewer",
    "senior developer reviewer": "Architect Reviewer",
    "sr-dev": "Architect Reviewer",
    "tester": "Functional Tester",
    "functional-tester": "Functional Tester",
    "functional tester": "Functional Tester",
    "ui-tester": "UI Tester",
    "ui tester": "UI Tester",
    "ux-tester": "UX Tester",
    "ux tester": "UX Tester",
}

REPORT_CONTRACTS: dict[str, dict[str, Any]] = {
    "Senior Product Manager": {
        "required": [
            "decision",
            "backlog_candidates",
            "selected_story_summary",
            "user_intent_map",
            "interaction_flow_steps",
            "keyboard_mouse_path",
            "experience_quality_bar",
            "acceptance_criteria",
            "non_goals",
            "risks",
            "context_register_updates",
        ],
        "decisions": ["ready_for_next", "ask_ceo"],
    },
    "Product Leadership UX Reviewer": {
        "required": ["decision", "review_findings", "ux_quality_risks"],
        "decisions": ["approved_for_architecture", "needs_product_revision", "ask_ceo"],
    },
    "Developer": {
        "required": [
            "decision",
            "changed_files",
            "verification",
            "self_review_findings",
            "known_risks",
            "developer_context_updates",
            "commit_plan",
        ],
        "decisions": ["ready_for_testing", "needs_product_revision", "blocked"],
    },
    "Architect Reviewer": {
        "required": [
            "decision",
            "entrypoints",
            "important_components",
            "technical_direction",
            "performance_considerations",
            "extension_points",
            "abstraction_limits",
            "risks",
            "adherence_review",
            "architecture_docs",
            "architecture_log_updates",
        ],
        "decisions": [
            "ready_for_dev",
            "story_already_implemented",
            "docs_aligned_with_code",
            "needs_docs_iteration",
            "needs_product_revision",
            "needs_dev_rework",
            "blocked",
        ],
    },
    "Functional Tester": {
        "required": [
            "result",
            "generic_test_result",
            "project_testing_skills",
            "failures",
            "failure_reason",
            "residual_risk",
            "validated_commit_scope",
        ],
        "decisions": ["pass", "fail"],
    },
    "UI Tester": {
        "required": ["result", "ui_findings", "failures", "failure_reason", "residual_risk", "validated_commit_scope"],
        "decisions": ["pass", "fail"],
    },
    "UX Tester": {
        "required": ["result", "ux_findings", "failures", "failure_reason", "residual_risk", "validated_commit_scope"],
        "decisions": ["pass", "fail"],
    },
}


ARCHITECT_STATUS_CONTRACTS: dict[str, dict[str, Any]] = {
    "architecture_design": {
        "required": [
            "decision",
            "entrypoints",
            "important_components",
            "technical_direction",
            "performance_considerations",
            "extension_points",
            "abstraction_limits",
            "risks",
            "architecture_log_updates",
        ],
        "decisions": ["ready_for_dev", "story_already_implemented", "needs_product_revision", "blocked"],
    },
    "architecture_docs_alignment": {
        "required": [
            "decision",
            "architecture_exploration",
            "entrypoints",
            "important_components",
            "technical_direction",
            "performance_considerations",
            "extension_points",
            "abstraction_limits",
            "risks",
            "adherence_review",
            "component_doc_coverage",
            "docs_generation_summary",
            "architecture_verified",
            "verified_against_commit",
            "architecture_docs",
            "architecture_log_updates",
        ],
        "decisions": [
            "docs_aligned_with_code",
            "needs_docs_iteration",
            "needs_product_revision",
            "needs_dev_rework",
            "blocked",
        ],
    },
}


ROLE_HARNESS: dict[str, dict[str, list[str]]] = {
    "Senior Product Manager": {
        "required_context": [
            "ceo_requirement_or_feature_intent",
            "project_vision_doc",
            "dated_context_register_at_.sdlc-loop/srpm-context-log.md",
            "constraints_and_urgency",
            "current_backlog_or_selected_story",
            "latest_findings_when_rework",
        ],
        "must_deliver": [
            "backlog_candidates_with_product_language_ux_behavior_requirements",
            "selected_story_summary_for_current_cycle_only",
            "user_intent_map_for_selected_story",
            "step_by_step_interaction_flows_for_selected_story",
            "keyboard_and_mouse_operation_paths",
            "experience_quality_bar_for_what_must_feel_excellent",
            "acceptance_criteria",
            "non_goals",
            "risks_and_open_questions",
            "dated_context_register_update_in_repo",
        ],
        "escalate_when": [
            "vision_doc_missing",
            "business_goals_conflict",
            "mandatory_constraint_unknown",
            "explicit_reprioritization_needed",
            "cannot_safely_reset_context_register_without_ceo_direction",
        ],
    },
    "Product Leadership UX Reviewer": {
        "required_context": [
            "project_vision_doc",
            "selected_story_packet_with_srpm_outputs",
            "srpm_context_register_at_.sdlc-loop/srpm-context-log.md",
            "constraints_and_urgency",
            "latest_product_or_test_findings_when_rework",
        ],
        "must_deliver": [
            "product_leadership_review_findings",
            "ux_behavior_quality_review_findings",
            "decision_with_clear_accept_or_rework_reason",
        ],
        "escalate_when": [
            "business_intent_conflicts_with_selected_story",
            "core_user_outcome_or_ux_behavior_requirements_are_underspecified",
            "vision_doc_conflicts_require_ceo_direction",
        ],
    },
    "Architect Reviewer": {
        "required_context": [
            "selected_story_acceptance_criteria",
            "architecture_context_log_at_.sdlc-loop/architecture-context-log.md",
            "architecture_docs_under_docs/architecture",
            "keyboard_and_data_state_requirements",
            "relevant_repo_patterns",
            "performance_constraints",
            "prepass_architect_intent_and_dev_changes_for_postpass_review",
        ],
        "must_deliver": [
            "entrypoint_map",
            "important_components_map",
            "postpass_exploration_before_doc_generation",
            "component_doc_coverage_map_for_postpass",
            "current_state_completion_assessment",
            "high_level_technical_direction_not_step_by_step",
            "abstraction_limits",
            "extension_points",
            "performance_considerations",
            "developer_adherence_review_against_architect_intent",
            "architecture_docs_created_or_updated_in_postpass_only",
            "architecture_verified_boolean_and_verified_commit_for_postpass",
            "dated_architecture_log_update_in_repo",
        ],
        "escalate_when": [
            "acceptance_not_implementable_as_written",
            "tradeoff_requires_product_decision",
            "architecture_and_code_mismatch_requires_dev_rework",
        ],
    },
    "Developer": {
        "required_context": [
            "selected_story_packet",
            "architecture_direction",
            "dated_story_scoped_developer_context_register_at_.sdlc-loop/developer-context-log.md",
            "relevant_code_paths",
            "regression_risks",
        ],
        "must_deliver": [
            "implementation_limited_to_selected_scope",
            "changed_file_summary",
            "verification_commands_and_results",
            "self_review_against_architecture_direction_before_testing",
            "known_risks_or_incomplete_parts",
            "commit_plan_per_commit_or_small_batch",
            "dated_story_scoped_developer_context_register_update_in_repo",
        ],
        "escalate_when": [
            "missing_architecture_direction",
            "scope_conflicts_with_acceptance_criteria",
            "developer_context_register_missing_or_stale",
        ],
    },
    "Functional Tester": {
        "required_context": [
            "selected_story_and_acceptance_criteria",
            "runnable_test_environment",
            "changed_files_and_dev_verification_notes",
            "all_project_testing_skills",
        ],
        "must_deliver": [
            "generic_baseline_result",
            "project_testing_skill_results",
            "exact_repro_for_each_failure",
            "likely_owner_for_each_failure",
            "validated_commit_scope",
        ],
        "escalate_when": [
            "test_environment_not_runnable",
            "required_test_data_or_setup_unavailable",
        ],
    },
    "UI Tester": {
        "required_context": [
            "running_ui_or_visual_proof",
            "selected_story_acceptance_criteria",
            "functional_test_results",
        ],
        "must_deliver": [
            "ui_consistency_and_visual_hierarchy_findings",
            "design_system_alignment_findings",
            "validated_commit_scope",
        ],
        "escalate_when": [
            "missing_ui_surfaces_or_visual_proof",
        ],
    },
    "UX Tester": {
        "required_context": [
            "running_product_surface",
            "selected_story_acceptance_criteria",
            "srpm_ux_expectations",
            "ui_test_results",
        ],
        "must_deliver": [
            "task_completion_and_usability_findings",
            "srpm_expectation_alignment_findings",
            "validated_commit_scope",
        ],
        "escalate_when": [
            "missing_ux_expectations_or_unclear_user_task_flow",
        ],
    },
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_state_defaults(state: dict[str, Any]) -> dict[str, Any]:
    state.setdefault("version", 1)
    state.setdefault("feature", "")
    state.setdefault("requirement_id", "")
    state.setdefault("ceo_command_tag", "")
    state.setdefault("run_root", "")
    state.setdefault("progress_docs", [])
    state.setdefault("loop_started_at", "")
    state.setdefault("selected_story_id", None)
    state.setdefault("stories", [])
    state.setdefault("events", [])
    return state


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return ensure_state_defaults(
            {
                "version": 1,
                "feature": "",
                "selected_story_id": None,
                "stories": [],
                "events": [],
            }
        )
    raw_state = json.loads(path.read_text(encoding="utf-8"))
    return ensure_state_defaults(raw_state)


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def get_story(state: dict[str, Any], story_id: str) -> dict[str, Any]:
    for story in state["stories"]:
        if story["id"] == story_id:
            return story
    raise SystemExit(f"story not found: {story_id}")


def next_story_id(state: dict[str, Any]) -> str:
    existing = {
        int(story["id"].split("-", 1)[1])
        for story in state["stories"]
        if story.get("id", "").startswith("story-") and story["id"].split("-", 1)[1].isdigit()
    }
    candidate = 1
    while candidate in existing:
        candidate += 1
    return f"story-{candidate:03d}"


def add_event(state: dict[str, Any], event: dict[str, Any]) -> None:
    state.setdefault("events", []).append({"at": now(), **event})


def normalize_role(value: str) -> str:
    value = value.strip()
    if value in REPORT_CONTRACTS or value in {"Developer", "Senior Product Manager"}:
        return value
    lowered = value.lower().replace("_", "-")
    return ROLE_ALIASES.get(lowered, ROLE_ALIASES.get(value.lower(), value))


def selected_story(state: dict[str, Any], story_id: str | None) -> dict[str, Any]:
    selected = state.get("selected_story_id")
    if not selected:
        raise SystemExit("no story selected; run select first")
    if story_id and story_id != selected:
        raise SystemExit(
            f"requested story {story_id} does not match selected_story_id {selected}; run select first"
        )
    return get_story(state, selected)


def active_selected_story(state: dict[str, Any]) -> dict[str, Any] | None:
    selected = state.get("selected_story_id")
    if not selected:
        return None
    story = get_story(state, selected)
    if story.get("status") in TERMINAL_STORY_STATUSES:
        return None
    return story


def enforce_single_active_story(
    state: dict[str, Any],
    target_story_id: str,
    action: str,
    *,
    force: bool = False,
) -> None:
    if force:
        return
    active = active_selected_story(state)
    if not active:
        return
    if active.get("id") == target_story_id:
        return
    raise SystemExit(
        "single-story policy violation: "
        f"cannot {action} for {target_story_id} while selected story {active['id']} "
        f"is still active ({active.get('status', '')}); finish/accept it first or pass a force flag"
    )


def repo_path(value: str) -> Path:
    return Path(value).resolve()


def discover_testing_skills(repo: Path) -> list[str]:
    return sorted(str(path.relative_to(repo)) for path in repo.glob(TESTING_SKILL_GLOB) if path.is_file())


def warn_if_tmp_artifact(path_value: str, artifact_kind: str) -> None:
    normalized = Path(path_value).as_posix()
    if normalized == "/tmp" or normalized.startswith("/tmp/"):
        print(
            "warning: avoid /tmp for SDLC artifacts by default; "
            "prefer .sdlc-loop/runs/<ceo_command_tag>/... "
            f"(received {artifact_kind}: {path_value})",
            file=sys.stderr,
        )


def ensure_canonical_vision_doc_exists(repo: Path) -> Path:
    vision_path = repo / CANONICAL_VISION_DOC
    if not vision_path.is_file():
        raise SystemExit(
            "missing required project vision doc at "
            f"{CANONICAL_VISION_DOC.as_posix()}. "
            "Create this file before running packet/run-role gates."
        )
    return vision_path


def truncate_text(value: str, max_lines: int = 200, max_chars: int = 12000) -> str:
    text = value.strip()
    if not text:
        return ""
    if len(text) > max_chars:
        text = text[: max_chars - 1] + "…"
    lines = text.splitlines()
    if len(lines) > max_lines:
        kept = lines[:max_lines]
        kept.append(f"... truncated {len(lines) - max_lines} lines")
        return "\n".join(kept)
    return text


def run_git(repo: Path, args: list[str]) -> tuple[bool, str]:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout.strip()
    if result.returncode != 0:
        error_text = result.stderr.strip() or output or f"git command failed: {' '.join(args)}"
        return False, error_text
    return True, output


def slugify(value: str, *, fallback: str = "run") -> str:
    chars: list[str] = []
    previous_dash = False
    for char in value.lower():
        if char.isalnum():
            chars.append(char)
            previous_dash = False
        elif not previous_dash:
            chars.append("-")
            previous_dash = True
    slug = "".join(chars).strip("-")
    return slug or fallback


def run_tag_for_state(state: dict[str, Any]) -> str:
    configured = str(state.get("ceo_command_tag", "")).strip()
    if configured:
        return configured
    return slugify(state.get("feature", ""), fallback="sdlc-run")


def write_text_if_missing(path: Path, content: str) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def ensure_loop_tracking_artifacts(state_path: Path, state: dict[str, Any]) -> None:
    if not str(state.get("loop_started_at", "")).strip():
        state["loop_started_at"] = now()
    if not str(state.get("requirement_id", "")).strip():
        state["requirement_id"] = f"req-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
    if not str(state.get("ceo_command_tag", "")).strip():
        feature_slug = slugify(state.get("feature", ""), fallback="feature")
        state["ceo_command_tag"] = f"{feature_slug}-{state['requirement_id']}"

    run_tag = run_tag_for_state(state)
    run_root = state_path.parent / "runs" / run_tag
    for dirname in ("packets", "reports", "handoffs", "evidence", "progress"):
        (run_root / dirname).mkdir(parents=True, exist_ok=True)

    requirement_id = state.get("requirement_id", "")
    feature = state.get("feature", "")
    started_at = state.get("loop_started_at", "")
    templates = {
        "progress/overview.md": (
            "# Loop Overview\n\n"
            f"- requirement_id: `{requirement_id}`\n"
            f"- feature: {feature}\n"
            f"- started_at: {started_at}\n"
            f"- run_tag: `{run_tag}`\n\n"
            "## Purpose\n"
            "- Describe the feature outcome and business intent.\n\n"
            "## Resume Notes\n"
            "- Add one-paragraph context so a new session can resume quickly.\n"
        ),
        "progress/current-gate.md": (
            "# Current Gate\n\n"
            "- active_story_id:\n"
            "- active_status:\n"
            "- current_owner:\n"
            "- next_owner:\n"
            "- next_action:\n"
        ),
        "progress/open-questions.md": (
            "# Open Questions\n\n"
            "Track unresolved `questions_for_user` and answers.\n\n"
            "- [ ] question:\n"
            "  - asked_at:\n"
            "  - answer:\n"
            "  - resolved_at:\n"
        ),
        "progress/session-notes.md": (
            "# Session Notes\n\n"
            "- date:\n"
            "  - what_changed:\n"
            "  - evidence_paths:\n"
            "  - blockers:\n"
        ),
        "progress/checkpoints.md": (
            "# Checkpoints\n\n"
            "- [ ] Senior PM ready_for_next\n"
            "- [ ] Product UX approved_for_architecture\n"
            "- [ ] Architect pre-pass complete\n"
            "- [ ] Developer ready_for_testing (or Architect story_already_implemented)\n"
            "- [ ] Functional/UI/UX testing passed or not_applicable\n"
            "- [ ] Architect docs_aligned_with_code\n"
        ),
    }
    progress_docs: list[str] = []
    for relative_path, content in templates.items():
        full_path = run_root / relative_path
        write_text_if_missing(full_path, content)
        progress_docs.append(full_path.as_posix())

    manifest = {
        "created_at": now(),
        "requirement_id": requirement_id,
        "feature": feature,
        "run_tag": run_tag,
        "run_root": run_root.as_posix(),
        "progress_docs": progress_docs,
    }
    manifest_path = run_root / "progress" / "run-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    state["run_root"] = run_root.as_posix()
    state["progress_docs"] = progress_docs


def update_current_gate_progress(
    state: dict[str, Any],
    story: dict[str, Any],
    role: str,
    phase: str,
    *,
    packet_path: Path | None = None,
    report_path: Path | None = None,
    elapsed_seconds: int | None = None,
    note: str = "",
) -> None:
    run_root_value = str(state.get("run_root", "")).strip()
    if not run_root_value:
        return
    current_gate_path = Path(run_root_value) / "progress" / "current-gate.md"
    current_gate_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Current Gate",
        "",
        f"- requirement_id: {state.get('requirement_id', '')}",
        f"- run_tag: {run_tag_for_state(state)}",
        f"- story_id: {story.get('id', '')}",
        f"- story_status: {story.get('status', '')}",
        f"- active_role: {normalize_role(role)}",
        f"- phase: {phase}",
        f"- updated_at: {now()}",
    ]
    if elapsed_seconds is not None:
        lines.append(f"- elapsed_seconds: {elapsed_seconds}")
    if packet_path:
        lines.append(f"- packet_path: {packet_path.as_posix()}")
    if report_path:
        lines.append(f"- report_path: {report_path.as_posix()}")
    if note:
        lines.append(f"- note: {note}")
    current_gate_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def sanitize_paths(values: list[str] | None) -> list[str]:
    if not values:
        return []
    output: list[str] = []
    seen: set[str] = set()
    for value in values:
        path = value.strip()
        if not path or path in seen:
            continue
        seen.add(path)
        output.append(path)
    return output


def current_git_branch(repo: Path) -> str:
    ok, output = run_git(repo, ["branch", "--show-current"])
    if ok and output:
        return output
    ok, output = run_git(repo, ["rev-parse", "--abbrev-ref", "HEAD"])
    return output if ok else ""


def default_role_sandbox(role: str, story_status: str) -> str:
    normalized = normalize_role(role)
    if normalized == "Developer":
        return "workspace-write"
    if normalized == "Architect Reviewer" and story_status == "architecture_docs_alignment":
        return "workspace-write"
    if normalized in {"Functional Tester", "UI Tester", "UX Tester"}:
        return "workspace-write"
    return "read-only"


def resolve_role_sandbox(role: str, story_status: str, requested: str) -> str:
    if requested != "auto":
        return requested
    return default_role_sandbox(role, story_status)


def enforce_local_write_guardrails(repo: Path, role: str, sandbox: str, *, allow_protected_branch: bool) -> None:
    if sandbox not in WRITE_CAPABLE_SANDBOXES:
        return
    branch = current_git_branch(repo)
    if branch in PROTECTED_BRANCHES and not allow_protected_branch:
        raise SystemExit(
            "refusing to run a write-capable external role on protected branch "
            f"{branch!r}. Switch/create a feature branch first, or pass --allow-protected-branch "
            "only if you intentionally want this role to write on that branch."
        )


def role_artifact_path(state: dict[str, Any], story: dict[str, Any], role: str, kind: str) -> Path:
    feature_slug = run_tag_for_state(state)
    story_id = story.get("id", "story")
    role_slug = slugify(role, fallback="role")
    return Path(".sdlc-loop") / "runs" / feature_slug / kind / story_id / f"{role_slug}-{kind[:-1]}.json"


def collect_git_context_bundle(repo: Path, changed_files: list[str], baseline_ref: str = "") -> dict[str, Any]:
    bundle: dict[str, Any] = {
        "repo": str(repo),
        "required_commands": [
            "git status --short",
            "git log --oneline -n 15",
            "git diff --name-status",
            "git diff --stat",
        ],
        "baseline_ref": baseline_ref,
        "status_short": "",
        "log_oneline_n15": "",
        "diff_name_status": "",
        "diff_stat": "",
        "story_diff_summary": "",
        "baseline_diff_summary": "",
        "baseline_diff_name_status": "",
        "head_commit": "",
        "story_commit_log_n10": "",
        "suggested_test_granularity": "commit_batch",
        "warnings": [],
    }

    ok, output = run_git(repo, ["rev-parse", "--is-inside-work-tree"])
    if not ok or output.lower() != "true":
        bundle["warnings"].append("git context unavailable: repo is not a git work tree")
        return bundle

    head_ok, head_output = run_git(repo, ["rev-parse", "--short", "HEAD"])
    status_ok, status_output = run_git(repo, ["status", "--short"])
    log_ok, log_output = run_git(repo, ["log", "--oneline", "-n", "15"])
    name_ok, name_output = run_git(repo, ["diff", "--name-status"])
    stat_ok, stat_output = run_git(repo, ["diff", "--stat"])

    if not head_ok:
        bundle["warnings"].append(f"head error: {head_output}")
    if not status_ok:
        bundle["warnings"].append(f"status error: {status_output}")
    if not log_ok:
        bundle["warnings"].append(f"log error: {log_output}")
    if not name_ok:
        bundle["warnings"].append(f"diff name-status error: {name_output}")
    if not stat_ok:
        bundle["warnings"].append(f"diff stat error: {stat_output}")

    bundle["head_commit"] = truncate_text(head_output)
    bundle["status_short"] = truncate_text(status_output)
    bundle["log_oneline_n15"] = truncate_text(log_output)
    bundle["diff_name_status"] = truncate_text(name_output)
    bundle["diff_stat"] = truncate_text(stat_output)

    story_files = [path for path in changed_files if path]
    if story_files:
        ok_story, story_output = run_git(repo, ["diff", "--stat", "--", *story_files])
        story_log_ok, story_log_output = run_git(repo, ["log", "--oneline", "-n", "10", "--", *story_files])
        if not ok_story:
            bundle["warnings"].append(f"story diff error: {story_output}")
        if not story_log_ok:
            bundle["warnings"].append(f"story log error: {story_log_output}")
        bundle["story_diff_summary"] = truncate_text(story_output)
        bundle["story_commit_log_n10"] = truncate_text(story_log_output)
        bundle["story_diff_files"] = story_files
    else:
        story_log_ok, story_log_output = run_git(repo, ["log", "--oneline", "-n", "10"])
        if not story_log_ok:
            bundle["warnings"].append(f"story log error: {story_log_output}")
        bundle["story_diff_summary"] = truncate_text(stat_output)
        bundle["story_commit_log_n10"] = truncate_text(story_log_output)
        bundle["story_diff_files"] = []

    if baseline_ref:
        baseline_name_ok, baseline_name_output = run_git(repo, ["diff", "--name-status", f"{baseline_ref}...HEAD"])
        baseline_stat_ok, baseline_stat_output = run_git(repo, ["diff", "--stat", f"{baseline_ref}...HEAD"])
        if not baseline_name_ok:
            bundle["warnings"].append(f"baseline diff name-status error: {baseline_name_output}")
        if not baseline_stat_ok:
            bundle["warnings"].append(f"baseline diff stat error: {baseline_stat_output}")
        bundle["baseline_diff_name_status"] = truncate_text(baseline_name_output)
        bundle["baseline_diff_summary"] = truncate_text(baseline_stat_output)

    commit_lines = [line for line in bundle["story_commit_log_n10"].splitlines() if line.strip()]
    if len(commit_lines) <= 3:
        bundle["suggested_test_granularity"] = "per_commit"
    else:
        bundle["suggested_test_granularity"] = "commit_batch"

    return bundle


def build_role_git_context(bundle: dict[str, Any], role: str) -> dict[str, Any]:
    normalized = normalize_role(role)
    base = {
        "repo": bundle.get("repo", ""),
        "head_commit": bundle.get("head_commit", ""),
        "baseline_ref": bundle.get("baseline_ref", ""),
        "baseline_diff_name_status": bundle.get("baseline_diff_name_status", ""),
        "baseline_diff_summary": bundle.get("baseline_diff_summary", ""),
        "status_short": bundle.get("status_short", ""),
        "log_oneline_n15": bundle.get("log_oneline_n15", ""),
        "diff_name_status": bundle.get("diff_name_status", ""),
        "warnings": bundle.get("warnings", []),
    }
    if normalized == "Senior Product Manager":
        return base
    enriched = {
        **base,
        "diff_stat": bundle.get("diff_stat", ""),
        "story_diff_summary": bundle.get("story_diff_summary", ""),
        "story_diff_files": bundle.get("story_diff_files", []),
        "story_commit_log_n10": bundle.get("story_commit_log_n10", ""),
        "suggested_test_granularity": bundle.get("suggested_test_granularity", "commit_batch"),
    }
    return enriched


def role_for_story(story: dict[str, Any], owner: str | None) -> str:
    if owner:
        return normalize_role(owner)
    return OWNER_BY_STATUS.get(story.get("status", ""), "Senior Product Manager")


def report_contract(role: str, story_status: str | None = None) -> dict[str, Any]:
    normalized = normalize_role(role)
    if normalized not in REPORT_CONTRACTS:
        raise SystemExit(f"no structured report contract for role: {role}")
    if normalized == "Architect Reviewer" and story_status in ARCHITECT_STATUS_CONTRACTS:
        return ARCHITECT_STATUS_CONTRACTS[story_status]
    return REPORT_CONTRACTS[normalized]


def role_prompt(role: str, story: dict[str, Any], testing_skills: list[str]) -> str:
    normalized = normalize_role(role)
    if normalized == "Senior Product Manager":
        return (
            "You are the Senior Product Manager acting as PM + senior behavior designer. Use the CEO "
            "requirement and the canonical project vision doc at docs/product-vision.md to shape product-language user stories with explicit "
            "UX behavior requirements. Maintain a dated context register at .sdlc-loop/srpm-context-log.md "
            "and update it every pass. If it is stale or contradictory, reset it yourself and record the "
            "reason/date. If the vision doc is missing or you cannot safely reset context without business "
            "direction, return ask_ceo instead of guessing. You own story sequencing after initial "
            "requirement intake: do not repeatedly ask CEO/user to choose stories unless a hard blocker "
            "requires escalation. In one gate, produce backlog_candidates for this feature cycle and finalize "
            "the currently selected story only before architecture begins. For the selected story, think like "
            "a senior interaction designer: identify the user's real-world intent, then write concrete user "
            "scenarios and step-by-step interaction flows that include what the user clicks, types, tabs to, "
            "confirms, cancels, or recovers from, and what the system visibly changes after each step. Include "
            "both pointer and keyboard paths whenever the surface is interactive. Define the experience quality "
            "bar: what must feel effortless, fast, trustworthy, or unusually good, not merely functional. "
            "Acceptance criteria must be grounded in those flows. Reject vague scope, product concepts the user "
            "must learn, generic dashboard behavior, thin CRUD stories, and feature creep. On rework, reconcile "
            "latest handoff findings first and reflect resolved vs unresolved items in risks/backlog candidates/"
            "selected story summary. If you return ask_ceo, include a "
            "non-empty questions_for_user array with concrete questions. Use internal sequence: understand, plan, evaluate, self-critique, "
            "finalize. Return strict JSON matching the output_schema."
        )
    if normalized == "Product Leadership UX Reviewer":
        return (
            "You are the Product Leadership UX Reviewer. Review the Senior Product Manager output as a "
            "combined product leader + UX behavior lead. Validate that the selected story is coherent, "
            "sequencing is sound, acceptance criteria are testable, non-goals are explicit, and UX behavior "
            "requirements protect a high-quality user outcome. Reject PM output that lacks user intent mapping, "
            "step-by-step interaction flows, mouse/keyboard operation paths, recovery/cancel behavior for "
            "interactive work, or a concrete experience quality bar. Do not rewrite the whole plan unless needed; "
            "return targeted findings with clear approval or rework reasons. On rework, verify whether prior "
            "review findings were actually resolved before adding new findings. If you return ask_ceo, include "
            "a non-empty questions_for_user array with concrete questions. Use internal sequence: "
            "understand, plan, evaluate, self-critique, finalize. Return strict JSON matching the output_schema."
        )
    if normalized == "Developer":
        return (
            "You are the Developer. Implement only the selected story using the existing codebase "
            "patterns. Preserve app-wide keyboard behavior. Maintain a dated developer context register "
            "at .sdlc-loop/developer-context-log.md with story-scoped entries keyed by selected story id; "
            "do not mix unrelated stories in one entry. Update it each pass with what changed, what was "
            "verified, and known risks for this story only. Include a commit_plan using per-commit or commit-batch checkpoints "
            "based on git_context_for_role.suggested_test_granularity. Perform a quick self-review against "
            "architecture direction before handing off to testing. On rework, resolve prior failures first "
            "and show resolved vs unresolved items in self_review_findings/known_risks. If you return blocked, "
            "include a non-empty questions_for_user array with missing details. Use internal sequence: "
            "understand, plan, implement, self-critique, finalize. Return strict JSON matching the output_schema."
        )
    if normalized == "Architect Reviewer":
        if story.get("status") == "architecture_docs_alignment":
            return (
                "You are the Architect Reviewer running the post-testing architecture documentation alignment pass. "
                "Run this as two mandatory phases. Phase 1 is exploration/verification: inspect final implemented "
                "code, current HEAD commit, git context, recent commits, entrypoints, and independent/important "
                "components before changing docs. Phase 2 is documentation generation/alignment: create or update "
                "architecture docs under docs/architecture so every important component from Phase 1 has explicit "
                "documentation coverage, either in its own doc or a named section in a broader doc. This pass is "
                "documentation-only: do not change product code. After docs are written, read them back and compare "
                "against the Phase 1 component map. Return needs_docs_iteration when any important component lacks "
                "coverage, any doc/code mismatch remains, or another architect pass is required. Return "
                "docs_aligned_with_code only when architecture_verified is true and verified_against_commit is the "
                "current HEAD commit used for verification. Review whether Developer changes followed pre-pass "
                "architect intent and report adherence gaps. Update .sdlc-loop/architecture-context-log.md with a "
                "dated entry including the verified commit. If docs do not exist, create thorough architecture docs "
                "now under docs/architecture (not root architecture.md), then run at least one validation pass. "
                "All array fields must contain strings only. In architecture_docs, return bare repo-relative "
                "paths such as docs/architecture/README.md, not prose sentences. In component_doc_coverage, use "
                "strings like 'ComponentName -> docs/architecture/component.md#section: covered boundaries and flow'. "
                "On rework, reconcile prior architecture findings first and keep unresolved gaps explicit. "
                "If you return blocked, include a non-empty questions_for_user array with missing details. "
                "Use internal sequence: understand, map, compare, self-critique, finalize. Return strict JSON "
                "matching the output_schema."
            )
        return (
            "You are the Architect Reviewer running the pre-implementation pass. Set technical "
            "direction before code is written, identify entrypoints and independent/important components, "
            "and provide high-level guardrails/refactor strategy for a capable Developer. Do NOT modify "
            "docs/architecture/* in this pre-pass. Avoid point-by-point coding instructions; give intent, "
            "boundaries, constraints, and quality bars. Optimize for performance, simple extensibility, and "
            "local codebase fit. Hate unnecessary abstractions: allow an abstraction only when it removes "
            "real complexity, protects a repeated boundary, or is already a local pattern. First assess whether "
            "the selected story appears already implemented in the current repository state (code + git context). "
            "If it is already implemented, return story_already_implemented with concise evidence so the workflow "
            "can move directly to architecture_docs_alignment. On rework, start "
            "from prior architecture/product findings and explicitly call out unresolved blockers. Use internal "
            "sequence: understand, plan, evaluate, self-critique, finalize. If you return blocked, include a "
            "non-empty questions_for_user array with missing details. Return strict JSON matching the "
            "output_schema."
        )
    if normalized == "Functional Tester":
        skills = ", ".join(testing_skills) if testing_skills else "none found"
        return (
            "You are the Functional Tester. First run the generic test baseline: "
            "changed behavior works, adjacent workflows do not regress, error/loading/empty/recovery "
            "states are coherent, app-wide keyboard behavior remains predictable, and mutated data "
            "appears in the expected source of truth. Then read and apply every project testing skill "
            f"listed here: {skills}. Validate and report validated_commit_scope from git_context_for_role "
            "using per-commit or commit-batch strategy. On rework, retest prior failing repro steps first. "
            "On fail, provide failure_reason and likely owner. "
            "Testing failures route to Developer rework; include enough repro evidence for Developer to fix "
            "without asking the user unless the team is genuinely blocked. Return strict JSON matching "
            "the output_schema."
        )
    if normalized == "UI Tester":
        return (
            "You are the UI Tester. Validate layout consistency, visual hierarchy, spacing, feedback "
            "states, and design-system alignment for changed surfaces. Validate and report "
            "validated_commit_scope from git_context_for_role. For non-UI stories, set gate_applicability "
            "to not_applicable with a short reason and return pass. On rework, retest prior UI failures first "
            "and mark resolved vs unresolved findings. On fail, provide failure_reason and "
            "likely owner. UI failures route to Developer rework; include exact visual/focus/interaction evidence. "
            "Return strict JSON matching "
            "the output_schema."
        )
    if normalized == "UX Tester":
        return (
            "You are the UX Tester. Validate usability and task completion quality for a busy user, and "
            "ensure Senior Product Manager UX expectations are met. Validate and report "
            "validated_commit_scope from git_context_for_role. For non-UX-impact stories, set "
            "gate_applicability to not_applicable with a short reason and return pass. On rework, retest "
            "prior UX failures first and mark resolved vs unresolved findings. On fail, provide "
            "failure_reason and likely owner. UX failures route to Developer rework; include exact task and "
            "expectation evidence. "
            "Return strict JSON matching the output_schema."
        )
    return (
        f"You are {normalized}. Complete the assigned SDLC gate for the selected story and return "
        "strict JSON matching the output_schema."
    )


def output_schema(role: str, story_status: str | None = None) -> dict[str, Any]:
    normalized = normalize_role(role)
    contract = report_contract(normalized, story_status)
    properties: dict[str, Any] = {}
    for key in contract["required"]:
        if key in {
            "acceptance_criteria",
            "abstraction_limits",
            "adherence_review",
            "architecture_exploration",
            "architecture_docs",
            "architecture_log_updates",
            "changed_files",
            "component_doc_coverage",
            "commit_plan",
            "context_register_updates",
            "developer_context_updates",
            "backlog_candidates",
            "docs_generation_summary",
            "entrypoints",
            "experience_quality_bar",
            "failures",
            "findings",
            "important_components",
            "interaction_flow_steps",
            "keyboard_mouse_path",
            "known_risks",
            "non_goals",
            "performance_considerations",
            "project_testing_skills",
            "review_findings",
            "risks",
            "self_review_findings",
            "selected_story_summary",
            "story_updates",
            "technical_direction",
            "extension_points",
            "ui_findings",
            "user_intent_map",
            "ux_quality_risks",
            "ux_findings",
            "validated_commit_scope",
            "verification",
        }:
            properties[key] = {"type": "array", "items": {"type": "string"}}
        elif key == "architecture_verified":
            properties[key] = {"type": "boolean"}
        elif key in {"decision", "result"}:
            properties[key] = {"type": "string", "enum": contract["decisions"]}
        else:
            properties[key] = {"type": "string"}
    if normalized in {"Functional Tester", "UI Tester", "UX Tester"}:
        properties["gate_applicability"] = {
            "type": "string",
            "enum": ["applicable", "not_applicable"],
        }
    properties["questions_for_user"] = {"type": "array", "items": {"type": "string"}}
    required = list(properties.keys())
    return {
        "type": "object",
        "additionalProperties": False,
        "required": required,
        "properties": properties,
    }


def role_harness(role: str, testing_skills: list[str], story_status: str | None = None) -> dict[str, Any]:
    normalized = normalize_role(role)
    base = ROLE_HARNESS.get(
        normalized,
        {
            "required_context": ["selected_story_packet"],
            "must_deliver": ["decision_report_matching_output_schema"],
            "escalate_when": ["required_context_missing"],
        },
    )
    harness = {
        "required_context": list(base["required_context"]),
        "must_deliver": list(base["must_deliver"]),
        "escalate_when": list(base["escalate_when"]),
    }
    for context_item in reversed(SHARED_REQUIRED_CONTEXT):
        if context_item not in harness["required_context"]:
            harness["required_context"].insert(0, context_item)
    if normalized == "Functional Tester":
        harness["project_testing_skills"] = testing_skills
    contract = report_contract(normalized, story_status)
    if contract:
        harness["decision_enum"] = contract.get("decisions", [])
    return harness


def build_packet(
    *,
    state: dict[str, Any],
    story: dict[str, Any],
    role: str,
    repo: Path,
    changed_files: list[str],
    evidence: list[str],
) -> dict[str, Any]:
    vision_doc = ensure_canonical_vision_doc_exists(repo)
    testing_skills = discover_testing_skills(repo) if normalize_role(role) == "Functional Tester" else []
    changed_files_for_packet = sanitize_paths(changed_files)
    baseline_ref = ""
    git_context_bundle = collect_git_context_bundle(repo, changed_files_for_packet, baseline_ref)
    git_context_for_role = build_role_git_context(git_context_bundle, role)
    prompt = role_prompt(role, story, testing_skills)
    packet = {
        "packet_version": 1,
        "created_at": now(),
        "feature": state.get("feature", ""),
        "requirement_id": state.get("requirement_id", ""),
        "ceo_command_tag": run_tag_for_state(state),
        "run_root": state.get("run_root", ""),
        "progress_docs": state.get("progress_docs", []),
        "story": {
            "id": story["id"],
            "title": story["title"],
            "status": story["status"],
            "criteria": story.get("criteria", []),
            "non_goals": story.get("non_goals", []),
            "risks": story.get("risks", []),
            "notes": story.get("notes", []),
            "handoffs": story.get("handoffs", [])[-5:],
        },
        "role": normalize_role(role),
        "repo": str(repo),
        "project_vision_doc_path": str(vision_doc.relative_to(repo)),
        "changed_files": changed_files_for_packet,
        "evidence": evidence,
        "git_context_audit": {
            "head_commit": git_context_bundle.get("head_commit", ""),
            "warnings": git_context_bundle.get("warnings", []),
        },
        "git_context_for_role": git_context_for_role,
        "project_testing_skills": testing_skills,
        "role_harness": role_harness(role, testing_skills, story.get("status", "")),
        "output_schema": output_schema(role, story.get("status", "")),
        "local_only_guardrails": LOCAL_ONLY_GUARDRAILS,
        "prompt": prompt,
        "subagent_request": {
            "role": normalize_role(role),
            "message": (
                f"{prompt}\n\n"
                "Use shared vision doc, story packet, role_harness, git_context_for_role, changed files, "
                "evidence, and required project testing skills. "
                "Return only JSON matching output_schema."
            ),
        },
        "external_codex_request": {
            "role": normalize_role(role),
            "approval_policy": "never",
            "default_sandbox": default_role_sandbox(role, story.get("status", "")),
            "guardrails": LOCAL_ONLY_GUARDRAILS,
        },
    }
    return packet


def external_role_prompt(packet: dict[str, Any]) -> str:
    return (
        "You are an external Codex role agent running one SDLC gate.\n\n"
        "Hard execution guardrails:\n"
        + "\n".join(f"- {guardrail}" for guardrail in LOCAL_ONLY_GUARDRAILS)
        + "\n\n"
        "Hard output rules:\n"
        "- Return exactly one JSON object and nothing else.\n"
        "- The JSON object must match packet.output_schema.\n"
        "- Every array field must be an array of strings (not nested objects).\n"
        "- Include every field listed in packet.output_schema.required.\n"
        "- Use questions_for_user: [] unless decision is ask_ceo or blocked.\n"
        "- For tester roles, use gate_applicability: applicable unless the gate is not applicable.\n"
        "- If decision is ask_ceo or blocked, include a non-empty questions_for_user array.\n"
        "- If you cannot safely complete the role because of a guardrail or missing context, return the closest blocking/failing decision allowed by packet.output_schema.\n"
        "- Do not include Markdown fences.\n\n"
        "# SDLC role packet\n"
        f"{json.dumps(packet, indent=2, sort_keys=True)}"
    )


def run_external_codex_role(
    *,
    packet: dict[str, Any],
    repo: Path,
    report_path: Path,
    codex_bin: str,
    sandbox: str,
    model: str | None,
    search: bool,
    stream: bool,
    status_interval_sec: int,
) -> subprocess.CompletedProcess[str]:
    schema_handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    with schema_handle:
        json.dump(packet["output_schema"], schema_handle)
    schema_path = Path(schema_handle.name)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    prompt = external_role_prompt(packet)
    cmd = [codex_bin, "--ask-for-approval", "never"]
    if search:
        cmd.append("--search")
    if model:
        cmd.extend(["--model", model])
    cmd.extend(
        [
            "exec",
            "--ephemeral",
            "-C",
            str(repo),
            "-s",
            sandbox,
            "--output-schema",
            str(schema_path),
            "--output-last-message",
            str(report_path),
        ]
    )
    if stream:
        cmd.append("--json")
    cmd.append("-")
    start = monotonic()
    interval = max(5, status_interval_sec)
    process: subprocess.Popen[str] | None = None
    try:
        process = subprocess.Popen(
            cmd,
            cwd=repo,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        stdout = ""
        stderr = ""
        send_prompt = True
        while True:
            try:
                if send_prompt:
                    stdout, stderr = process.communicate(input=prompt, timeout=interval)
                    send_prompt = False
                else:
                    stdout, stderr = process.communicate(timeout=interval)
                break
            except subprocess.TimeoutExpired:
                send_prompt = False
                elapsed = int(monotonic() - start)
                print(
                    "status: external role still running "
                    f"({elapsed}s elapsed, report target: {report_path})",
                    flush=True,
                )
        elapsed_total = int(monotonic() - start)
        print(
            "status: external role finished "
            f"(exit_code={process.returncode}, elapsed={elapsed_total}s)",
            flush=True,
        )
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=process.returncode,
            stdout=stdout or "",
            stderr=stderr or "",
        )
    except BaseException:
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
        raise
    finally:
        schema_path.unlink(missing_ok=True)


def load_report(path: str) -> dict[str, Any]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"report is not valid JSON: {exc}") from exc


def architecture_doc_paths_from_report(report: dict[str, Any]) -> list[str]:
    values = report.get("architecture_docs", []) or []
    output: list[str] = []
    for item in values:
        if isinstance(item, str):
            candidate = item.strip()
            if candidate:
                output.append(candidate)
            continue
        if isinstance(item, dict):
            for key in ("path", "file", "doc", "doc_path"):
                value = item.get(key)
                if isinstance(value, str) and value.strip():
                    output.append(value.strip())
                    break
    return output


def validate_report(
    role: str,
    report: dict[str, Any],
    story_status: str | None = None,
    *,
    repo: Path | None = None,
) -> list[str]:
    normalized = normalize_role(role)
    contract = report_contract(normalized, story_status)
    schema = output_schema(normalized, story_status)
    errors: list[str] = []
    for key in schema["required"]:
        if key not in report:
            errors.append(f"missing required field: {key}")
    for key, spec in schema["properties"].items():
        if key not in report:
            continue
        expected_type = spec.get("type")
        value = report[key]
        if expected_type == "array" and not isinstance(value, list):
            errors.append(f"invalid type for {key}: expected array")
        if expected_type == "string" and not isinstance(value, str):
            errors.append(f"invalid type for {key}: expected string")
        if expected_type == "boolean" and not isinstance(value, bool):
            errors.append(f"invalid type for {key}: expected boolean")
    decision_key = None
    for key in ("decision", "result"):
        if key in report:
            decision_key = key
            break
    if decision_key:
        value = report.get(decision_key)
        if value not in contract["decisions"]:
            errors.append(
                f"invalid {decision_key}: {value!r}; expected one of {', '.join(contract['decisions'])}"
            )
    if normalized == "Senior Product Manager" and report.get("decision") == "ready_for_next":
        if not report.get("backlog_candidates"):
            errors.append("Senior Product Manager ready_for_next requires non-empty backlog_candidates")
        if not report.get("selected_story_summary"):
            errors.append("Senior Product Manager ready_for_next requires selected_story_summary")
        if not report.get("user_intent_map"):
            errors.append("Senior Product Manager ready_for_next requires user_intent_map")
        if not report.get("interaction_flow_steps"):
            errors.append("Senior Product Manager ready_for_next requires interaction_flow_steps")
        if not report.get("keyboard_mouse_path"):
            errors.append("Senior Product Manager ready_for_next requires keyboard_mouse_path")
        if not report.get("experience_quality_bar"):
            errors.append("Senior Product Manager ready_for_next requires experience_quality_bar")
        if not report.get("acceptance_criteria"):
            errors.append("Senior Product Manager ready_for_next requires acceptance_criteria")
    if report.get("decision") in {"ask_ceo", "blocked"}:
        questions = report.get("questions_for_user", [])
        if not isinstance(questions, list) or not any(str(item).strip() for item in questions):
            errors.append("decision ask_ceo/blocked requires non-empty questions_for_user array")
    if normalized == "Architect Reviewer" and story_status == "architecture_docs_alignment":
        decision = report.get("decision")
        architecture_doc_paths = architecture_doc_paths_from_report(report)
        if decision in {"docs_aligned_with_code", "needs_docs_iteration"} and not architecture_doc_paths:
            errors.append(
                "Architect Reviewer architecture_docs_alignment requires architecture_docs paths "
                "under docs/architecture/"
            )
        for doc_path in architecture_doc_paths:
            normalized_path = doc_path.lstrip("./")
            if not normalized_path.startswith(f"{ARCHITECTURE_DOCS_DIR.as_posix()}/"):
                errors.append(
                    "architecture_docs entries must be under docs/architecture/: "
                    f"{doc_path}"
                )
        if decision == "docs_aligned_with_code":
            if report.get("architecture_verified") is not True:
                errors.append("docs_aligned_with_code requires architecture_verified=true")
            verified_commit = str(report.get("verified_against_commit", "")).strip()
            if not verified_commit:
                errors.append("docs_aligned_with_code requires non-empty verified_against_commit")
            if not report.get("architecture_exploration"):
                errors.append("docs_aligned_with_code requires non-empty architecture_exploration")
            if not report.get("docs_generation_summary"):
                errors.append("docs_aligned_with_code requires non-empty docs_generation_summary")
            component_coverage = report.get("component_doc_coverage", [])
            if not component_coverage:
                errors.append("docs_aligned_with_code requires non-empty component_doc_coverage")
            important_components = report.get("important_components", [])
            if isinstance(component_coverage, list) and isinstance(important_components, list):
                if len(component_coverage) < len(important_components):
                    errors.append(
                        "docs_aligned_with_code requires component_doc_coverage for every "
                        "important_components entry"
                    )
        if decision == "docs_aligned_with_code" and repo:
            ok_head, head_commit = run_git(repo, ["rev-parse", "HEAD"])
            verified_commit = str(report.get("verified_against_commit", "")).strip()
            if ok_head and verified_commit:
                if not (head_commit.startswith(verified_commit) or verified_commit.startswith(head_commit)):
                    errors.append(
                        "verified_against_commit does not match current HEAD: "
                        f"{verified_commit} != {head_commit}"
                    )
            if not any(path.is_file() for path in (repo / ARCHITECTURE_DOCS_DIR).glob("**/*.md")):
                errors.append(
                    "docs_aligned_with_code requires at least one markdown architecture doc under "
                    "docs/architecture/"
                )
            for doc_path in architecture_doc_paths:
                normalized_path = doc_path.lstrip("./")
                if normalized_path.startswith(f"{ARCHITECTURE_DOCS_DIR.as_posix()}/"):
                    if not (repo / normalized_path).is_file():
                        errors.append(f"architecture doc path does not exist: {doc_path}")
    return errors


def is_not_applicable(report: dict[str, Any]) -> bool:
    value = str(report.get("gate_applicability", "")).strip().lower()
    return value in {"not_applicable", "na", "n/a"}


def next_status_from_report(role: str, report: dict[str, Any], current_status: str) -> str:
    normalized = normalize_role(role)
    if normalized == "Senior Product Manager":
        decision = report["decision"]
        if decision == "ready_for_next":
            return "product_ux_review"
        return "blocked"
    if normalized == "Product Leadership UX Reviewer":
        decision = report["decision"]
        if decision == "approved_for_architecture":
            return "architecture_design"
        if decision == "needs_product_revision":
            return "needs_product_revision"
        return "blocked"
    if normalized == "Developer":
        decision = report["decision"]
        if decision == "ready_for_testing":
            return "testing"
        if decision == "needs_product_revision":
            return "needs_product_revision"
        return "blocked"
    if normalized == "Architect Reviewer":
        decision = report["decision"]
        if current_status == "architecture_design":
            if decision == "ready_for_dev":
                return "in_dev"
            if decision == "story_already_implemented":
                return "architecture_docs_alignment"
            if decision == "needs_product_revision":
                return "needs_product_revision"
            return "blocked"
        if current_status == "architecture_docs_alignment":
            if decision == "docs_aligned_with_code":
                return "accepted"
            if decision == "needs_docs_iteration":
                return "architecture_docs_alignment"
            if decision == "needs_dev_rework":
                return "needs_dev_rework"
            if decision == "needs_product_revision":
                return "needs_product_revision"
            return "blocked"
        return "blocked"
    if normalized == "Functional Tester":
        if is_not_applicable(report):
            return "ui_testing"
        if report["result"] == "pass":
            return "ui_testing"
        return "needs_dev_rework"
    if normalized == "UI Tester":
        if is_not_applicable(report):
            return "ux_testing"
        return "ux_testing" if report["result"] == "pass" else "needs_dev_rework"
    if normalized == "UX Tester":
        if is_not_applicable(report):
            return "architecture_docs_alignment"
        return "architecture_docs_alignment" if report["result"] == "pass" else "needs_dev_rework"
    raise SystemExit(f"cannot advance from role: {role}")


def cmd_init(args: argparse.Namespace) -> None:
    path = Path(args.state)
    state = load_state(path)
    state["loop_started_at"] = now()
    state["feature"] = args.feature
    feature_slug = slugify(args.feature, fallback="feature")
    state["requirement_id"] = f"req-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
    state["ceo_command_tag"] = f"{feature_slug}-{state['requirement_id']}"
    ensure_loop_tracking_artifacts(path, state)
    add_event(
        state,
        {
            "type": "init",
            "feature": args.feature,
            "requirement_id": state["requirement_id"],
            "ceo_command_tag": state["ceo_command_tag"],
            "run_root": state["run_root"],
        },
    )
    save_state(path, state)
    print(f"initialized sdlc loop: {args.feature}")
    print(f"requirement_id: {state['requirement_id']}")
    print(f"run_root: {state['run_root']}")
    print("progress_docs:")
    for doc_path in state.get("progress_docs", []):
        print(f"- {doc_path}")


def cmd_add_story(args: argparse.Namespace) -> None:
    path = Path(args.state)
    state = load_state(path)
    story_id = args.id or next_story_id(state)
    if any(story["id"] == story_id for story in state["stories"]):
        raise SystemExit(f"story already exists: {story_id}")
    story = {
        "id": story_id,
        "title": args.title,
        "status": "backlog",
        "criteria": args.criteria or [],
        "non_goals": args.non_goal or [],
        "risks": args.risk or [],
        "handoffs": [],
        "notes": [],
        "created_at": now(),
        "updated_at": now(),
    }
    state["stories"].append(story)
    add_event(state, {"type": "add_story", "story_id": story_id, "title": args.title})
    save_state(path, state)
    print(f"added {story_id}: {args.title}")


def cmd_select(args: argparse.Namespace) -> None:
    path = Path(args.state)
    state = load_state(path)
    current_selected_id = state.get("selected_story_id")
    if current_selected_id and current_selected_id != args.id:
        current_selected_story = get_story(state, current_selected_id)
        if current_selected_story.get("status") not in TERMINAL_STORY_STATUSES and not args.force_switch:
            raise SystemExit(
                "cannot select a new story while current selected story is active; "
                f"selected={current_selected_id} status={current_selected_story.get('status', '')}. "
                "Finish/accept it first or pass --force-switch."
            )
    story = get_story(state, args.id)
    state["selected_story_id"] = args.id
    story["status"] = "selected"
    story["updated_at"] = now()
    add_event(state, {"type": "select", "story_id": args.id})
    save_state(path, state)
    print(f"selected {args.id}: {story['title']}")


def cmd_status(args: argparse.Namespace) -> None:
    if args.status not in STATUSES:
        raise SystemExit(f"invalid status: {args.status}")
    path = Path(args.state)
    state = load_state(path)
    if args.status == "selected" and not args.force_manual:
        raise SystemExit("use the select command to set selected story (or pass --force-manual)")
    enforce_single_active_story(state, args.id, "set status", force=args.force_manual)
    story = get_story(state, args.id)
    story["status"] = args.status
    if args.status == "selected":
        state["selected_story_id"] = args.id
    story["updated_at"] = now()
    if args.owner or args.note:
        story.setdefault("notes", []).append(
            {"at": now(), "owner": args.owner or "", "note": args.note or ""}
        )
    add_event(
        state,
        {
            "type": "status",
            "story_id": args.id,
            "status": args.status,
            "owner": args.owner or "",
        },
    )
    save_state(path, state)
    print(f"{args.id} -> {args.status}")


def cmd_handoff(args: argparse.Namespace) -> None:
    if args.status and args.status not in STATUSES:
        raise SystemExit(f"invalid status: {args.status}")
    path = Path(args.state)
    state = load_state(path)
    if args.status:
        enforce_single_active_story(state, args.id, "record handoff status change", force=args.force_manual)
    story = get_story(state, args.id)
    handoff = {
        "at": now(),
        "from": args.from_role,
        "to": args.to_role,
        "decision": args.decision,
        "findings": args.finding or [],
        "evidence": args.evidence or [],
        "next_action": args.next_action or "",
    }
    story.setdefault("handoffs", []).append(handoff)
    if args.status:
        story["status"] = args.status
        if args.status == "selected":
            state["selected_story_id"] = args.id
    story["updated_at"] = now()
    add_event(state, {"type": "handoff", "story_id": args.id, "status": args.status or "", **handoff})
    save_state(path, state)
    status_suffix = f", status -> {args.status}" if args.status else ""
    print(f"handoff {args.id}: {args.from_role} -> {args.to_role} ({args.decision}{status_suffix})")


def cmd_show(args: argparse.Namespace) -> None:
    state = load_state(Path(args.state))
    print(json.dumps(state, indent=2, sort_keys=True))


def cmd_next(args: argparse.Namespace) -> None:
    state = load_state(Path(args.state))
    selected = state.get("selected_story_id")
    if not selected:
        print("next: Senior PM should select or ask the user to select one story.")
        return
    story = get_story(state, selected)
    status = story["status"]
    print(f"next: {OWNER_BY_STATUS.get(status, 'Senior Product Manager')} for {selected} ({status})")


def cmd_discover_testing_skills(args: argparse.Namespace) -> None:
    repo = repo_path(args.repo)
    skills = discover_testing_skills(repo)
    if args.json:
        print(json.dumps({"repo": str(repo), "testing_skills": skills}, indent=2, sort_keys=True))
        return
    for skill in skills:
        print(skill)


def cmd_packet(args: argparse.Namespace) -> None:
    state_path = Path(args.state)
    state = load_state(state_path)
    ensure_loop_tracking_artifacts(state_path, state)
    save_state(state_path, state)
    story = selected_story(state, args.id)
    repo = repo_path(args.repo)
    role = role_for_story(story, args.owner)
    packet = build_packet(
        state=state,
        story=story,
        role=role,
        repo=repo,
        changed_files=args.changed_file or [],
        evidence=args.evidence or [],
    )
    if args.output:
        warn_if_tmp_artifact(args.output, "packet output path")
        Path(args.output).write_text(json.dumps(packet, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote packet: {args.output}")
        return
    print(json.dumps(packet, indent=2, sort_keys=True))


def cmd_run_role(args: argparse.Namespace) -> None:
    state_path = Path(args.state)
    state = load_state(state_path)
    ensure_loop_tracking_artifacts(state_path, state)
    save_state(state_path, state)
    story = selected_story(state, args.id)
    repo = repo_path(args.repo)
    role = role_for_story(story, args.owner)
    sandbox = resolve_role_sandbox(role, story.get("status", ""), args.sandbox)
    enforce_local_write_guardrails(
        repo,
        role,
        sandbox,
        allow_protected_branch=args.allow_protected_branch,
    )
    packet = build_packet(
        state=state,
        story=story,
        role=role,
        repo=repo,
        changed_files=args.changed_file or [],
        evidence=args.evidence or [],
    )
    packet_path = Path(args.output_packet) if args.output_packet else role_artifact_path(state, story, role, "packets")
    report_path = Path(args.output_report) if args.output_report else role_artifact_path(state, story, role, "reports")
    warn_if_tmp_artifact(str(packet_path), "packet output path")
    warn_if_tmp_artifact(str(report_path), "report output path")
    packet_path.parent.mkdir(parents=True, exist_ok=True)
    packet_path.write_text(json.dumps(packet, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(f"running external role: {normalize_role(role)}")
    print(f"repo: {repo}")
    print(f"sandbox: {sandbox}")
    print(f"packet: {packet_path}")
    print(f"report: {report_path}")
    update_current_gate_progress(
        state,
        story,
        role,
        "external_role_running",
        packet_path=packet_path,
        report_path=report_path,
        note="Launched external role process and waiting for report.",
    )
    run_started = monotonic()
    try:
        result = run_external_codex_role(
            packet=packet,
            repo=repo,
            report_path=report_path,
            codex_bin=args.codex_bin,
            sandbox=sandbox,
            model=args.model,
            search=args.search,
            stream=args.stream,
            status_interval_sec=args.status_interval_sec,
        )
    except Exception as exc:
        run_elapsed = int(monotonic() - run_started)
        update_current_gate_progress(
            state,
            story,
            role,
            "external_role_runtime_error",
            packet_path=packet_path,
            report_path=report_path,
            elapsed_seconds=run_elapsed,
            note=f"{type(exc).__name__}: {exc}",
        )
        raise SystemExit(f"external Codex role runtime error: {type(exc).__name__}: {exc}")
    run_elapsed = int(monotonic() - run_started)
    if result.stdout:
        print(result.stdout.rstrip())
    if result.stderr:
        print(result.stderr.rstrip(), file=sys.stderr)
    if result.returncode != 0:
        update_current_gate_progress(
            state,
            story,
            role,
            "external_role_failed",
            packet_path=packet_path,
            report_path=report_path,
            elapsed_seconds=run_elapsed,
            note=f"External role exited with code {result.returncode}.",
        )
        raise SystemExit(f"external Codex role failed with exit code {result.returncode}")
    if not report_path.exists():
        update_current_gate_progress(
            state,
            story,
            role,
            "external_role_missing_report",
            packet_path=packet_path,
            report_path=report_path,
            elapsed_seconds=run_elapsed,
            note="External role exited without writing the report file.",
        )
        raise SystemExit(f"external Codex role did not write report: {report_path}")

    report = load_report(str(report_path))
    errors = validate_report(role, report, story.get("status", ""), repo=repo)
    if errors:
        for error in errors:
            print(f"invalid: {error}")
        update_current_gate_progress(
            state,
            story,
            role,
            "external_role_report_invalid",
            packet_path=packet_path,
            report_path=report_path,
            elapsed_seconds=run_elapsed,
            note="External role returned a report that failed schema/contract validation.",
        )
        raise SystemExit(2)
    print(f"report valid for {normalize_role(role)}")
    update_current_gate_progress(
        state,
        story,
        role,
        "external_role_report_valid",
        packet_path=packet_path,
        report_path=report_path,
        elapsed_seconds=run_elapsed,
        note="External role report validated successfully.",
    )
    if args.advance:
        advance_story_from_report(
            state_path=state_path,
            state=state,
            story=story,
            role=normalize_role(role),
            report=report,
            evidence=args.evidence or [],
            next_action=args.next_action or "",
        )


def cmd_validate_report(args: argparse.Namespace) -> None:
    warn_if_tmp_artifact(args.report, "report path")
    report = load_report(args.report)
    role = normalize_role(args.owner)
    errors = validate_report(role, report, args.status, repo=Path.cwd())
    if errors:
        for error in errors:
            print(f"invalid: {error}")
        raise SystemExit(2)
    print(f"report valid for {role}")


def report_decision(report: dict[str, Any]) -> str:
    for key in ("decision", "result"):
        if key in report:
            return str(report[key])
    return ""


def report_findings(report: dict[str, Any]) -> list[str]:
    values = []
    for key in (
        "findings",
        "failures",
        "review_findings",
        "backlog_candidates",
        "selected_story_summary",
        "user_intent_map",
        "interaction_flow_steps",
        "keyboard_mouse_path",
        "experience_quality_bar",
        "ui_findings",
        "ux_findings",
        "architecture_exploration",
        "adherence_review",
        "component_doc_coverage",
        "docs_generation_summary",
        "self_review_findings",
        "commit_plan",
        "validated_commit_scope",
        "questions_for_user",
    ):
        for item in report.get(key, []) or []:
            values.append(json.dumps(item, sort_keys=True) if not isinstance(item, str) else item)
    return values


def advance_story_from_report(
    *,
    state_path: Path,
    state: dict[str, Any],
    story: dict[str, Any],
    role: str,
    report: dict[str, Any],
    evidence: list[str],
    next_action: str,
) -> None:
    new_status = next_status_from_report(role, report, story.get("status", ""))
    decision = report_decision(report)
    next_owner = OWNER_BY_STATUS.get(new_status, "Senior Product Manager")
    story.setdefault("reports", []).append({"at": now(), "role": role, "report": report})
    story["status"] = new_status
    story["updated_at"] = now()
    if role == "Architect Reviewer" and decision == "docs_aligned_with_code":
        story["architecture_verification"] = {
            "at": now(),
            "architecture_verified": report.get("architecture_verified") is True,
            "verified_against_commit": str(report.get("verified_against_commit", "")).strip(),
            "architecture_docs": report.get("architecture_docs", []),
            "component_doc_coverage": report.get("component_doc_coverage", []),
        }
    handoff = {
        "at": now(),
        "from": role,
        "to": next_owner,
        "decision": decision,
        "findings": report_findings(report),
        "evidence": evidence,
        "next_action": next_action,
    }
    story.setdefault("handoffs", []).append(handoff)
    add_event(
        state,
        {
            "type": "advance",
            "story_id": story["id"],
            "from_role": role,
            "status": new_status,
            "decision": decision,
            "next_owner": next_owner,
        },
    )
    save_state(state_path, state)
    print(f"{story['id']} advanced by {role}: {decision} -> {new_status}; next: {next_owner}")


def cmd_advance(args: argparse.Namespace) -> None:
    path = Path(args.state)
    state = load_state(path)
    story = selected_story(state, args.id)
    role = normalize_role(args.owner or role_for_story(story, None))
    warn_if_tmp_artifact(args.report, "report path")
    report = load_report(args.report)
    errors = validate_report(role, report, story.get("status", ""), repo=Path.cwd())
    if errors:
        for error in errors:
            print(f"invalid: {error}")
        raise SystemExit(2)

    advance_story_from_report(
        state_path=path,
        state=state,
        story=story,
        role=role,
        report=report,
        evidence=args.evidence or [],
        next_action=args.next_action or "",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Track sdlc loop story state.")
    parser.add_argument("--state", default=str(DEFAULT_STATE_PATH), help="State JSON path.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init")
    init.add_argument("--feature", required=True)
    init.set_defaults(func=cmd_init)

    add_story = subparsers.add_parser("add-story")
    add_story.add_argument("--id")
    add_story.add_argument("--title", required=True)
    add_story.add_argument("--criteria", action="append")
    add_story.add_argument("--non-goal", action="append")
    add_story.add_argument("--risk", action="append")
    add_story.set_defaults(func=cmd_add_story)

    select = subparsers.add_parser("select")
    select.add_argument("--id", required=True)
    select.add_argument(
        "--force-switch",
        action="store_true",
        help="Force switch selected story even if current selected story is still active.",
    )
    select.set_defaults(func=cmd_select)

    status = subparsers.add_parser("status")
    status.add_argument("--id", required=True)
    status.add_argument("--status", required=True)
    status.add_argument("--owner")
    status.add_argument("--note")
    status.add_argument(
        "--force-manual",
        action="store_true",
        help="Bypass single-story policy checks for manual status edits.",
    )
    status.set_defaults(func=cmd_status)

    handoff = subparsers.add_parser("handoff")
    handoff.add_argument("--id", required=True)
    handoff.add_argument("--from-role", required=True)
    handoff.add_argument("--to-role", required=True)
    handoff.add_argument("--decision", required=True)
    handoff.add_argument("--status")
    handoff.add_argument("--finding", action="append")
    handoff.add_argument("--evidence", action="append")
    handoff.add_argument("--next-action")
    handoff.add_argument(
        "--force-manual",
        action="store_true",
        help="Bypass single-story policy checks for manual handoff status edits.",
    )
    handoff.set_defaults(func=cmd_handoff)

    show = subparsers.add_parser("show")
    show.set_defaults(func=cmd_show)

    next_command = subparsers.add_parser("next")
    next_command.set_defaults(func=cmd_next)

    discover = subparsers.add_parser("discover-testing-skills")
    discover.add_argument("--repo", default=".")
    discover.add_argument("--json", action="store_true")
    discover.set_defaults(func=cmd_discover_testing_skills)

    packet = subparsers.add_parser("packet")
    packet.add_argument("--id")
    packet.add_argument("--owner", help="Role to generate a packet for. Defaults to next owner for story status.")
    packet.add_argument("--repo", default=".")
    packet.add_argument("--changed-file", action="append")
    packet.add_argument("--evidence", action="append")
    packet.add_argument("--output")
    packet.set_defaults(func=cmd_packet)

    run_role = subparsers.add_parser("run-role")
    run_role.add_argument("--id")
    run_role.add_argument("--owner", help="Role to run. Defaults to next owner for story status.")
    run_role.add_argument("--repo", default=".")
    run_role.add_argument("--changed-file", action="append")
    run_role.add_argument("--evidence", action="append")
    run_role.add_argument("--output-packet")
    run_role.add_argument("--output-report")
    run_role.add_argument("--codex-bin", default="codex")
    run_role.add_argument("--model")
    run_role.add_argument("--search", action="store_true", help="Allow Codex web search for this role.")
    run_role.add_argument("--stream", action="store_true", help="Stream Codex JSONL events to stdout.")
    run_role.add_argument(
        "--status-interval-sec",
        type=int,
        default=20,
        help="Seconds between waiting-status heartbeat logs while external role is running.",
    )
    run_role.add_argument(
        "--sandbox",
        choices=["auto", "read-only", "workspace-write", "danger-full-access"],
        default="auto",
        help="Sandbox for external Codex role. auto uses role-specific defaults.",
    )
    run_role.add_argument(
        "--allow-protected-branch",
        action="store_true",
        help="Allow write-capable external roles to run on main/master/prod branches.",
    )
    run_role.add_argument("--advance", action="store_true", help="Advance story state after a valid report.")
    run_role.add_argument("--next-action")
    run_role.set_defaults(func=cmd_run_role)

    validate_report_parser = subparsers.add_parser("validate-report")
    validate_report_parser.add_argument("--owner", required=True)
    validate_report_parser.add_argument("--report", required=True)
    validate_report_parser.add_argument(
        "--status",
        help="Current story status for status-specific contracts (recommended for Architect Reviewer).",
    )
    validate_report_parser.set_defaults(func=cmd_validate_report)

    advance = subparsers.add_parser("advance")
    advance.add_argument("--id")
    advance.add_argument("--owner", help="Role that produced the report. Defaults to next owner for story status.")
    advance.add_argument("--report", required=True)
    advance.add_argument("--evidence", action="append")
    advance.add_argument("--next-action")
    advance.set_defaults(func=cmd_advance)

    return parser


def main() -> None:
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
