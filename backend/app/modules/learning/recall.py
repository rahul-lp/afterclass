"""Extractive recall adapter for the keyless checkpoint."""

import re

from app.modules.instruction.models import Workshop

COMMON = set(
    "a an and are about at can could did do does for how i in is it of on or say should "
    "show tell me the this to use was we what when where which why will with would you "
    "teacher instructor workshop recommend please need".split()
)


def terms(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", text.casefold())) - COMMON


def exact_excerpt(workshop: Workshop, question: str, recent: list[dict] | None = None) -> dict | None:
    wanted = terms(question)
    if not wanted:
        return None
    topic = terms(recent[-1]["learner"]) if recent else set()
    candidates = []
    for item in workshop.knowledge:
        if item.get("learner_scope"):
            continue
        tags = terms(" ".join(item["techniques"]))
        available = terms(item["text"]) | tags
        if wanted <= available:
            candidates.append((len(topic & available), len(wanted & tags), item))
    if not candidates:
        return None
    _, _, item = max(candidates, key=lambda candidate: candidate[:2])
    return citation_for(workshop, item, item["text"])


def citation_for(workshop: Workshop, item: dict, passage: str) -> dict:
    source = next(source for source in workshop.sources if source["id"] == item["source_id"])
    return {
        "knowledge_id": item["id"], "knowledge_revision": item["revision"], "passage": passage,
        "source_id": source["id"], "source_revision": source["revision"], "source_title": source["title"],
        "attribution": source["attribution"], "locator": item["locator"],
        "illustrative": workshop.summary.illustrative,
    }



def recent_recall_dialogue(exchanges: list[dict]) -> list[dict]:
    return [
        {"learner": item["question"],
         "coach": (item["answer"] or {}).get("text") or (item["citation"] or {}).get("passage", ""),
         "supplementary_advice": (item["answer"] or {}).get("supplementary", ""),
         "evidence_ids": [
             citation["knowledge_id"] for citation in (
                 (item["answer"] or {}).get("citations") or ([item["citation"]] if item["citation"] else [])
             )
         ]}
        for item in reversed(exchanges[:5])
    ]
