from dataclasses import dataclass, field
from typing import Any

from .recall import terms


class Missing(Exception):
    pass


class Conflict(Exception):
    pass


@dataclass(frozen=True)
class Practice:
    id: str
    workshop_id: str
    activity_id: str
    title: str
    steps: list[dict[str, Any]]
    context: str
    focus: str
    prior_journal_id: str | None
    status: str
    completed_steps: int
    version: int
    plan_revision: int = 1
    outcome_note: str = ""
    equipment_checked: list[str] | None = None
    started_at: str | None = None
    coaching_step_id: str | None = field(init=False, default=None)

    def __post_init__(self):
        if not self.focus or not self.steps:
            return
        wanted = terms(self.focus)

        def relevance(step):
            return (2 * len(wanted & terms(step["title"]))
                    + len(wanted & terms(f'{step["instruction"]} {step.get("checkpoint") or ""}')))

        target = max(self.steps, key=relevance)
        object.__setattr__(self, "coaching_step_id", target["id"])


@dataclass(frozen=True)
class Journal:
    id: str
    practice_id: str
    reflection: str
    improvement_focus: str
    summary: dict | None = None


@dataclass(frozen=True)
class PlanRevision:
    revision: int
    steps: list[dict[str, Any]]
    completed_steps: int
    superseded_reason: str
