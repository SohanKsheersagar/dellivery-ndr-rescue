from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from dellivery_ndr.agent.parcel import build_parcel_snapshot, identify, update_parcel_from_shipment
from dellivery_ndr.agent.privacy import public_message, scrub_remark
from dellivery_ndr.pii import mask_address, mask_dict, mask_phone, mask_pii, mask_pincode, scrub_text
from dellivery_ndr.service import Desk
from dellivery_ndr.store import Store
from dellivery_ndr.tms.endpoints import Tms
from dellivery_ndr.tms.errors import TmsError
from dellivery_ndr.types import (
    Address, Conversation, Customer, Language, NdrEvent, ReasonCode, Shipment,
)


def test_pii_masks_structural_patterns_and_secrets():
    sample = (
        "Call +91 98765 43210 or 98765-43210, email a.b+1@example.com, "
        "upi raj.kumar@okicici or 9876543210@ybl, url https://pay.example.com/x?a=1, "
        "Bearer sk_live_1234567890abcdef, awb DLVSAMPLE100000 and TRK9988776655, "
        "pin 560010, flat 12B, house no. 45, plot 7/A, #12, apt 304"
    )
    masked = scrub_text(sample, secrets=("Kavya Sharma", "AB", "123456", "Kavya"))
    for leak in (
        "98765", "43210", "a.b+1@example.com", "raj.kumar@okicici", "9876543210@ybl",
        "https://pay.example.com", "sk_live_1234567890abcdef", "DLVSAMPLE100000",
        "TRK9988776655", "560010", "12B", "45", "7/A", "#12", "304",
    ):
        assert leak not in masked
    assert mask_phone("9876543210") == "[phone]"
    assert mask_pincode("560010") == "[pincode]"
    assert mask_address("flat 12B, 560010") == "[addr], [pincode]"
    assert mask_pii("Kavya@okaxis") == "[upi]"
    assert mask_dict({"a": "9876543210", "b": ["560010"]}) == {"a": "[phone]", "b": ["[pincode]"]}


def test_pii_preserves_prose_times_dates_currency_and_payment_apps():
    samples = [
        "Deliver at 6 pm please",
        "Come at 10:30 am on 23/12 or 18 Dec",
        "Amount is ₹399 or 399 for 1x item in 2 days",
        "Can I pay by GPay or PhonePe via COD or UPI?",
        "What item is this?",
        "Kya item hai isme?",
        "Kitne paise dene hain?",
        "Who are you?",
        "What's the weather?",
    ]
    for text in samples:
        assert public_message(text) == text
    assert scrub_text("Hi Kavya, about option AB", secrets=("Kavya Sharma", "AB")) == "Hi [redacted], about option AB"
    assert scrub_text("Order 123456 ready", secrets=("123456",)) == "Order [redacted] ready"


def test_privacy_normalizes_and_caps_lengths():
    raw = "Hello\x00\n\t  world   " + ("x" * 600)
    out = public_message(raw)
    assert out.startswith("Hello world ") and len(out) == 500
    remark = scrub_remark("Customer Kavya Sharma phone 9876543210 " + ("y" * 200), secrets=("Kavya Sharma",))
    assert remark is not None and len(remark) == 160
    assert "Kavya" not in remark and "9876543210" not in remark
    assert scrub_remark(None) is None


