from dataclasses import asdict
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, ForeignKeyConstraint, Integer, String, case, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db import Base
from .models import Conflict, Journal, Missing, PlanRevision, Practice
from .timer import TimerCommand, apply_timer, now_ms, timer_snapshot
from .wrap import Wrap


class RecallRow(Base):
    __tablename__ = "recall_exchanges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    learner_id: Mapped[str] = mapped_column(ForeignKey("learners.id"), index=True)
    workshop_id: Mapped[str] = mapped_column(ForeignKey("learning_programmes.id"))
    question: Mapped[str]
    citation: Mapped[dict | None] = mapped_column(JSON)
    answer: Mapped[dict | None] = mapped_column(JSON)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("recall_exchanges.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PracticeRow(Base):
    __tablename__ = "practice_sessions"
    __table_args__ = (ForeignKeyConstraint(
        ("workshop_id", "activity_id"), ("practice_activities.workshop_id", "practice_activities.id")
    ),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    learner_id: Mapped[str] = mapped_column(ForeignKey("learners.id"), index=True)
    workshop_id: Mapped[str] = mapped_column(String(80))
    activity_id: Mapped[str] = mapped_column(String(80))
    title: Mapped[str]
    steps: Mapped[list] = mapped_column(JSON)
    context: Mapped[str]
    focus: Mapped[str]
    prior_journal_id: Mapped[str | None] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(20))
    completed_steps: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer)
    plan_revision: Mapped[int] = mapped_column(Integer, server_default="1")
    outcome_note: Mapped[str] = mapped_column(server_default="")
    equipment_checked: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True))
    timer_state: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PlanRevisionRow(Base):
    __tablename__ = "practice_plan_revisions"

    practice_id: Mapped[str] = mapped_column(ForeignKey("practice_sessions.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    steps: Mapped[list] = mapped_column(JSON)
    completed_steps: Mapped[int] = mapped_column(Integer)
    superseded_reason: Mapped[str]


class ObservationRow(Base):
    __tablename__ = "practice_observations"

    turn_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    practice_id: Mapped[str] = mapped_column(ForeignKey("practice_sessions.id"), index=True)
    step_id: Mapped[str | None] = mapped_column(String(80))
    plan_revision: Mapped[int] = mapped_column(Integer)
    text: Mapped[str]


class WrapRow(Base):
    __tablename__ = "practice_wrapups"

    practice_id: Mapped[str] = mapped_column(ForeignKey("practice_sessions.id"), primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSON)


class JournalRow(Base):
    __tablename__ = "journal_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    practice_id: Mapped[str] = mapped_column(ForeignKey("practice_sessions.id"), unique=True)
    reflection: Mapped[str]
    improvement_focus: Mapped[str]
    summary: Mapped[dict | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def practice_model(row: PracticeRow) -> Practice:
    return Practice(
        row.id, row.workshop_id, row.activity_id, row.title, row.steps, row.context,
        row.focus, row.prior_journal_id, row.status, row.completed_steps, row.version, row.plan_revision, row.outcome_note,
        equipment_checked=row.equipment_checked,
        started_at=row.created_at.replace(tzinfo=row.created_at.tzinfo or UTC).isoformat(),
    )


def journal_model(row: JournalRow) -> Journal:
    return Journal(row.id, row.practice_id, row.reflection, row.improvement_focus, row.summary)


class SqlLearningRepository:
    def __init__(self, db: Session, learner_id: str):
        self.db = db
        self.learner_id = learner_id

    def recall_history(self, workshop_id: str) -> list[dict]:
        rows = self.db.scalars(select(RecallRow).where(
            RecallRow.workshop_id == workshop_id, RecallRow.learner_id == self.learner_id,
        ).order_by(RecallRow.created_at.desc(), RecallRow.id.desc()).limit(20))
        return [self.recall_model(row) for row in rows]

    @staticmethod
    def recall_model(row: RecallRow) -> dict:
        return {"id": row.id, "question": row.question, "citation": row.citation,
                "answer": row.answer, "parent_id": row.parent_id}

    def recall(self, workshop_id: str, exchange_id: str) -> dict | None:
        row = self.db.scalar(select(RecallRow).where(
            RecallRow.id == exchange_id, RecallRow.workshop_id == workshop_id, RecallRow.learner_id == self.learner_id,
        ))
        return self.recall_model(row) if row else None

    def save_recall(self, workshop_id: str, question: str, citation: dict | None,
                    answer: dict | None = None, parent_id: str | None = None) -> dict:
        row = RecallRow(id=str(uuid4()), learner_id=self.learner_id,
                        workshop_id=workshop_id, question=question, citation=citation, answer=answer, parent_id=parent_id)
        self.db.add(row)
        return self.recall_model(row)

    def practices(self, workshop_id: str) -> list[Practice]:
        rows = self.db.scalars(select(PracticeRow).where(
            PracticeRow.workshop_id == workshop_id, PracticeRow.learner_id == self.learner_id,
        ).order_by(PracticeRow.created_at.desc(), PracticeRow.id.desc()).limit(20))
        return [practice_model(row) for row in rows]

    def practice_history(self, current: Practice) -> dict:
        scope = (PracticeRow.learner_id == self.learner_id, PracticeRow.workshop_id == current.workshop_id)
        prior = PracticeRow.id != current.id
        completed = PracticeRow.status == "completed"
        prior_count, completed_count, current_completed = self.db.execute(select(
            func.count().filter(prior),
            func.count().filter(completed),
            func.count().filter(completed, PracticeRow.id == current.id),
        ).select_from(PracticeRow).where(*scope)).one()
        history = select(PracticeRow).where(*scope, prior).order_by(
            PracticeRow.created_at.desc(), PracticeRow.id.desc(),
        )
        recent = self.db.scalars(history.limit(5)).all()
        previous_activity = None
        if not any(row.activity_id == current.activity_id for row in recent):
            previous_activity = self.db.scalar(history.where(PracticeRow.activity_id == current.activity_id).limit(1))
        attempts = [*recent, previous_activity] if previous_activity else recent
        ids = [row.id for row in attempts]

        journals = {}
        observations: dict[str, list[ObservationRow]] = {}
        if ids:
            journals = {row.practice_id: row for row in self.db.scalars(
                select(JournalRow).where(JournalRow.practice_id.in_(ids))
            )}
            ranked = select(
                ObservationRow.turn_id,
                func.row_number().over(
                    partition_by=ObservationRow.practice_id,
                    order_by=(ObservationRow.plan_revision.desc(), ObservationRow.turn_id),
                ).label("rank"),
            ).where(ObservationRow.practice_id.in_(ids)).subquery()
            for row in self.db.scalars(select(ObservationRow).join(
                ranked, ranked.c.turn_id == ObservationRow.turn_id,
            ).where(ranked.c.rank <= 4).order_by(ranked.c.rank)):
                observations.setdefault(row.practice_id, []).append(row)

        def entry(row: PracticeRow):
            journal = journals.get(row.id)
            titles = {step["id"]: step["title"] for step in row.steps}
            return {
                "activity": {"id": row.activity_id, "title": row.title},
                "started_at": row.created_at.replace(tzinfo=row.created_at.tzinfo or UTC).isoformat(),
                "status": row.status,
                "progress": {"steps_completed": row.completed_steps, "steps_total": len(row.steps)},
                "outcome_note": row.outcome_note[:600] or None,
                "observations": [{"step_title": titles.get(item.step_id), "text": item.text[:400]}
                                 for item in observations.get(row.id, ())],
                "journal": self.history_journal(journal) if journal else None,
            }

        return {
            "summary": {"prior_attempt_count": prior_count, "completed_count": completed_count,
                        "includes_current_in_completed_count": bool(current_completed)},
            "recent_attempts": [entry(row) for row in recent],
            "previous_attempt_for_current_activity": entry(previous_activity) if previous_activity else None,
        }

    @staticmethod
    def history_journal(row: JournalRow) -> dict:
        summary = row.summary or {}
        return {
            "reflection": row.reflection[:600] or None,
            "went_well": summary.get("went_well") or None,
            "difficulty": summary.get("difficulty") or None,
            "discovery": summary.get("discovery") or None,
            "next_focus": row.improvement_focus[:600] or summary.get("improvement_focus") or None,
            "planned_experiment": summary.get("experiment") or None,
        }

    def home_summary(self) -> dict:
        columns = (PracticeRow.id, PracticeRow.workshop_id, PracticeRow.activity_id,
                   PracticeRow.title, PracticeRow.status, PracticeRow.focus)
        own = PracticeRow.learner_id == self.learner_id
        recent = (PracticeRow.created_at.desc(), PracticeRow.id.desc())
        running = ("active", "paused", "preparing")
        finished = ("completed", "partial")
        continuation = self.db.execute(select(*columns, PracticeRow.steps, PracticeRow.completed_steps).where(
            own, PracticeRow.status.in_(running),
        ).order_by(case({"active": 0, "paused": 1}, value=PracticeRow.status, else_=2), *recent).limit(1)).mappings().first()

        journals = self.db.execute(select(*columns, JournalRow.reflection, JournalRow.improvement_focus).join(
            JournalRow, JournalRow.practice_id == PracticeRow.id,
        ).where(own, PracticeRow.status.in_(finished)).order_by(
            JournalRow.updated_at.desc(), JournalRow.id.desc(),
        ).limit(4)).mappings().all()
        reflections = [dict(row) for row in journals]
        if continuation:
            item = dict(continuation)
            steps = item.pop("steps")
            index = item.pop("completed_steps")
            item["step_title"] = steps[index]["title"] if index < len(steps) else None
        elif reflections:
            item = {column.key: reflections[0][column.key] for column in columns}
        else:
            attempt = self.db.execute(select(*columns).where(
                own, PracticeRow.status.in_(finished),
            ).order_by(*recent).limit(1)).mappings().first()
            item = dict(attempt) if attempt else None
        return {"continuation": item, "reflections": reflections}

    def practice(self, practice_id: str) -> Practice | None:
        row = self.db.scalar(select(PracticeRow).where(
            PracticeRow.id == practice_id, PracticeRow.learner_id == self.learner_id,
        ))
        return practice_model(row) if row else None

    def timer_row(self, practice_id: str, *, write: bool = False) -> PracticeRow:
        owned = (PracticeRow.id == practice_id, PracticeRow.learner_id == self.learner_id)
        if write:
            # Serialize timer actions with other writes to this practice without changing its version.
            row = self.db.scalar(update(PracticeRow).where(*owned).values(
                timer_state=PracticeRow.timer_state,
            ).returning(PracticeRow), execution_options={"populate_existing": True})
        else:
            row = self.db.scalar(select(PracticeRow).where(*owned))
        if row is None:
            raise Missing("Practice not found")
        return row

    def timer(self, practice_id: str) -> dict:
        row = self.timer_row(practice_id)
        return timer_snapshot(row.timer_state, row.status, now_ms())

    def change_timer(self, practice_id: str, command: TimerCommand, revision: int | None = None) -> dict:
        if command.action == "lookup":
            return {"outcome": "lookup", "timer": self.timer(practice_id)}
        row = self.timer_row(practice_id, write=True)
        now = now_ms()
        if revision is not None and revision != (row.timer_state or {}).get("revision", 0):
            raise Conflict("The timer changed. Try again with the current timer.")
        active_step = row.steps[row.completed_steps] if row.completed_steps < len(row.steps) else {}
        row.timer_state, outcome = apply_timer(row.timer_state, row.status, active_step, command, now)
        return {"outcome": outcome, "timer": timer_snapshot(row.timer_state, row.status, now)}

    def claim_timer_cue(self, practice_id: str, run_id: str) -> bool:
        row = self.timer_row(practice_id, write=True)
        timer = row.timer_state or {}
        if (row.status not in {"active", "paused"} or timer.get("run_id") != run_id
                or timer["cue_claimed"] or timer_snapshot(timer, row.status, now_ms())["status"] != "expired"):
            return False
        row.timer_state = {**timer, "cue_claimed": True}
        return True

    def previous_equipment(self, workshop_id: str, activity_id: str) -> list[str]:
        return self.db.scalar(select(PracticeRow.equipment_checked).where(
            PracticeRow.learner_id == self.learner_id, PracticeRow.workshop_id == workshop_id,
            PracticeRow.activity_id == activity_id, PracticeRow.equipment_checked.is_not(None),
        ).order_by(PracticeRow.created_at.desc(), PracticeRow.id.desc()).limit(1)) or []

    def add_practice(self, practice: Practice) -> Practice:
        values = asdict(practice)
        values.pop("coaching_step_id")
        values.pop("started_at")
        row = PracticeRow(learner_id=self.learner_id, created_at=datetime.now(UTC), **values)
        self.db.add(row)
        return practice_model(row)

    def change_practice(self, practice: Practice, **values) -> Practice:
        changed = self.db.execute(update(PracticeRow).where(
            PracticeRow.id == practice.id, PracticeRow.learner_id == self.learner_id,
            PracticeRow.version == practice.version,
        ).values(**values, version=practice.version + 1))
        if changed.rowcount != 1:
            raise Conflict("Practice changed. Reload before continuing.")
        return self.practice(practice.id)

    def revise_plan(self, practice: Practice, steps: list[dict], reason: str) -> Practice:
        updated = self.change_practice(practice, steps=steps, plan_revision=practice.plan_revision + 1)
        self.db.add(PlanRevisionRow(
            practice_id=practice.id, revision=practice.plan_revision, steps=practice.steps,
            completed_steps=practice.completed_steps, superseded_reason=reason,
        ))
        return updated

    def plan_history(self, practice_id: str) -> list[PlanRevision]:
        rows = self.db.scalars(select(PlanRevisionRow).join(PracticeRow).where(
            PlanRevisionRow.practice_id == practice_id, PracticeRow.learner_id == self.learner_id,
        ).order_by(PlanRevisionRow.revision.desc()))
        return [PlanRevision(row.revision, row.steps, row.completed_steps, row.superseded_reason) for row in rows]

    def prior_learning(self, workshop_id: str, activity_id: str) -> tuple[Journal, str] | None:
        rows = self.db.scalars(select(JournalRow).join(PracticeRow).where(
            PracticeRow.learner_id == self.learner_id, PracticeRow.workshop_id == workshop_id,
            PracticeRow.activity_id == activity_id,
        ).order_by(JournalRow.updated_at.desc(), JournalRow.id.desc()))
        for row in rows:
            focus = row.improvement_focus.strip() or ((row.summary or {}).get("difficulty") or "").strip()
            if focus:
                return journal_model(row), focus[:500]
        return None

    def journal(self, practice_id: str) -> Journal | None:
        row = self.db.scalar(select(JournalRow).join(PracticeRow).where(
            JournalRow.practice_id == practice_id, PracticeRow.learner_id == self.learner_id,
        ))
        return journal_model(row) if row else None

    def observations(self, practice_id: str) -> list[dict]:
        rows = self.db.scalars(select(ObservationRow).join(PracticeRow).where(
            ObservationRow.practice_id == practice_id, PracticeRow.learner_id == self.learner_id,
        ).order_by(ObservationRow.plan_revision.desc(), ObservationRow.turn_id).limit(12))
        return [{"step_id": item.step_id, "text": item.text} for item in rows]

    def wrap(self, practice_id: str) -> Wrap | None:
        row = self.db.scalar(select(WrapRow).join(PracticeRow).where(
            WrapRow.practice_id == practice_id, PracticeRow.learner_id == self.learner_id,
        ))
        return Wrap(**row.data, version=row.version) if row else None

    def write_wrap(self, practice_id: str, expected: int, value: Wrap) -> None:
        if not self.practice(practice_id):
            raise Conflict("Practice is unavailable.")
        data = asdict(value)
        data.pop("version")
        if expected == 0:
            self.db.add(WrapRow(practice_id=practice_id, version=value.version, data=data))
            try:
                self.db.flush()
            except IntegrityError as error:
                raise Conflict("Your reflection has changed. Reload before continuing.") from error
        else:
            changed = self.db.execute(update(WrapRow).where(
                WrapRow.practice_id == practice_id, WrapRow.version == expected,
            ).values(version=value.version, data=data))
            if changed.rowcount != 1:
                raise Conflict("Your reflection has changed. Reload before continuing.")

    def save_journal(self, practice_id: str, reflection: str, focus: str, summary: dict | None = None) -> Journal:
        row = self.db.scalar(select(JournalRow).join(PracticeRow).where(
            JournalRow.practice_id == practice_id, PracticeRow.learner_id == self.learner_id,
        ))
        if row is None:
            row = JournalRow(id=str(uuid4()), practice_id=practice_id)
            self.db.add(row)
        row.reflection = reflection
        row.improvement_focus = focus
        row.summary = summary
        row.updated_at = func.now()
        return journal_model(row)
