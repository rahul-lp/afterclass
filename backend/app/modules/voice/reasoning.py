import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated, Literal

from openai import APIError, APIStatusError, AsyncOpenAI
from openai.types.responses import Response

from app.modules.learning.wrap import JournalDraft
from pydantic import BaseModel, Field, StringConstraints

from .luna_chain import LunaChain
from .response_tools import Tools

LOGGER = logging.getLogger(__name__)
PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
Inspect = Callable[[dict], Awaitable[None]]
Short = Annotated[str, StringConstraints(max_length=550)]


class ProviderFailure(Exception):
    pass


class AdaptedStep(BaseModel):
    id: str = Field(
        pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80,
        description="Keep the existing ID for a retained or revised step. Use a unique lowercase slug for a new step.",
    )
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)] = Field(
        description="Short learner-facing name that identifies the step's action.",
    )
    instruction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)] = Field(
        description="Tell the learner what to do, including settings or constraints needed for the step.",
    )
    checkpoint: str | None = Field(
        max_length=500,
        description="What the learner can see, feel, or measure to check the result. Use null when no useful check applies.",
    )


class PracticeEvidence(BaseModel):
    source_id: Short = Field(description="ID of the supplied workshop passage that supports this claim.")
    quote: Short = Field(description="Short, verbatim excerpt from that passage that supports the claim.")
    claim: Short = Field(description="Exact wording from speech or card that the quote supports. Select only that part.")


class Decision(BaseModel):
    language: Literal["en", "hi", "hinglish"] = Field(
        description="Reply language. Use en for English, hi for Hindi, or hinglish for a Hindi–English mix.",
    )
    policy: Literal["speak", "silent", "clarify"] = Field(
        description="Use speak to answer, guide, or acknowledge. Use clarify for one focused question. "
                    "Use silent when no reply is needed.",
    )
    command: Literal["none", "prepare", "complete", "pause", "resume", "finish-early", "revise", "disconnect"] = Field(
        description="Action to propose when the learner requests one. Use none for ordinary replies, previews, "
                    "and clarification. Practice state changes require policy speak.",
    )
    mode: Literal["imitation", "understanding", "adaptation", "independent"] | None = Field(
        description="Teaching approach used in this turn. Use null when the turn contains no teaching.",
    )
    speech: Short = Field(
        description="Words the learner should hear. For clarify, write the question here. Use an empty string for silent.",
    )
    card: str = Field(
        max_length=1500,
        description="Text worth keeping on screen, such as a measurement, checklist, or comparison. "
                    "Use an empty string when no card is needed.",
    )
    evidence: list[PracticeEvidence] = Field(
        default_factory=list, max_length=3,
        description="Up to three citations for specific claims in speech or card supported by supplied workshop passages. "
                    "Use an empty list when none apply.",
    )
    observations: list[Short] = Field(
        default_factory=list,
        description="Distinct, meaningful learner observations. Copy each as a short, exact excerpt from the utterance, "
                    "preserving uncertainty and negation. Use an empty list when there are none.",
    )
    diagram: bool = Field(
        description="Set to true if the learner asks for a visual or a diagram would help explain a spatial technique.",
    )
    cue_step_id: Short | None = Field(
        default=None,
        description="Target step ID for an immediate action, including guidance without a command. "
                    "Use the resulting step after a command. Use null for previews or general answers.",
    )
    diagram_step_id: Short | None = Field(
        default=None,
        description="ID of the saved step the diagram should illustrate. Use null if no diagram or specific step applies.",
    )
    revision_steps: Annotated[list[AdaptedStep], Field(max_length=30)] | None = Field(
        default=None,
        description="For revise, return the complete ordered plan for the remaining work, including unchanged pending "
                    "steps and excluding completed steps. Use null for other commands.",
    )
    revision_reason: Short | None = Field(
        default=None,
        description="For revise, briefly explain what prompted the change to the remaining plan. Use null otherwise.",
    )


class WrapDecision(BaseModel):
    language: Literal["en", "hi", "hinglish"]
    action: Literal["chat", "silent", "repeat", "answer", "draft", "edit", "skip", "postpone", "resume", "save", "discard", "close", "disconnect"]
    speech: Short
    next_question: Short
    draft: JournalDraft | None
    close_after: bool


class Diagram(BaseModel):
    svg: Annotated[str, StringConstraints(max_length=12000)]
    alt: Annotated[str, StringConstraints(min_length=1, max_length=240)]


def compose(*names: str) -> tuple[str, list[dict]]:
    fragments = [(name, (PROMPTS / name).read_text(encoding="utf-8")) for name in names]
    return "\n\n".join(text for _, text in fragments), [
        {"file": name, "sha256": hashlib.sha256(text.encode()).hexdigest()} for name, text in fragments
    ]


