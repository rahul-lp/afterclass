"""Version 1 contract for public, manually prepared workshop fixtures."""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class SeedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SourceSeed(SeedModel):
    id: Slug
    title: Text
    kind: Literal["recording", "transcript", "handout", "illustrative"]
    attribution: Text
    resource_url: Annotated[str, StringConstraints(pattern=r"^https?://[^\s]+$")] | None = None


class KnowledgeSeed(SeedModel):
    id: Slug
    source_id: Slug
    kind: Literal["instruction", "explanation", "checkpoint", "recommendation", "analogy"]
    text: Text
    techniques: list[Text] = Field(default_factory=list)
    locator: Text | None = None


class TimerPreset(SeedModel):
    id: Slug
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    duration_seconds: Annotated[int, Field(ge=1, le=86400)]


class StepSeed(SeedModel):
    id: Slug
    title: Text
    instruction: Text
    checkpoint: Text | None = None
    knowledge_ids: list[Slug] = Field(default_factory=list)
    timer_presets: list[TimerPreset] = Field(default_factory=list, max_length=5, exclude_if=lambda presets: not presets)

    @model_validator(mode="after")
    def unique_timer_presets(self) -> Self:
        if len({preset.id for preset in self.timer_presets}) != len(self.timer_presets):
            raise ValueError("Timer preset IDs must be unique within a step")
        return self


class ActivitySeed(SeedModel):
    id: Slug
    title: Text
    description: Text
    materials: list[Text]
    equipment: list[Text]
    steps: list[StepSeed] = Field(min_length=1)
    reflection_question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=220)] | None = None


class WorkshopSeed(SeedModel):
    schema_version: Literal[1]
    id: Slug
    title: Text
    description: Text
    craft: Text
    instructor_name: Text
    held_on: date | None = None
    instructor_avatar: Slug | None = None
    illustrative: bool
    objectives: list[Text] = Field(min_length=1)
    activities: list[ActivitySeed] = Field(min_length=1)
    sources: list[SourceSeed] = Field(min_length=1)
    knowledge: list[KnowledgeSeed] = Field(min_length=1)

    @model_validator(mode="after")
    def check_references(self) -> Self:
        for values in (self.activities, self.sources, self.knowledge):
            if len({item.id for item in values}) != len(values):
                raise ValueError("IDs must be unique within each collection")
        sources = {item.id: item for item in self.sources}
        if not self.illustrative and any(item.kind == "illustrative" for item in self.sources):
            raise ValueError("illustrative sources require an illustrative workshop")
        for item in self.knowledge:
            if item.source_id not in sources:
                raise ValueError(f"unknown source {item.source_id}")
        knowledge_ids = {item.id for item in self.knowledge}
        for activity in self.activities:
            if len({step.id for step in activity.steps}) != len(activity.steps):
                raise ValueError(f"duplicate step IDs in {activity.id}")
            for step in activity.steps:
                if not set(step.knowledge_ids) <= knowledge_ids:
                    raise ValueError(f"unknown knowledge reference in {activity.id}/{step.id}")
        return self
