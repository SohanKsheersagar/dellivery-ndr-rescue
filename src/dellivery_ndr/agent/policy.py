"""Chat decisions. The desk handles persistence, serviceability and writes."""
from datetime import date, datetime
import re
from zoneinfo import ZoneInfo

from ..brands import policy_for
from ..store import event
from ..types import Address, Conversation, Outcome, OutcomeAction as Action, ReasonCode
from .address import find_pincode, parse_address, split_turn
from .parcel import identify
from .dates import parse_slot, positive_timing, reattempt_date, requested_date
from .dialogue import conversational
from .gemini import Decision, interpret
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


def opening(c: Conversation) -> str:
    c.phase = "collecting"
    assign_manual(c)
    return reply(c, c.reason)


def _collect_address(c: Conversation, text: str) -> str:
    address = c.pending.address
    if not address:
        address = c.pending.address = Address("", city=c.slots.get("city", ""))
    parts = parse_address(text)
    if parts.pincode:
        address.pincode = parts.pincode
    if parts.landmark:
        address.landmark = parts.landmark
    if re.search(r"\d", parts.line1) and not re.fullmatch(r"\d{4,}", parts.line1):
        address.line1 = parts.line1
    elif address.line1 and not address.landmark and parts.line1 and not parts.pincode:
        address.landmark = parts.line1
    if not address.line1:
        return reply(c, "street")
    if not address.landmark:
        return reply(c, "landmark")
    if not address.pincode:
        return reply(c, "invalid_pin")
    c.phase = "confirming"
    summary = ", ".join(filter(None, (address.line1, address.landmark, address.city, address.pincode)))
    return reply(c, "confirm_address_update").format(address=summary)


def _collect_date(c: Conversation, day: str | None, slot) -> str:
    outcome = c.pending
    if day is not None:
        outcome.date = day or None
    if slot:
        outcome.slot = slot
    if not outcome.date:
        return reply(c, "day")
    if not outcome.slot:
        return reply(c, "slot")
    c.phase = "confirming"
    return reply(c, "confirm_reattempt").format(date=outcome.date, slot=reply(c, outcome.slot))


def _reset(c: Conversation, intent: str) -> str:
    c.pending = None
    c.slots["intent"] = intent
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
    normalized = _normalize(text)
    if not agent or is_stop(text) or _YES.fullmatch(normalized) or _NO.fullmatch(normalized):
        return respond(c, text)

    if guard := safety_intent(normalized):
        c.language = detect_language(text, c.language)
        return _reset(c, guard)

    address = c.pending.address if c.pending else None
    fields, question = split_turn(text, address, c.reason == ReasonCode.ADDRESS_ISSUE)
    if fields:
        local = Decision(language=detect_language(text, c.language), intent="address_update")
        next_step = respond(c, fields, local)
        if not question or c.takeover:
            return next_step
        # The customer has not seen the proposed address. A yes must not commit it.
        c.phase = "collecting"
        text = question
    if re.search(r"\d", re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "", text)):
        return _reset(c, "redirect")

    decision = await interpret(agent, c, text, _today(c))
    if decision and decision.intent == "identify":
        return identify(c, decision.language)
    if decision and decision.intent == "chat":
        if answer := conversational(c, decision):
            return answer
        decision = None
    if decision is None or decision.intent == "handoff":
        if decision:
            c.language = decision.language
        c.pending = None
        c.phase = "collecting"
        c.takeover = True
        return reply(c, "handoff")
    return respond(c, "" if decision.intent == "address_update" else text, decision)


def respond(c: Conversation, text: str, decision: Decision | None = None) -> str:
    if is_stop(text):
        c.pending = Outcome(Action.OPT_OUT)
        c.slots["intent"] = Action.OPT_OUT
        c.phase = "ready"
        return ""
    normalized = _normalize(text)
    if _YES.fullmatch(normalized):
        if c.pending and not policy_for(c.brand).allows(c.pending.action):
            return _restricted(c, c.pending.action)
        if c.phase == "confirming" and c.pending:
            c.phase = "ready"
            return ""
        if c.pending and c.pending.address:
            return _collect_address(c, "")
        if c.pending and c.pending.action == Action.REATTEMPT:
            return _collect_date(c, None, None)
        return _reset(c, "redirect")
    if _NO.fullmatch(normalized):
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
        return _collect_address(c, text)
    if intent == Action.REATTEMPT:
        return _collect_date(c, day, slot)
    c.phase = "confirming"
    return reply(c, f"confirm_{intent}")
