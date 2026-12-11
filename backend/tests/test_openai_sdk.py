import json
from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock

import httpx2
from openai import AsyncOpenAI

from app.modules.voice.answers import ignore_inspection
from app.modules.voice.b3 import offer
from app.modules.voice.reasoning import Diagram, OpenAI, ProviderFailure
from app.modules.voice.luna_chain import LunaChain


class OpenAISDKTest(IsolatedAsyncioTestCase):
    async def test_luna_chains_current_turns_and_reseeds_a_missing_parent(self):
        def completion(identifier):
            return SimpleNamespace(type="response.completed", response=SimpleNamespace(id=identifier))

        socket = SimpleNamespace(
            response=SimpleNamespace(create=AsyncMock()),
            recv=AsyncMock(side_effect=[
                completion("resp_first"), completion("resp_second"),
                SimpleNamespace(type="error", code="previous_response_not_found"), completion("resp_third"),
                completion("resp_wrap"),
            ]),
            close=AsyncMock(),
        )
        client = SimpleNamespace(responses=SimpleNamespace(connect=Mock(return_value=SimpleNamespace(
            enter=AsyncMock(return_value=socket),
        ))))
        chain = LunaChain(client)
        original = {"utterance": "How much water?", "practice": {"version": 1}, "recent": [],
                    "sources": [{"id": "amount", "text": "Use 250 grams."}]}
        advance = {**original, "utterance": "Next", "practice": {"version": 2}}
        current = lambda: True
        validate = lambda result: result.id
        _, _, first = await chain.create("Decision", "Practice", original, {"store": False}, current, validate)
        _, _, second = await chain.create("Decision", "Practice", advance, {"store": False}, current, validate)
        _, _, third = await chain.create("Decision", "Practice", advance, {"store": False}, current, validate)
        await chain.create("WrapDecision", "Reflect", advance, {"store": False}, current, validate)
        calls = [call.kwargs for call in socket.response.create.await_args_list]
        self.assertEqual([call["previous_response_id"] for call in calls],
                         [None, "resp_first", "resp_second", None, None])
        self.assertEqual([message["role"] for message in calls[0]["input"]], ["developer", "user"])
        self.assertEqual([message["role"] for message in calls[1]["input"]], ["user"])
        self.assertEqual(json.loads(calls[1]["input"][0]["content"]),
                         {"utterance": "Next", "updates": {"practice": {"version": 2}}})
        self.assertTrue(all(call["store"] is False for call in calls))
        self.assertLess(second["input_bytes"], first["input_bytes"])
        self.assertTrue(third["chain_reseeded"])
        self.assertIn("Reflect", calls[-1]["input"][0]["content"])
        await chain.close()
        socket.close.assert_awaited_once()

    async def test_luna_rejects_a_stale_parent_and_falls_back_when_socket_fails(self):
        def completion(identifier):
            return SimpleNamespace(type="response.completed", response=SimpleNamespace(id=identifier))

        current = True

        async def receive_stale_reply():
            nonlocal current
            current = False
            return completion("resp_stale")

        socket = SimpleNamespace(
            response=SimpleNamespace(create=AsyncMock()),
            recv=AsyncMock(side_effect=receive_stale_reply),
            close=AsyncMock(),
        )
        open_socket = AsyncMock(return_value=socket)
        client = SimpleNamespace(responses=SimpleNamespace(connect=Mock(return_value=SimpleNamespace(enter=open_socket))))
        chain = LunaChain(client)
        context = {"utterance": "Next", "sources": [], "recent": []}
        args = ("Decision", "Practice", context, {"store": False}, lambda: current, lambda result: result.id)
        await chain.create(*args)
        self.assertIsNone(chain.parent)
        current = True
        socket.recv.side_effect = [completion("resp_current"), OSError("connection lost")]
        await chain.create(*args)
        self.assertIsNone(socket.response.create.await_args.kwargs["previous_response_id"])
        self.assertIsNone(await chain.create(*args))
        self.assertIsNone(await chain.create(*args))
        open_socket.assert_awaited_once()
        socket.close.assert_awaited_once()

    async def test_sdk_creates_structured_responses_and_live_sessions(self):
        requests = []

        def respond(request):
            body = json.loads(request.content)
            requests.append((request.url.path, body))
            self.assertEqual(request.headers["authorization"], "Bearer test-key")
            if request.url.path == "/v1/live/sessions":
                return httpx2.Response(200, json={
                    "session": {"id": "live_test"},
                    "transport": {"type": "webrtc", "sdp": "v=0\nanswer"},
                })
            return httpx2.Response(200, headers={"x-request-id": "req_sdk_test"}, json={
                "status": "completed",
                "output": [{"type": "message", "content": [
                    {"type": "output_text", "text": json.dumps({"svg": "<svg/>", "alt": "A fold"})},
                ]}],
            })

        async with AsyncOpenAI(api_key="test-key", base_url="https://test.invalid/v1", max_retries=0,
                               http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(respond))) as sdk:
            ai = OpenAI(sdk)
            traces = []

            async def inspect(event):
                traces.append(event)

            diagram = await ai.structured(
                "gpt-6-luna", Diagram, ("presentation/diagram.md",), {"step": "fold"}, inspect,
            )
            self.assertEqual(diagram.alt, "A fold")
            self.assertEqual(traces[-1]["request_id"], "req_sdk_test")
            settings = SimpleNamespace(live_model="gpt-live-1.1", live_voice="")
            self.assertEqual(await offer(ai, settings, "v=0\noffer"), ("live_test", "v=0\nanswer"))

            history = [{"type": "message", "role": "developer",
                        "content": [{"type": "input_text", "text": "Workshop material"}]}]
            await offer(ai, settings, "v=0\noffer", recall=("Answer directly", history))

        self.assertEqual([path for path, _ in requests], ["/v1/responses", "/v1/live/sessions", "/v1/live/sessions"])
        self.assertFalse(requests[0][1]["store"])
        response_format = requests[0][1]["text"]["format"]
        self.assertTrue(response_format["strict"])
        self.assertEqual(response_format["schema"]["required"], ["svg", "alt"])
        practice_session = requests[1][1]["session"]
        self.assertEqual(practice_session["delegation"]["type"], "client")
        practice_prompt = Path(__file__).resolve().parents[1] / "app/prompts/conversation/practice-live.md"
        self.assertEqual(practice_session["instructions"], practice_prompt.read_text(encoding="utf-8"))
        self.assertEqual(requests[1][1]["transport"]["sdp"], "v=0\noffer")
        recall_session = requests[2][1]["session"]
        self.assertNotIn("delegation", recall_session)
        self.assertEqual(recall_session["instructions"], "Answer directly")
        self.assertEqual(recall_session["input"], history)

    async def test_sdk_http_error_keeps_provider_error_contract(self):
        attempts = []

        def reject(request):
            attempts.append(request)
            return httpx2.Response(429, headers={"x-request-id": "req_sdk_limit"}, json={
                "error": {"message": "Do not propagate raw provider errors"},
            })

        async with AsyncOpenAI(api_key="test-key", base_url="https://test.invalid/v1", max_retries=0,
                               http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(reject))) as sdk:
            with self.assertRaisesRegex(ProviderFailure, "HTTP 429"):
                await OpenAI(sdk).structured(
                    "gpt-6-luna", Diagram, ("presentation/diagram.md",), {}, ignore_inspection,
                )
        self.assertEqual(len(attempts), 1)
