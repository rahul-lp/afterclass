from time import time
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .models import Conflict

TimerAction = Literal["start", "pause", "resume", "stop", "lookup"]
Duration = Annotated[int, Field(strict=True, ge=1, le=86400)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
PresetId = Annotated[str, StringConstraints(min_length=1, max_length=80)]


class TimerCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: TimerAction = Field(description=(
        "start creates a countdown; pause freezes it; resume continues it; stop ends it; "
        "lookup reads the current countdown without changing it."
    ))
    duration_seconds: Duration | None = Field(description="Custom duration in seconds for start. Null when using a preset or when the action is not start.")
    label: Label | None = Field(description="Optional label for a custom start. Null when using a preset or when the action is not start.")
    preset_id: PresetId | None = Field(description="An authored timer ID from the current step for start, or null. Never invent an ID.")


class TimerRequest(TimerCommand):
    revision: Annotated[int, Field(ge=0)]


def now_ms() -> int:
    return round(time() * 1000)


def timer_snapshot(data: dict | None, practice_status: str, now: int) -> dict:
    if data is None:
        return {"revision": 0, "status": "idle", "run_id": None, "label": None,
                "remaining_ms": 0, "sampled_at_ms": now}
    status = data["status"]
    remaining = data["remaining_ms"]
    if status == "running":
        remaining = max(0, data["deadline_ms"] - now)
        status = "running" if remaining else "expired"
    if practice_status in {"completed", "partial", "abandoned"} and status in {"running", "paused"}:
        status = "stopped"
    return {"revision": data["revision"], "status": status, "run_id": data["run_id"], "label": data["label"],
            "remaining_ms": remaining if status in {"running", "paused"} else 0, "sampled_at_ms": now}


def apply_timer(data: dict | None, practice_status: str, step: dict, command: TimerCommand, now: int) -> tuple[dict | None, str]:
    snapshot = timer_snapshot(data, practice_status, now)
    status = snapshot["status"]
    action = command.action
    if practice_status not in {"active", "paused"}:
        raise Conflict("Timers are available during guided practice.")
    if action == "start":
        if status in {"running", "paused"}:
            return data, "already_active"
        if command.preset_id is not None:
            preset = next((item for item in step.get("timer_presets", []) if item["id"] == command.preset_id), None)
            if preset is None or command.duration_seconds is not None:
                raise Conflict("Choose a timer preset from the current step or provide a custom duration.")
            duration, label = preset["duration_seconds"], preset["label"]
        elif command.duration_seconds is not None:
            duration, label = command.duration_seconds, command.label or "Timer"
        else:
            raise Conflict("Choose a timer preset or provide a duration in seconds.")
        return {"run_id": str(uuid4()), "revision": snapshot["revision"] + 1, "label": label,
                "status": "running", "remaining_ms": duration * 1000, "deadline_ms": now + duration * 1000,
                "cue_claimed": False}, "started"
    if data is None or (status, action) not in {("running", "pause"), ("paused", "resume"),
                                                  ("running", "stop"), ("paused", "stop")}:
        return data, "no_change"
    next_status, result = {"pause": ("paused", "paused"), "resume": ("running", "resumed"),
                           "stop": ("stopped", "stopped")}[action]
    remaining = snapshot["remaining_ms"] if action != "stop" else 0
    return {**data, "revision": data["revision"] + 1, "status": next_status, "remaining_ms": remaining,
            "deadline_ms": now + remaining if action == "resume" else None}, result
