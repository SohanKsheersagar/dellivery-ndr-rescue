"""Safe parcel snapshots and shipment identity without leaking PII."""
from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any
from zoneinfo import ZoneInfo

from ..brands import policy_for
from ..pii import scrub_text
from ..store import event
from ..types import Conversation, Language, NdrEvent, Shipment
from .privacy import public_message, scrub_remark


def _secrets_for(ndr: NdrEvent) -> tuple[str, ...]:
    vals = (ndr.customer.name, ndr.customer.phone, ndr.address.line1, ndr.address.pincode, ndr.awb)
    return tuple(s for s in vals if s)


def _attempted_date(attempted_at: str | None) -> str | None:
    if not attempted_at:
        return None
    try:
        dt = datetime.fromisoformat(attempted_at)
        if dt.tzinfo is not None:
            dt = dt.astimezone(ZoneInfo("Asia/Kolkata"))
        return dt.date().isoformat()
    except ValueError:
        match = re.match(r"(\d{4}-\d{2}-\d{2})", attempted_at.strip())
        return match.group(1) if match else None


def _format_items(items: list[dict[str, Any]], secrets: tuple[str, ...]) -> list[str] | None:
    out: list[str] = []
    for item in items:
        if isinstance(item, dict):
            name = public_message(str(item.get("name") or ""), secrets=secrets)
            if not name:
                continue
            qty = item.get("qty")
            out.append(f"{qty}x {name}" if isinstance(qty, int) and qty > 0 else name)
        elif isinstance(item, str):
            name = public_message(item, secrets=secrets)
            if name:
                out.append(name)
    return out or None


def _safe_next_attempt(next_attempt: dict[str, Any] | None, secrets: tuple[str, ...] = ()) -> dict[str, str] | None:
    if not isinstance(next_attempt, dict):
        return None
    cleaned = {
        k: scrub_text(str(v), secrets=secrets)
        for k, v in next_attempt.items()
        if isinstance(k, str) and v is not None
    }
    return cleaned or None


def _ship_attr(shipment: Any, name: str) -> Any:
    return getattr(shipment, name, None) if shipment is not None else None


def build_parcel_snapshot(ndr: NdrEvent, shipment: Shipment | None = None) -> dict[str, Any]:
    """Build a non-PII snapshot of shipment facts for safe LLM and reply grounding."""
    secrets = _secrets_for(ndr)
    brand = (ndr.brand or _ship_attr(shipment, "brand") or "").strip()
    cod = _ship_attr(shipment, "cod_amount")
    if cod is None:
        cod = ndr.cod_amount
    if isinstance(cod, bool) or not isinstance(cod, (int, float)):
        cod = None
    mode = _ship_attr(shipment, "payment_mode") or ndr.payment_mode or None
    status = _ship_attr(shipment, "status") or ndr.status or None
    city = public_message(ndr.address.city, secrets=secrets) if ndr.address.city else ""
    return {
        "brand": brand,
        "awb_last4": ndr.awb[-4:] if len(ndr.awb) > 4 else "",
        "items": _format_items(ndr.items, secrets),
        "cod_amount": cod,
        "payment_mode": scrub_text(str(mode), secrets=secrets) if mode else None,
        "attempt_no": ndr.attempt_no,
        "attempted_date": _attempted_date(ndr.attempted_at),
        "reason_code": str(ndr.reason_code) if ndr.reason_code else None,
        "courier_remark": scrub_remark(ndr.courier_remark, secrets=secrets),
        "city": city or None,
        "status": scrub_text(str(status), secrets=secrets) if status else None,
        "next_attempt": _safe_next_attempt(_ship_attr(shipment, "next_attempt"), secrets),
    }


def update_parcel_from_shipment(c: Conversation, shipment: Shipment | None) -> None:
    """Refresh safe mutable shipment fields on the conversation parcel snapshot."""
    if not isinstance(shipment, Shipment):
        return
    parcel = dict(c.slots.get("parcel") or {})
    if shipment.status is not None:
        parcel["status"] = scrub_text(str(shipment.status))
    if shipment.payment_mode is not None:
        parcel["payment_mode"] = scrub_text(str(shipment.payment_mode))
    if shipment.cod_amount is not None and not isinstance(shipment.cod_amount, bool):
        parcel["cod_amount"] = shipment.cod_amount
    if shipment.next_attempt is not None:
        parcel["next_attempt"] = _safe_next_attempt(shipment.next_attempt)
    c.slots["parcel"] = parcel


def parcel_stale(c: Conversation, force: bool = False, ttl_s: int = 60) -> bool:
    synced_at = c.slots.get("parcel_synced_at")
    if force or not isinstance(synced_at, str):
        return True
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(synced_at)).total_seconds() >= ttl_s
    except ValueError:
        return True


def sync_parcel(c: Conversation, ndr: NdrEvent | None, shipment: Shipment | None, stamp: str) -> bool:
    """Populate missing parcel snapshot or refresh mutable shipment fields."""
    if not c.slots.get("parcel") and ndr is not None:
        c.slots["parcel"] = build_parcel_snapshot(ndr, shipment)
        c.slots["parcel_synced_at"] = stamp
        return True
    if isinstance(shipment, Shipment):
        update_parcel_from_shipment(c, shipment)
        c.slots["parcel_synced_at"] = stamp
        return True
    return False


