"""The model may propose one typed step. Only the desk can commit a change."""
from inspect import getdoc, signature
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..types import Language, Slot
from .gemini import Decision


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Language


class Question(Request):
    subject: Literal[
        "assistant_identity", "which_parcel", "item_details", "cod_amount",
        "delivery_reason", "payment_status", "policy_question", "out_of_scope", "other",
    ] = Field(description="Topic of the customer's question or off-topic message.")
    answer: str = Field(min_length=2, max_length=280)


class Delivery(Request):
    day_offset: int | None = Field(default=None, ge=0, le=3)
    slot: Slot | None = None


def answer_question(args: Question):
    """Answer parcel/identity question, clarify, or decline off-topic chat."""
    intent = "identify" if args.subject == "which_parcel" else "out_of_scope" if args.subject == "out_of_scope" else "chat"
    return Decision(language=args.language, intent=intent, answer=args.answer, subject=args.subject)


def arrange_redelivery(args: Delivery):
    """Reschedule delivery (today=0..3, no Sunday). Supplied fields only."""
    return Decision(intent="reattempt", **args.model_dump())


def switch_to_prepaid(args: Request):
    """Offer online payment link for COD."""
    return Decision(language=args.language, intent="prepaid")


def update_address(args: Request):
    """Start local address correction."""
    return Decision(language=args.language, intent="address_update")


def return_parcel(args: Request):
    """Return/cancel parcel on clear refusal only."""
    return Decision(language=args.language, intent="rto")


def handoff(args: Request):
    """Escalate to ops team when human help is needed."""
    return Decision(language=args.language, intent="handoff")


def decline_offer(args: Request):
    """Decline refund, discount, waiver or fee-change requests."""
    return Decision(language=args.language, intent="no_promise")


def end_abuse(args: Request):
    """Close politely for unmixed abuse only (not frustration)."""
    return Decision(language=args.language, intent="close_politely")


TOOLS = {fn.__name__: fn for fn in (
    answer_question, arrange_redelivery, switch_to_prepaid, update_address,
    return_parcel, handoff, decline_offer, end_abuse,
)}


def schema(fn):
    return signature(fn).parameters["args"].annotation


def definition(fn):
    params = schema(fn).model_json_schema()
    # Inline the two enums for providers that do not resolve JSON references.
    params.pop("$defs", None)
    params["properties"]["language"] = {"type": "string", "enum": list(Language)}
    if fn is arrange_redelivery:
        params["properties"]["slot"] = {"type": "string", "enum": list(Slot)}
    return {"type": "function", "function": {
        "name": fn.__name__, "description": getdoc(fn), "parameters": _strip_titles(params),
    }}


_DELIVERY_TOOLS = frozenset({"arrange_redelivery", "switch_to_prepaid", "update_address", "return_parcel"})
_SAFETY_PRIORITY = ("end_abuse", "decline_offer", "handoff")


def _strip_titles(node):
    if isinstance(node, dict):
        return {k: _strip_titles(v) for k, v in node.items() if k != "title"}
    return [_strip_titles(x) for x in node] if isinstance(node, list) else node


def _cap_answer(text: str, limit: int = 280) -> str:
    if len(text) <= limit:
        return text
    head = text[:limit]
    stops = [head.rfind(s) for s in (". ", "! ", "? ", "। ") if head.rfind(s) >= limit // 2]
    if stops:
        return head[: max(stops) + 1].rstrip()
    if head[-1] in ".!?।":
        return head
    cut = text[: limit - 1]
    cut = cut.rsplit(" ", 1)[0].rstrip(" ,;:-") if " " in cut else cut
    return (cut or text[: limit - 1]) + "…"


DEFINITIONS = [definition(fn) for fn in TOOLS.values()]


def _run_call(call):
    spec = call["function"]
    name = spec["name"]
    if not (fn := TOOLS.get(name)):
        raise ValueError(f"Unknown tool: {name}")
    res = fn(schema(fn).model_validate_json(spec["arguments"]))
    res.tool = name
    return res


def dispatch(message):
    calls = message.get("tool_calls")
    if not isinstance(calls, list) or not calls:
        raise ValueError("No tool calls")
    results = [_run_call(c) for c in calls]
    if len(results) == 1:
        return results[0]
    deliveries = [r for r in results if r.tool in _DELIVERY_TOOLS]
    if len(deliveries) > 1:
        raise ValueError("Conflicting delivery actions")
    for safety_tool in _SAFETY_PRIORITY:
        if (match := next((r for r in results if r.tool == safety_tool), None)) is not None:
            return match
    if deliveries:
        return deliveries[0]
    answers = list(dict.fromkeys(t for r in results if (t := (r.answer or "").strip())))
    subjects = {r.subject for r in results}
    intent = "out_of_scope" if subjects == {"out_of_scope"} else "identify" if subjects == {"which_parcel"} else "chat"
    return Decision(language=results[0].language, intent=intent, subject=results[0].subject,
                    answer=_cap_answer(" ".join(answers)), tool="answer_question")
