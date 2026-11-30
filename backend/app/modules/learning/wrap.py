"""Reflection and journal state, independent of execution and microphone state."""

from dataclasses import asdict, dataclass, field, replace
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from .models import Conflict, Journal, Practice
from .service import LearningService

DraftText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=420)]
AnswerText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1200)]
Action = Literal["answer", "draft", "edit", "skip", "postpone", "resume", "save", "discard", "close"]


class JournalDraft(BaseModel):
    went_well: DraftText
    difficulty: DraftText
    discovery: DraftText
    improvement_focus: DraftText
    experiment: DraftText


class WrapCommand(BaseModel):
    action: Action
    version: Annotated[int, Field(ge=0)]
    answer: AnswerText = ""
    next_question: DraftText = ""
    draft: JournalDraft | None = None


@dataclass(frozen=True)
class Wrap:
    stage: str
    question: str = ""
    responses: list[dict[str, str]] = field(default_factory=list)
    draft: dict | None = None
    version: int = 0
    resume_stage: str | None = None


FIRST_QUESTION = "What went well, and what would you change about the last step?"
FOLLOW_UP = (
    "What was the hardest part of this attempt?",
    "What did you learn about this technique?",
    "What would you try differently next time?",
)


def require_finished(practice: Practice):
    if practice.status not in {"completed", "partial"}:
        raise Conflict("Finish practice before starting reflection.")


def get_wrap(learning: LearningService, practice: Practice) -> Wrap:
    require_finished(practice)
    stored = learning.history.wrap(practice.id)
    if stored:
        return stored
    if learning.history.journal(practice.id):
        return Wrap("closed")
    if practice.status == "completed":
        workshop = learning.workshop(practice.workshop_id)
        activity = next((item for item in workshop.activities if item["id"] == practice.activity_id), None)
        if activity and activity.get("reflection_question"):
            return Wrap("reflection", question=activity["reflection_question"])
    done = practice.steps[practice.completed_steps - 1]["title"] if practice.completed_steps else ""
    question = f"What went well when you tried “{done}”?" if done else FIRST_QUESTION
    return Wrap("reflection", question=question)


def view_wrap(learning: LearningService, practice: Practice):
    journal = learning.history.journal(practice.id)
    return {"wrap": asdict(get_wrap(learning, practice)), "journal": asdict(journal) if journal else None,
            "observations": learning.history.observations(practice.id)}


def draft_from_reports(responses: list[dict[str, str]]) -> dict:
    sections = ["", "", "", "", ""]
    for index, entry in enumerate(responses[:4]):
        sections[index] = entry["answer"][:420]
    return JournalDraft(**dict(zip(JournalDraft.model_fields, sections))).model_dump()


def apply_wrap(learning: LearningService, practice: Practice, command: WrapCommand) -> tuple[Wrap, Journal | None]:
    state = get_wrap(learning, practice)
    action = command.action
    journal = learning.history.journal(practice.id)
    if state.stage == "closed" and action == "close":
        return state, journal
    if state.version != command.version:
        raise Conflict("Your reflection has changed. Reload before continuing.")

    stage = state.stage
    changes: dict = {}
    if action == "answer" and stage == "reflection" and state.question and command.answer:
        reports = [*state.responses, {"question": state.question, "answer": command.answer}]
        changes["responses"] = reports
        if len(reports) >= 4 or command.draft:
            changes.update(stage="journal", question="", draft=command.draft.model_dump() if command.draft else draft_from_reports(reports))
        else:
            proposed = command.next_question
            asked = {entry["question"].casefold().strip() for entry in reports}
            if not proposed or proposed.casefold().strip() in asked:
                proposed = next((question for question in FOLLOW_UP if question.casefold() not in asked), "")
            changes.update(question=proposed)
            if not proposed:
                changes.update(stage="journal", draft=draft_from_reports(reports))
    elif action == "draft" and stage == "reflection" and (state.responses or command.draft):
        changes.update(stage="journal", question="", draft=command.draft.model_dump() if command.draft else draft_from_reports(state.responses))
    elif action == "skip" and stage == "reflection":
        changes.update(stage="closure", question="")
    elif action == "postpone" and stage in {"reflection", "journal"}:
        changes.update(stage="closure", resume_stage=stage)
    elif action == "resume" and stage in {"closure", "closed"} and state.resume_stage:
        changes.update(stage=state.resume_stage, resume_stage=None)
    elif action in {"save", "edit"} and (stage == "journal" or (action == "save" and stage == "closed" and journal)):
        draft = command.draft.model_dump() if command.draft else state.draft
        if not draft:
            raise Conflict("There is no draft to save.")
        if action == "edit":
            changes["draft"] = draft
        else:
            reflection = "\n\n".join(draft[key] for key in ("went_well", "difficulty", "discovery") if draft[key])[:2000]
            journal = learning.history.save_journal(practice.id, reflection, draft["improvement_focus"], draft)
            changes.update(stage="closed" if stage == "closed" else "closure", draft=None, resume_stage=None)
    elif action == "discard" and (stage == "journal" or (stage == "closure" and state.resume_stage == "journal")):
        changes.update(stage="closure", draft=None, resume_stage=None)
    elif action == "close" and stage == "closure":
        changes["stage"] = "closed"
    else:
        raise Conflict("That action is unavailable at this stage.")
    updated = replace(state, **changes, version=state.version + 1)
    learning.history.write_wrap(practice.id, state.version, updated)
    return updated, journal
