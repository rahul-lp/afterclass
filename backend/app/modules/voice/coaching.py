import asyncio
import logging
from collections import deque
from dataclasses import asdict
from time import monotonic
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from starlette.websockets import WebSocket, WebSocketDisconnect
from websockets.exceptions import WebSocketException

from app.modules.instruction.repository import WorkshopRepository
from app.modules.learning.models import Conflict, Missing, Practice
from app.modules.learning.persistence import ObservationRow, SqlLearningRepository
from app.modules.learning.recall import citation_for
from app.modules.learning.service import LearningService
from app.modules.learning.timer import TimerCommand
from app.modules.learning.wrap import WrapCommand, apply_wrap, get_wrap, view_wrap

from .answers import (
    LANGUAGE_INDEX, candidates, source_context, spoken, workshop_brief, workshop_facts,
)
from .diagrams import Diagrams
from .ending import IMMEDIATE, message
from .luna_chain import LunaChain
from .practice_context import active_step, practice_context, practice_screen
from .reasoning import Decision, OpenAI, ProviderFailure, WrapDecision, strict_schema
from .response_tools import ResponseTool, Tools, read_tool
from .settings import VoiceSettings

LOGGER = logging.getLogger(__name__)

COMMAND_COPY = {
    "prepare": ("Ready to begin.", "तैयारी हो गई।", "Ready hain, shuru karte hain."),
    "complete": ("Step marked done.", "यह चरण पूरा हुआ।", "Yeh step complete hai."),
    "pause": ("Practice paused.", "अभ्यास रोक दिया है।", "Practice pause kar di."),
    "resume": ("Practice resumed.", "अभ्यास फिर से शुरू है।", "Practice resume ho gayi."),
    "finish-early": ("Your progress is saved.", "आपकी प्रगति सहेज ली है।", "Aapki progress save ho gayi."),
    "revise": ("I’ve updated the remaining steps.", "बाकी चरण बदल दिए हैं।", "Baaki steps update kar diye."),
}
STALE = ("The practice has moved on. Check the current step before continuing.",
         "अभ्यास आगे बढ़ चुका है। आगे बढ़ने से पहले मौजूदा चरण देख लें।",
         "Practice aage badh gayi hai. Pehle current step dekh lein.")
CHECK_STEP = ("Have you finished the current step, or would you like help with it?",
              "क्या यह चरण पूरा हो गया या इसमें मदद चाहिए?",
              "Current step ho gaya ya ismein help chahiye?")
REJECTED = ("I couldn’t make that change. Tell me what you’d like to do with this step.",
            "मैं यह बदलाव नहीं कर सका। बताइए, इस चरण में आप क्या करना चाहेंगे?",
            "Yeh change nahi hua. Is step mein aap kya karna chahenge?")


def step_guidance(practice):
    step = active_step(practice)
    if practice and practice.status == "active" and step:
        return spoken(step["instruction"], limit=145)
    return None


