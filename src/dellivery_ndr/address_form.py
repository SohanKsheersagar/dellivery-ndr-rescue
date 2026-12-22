"""Four-field inline address card submission and pincode verification."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Annotated

from pydantic import BaseModel, StringConstraints

from .agent.replies import reply
from .brands import policy_for
from .store import event, message
from .tms.errors import TmsError
from .types import Address, Conversation, Outcome, OutcomeAction
from .writeback import serviceable

if TYPE_CHECKING:
    from .service import Desk

TERMINAL = {"done", "closed", "opted_out"}
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]+")
_PIN_RE = re.compile(r"^\d{6}$")


class FormError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


class AddressSubmission(BaseModel):
    line1: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=160)]
    landmark: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    pincode: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{6}$")]


def _clean(value: str) -> str:
    return " ".join(_CTRL_RE.sub(" ", value).split())


def _validate_fields(line1: str, landmark: str, city: str, pincode: str) -> AddressSubmission:
    c_line1, c_landmark, c_city, c_pin = _clean(line1), _clean(landmark), _clean(city), _clean(pincode)
    if not 2 <= len(c_line1) <= 160:
        raise FormError(422, "Please enter your house/flat number and street (2-160 characters).")
    if not 2 <= len(c_landmark) <= 120:
        raise FormError(422, "Please enter a nearby landmark (2-120 characters).")
    if not 2 <= len(c_city) <= 80:
        raise FormError(422, "Please enter your city (2-80 characters).")
    if not _PIN_RE.fullmatch(c_pin):
        raise FormError(422, "Please enter a valid 6-digit PIN code.")
    return AddressSubmission(line1=c_line1, landmark=c_landmark, city=c_city, pincode=c_pin)


async def verify_pending_pin(desk: Desk, c: Conversation) -> str | None:
    """Verify a pending chat-collected address pincode; return an error reply if unusable."""
    try:
        if not await serviceable(desk.tms, c.pending.address.pincode, desk.keys[c.tenant]):
            return desk.reject_pin(c)
    except (TmsError, KeyError, ValueError):
        c.takeover, c.phase = True, "collecting"
        c.slots["needs_address"] = False
        event(c, "Pincode lookup failed · ops needed")
        return reply(c, "error")
    return None


async def submit_address(desk: Desk, c: Conversation, line1: str, landmark: str, city: str, pincode: str) -> str:
    """Validate and stage an address submission from the inline form without calling an LLM."""
    async with desk.locks[c.contact]:
        if c.contact in desk.store.blocked or c.phase in TERMINAL or c.takeover:
            raise FormError(409, "This conversation cannot accept an address update.")
        if not policy_for(c.brand).allows(OutcomeAction.ADDRESS_UPDATE):
            raise FormError(409, "Address updates are not enabled for this brand.")
        data = _validate_fields(line1, landmark, city, pincode)
        try:
            ok = await serviceable(desk.tms, data.pincode, desk.keys[c.tenant])
        except (TmsError, KeyError, ValueError):
            c.slots["needs_address"] = True
            desk.store.save(c)
            raise FormError(502, "Couldn't check that PIN code right now. Please try again.")
        if not ok:
            c.slots["needs_address"] = True
            c.phase = "collecting"
            event(c, "Pincode rejected")
            desk.store.save(c)
            raise FormError(422, "We don't serve that 6-digit PIN code. Please enter a serviceable PIN.")
        c.slots["city"] = data.city
        c.slots["needs_address"] = False
        c.pending = Outcome(
            OutcomeAction.ADDRESS_UPDATE,
            address=Address(line1=data.line1, landmark=data.landmark, city=data.city, pincode=data.pincode),
        )
        c.phase = "confirming"
        event(c, "Address form submitted")
        summary = ", ".join((data.line1, data.landmark, data.city, data.pincode))
        answer = reply(c, "confirm_address_update").format(address=summary)
        message(c, "agent", answer)
        desk.store.save(c)
        return answer
