import asyncio
import logging
import re
from time import monotonic
from uuid import uuid4
from urllib.parse import urlsplit

from openai import APIError
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session, sessionmaker
from websockets.exceptions import InvalidStatus, WebSocketException

from app.modules.instruction.repository import WorkshopRepository
from app.modules.identity.service import existing_learner
from app.modules.learning.models import Missing
from app.modules.learning.persistence import SqlLearningRepository
from app.modules.learning.wrap import get_wrap

from .b3 import Native, offer
from .coaching import Coach
from .diagrams import Diagrams
from .live_recall import LiveRecall, recall_setup
from .practice_context import practice_startup
from .reasoning import OpenAI, ProviderFailure, compose, provider_failure
from .settings import VoiceSettings

LOGGER = logging.getLogger("uvicorn.error.afterclass.voice")


def voice_routes(workshops: WorkshopRepository, sessions: sessionmaker[Session],
                 settings: VoiceSettings, diagrams: Diagrams, ai: OpenAI | None):
    router = APIRouter(prefix="/api/v1/voice", tags=["voice"])

    @router.get("/status")
    def status():
        return {"pipeline": settings.pipeline, "unavailable": settings.unavailable, "inspect": settings.inspect}

    def visual_target(request: Request, practice_id: str, step: str, revision: int):
        with sessions() as db:
            learner = existing_learner(db, request)
            if not learner:
                raise HTTPException(401)
            practice = SqlLearningRepository(db, learner).practice(practice_id)
            if not practice:
                raise HTTPException(404)
        authored = next((item for item in practice.steps if item["id"] == step), None)
        return learner, practice, authored if revision == practice.plan_revision else None

    @router.get("/practices/{practice_id}/visual")
    async def practice_visual(request: Request, practice_id: str, step: str, revision: int, state: bool = False):
        learner, practice, authored = visual_target(request, practice_id, step, revision)
        if authored is None:
            return {"status": "stale"} if state else None
        return diagrams.state(learner, practice, authored) if state else diagrams.cached(practice, authored)

    @router.post("/practices/{practice_id}/visual")
    async def generate_visual(request: Request, practice_id: str, step: str, revision: int, retry: bool = False):
        learner, practice, authored = visual_target(request, practice_id, step, revision)
        if authored is None:
            return {"status": "stale"}
        return diagrams.request(learner, practice, authored, prefetch_next=True, retry=retry)

    @router.websocket("/socket")
    async def socket(browser: WebSocket):
        try:
            origin = urlsplit(browser.headers.get("origin", ""))
        except ValueError:
            await browser.close(code=1008)
            return
        if origin.scheme not in {"http", "https"} or origin.netloc != browser.headers.get("host"):
            await browser.close(code=1008)
            return
        with sessions() as db:
            learner = existing_learner(db, browser)
        if not learner:
            await browser.close(code=1008)
            return

        await browser.accept()
        if settings.unavailable or ai is None:
            await browser.send_json({"type": "notice", "detail": settings.unavailable})
            await browser.close(code=1008)
            return
        workshop = browser.query_params.get("workshop", "")
        practice = browser.query_params.get("practice")

        coach = Coach(browser, settings, ai, sessions, workshops, learner, workshop, practice,
                      browser.query_params.get("inspect") == "1", diagrams,
                      browser.query_params.get("parent") or None)
        supplied_id = browser.query_params.get("connection", "")
        coach.connection_id = supplied_id if re.fullmatch(r"[0-9a-f-]{36}", supplied_id) else str(uuid4())
        started = monotonic()
        LOGGER.info("voice session started connection=%s", coach.connection_id)

        def startup(stage, **fields):
            LOGGER.info("voice startup connection=%s stage=%s server_ms=%s %s",
                        coach.connection_id, stage, coach.elapsed_ms(),
                        " ".join(f"{key}={value}" for key, value in fields.items()))
            coach.diagnostic(stage, **fields)

        try:
            catalogue, _ = coach.snapshot()
            recent = []
            if coach.recall_parent:
                with sessions() as db:
                    recent = coach.service(db).recall_context(workshop, coach.recall_parent)
            async with asyncio.timeout(30 * 60):
                async with asyncio.timeout(15):
                    message = await browser.receive_json()
                    if not isinstance(message, dict):
                        raise ProviderFailure("A valid WebRTC offer is required.")
                    sdp = message.get("sdp")
                    if message.get("type") != "offer" or not isinstance(sdp, str) or len(sdp) > 32_000 or not sdp.startswith("v=0"):
                        raise ProviderFailure("A valid WebRTC offer is required.")
                    startup("offer_received")
                    snapshot_started = monotonic()
                    if not practice:
                        prompt, fragments, history = recall_setup(catalogue, recent)
                        startup("snapshot_ready", duration_ms=round((monotonic() - snapshot_started) * 1000))
                        if coach.inspect_enabled:
                            await coach.inspect("session", {"stage": "composition", "operation": "GPT-Live Q&A",
                                                           "prompt": prompt, "fragments": fragments, "input": history})
                        provider_id, answer = await offer(ai, settings, sdp, recall=(prompt, history), startup=startup)
                        native = LiveRecall(coach, provider_id)
                    else:
                        catalogue, attempt = coach.snapshot()
                        viewed = (browser.query_params.get("viewed_step")
                                  if browser.query_params.get("plan_revision") == str(attempt.plan_revision) else None)
                        with sessions() as db:
                            previous = (coach.service(db).history.prior_learning(workshop, attempt.activity_id)
                                        if attempt.prior_journal_id else None)
                            review = (get_wrap(coach.service(db), attempt)
                                      if attempt.status in {"completed", "partial"} else None)
                            history = practice_startup(db, catalogue, attempt, viewed,
                                                       previous[0] if previous else None, wrap=review)
                        startup("snapshot_ready", duration_ms=round((monotonic() - snapshot_started) * 1000))
                        if coach.inspect_enabled:
                            prompt, fragments = compose("conversation/practice-live.md")
                            await coach.inspect("session", {"stage": "composition", "operation": "GPT-Live Practice",
                                                           "prompt": prompt, "fragments": fragments, "input": history})
                        provider_id, answer = await offer(ai, settings, sdp, practice_input=history, startup=startup)
                        if viewed:
                            coach.set_view({"step_id": viewed, "plan_revision": attempt.plan_revision})
                        native = Native(coach, provider_id, initial_practice=attempt, initial_wrap=review)
                await native.run(answer)
        except WebSocketDisconnect as error:
            LOGGER.info("voice browser disconnected connection=%s code=%s", coach.connection_id, error.code)
            return
        except APIError as error:
            await coach.send("notice", detail=str(provider_failure(error, "live.sideband")))
        except (ProviderFailure, Missing) as error:
            await coach.send("notice", detail=str(error))
        except (WebSocketException, TimeoutError, OSError, ValueError) as error:
            status_code = error.response.status_code if isinstance(error, InvalidStatus) else None
            LOGGER.warning("voice disconnected connection=%s error=%s status=%s",
                           coach.connection_id, type(error).__name__, status_code)
            await coach.send("notice", detail=(
                f"The voice provider rejected the connection (HTTP {status_code}). Check credentials and model access."
                if status_code else "The voice connection closed. Start voice again to reconnect."
            ))
        finally:
            await coach.close()
            LOGGER.info("voice session finished connection=%s elapsed_ms=%d",
                        coach.connection_id, (monotonic() - started) * 1000)

    return router
