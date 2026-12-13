import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from time import monotonic
from uuid import uuid4

from openai import APIError
from openai.resources.live.sideband import AsyncSidebandConnection
from app.modules.learning.wrap import get_wrap

from .session import run_pair
from .coaching import Coach
from .ending import IMMEDIATE
from .practice_context import practice_screen
from .reasoning import OpenAI, ProviderFailure, compose, provider_failure
from .settings import VoiceSettings

LIVE_ID = re.compile(r"[A-Za-z0-9_-]{1,160}")
INPUT = "session.input_transcript.delta"
OUTPUT = "session.output_transcript.delta"
OUTPUT_AUDIO = "session.output_audio.delta"
LOGGER = logging.getLogger("uvicorn.error.afterclass.b3")
TRANSCRIPT_SETTLE_SECONDS = 0.75
UNDELEGATED_SETTLE_SECONDS = 1.5
CONTINUATION_SECONDS = 8
CONTINUATION_GAP_MS = 1800
LATE_DELEGATION_MS = 5000
DELEGATION_WAIT_SECONDS = 2
REPLY_GRACE_SECONDS = 0.25
PLAYBACK_SIGNAL_SECONDS = 6
TIMER_CUE_WINDOW_SECONDS = 3


@dataclass
class NativeTurn:
    generation: int
    start_ms: int
    end_ms: int
    started_at: float = field(default_factory=monotonic)
    settled_at: float | None = None
    first_fragment_at: float = 0
    last_fragment_at: float = 0
    delegation_id: str | None = None
    delegated: asyncio.Event = field(default_factory=asyncio.Event)
    live_text: str = ""
    committed_action: bool = False
    tool_answer: str | None = None
    wrap_reply: bool = False
    wrap_version: int | None = None


async def offer(ai: OpenAI, settings: VoiceSettings, sdp: str, *,
                recall: tuple[str, list[dict]] | None = None, practice_input: list[dict] | None = None, startup=None):
    if recall is None:
        instructions, _ = compose("conversation/practice-live.md")
    else:
        instructions, history = recall
    session = {
        "model": settings.live_model, "instructions": instructions,
        "client": {"data_channel": {
            "allowed_client_events": ["session.input_audio.mute", "session.input_audio.unmute", "session.close"],
            "allowed_server_events": [
                {"type": name} for name in ("session.started", "session.closed", "error", INPUT, OUTPUT)
            ],
        }},
    }
    if recall is None:
        session["delegation"] = {"type": "client", "acknowledgement_delay_ms": 800}
        if practice_input is not None:
            session["input"] = practice_input
    else:
        session["input"] = history
    if settings.live_voice:
        session["audio"] = {"output": {"voice": settings.live_voice}}
    if startup:
        startup("live_create_started")
    created_at = monotonic()
    try:
        result = await ai.client.live.create(session=session, transport={"type": "webrtc", "sdp": sdp})
    except APIError as error:
        if startup:
            startup("live_create_failed", duration_ms=round((monotonic() - created_at) * 1000))
        raise provider_failure(error, "live.create") from error
    if startup:
        startup("live_create_returned", duration_ms=round((monotonic() - created_at) * 1000))
    provider_id = getattr(getattr(result, "session", None), "id", None)
    answer = getattr(getattr(result, "transport", None), "sdp", None)
    if not isinstance(provider_id, str) or not LIVE_ID.fullmatch(provider_id) or not isinstance(answer, str) or not answer.startswith("v=0"):
        raise ProviderFailure("GPT-Live did not return a usable WebRTC answer.")
    return provider_id, answer


