"""Tests for inline address form, address-intro PII scrubbing, and needs_address lifecycle."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from dellivery_ndr import brands
from dellivery_ndr.agent.gemini import Decision
from dellivery_ndr.agent.policy import needs_address_form, opening
from dellivery_ndr.agent.replies import reply
from dellivery_ndr.brands import load_policies
from dellivery_ndr.config import Config, TmsConfig
from dellivery_ndr.main import create_app
from dellivery_ndr.pii import has_address_like_pii, scrub_text
from dellivery_ndr.service import Desk
from dellivery_ndr.store import Store
from dellivery_ndr.tms.client import TmsClient
from dellivery_ndr.tms.endpoints import Tms
from dellivery_ndr.tms.errors import TmsHttpError
from dellivery_ndr.types import Address, Conversation, Customer, Language, NdrEvent, Outcome, OutcomeAction, ReasonCode, Shipment


@pytest.mark.parametrize(("text", "leaks"), [
    ("Is the parcel already paid? I am at 14 Church Road, Bengaluru.", ("14 Church Road", "Bengaluru")),
    ("My address is 742 Evergreen Terrace, can I pay online?", ("742 Evergreen Terrace",)),
    ("I live at 12 Maple Court, can I pay online?", ("12 Maple Court",)),
    ("I stay at 88 Shanti Kunj, can I pay online?", ("88 Shanti Kunj",)),
    ("Address: 18/2 Laxmi Nagar", ("18/2 Laxmi Nagar",)),
])
def test_address_intro_pii_detected_and_scrubbed(text, leaks):
    assert has_address_like_pii(text) is True and "[addr]" in scrub_text(text)
    masked = scrub_text(text).casefold()
    assert all(leak.casefold() not in masked for leak in leaks)


@pytest.mark.parametrize("text", [
    "I am at work", "I am at home", "I am at office", "I live in Mumbai",
    "Can I update my address?", "Kya item hai isme?", "Deliver at 6 pm",
    "I already paid via PhonePe 9876543210 test@okicici",
    "Who are you?", "What's the weather?",
    "Mere paas cash nahi hai, online pay karna hai",
    "I am at home right now", "I am at the office",
])
def test_prose_without_address_passes_pii_check(text):
    assert has_address_like_pii(text) is False


def test_secure_address_copy_all_languages():
    for lang, snippet in [
        (Language.EN, "secure form below"),
        (Language.HINGLISH, "secure form mein bhariye"),
        (Language.HI, "सुरक्षित फ़ॉर्म"),
        (Language.TA, "பாதுகாப்பான படிவத்தில்"),
    ]:
        c = Conversation("id", "awb", language=lang)
        assert snippet in reply(c, "secure_address")


async def test_scrub_node_redirects_address_to_secure_form_without_llm():
    async def mock_run(prompt: str, timeout: float):
        if "prepaid" in prompt.casefold():
            return SimpleNamespace(output=Decision(language="en", intent="prepaid"))
        return SimpleNamespace(output=Decision(language="en", intent="chat", answer="ok"))

    agent = SimpleNamespace(dialogue=True, provider_label="Mock", run=AsyncMock(side_effect=mock_run))
    tms = AsyncMock(spec=Tms)
    tms.get_shipment.return_value = Shipment(awb="DLV1")
    desk = Desk(Store(":memory:"), tms, "k", agent=agent)
    try:
        c = await desk.start(NdrEvent("N1", "DLV1", reason_code=ReasonCode.COD_NOT_READY), "k")
        assert c.slots["needs_address"] is False
        assert needs_address_form(c) is False

        out = await desk.receive(c, "My address is 742 Evergreen Terrace, can I pay online?")
        assert out == reply(c, "secure_address")
        agent.run.assert_not_awaited()
        assert c.phase == "collecting" and c.pending is None
        assert c.slots["needs_address"] is True
        assert needs_address_form(c) is True
        assert any(e["event"] == "Address input redirected to secure form" for e in c.timeline)
        assert all("742 Evergreen Terrace" not in e["event"] for e in c.timeline)

        # Switching to another action clears needs_address.
        await desk.receive(c, "Switch to prepaid")
        assert c.phase == "confirming" and c.slots["needs_address"] is False
        assert needs_address_form(c) is False
    finally:
        desk.store.db.close()


def test_opening_and_needs_address_form_guards():
    c_addr = Conversation("1", "A1", reason=ReasonCode.ADDRESS_ISSUE)
    opening(c_addr)
    assert c_addr.slots["needs_address"] is True
    assert needs_address_form(c_addr) is True
    assert needs_address_form(c_addr, blocked=True) is False
    c_addr.takeover = True
    assert needs_address_form(c_addr) is False

    c_other = Conversation("2", "A2", reason=ReasonCode.CUSTOMER_NOT_REACHABLE)
    opening(c_other)
    assert c_other.slots["needs_address"] is False
    assert needs_address_form(c_other) is False

    desk = Desk(Store(":memory:"), AsyncMock(spec=Tms), "k")
    try:
        c_addr.takeover, c_addr.phase = False, "confirming"
        c_addr.pending = Outcome(OutcomeAction.ADDRESS_UPDATE, address=Address("14 Rd", "Park", "Bengaluru", "999999"))
        desk.reject_pin(c_addr)
        assert c_addr.phase == "collecting" and c_addr.slots["needs_address"] is True and needs_address_form(c_addr) is True
    finally:
        desk.store.db.close()


@pytest.fixture
def form_client(tmp_path):
    tms = AsyncMock(spec=Tms)
    tms.client = AsyncMock(spec=TmsClient)
    tms.get_ndr.return_value = NdrEvent(
        "NDR1", "DLVFORM1", reason_code=ReasonCode.ADDRESS_ISSUE,
        address=Address("Old St", city="Bengaluru", pincode="560001"),
        customer=Customer(phone="9000000000", preferred_language="en"),
    )
    tms.get_shipment.return_value = Shipment(awb="DLVFORM1", opted_out=False)
    tms.check_pincode.side_effect = lambda pin, key: {"serviceable": pin == "560001"}
    tms.update_address.return_value = (Shipment(awb="DLVFORM1", opted_out=False), False)
    tms.opt_out.return_value = (Shipment(awb="DLVFORM1", opted_out=False), False)

    cfg = Config(database=str(tmp_path / "form.sqlite3"), eval_hooks=True,
                 ops_password="secret", tms=TmsConfig(default_key=""))
    with TestClient(create_app(cfg, tms)) as client:
        yield client, tms


def test_chat_state_and_address_form_end_to_end(form_client):
    client, tms = form_client
    cid = client.post("/api/eval/conversations", json={"awb": "DLVFORM1", "tms_api_key": "k"}).json()["conversation_id"]
    state = client.get(f"/api/chat/{cid}").json()
    assert state["needs_address"] is True and state["takeover"] is False and state["city_hint"] == "Bengaluru"

    # Empty/invalid fields, malformed PIN, and unserviceable PIN all return 422 and keep needs_address=True.
    for invalid, msg in (
        ({"line1": "", "landmark": "", "city": "", "pincode": ""}, "street"),
        ({"line1": "x", "landmark": "Park", "city": "Bengaluru", "pincode": "560001"}, "street"),
        ({"line1": "14 Church Road", "landmark": "Near Metro", "city": "Bengaluru", "pincode": "1234"}, "6-digit"),
        ({"line1": "14 Church Road", "landmark": "Near Metro", "city": "Bengaluru", "pincode": "999999"}, "don't serve"),
    ):
        res = client.post(f"/api/chat/{cid}/address", json=invalid)
        assert res.status_code == 422 and msg in res.json()["detail"]
        assert client.get(f"/api/chat/{cid}").json()["needs_address"] is True

    payload = {"line1": " 14 Church Road ", "landmark": " Near Metro ", "city": " Bengaluru ", "pincode": "560001"}
    ok = client.post(f"/api/chat/{cid}/address", json=payload)
    body = ok.json()
    assert ok.status_code == 200 and body["needs_address"] is False and body["phase"] == "confirming"
    assert "14 Church Road, Near Metro, Bengaluru, 560001" in body["messages"][0]["text"]
    tms.update_address.assert_not_awaited()
    c = client.app.state.desk.store.chats[cid]
    assert any(e["event"] == "Address form submitted" for e in c.timeline)
    assert all("14 Church Road" not in e["event"] for e in c.timeline)

    assert client.post(f"/api/chat/{cid}/messages", json={"text": "yes"}).status_code == 200
    tms.update_address.assert_awaited_once()
    assert client.get(f"/api/chat/{cid}").json()["phase"] == "done"
    assert client.post(f"/api/chat/{cid}/address", json=payload).status_code == 409


def test_address_form_502_takeover_and_brand_policy(form_client, monkeypatch):
    client, tms = form_client
    cid = client.post("/api/eval/conversations", json={"awb": "DLVFORM1", "tms_api_key": "k"}).json()["conversation_id"]
    payload = {"line1": "14 Church Road", "landmark": "Near Metro", "city": "Bengaluru", "pincode": "560001"}
    tms.check_pincode.side_effect = TmsHttpError(503, "down")
    assert client.post(f"/api/chat/{cid}/address", json=payload).status_code == 502
    assert client.get(f"/api/chat/{cid}").json()["needs_address"] is True

    c = client.app.state.desk.store.chats[cid]
    c.takeover = True
    assert client.post(f"/api/chat/{cid}/address", json=payload).status_code == 409
    c.takeover, c.brand = False, "OnlyReattempt"
    monkeypatch.setenv("BRAND_POLICIES", '{"OnlyReattempt": {"allowed_actions": ["reattempt"]}}')
    monkeypatch.setattr(brands, "_POLICIES", load_policies())
    r_brand = client.post(f"/api/chat/{cid}/address", json=payload)
    assert r_brand.status_code == 409 and "brand" in r_brand.json()["detail"].lower()


async def test_pivot_from_address_issue_to_reattempt_clears_needs_address():
    out = SimpleNamespace(output=Decision(language="en", intent="reattempt", day_offset=1, slot="evening"))
    agent = SimpleNamespace(dialogue=True, provider_label="Mock", run=AsyncMock(return_value=out))
    desk = Desk(Store(":memory:"), AsyncMock(spec=Tms), "k", agent=agent)
    try:
        c = await desk.start(NdrEvent("N2", "DLVPIV1", reason_code=ReasonCode.ADDRESS_ISSUE), "k")
        assert c.slots["needs_address"] is True and needs_address_form(c) is True
        await desk.receive(c, "Actually deliver tomorrow evening")
        assert c.slots["needs_address"] is False and needs_address_form(c) is False
    finally:
        desk.store.db.close()
