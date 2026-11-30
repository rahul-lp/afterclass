"""Bounded authoritative practice data used by either voice transport."""

import json

from sqlalchemy import case, select

from app.modules.instruction.models import Workshop
from app.modules.learning.models import Journal, Practice
from app.modules.learning.wrap import Wrap

from app.modules.learning.persistence import ObservationRow

from .answers import public_items, source_context, workshop_facts


def active_step(practice: Practice | None) -> dict | None:
    if practice and practice.completed_steps < len(practice.steps):
        return practice.steps[practice.completed_steps]
    return None


def practice_screen(practice: Practice, viewed_step_id: str | None = None, wrap: Wrap | None = None) -> dict:
    active = active_step(practice)
    preparing = practice.status == "preparing"
    executing = practice.status in {"active", "paused"}
    viewed = next((step for step in practice.steps if step["id"] == viewed_step_id), None)

    def label(step):
        return {"id": step["id"], "title": step["title"]} if step else None

    screen = {
        "screen": "equipment_checklist" if preparing else "practice_step" if executing else "practice_review",
        "status": practice.status, "version": practice.version,
        "current_step": label(active) if executing else None,
        "viewed_step": label(viewed or active) if executing else None,
        "first_step_after_readiness": label(active) if preparing else None,
        "equipment_checked": practice.equipment_checked,
    }
    if wrap:
        screen["review"] = {
            "stage": wrap.stage, "version": wrap.version,
            "question": wrap.question if wrap.stage == "reflection" else None,
            "draft_pending": wrap.stage == "journal" and bool(wrap.draft),
        }
    return screen


def practice_context(db, practice: Practice) -> dict:
    step = active_step(practice)
    recent_observations = db.scalars(
        select(ObservationRow).where(ObservationRow.practice_id == practice.id)
        .order_by(
            case((ObservationRow.step_id == (step["id"] if step else None), 0), else_=1),
            ObservationRow.plan_revision.desc(),
            ObservationRow.turn_id,
        )
        .limit(8)
    )
    return {
        "goal": practice.title, "status": practice.status, "version": practice.version,
        "plan_revision": practice.plan_revision,
        "current_step": step if practice.status in {"active", "paused"} else None,
        "first_step_after_readiness": step if practice.status == "preparing" else None,
        "completed_steps": [
            {"id": item["id"], "title": item["title"]} for item in practice.steps[:practice.completed_steps]
        ],
        "upcoming_steps": practice.steps[practice.completed_steps + 1:practice.completed_steps + 30],
        "pending_step_count": len(practice.steps) - practice.completed_steps,
        "focus": practice.focus, "coaching_step_id": practice.coaching_step_id, "constraints": practice.context,
        "equipment_checked": practice.equipment_checked,
        "observations": [{"step_id": item.step_id, "text": item.text} for item in recent_observations],
    }

def practice_startup(db, workshop: Workshop, practice: Practice, viewed_step_id: str | None,
                     prior_journal: Journal | None, *, wrap: Wrap | None = None) -> list[dict]:
    state = practice_context(db, practice)
    screen = practice_screen(practice, viewed_step_id, wrap)
    next_step = next(iter(state.pop("upcoming_steps")), None)
    state["screen"] = screen["screen"]
    state["next_step"] = next_step if screen["screen"] == "practice_step" else None
    state["viewed_step"] = screen["viewed_step"]
    if "review" in screen:
        state["review"] = screen["review"]
    learner = {key: state.pop(key) for key in ("focus", "coaching_step_id", "constraints",
                                               "equipment_checked", "observations")}
    if prior_journal and prior_journal.id == practice.prior_journal_id:
        summary = prior_journal.summary or {}
        learner["previous_attempt"] = {
            key: summary[key] for key in ("went_well", "difficulty", "discovery")
            if summary.get(key)
        }
    activity = next((item for item in workshop.activities if item["id"] == practice.activity_id), None)
    available = {item["id"]: item for item in public_items(workshop)}
    selected = {}
    for step in (state["current_step"], state["next_step"]):
        if step:
            linked = [key for key in step["knowledge_ids"] if key in available and key not in selected]
            selected.update((key, available[key]) for key in linked[:3])
    snapshot = {
        "workshop": {**workshop_facts(workshop), "craft": workshop.summary.craft,
                     "description": workshop.summary.description, "objectives": workshop.objectives},
        "activity": {
            "title": practice.title,
            **({key: activity[key] for key in ("description", "materials", "equipment")} if activity else {}),
            "ordered_steps": [{"id": step["id"], "title": step["title"]} for step in practice.steps],
        },
        "teaching_knowledge": source_context(selected),
        "practice_state": state,
        "learner": learner,
    }
    return [{
        "type": "message", "role": "developer",
        "content": [{"type": "input_text", "text": "Practice snapshot at session start:\n"
                     + json.dumps(snapshot, ensure_ascii=False)}],
    }]
