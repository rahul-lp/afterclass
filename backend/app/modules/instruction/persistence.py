from datetime import date
from sqlalchemy import JSON, Boolean, ForeignKey, ForeignKeyConstraint, Integer, String, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from app.db import Base

from .models import Workshop, WorkshopSummary


class WorkshopRow(Base):
    __tablename__ = "learning_programmes"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    title: Mapped[str]
    description: Mapped[str]
    craft: Mapped[str]
    instructor_name: Mapped[str]
    held_on: Mapped[date | None]
    instructor_avatar: Mapped[str | None] = mapped_column(String(80))
    illustrative: Mapped[bool] = mapped_column(Boolean)
    objectives: Mapped[list] = mapped_column(JSON)


class ActivityRow(Base):
    __tablename__ = "practice_activities"

    workshop_id: Mapped[str] = mapped_column(ForeignKey("learning_programmes.id"), primary_key=True)
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    position: Mapped[int] = mapped_column(Integer)
    available: Mapped[bool] = mapped_column(Boolean)
    content: Mapped[dict] = mapped_column(JSON)


class SourceRow(Base):
    __tablename__ = "knowledge_sources"

    workshop_id: Mapped[str] = mapped_column(ForeignKey("learning_programmes.id"), primary_key=True)
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    revision: Mapped[str] = mapped_column(String(64), primary_key=True)
    current: Mapped[bool] = mapped_column(Boolean)
    content: Mapped[dict] = mapped_column(JSON)


class KnowledgeRow(Base):
    __tablename__ = "knowledge_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ("workshop_id", "source_id", "source_revision"),
            ("knowledge_sources.workshop_id", "knowledge_sources.id", "knowledge_sources.revision"),
        ),
    )

    workshop_id: Mapped[str] = mapped_column(ForeignKey("learning_programmes.id"), primary_key=True)
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    revision: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(String(80))
    source_revision: Mapped[str] = mapped_column(String(64))
    current: Mapped[bool] = mapped_column(Boolean)
    content: Mapped[dict] = mapped_column(JSON)


def summary(row: WorkshopRow, activity_count: int | None = None) -> WorkshopSummary:
    return WorkshopSummary(row.id, row.title, row.description, row.craft, row.instructor_name, row.illustrative,
                           activity_count, held_on=row.held_on, instructor_avatar=row.instructor_avatar)


class SqlWorkshopRepository:
    def __init__(self, sessions: sessionmaker[Session]):
        self.sessions = sessions

    def list_workshops(self) -> list[WorkshopSummary]:
        with self.sessions() as db:
            activity_count = select(func.count()).where(
                ActivityRow.workshop_id == WorkshopRow.id, ActivityRow.available,
            ).correlate(WorkshopRow).scalar_subquery()
            rows = db.execute(select(WorkshopRow, activity_count).order_by(WorkshopRow.title, WorkshopRow.id))
            return [summary(row, count) for row, count in rows]

    def get_workshop(self, workshop_id: str) -> Workshop | None:
        with self.sessions() as db:
            row = db.get(WorkshopRow, workshop_id)
            if row is None:
                return None
            activities = db.scalars(
                select(ActivityRow).where(ActivityRow.workshop_id == workshop_id, ActivityRow.available)
                .order_by(ActivityRow.position)
            )
            sources = db.scalars(
                select(SourceRow).where(SourceRow.workshop_id == workshop_id, SourceRow.current).order_by(SourceRow.id)
            )
            knowledge = db.scalars(
                select(KnowledgeRow).where(KnowledgeRow.workshop_id == workshop_id, KnowledgeRow.current)
                .order_by(KnowledgeRow.id)
            )
            return Workshop(
                summary(row), row.objectives, [item.content for item in activities],
                [{**item.content, "revision": item.revision} for item in sources],
                [{**item.content, "revision": item.revision} for item in knowledge],
            )
