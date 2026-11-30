"""Generate and cache diagrams independently of either voice connection."""

import asyncio
import hashlib
import json
import logging
from collections import OrderedDict
from dataclasses import dataclass
from time import monotonic
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.modules.learning.models import Practice
from app.modules.learning.persistence import SqlLearningRepository

from .answers import ignore_inspection
from .persistence import VisualRow
from .reasoning import Diagram, Inspect, OpenAI, ProviderFailure
from .settings import VoiceSettings
from .svg import inspect_svg

LOGGER = logging.getLogger(__name__)
JobKey = tuple[str, str, int, str]


def fingerprint(step: dict) -> str:
    return hashlib.sha256(json.dumps(step, sort_keys=True).encode()).hexdigest()


@dataclass
class Job:
    task: asyncio.Task
    prefetch_next: bool
    background: bool


class Diagrams:
    def __init__(self, settings: VoiceSettings, sessions: sessionmaker[Session], ai: OpenAI | None):
        self.settings, self.sessions, self.ai = settings, sessions, ai
        self.jobs: dict[JobKey, Job] = {}
        self.failures: OrderedDict[JobKey, bool] = OrderedDict()
        self.slots = asyncio.Semaphore(3)
        self.stopping = False

    @staticmethod
    def key(learner: str, practice: Practice, step: dict) -> JobKey:
        return learner, practice.id, practice.plan_revision, step["id"]

    def cached(self, practice: Practice, step: dict) -> dict | None:
        with self.sessions() as db:
            row = db.get(VisualRow, (practice.id, step["id"], fingerprint(step)))
            if row:
                return {"step_id": step["id"], "plan_revision": practice.plan_revision,
                        "svg": row.svg, "alt": row.alt}
        return None

    def state(self, learner: str, practice: Practice, step: dict) -> dict:
        cached = self.cached(practice, step)
        if cached:
            return {"status": "ready", "visual": cached}
        key = self.key(learner, practice, step)
        if self.ai is None or practice.status not in {"active", "paused"}:
            return {"status": "disabled"}
        if key in self.jobs:
            return {"status": "pending"}
        return {"status": "unavailable" if key in self.failures else "idle"}

    def request(self, learner: str, practice: Practice, step: dict, *, prefetch_next: bool = False,
                background: bool = False, retry: bool = False, inspect: Inspect = ignore_inspection) -> dict:
        state = self.state(learner, practice, step)
        key = self.key(learner, practice, step)
        status = state["status"]
        if status == "ready":
            if prefetch_next:
                self.prefetch(learner, practice, step["id"])
        elif status == "pending":
            job = self.jobs[key]
            job.prefetch_next |= prefetch_next
            job.background &= background
        elif status == "idle" or (status == "unavailable" and (retry or (self.failures.get(key) and not background))):
            if self.stopping or len(self.jobs) >= 30:
                return {"status": "unavailable"}
            # Leave room for visible diagrams and do not let speculative work queue indefinitely.
            if background and (len(self.jobs) >= 3 or any(
                entry[:2] == key[:2] and job.background for entry, job in self.jobs.items()
            )):
                return state
            self.failures.pop(key, None)
            self.jobs[key] = Job(asyncio.create_task(self.draw(key, step, inspect)), prefetch_next, background)
            return {"status": "pending"}
        return state

    def prefetch(self, learner: str, practice: Practice, current_id: str):
        current = practice.completed_steps
        if (practice.status == "active" and current + 1 < len(practice.steps)
                and practice.steps[current]["id"] == current_id):
            self.request(learner, practice, practice.steps[current + 1], background=True)

    async def wait_for(self, learner: str, practice: Practice, step: dict) -> dict | None:
        job = self.jobs.get(self.key(learner, practice, step))
        return await asyncio.shield(job.task) if job else self.cached(practice, step)

    def current(self, db: Session, key: JobKey, step: dict) -> Practice | None:
        learner, practice_id, revision, step_id = key
        practice = SqlLearningRepository(db, learner).practice(practice_id)
        if (practice and practice.plan_revision == revision and practice.status in {"active", "paused"}
                and any(item["id"] == step_id and item == step for item in practice.steps)):
            return practice
        return None

    async def draw(self, key: JobKey, step: dict, inspect: Inspect) -> dict | None:
        learner, practice_id, revision, step_id = key
        trace = str(uuid4())
        started = monotonic()
        outcome = "stale"
        try:
            try:
                async with self.slots:
                    with self.sessions() as db:
                        if not self.current(db, key, step):
                            return None
                    if self.ai is None:
                        return None
                    outcome = "provider_error"
                    for attempt in range(2):
                        result = await self.ai.structured(
                            self.settings.visual_model or self.settings.reasoning_model, Diagram,
                            ("presentation/diagram.md",), {"step": step, "repair": bool(attempt)}, inspect,
                        )
                        svg, diagnostic = inspect_svg(result.svg)
                        if svg:
                            break
                        outcome = diagnostic["reason"]
                        await inspect({"stage": "orchestration", "operation": "svg_validation", **diagnostic})
                        if outcome not in {"svg_xml_directive", "svg_malformed_xml"}:
                            return None
                if not svg:
                    return None
            except ProviderFailure:
                return None
            outcome = "stale"
            with self.sessions.begin() as db:
                if not self.current(db, key, step):
                    return None
                db.merge(VisualRow(practice_id=practice_id, step_id=step_id, fingerprint=fingerprint(step),
                                   svg=svg, alt=result.alt))
            outcome = "ready"
            return {"step_id": step_id, "plan_revision": revision, "svg": svg, "alt": result.alt}
        except SQLAlchemyError:
            outcome = "storage_error"
            return None
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        finally:
            job = self.jobs.pop(key)
            LOGGER.info("diagram trace=%s practice=%s step=%s revision=%d background=%s outcome=%s elapsed_ms=%d",
                        trace, practice_id, step_id, revision, job.background, outcome, (monotonic() - started) * 1000)
            if outcome not in {"ready", "stale", "cancelled"}:
                self.failures[key] = job.background
                if len(self.failures) > 256:
                    self.failures.popitem(last=False)
            if job.prefetch_next and not self.stopping and outcome not in {"stale", "cancelled"}:
                try:
                    with self.sessions() as db:
                        latest = self.current(db, key, step)
                    if latest:
                        self.prefetch(learner, latest, step_id)
                except SQLAlchemyError:
                    LOGGER.warning("diagram prefetch skipped trace=%s reason=storage_error", trace)

    async def close(self):
        self.stopping = True
        jobs = [job.task for job in self.jobs.values()]
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        self.jobs.clear()
