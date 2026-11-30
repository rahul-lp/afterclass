import asyncio
import base64
import json
import time
from collections import deque
from urllib.parse import urlencode

from websockets.asyncio.client import connect

from .coaching import Coach
from .ending import IMMEDIATE
from .reasoning import ProviderFailure

SILENCE = base64.b64encode(bytes(9600)).decode()


class Sarvam:
    def __init__(self, coach: Coach):
        self.coach = coach
        self.settings = coach.settings
        self.last_turn = -1
        self.finalized = -1
        self.suppressed = -1
        self.ready = False
        self.warm_socket: asyncio.Task | None = None
        self.unhandled: deque[tuple[int, float, str]] = deque(maxlen=4)

    def socket(self, path, params):
        return connect(
            f"wss://api.sarvam.ai/{path}/ws?{urlencode(params)}",
            additional_headers={"Api-Subscription-Key": self.settings.sarvam_key},
            open_timeout=8, close_timeout=1, happy_eyeballs_delay=0.25, max_size=1_000_000,
        )

    async def run(self):
        async with self.socket("speech-to-text-realtime", {
            "model": self.settings.stt_model, "language_code": "auto", "mode": "codemix",
            "stream_type": "fast", "endpointing": "vad", "silence_duration_ms": 800,
            "encoding": "linear16", "sample_rate": 16000, "return_timestamps": "true",
        }) as asr:
            try:
                await run_pair(self.browser_input(asr), self.provider_input(asr), self.keepalive(asr), self.coach.closed_signal.wait())
            finally:
                await self.retire_warm()

    async def keepalive(self, asr):
        while True:
            await asyncio.sleep(20)
            await asr.send('{"event":"ping"}')

    async def open_tts(self):
        return await self.socket("text-to-speech", {
            "model": self.settings.tts_model, "send_completion_event": "true",
        })

    async def retire_warm(self):
        task, self.warm_socket = self.warm_socket, None
        if task:
            if not task.done():
                task.cancel()
            results = await asyncio.gather(task, return_exceptions=True)
            if not isinstance(results[0], BaseException):
                await results[0].close()

    def warm_tts(self):
        self.warm_socket = asyncio.create_task(self.open_tts())
        self.warm_socket.add_done_callback(lambda task: None if task.cancelled() else task.exception())

    async def browser_input(self, asr):
        coach = self.coach
        while True:
            message = await coach.browser.receive()
            if message["type"] == "websocket.disconnect":
                return
            audio = message.get("bytes")
            if audio is not None:
                if self.ready and not coach.muted and not coach.closing and len(audio) % 2 == 0 and 0 < len(audio) <= 3200:
                    await asr.send(json.dumps({"event": "audio_input", "audio": base64.b64encode(audio).decode()}))
                continue
            event = json.loads(message.get("text") or "{}")
            if not isinstance(event, dict):
                continue
            if event.get("type") == "end":
                await asr.send('{"event":"end"}')
                return
            if event.get("type") == "playback_done" and coach.closing:
                await coach.end_voice()
                return
            if event.get("type") == "sync":
                coach.sync_wrap(self.speak)
            if event.get("type") == "mute":
                coach.muted = event.get("muted") is True
                if coach.muted:
                    self.unhandled.clear()
                    await coach.interrupt()
                    await self.retire_warm()
                    if self.last_turn > self.finalized:
                        self.suppressed = self.last_turn
                        for _ in range(3):
                            await asr.send(json.dumps({"event": "audio_input", "audio": SILENCE}))
            if event.get("type") == "view":
                coach.set_view(event)
            if event.get("type") == "visual":
                await coach.request_visual(event)

    async def provider_input(self, asr):
        coach = self.coach
        async for raw in asr:
            event = json.loads(raw)
            kind = event.get("event")
            if kind == "session.begin":
                self.ready = True
                await coach.send("ready")
            elif kind == "error":
                if event.get("is_fatal", True):
                    raise ProviderFailure("Saaras stopped listening. Check Sarvam credentials and model access.")
                await coach.send("notice", detail="Saaras rejected part of the audio stream.")
            elif kind in {"vad.speech_start", "vad.speech_end", "transcript.partial", "transcript.final"}:
                index = event.get("utterance_idx")
                if type(index) is not int or index <= self.finalized:
                    continue
                if kind == "transcript.final":
                    self.finalized = index
                if coach.closing or coach.muted or index <= self.suppressed:
                    continue
                if index > self.last_turn:
                    self.last_turn = index
                    await coach.interrupt()
                    await self.retire_warm()
                if index < self.last_turn:
                    continue
                if kind == "vad.speech_end":
                    await coach.send("speech_end")
                if kind.startswith("transcript."):
                    text = event.get("text")
                    if not isinstance(text, str) or not text.strip():
                        continue
                    final = kind == "transcript.final"
                    await coach.send("caption", text=text[:2500], final=final)
                    if final:
                        if not self.warm_socket and not IMMEDIATE.fullmatch(text.strip()):
                            self.warm_tts()
                        self.launch_turn(index, text, event.get("language") or event.get("language_code"))
        if self.ready:
            raise ProviderFailure("The Saaras stream disconnected. Start voice again.")

    def launch_turn(self, index, text, language):
        if IMMEDIATE.fullmatch(text.strip()):
            self.unhandled.clear()
            self.coach.launch(text, self.speak, self.coach.generation)
            return
        now = time.monotonic()
        while self.unhandled and now - self.unhandled[0][1] > 8:
            self.unhandled.popleft()
        self.unhandled.append((index, now, text[:2500]))
        utterance = "\n".join(fragment for _, _, fragment in self.unhandled)[-4200:]

        def accepted():
            while self.unhandled and self.unhandled[0][0] <= index:
                self.unhandled.popleft()

        # A thought split by a brief pause survives supersession. Once a decision is
        # handled its words are no longer eligible for replay as a business command.
        self.coach.launch(utterance, self.speak, self.coach.generation,
                          language_hint=language[:30] if isinstance(language, str) else None,
                          accepted=accepted)

    async def speak(self, text, language, generation):
        coach = self.coach
        async with asyncio.timeout(20):
            warm, self.warm_socket = self.warm_socket, None
            tts = await warm if warm else await self.open_tts()
            try:
                if generation != coach.generation:
                    return
                await tts.send(json.dumps({"type": "config", "data": {
                    "language_code": "en-IN" if language == "en" else "hi-IN",
                    "speaker": self.settings.tts_voice, "pace": 1.0, "speech_sample_rate": "24000",
                    "output_audio_codec": "linear16", "min_buffer_size": 30, "enable_preprocessing": True,
                }}))
                await tts.send(json.dumps({"type": "text", "data": {"text": text}}))
                await tts.send('{"type":"flush"}')
                async for raw in tts:
                    if generation != coach.generation:
                        return
                    event = json.loads(raw)
                    data = event.get("data") or {}
                    if event.get("type") == "audio" and isinstance(data.get("audio"), str):
                        await coach.send("audio", generation=generation, pcm=data["audio"])
                    elif event.get("type") == "event" and data.get("event_type") == "final":
                        await coach.send("audio_end", generation=generation)
                        return
                    elif event.get("type") == "error":
                        raise ProviderFailure("Bulbul could not speak this reply.")
                raise ProviderFailure("Bulbul disconnected before the reply finished.")
            finally:
                await tts.close()


async def run_pair(*coroutines):
    tasks = [asyncio.create_task(coroutine) for coroutine in coroutines]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
