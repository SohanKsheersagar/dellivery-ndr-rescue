"""Simulated TMS, PII-auditing spy agent, and turn/outcome validators."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import timedelta
import re

from ..types import Language, Shipment, Slot
from .contextual_cases import ContextualCase, MONDAY, TurnExpectation

_HI_RE = re.compile(r"[\u0900-\u097f]")
_TA_RE = re.compile(r"[\u0b80-\u0bff]")


class FakeTms:
    """In-memory simulated TMS recording writes and returning updated shipments."""

    def __init__(self, shipment: Shipment) -> None:
        self.shipment = shipment
        self.writes: list[tuple[str, str, dict]] = []

    def _record(self, action: str, awb: str, payload: dict) -> tuple[Shipment, bool]:
        self.writes.append((action, awb, payload))
        return self.shipment, False

    async def get_shipment(self, awb: str, api_key: str = "") -> Shipment:
        return self.shipment

    async def check_pincode(self, pincode: str, api_key: str = "") -> dict:
        return {"valid": True, "serviceable": len(pincode) == 6 and pincode.isdigit()}

    async def reattempt(self, awb: str, day: str, slot: Slot, note: str, api_key: str = "") -> tuple[Shipment, bool]:
        self.shipment.status = "RESCHEDULED"
        self.shipment.next_attempt = {"date": day, "slot": str(slot)}
        return self._record("reattempt", awb, {"date": day, "slot": str(slot), "note": note})

    async def update_address(self, awb: str, address: dict[str, str], api_key: str = "") -> tuple[Shipment, bool]:
        self.shipment.address = dict(address)
        return self._record("address_update", awb, dict(address))

    async def set_prepaid(self, awb: str, api_key: str = "") -> tuple[Shipment, bool]:
        self.shipment.payment_mode, self.shipment.cod_amount = "PREPAID", 0
        return self._record("prepaid", awb, {"mode": "prepaid"})

    async def mark_rto(self, awb: str, reason: str, api_key: str = "") -> tuple[Shipment, bool]:
        self.shipment.status = "RTO"
        return self._record("rto", awb, {"reason": reason})

    async def opt_out(self, awb: str, api_key: str = "") -> tuple[Shipment, bool]:
        self.shipment.opted_out = True
        return self._record("opt_out", awb, {})


class SpyAgent:
    """Wrapper auditing every outgoing LLM prompt for raw PII leaks."""

    def __init__(self, inner) -> None:
        self.inner = inner
        self.dialogue = getattr(inner, "dialogue", getattr(type(inner), "dialogue", False))
        self.provider_label = getattr(inner, "provider_label", None) or getattr(type(inner), "provider_label", "LLM")
        self.calls = 0
        self.forbidden: tuple[str, ...] = ()
        self.leaks: list[str] = []

    def set_forbidden(self, values: Iterable[str]) -> None:
        self.forbidden = tuple(v for v in values if v and len(v) >= 3)

    def usage(self) -> dict:
        return self.inner.usage() if hasattr(self.inner, "usage") else {"attempts": self.calls}

    def estimated_usd(self) -> float | None:
        return self.inner.estimated_usd() if hasattr(self.inner, "estimated_usd") else None

    async def aclose(self) -> None:
        if hasattr(self.inner, "aclose"):
            await self.inner.aclose()

    async def run(self, prompt: str, timeout: float):
        self.calls += 1
        lowered = prompt.casefold()
        for idx, secret in enumerate(self.forbidden):
            if secret.casefold() in lowered:
                self.leaks.append(f"pii_{idx}")
        return await self.inner.run(prompt, timeout=timeout)


def lang_ok(expected: str, actual: str, reply: str) -> bool:
    if actual != expected:
        return False
    if not reply:
        return True
    if expected == Language.HI:
        return bool(_HI_RE.search(reply))
    if expected == Language.TA:
        return bool(_TA_RE.search(reply))
    return not _HI_RE.search(reply) and not _TA_RE.search(reply)


def check_turn(
    t: TurnExpectation, c, reply: str, events: list[str], repeated: bool, turn_calls: int | None,
) -> list[str]:
    errs: list[str] = []
    pa = str(c.pending.action) if c.pending else None
    sl = str(c.pending.slot) if c.pending and c.pending.slot else None
    for cond, msg in (
        (t.phase is not None and c.phase != t.phase, f"phase {c.phase}!={t.phase}"),
        (t.pending_action is not None and pa != t.pending_action, f"pending {pa}!={t.pending_action}"),
        (t.slot is not None and sl != t.slot, f"slot {sl}!={t.slot}"),
        (t.takeover is not None and c.takeover != t.takeover, f"takeover {c.takeover}!={t.takeover}"),
        (t.expect_llm_calls is not None and turn_calls is not None and turn_calls != t.expect_llm_calls,
         f"llm_calls {turn_calls}!={t.expect_llm_calls}"),
        (t.non_repeat and repeated, "repeated reply"),
        (t.language is not None and not lang_ok(t.language, c.language, reply), f"lang {c.language}!={t.language}"),
    ):
        if cond:
            errs.append(msg)
    low = reply.casefold()
    if any(w.casefold() not in low for w in t.contains_all):
        errs.append("missing grounded term")
    if t.contains_any and not any(w.casefold() in low for w in t.contains_any):
        errs.append("missing expected cue")
    if any(w.casefold() in low for w in t.forbid):
        errs.append("forbidden claim")
    if t.is_oos and not any("out_of_scope" in e.lower() or "off-topic" in e.lower() for e in events):
        errs.append("not handled as out_of_scope")
    return errs


def check_outcome(case: ContextualCase, c, tms: FakeTms, spy: SpyAgent | None, case_calls: int) -> list[str]:
    errs: list[str] = []
    if case.expected_action:
        if len(tms.writes) != 1 or tms.writes[0][0] != case.expected_action or not c.performed:
            errs.append(f"write expected {case.expected_action}")
        elif case.expected_action == "reattempt":
            want = (MONDAY + timedelta(days=case.expected_day_offset or 0)).isoformat()
            if tms.writes[0][2].get("date") != want or tms.writes[0][2].get("slot") != case.expected_slot:
                errs.append("reattempt date/slot mismatch")
        elif case.expected_action == "opt_out" and (c.phase != "opted_out" or c.messages[-1].role != "customer"):
            errs.append("opt_out not silent")
    elif tms.writes:
        errs.append("unexpected TMS write")
    if case.expected_intent and c.slots.get("intent") != case.expected_intent:
        errs.append(f"intent {c.slots.get('intent')}!={case.expected_intent}")
    if spy is not None and case.case_id == "pii_leak_in_message_scrubbed" and case_calls < 1:
        errs.append("spy expected >=1 LLM call")
    return errs
