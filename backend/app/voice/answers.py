"""Shared workshop answer preparation and evidence resolution for HTTP and voice."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.modules.instruction.models import Workshop
from app.modules.learning.recall import citation_for, terms

from .reasoning import Inspect, OpenAI, compose

Language = Literal["en", "hi", "hinglish"]
LANGUAGE_INDEX = {"en": 0, "hi": 1, "hinglish": 2}
GAP = ("I don’t see that in the workshop notes.",
       "वर्कशॉप के नोट्स में मुझे इसका जवाब नहीं मिला।",
       "Workshop ke notes mein mujhe iska jawab nahi mila.")
GENERAL = ("Here’s a general suggestion. ", "मेरा एक सामान्य सुझाव है। ", "Meri taraf se ek general suggestion hai. ")
Text = Annotated[str, StringConstraints(max_length=700)]


class Evidence(BaseModel):
    source_id: Annotated[str, StringConstraints(max_length=100)]
    quote: Annotated[str, StringConstraints(max_length=420)]


class RecallDecision(BaseModel):
    language: Language
    policy: Literal["speak", "silent", "clarify"]
    grounded_answer: Text
    evidence: Annotated[list[Evidence], Field(max_length=3)]
    supplementary_advice: Text
    clarification: Text
    fact_ids: list[Literal["instructor_name", "title"]] = Field(default_factory=list, max_length=2)
    asks_about_workshop: bool = False
    about_afterclass: Text = ""
    advice_transition: Literal["suggestion", "starting_point", "option"] = "suggestion"


def public_items(workshop: Workshop) -> list[dict]:
    return [item for item in workshop.knowledge if not item.get("learner_scope")]


def workshop_facts(workshop: Workshop) -> dict[str, str]:
    return {"title": workshop.summary.title, "instructor_name": workshop.summary.instructor_name}


def workshop_brief(workshop: Workshop, activity_id: str | None = None) -> dict:
    return {
        "description": workshop.summary.description,
        "objectives": workshop.objectives,
        "activities": [
            {"id": activity["id"], "title": activity["title"],
             "steps": [{"id": step["id"], "title": step["title"], "knowledge_ids": step["knowledge_ids"]}
                       for step in activity["steps"]]}
            for activity in workshop.activities if activity_id is None or activity["id"] == activity_id
        ],
    }


def candidates(
    workshop: Workshop, question: str, recent: list[dict], step: dict | None = None, *,
    viewed_step: dict | None = None, upcoming_step: dict | None = None, expand_query: bool = False,
    limit: int = 60,
) -> dict:
    wanted = terms(question)
    # A light inflection match helps spoken paraphrases such as grind/grinding and
    # crease/creasing. Exact terms and authored phrases still carry more weight.
    variants = {
        root for word in wanted if word.isascii() and word.endswith("ing") and len(word) >= 6
        for root in (word[:-3], word[:-3] + "e")
    } - wanted if expand_query else set()
    previous = set().union(*(terms(turn.get("learner") or "") for turn in recent[-2:]))
    def phrase_text(value: str) -> str:
        return " ".join(re.findall(r"[^\W_]+", value.casefold()))

    question_text = f" {phrase_text(question)} "
    # A short reference can inherit a topic. A new, specific question leads with its own words.
    referential = bool(re.search(r"\b(this|that|it|those|there|same|yeh|woh)\b", question_text)
                       or re.search(r"यह|वह|इस|उस", question))
    active_ids = set(step["knowledge_ids"]) if step else set()
    viewed_ids = set(viewed_step["knowledge_ids"]) if viewed_step else set()
    upcoming_ids = set(upcoming_step["knowledge_ids"]) if upcoming_step else set()
    named_step_ids = {
        item_id
        for activity in workshop.activities for card in activity["steps"]
        if f" {phrase_text(card['title'])} " in question_text
        for item_id in card["knowledge_ids"]
    }
    thread_ids = set(recent[-1].get("evidence_ids", [])) if recent and referential else set()

    def score(item: dict) -> int:
        tags = terms(" ".join(item["techniques"]))
        excerpt = terms(item["text"])
        phrase_match = any(
            f" {phrase_text(phrase)} " in question_text
            for phrase in item["techniques"] if len(phrase.split()) > 1
        )
        key = item["id"]
        return (
            5 * len(wanted & tags) + 2 * len(wanted & excerpt) + 5 * phrase_match
            + 2 * len(variants & (tags | excerpt))
            + min(4, len(previous & (tags | excerpt))) * referential
            + 12 * (key in named_step_ids) + 8 * (key in viewed_ids and referential)
            + 6 * (key in active_ids) + 3 * (key in upcoming_ids) + 5 * (key in thread_ids)
        )

    # Keep alternate evidence in small workshops for paraphrases and multilingual questions.
    ordered = sorted(public_items(workshop), key=score, reverse=True)
    return {item["id"]: item for item in ordered[:limit]}


def source_context(items: dict) -> list[dict]:
    return [{"id": key, "text": item["text"][:1400], "techniques": item["techniques"]}
            for key, item in items.items()]


def resolve_answer(decision: RecallDecision, workshop: Workshop, items: dict) -> dict:
    if decision.policy == "speak" and decision.about_afterclass.strip():
        return {"text": decision.about_afterclass.strip(), "supplementary": "", "citations": [], "grounded": False}
    citations = []
    for evidence in decision.evidence:
        item = items.get(evidence.source_id)
        quote = evidence.quote.strip()
        if not item or len(quote) < 8 or quote not in item["text"][:1400]:
            citations = []
            break
        citation = citation_for(workshop, item, quote)
        if citation not in citations:
            citations.append(citation)
    index = LANGUAGE_INDEX[decision.language]
    if decision.policy == "clarify" and decision.clarification.strip():
        return {"text": decision.clarification.strip(), "supplementary": "", "citations": [], "grounded": False}
    answer = decision.grounded_answer.strip()
    facts = workshop_facts(workshop)
    supported_facts = decision.fact_ids and all(facts[key].casefold() in answer.casefold() for key in decision.fact_ids)
    grounded = answer if citations or (supported_facts and not decision.evidence) else ""
    return {
        "text": grounded or GAP[index],
        "supplementary": decision.supplementary_advice.strip(),
        "citations": citations if grounded else [],
        "grounded": bool(grounded),
    }


def spoken(text: str, *, limit: int = 290) -> str:
    if len(text) <= limit:
        return text
    # Prefer a complete sentence. A long undivided response should not be read in full.
    sentences = re.split(r"(?<=[.!?।])\s+", text)
    result = ""
    for sentence in sentences:
        if len(result) + len(sentence) + 1 > limit:
            break
        result = f"{result} {sentence}".strip()
    return result or text[:limit - 1].rsplit(" ", 1)[0] + "…"


def recall_speech(decision: RecallDecision, answer: dict) -> str:
    advice = answer["supplementary"]
    if not advice:
        return spoken(answer["text"])
    lead = ""
    if answer["grounded"] or decision.asks_about_workshop:
        lead = spoken(answer["text"], limit=175) + " "
    transitions = {
        "suggestion": GENERAL,
        "starting_point": ("Here’s where I’d start. ", "मैं ऐसे शुरू करूँगा। ", "Main aise shuru karunga. "),
        "option": ("One option you could try. ", "एक तरीका आज़मा सकते हैं। ", "Ek tareeka try kar sakte hain. "),
    }
    prefix = transitions[decision.advice_transition][LANGUAGE_INDEX[decision.language]]
    return lead + prefix + spoken(advice, limit=290 - len(lead) - len(prefix))


async def answer_question(
    ai: OpenAI, model: str, workshop: Workshop, question: str, recent: list[dict],
    language: str, inspect: Inspect, *, voice: bool,
) -> tuple[RecallDecision, dict]:
    items = candidates(workshop, question, recent, expand_query=True)
    decision = await ai.structured(
        model, RecallDecision, ("common/coaching.md", "recall/answer.md"),
        {"afterclass": compose("common/afterclass.md")[0].strip(), "workshop": workshop.summary.title, "workshop_facts": workshop_facts(workshop),
         "workshop_brief": workshop_brief(workshop), "sources": source_context(items), "recent": recent,
         "language": language, "utterance": question, "interaction": "voice" if voice else "typed"},
        inspect,
    )
    return decision, resolve_answer(decision, workshop, items)


async def ignore_inspection(_event: dict):
    return None
