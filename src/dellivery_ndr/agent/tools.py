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
        "assistant_identity",
        "which_parcel",
        "item_details",
        "cod_amount",
        "delivery_reason",
        "payment_status",
        "policy_question",
        "out_of_scope",
        "other",
    ] = Field(description="Topic of the customer's question or off-topic message.")
    answer: str = Field(min_length=2, max_length=280)


class Delivery(Request):
    day_offset: int | None = Field(default=None, ge=0, le=3)
    slot: Slot | None = None


def answer_question(args: Question):
    """Answer parcel/identity question, clarify, or decline off-topic chat."""
    intent = (
        "identify" if args.subject == "which_parcel"
        else "out_of_scope" if args.subject == "out_of_scope"
        else "chat"
    )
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
