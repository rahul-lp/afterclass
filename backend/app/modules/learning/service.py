from typing import Literal
from uuid import uuid4

from app.modules.instruction.repository import WorkshopRepository
from .models import Conflict, Missing, Practice
from .recall import exact_excerpt, recent_recall_dialogue
from .repository import LearningRepository


class LearningService:
    def __init__(self, workshops: WorkshopRepository, history: LearningRepository):
        self.workshops = workshops
        self.history = history

    def workshop(self, workshop_id: str):
        workshop = self.workshops.get_workshop(workshop_id)
        if workshop is None:
            raise Missing("Workshop not found")
        return workshop

    def overview(self, workshop_id: str):
        self.workshop(workshop_id)
        return {"recall": self.history.recall_history(workshop_id), "practices": self.history.practices(workshop_id)}

    def practice_history(self, workshop_id: str, practice_id: str):
        workshop = self.workshop(workshop_id)
        current = self.get(practice_id)
        if current.workshop_id != workshop_id:
            raise Missing("Practice not found")
        return {
            "workshop": {"title": workshop.summary.title,
                         "current_activity": {"id": current.activity_id, "title": current.title}},
            **self.history.practice_history(current),
        }

    def recall_context(self, workshop_id: str, parent_id: str | None) -> list[dict]:
        exchanges = []
        while parent_id and len(exchanges) < 5:
            exchange = self.history.recall(workshop_id, parent_id)
            if exchange is None:
                raise Missing("Question not found")
            exchanges.append(exchange)
            parent_id = exchange["parent_id"]
        return recent_recall_dialogue(exchanges)

    def ask(self, workshop_id: str, question: str, parent_id: str | None = None):
        workshop = self.workshop(workshop_id)
        recent = self.recall_context(workshop_id, parent_id)
        return self.history.save_recall(
            workshop_id, question, exact_excerpt(workshop, question, recent), parent_id=parent_id,
        )

    def start(self, workshop_id: str, activity_id: str):
        workshop = self.workshop(workshop_id)
        activity = next((item for item in workshop.activities if item["id"] == activity_id), None)
        if activity is None:
            raise Missing("Activity not found")
        previous = self.history.prior_learning(workshop_id, activity_id)
        selected = set(self.history.previous_equipment(workshop_id, activity_id))
        checklist = dict.fromkeys([*activity["materials"], *activity["equipment"]])
        return self.history.add_practice(Practice(
            id=str(uuid4()), workshop_id=workshop_id, activity_id=activity_id, title=activity["title"],
            steps=activity["steps"], context="", focus=previous[1] if previous else "",
            equipment_checked=[item for item in checklist if item in selected],
            prior_journal_id=previous[0].id if previous else None, status="preparing", completed_steps=0, version=0,
        ))

    def get(self, practice_id: str):
        practice = self.history.practice(practice_id)
        if practice is None:
            raise Missing("Practice not found")
        return practice

    def check_equipment(self, practice_id: str, version: int, selected: list[str]):
        practice = self.get(practice_id)
        self.require(practice, version, "preparing")
        activity = next((item for item in self.workshop(practice.workshop_id).activities
                         if item["id"] == practice.activity_id), None)
        if activity is None:
            raise Missing("Activity not found")
        checklist = dict.fromkeys([*activity["materials"], *activity["equipment"]])
        checked = set(selected)
        if checked - checklist.keys():
            raise Conflict("The preparation checklist changed. Reload before continuing.")
        return self.history.change_practice(practice, equipment_checked=[item for item in checklist if item in checked])

    def prepare(self, practice_id: str, version: int, context: str, focus: str | None):
        practice = self.get(practice_id)
        self.require(practice, version, "preparing")
        return self.history.change_practice(practice, status="active", context=context,
                                            focus=practice.focus if focus is None else focus)

    def complete_step(self, practice_id: str, version: int, step_id: str):
        practice = self.get(practice_id)
        self.require(practice, version, "active")
        if practice.steps[practice.completed_steps]["id"] != step_id:
            raise Conflict("Only the current step can be marked done.")
        count = practice.completed_steps + 1
        return self.history.change_practice(
            practice, completed_steps=count, status="completed" if count == len(practice.steps) else "active",
        )

    def transition(self, practice_id: str, version: int,
                   action: Literal["pause", "resume", "finish-early", "abandon"], note: str):
        practice = self.get(practice_id)
        allowed, target = {
            "pause": (("active",), "paused"),
            "resume": (("paused",), "active"),
            "finish-early": (("active", "paused"), "partial"),
            "abandon": (("preparing", "active", "paused"), "abandoned"),
        }[action]
        self.require(practice, version, *allowed)
        values = {"status": target}
        if target in {"partial", "abandoned"}:
            values["outcome_note"] = note
        return self.history.change_practice(practice, **values)

    def revise(self, practice_id: str, version: int, pending_steps: list[dict], reason: str):
        practice = self.get(practice_id)
        self.require(practice, version, "preparing", "active", "paused")
        completed = practice.steps[:practice.completed_steps]
        existing_pending = {step["id"]: step for step in practice.steps[practice.completed_steps:]}
        ids = [step["id"] for step in pending_steps]
        if not ids or len(ids) != len(set(ids)) or set(ids) & {step["id"] for step in completed}:
            raise Conflict("Provide unique pending steps and keep completed steps unchanged.")

        revised = []
        for proposed in pending_steps:
            previous = existing_pending.get(proposed["id"])
            unchanged = previous is not None and all(previous.get(key) == value for key, value in proposed.items())
            revised.append(previous if unchanged else {**proposed, "knowledge_ids": [], "adapted": True})
        steps = [*completed, *revised]
        if steps == practice.steps:
            raise Conflict("Change at least one pending step before saving a revision.")
        return self.history.revise_plan(practice, steps, reason)

    @staticmethod
    def require(practice: Practice, version: int, *statuses: str):
        if practice.version != version or practice.status not in statuses:
            raise Conflict("Practice changed or is unavailable for this action. Reload before continuing.")

    def view(self, practice_id: str):
        practice = self.get(practice_id)
        return {"practice": practice, "journal": self.history.journal(practice.id),
                "plan_history": self.history.plan_history(practice.id)}

    def journal(self, practice_id: str, reflection: str, focus: str):
        practice = self.get(practice_id)
        if practice.status not in {"completed", "partial"}:
            raise Conflict("Complete or finish practice early before saving a journal.")
        return self.history.save_journal(practice.id, reflection, focus)
