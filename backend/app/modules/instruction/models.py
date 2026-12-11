"""Catalogue read models. The nested fields are seed-validated value objects."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class WorkshopSummary:
    id: str
    title: str
    description: str
    craft: str
    instructor_name: str
    illustrative: bool
    activity_count: int | None = None


@dataclass(frozen=True)
class Workshop:
    summary: WorkshopSummary
    objectives: list[str]
    activities: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    knowledge: list[dict[str, Any]]
