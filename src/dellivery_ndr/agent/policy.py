"""Chat decisions. The desk handles persistence, serviceability and writes."""
from datetime import date, datetime
import re
from zoneinfo import ZoneInfo

from ..brands import policy_for
from ..store import event
from ..types import Conversation, Outcome, OutcomeAction as Action, ReasonCode
from .address import find_pincode
from .collect import collect_address, collect_date
from .dates import parse_slot, positive_timing, reattempt_date, requested_date
from .gemini import Decision
from .graph import run_turn
from .intent import intent_for, is_stop, safety_intent
from .language import detect_language
from .replies import reply

_YES = re.compile(
    r"(?:yes|yep|yeah|sure|ok(?:ay)?|correct|confirmed?|please do|go ahead|👍|haan?|han|ji|"
    r"bilkul|sahi hai|th(?:ee|i)k hai|हाँ|हां|जी|ठीक है|सही है|ஆம்|சரி|ஆமாம்)"
    r"(?:[ ,]+(?:correct|please|confirm|do it|go ahead|that's right|ji|sahi hai|kar do|"
    r"th(?:ee|i)k hai|सही है|जी|कर दो|சரி))?"
)
_NO = re.compile(r"no(?: thanks)?|nope|nahin?|nahi ji|नहीं|नही|இல்லை")


def assign_manual(c: Conversation) -> bool:
    if c.takeover or not policy_for(c.brand).manual_only:
        return False
    c.takeover = True
    if c.phase != "ready":
        c.pending = None
        c.phase = "collecting"
    event(c, "Brand requires ops handling")
    return True


def needs_address_form(c: Conversation, blocked: bool = False) -> bool:
    return bool(
        not blocked and not c.takeover and c.phase == "collecting"
        and c.slots.get("needs_address") and policy_for(c.brand).allows(Action.ADDRESS_UPDATE)
    )


def opening(c: Conversation) -> str:
    c.phase = "collecting"
    assign_manual(c)
    c.slots["needs_address"] = (
        c.reason == ReasonCode.ADDRESS_ISSUE
        and not c.takeover
        and policy_for(c.brand).allows(Action.ADDRESS_UPDATE)
    )
    return reply(c, c.reason)


def _reset(c: Conversation, intent: str) -> str:
    c.pending = None
    c.slots["intent"] = intent
    c.slots["needs_address"] = False
    c.phase = "closed" if intent == "close_politely" else "collecting"
    return reply(c, "clarify" if intent == "redirect" else intent)


def _restricted(c: Conversation, action: str) -> str:
    c.takeover = True
    event(c, f"Brand disallows {action} · assigned to ops")
    return _reset(c, "handoff")


def _today(c: Conversation) -> date:
    if "today" in c.slots:
        return date.fromisoformat(c.slots["today"])
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def _normalize(text: str) -> str:
    return text.casefold().replace("’", "'").strip(" \n\t!.,।")


async def handle_turn(agent, c: Conversation, text: str) -> str:
    return await run_turn(agent, c, text)


def respond(c: Conversation, text: str, decision: Decision | None = None) -> str:
    if is_stop(text):
        c.pending = Outcome(Action.OPT_OUT)
        c.slots["intent"] = Action.OPT_OUT
        c.slots["needs_address"] = False
        c.phase = "ready"
        return ""
    normalized = _normalize(text)
    if _YES.fullmatch(normalized):
        if c.pending and not policy_for(c.brand).allows(c.pending.action):
            return _restricted(c, c.pending.action)
        if c.phase == "confirming" and c.pending:
            c.phase = "ready"
            c.slots["needs_address"] = False
            return ""
        if c.pending and c.pending.address:
            return collect_address(c, "")
        if c.pending and c.pending.action == Action.REATTEMPT:
            return collect_date(c, None, None)
        return _reset(c, "redirect")
    if _NO.fullmatch(normalized):
        if c.phase == "confirming" and c.pending:
            c.pending = None
            c.slots["intent"] = "redirect"
            c.slots["needs_address"] = False
            c.phase = "collecting"
            return reply(c, "change_what")
        return _reset(c, "redirect")

    c.language = decision.language if decision else detect_language(text, c.language)
    if not decision and (guard := safety_intent(normalized)):
        return _reset(c, guard)
    timing = positive_timing(normalized)
    intent = decision.intent if decision else intent_for(timing)
    if intent in ("close_politely", "no_promise"):
        return _reset(c, intent)
    today = _today(c)
    correction = timing != normalized
    try:
        day = requested_date(timing, today)
        if decision and not correction and decision.day_offset is not None and day is None:
            if not 0 <= decision.day_offset <= 3:
                raise ValueError("Outside delivery window")
            day = reattempt_date(decision.day_offset, today).isoformat()
    except ValueError:
        day = ""
    slot = decision.slot if decision and not correction else parse_slot(timing)
    if correction and (not day or not slot or intent not in ("reattempt", "redirect")):
        return _reset(c, "redirect")
    if decision and intent == "redirect":
        return _reset(c, intent)
    if intent == "redirect" and (day is not None or slot):
        if day != today.isoformat() or slot or "?" not in text:
            intent = "reattempt"
    if intent == "redirect":
        collecting_address = c.pending and c.pending.address and c.phase == "collecting"
        if find_pincode(text) or collecting_address or (c.reason == ReasonCode.ADDRESS_ISSUE and re.search(r"\d", text)):
            intent = "address_update"
        else:
            return _reset(c, intent)

    if not policy_for(c.brand).allows(intent):
        return _restricted(c, intent)
    c.phase = "collecting"
    c.slots["intent"] = intent
    if not c.pending or c.pending.action != intent:
        c.pending = Outcome(Action(intent))
    if intent == Action.ADDRESS_UPDATE:
        return collect_address(c, text)
    c.slots["needs_address"] = False
    if intent == Action.REATTEMPT:
        return collect_date(c, day, slot)
    c.phase = "confirming"
    return reply(c, f"confirm_{intent}")
