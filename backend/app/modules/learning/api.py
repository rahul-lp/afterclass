import hashlib
import secrets
from collections.abc import Awaitable, Callable, Iterator
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, WebSocket
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.identity.persistence import LearnerRow
from app.modules.instruction.models import Workshop
from app.modules.instruction.repository import WorkshopRepository
from .models import Conflict, Missing
from .persistence import SqlLearningRepository, learner_for_token
from .service import LearningService
from .wrap import WrapCommand, apply_wrap, view_wrap

COOKIE = "afterclass_learner"
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
ReflectionText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class Question(BaseModel):
    question: Annotated[ShortText, Field(min_length=1)]
    parent_id: Annotated[str, Field(min_length=36, max_length=36)] | None = None


class Start(BaseModel):
    activity_id: Annotated[str, Field(min_length=1, max_length=80)]


class EquipmentCheck(BaseModel):
    version: Annotated[int, Field(ge=0)]
    selected: Annotated[list[ShortText], Field(max_length=100)]


class Prepare(BaseModel):
    version: Annotated[int, Field(ge=0)]
    context: ShortText = ""
    focus: ShortText | None = None


class CompleteStep(BaseModel):
    version: Annotated[int, Field(ge=0)]
    step_id: Annotated[str, Field(min_length=1, max_length=80)]


class Transition(BaseModel):
    version: Annotated[int, Field(ge=0)]
    action: Literal["pause", "resume", "finish-early", "abandon"]
    note: ShortText = ""


class RevisedStep(BaseModel):
    id: Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80)]
    title: Annotated[ShortText, Field(min_length=1)]
    instruction: Annotated[ReflectionText, Field(min_length=1)]
    checkpoint: ShortText | None = None


class RevisePlan(BaseModel):
    version: Annotated[int, Field(ge=0)]
    pending_steps: Annotated[list[RevisedStep], Field(min_length=1, max_length=100)]
    reason: Annotated[ShortText, Field(min_length=1)]


class SaveJournal(BaseModel):
    reflection: ReflectionText
    improvement_focus: ShortText = ""


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def existing_learner(db: Session, request: Request | WebSocket) -> str | None:
    token = request.cookies.get(COOKIE, "")
    if len(token) != 43:
        return None
    return db.scalar(select(LearnerRow.id).where(LearnerRow.token_hash == digest(token)))


def learning_routes(
    workshops: WorkshopRepository, sessions: sessionmaker[Session],
    answerer: Callable[[Workshop, str, list[dict]], Awaitable[dict]] | None = None,
    *, secure_session_cookie: bool = False,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/learning", tags=["learning"])

    def service(request: Request) -> Iterator[LearningService]:
        with sessions() as db:
            learner = existing_learner(db, request)
            if learner is None:
                raise HTTPException(401, detail="Open the workshop to initialize your session.")
            try:
                yield LearningService(workshops, SqlLearningRepository(db, learner))
                db.commit()
            except Missing as error:
                raise HTTPException(404, detail=str(error)) from error
            except Conflict as error:
                raise HTTPException(409, detail=str(error)) from error

    # Function scope commits before the response is sent.
    dependency = Depends(service, scope="function")

    @router.post("/identity", status_code=204)
    def identity(request: Request, response: Response):
        with sessions.begin() as db:
            if existing_learner(db, request) is None:
                token = secrets.token_urlsafe(32)
                learner_for_token(db, digest(token))
                response.set_cookie(
                    COOKIE, token, max_age=60 * 60 * 24 * 365, httponly=True, samesite="lax",
                    secure=secure_session_cookie or request.url.scheme == "https",
                )

    @router.get("/workshops/{workshop_id}")
    def overview(workshop_id: str, learning: LearningService = dependency):
        return learning.overview(workshop_id)

    @router.post("/workshops/{workshop_id}/recall", status_code=201)
    async def ask(workshop_id: str, body: Question, request: Request):
        with sessions.begin() as db:
            learner = existing_learner(db, request)
            if learner is None:
                raise HTTPException(401, detail="Open the workshop to initialize your session.")
            repository = SqlLearningRepository(db, learner)
            try:
                learning = LearningService(workshops, repository)
                if answerer is None:
                    return learning.ask(workshop_id, body.question, body.parent_id)
                workshop = learning.workshop(workshop_id)
                recent = learning.recall_context(workshop_id, body.parent_id)
            except Missing as error:
                raise HTTPException(404, detail=str(error)) from error
        answer = await answerer(workshop, body.question, recent)
        with sessions.begin() as db:
            citations = answer["citations"]
            return SqlLearningRepository(db, learner).save_recall(
                workshop_id, body.question, citations[0] if citations else None, answer, parent_id=body.parent_id,
            )

    @router.post("/workshops/{workshop_id}/practices", status_code=201)
    def start(workshop_id: str, body: Start, learning: LearningService = dependency):
        return learning.start(workshop_id, body.activity_id)

    @router.get("/practices/{practice_id}")
    def get(practice_id: str, learning: LearningService = dependency):
        return learning.view(practice_id)

    @router.put("/practices/{practice_id}/equipment")
    def check_equipment(practice_id: str, body: EquipmentCheck, learning: LearningService = dependency):
        return learning.check_equipment(practice_id, body.version, body.selected)

    @router.post("/practices/{practice_id}/prepare")
    def prepare(practice_id: str, body: Prepare, learning: LearningService = dependency):
        return learning.prepare(practice_id, body.version, body.context, body.focus)

    @router.post("/practices/{practice_id}/complete-step")
    def complete_step(practice_id: str, body: CompleteStep, learning: LearningService = dependency):
        return learning.complete_step(practice_id, body.version, body.step_id)

    @router.post("/practices/{practice_id}/transition")
    def transition(practice_id: str, body: Transition, learning: LearningService = dependency):
        return learning.transition(practice_id, body.version, body.action, body.note)

    @router.post("/practices/{practice_id}/revise-plan")
    def revise_plan(practice_id: str, body: RevisePlan, learning: LearningService = dependency):
        steps = [step.model_dump() for step in body.pending_steps]
        return learning.revise(practice_id, body.version, steps, body.reason)

    @router.get("/practices/{practice_id}/reflection")
    def reflection(practice_id: str, learning: LearningService = dependency):
        return view_wrap(learning, learning.get(practice_id))

    @router.post("/practices/{practice_id}/reflection")
    def reflect(practice_id: str, body: WrapCommand, learning: LearningService = dependency):
        practice = learning.get(practice_id)
        apply_wrap(learning, practice, body)
        return view_wrap(learning, practice)

    @router.put("/practices/{practice_id}/journal")
    def journal(practice_id: str, body: SaveJournal, learning: LearningService = dependency):
        return learning.journal(practice_id, body.reflection, body.improvement_focus)

    return router