def _detail_line(parcel: dict[str, Any], language: Language) -> str:
    items = parcel.get("items") or []
    item_text = ", ".join(items)
    cod = parcel.get("cod_amount")
    mode = (parcel.get("payment_mode") or "").upper()
    show_cod = cod is not None and (cod > 0 or mode != "PREPAID")
    amt = f"{int(cod)}" if show_cod and float(cod).is_integer() else (f"{cod}" if show_cod else "")
    if item_text and show_cod:
        return {
            Language.EN: f"Items: {item_text} (COD ₹{amt}).",
            Language.HINGLISH: f"Items: {item_text} (COD ₹{amt}).",
            Language.HI: f"सामान: {item_text} (COD ₹{amt})।",
            Language.TA: f"பொருட்கள்: {item_text} (COD ₹{amt}).",
        }[language]
    if item_text:
        return {
            Language.EN: f"Items: {item_text} (COD amount isn't available).",
            Language.HINGLISH: f"Items: {item_text} (COD amount uplabdh nahi hai).",
            Language.HI: f"सामान: {item_text} (COD राशि उपलब्ध नहीं है)।",
            Language.TA: f"பொருட்கள்: {item_text} (COD தொகை தகவல் இல்லை).",
        }[language]
    if show_cod:
        return {
            Language.EN: f"COD amount: ₹{amt} (item details aren't available).",
            Language.HINGLISH: f"COD amount: ₹{amt} (item details uplabdh nahi hain).",
            Language.HI: f"COD राशि: ₹{amt} (आइटम विवरण उपलब्ध नहीं है)।",
            Language.TA: f"COD தொகை: ₹{amt} (பொருள் விவரம் இல்லை).",
        }[language]
    return {
        Language.EN: "Item and amount details aren't available here.",
        Language.HINGLISH: "Item aur amount ki details yahan uplabdh nahi hain.",
        Language.HI: "आइटम और राशि का विवरण यहाँ उपलब्ध नहीं है।",
        Language.TA: "பொருள் மற்றும் தொகை விவரங்கள் இங்கே இல்லை.",
    }[language]


def identify(c: Conversation, language: Language) -> str:
    policy = policy_for(c.brand)
    c.language = language if language in policy.languages else policy.languages[0]
    if c.phase == "confirming":
        c.phase = "collecting"
    event(c, "Parcel reference shown")
    parcel = c.slots.get("parcel") or {}
    brand = c.brand.strip() or parcel.get("brand") or "Dellivery"
    suffix = parcel.get("awb_last4") or (c.awb[-4:] if len(c.awb) > 4 else "")
    detail = _detail_line(parcel, c.language)
    if not suffix:
        return {
            Language.EN: f"I'm helping with your {brand} parcel that couldn't be delivered. {detail}",
            Language.HINGLISH: f"Yeh aapke {brand} ke parcel ke baare mein hai. Delivery nahi ho paayi. {detail}",
            Language.HI: f"यह आपके {brand} के पार्सल के बारे में है। डिलीवरी नहीं हो पाई। {detail}",
            Language.TA: f"இது உங்களிடம் சேர்க்க முடியாத {brand} பார்சல் பற்றியது. {detail}",
        }[c.language]
    repeated = len(c.slots.get("dialogue", [])) > 1 and c.slots["dialogue"][-2]["intent"] == "identify"
    if repeated:
        return {
            Language.EN: f"Look for your {brand} order with tracking ending in {suffix}. {detail} If you don't recognize it, please don't share your address.",
            Language.HINGLISH: f"{brand} ke order mein tracking ke aakhri chaar akshar {suffix} dekhiye. {detail} Agar order yaad nahi hai, apna pata share mat kijiye.",
            Language.HI: f"{brand} के ऑर्डर में ट्रैकिंग के अंत में {suffix} देखें। {detail} ऑर्डर पहचान में नहीं आता तो पता साझा न करें।",
            Language.TA: f"{brand} ஆர்டரில் {suffix} என முடியும் எண்ணைச் சரிபாருங்கள். {detail} ஆர்டர் நினைவில் இல்லை என்றால் முகவரியைப் பகிர வேண்டாம்.",
        }[c.language]
    return {
        Language.EN: f"It's your parcel from {brand}. The tracking number ends in {suffix}. {detail} If you don't recognize it, please don't share your address.",
        Language.HINGLISH: f"Yeh {brand} ka parcel hai. Tracking number ke end mein {suffix} hai. {detail} Agar order yaad nahi hai, apna pata share mat kijiye.",
        Language.HI: f"यह {brand} का पार्सल है। ट्रैकिंग नंबर के अंत में {suffix} है। {detail} ऑर्डर पहचान में नहीं आता तो पता साझा न करें।",
        Language.TA: f"இது {brand} அனுப்பிய பார்சல். இதன் கண்காணிப்பு எண் {suffix} என முடிகிறது. {detail} ஆர்டர் நினைவில் இல்லை என்றால் முகவரியைப் பகிர வேண்டாம்.",
    }[c.language]
