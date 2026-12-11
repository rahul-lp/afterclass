from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class VisualRow(Base):
    __tablename__ = "practice_visuals"

    practice_id: Mapped[str] = mapped_column(ForeignKey("practice_sessions.id"), primary_key=True)
    step_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), primary_key=True)
    svg: Mapped[str]
    alt: Mapped[str]
