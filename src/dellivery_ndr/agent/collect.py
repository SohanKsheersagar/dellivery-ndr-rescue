"""Field-by-field collection helpers for address updates and delivery dates."""
import re

from ..types import Address, Conversation
from .address import has_street_detail, parse_address
from .replies import reply


def collect_address(c: Conversation, text: str) -> str:
    address = c.pending.address
    if not address:
        address = c.pending.address = Address("", city=c.slots.get("city", ""))
    parts = parse_address(text)
    for attr in ("pincode", "city", "landmark"):
        if val := getattr(parts, attr):
            setattr(address, attr, val)
    has_both = bool((address.landmark or parts.landmark) and (address.pincode or parts.pincode))
    if parts.line1 and (
        has_street_detail(parts.line1)
        or (not address.line1 and has_both and not re.fullmatch(r"\d+", parts.line1))
    ):
        address.line1 = parts.line1
    elif (
        address.line1 and not address.landmark and parts.line1
        and not parts.pincode and not re.fullmatch(r"\d{4,}", parts.line1)
    ):
        address.landmark = parts.line1
    elif (
        not address.city and address.line1 and address.landmark and address.pincode
        and parts.line1 and not parts.city and not parts.landmark and not parts.pincode
        and not has_street_detail(parts.line1)
    ):
        address.city = parts.line1
    missing = (
        "street" if not address.line1 else
        "landmark" if not address.landmark else
        "invalid_pin" if not address.pincode else
        "city" if not address.city else ""
    )
    if missing:
        c.slots["needs_address"] = True
        return reply(c, missing)
    c.phase = "confirming"
    c.slots["needs_address"] = False
    summary = ", ".join(filter(None, (address.line1, address.landmark, address.city, address.pincode)))
    return reply(c, "confirm_address_update").format(address=summary)


def collect_date(c: Conversation, day: str | None, slot) -> str:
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