class Native:
    def __init__(self, coach: Coach, provider_id: str, *, initial_practice=None, initial_wrap=None):
        self.coach, self.provider_id = coach, provider_id
        self.pending: list[tuple[int, str]] = []
        self.caption_id = 0
        self.turn: NativeTurn | None = None
        self.early_delegation: tuple[str, int] | None = None
        self.timer: asyncio.Task | None = None
        self.playback_timer: asyncio.Task | None = None
        self.playback: tuple[int, str] | None = None
        self.browser_events: set[str] = set()
        self.browser_turn_events: set[str] = set()
        self.output_checkpoints: set[str] = set()
        self.replies: dict[str, int] = {}
        self.checkpoint_started = monotonic()
        self.seen: dict[str, None] = {}
        self.finalized_end = -1
        self.live_entry = 0
        self.live_entry_end: int | None = None
        self.screen = (practice_screen(initial_practice, coach.viewed_step_id(initial_practice), initial_wrap)
                       if initial_practice else None)
        self.screen_lock = asyncio.Lock()
        self.last_voice_activity = monotonic()
        self.live: AsyncSidebandConnection

    async def run(self, answer: str):
        try:
            # Let the browser negotiate media while the server attaches the sideband.
            await self.coach.send("answer", sdp=answer)
            self.log("answer_sent")
            attached_at = monotonic()
            async with self.coach.ai.client.live.sideband.connect(
                session_id=self.provider_id,
                websocket_connection_options={"open_timeout": 8, "close_timeout": 1,
                                              "happy_eyeballs_delay": 0.25, "max_size": 1_000_000},
            ) as live:
                self.live = live
                self.log("sideband_attached", duration_ms=round((monotonic() - attached_at) * 1000))
                await self.coach.send("ready")
                tasks = [self.browser_input(), self.provider_input(live), self.coach.closed_signal.wait()]
                if self.coach.practice_id:
                    tasks.append(self.watch_practice_timer())
                await run_pair(*tasks)
        finally:
            timers = [task for task in (self.timer, self.playback_timer) if task]
            for task in timers:
                task.cancel()
            await asyncio.gather(*timers, return_exceptions=True)

    def log(self, stage, **fields):
        metadata = " ".join(f"{key}={value}" for key, value in fields.items())
        LOGGER.info("b3 connection=%s generation=%s stage=%s server_ms=%d elapsed_ms=%d %s", self.coach.connection_id,
                    self.coach.generation, stage, self.coach.elapsed_ms(),
                    (monotonic() - self.checkpoint_started) * 1000, metadata)
        self.coach.diagnostic(stage, **fields)

    async def browser_input(self):
        while True:
            event = await self.coach.browser.receive_json()
            if not isinstance(event, dict):
                continue
            kind = event.get("type")
            if kind == "end":
                self.log("browser_end_requested")
                await self.end_from_browser()
                return
            if kind == "playback_done" and self.coach.closing:
                await self.coach.end_voice()
                return
            if kind == "sync":
                self.coach.set_view(event)
                await self.sync_screen()
                self.coach.sync_wrap(self.speak)
            if kind == "mute":
                self.coach.muted = event.get("muted") is True
                # Practice mute only stops new input. Keep accepted audio and handoffs alive.
                self.log("microphone_changed", muted=self.coach.muted, pending_fragments=len(self.pending))
                if self.coach.muted and not self.coach.practice_id:
                    self.pending.clear()
                    self.early_delegation = None
                    await self.break_playback("mute")
            if kind == "native_playback":
                reply_id, stage = event.get("reply_id"), event.get("stage")
                if (self.playback == (self.coach.generation, reply_id)
                        and stage in ("gate_unavailable", "autoplay_blocked", "media_playing",
                                      "first_audio", "audio_timeout", "speech_signal_quiet")
                        and stage not in self.browser_events):
                    self.browser_events.add(stage)
                    browser_ms = event.get("browser_ms")
                    self.log(f"browser_{stage}", reply=reply_id,
                             browser_ms=browser_ms if type(browser_ms) is int and 0 <= browser_ms <= 2_000_000 else None)
                    self.report_delivery()
            if kind in ("native_guidance_received", "native_output_reset"):
                generation = event.get("generation")
                if (type(generation) is int and generation == self.coach.generation
                        and kind not in self.browser_turn_events):
                    self.browser_turn_events.add(kind)
                    if kind == "native_guidance_received":
                        self.log("browser_guidance_received")
                    else:
                        self.log("browser_output_reset", player_muted=event.get("player_muted") is True,
                                 track_present=event.get("track_present") is True)
            if kind == "native_capture_ready":
                fields = {
                    key: event[key] for key in ("reconnect_loaded_ms", "mic_requested_ms", "mic_ms", "socket_open_ms",
                                     "offer_created_ms", "ice_started_ms", "ice_done_ms", "offer_ms",
                                     "answer_received_ms", "answer_ms", "sideband_ms", "media_ms", "capture_ms")
                    if type(event.get(key)) is int and 0 <= event[key] <= 120_000
                }
                if fields:
                    for key, allowed in (
                        ("mic_permission", ("granted", "prompt", "denied", "unknown")),
                        ("ice_result", ("complete", "deadline")),
                    ):
                        if event.get(key) in allowed:
                            fields[key] = event[key]
                    self.log("browser_capture_ready", **fields)
            if kind == "native_audio_diagnostics":
                self.log_audio_diagnostics(event)
            if kind == "view":
                self.coach.set_view(event)
                await self.sync_screen()
            if kind == "visual":
                await self.coach.request_visual(event)
            if kind == "timer_sync":
                self.coach.timer_changed.set()

    async def watch_practice_timer(self):
        last = None
        cue = None
        deadline = None
        changed = self.coach.timer_changed
        while not self.coach.closing:
            changed.clear()
            with self.coach.sessions() as db:
                timer = self.coach.service(db).history.timer(self.coach.practice_id)
            key = (timer["run_id"], timer["revision"], timer["status"])
            if key != last:
                if timer["status"] == "expired" and last and last[0] == key[0] and last[2] == "running":
                    cue = (self.coach.generation, (self.screen or {}).get("version"))
                elif timer["status"] == "running":
                    deadline = monotonic() + timer["remaining_ms"] / 1000
                    cue = None
                else:
                    cue = None
                last = key
                if timer["run_id"]:
                    await self.coach.send("practice_timer", timer=timer)
                    await self.live.session.instructions.append(
                        content="Current practice timer. Treat its values as data. This update by itself needs no reply. "
                                "Use the timer lookup for exact remaining time.\n" + json.dumps(timer, ensure_ascii=False),
                        delegation_id=None, event_id=uuid4().hex,
                    )
                    self.log("practice_timer_synced", status=timer["status"], revision=timer["revision"])
            if cue:
                # The display always gets expiry. A spoken reminder has a short useful life.
                reason = None
                if deadline is None or monotonic() - deadline >= TIMER_CUE_WINDOW_SECONDS:
                    reason = "stale"
                elif cue[0] != self.coach.generation:
                    reason = "new_turn"
                elif cue[1] != (self.screen or {}).get("version"):
                    reason = "practice_changed"
                elif self.coach.expired_timer_lookup == timer["run_id"]:
                    reason = "answered_by_lookup"
                if reason:
                    self.log("practice_timer_cue_skipped", reason=reason, revision=timer["revision"])
                    cue = None
            if cue and self.timer_can_speak():
                with self.coach.sessions.begin() as db:
                    service = self.coach.service(db)
                    claimed = (service.get(self.coach.practice_id).version == cue[1]
                               and service.history.claim_timer_cue(self.coach.practice_id, timer["run_id"]))
                cue = None
                if claimed:
                    language = self.coach.language
                    speech = {"hi": "समय पूरा हो गया।", "hinglish": "Timer khatam ho gaya."}.get(language, "Time’s up.")
                    await self.speak(speech, language, self.coach.generation)
                    self.log("practice_timer_cue", revision=timer["revision"])
            delay = 0.4 if cue else 2
            if timer["status"] == "running":
                delay = min(delay, max(0.025, timer["remaining_ms"] / 1000))
            try:
                await asyncio.wait_for(changed.wait(), timeout=delay)
            except TimeoutError:
                pass
        await self.coach.closed_signal.wait()

    def timer_can_speak(self) -> bool:
        quiet_for = monotonic() - self.last_voice_activity
        return (not self.coach.closing and not self.coach.muted and not self.coach.turns
                and (self.timer is None or self.timer.done()) and quiet_for >= 1.5
                and (self.playback is None or "speech_signal_quiet" in self.browser_events or quiet_for >= 6))

    async def end_from_browser(self):
        await self.coach.end_voice()

    async def sync_screen(self, *, final_reply=False):
        if not self.coach.practice_id or (self.coach.closing and not final_reply):
            return
        async with self.screen_lock:
            _, practice = self.coach.snapshot()
            with self.coach.sessions() as db:
                review = (get_wrap(self.coach.service(db), practice)
                          if practice.status in {"completed", "partial"} else None)
            screen = practice_screen(practice, self.coach.viewed_step_id(practice), review)
            if screen == self.screen:
                return
            await self.live.session.instructions.append(
                content="Latest practice screen and state. Use this in place of older screen context. "
                        "This update alone does not call for a reply.\n"
                        + json.dumps(screen, ensure_ascii=False, separators=(",", ":")),
                delegation_id=None, event_id=uuid4().hex,
            )
            self.screen = screen
            self.log("practice_screen_synced", screen=screen["screen"], version=screen["version"],
                     wrap_stage=review.stage if review else None, wrap_version=review.version if review else None)

    def log_audio_diagnostics(self, event: dict):
        reply_id, checkpoint = event.get("reply_id"), event.get("checkpoint")
        if self.playback != (self.coach.generation, reply_id) or type(checkpoint) is not int or checkpoint not in (1, 2):
            return
        stage = f"browser_audio_diagnostics_{checkpoint}"
        if stage in self.browser_events:
            return
        self.browser_events.add(stage)
        fields = {
            name: event[name]
            for name in ("inbound_stats", "stats_error", "track_muted", "player_playing",
                         "packets", "bytes", "samples", "receive_energy", "receive_peak")
            if type(event.get(name)) in (bool, int, float)
        }
        self.log(stage, reply=reply_id, **fields)

    async def speak(self, speech, _language, generation, delegation=None, *, turn=None):
        if turn and turn.wrap_reply:
            await self.sync_screen(final_reply=True)
            review = (self.screen or {}).get("review")
            if turn.wrap_version is not None and (not review or review["version"] != turn.wrap_version):
                self.log("wrap_speech_superseded", wrap_version=turn.wrap_version)
                return "text_only"
        if generation != self.coach.generation or self.coach.ended:
            return "text_only"
        reply_id = uuid4().hex
        self.playback = (generation, reply_id)
        self.replies[reply_id] = generation
        if len(self.replies) > 16:
            self.replies.pop(next(iter(self.replies)))
        self.browser_events.clear()
        if self.playback_timer:
            self.playback_timer.cancel()
        # The WebRTC player stays open. This event tracks the intended reply.
        review = (self.screen or {}).get("review") if not turn or turn.wrap_reply else None
        self.log("speech_queued", reply=reply_id, chars=len(speech),
                 wrap_stage=review["stage"] if review else None, wrap_version=review["version"] if review else None,
                 path="matched_commentary" if delegation is not None else "unscoped_continuation")
        await self.coach.send("native_audio", generation=generation, reply_id=reply_id, text=speech)
        if self.playback != (generation, reply_id) or generation != self.coach.generation or self.coach.ended:
            return "interrupted"
        if delegation is None and turn and self.live_duplicate(turn, speech):
            self.log("speech_skipped", reply=reply_id, reason="duplicate_live_text")
            self.playback = None
            return "text_only"
        commentary = speech[:1200]
        if review:
            commentary = ("Read the following review update as written. Ask only the supplied question, "
                          "if there is one.\n\n" + commentary)
        elif delegation is None and turn and turn.tool_answer:
            subject = "practice timer result" if turn.tool_answer == "practice_timer" else "workshop history"
            commentary = (f"Continue the learner's latest turn with this verified {subject}. "
                          "Preserve the scope and specifics.\n\n" + commentary)
        elif delegation is None and turn and not turn.committed_action:
            commentary = (
                "If the learner is still waiting for your answer to their latest turn, continue naturally "
                "using the following verified update. Preserve the meaning and specifics. "
                "An acknowledgement or promise alone is not an answer. Correct conflicting advice. "
                "Stay quiet if you already gave equivalent guidance or the learner has moved on.\n\n" + commentary
            )
        self.coach.diagnostic("commentary_text", reply=reply_id, utterance=self.caption_id if turn else None,
                              approved_speech=speech, commentary=commentary)
        await self.live.session.commentary.append(content=commentary, delegation_id=delegation, event_id=reply_id)
        self.log("commentary_sent", reply=reply_id, scoped=delegation is not None)
        self.playback_timer = asyncio.create_task(self.check_playback(generation, reply_id))
        return "submitted"

    @staticmethod
    def live_duplicate(turn, speech):
        # An acknowledgement or a different answer cannot prove delivery.
        def normalize(text):
            return " ".join(text.casefold().split()).rstrip(".!?।")

        if turn.delegation_id or turn.tool_answer or turn.committed_action:
            return False
        expected = normalize(speech)
        return bool(expected) and normalize(turn.live_text) == expected

    def report_delivery(self):
        if self.playback and {"output_transcript", "first_audio"} <= self.browser_events:
            delivery = "browser_audio_quiet" if "speech_signal_quiet" in self.browser_events else "browser_audio_detected"
            self.coach.note_delivery(self.playback[0], delivery)

    async def check_playback(self, generation, reply_id):
        await asyncio.sleep(PLAYBACK_SIGNAL_SECONDS)
        if self.playback == (generation, reply_id) and not {"first_audio", "output_transcript"} <= self.browser_events:
            self.log("reply_playback_unverified", reply=reply_id,
                     live_transcript="output_transcript" in self.browser_events,
                     first_audio="first_audio" in self.browser_events)

    async def break_playback(self, reason):
        if self.playback:
            self.log("playback_reset", reply=self.playback[1], reason=reason,
                     player_ready="media_playing" in self.browser_events,
                     first_audio="first_audio" in self.browser_events,
                     signal_went_quiet="speech_signal_quiet" in self.browser_events)
            if "speech_signal_quiet" not in self.browser_events:
                self.coach.note_delivery(self.playback[0], "interrupted")
        self.playback = None
        self.browser_turn_events.clear()
        self.output_checkpoints.clear()
        self.live_entry_end = None
        self.live_entry += 1
        self.turn = None
        if self.playback_timer:
            self.playback_timer.cancel()
        await self.coach.interrupt()

    def accept_delegation(self, identifier, offset):
        turn = self.turn
        allowance = LATE_DELEGATION_MS if turn and turn.settled_at is not None else 1000
        if turn and turn.generation == self.coach.generation and turn.start_ms <= offset <= turn.end_ms + allowance:
            if turn.delegation_id is None:
                turn.delegation_id = identifier
                turn.delegated.set()
                self.log("delegation_matched", late=turn.settled_at is not None, offset_ms=offset)
                if turn.settled_at is None:
                    self.schedule()
            return
        if offset > self.finalized_end:
            self.early_delegation = (identifier, offset)

    def schedule(self):
        if self.timer:
            self.timer.cancel()
        self.timer = asyncio.create_task(self.settle())

    async def settle(self):
        candidate = self.turn
        if not candidate or not self.pending:
            return
        immediate_stop = IMMEDIATE.fullmatch(self.pending[-1][1].strip()) is not None
        settle_reason = "stop_phrase" if immediate_stop else "delegated_idle" if candidate.delegation_id else "idle"
        if not immediate_stop:
            await asyncio.sleep(TRANSCRIPT_SETTLE_SECONDS if candidate.delegation_id else UNDELEGATED_SETTLE_SECONDS)
        if not self.pending or self.coach.closing:
            return
        turn = self.turn
        if turn is not candidate:
            return
        fragments = [fragment.strip() for _, fragment in sorted(self.pending, key=lambda part: part[0])]
        immediate_stop = IMMEDIATE.fullmatch(fragments[-1]) is not None
        text = fragments[-1] if immediate_stop else " ".join(fragments).strip()
        turn.settled_at = monotonic()
        early = self.early_delegation
        if early and turn.start_ms <= early[1] <= turn.end_ms + LATE_DELEGATION_MS:
            self.early_delegation = None
            self.accept_delegation(*early)
        self.log("transcript_settled", utterance=self.caption_id, fragments=len(fragments),
                 chars=len(text), start_ms=min(start for start, _ in self.pending),
                 end_ms=turn.end_ms, delegated=turn.delegated.is_set(), reason=settle_reason,
                 first_fragment_server_ms=self.coach.elapsed_ms(turn.first_fragment_at),
                 last_fragment_server_ms=self.coach.elapsed_ms(turn.last_fragment_at),
                 last_to_settle_ms=round((turn.settled_at - turn.last_fragment_at) * 1000))
        self.coach.diagnostic("assembled_transcript", utterance=self.caption_id, text=text[:4200])
        await self.coach.send("caption", text=text[:4200], final=True, utterance_id=self.caption_id)
        await self.coach.send("speech_end")

        def accepted():
            if self.turn is turn:
                self.finalized_end = max(self.finalized_end, turn.end_ms)
                self.pending.clear()

        async def wait_for_delegation(*, reply_ready=False):
            if not turn.delegated.is_set():
                try:
                    budget = DELEGATION_WAIT_SECONDS + (0.5 if turn.committed_action else 0)
                    remaining = budget - (monotonic() - turn.settled_at)
                    # Preserve the original deadline for silent handoffs.
                    if reply_ready:
                        remaining = min(remaining, REPLY_GRACE_SECONDS)
                    await asyncio.wait_for(turn.delegated.wait(), timeout=max(0, remaining))
                except TimeoutError:
                    self.log("delegation_timeout", generation_at_settle=turn.generation)

        async def deliver(speech, language, generation):
            await wait_for_delegation(reply_ready=True)
            if self.live_duplicate(turn, speech):
                self.log("speech_skipped", turn_generation=turn.generation, reason="duplicate_live_text")
                return "text_only"
            return await self.speak(speech, language, generation, turn.delegation_id, turn=turn)

        async def no_speech():
            if turn.generation != self.coach.generation or self.coach.closing:
                return
            await wait_for_delegation()
            if turn.delegation_id and turn.generation == self.coach.generation and not self.coach.closing:
                await self.live.session.thinking.append(
                    content="This handoff has finished without a learner-facing update. "
                            "Do not repeat a progress acknowledgement or imply the work is still pending.",
                    delegation_id=turn.delegation_id, event_id=uuid4().hex,
                )
                self.log("delegation_resolved_silently", turn_generation=turn.generation)

        utterance_id = self.caption_id

        def diagnostics(stage, **fields):
            if stage == "luna_result" and fields.get("tool"):
                turn.tool_answer = fields["tool"]
            if stage == "coach_output" and fields.get("command"):
                turn.committed_action = True
                turn.wrap_reply = fields.get("review_opened", False)
            if stage == "wrap_output" and fields.get("speech_chars"):
                turn.wrap_reply = turn.committed_action = True
                turn.wrap_version = fields["version_after"]
            self.log(stage, turn_generation=turn.generation, utterance=utterance_id,
                     turn_ms=round((monotonic() - turn.started_at) * 1000), **fields)

        if turn.generation == self.coach.generation:
            self.log("luna_dispatch", utterance=utterance_id)
            self.coach.launch(text, deliver, turn.generation, accepted=accepted, diagnostics=diagnostics,
                              live_answered=lambda speech: self.live_duplicate(turn, speech),
                              no_speech=no_speech)

    async def provider_events(self, live):
        async for incoming in live:
            event = incoming if isinstance(incoming, dict) else incoming.model_dump(mode="json", exclude_unset=True)
            event_id = event.get("event_id")
            if isinstance(event_id, str):
                if event_id in self.seen:
                    continue
                self.seen[event_id] = None
                if len(self.seen) > 384:
                    self.seen.pop(next(iter(self.seen)))
            yield event

    async def provider_input(self, live):
        async for event in self.provider_events(live):
            kind = event.get("type")
            if kind == INPUT and not self.coach.muted and not self.coach.closing:
                text, start, end = event.get("delta"), event.get("start_ms"), event.get("end_ms")
                if isinstance(text, str) and text.strip() and type(start) is int and type(end) is int and end > self.finalized_end:
                    received_at = monotonic()
                    self.last_voice_activity = received_at
                    previous = self.turn
                    if not self.pending or (previous and previous.settled_at is not None):
                        if not any(character.isalnum() for character in text):
                            continue
                        continuing = bool(self.pending and previous and previous.settled_at is not None
                                          and start <= previous.end_ms + CONTINUATION_GAP_MS
                                          and monotonic() - previous.settled_at <= CONTINUATION_SECONDS)
                        if not continuing:
                            if self.pending and previous:
                                self.finalized_end = max(self.finalized_end, previous.end_ms)
                                if end <= self.finalized_end:
                                    continue
                            self.pending.clear()
                            self.caption_id += 1
                        await self.break_playback("input_transcript")
                        self.checkpoint_started = monotonic()
                        first_received = previous.first_fragment_at if continuing else received_at
                        self.turn = NativeTurn(self.coach.generation, start, end, first_fragment_at=first_received)
                        if continuing and previous:
                            self.turn.start_ms = previous.start_ms
                            self.turn.live_text = previous.live_text
                            if previous.delegation_id:
                                self.turn.delegation_id = previous.delegation_id
                                self.turn.delegated.set()
                                self.log("delegation_inherited", utterance=self.caption_id)
                        early, self.early_delegation = self.early_delegation, None
                        if early:
                            self.accept_delegation(*early)
                        self.log("speech_detected", utterance=self.caption_id, offset_ms=start, continued=continuing,
                                 received_server_ms=self.coach.elapsed_ms(received_at))
                    if self.turn:
                        self.turn.end_ms = max(self.turn.end_ms, end)
                        self.turn.last_fragment_at = received_at
                    self.pending.append((start, text))
                    self.coach.diagnostic("input_fragment", utterance=self.caption_id, start_ms=start, end_ms=end,
                                          received_server_ms=self.coach.elapsed_ms(received_at), chars=len(text))
                    caption = " ".join(part.strip() for _, part in sorted(self.pending, key=lambda part: part[0]))
                    await self.coach.send("caption", text=caption[:4200], final=False, utterance_id=self.caption_id)
                    self.schedule()
            elif kind == "session.delegation.created" and not self.coach.closing:
                delegation = event.get("delegation") or {}
                identifier, offset = delegation.get("id"), event.get("offset_ms")
                if delegation.get("target") == "client" and isinstance(identifier, str) and type(offset) is int:
                    self.log("delegation_received", offset_ms=offset)
                    if not self.coach.muted or self.pending:
                        self.accept_delegation(identifier, offset)
            elif kind in ("session.commentary.appended", "session.instructions.appended"):
                source = event.get("client_event_id")
                if isinstance(source, str) and source in self.replies:
                    self.log(kind.removeprefix("session.").replace(".", "_"), reply=source,
                             turn_generation=self.replies[source],
                             gate_current=self.playback == (self.coach.generation, source))
            elif kind in (OUTPUT, OUTPUT_AUDIO):
                await self.provider_output(kind, event)
            elif kind == "error":
                error = event.get("error")
                code = error.get("code") if isinstance(error, dict) else None
                source = error.get("client_event_id") if isinstance(error, dict) else None
                reply = source if isinstance(source, str) and source in self.replies else None
                self.log("provider_error", code=code if isinstance(code, str) and LIVE_ID.fullmatch(code) else "unknown",
                         reply=reply, turn_generation=self.replies.get(reply))
                self.pending.clear()
                self.early_delegation = None
                await self.break_playback("provider_error")
                await self.coach.send("notice", detail="GPT-Live reported a voice or context error.")
            elif kind == "session.closed":
                self.log("provider_closed")
                return

    async def provider_output(self, kind, event):
        delta = event.get("delta")
        if not isinstance(delta, str) or not delta:
            return
        source, start, end = event.get("client_event_id"), event.get("start_ms"), event.get("end_ms")
        gate = self.playback
        reply = gate[1] if gate else None
        known_source = isinstance(source, str) and source in self.replies
        if kind == OUTPUT_AUDIO:
            if kind not in self.output_checkpoints:
                self.output_checkpoints.add(kind)
                self.log("live_audio_reflected", gate_reply=reply,
                         start_ms=start if type(start) is int else None)
            return

        self.last_voice_activity = monotonic()

        if not known_source and self.turn and (type(end) is not int or end > self.turn.start_ms):
            self.turn.live_text = (self.turn.live_text + delta)[:2400]
        if known_source:
            route = "matched_reply" if gate == (self.coach.generation, source) else "older_reply"
        else:
            route = "live_unattributed"
        if route not in self.output_checkpoints:
            self.output_checkpoints.add(route)
            self.log("live_output_transcript", route=route, gate_reply=reply,
                     source_reply=source if known_source else None, source_present=source is not None,
                     start_ms=start if type(start) is int else None)
        if route == "matched_reply":
            self.browser_events.add("output_transcript")
            self.report_delivery()
            self.coach.diagnostic("output_text", route=route, reply=reply, delta=delta[:1200])
            await self.coach.send("native_transcript", reply_id=reply, delta=delta)
        elif route == "live_unattributed":
            if type(start) is int and self.live_entry_end is not None and start - self.live_entry_end > 1200:
                self.live_entry += 1
            if type(end) is int:
                self.live_entry_end = max(self.live_entry_end or 0, end)
            self.coach.diagnostic("output_text", route=route, entry=self.live_entry, delta=delta[:1200])
            await self.coach.send("live_practice_delta", entry_id=self.live_entry, delta=delta)
        else:
            self.coach.diagnostic("output_text", route=route, reply=source, delta=delta[:1200])
