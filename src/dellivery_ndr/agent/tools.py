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
    subject: Literal["assistant_identity", "which_parcel", "other"] = Field(
        description="Distinguish who is speaking from which parcel this concerns.")
    answer: str = Field(min_length=2, max_length=280)


class Delivery(Request):
    day_offset: int | None = Field(default=None, ge=0, le=3)
    slot: Slot | None = None


def answer_question(args: Question):
    """Answer a question directly, clarify ambiguity, or gently refocus unrelated chat."""
    if args.subject == "which_parcel":
        return Decision(language=args.language, intent="identify", answer=args.answer)
    return Decision(language=args.language, intent="chat", answer=args.answer)


def arrange_redelivery(args: Delivery):
    """Propose another attempt or refine its time. Include only supplied details, today=0."""
    return Decision(intent="reattempt", **args.model_dump())


def switch_to_prepaid(args: Request):
    """Offer online payment when cash is unavailable or a payment link is requested."""
    return Decision(language=args.language, intent="prepaid")


def update_address(args: Request):
    """Begin a correction. The application collects private address details locally."""
    return Decision(language=args.language, intent="address_update")


def return_parcel(args: Request):
    """Propose a return only for clear refusal, cancellation or denial of ordering."""
    return Decision(language=args.language, intent="rto")


def handoff(args: Request):
    """Involve operations for a human request or a problem requiring staff intervention."""
    return Decision(language=args.language, intent="handoff")


def decline_offer(args: Request):
    """Decline requests for concessions or a change in charges."""
    return Decision(language=args.language, intent="no_promise")


def end_abuse(args: Request):
    """End an abusive exchange politely. Frustration and confusion are not abuse."""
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
        "name": fn.__name__, "description": getdoc(fn), "parameters": params,
    }}


DEFINITIONS = [definition(fn) for fn in TOOLS.values()]


def dispatch(message):
    call, = message["tool_calls"]
    spec = call["function"]
    fn = TOOLS[spec["name"]]
    args = schema(fn).model_validate_json(spec["arguments"])
    result = fn(args)
    result.tool = fn.__name__
    return result
