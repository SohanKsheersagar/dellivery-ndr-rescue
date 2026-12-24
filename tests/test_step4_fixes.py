"""Unit tests for Step 4 fixes across address, dates, intent, policy, kajal, and ops."""
import sqlite3
from datetime import date
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from dellivery_ndr import kajal
from dellivery_ndr.agent.address import has_street_detail, parse_address, split_turn
from dellivery_ndr.agent.dates import parse_day_offset, parse_slot, requested_date
from dellivery_ndr.agent.intent import safety_intent
from dellivery_ndr.agent.policy import opening, reply, respond
from dellivery_ndr.config import Config, TmsConfig
from dellivery_ndr.main import create_app
from dellivery_ndr.types import Address, Conversation, Language, NdrEvent, Outcome, OutcomeAction, Shipment, Slot


@pytest.mark.parametrize(("raw", "line1", "landmark", "city", "pin"), [
    ("42 MG Road, next to Metro, Pune 411001", "42 MG Road", "Metro", "Pune", "411001"),
    ("House 7, in front of SBI ATM, Chennai 600001", "House 7", "SBI ATM", "Chennai", "600001"),
    ("12 Park St, opp. Town Hall, 700001", "12 Park St", "Town Hall", "", "700001"),
    ("9 Main Road, opp Big Bazaar, 560001", "9 Main Road", "Big Bazaar", "", "560001"),
    ("Flat 3, Mall ke saamne, 110001", "Flat 3", "Mall", "", "110001"),
    ("Plot 5, School ke peeche, 302001", "Plot 5", "School", "", "302001"),
    ("18 Cross St, Temple pakkathula, 600002", "18 Cross St", "Temple", "", "600002"),
    ("21 Gandhi Rd, Park aruge, Tirunelveli, 627001", "21 Gandhi Rd", "Park", "Tirunelveli", "627001"),
])
def test_expanded_landmarks_and_city_extraction(raw, line1, landmark, city, pin):
    addr = parse_address(raw)
    assert (addr.line1, addr.landmark, addr.city, addr.pincode) == (line1, landmark, city, pin)


def test_has_street_detail_and_split_turn_without_redacted_hack():
    assert has_street_detail("Shanti Nagar")
    assert has_street_detail("MG Road")
    assert not has_street_detail("12345")
    pending = Address("Flat 7, Green Lane", pincode="560010")
    assert split_turn("Central Library", pending, True) == ("Central Library", "")
    assert split_turn("MG Road", Address("", pincode="560010"), True) == ("MG Road", "")
    for q in ("Who are you?", "kya hai", "kaun ho", "enna idhu", "eppadi", "can you help",
              "cancel order", "deliver tomorrow", "tell me", "refund please"):
        assert split_turn(q, pending, True) == ("", q)


def test_address_collection_asks_city_and_accepts_street_keywords():
    c = Conversation("id", "awb", language=Language.EN)
    c.pending = Outcome(OutcomeAction.ADDRESS_UPDATE)
    assert respond(c, "My address is Shanti Nagar, near Park, 560001") == reply(c, "city")
    assert c.phase == "collecting"
    assert "Tirunelveli" in respond(c, "Tirunelveli")
    assert c.phase == "confirming" and c.pending.address.city == "Tirunelveli"

    c2 = Conversation("id2", "awb2", language=Language.HI)
    c2.pending = Outcome(OutcomeAction.ADDRESS_UPDATE)
    assert respond(c2, "Greenwood, near Metro, 110016") == reply(c2, "city")
    assert "Delhi" in respond(c2, "Delhi")
    assert c2.phase == "confirming"


def test_dates_offsets_short_dates_clock_slots_and_next_weekday():
    monday = date(2026, 12, 21)
    for phrase, expected in [("3 days later", 3), ("after 3 days", 3), ("in 3 days", 3),
                             ("teen din baad", 3), ("after 2 days", 2), ("in 2 days", 2),
                             ("2 days later", 2), ("do din baad", 2), ("in 1 day", 1)]:
        assert parse_day_offset(phrase) == expected
    assert requested_date("in 3 days", monday) == "2026-12-24"
    assert requested_date("23/12", monday) == "2026-12-23"
    assert requested_date("23-12", monday) == "2026-12-23"
    assert requested_date("23 Dec", monday) == "2026-12-23"
    assert requested_date("Dec 23", monday) == "2026-12-23"
    assert requested_date("2 Jan", date(2026, 12, 30)) == "2027-01-02"
    with pytest.raises(ValueError):
        requested_date("18 Dec", monday)
    assert requested_date("monday", monday) == "2026-12-21"
    with pytest.raises(ValueError):
        requested_date("next monday", monday)
    assert parse_slot("10 am") == Slot.MORNING
    assert parse_slot("morning 10") == Slot.MORNING
    assert parse_slot("12 pm") == Slot.AFTERNOON
    assert parse_slot("after 5 pm") == Slot.EVENING
    assert parse_slot("at 6 pm") == Slot.EVENING
    assert parse_slot("6 baje shaam") == Slot.EVENING


