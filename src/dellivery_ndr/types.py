"""Shared domain types for the NDR rescue pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class Language(StrEnum):
    EN = "en"
    HINGLISH = "hinglish"
    HI = "hi"
    TA = "ta"


class ReasonCode(StrEnum):
    CUSTOMER_NOT_REACHABLE = "CUSTOMER_NOT_REACHABLE"
    ADDRESS_ISSUE = "ADDRESS_ISSUE"
    FUTURE_DELIVERY_REQUESTED = "FUTURE_DELIVERY_REQUESTED"
    CUSTOMER_REFUSED = "CUSTOMER_REFUSED"
    COD_NOT_READY = "COD_NOT_READY"


class Slot(StrEnum):
    MORNING = "morning"
    AFTERNOON = "afternoon"
    EVENING = "evening"


class OutcomeAction(StrEnum):
    REATTEMPT = "reattempt"
    ADDRESS_UPDATE = "address_update"
    PREPAID = "prepaid"
    RTO = "rto"
    OPT_OUT = "opt_out"


@dataclass
class Address:
    line1: str
    landmark: str | None = None
    city: str = ""
    pincode: str = ""

    def to_payload(self) -> dict[str, Any]:
        return {
            "line1": self.line1,
            "landmark": self.landmark or "",
            "city": self.city,
            "pincode": self.pincode,
        }


@dataclass
class Outcome:
    """A structured outcome the agent collects and confirms before any write."""

    action: OutcomeAction
    date: str | None = None
    slot: Slot | None = None
    note: str | None = None
    address: Address | None = None
    reason: str | None = None


@dataclass
class Customer:
    name: str | None = None
    phone: str | None = None
    preferred_language: str | None = None


@dataclass
class NdrEvent:
    ndr_id: str
    awb: str
    brand: str = ""
    reason_code: ReasonCode = ReasonCode.CUSTOMER_NOT_REACHABLE
    courier_remark: str | None = None
    attempt_no: int | None = None
    attempted_at: str | None = None
    payment_mode: str | None = None
    cod_amount: float | None = None
    customer: Customer = field(default_factory=Customer)
    address: Address = field(default_factory=lambda: Address(line1=""))
    items: list[dict[str, Any]] = field(default_factory=list)
    status: str | None = None

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> "NdrEvent":
        cust = raw.get("customer") or {}
        addr = raw.get("address") or {}
        return cls(
            ndr_id=raw.get("ndr_id", ""),
            awb=raw.get("awb", ""),
            brand=raw.get("brand", ""),
            reason_code=ReasonCode(raw.get("reason_code", "CUSTOMER_NOT_REACHABLE")),
            courier_remark=raw.get("courier_remark"),
            attempt_no=raw.get("attempt_no"),
            attempted_at=raw.get("attempted_at"),
            payment_mode=raw.get("payment_mode"),
            cod_amount=raw.get("cod_amount"),
            customer=Customer(
                name=cust.get("name"),
                phone=cust.get("phone"),
                preferred_language=cust.get("preferred_language"),
            ),
            address=Address(
                line1=addr.get("line1", ""),
                city=addr.get("city", ""),
                pincode=addr.get("pincode", ""),
            ),
            items=raw.get("items") or [],
            status=raw.get("status"),
        )


@dataclass
class Shipment:
    awb: str = ""
    brand: str | None = None
    status: str | None = None
    payment_mode: str | None = None
    cod_amount: float | None = None
    address: dict[str, Any] = field(default_factory=dict)
    next_attempt: dict[str, str] | None = None
    payment_link: str | None = None
    opted_out: bool = False
    timeline: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> "Shipment":
        return cls(
            awb=raw.get("awb", ""),
            brand=raw.get("brand"),
            status=raw.get("status"),
            payment_mode=raw.get("payment_mode"),
            cod_amount=raw.get("cod_amount"),
            address=raw.get("address") or {},
            next_attempt=raw.get("next_attempt"),
            payment_link=raw.get("payment_link"),
            opted_out=bool(raw.get("opted_out")),
            timeline=raw.get("timeline") or [],
        )


@dataclass
class Message:
    role: str  # "agent" | "customer" | "ops"
    text: str
    at: str


@dataclass
class Conversation:
    id: str
    awb: str
    brand: str = ""
    reason: ReasonCode = ReasonCode.CUSTOMER_NOT_REACHABLE
    language: Language = Language.EN
    phase: str = "opening"  # opening | collecting | confirming | done | opted_out | closed
    messages: list[Message] = field(default_factory=list)
    pending: Outcome | None = None
    outcome: Outcome | None = None
    performed: bool = False
    reminders: int = 0
    takeover: bool = False
    created_at: str = ""
    resolved_at: str | None = None
    tenant: str = ""
    contact: str = ""
    ndr_id: str = ""
    timeline: list[dict[str, str]] = field(default_factory=list)
    # Free-form slots collected while the conversation runs.
    slots: dict[str, Any] = field(default_factory=dict)