def strict_schema(model: type[BaseModel]) -> dict:
    schema = model.model_json_schema()
    def normalize(node):
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for key in ("minLength", "maxLength", "pattern", "minItems", "maxItems", "default"):
                node.pop(key, None)
            for value in node.values():
                normalize(value)
        elif isinstance(node, list):
            for value in node:
                normalize(value)

    normalize(schema)
    return schema


def provider_failure(error: APIError, operation: str) -> ProviderFailure:
    if isinstance(error, APIStatusError):
        LOGGER.warning("openai operation=%s status=%s request=%s", operation, error.status_code, error.request_id)
        return ProviderFailure(
            f"OpenAI rejected the request (HTTP {error.status_code}). Check model access and credentials."
        )
    LOGGER.warning("openai operation=%s failure=%s", operation, type(error).__name__)
    return ProviderFailure("OpenAI did not return a usable response.")


def validated_response[T: BaseModel](contract: type[T], result: Response) -> T | None:
    if result.status != "completed":
        return None
    try:
        return contract.model_validate_json(result.output_text)
    except ValueError:
        return None


class InvalidDecision(ProviderFailure):
    pass


class OpenAI:
    def __init__(self, client: AsyncOpenAI):
        self.client = client

    async def structured[T: BaseModel](
        self, model: str, contract: type[T], fragments: tuple[str, ...], context: dict, inspect: Inspect,
        *, chain: LunaChain | None = None, current: Callable[[], bool] | None = None, tool: Tools | None = None,
    ) -> T:
        try:
            return await self._invoke(model, contract, fragments, context, inspect, chain, current, tool)
        except InvalidDecision:
            if contract is not Decision or not current or not current():
                raise
            # LunaChain clears its parent on validation failure. Reuse the turn's
            # tool cache so retrying cannot repeat a timer mutation.
            await inspect({"stage": "decision_retry", "operation": contract.__name__})
            return await self._invoke(model, contract, fragments, context, inspect, chain, current, tool)

    async def _invoke[T: BaseModel](self, model: str, contract: type[T], fragments, context, inspect,
                                   chain, current, tool) -> T:
        prompt, hashes = compose(*fragments)
        name = contract.__name__
        await inspect({"stage": "composition", "operation": name, "fragments": hashes, "prompt": prompt, "input": context})
        options = {
            "model": model, "store": False,
            **({"reasoning": {"effort": "low"}} if model.startswith("gpt-6") else {}),
            "text": {"format": {"type": "json_schema", "name": name, "strict": True,
                                "schema": strict_schema(contract)}},
            "max_output_tokens": 3000 if contract is Diagram else 2000 if contract is Decision else 1400,
        }
        if tool is not None:
            options.update(tool.options())
        started = time.monotonic()
        chained = None
        if chain is not None and current is not None:
            chained = await chain.create(name, prompt, context, options, current,
                                         lambda result: validated_response(contract, result), tool)
        try:
            if chained is not None:
                result, parsed, metrics = chained
            else:
                body = json.dumps(context, ensure_ascii=False)
                result = await self.client.responses.create(**options, instructions=prompt, input=body)
                metrics = {"transport": "responses_http", "chained": False,
                           "chain_fallback": chain is not None,
                           "input_bytes": len(prompt.encode()) + len(body.encode())}
                if tool is not None and current is not None:
                    output = tool.output(result, current)
                    if output is not None:
                        tool_name, item = output
                        # With store=False the HTTP path replays the current turn and its typed output.
                        replay = [{"role": "user", "content": body},
                                  *[item.model_dump(mode="json", exclude_none=True) for item in result.output],
                                  item]
                        result = await self.client.responses.create(
                            **options, instructions=prompt, input=replay, tool_choice="none",
                        )
                        metrics["tool"] = tool_name
                        metrics["input_bytes"] += len(item["output"].encode())
                parsed = validated_response(contract, result)
        except APIError as error:
            raise provider_failure(error, name) from error
        duration = round((time.monotonic() - started) * 1000)
        output = result.output_text
        usage = result.usage.model_dump(mode="json") if result.usage else None
        request_id = getattr(result, "_request_id", None)
        if parsed is None:
            await inspect({"stage": "invocation", "operation": name, "model": model, "raw": output,
                           "validated": False, "latency_ms": duration, "usage": usage, "request_id": request_id,
                           **metrics})
            raise InvalidDecision("The coach's structured response was incomplete or invalid.")
        LOGGER.info("voice operation=%s model=%s elapsed_ms=%s request=%s transport=%s chained=%s input_bytes=%s",
                    name, model, duration, request_id, metrics["transport"], metrics["chained"], metrics["input_bytes"])
        await inspect({"stage": "invocation", "operation": name, "model": model, "raw": output,
                       "validated": parsed.model_dump(), "latency_ms": duration, "usage": usage, "request_id": request_id,
                       **metrics})
        return parsed