def test_parcel_snapshot_and_identify_exclude_pii():
    ndr = NdrEvent(
        ndr_id="NDR1", awb="DLVSAMPLE100000", brand="Wakefit",
        reason_code=ReasonCode.CUSTOMER_NOT_REACHABLE,
        courier_remark="Called Kavya Sharma at 9167021521 near 108, Civil Lines 400013 DLVSAMPLE100000",
        attempt_no=2, attempted_at="2026-12-13T10:57:03.180Z",
        payment_mode="COD", cod_amount=399,
        customer=Customer(name="Kavya Sharma", phone="9167021521"),
        address=Address(line1="108, Civil Lines", city="Mumbai", pincode="400013"),
        items=[{"sku": "SKU1", "name": "Kurta", "qty": 1}],
    )
    shipment = Shipment(
        awb="DLVSAMPLE100000", status="NDR", payment_mode="COD", cod_amount=399,
        next_attempt={"date": "2026-12-14", "slot": "morning"},
        payment_link="https://pay.secret.test/link",
    )
    snap = build_parcel_snapshot(ndr, shipment)
    assert snap["brand"] == "Wakefit" and snap["awb_last4"] == "0000"
    assert snap["items"] == ["1x Kurta"] and snap["cod_amount"] == 399
    assert snap["attempted_date"] == "2026-12-13" and snap["city"] == "Mumbai"
    assert snap["status"] == "NDR" and snap["next_attempt"] == {"date": "2026-12-14", "slot": "morning"}
    serialized = str(snap)
    for secret in ("Kavya", "Sharma", "9167021521", "108, Civil Lines", "400013", "DLVSAMPLE100000", "pay.secret"):
        assert secret not in serialized

    c = Conversation("c1", "DLVSAMPLE100000", brand="Wakefit", slots={"parcel": snap})
    msg = identify(c, Language.EN)
    assert "Wakefit" in msg and "0000" in msg and "1x Kurta" in msg and "399" in msg
    assert "don't share your address" in msg and "DLVSAMPLE100000" not in msg

    empty_c = Conversation("c2", "DLVSAMPLE100000", brand="Wakefit")
    empty_msg = identify(empty_c, Language.EN)
    assert "aren't available" in empty_msg and "don't share your address" in empty_msg

    update_parcel_from_shipment(c, Shipment(status="PREPAID_PENDING", payment_mode="PREPAID", cod_amount=0))
    assert c.slots["parcel"]["status"] == "PREPAID_PENDING"
    assert c.slots["parcel"]["payment_mode"] == "PREPAID"


async def test_desk_start_and_refresh_parcel_lifecycle():
    tms = AsyncMock(spec=Tms)
    desk = Desk(Store(":memory:"), tms)
    ndr = NdrEvent("N1", "DLVSAMPLE100001", brand="Plum", cod_amount=749, payment_mode="COD",
                   items=[{"name": "Serum", "qty": 2}], address=Address("22 Park St", city="Delhi", pincode="110001"))
    c = await desk.start(ndr, "key1")
    assert c.slots["parcel"]["items"] == ["2x Serum"] and c.slots["parcel_synced_at"]

    # Within 60s TTL -> skipped unless force=True.
    assert await desk.refresh_parcel(c) is False
    tms.get_shipment.assert_not_awaited()

    tms.get_shipment.return_value = Shipment(
        awb="DLVSAMPLE100001", status="RESCHEDULED", payment_mode="PREPAID", cod_amount=0,
        timeline=[{"at": "2026-12-13T12:00:00Z", "event": "RESCHEDULED"}],
    )
    assert await desk.refresh_parcel(c, force=True) is True
    assert c.slots["parcel"]["status"] == "RESCHEDULED"
    assert any(e["event"] == "TMS · Rescheduled" for e in c.timeline)

    # Expired TTL + transient TmsError -> graceful False.
    c.slots["parcel_synced_at"] = (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat()
    tms.get_shipment.side_effect = TmsError("503")
    assert await desk.refresh_parcel(c) is False

    # Missing tenant key -> skipped.
    assert await desk.refresh_parcel(Conversation("x", "y", tenant="unknown"), force=True) is False

    # Shipment opted_out -> suppresses contact and sets opted_out.
    tms.get_shipment.side_effect = None
    tms.get_shipment.return_value = Shipment(awb="DLVSAMPLE100001", opted_out=True)
    assert await desk.refresh_parcel(c, force=True) is True
    assert c.phase == "opted_out" and c.contact in desk.store.blocked
    desk.store.db.close()
