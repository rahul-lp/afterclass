from contextlib import asynccontextmanager

from httpx2 import Timeout
from openai import AsyncOpenAI
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db import create_database
from app.modules.identity.api import identity_routes
from app.modules.instruction.api import workshop_routes
from app.modules.instruction.persistence import SqlWorkshopRepository, WorkshopRow
from app.modules.instruction.service import WorkshopService
from app.modules.learning.api import learning_routes
from app.modules.learning.demo import seed_demo
from app.modules.voice.answers import answer_question, ignore_inspection
from app.modules.voice.diagrams import Diagrams
from app.modules.voice.reasoning import OpenAI, ProviderFailure
from app.modules.voice.api import voice_routes
from app.modules.voice.settings import VoiceSettings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = create_database(settings.database_url)
    sessions = sessionmaker(engine)
    voice = VoiceSettings.from_env()
    sdk = AsyncOpenAI(api_key=voice.openai_key, timeout=Timeout(26, connect=8), max_retries=0) if voice.openai_key else None
    ai = OpenAI(sdk) if sdk else None
    recall_ai = OpenAI(sdk.with_options(timeout=Timeout(18, connect=5))) if sdk else None
    diagrams = Diagrams(voice, sessions, ai)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            try:
                await diagrams.close()
            finally:
                try:
                    if sdk:
                        await sdk.close()
                finally:
                    engine.dispose()

    api = FastAPI(title="AfterClass", lifespan=lifespan)
    workshops = SqlWorkshopRepository(sessions)
    api.include_router(workshop_routes(WorkshopService(workshops)))

    async def workshop_answer(workshop, question, recent):
        try:
            return await answer_question(
                recall_ai, voice.reasoning_model, workshop, question, recent,
                "auto", ignore_inspection,
            )
        except ProviderFailure as error:
            raise HTTPException(503, detail="The workshop coach is temporarily unavailable. Try again.") from error

    def populate_demo(db: Session, learner_id: str, profile: str) -> None:
        seed_demo(db, workshops, learner_id, profile)

    local_demo = populate_demo if settings.demo_profiles and not settings.secure_session_cookie else None
    api.include_router(identity_routes(sessions, secure=settings.secure_session_cookie, seed_demo=local_demo))
    api.include_router(learning_routes(workshops, sessions, workshop_answer if recall_ai else None))
    api.include_router(voice_routes(workshops, sessions, voice, diagrams, ai))

    @api.get("/healthz", include_in_schema=False)
    def health():
        try:
            with Session(engine) as db:
                if db.scalar(select(WorkshopRow.id).limit(1)):
                    return {"status": "ok"}
        except SQLAlchemyError:
            pass
        return JSONResponse({"status": "unavailable"}, status_code=503)

    return api


app = create_app()