class Coach:
    def __init__(
        self, browser: WebSocket, settings: VoiceSettings, ai: OpenAI,
        sessions: sessionmaker[Session], workshops: WorkshopRepository,
        learner: str, workshop_id: str, practice_id: str | None, inspect: bool,
        diagrams: Diagrams, recall_parent: str | None,
    ):
        self.browser, self.settings, self.ai = browser, settings, ai
        self.sessions, self.workshops = sessions, workshops
        self.learner, self.workshop_id, self.practice_id = learner, workshop_id, practice_id
        self.luna_chain = LunaChain(ai.client) if practice_id and settings.luna_chaining else None
        self.diagrams = diagrams
        self.recall_parent = recall_parent if practice_id is None else None
        self.inspect_enabled = inspect and settings.inspect
        self.connection_id = ""
        self.started_at = monotonic()
        self.diagnostic_events: deque[dict] = deque(maxlen=240)
        self.diagnostic_task: asyncio.Task | None = None
        self.generation = 0
        self.muted = False
        self.expired_timer_lookup: str | None = None
        self.closing = False
        self.ended = False
        self.closed_signal = asyncio.Event()
        self.timer_changed = asyncio.Event()
        self.close_timer: asyncio.Task | None = None
        self.announced_wrap = False
        self.language = "en"
        self.turns: set[asyncio.Task] = set()
        self.visual_task: asyncio.Task | None = None
        self.delivery_task: asyncio.Task | None = None
        self.delivery_entry: tuple[int, dict] | None = None
        self.dialogue: list[dict] = []
        self.viewed_step: tuple[int, str] | None = None
        self.send_lock = asyncio.Lock()

    def service(self, db: Session) -> LearningService:
        return LearningService(self.workshops, SqlLearningRepository(db, self.learner))

    async def send(self, kind: str, **fields):
        async with self.send_lock:
            await self.browser.send_json({"type": kind, **fields})

    async def inspect(self, trace: str, data: dict):
        if self.inspect_enabled:
            await self.send("inspect", trace=trace, **data)

    def diagnostic(self, stage: str, **fields):
        if not self.inspect_enabled:
            return
        self.diagnostic_events.append({
            "stage": stage, "connection": self.connection_id, "generation": self.generation,
            "server_ms": self.elapsed_ms(), **fields,
        })
        if not self.diagnostic_task or self.diagnostic_task.done():
            self.diagnostic_task = asyncio.create_task(self.flush_diagnostics())

    def elapsed_ms(self, at: float | None = None) -> int:
        return round(((monotonic() if at is None else at) - self.started_at) * 1000)

    async def flush_diagnostics(self):
        try:
            while self.diagnostic_events:
                await asyncio.sleep(0.08)
                events = list(self.diagnostic_events)
                self.diagnostic_events.clear()
                await self.send("voice_diagnostics", events=events)
        except (WebSocketDisconnect, RuntimeError, OSError):
            self.diagnostic_events.clear()

    async def interrupt(self):
        self.generation += 1
        if self.delivery_task and not self.delivery_task.done():
            self.delivery_task.cancel()
        await self.send("audio_stop", generation=self.generation)

    async def close(self):
        tasks = [*self.turns]
        if self.diagnostic_task:
            tasks.append(self.diagnostic_task)
        if self.visual_task:
            tasks.append(self.visual_task)
        if self.close_timer:
            tasks.append(self.close_timer)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self.luna_chain:
            await self.luna_chain.close()

    def luna_options(self, generation: int, timer_revision: int | None = None) -> dict:
        tools = [read_tool(
            "get_practice_history",
            "Read the learner's saved practice history for this workshop. Use for questions about "
            "completed counts, previous attempts, observations, journals, or next-session plans.",
            self.practice_history,
        )]
        if timer_revision is not None:
            tools.append(ResponseTool(
                "practice_timer",
                "Control or read the current practice countdown. One running or paused timer at a time. "
                "Use an explicit duration or a preset from the active step for start. "
                "If another timer is active, explain the conflict and ask before stopping it.",
                strict_schema(TimerCommand),
                lambda args: self.change_timer(args, timer_revision),
            ))
        return {"chain": self.luna_chain,
                "current": lambda: generation == self.generation and not self.closing,
                "tool": Tools(*tools)}

    def change_timer(self, args: dict, revision: int) -> dict:
        try:
            command = TimerCommand.model_validate(args)
        except ValueError:
            return {"status": "error", "reason": "invalid_timer_request"}
        try:
            with self.sessions.begin() as db:
                result = self.service(db).history.change_timer(self.practice_id, command, revision)
        except Conflict as error:
            return {"status": "error", "reason": str(error)}
        except (Missing, SQLAlchemyError):
            return {"status": "error", "reason": "timer_unavailable"}
        if command.action != "lookup":
            self.timer_changed.set()
        elif result["timer"]["status"] == "expired":
            self.expired_timer_lookup = result["timer"]["run_id"]
        return {"status": "ok", **result}

    def practice_history(self) -> dict:
        try:
            with self.sessions() as db:
                return {"status": "ok", **self.service(db).practice_history(self.workshop_id, self.practice_id)}
        except (Missing, SQLAlchemyError) as error:
            LOGGER.info("Practice history unavailable reason=%s", type(error).__name__)
            return {"status": "error", "reason": "history_unavailable"}

    def launch(self, text: str, deliver, generation: int, *, language_hint=None, accepted=None, diagnostics=None,
               live_answered=None, no_speech=None):
        if self.closing:
            return
        if len(self.turns) >= 3:
            for task in self.turns:
                if not task.done():
                    task.cancel()
        task = asyncio.create_task(self.turn(text[:4200], deliver, generation, language_hint, accepted, diagnostics,
                                             live_answered, no_speech))
        self.track_turn(task)

    def track_turn(self, task):
        self.turns.add(task)

        def done(finished):
            self.turns.discard(finished)
            if not finished.cancelled() and (error := finished.exception()):
                LOGGER.warning("Voice task ended with %s", type(error).__name__)

        task.add_done_callback(done)

    def snapshot(self):
        with self.sessions() as db:
            learning = self.service(db)
            workshop = learning.workshop(self.workshop_id)
            practice = learning.get(self.practice_id) if self.practice_id else None
            if practice and practice.workshop_id != self.workshop_id:
                raise Missing("Practice not found")
            return workshop, practice

    async def turn(self, text: str, deliver, generation: int, language_hint=None, accepted=None, diagnostics=None,
                   live_answered=None, no_speech=None):
        trace = str(uuid4())

        async def inspect(data):
            if diagnostics and data["stage"] == "decision_retry":
                diagnostics("luna_validation_retry")
            if data["stage"] == "invocation" and isinstance(data.get("validated"), dict):
                proposal = data["validated"]
                self.diagnostic("luna_proposal", generation=generation, trace=trace, operation=data["operation"],
                                speech=proposal.get("speech"), card=proposal.get("card"),
                                next_question=proposal.get("next_question"))
            if diagnostics and data["stage"] == "invocation":
                usage = data.get("usage") or {}
                input_details = usage.get("input_tokens_details") or {}
                diagnostics("luna_result", operation=data["operation"], valid=data.get("validated") is not False,
                            model_ms=data.get("latency_ms"), input_tokens=usage.get("input_tokens"),
                            cached_tokens=input_details.get("cached_tokens"), output_tokens=usage.get("output_tokens"),
                            transport=data.get("transport"), chained=data.get("chained"),
                            input_bytes=data.get("input_bytes"), chain_reseeded=data.get("chain_reseeded", False),
                            chain_fallback=data.get("chain_fallback", False), tool=data.get("tool"))
            if diagnostics and data["stage"] == "orchestration" and "policy" in data:
                diagnostics("coach_policy", policy=data["policy"])
            if diagnostics and data["stage"] == "orchestration" and data["operation"] == "wrap_turn":
                diagnostics("wrap_output", action=data["action"], stage_before=data["stage_before"],
                            stage_after=data["stage_after"], version_before=data["version_before"],
                            version_after=data["version_after"], speech_chars=len(data["spoken"]))
            await self.inspect(trace, data)

        try:
            if IMMEDIATE.fullmatch(text.strip()):
                if generation == self.generation:
                    if accepted:
                        accepted()
                    await self.end_voice()
                return
            if diagnostics:
                diagnostics("luna_turn_started")
            workshop, practice = self.snapshot()
            if practice and practice.status in {"completed", "partial"}:
                await self.wrap_turn(workshop, practice, text, deliver, generation, accepted, inspect, no_speech)
                return
            if practice is None:
                return

            with self.sessions() as db:
                context = practice_context(db, practice)
                timer = self.service(db).history.timer(practice.id)
            context["timer"] = {key: timer[key] for key in ("status", "label", "revision")}
            viewed_id = self.viewed_step_id(practice)
            context["screen"] = practice_screen(practice, viewed_id)["screen"]
            if viewed_id and context["screen"] == "practice_step":
                context["viewed_step"] = next(
                    (item for item in practice.steps if item["id"] == viewed_id), None,
                )
            activity = next((item for item in workshop.activities if item["id"] == practice.activity_id), None)
            if activity:
                context["activity_setup"] = {
                    key: activity[key] for key in ("description", "materials", "equipment")
                }
            items = candidates(
                workshop, text, self.dialogue, context["current_step"], viewed_step=context.get("viewed_step"),
                upcoming_step=(next(iter(context["upcoming_steps"]), None)
                               if context["screen"] == "practice_step" else None),
                limit=self.settings.practice_source_limit,
            )
            decision = await self.ai.structured(
                self.settings.reasoning_model, Decision, ("coaching/luna-practice.md",),
                {"workshop": workshop.summary.title, "workshop_facts": workshop_facts(workshop),
                 "workshop_brief": workshop_brief(workshop, practice.activity_id), "sources": source_context(items),
                 "practice": context, "recent": self.dialogue[-12:], "language": self.language,
                 "recognition_language_hint": language_hint, "utterance": text}, inspect,
                **self.luna_options(generation, timer["revision"] if practice.status in {"active", "paused"} else None),
            )
            current = generation == self.generation and not self.closing
            if not self.closing:
                self.record_observations(text, decision.observations, practice)
            if not current:
                if diagnostics:
                    diagnostics("luna_reply_superseded", muted=self.muted, closing=self.closing)
                return
            self.language = decision.language
            if accepted:
                accepted()
            if decision.command == "disconnect":
                await self.end_voice()
                return
            if decision.command == "prepare" and practice.status == "active":
                # The learner may already have pressed Ready while voice was connecting.
                decision = decision.model_copy(update={
                    "command": "none", "policy": "speak", "cue_step_id": None,
                    "speech": step_guidance(practice) or "", "card": "", "evidence": [],
                })
                if diagnostics:
                    diagnostics("already_prepared", state_version=practice.version)
            try:
                committed, command = self.apply(decision, practice)
            except Conflict:
                await self.conflict_reply(text, deliver, generation, decision.language, STALE if self.is_stale(practice) else REJECTED)
                return

            # Preview answers have no action target. A cue for another step requires a commit.
            target = decision.cue_step_id
            current_step = context["current_step"]
            if (not command and decision.policy != "silent" and target
                    and (not current_step or current_step["id"] != target)):
                if diagnostics:
                    diagnostics("cue_step_mismatch", state_version=committed.version)
                decision = decision.model_copy(update={
                    "speech": CHECK_STEP[LANGUAGE_INDEX[decision.language]], "card": "",
                    "policy": "clarify", "diagram": False, "evidence": [],
                })
            citations = []
            speech, card = spoken(decision.speech.strip()), decision.card.strip()
            if command:
                speech = self.command_speech(decision, committed, command)
                card = ""
                await self.send("practice", practice=asdict(committed))
                if committed.status in {"completed", "partial"}:
                    speech = await self.announce_wrap(committed, decision.language)
            elif decision.policy == "speak":
                for evidence in decision.evidence:
                    item = items.get(evidence.source_id)
                    quote, claim = evidence.quote.strip(), evidence.claim.strip()
                    if not item or len(quote) < 8 or quote not in item["text"][:1400]:
                        continue
                    if not claim or (claim not in speech and claim not in card):
                        continue
                    citation = {**citation_for(workshop, item, quote), "claim": claim}
                    if citation not in citations:
                        citations.append(citation)
            if decision.policy == "silent" and not command:
                speech = card = ""
            elif (live_answered and live_answered(speech) and not command and decision.mode is None
                  and not card and not citations and not decision.diagram):
                speech = ""

            await inspect({"stage": "orchestration", "operation": "turn", "command_committed": command,
                           "policy": decision.policy,
                           "state_version": committed.version, "citations": [item["knowledge_id"] for item in citations],
                           "spoken": speech})
            if generation != self.generation:
                return
            if diagnostics:
                diagnostics("coach_output", policy=decision.policy, command=command, state_version=committed.version,
                            text_source="card" if card else "speech" if speech else "none",
                            text_chars=len(card or speech), speech_chars=len(speech),
                            review_opened=bool(command and committed.status in {"completed", "partial"}))
            self.diagnostic("coach_text_selected", generation=generation, trace=trace,
                            practice_version=committed.version, approved_speech=speech, card=card or speech)
            if speech or card:
                await self.send("guidance", generation=generation, title="Practice coach",
                                text=card or speech, citations=citations, mode=decision.mode)
            if decision.diagram:
                target = next((item for item in committed.steps if item["id"] == decision.diagram_step_id), None)
                await self.queue_visual(committed, generate=True, step=target)
            if speech or decision.observations or command:
                await self.reply(text, speech, decision.language, generation, deliver)
            if not speech and not card:
                await self.send("settled")
            if not speech and no_speech:
                await no_speech()
        except (ProviderFailure, Missing) as error:
            if generation == self.generation:
                if isinstance(error, ProviderFailure) and not self.closing and self.practice_id:
                    _, latest = self.snapshot()
                    cue = step_guidance(latest)
                    if cue:
                        if accepted:
                            accepted()
                        if diagnostics:
                            diagnostics("luna_failure", recovery="current_step")
                        await self.send("guidance", generation=generation, title="Practice coach", text=cue)
                        await self.reply(text, cue, self.language, generation, deliver)
                        return
                await self.send("notice", detail=str(error))
                if diagnostics and isinstance(error, ProviderFailure) and not self.closing:
                    diagnostics("luna_failure")
                    fallback = (
                        "I couldn't finish that answer. Could you ask again?",
                        "मैं जवाब पूरा नहीं कर पाया। क्या आप फिर से पूछेंगे?",
                        "Main jawab poora nahi kar paya. Kya aap phir se poochhenge?",
                    )[LANGUAGE_INDEX[self.language]]
                    diagnostics("coach_output", policy="fallback", text_source="speech",
                                text_chars=len(fallback), speech_chars=len(fallback))
                    await self.send("guidance", generation=generation, title="Practice coach", text=fallback)
                    await self.reply(text, fallback, self.language, generation, deliver)
        except (WebSocketDisconnect, RuntimeError) as error:
            LOGGER.info("voice turn stopped trace=%s error=%s", trace, type(error).__name__)
        except (TimeoutError, OSError, WebSocketException, ValueError) as error:
            LOGGER.warning("voice turn failed trace=%s error=%s", trace, type(error).__name__)
            if generation == self.generation:
                await self.send("notice", detail="The voice reply was interrupted. You can continue with the card.")
        finally:
            if diagnostics:
                diagnostics("coach_turn_finished", current=generation == self.generation)

    async def announce_wrap(self, practice, language):
        with self.sessions() as db:
            result = view_wrap(self.service(db), practice)
        self.announced_wrap = True
        await self.send("wrap", **result)
        wrap = result["wrap"]
        if wrap["stage"] == "reflection":
            opening = message("partial" if practice.status == "partial" else "reflection", language)
            return f"{opening} {wrap['question']}"
        if wrap["stage"] in {"journal", "closure"}:
            return message(wrap["stage"], language)
        return ""

    def sync_wrap(self, deliver):
        if self.closing or self.announced_wrap or not self.practice_id or len(self.turns) >= 3:
            return

        async def announce():
            _, practice = self.snapshot()
            if not practice or practice.status not in {"completed", "partial"} or self.announced_wrap:
                return
            generation = self.generation
            speech = await self.announce_wrap(practice, self.language)
            if speech and generation == self.generation and not self.closing:
                await self.send("guidance", generation=generation, title="Practice coach", text=speech)
                await self.reply("", speech, self.language, generation, deliver)

        task = asyncio.create_task(announce())
        self.track_turn(task)

    async def wrap_turn(self, workshop, practice, text, deliver, generation, accepted, inspect, no_speech=None):
        with self.sessions() as db:
            learning = self.service(db)
            state = get_wrap(learning, practice)
            context = practice_context(db, practice)
        decision = await self.ai.structured(
            self.settings.reasoning_model, WrapDecision, ("common/coaching.md", "coaching/wrap.md"),
            {"workshop": workshop.summary.title, "workshop_brief": workshop_brief(workshop), "practice": context,
             "sources": source_context(candidates(workshop, text, self.dialogue)),
             "wrap": asdict(state), "recent": self.dialogue[-12:], "language": self.language, "utterance": text},
            inspect,
            **self.luna_options(generation),
        )
        if self.closing or generation != self.generation:
            return
        if accepted:
            accepted()
        self.language = decision.language
        action = decision.action
        if action == "disconnect":
            await self.end_voice()
            return
        if action == "silent":
            await inspect({"stage": "orchestration", "operation": "wrap_turn", "action": action,
                           "stage_before": state.stage, "stage_after": state.stage,
                           "version_before": state.version, "version_after": state.version, "spoken": ""})
            await self.send("settled")
            if no_speech:
                await no_speech()
            return
        speech = decision.speech.strip()
        should_close = False
        with self.sessions.begin() as db:
            learning = self.service(db)
            latest = get_wrap(learning, practice)
            if latest.version != state.version:
                action = "repeat"
            if action == "close" and state.stage in {"reflection", "journal"}:
                if state.stage == "journal":
                    speech = message("draft_pending", decision.language)
                    action = "chat"
                else:
                    action = "postpone"
                    should_close = True
            elif action == "close":
                should_close = True
            if action == "repeat":
                speech = latest.question if latest.stage == "reflection" else (
                    message(latest.stage, decision.language) if latest.stage in {"journal", "closure"} else ""
                )
            elif action != "chat":
                try:
                    with db.begin_nested():
                        next_state, _ = apply_wrap(learning, practice, WrapCommand(
                            action=action, version=state.version, answer=text[:1200],
                            next_question=decision.next_question[:420], draft=None if action == "save" else decision.draft,
                        ))
                        if action in {"postpone", "discard", "save", "skip"} and (decision.close_after or should_close):
                            if next_state.stage == "closure":
                                next_state, _ = apply_wrap(learning, practice, WrapCommand(action="close", version=next_state.version))
                                should_close = True
                    if not should_close:
                        if next_state.stage == "reflection":
                            speech = next_state.question
                        elif next_state.stage == "journal":
                            if action == "draft" or state.stage == "reflection":
                                summary = spoken((next_state.draft or {}).get("went_well", ""), limit=105)
                                speech = f"{summary} {message('journal', decision.language)}".strip()
                            else:
                                speech = message("journal", decision.language)
                        elif next_state.stage == "closure":
                            prefix = message("saved", decision.language) + " " if action == "save" else ""
                            speech = prefix + message("closure", decision.language)
                except Conflict:
                    should_close = False
                    speech = REJECTED[LANGUAGE_INDEX[decision.language]]
            elif state.stage == "closure" and speech:
                speech = f"{spoken(speech, limit=175)} {message('closure', decision.language)}"
            result = view_wrap(learning, practice)
        await self.send("wrap", **result)
        await inspect({"stage": "orchestration", "operation": "wrap_turn",
                       "action": action, "stage_before": state.stage, "stage_after": result["wrap"]["stage"],
                       "version_before": state.version, "version_after": result["wrap"]["version"],
                       "closing": should_close, "spoken": speech})
        if should_close:
            farewell = speech if decision.action == "close" and state.stage in {"closure", "closed"} else message("farewell", decision.language)
            approved = spoken(farewell or message("farewell", decision.language))
            self.diagnostic("coach_text_selected", generation=generation, practice_version=practice.version,
                            wrap_version=result["wrap"]["version"], approved_speech=approved, card=approved)
            await self.close_after_reply(text, approved, decision.language, generation, deliver)
        elif speech:
            speech = speech if speech == result["wrap"]["question"] else spoken(speech)
            self.diagnostic("coach_text_selected", generation=generation, practice_version=practice.version,
                            wrap_version=result["wrap"]["version"], approved_speech=speech, card=speech)
            await self.send("guidance", generation=generation, title="Practice coach", text=speech)
            await self.reply(text, speech, decision.language, generation, deliver)
        else:
            await self.send("settled")

    async def close_after_reply(self, text, farewell, language, generation, deliver):
        if self.closing or generation != self.generation:
            return
        self.closing = True
        await self.send("closing", text=farewell)
        self.close_timer = asyncio.create_task(self.close_after_timeout())
        try:
            await self.reply(text, farewell, language, generation, deliver)
        finally:
            if not self.ended:
                await self.send("farewell_end")

    async def close_after_timeout(self):
        await asyncio.sleep(16)
        await self.end_voice()

    async def end_voice(self):
        if self.ended:
            return
        self.closing = self.ended = True
        self.generation += 1
        for task in [*self.turns, self.visual_task]:
            if task and task is not asyncio.current_task() and not task.done():
                task.cancel()
        try:
            await self.send("ended")
            await self.browser.close(code=1000)
        finally:
            self.closed_signal.set()

    async def reply(self, learner_text, speech, language, generation, deliver):
        if generation != self.generation:
            return
        entry = {"learner": learner_text, "coach": speech, "delivery": "pending" if speech else "silent"}
        self.dialogue = [*self.dialogue[-11:], entry]
        if speech:
            self.delivery_entry = (generation, entry)
            self.delivery_task = asyncio.create_task(deliver(speech, language, generation))
            try:
                delivery = await self.delivery_task
                if entry["delivery"] == "pending":
                    entry["delivery"] = (delivery or "sent") if generation == self.generation else "interrupted"
            finally:
                if entry["delivery"] == "pending":
                    entry["delivery"] = "interrupted"

    def note_delivery(self, generation, status):
        if self.delivery_entry and self.delivery_entry[0] == generation:
            self.delivery_entry[1]["delivery"] = status

    async def conflict_reply(self, text, deliver, generation, language, messages):
        message = messages[LANGUAGE_INDEX[language]]
        _, latest = self.snapshot()
        cue = step_guidance(latest)
        if cue:
            message = f"{message} {cue}"
        if generation != self.generation:
            return
        await self.send("guidance", generation=generation, title="Practice coach", text=message)
        await self.reply(text, message, language, generation, deliver)

    def is_stale(self, practice):
        with self.sessions() as db:
            return self.service(db).get(practice.id).version != practice.version

    @staticmethod
    def command_speech(decision, committed, command):
        cue = active_step(committed) if command in {"prepare", "complete", "resume", "revise"} else None
        expected = cue["id"] if cue else None
        if decision.policy == "speak" and decision.speech.strip() and decision.cue_step_id == expected:
            return spoken(decision.speech.strip())
        confirmation = COMMAND_COPY[command][LANGUAGE_INDEX[decision.language]]
        return spoken(f"{confirmation} {cue['title']}." if cue else confirmation)

    def record_observations(self, text, observations, practice):
        utterance = text.casefold()
        reported = [item.strip() for item in observations if item.strip() and item.strip().casefold() in utterance]
        if not reported:
            return
        step = active_step(practice)
        step_id = step["id"] if step else None
        with self.sessions.begin() as db:
            existing = {value.casefold() for value in db.scalars(select(ObservationRow.text).where(
                ObservationRow.practice_id == practice.id, ObservationRow.step_id == step_id,
                ObservationRow.plan_revision == practice.plan_revision,
            ))}
            for item in reported:
                key = item.casefold()
                if key in existing:
                    continue
                db.add(ObservationRow(turn_id=str(uuid4()), practice_id=practice.id, text=item,
                                      step_id=step_id, plan_revision=practice.plan_revision))
                existing.add(key)

    def apply(self, decision, practice):
        with self.sessions.begin() as db:
            learning = self.service(db)
            latest = learning.get(practice.id)
            if latest.version != practice.version:
                raise Conflict()
            if decision.policy != "speak" or decision.command == "none":
                return latest, None
            command = decision.command
            if command == "prepare":
                latest = learning.prepare(practice.id, practice.version, practice.context, practice.focus)
            elif command == "complete":
                step = active_step(practice)
                if not step:
                    raise Conflict()
                latest = learning.complete_step(practice.id, practice.version, step["id"])
            elif command == "revise":
                if (not decision.revision_steps or not (decision.revision_reason or "").strip()
                        or len(practice.steps) - practice.completed_steps > 30):
                    raise Conflict()
                latest = learning.revise(practice.id, practice.version, [
                    item.model_dump() for item in decision.revision_steps
                ], decision.revision_reason.strip()[:500])
            else:
                latest = learning.transition(practice.id, practice.version, command, "")
            return latest, command

    def set_view(self, event):
        step_id, revision = event.get("step_id"), event.get("plan_revision")
        if "step_id" in event and step_id is None:
            self.viewed_step = None
        if isinstance(step_id, str) and len(step_id) <= 80 and type(revision) is int:
            self.viewed_step = (revision, step_id)

    def viewed_step_id(self, practice):
        if self.viewed_step and self.viewed_step[0] == practice.plan_revision:
            return self.viewed_step[1]
        return None

    async def request_visual(self, event):
        if not self.practice_id or not isinstance(event.get("step_id"), str):
            return
        _, practice = self.snapshot()
        if not practice or event.get("plan_revision") != practice.plan_revision:
            return
        step = next((item for item in practice.steps if item["id"] == event["step_id"]), None)
        if step:
            await self.queue_visual(practice, generate=event.get("generate") is True, step=step)

    async def queue_visual(self, practice: Practice, *, generate: bool, step: dict | None = None):
        step = step or active_step(practice)
        if not step:
            return
        data = self.diagrams.cached(practice, step)
        if data:
            await self.visual_event(practice, data)
        elif generate:
            trace = str(uuid4())

            async def inspect(data):
                try:
                    await self.inspect(trace, data)
                except (WebSocketDisconnect, RuntimeError, OSError):
                    pass

            state = self.diagrams.request(self.learner, practice, step, prefetch_next=True, inspect=inspect)
            if state["status"] != "pending":
                return
            if self.visual_task and not self.visual_task.done():
                self.visual_task.cancel()
            self.visual_task = asyncio.create_task(self.send_when_drawn(practice, step))

    async def visual_event(self, practice: Practice, data: dict):
        await self.send("visual", practice_id=practice.id, **data)

    async def send_when_drawn(self, practice, step):
        try:
            data = await self.diagrams.wait_for(self.learner, practice, step)
            if data:
                await self.visual_event(practice, data)
        except (WebSocketDisconnect, RuntimeError, OSError):
            pass

