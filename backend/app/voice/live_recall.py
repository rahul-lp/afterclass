"""Standalone GPT-Live recall. The sideband observes transcripts and saves exchanges."""

import json

from .answers import candidates, source_context, workshop_brief, workshop_facts
from .b3 import INPUT, OUTPUT, Native
from .ending import IMMEDIATE
from .reasoning import compose


def recall_setup(workshop, recent):
    prompt, fragments = compose("recall/live.md")
    knowledge = {
        "workshop": workshop_facts(workshop),
        "brief": workshop_brief(workshop),
        "sources": source_context(candidates(workshop, "", [])),
    }
    history = [{
        "type": "message", "role": "developer",
        "content": [{"type": "input_text", "text": "Workshop reference material:\n" + json.dumps(knowledge, ensure_ascii=False)}],
    }]
    for turn in recent:
        for role, value in (
            ("user", turn["learner"]),
            ("assistant", " ".join(filter(None, (turn["coach"], turn["supplementary_advice"])))),
        ):
            if value:
                kind = "output_text" if role == "assistant" else "input_text"
                history.append({"type": "message", "role": role, "content": [{"type": kind, "text": value}]})
    return prompt, fragments, history


class LiveRecall(Native):
    def __init__(self, coach, provider_id):
        super().__init__(coach, provider_id)
        self.question = ""
        self.answer = ""
        self.last_kind = None
        self.entry_id = 0

    def save_exchange(self):
        question, answer = self.question.strip(), self.answer.strip()
        self.question = self.answer = ""
        if not question or not answer:
            return None
        with self.coach.sessions.begin() as db:
            exchange = self.coach.service(db).history.save_recall(
                self.coach.workshop_id, question, None,
                {"text": answer, "supplementary": "", "citations": []},
                parent_id=self.coach.recall_parent,
            )
        self.coach.recall_parent = exchange["id"]
        return exchange

    async def run(self, answer):
        try:
            await super().run(answer)
        finally:
            self.save_exchange()

    async def end_from_browser(self):
        exchange = self.save_exchange()
        if exchange:
            await self.coach.send("recall", exchange=exchange)
        await self.coach.end_voice()

    async def provider_input(self, live):
        async for event in self.provider_events(live):
            kind = event.get("type")
            if kind == "session.closed":
                return
            if kind == "error":
                await self.coach.send("notice", detail="GPT-Live reported a voice or context error.")
                continue
            delta = event.get("delta")
            if kind not in (INPUT, OUTPUT) or not isinstance(delta, str) or not delta:
                continue
            if kind == INPUT and self.coach.muted:
                continue
            if kind != self.last_kind:
                self.entry_id += 1
                if kind == INPUT:
                    exchange = self.save_exchange()
                    if exchange:
                        await self.coach.send("recall", exchange=exchange)
                self.last_kind = kind
            if kind == INPUT:
                self.question += delta
                if IMMEDIATE.fullmatch(self.question.strip()):
                    await self.end_from_browser()
                    return
            else:
                self.answer += delta
            await self.coach.send("live_recall_delta", entry_id=self.entry_id,
                                  role="You" if kind == INPUT else "Coach", delta=delta)