def test_safety_intent_allows_mild_frustration_and_negated_with_action():
    assert safety_intent("fuck off, deliver tomorrow") == "close_politely"
    assert safety_intent("go to hell, deliver tomorrow") == "close_politely"
    assert safety_intent("idiots, deliver tomorrow evening") is None
    assert safety_intent("useless service, switch to prepaid") is None
    assert safety_intent("you are useless") == "close_politely"
    assert safety_intent("don't cancel, deliver tomorrow evening") is None
    assert safety_intent("don't cancel my order") == "redirect"
    assert safety_intent("no prepaid") == "redirect"
    assert safety_intent("give me 20% discount and deliver tomorrow") == "no_promise"


async def test_kajal_failed_request_releases_budget_for_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("KAJAL_KEY", "test")
    monkeypatch.setenv("KAJAL_URL", "https://example.invalid")
    db = sqlite3.connect(tmp_path / "kajal.sqlite")
    c = Conversation("c", "awb", language=Language.HI)
    text = opening(c)
    monkeypatch.setattr(kajal, "CHARACTER_LIMIT", len(text))

    monkeypatch.setattr(httpx.AsyncClient, "post", AsyncMock(side_effect=httpx.ConnectError("down")))
    assert await kajal.synthesize(db, c, text) is None
    assert db.execute("SELECT count(*) FROM kajal").fetchone()[0] == 0

    bad = httpx.Response(200, content=b"bad", headers={"Content-Type": "text/plain"},
                         request=httpx.Request("POST", "https://example.invalid"))
    monkeypatch.setattr(httpx.AsyncClient, "post", AsyncMock(return_value=bad))
    assert await kajal.synthesize(db, c, text) is None
    assert db.execute("SELECT count(*) FROM kajal").fetchone()[0] == 0

    ok = httpx.Response(200, content=bytes(3200), headers={"Content-Type": "audio/pcm"},
                        request=httpx.Request("POST", "https://example.invalid"))
    monkeypatch.setattr(httpx.AsyncClient, "post", AsyncMock(return_value=ok))
    audio = await kajal.synthesize(db, c, text)
    assert audio is not None and audio.startswith(b"RIFF")
    db.close()


def test_ops_manual_reply_guards_and_timeline(tmp_path):
    cfg = Config(database=str(tmp_path / "ops.sqlite3"), eval_hooks=True,
                 ops_password="secret", tms=TmsConfig(default_key=""))
    tms = AsyncMock()
    tms.get_ndr.return_value = NdrEvent("OPS1", "OPS1")
    tms.get_shipment.return_value = Shipment(awb="OPS1")
    with TestClient(create_app(cfg, tms)) as client:
        cid = client.post("/api/eval/conversations", json={"awb": "OPS1", "tms_api_key": "k"}).json()["conversation_id"]
        path = f"/api/conversations/{cid}/takeover"
        auth = ("desk", "secret")
        assert client.post(path, auth=auth, json={"action": "reply", "text": "Hi"}).status_code == 409
        assert client.post(path, auth=auth, json={"action": "takeover"}).is_success
        assert client.post(path, auth=auth, json={"action": "reply", "text": "   "}).status_code == 422
        assert client.post(path, auth=auth, json={"action": "reply", "text": "Courier calling in 10 min"}).is_success
        detail = client.get(f"/api/conversations/{cid}", auth=auth).json()
        assert detail["messages"][-1]["role"] == "ops"
        assert detail["messages"][-1]["text"] == "Courier calling in 10 min"
        events = [e["event"] for e in detail["timeline"]]
        assert "Ops · reply" in events
        assert all("Courier calling" not in e for e in events)
        c = client.app.state.desk.store.chats[cid]
        c.phase = "done"
        assert client.post(path, auth=auth, json={"action": "reply", "text": "Late"}).status_code == 409
