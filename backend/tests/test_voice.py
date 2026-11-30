import asyncio
import json
import os
import tempfile
import threading
import unittest
from contextlib import ExitStack
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import AsyncMock, patch

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.main import create_app
from app.modules.instruction.models import Workshop, WorkshopSummary
from app.modules.learning.wrap import JournalDraft
from app.voice.answers import Evidence, RecallDecision, candidates, recall_speech, resolve_answer
from app.voice.reasoning import AdaptedStep, Decision, Diagram, PracticeEvidence, WrapDecision, compose

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = {"origin": "http://testserver", "host": "testserver"}


class VoiceContextTest(unittest.TestCase):
    def setUp(self):
        fixture = json.loads((ROOT.parent / "data/seed/workshops/paper-folding.json").read_text())
        summary = WorkshopSummary(**{
            key: fixture[key]
            for key in ("id", "title", "description", "craft", "instructor_name", "illustrative")
        })
        self.workshop = Workshop(summary, fixture["objectives"], fixture["activities"],
                                 fixture["sources"], fixture["knowledge"])

    def test_viewed_step_and_follow_up_evidence_influence_retrieval(self):
        active, _, viewed, _ = self.workshop.activities[0]["steps"]
        ranked = candidates(self.workshop, "What do I do on this step?", [], active, viewed_step=viewed)
        self.assertIn(next(iter(ranked)), viewed["knowledge_ids"])
        ranked = candidates(self.workshop, "What about that?", [{"learner": "", "evidence_ids": ["swan-head"]}])
        self.assertEqual(next(iter(ranked)), "swan-head")
        self.assertIn("paper-choice", ranked)

    def test_voice_recall_distinguishes_facts_and_general_guidance(self):
        name = self.workshop.summary.instructor_name
        decision = RecallDecision(
            language="en", policy="speak", grounded_answer=f"{name} taught the workshop.",
            evidence=[], supplementary_advice="", clarification="", fact_ids=["instructor_name"],
        )
        answer = resolve_answer(decision, self.workshop, {})
        self.assertEqual(recall_speech(decision, answer), f"{name} taught the workshop.")
        self.assertEqual(answer["citations"], [])

        decision.grounded_answer = "Someone else taught the workshop."
        decision.supplementary_advice = "Try a spare sheet first."
        answer = resolve_answer(decision, self.workshop, {})
        self.assertFalse(answer["grounded"])
        self.assertEqual(recall_speech(decision, answer), "Here’s a general suggestion. Try a spare sheet first.")
        decision.asks_about_workshop = True
        self.assertIn(answer["text"], recall_speech(decision, answer))

    def test_recall_expansion_can_match_a_spoken_variant(self):
        items = [
            {"id": "unrelated", "techniques": ["paper"], "text": "Use a square sheet."},
            {"id": "crease", "techniques": ["crease"], "text": "Hold the endpoints steady."},
        ]
        workshop = Workshop(self.workshop.summary, [], [], [], items)
        self.assertEqual(next(iter(candidates(workshop, "What about creasing?", [], expand_query=True))), "crease")

    def test_afterclass_reply_has_no_workshop_attribution_or_advice(self):
        decision = RecallDecision(
            language="en", policy="speak", grounded_answer="", evidence=[],
            supplementary_advice="", clarification="",
            about_afterclass="I matched your question against the saved workshop notes.",
        )
        answer = resolve_answer(decision, self.workshop, {})
        self.assertEqual(recall_speech(decision, answer), decision.about_afterclass)
        self.assertEqual(answer["citations"], [])
        self.assertFalse(answer["grounded"])


class ProviderSocket:
    def __init__(self, events):
        self.events = asyncio.Queue()
        for event in events:
            self.events.put_nowait(event)
        self.sent = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def recv(self, *, decode=True):
        message = json.dumps(await self.events.get())
        return message if decode else message.encode()

    async def __anext__(self):
        return await self.recv()

    def __aiter__(self):
        return self

    async def close(self, *, code=1000, reason=""):
        pass

    async def send(self, raw):
        event = json.loads(raw)
        self.sent.append(event)
        if event.get("type") == "session.commentary.append":
            self.events.put_nowait({"type": "session.output_transcript.delta", "delta": event["content"]})


class VoiceCheckpointTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.url = f"sqlite:///{Path(directory.name) / 'voice.sqlite3'}"
        self.seed = ROOT.parent / "data/seed/workshops"
        with patch.dict(os.environ, {"DATABASE_URL": self.url, "WORKSHOP_SEED_DIR": str(self.seed)}):
            command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
            from app.seed import main
            with patch("sys.argv", ["seed"]):
                main()

    def client(self, pipeline="off"):
        with patch.dict(os.environ, {
            "VOICE_PIPELINE": pipeline, "OPENAI_API_KEY": "test-openai", "SARVAM_API_KEY": "test-sarvam",
            "APP_ENV": "production", "VOICE_INSPECT": "1",
        }):
            return TestClient(create_app(Settings(self.url, self.seed)))

    @staticmethod
    def start_practice(client, *, prepare=True):
        client.post("/api/v1/learning/identity")
        response = client.post("/api/v1/learning/workshops/paper-folding/practices",
                               json={"activity_id": "fold-a-kite-base"})
        practice = response.json()
        if not prepare:
            return practice
        return client.post(f"/api/v1/learning/practices/{practice['id']}/prepare", json={"version": 0}).json()

    @staticmethod
    async def decide(_model, contract, _prompts, _context, _inspect):
        if contract is Diagram:
            return Diagram(svg='<svg viewBox="0 0 20 20"><line x1="0" y1="0" x2="20" y2="20"/></svg>', alt="Diagonal crease")
        next_step = _context["practice"]["upcoming_steps"][0]
        return Decision(language="en", policy="speak", command="complete", mode="imitation",
                        speech="Line up the corners before you press the crease.", cue_step_id=next_step["id"],
                        card="", diagram=False)

    def test_practice_saves_multiple_observations_and_validates_claim_citations(self):
        text = "The corners are off. The paper keeps slipping."
        asr = ProviderSocket([
            {"event": "session.begin"},
            {"event": "transcript.final", "utterance_idx": 0, "text": text},
        ])
        tts = ProviderSocket([{"type": "event", "data": {"event_type": "final"}}])

        async def decide(_model, _contract, _prompts, context, _inspect):
            sources = {source["id"]: source for source in context["sources"]}
            return Decision(
                language="en", policy="speak", command="none", mode="understanding",
                speech="Align the tips first. Press lightly before firming the crease.",
                card="", diagram=False,
                observations=["The corners are off", "The paper keeps slipping",
                              "the corners are off", "the paper tore"],
                evidence=[
                    PracticeEvidence(source_id="centre-crease", quote=sources["centre-crease"]["text"][:45],
                                     claim="Align the tips first."),
                    PracticeEvidence(source_id="crease-method", quote=sources["crease-method"]["text"][:45],
                                     claim="Press lightly before firming the crease."),
                    PracticeEvidence(source_id="crease-method", quote="Invented source quote",
                                     claim="Press lightly before firming the crease."),
                ],
            )

        with self.client("b4") as client:
            practice = self.start_practice(client)
            path = f"/api/v1/learning/practices/{practice['id']}"
            with (
                patch("app.voice.b4.Sarvam.socket", return_value=asr),
                patch("app.voice.b4.Sarvam.open_tts", new=AsyncMock(return_value=tts)),
                patch("app.voice.reasoning.OpenAI.structured", side_effect=decide),
                client.websocket_connect(
                    f"/api/v1/voice/socket?workshop=paper-folding&practice={practice['id']}", headers=ORIGIN,
                ) as socket,
            ):
                events = [socket.receive_json() for _ in range(5)]
                self.assertEqual(events[-2]["type"], "guidance")
                self.assertEqual([item["claim"] for item in events[-2]["citations"]],
                                 ["Align the tips first.", "Press lightly before firming the crease."])
                socket.send_json({"type": "end"})
            client.post(f"{path}/transition", json={"action": "finish-early", "version": practice["version"]})
            observations = client.get(f"{path}/reflection").json()["observations"]
            self.assertCountEqual([item["text"] for item in observations],
                                  ["The corners are off", "The paper keeps slipping"])

    def test_b4_commits_then_streams_and_saves_diagram(self):
        asr = ProviderSocket([
            {"event": "session.begin"},
            {"event": "vad.speech_start", "utterance_idx": 0},
            {"event": "vad.speech_end", "utterance_idx": 0},
            {"event": "transcript.final", "utterance_idx": 0, "text": "I finished this fold."},
        ])
        tts = ProviderSocket([{"type": "audio", "data": {"audio": "AAA="}},
                              {"type": "event", "data": {"event_type": "final"}}])
        with self.client("b4") as client:
            practice = self.start_practice(client)
            path = f"/api/v1/voice/socket?workshop=paper-folding&practice={practice['id']}&inspect=1"
            with (
                patch("app.voice.b4.Sarvam.socket", return_value=asr),
                patch("app.voice.b4.Sarvam.open_tts", new=AsyncMock(return_value=tts)),
                patch("app.voice.reasoning.OpenAI.structured", side_effect=self.decide),
                client.websocket_connect(path, headers=ORIGIN) as websocket,
            ):
                names = ["ready", "audio_stop", "speech_end", "caption", "practice", "guidance", "audio", "audio_end"]
                events = [websocket.receive_json() for _ in names]
                self.assertEqual([event["type"] for event in events], names)
                self.assertEqual(events[4]["practice"]["completed_steps"], 1)
                self.assertEqual(tts.sent[1]["data"]["text"], "Line up the corners before you press the crease.")
                websocket.send_json({"type": "visual", "step_id": practice["steps"][1]["id"],
                                     "plan_revision": 1, "generate": True})
                visual = websocket.receive_json()
                self.assertEqual(visual["type"], "visual")
                self.assertEqual(visual["alt"], "Diagonal crease")
                websocket.send_json({"type": "end"})
            url = f"/api/v1/voice/practices/{practice['id']}/visual?revision=1&step={practice['steps'][1]['id']}"
            self.assertEqual(client.get(url).json()["alt"], "Diagonal crease")
        with self.client() as other:
            other.post("/api/v1/learning/identity")
            self.assertEqual(other.get(url).status_code, 404)

    def test_b4_cancels_playback_on_new_speech_without_rolling_back(self):
        asr = ProviderSocket([
            {"event": "session.begin"},
            {"event": "transcript.final", "utterance_idx": 0, "text": "I finished this fold."},
        ])
        # This stream stays open after the first chunk so a learner can interrupt it.
        tts = ProviderSocket([{"type": "audio", "data": {"audio": "AAA="}}])
        tts.close = AsyncMock()
        with self.client("b4") as client:
            practice = self.start_practice(client)
            path = f"/api/v1/voice/socket?workshop=paper-folding&practice={practice['id']}"
            with (
                patch("app.voice.b4.Sarvam.socket", return_value=asr),
                patch("app.voice.b4.Sarvam.open_tts", new=AsyncMock(return_value=tts)),
                patch("app.voice.reasoning.OpenAI.structured", side_effect=self.decide),
                client.websocket_connect(path, headers=ORIGIN) as websocket,
            ):
                events = [websocket.receive_json() for _ in range(6)]
                self.assertEqual(events[-1]["type"], "audio")
                client.portal.call(asr.events.put_nowait, {"event": "vad.speech_start", "utterance_idx": 1})
                interrupt = websocket.receive_json()
                self.assertEqual(interrupt["type"], "audio_stop")
                self.assertGreater(interrupt["generation"], events[-1]["generation"])
                state = client.get(f"/api/v1/learning/practices/{practice['id']}").json()
                self.assertEqual(state["practice"]["completed_steps"], 1)
                websocket.send_json({"type": "end"})
            tts.close.assert_awaited_once()

    def test_b3_delivers_matched_commentary_without_waiting_on_the_player(self):
        commentary_sent = threading.Event()

        class AcknowledgingLive(ProviderSocket):
            async def send(self, raw):
                event = json.loads(raw)
                self.sent.append(event)
                if event["type"] == "session.commentary.append":
                    self.events.put_nowait({"type": "session.commentary.appended", "client_event_id": event["event_id"]})
                    commentary_sent.set()

        live = AcknowledgingLive([
            {"type": "session.input_transcript.delta", "event_id": "noise", "delta": "…", "start_ms": 0, "end_ms": 100},
            {"type": "session.input_transcript.delta", "event_id": "a", "delta": "I finished this fold.", "start_ms": 0, "end_ms": 750},
            {"type": "session.output_transcript.delta", "event_id": "ack", "delta": "Let me check.",
             "start_ms": 800, "end_ms": 1050},
        ])
        with self.client("b3") as client:
            practice = self.start_practice(client)
            path = f"/api/v1/voice/socket?workshop=paper-folding&practice={practice['id']}"
            with (
                patch("app.voice.api.offer", new=AsyncMock(return_value=("live_1", "v=0\nanswer"))) as offer,
                patch("openai.lib._websocket._WebSocketConnect", new=AsyncMock(return_value=live)),
                patch("app.voice.reasoning.OpenAI.structured", side_effect=self.decide),
                self.assertLogs("uvicorn.error.afterclass.b3", level="INFO") as logs,
                client.websocket_connect(path, headers=ORIGIN) as websocket,
            ):
                websocket.send_json({"type": "offer", "sdp": "v=0\noffer"})
                names = ["answer", "ready", "audio_stop", "caption", "live_practice_delta", "caption",
                         "speech_end", "practice", "guidance", "native_audio"]
                events = [websocket.receive_json() for _ in names[:-1]]
                history = offer.await_args.kwargs["practice_input"]
                snapshot = json.loads(history[0]["content"][0]["text"].split("\n", 1)[1])
                self.assertEqual(snapshot["practice_state"]["version"], practice["version"])
                self.assertEqual(snapshot["activity"]["ordered_steps"][0]["id"], practice["steps"][0]["id"])
                self.assertEqual(snapshot["learner"]["equipment_checked"], [])
                linked = {key for card in practice["steps"][:2] for key in card["knowledge_ids"]}
                self.assertTrue(snapshot["teaching_knowledge"])
                self.assertLessEqual(len(snapshot["teaching_knowledge"]), 6)
                self.assertTrue(all(item["id"] in linked for item in snapshot["teaching_knowledge"]))
                self.assertEqual(live.sent, [])
                client.portal.call(live.events.put_nowait, {
                    "type": "session.delegation.created", "event_id": "b", "offset_ms": 3350,
                    "delegation": {"target": "client", "id": "item_1"},
                })
                events.append(websocket.receive_json())
                self.assertEqual([event["type"] for event in events], names)
                self.assertEqual(events[4]["delta"], "Let me check.")
                self.assertEqual(events[7]["practice"]["completed_steps"], 1)
                self.assertTrue(commentary_sent.wait(2))
                self.assertEqual(len(live.sent), 1)
                self.assertEqual(live.sent[0]["type"], "session.commentary.append")
                self.assertEqual(live.sent[0]["delegation_id"], "item_1")
                self.assertEqual(live.sent[0]["content"], "Line up the corners before you press the crease.")
                self.assertEqual(events[-1]["reply_id"], live.sent[0]["event_id"])
                websocket.send_json({"type": "sync", "step_id": practice["steps"][1]["id"], "plan_revision": 1})
                client.portal.call(asyncio.sleep, 0.03)
                self.assertEqual(live.sent[1]["type"], "session.instructions.append")
                screen = json.loads(live.sent[1]["content"].split("\n", 1)[1])
                self.assertEqual(screen["current_step"]["id"], practice["steps"][1]["id"])
                reply_id = events[-1]["reply_id"]
                client.portal.call(live.events.put_nowait, {
                    "type": "session.output_transcript.delta", "event_id": "unattributed",
                    "delta": "Separate speech.", "start_ms": 1200, "end_ms": 1400,
                })
                self.assertEqual(websocket.receive_json()["type"], "live_practice_delta")
                client.portal.call(live.events.put_nowait, {
                    "type": "session.output_transcript.delta", "event_id": "spoken", "delta": "Align the corners.",
                    "client_event_id": reply_id, "start_ms": 1500,
                })
                self.assertEqual(websocket.receive_json(), {
                    "type": "native_transcript", "reply_id": reply_id, "delta": "Align the corners.",
                })
                websocket.send_json({"type": "native_guidance_received", "generation": events[-1]["generation"]})
                websocket.send_json({"type": "native_playback", "stage": "first_audio", "reply_id": reply_id})
                websocket.send_json({"type": "end"})
                client.portal.call(asyncio.sleep, 0.02)
            trace = "\n".join(logs.output)
            self.assertIn("route=live_unattributed", trace)
            self.assertIn("stage=browser_guidance_received", trace)
            self.assertIn(f"route=matched_reply gate_reply={reply_id} source_reply={reply_id}", trace)
            self.assertIn("stage=browser_first_audio", trace)
            self.assertNotIn("Align the corners.", trace)

    def test_b3_checklist_and_silent_handoff(self):
        live = ProviderSocket([
            {"type": "session.input_transcript.delta", "event_id": "first", "delta": "One moment",
             "start_ms": 0, "end_ms": 500},
            {"type": "session.input_transcript.delta", "event_id": "second", "delta": " please.",
             "start_ms": 900, "end_ms": 1300},
            {"type": "session.delegation.created", "event_id": "task", "offset_ms": 1400,
             "delegation": {"target": "client", "id": "item_wait"}},
        ])
        with self.client("b3") as client:
            practice = self.start_practice(client, prepare=False)
            decision = Decision(language="en", policy="silent", command="none", mode=None,
                                speech="", card="", diagram=False)
            with (
                patch("app.voice.api.offer", new=AsyncMock(return_value=("live_1", "v=0\nanswer"))) as offer,
                patch("openai.lib._websocket._WebSocketConnect", new=AsyncMock(return_value=live)),
                patch("app.voice.reasoning.OpenAI.structured", return_value=decision) as reason,
                client.websocket_connect(
                    f"/api/v1/voice/socket?workshop=paper-folding&practice={practice['id']}", headers=ORIGIN,
                ) as socket,
            ):
                socket.send_json({"type": "offer", "sdp": "v=0\noffer"})
                self.assertEqual([socket.receive_json()["type"] for _ in range(8)][-1], "settled")
                reason.assert_awaited_once()
                context = reason.await_args.args[3]
                self.assertEqual(context["utterance"], "One moment please.")
                startup = offer.await_args.kwargs["practice_input"][0]["content"][0]["text"]
                for state in (context["practice"], json.loads(startup.split("\n", 1)[1])["practice_state"]):
                    self.assertEqual(state["screen"], "equipment_checklist")
                    self.assertIsNone(state["current_step"])
                    self.assertEqual(state["first_step_after_readiness"]["id"], practice["steps"][0]["id"])
                client.portal.call(asyncio.sleep, 0.03)
                self.assertEqual(live.sent[0]["type"], "session.thinking.append")
                self.assertEqual(live.sent[0]["delegation_id"], "item_wait")
                socket.send_json({"type": "end"})
                client.portal.call(asyncio.sleep, 0.02)

    def test_b3_only_adds_unmatched_commentary_when_live_has_not_answered(self):
        for answered in (False, True):
            with self.subTest(answered=answered), self.client("b3") as client:
                live = ProviderSocket([
                    {"type": "session.input_transcript.delta", "event_id": "user", "delta": "Sounds good.",
                     "start_ms": 0, "end_ms": 600},
                    *([{"type": "session.output_transcript.delta", "event_id": "direct", "delta": "Great!",
                        "start_ms": 700, "end_ms": 1000}] if answered else []),
                ])
                practice = self.start_practice(client)
                decision = Decision(language="en", policy="speak", command="none", mode=None, speech="Great!",
                                    card="", diagram=False)
                with (
                    patch("app.voice.api.offer", new=AsyncMock(return_value=("live_1", "v=0\nanswer"))),
                    patch("app.voice.b3.DELEGATION_WAIT_SECONDS", 0),
                    patch("openai.lib._websocket._WebSocketConnect", new=AsyncMock(return_value=live)),
                    patch("app.voice.reasoning.OpenAI.structured", return_value=decision),
                    client.websocket_connect(
                        f"/api/v1/voice/socket?workshop=paper-folding&practice={practice['id']}", headers=ORIGIN,
                    ) as socket,
                ):
                    socket.send_json({"type": "offer", "sdp": "v=0\noffer"})
                    types = [socket.receive_json()["type"] for _ in range(8)]
                    if answered:
                        self.assertIn("live_practice_delta", types)
                        self.assertEqual(types[-1], "settled")
                        self.assertEqual(live.sent, [])
                    else:
                        self.assertEqual(types[-2:], ["guidance", "native_audio"])
                        client.portal.call(asyncio.sleep, 0.02)
                        self.assertEqual(live.sent[0]["type"], "session.commentary.append")
                        self.assertIsNone(live.sent[0]["delegation_id"])
                        self.assertIn("still waiting", live.sent[0]["content"])
                    socket.send_json({"type": "end"})
                    client.portal.call(asyncio.sleep, 0.02)

    def test_b3_recall_plays_directly_and_saves_live_transcript(self):
        live = ProviderSocket([
            {"type": "session.input_transcript.delta", "delta": "Which grinder"},
            {"type": "session.input_transcript.delta", "delta": " did Arun use?"},
            {"type": "session.output_transcript.delta", "delta": "A Timemore"},
            {"type": "session.output_transcript.delta", "delta": " Chestnut C2."},
        ])
        with (
            self.client("b3") as client,
            patch("app.voice.api.offer", new=AsyncMock(return_value=("live_1", "v=0\nanswer"))) as offer,
            patch("openai.lib._websocket._WebSocketConnect", new=AsyncMock(return_value=live)),
            patch("app.voice.reasoning.OpenAI.structured", side_effect=AssertionError("Q&A must stay in Live")) as luna,
        ):
            client.post("/api/v1/learning/identity")
            with client.websocket_connect("/api/v1/voice/socket?workshop=pour-over", headers=ORIGIN) as socket:
                socket.send_json({"type": "offer", "sdp": "v=0\noffer"})
                self.assertEqual(socket.receive_json()["type"], "answer")
                self.assertEqual(socket.receive_json()["type"], "ready")
                events = [socket.receive_json() for _ in range(4)]
                self.assertEqual([event["entry_id"] for event in events], [1, 1, 2, 2])
                self.assertEqual([event["role"] for event in events], ["You", "You", "Coach", "Coach"])
                prompt, history = offer.await_args.kwargs["recall"]
                self.assertEqual(prompt, (ROOT / "app/prompts/recall/live.md").read_text(encoding="utf-8"))
                self.assertIn("Timemore Chestnut C2", history[0]["content"][0]["text"])
                self.assertEqual(live.sent, [])
                luna.assert_not_called()
                socket.send_json({"type": "end"})
                exchange = socket.receive_json()["exchange"]
                self.assertEqual(exchange["question"], "Which grinder did Arun use?")
                self.assertEqual(exchange["answer"]["text"], "A Timemore Chestnut C2.")
                self.assertEqual(exchange["answer"]["citations"], [])
                self.assertEqual(socket.receive_json()["type"], "ended")
                with self.assertRaises(WebSocketDisconnect):
                    socket.receive_json()
            saved = client.get("/api/v1/learning/workshops/pour-over").json()["recall"]
            self.assertEqual(saved, [exchange])

    def test_typed_and_voice_recall_share_answer_and_source_validation(self):
        contexts = []

        async def answer(_model, contract, _prompts, context, _inspect):
            self.assertIs(contract, RecallDecision)
            contexts.append(context)
            source = context["sources"][0]
            invalid = "unavailable" in context["utterance"]
            return RecallDecision(
                language="en", policy="speak", grounded_answer="Keep both edges aligned as you crease.",
                evidence=[Evidence(source_id=source["id"], quote="invented evidence" if invalid else source["text"][:50])],
                supplementary_advice="Try a spare sheet first." if invalid else "", clarification="",
            )

        with self.client("b4") as client, patch("app.voice.reasoning.OpenAI.structured", side_effect=answer):
            client.post("/api/v1/learning/identity")
            base = "/api/v1/learning/workshops/paper-folding"
            first = client.post(f"{base}/recall", json={"question": "How do I keep the corners from drifting?"}).json()
            self.assertEqual(first["answer"]["text"], "Keep both edges aligned as you crease.")
            self.assertNotEqual(first["answer"]["text"], first["citation"]["passage"])
            unrelated = client.post(f"{base}/recall", json={"question": "What paper should I use?"}).json()
            gap = client.post(f"{base}/recall", json={
                "question": "What about unavailable details?", "parent_id": first["id"],
            }).json()
            self.assertFalse(gap["answer"]["citations"])
            self.assertEqual(gap["answer"]["supplementary"], "Try a spare sheet first.")
            self.assertEqual(contexts[1]["recent"], [])
            self.assertEqual(gap["parent_id"], first["id"])
            self.assertEqual([turn["learner"] for turn in contexts[2]["recent"]], [first["question"]])
            asr = ProviderSocket([
                {"event": "session.begin"},
                {"event": "transcript.final", "utterance_idx": 0, "text": "Could you explain that fold?"},
            ])
            tts = ProviderSocket([{"type": "audio", "data": {"audio": "AAA="}},
                                  {"type": "event", "data": {"event_type": "final"}}])
            with (
                patch("app.voice.b4.Sarvam.socket", return_value=asr),
                patch("app.voice.b4.Sarvam.open_tts", new=AsyncMock(return_value=tts)),
                client.websocket_connect(f"/api/v1/voice/socket?workshop=paper-folding&parent={gap['id']}",
                                         headers=ORIGIN) as socket,
            ):
                events = [socket.receive_json() for _ in range(7)]
                self.assertEqual(events[3]["type"], "recall")
                self.assertEqual(events[3]["exchange"]["parent_id"], gap["id"])
                self.assertEqual(events[4]["type"], "guidance")
                self.assertTrue(events[4]["citations"])
                self.assertEqual(tts.sent[1]["data"]["text"], first["answer"]["text"])
                socket.send_json({"type": "end"})
            self.assertEqual([context["interaction"] for context in contexts], ["typed", "typed", "typed", "voice"])
            self.assertEqual([turn["learner"] for turn in contexts[3]["recent"]], [first["question"], gap["question"]])
            self.assertIsNone(unrelated["parent_id"])

    def test_automatic_diagram_prefetch_deduplicates_and_survives_restart(self):
        started = threading.Event()
        release = threading.Event()
        calls = []

        async def draw(_model, contract, _prompts, context, _inspect):
            self.assertIs(contract, Diagram)
            calls.append(context["step"]["id"])
            if len(calls) == 1:
                started.set()
                self.assertTrue(await asyncio.to_thread(release.wait, 4))
            return Diagram(svg='<svg viewBox="0 0 20 20"><line x1="0" y1="0" x2="20" y2="20"/></svg>',
                           alt=f"Diagram for {calls[-1]}")

        with self.client() as client, patch("app.voice.reasoning.OpenAI.structured", side_effect=draw):
            practice = self.start_practice(client)
            cookie = client.cookies["afterclass_learner"]
            first, second, third = [step["id"] for step in practice["steps"][:3]]
            base = f"/api/v1/voice/practices/{practice['id']}/visual?revision=1&state=true&step="
            self.assertEqual(client.get(base + first).json()["status"], "idle")
            self.assertEqual(client.post(base + first).json()["status"], "pending")
            self.assertTrue(started.wait(3))
            self.assertEqual(client.post(base + first).json()["status"], "pending")
            self.assertEqual(client.get(base + second).json()["status"], "idle")
            release.set()
            deadline = monotonic() + 5
            while monotonic() < deadline and client.get(base + second).json()["status"] != "ready":
                sleep(0.02)
            self.assertEqual(client.get(base + second).json()["status"], "ready")
            self.assertEqual(client.get(base + third).json()["status"], "idle")
            self.assertEqual(calls, [first, second])
            self.assertEqual(client.post(base + first).json()["status"], "ready")
        with self.client() as returning:
            returning.cookies.set("afterclass_learner", cookie)
            self.assertEqual(returning.get(base + first).json()["visual"]["alt"], f"Diagram for {first}")
            self.assertEqual(returning.get(base + second).json()["visual"]["alt"], f"Diagram for {second}")
            self.assertEqual(returning.post(base.replace("revision=1", "revision=2") + first).json()["status"], "stale")
        with self.client() as other:
            other.post("/api/v1/learning/identity")
            self.assertEqual(other.post(base + first).status_code, 404)

    def test_automatic_diagram_discards_inflight_work_for_revised_step(self):
        started = threading.Event()
        release = threading.Event()
        attempted = []

        async def draw(_model, _contract, _prompts, context, _inspect):
            attempted.append(context["step"]["instruction"])
            if len(attempted) == 1:
                started.set()
                self.assertTrue(await asyncio.to_thread(release.wait, 4))
            return Diagram(svg='<svg viewBox="0 0 20 20"><line x1="0" y1="0" x2="20" y2="20"/></svg>',
                           alt=context["step"]["instruction"])

        with self.client() as client, patch("app.voice.reasoning.OpenAI.structured", side_effect=draw):
            practice = self.start_practice(client)
            first = practice["steps"][0]["id"]
            url = f"/api/v1/voice/practices/{practice['id']}/visual"
            current = f"{url}?revision=1&step={first}&state=true"
            self.assertEqual(client.post(current).json()["status"], "pending")
            self.assertTrue(started.wait(3))
            revised = [{key: step[key] for key in ("id", "title", "instruction", "checkpoint")} for step in practice["steps"]]
            revised[0]["instruction"] = "Set the square on a flat surface with one corner pointing toward you."
            response = client.post(f"/api/v1/learning/practices/{practice['id']}/revise-plan", json={
                "version": practice["version"], "pending_steps": revised, "reason": "Clarify the orientation.",
            })
            self.assertEqual(response.status_code, 200, response.text)
            release.set()
            updated = current.replace("revision=1", "revision=2")
            self.assertEqual(client.post(updated).json()["status"], "pending")
            deadline = monotonic() + 5
            while monotonic() < deadline and client.get(updated).json()["status"] != "ready":
                sleep(0.02)
            self.assertEqual(client.get(updated).json()["visual"]["alt"], revised[0]["instruction"])
            self.assertEqual(client.get(current).json()["status"], "stale")

    def test_b4_carries_an_unhandled_fragment_forward_without_replaying_progress(self):
        started = threading.Event()
        release_first = asyncio.Event()
        contexts = []

        async def preview(_model, _contract, _prompts, context, _inspect):
            contexts.append(context)
            if len(contexts) == 1:
                started.set()
                await release_first.wait()
            return Decision(language="en", policy="speak", command="none", mode="understanding",
                            speech="The following step brings the edges to the centre.",
                            card="", diagram=False)

        asr = ProviderSocket([{"event": "session.begin"},
                              {"event": "transcript.final", "utterance_idx": 0, "text": "The tips are uneven"}])
        tts = ProviderSocket([{"type": "audio", "data": {"audio": "AAA="}},
                              {"type": "event", "data": {"event_type": "final"}}])
        with self.client("b4") as client:
            practice = self.start_practice(client)
            path = f"/api/v1/voice/socket?workshop=paper-folding&practice={practice['id']}"
            with (
                patch("app.voice.b4.Sarvam.socket", return_value=asr),
                patch("app.voice.b4.Sarvam.open_tts", new=AsyncMock(return_value=tts)),
                patch("app.voice.reasoning.OpenAI.structured", side_effect=preview),
                client.websocket_connect(path, headers=ORIGIN) as socket,
            ):
                self.assertEqual([socket.receive_json()["type"] for _ in range(3)], ["ready", "audio_stop", "caption"])
                self.assertTrue(started.wait(2))
                client.portal.call(asr.events.put_nowait, {
                    "event": "transcript.final", "utterance_idx": 1, "text": "What comes next?", "language": "en-IN",
                })
                self.assertEqual([socket.receive_json()["type"] for _ in range(5)],
                                 ["audio_stop", "caption", "guidance", "audio", "audio_end"])
                self.assertEqual(contexts[-1]["utterance"], "The tips are uneven\nWhat comes next?")
                self.assertEqual(contexts[-1]["recognition_language_hint"], "en-IN")
                self.assertTrue(contexts[-1]["practice"]["upcoming_steps"])
                self.assertEqual(client.get(f"/api/v1/learning/practices/{practice['id']}").json()["practice"]["completed_steps"], 0)
                client.portal.call(release_first.set)
                socket.send_json({"type": "end"})

    def test_spoken_revision_preserves_completed_work_and_rejects_a_mismatched_cue(self):
        async def revise(_model, _contract, _prompts, context, _inspect):
            snapshot = context["practice"]
            pending_steps = [snapshot["current_step"], *snapshot["upcoming_steps"]]
            steps = [AdaptedStep.model_validate(item) for item in pending_steps]
            steps[0].instruction = "Align the tips first. Then press the centre crease."
            return Decision(language="en", policy="speak", command="revise", mode="adaptation",
                            speech="Do the finished step again.", cue_step_id=snapshot["completed_steps"][0]["id"],
                            card="", diagram=False, revision_steps=steps,
                            revision_reason="Adjust the folding cue.")

        asr = ProviderSocket([{"event": "session.begin"}, {"event": "transcript.final", "utterance_idx": 0,
                             "text": "Can we change this step so I align the tips first?"}])
        tts = ProviderSocket([{"type": "audio", "data": {"audio": "AAA="}},
                              {"type": "event", "data": {"event_type": "final"}}])
        with self.client("b4") as client:
            practice = self.start_practice(client)
            resource = f"/api/v1/learning/practices/{practice['id']}"
            client.post(f"{resource}/complete-step", json={
                "version": practice["version"], "step_id": practice["steps"][0]["id"],
            }).raise_for_status()
            path = f"/api/v1/voice/socket?workshop=paper-folding&practice={practice['id']}"
            with (
                patch("app.voice.b4.Sarvam.socket", return_value=asr),
                patch("app.voice.b4.Sarvam.open_tts", new=AsyncMock(return_value=tts)),
                patch("app.voice.reasoning.OpenAI.structured", side_effect=revise),
                client.websocket_connect(path, headers=ORIGIN) as socket,
            ):
                events = [socket.receive_json() for _ in range(7)]
                self.assertEqual(events[3]["type"], "practice")
                self.assertEqual(events[3]["practice"]["completed_steps"], 1)
                self.assertEqual(events[3]["practice"]["plan_revision"], 2)
                self.assertEqual(events[3]["practice"]["steps"][0], practice["steps"][0])
                self.assertIn("Align the tips first.", tts.sent[1]["data"]["text"])
                self.assertNotIn("Do the finished step again.", tts.sent[1]["data"]["text"])
                socket.send_json({"type": "end"})
            self.assertEqual(client.get(resource).json()["plan_history"][0]["revision"], 1)

    def test_both_pipelines_reflect_save_and_close_after_playback(self):
        async def decide(_model, contract, _prompts, context, _inspect):
            if contract is Decision:
                return Decision(language="en", policy="speak", command="complete", mode="imitation",
                                speech="The fold is complete.", card="", diagram=False)
            stage = context["wrap"]["stage"]
            text = context["utterance"]
            if stage == "reflection":
                if "different question" in text:
                    return WrapDecision(language="en", action="repeat", speech="", next_question="",
                                        close_after=False, draft=None)
                return WrapDecision(language="en", action="answer", speech="", next_question="",
                                    close_after=False, draft=JournalDraft(
                                        went_well="The edges lined up.", difficulty="", discovery="",
                                        improvement_focus="Check the tips before pressing.",
                                        experiment="Compare two paper weights.",
                                    ))
            if stage == "journal":
                action = "close" if "wrap up" in text else "save"
                return WrapDecision(language="en", action=action, speech="", next_question="",
                                    draft=None, close_after=False)
            return WrapDecision(language="hinglish" if "bas ho gaya" in text else "en",
                                action="close" if "bas ho gaya" in text else "chat",
                                speech="Agli practice mein milte hain." if "bas ho gaya" in text else "Try the same setup once more.",
                                next_question="", draft=None, close_after=False)

        def next_event(socket, target):
            for _ in range(16):
                event = socket.receive_json()
                if event["type"] == target:
                    return event
            self.fail(f"Did not receive {target}")

        for pipeline in ("b4", "b3"):
            with self.subTest(pipeline=pipeline), self.client(pipeline) as client:
                practice = self.start_practice(client)
                resource = f"/api/v1/learning/practices/{practice['id']}"
                for step in practice["steps"][:-1]:
                    practice = client.post(f"{resource}/complete-step", json={
                        "version": practice["version"], "step_id": step["id"],
                    }).json()
                provider = ProviderSocket([{"event": "session.begin"}] if pipeline == "b4" else [])
                counter = 0

                def speech(text):
                    nonlocal counter
                    counter += 1
                    event = ({"event": "transcript.final", "utterance_idx": counter, "text": text}
                             if pipeline == "b4" else {"type": "session.input_transcript.delta", "delta": text,
                             "start_ms": counter * 1000, "end_ms": counter * 1000 + 500, "event_id": str(counter)})
                    client.portal.call(provider.events.put_nowait, event)

                with ExitStack() as stack:
                    stack.enter_context(patch("app.voice.reasoning.OpenAI.structured", side_effect=decide))
                    if pipeline == "b4":
                        stack.enter_context(patch("app.voice.b4.Sarvam.socket", return_value=provider))
                        stack.enter_context(patch("app.voice.b4.Sarvam.open_tts", new=AsyncMock(side_effect=lambda: ProviderSocket([
                            {"type": "audio", "data": {"audio": "AAA="}},
                            {"type": "event", "data": {"event_type": "final"}},
                        ]))))
                    else:
                        stack.enter_context(patch("app.voice.api.offer", new=AsyncMock(return_value=("live_1", "v=0\nanswer"))))
                        stack.enter_context(patch("openai.lib._websocket._WebSocketConnect", new=AsyncMock(return_value=provider)))

                    socket = stack.enter_context(client.websocket_connect(
                        f"/api/v1/voice/socket?workshop=paper-folding&practice={practice['id']}", headers=ORIGIN,
                    ))
                    if pipeline == "b3":
                        socket.send_json({"type": "offer", "sdp": "v=0\noffer"})
                    next_event(socket, "ready")
                    def finish_spoken_turn():
                        if pipeline == "b4":
                            next_event(socket, "audio_end")
                        else:
                            event = next_event(socket, "native_audio")
                            socket.send_json({"type": "native_playback", "stage": "media_playing", "reply_id": event["reply_id"]})
                            return event

                    speech("I finished the last fold.")
                    completed = next_event(socket, "practice")["practice"]
                    self.assertEqual(completed["status"], "completed")
                    reflection = next_event(socket, "wrap")
                    self.assertEqual(reflection["wrap"]["stage"], "reflection")
                    self.assertIn("reflect", next_event(socket, "guidance")["text"])
                    finish_spoken_turn()

                    speech("That was a different question.")
                    repeated = next_event(socket, "wrap")["wrap"]
                    self.assertEqual(repeated, reflection["wrap"])
                    self.assertEqual(next_event(socket, "guidance")["text"], repeated["question"])
                    repeated_audio = finish_spoken_turn()
                    if pipeline == "b3":
                        self.assertEqual(repeated_audio["text"], repeated["question"])

                    speech("The edges lined up.")
                    if pipeline == "b3":
                        client.portal.call(provider.events.put_nowait, {
                            "type": "session.output_transcript.delta", "event_id": "review-ack", "delta": "Okay.",
                            "start_ms": counter * 1000 + 600, "end_ms": counter * 1000 + 800,
                        })
                    journal = next_event(socket, "wrap")
                    self.assertEqual(journal["wrap"]["stage"], "journal")
                    self.assertIsNone(journal["journal"])
                    journal_audio = finish_spoken_turn()
                    if pipeline == "b3":
                        client.portal.call(asyncio.sleep, 0.02)
                        sent = next(i for i, event in enumerate(provider.sent)
                                    if event.get("event_id") == journal_audio["reply_id"])
                        review = json.loads(provider.sent[sent - 1]["content"].split("\n", 1)[1])["review"]
                        self.assertEqual(review["stage"], "journal")
                        self.assertEqual(review["version"], journal["wrap"]["version"])

                    speech("Let's wrap up.")
                    self.assertEqual(next_event(socket, "wrap")["wrap"]["stage"], "journal")
                    self.assertIn("discard", next_event(socket, "guidance")["text"])
                    finish_spoken_turn()

                    speech("Yes, save it.")
                    saved = next_event(socket, "wrap")
                    self.assertEqual(saved["wrap"]["stage"], "closure")
                    self.assertEqual(saved["journal"]["summary"]["went_well"], "The edges lined up.")
                    finish_spoken_turn()

                    speech("Anything to keep in mind next time?")
                    next_event(socket, "wrap")
                    self.assertIn("shall we close", next_event(socket, "guidance")["text"])
                    finish_spoken_turn()

                    speech("Haan, bas ho gaya.")
                    self.assertEqual(next_event(socket, "wrap")["wrap"]["stage"], "closed")
                    self.assertIn("Agli practice", next_event(socket, "closing")["text"])
                    if pipeline == "b3":
                        finish_spoken_turn()
                    next_event(socket, "farewell_end")
                    socket.send_json({"type": "playback_done"})
                    next_event(socket, "ended")
                    with self.assertRaises(WebSocketDisconnect):
                        socket.receive_json()
                    client.portal.call(asyncio.sleep, 0.02)
                persisted = client.get(f"{resource}/reflection").json()
                self.assertEqual(persisted["wrap"]["stage"], "closed")
                duplicate = client.post(f"{resource}/reflection", json={"action": "close", "version": 0})
                self.assertEqual(duplicate.json(), persisted)
                repeat = client.post("/api/v1/learning/workshops/paper-folding/practices",
                                     json={"activity_id": "fold-a-kite-base"}).json()
                self.assertEqual(repeat["focus"], "Check the tips before pressing.")

    def test_new_pour_over_attempt_has_six_steps_and_tastes_in_reflection(self):
        with self.client() as client:
            client.post("/api/v1/learning/identity")
            practice = client.post("/api/v1/learning/workshops/pour-over/practices",
                                   json={"activity_id": "brew-a-balanced-cup"}).json()
            self.assertEqual(len(practice["steps"]), 6)
            self.assertEqual(practice["steps"][-1]["id"], "finish-drawdown")
            resource = f"/api/v1/learning/practices/{practice['id']}"
            practice = client.post(f"{resource}/prepare", json={"version": practice["version"]}).json()
            for step in practice["steps"]:
                practice = client.post(f"{resource}/complete-step", json={
                    "step_id": step["id"], "version": practice["version"],
                }).json()
            reflection = client.get(f"{resource}/reflection").json()["wrap"]
            self.assertEqual(reflection["stage"], "reflection")
            self.assertIn("cool enough to sip", reflection["question"])

    def test_immediate_disconnect_preserves_partial_progress_without_a_model_call(self):
        provider = ProviderSocket([
            {"event": "session.begin"},
            {"event": "transcript.final", "utterance_idx": 0, "text": "Stop listening."},
        ])
        with self.client("b4") as client:
            practice = self.start_practice(client)
            resource = f"/api/v1/learning/practices/{practice['id']}"
            partial = client.post(f"{resource}/transition", json={
                "version": practice["version"], "action": "finish-early",
            }).json()
            with (
                patch("app.voice.b4.Sarvam.socket", return_value=provider),
                patch("app.voice.b4.Sarvam.open_tts", new=AsyncMock(return_value=ProviderSocket([]))),
                patch("app.voice.reasoning.OpenAI.structured", new=AsyncMock()) as model,
                client.websocket_connect(f"/api/v1/voice/socket?workshop=paper-folding&practice={practice['id']}",
                                         headers=ORIGIN) as socket,
            ):
                self.assertEqual([socket.receive_json()["type"] for _ in range(4)],
                                 ["ready", "audio_stop", "caption", "ended"])
                model.assert_not_called()
                with self.assertRaises(WebSocketDisconnect):
                    socket.receive_json()
                client.portal.call(asyncio.sleep, 0.02)
            self.assertEqual(client.get(resource).json()["practice"], partial)
            self.assertEqual(client.get(f"{resource}/reflection").json()["wrap"]["stage"], "reflection")

    def test_voice_auth_and_keyless_configuration(self):
        with self.client() as client:
            self.assertEqual(client.get("/api/v1/voice/status").json()["pipeline"], "off")
            with self.assertRaises(WebSocketDisconnect):
                with client.websocket_connect("/api/v1/voice/socket", headers=ORIGIN):
                    pass
            client.post("/api/v1/learning/identity")
            with self.assertRaises(WebSocketDisconnect):
                with client.websocket_connect("/api/v1/voice/socket", headers={**ORIGIN, "origin": "https://other.test"}):
                    pass
            with client.websocket_connect("/api/v1/voice/socket", headers=ORIGIN) as websocket:
                self.assertIn("disabled", websocket.receive_json()["detail"])

    def test_prompt_edits_change_content_hash(self):
        with tempfile.TemporaryDirectory() as directory, patch("app.voice.reasoning.PROMPTS", Path(directory)):
            prompt = Path(directory) / "example.md"
            prompt.write_text("First")
            first, first_hashes = compose("example.md")
            prompt.write_text("Second")
            second, second_hashes = compose("example.md")
            self.assertEqual((first, second), ("First", "Second"))
            self.assertNotEqual(first_hashes, second_hashes)
