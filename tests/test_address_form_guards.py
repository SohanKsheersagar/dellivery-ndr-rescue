"""API guard tests for address form 409 rejections and stale needs_address suppression."""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from dellivery_ndr.config import Config, TmsConfig
from dellivery_ndr.main import create_app
from dellivery_ndr.tms.client import TmsClient
from dellivery_ndr.tms.endpoints import Tms
from dellivery_ndr.types import Address, Customer, NdrEvent, ReasonCode, Shipment

VALID_FORM = {
    "line1": "14 Church Road",
    "landmark": "Near Metro",
    "city": "Bengaluru",
    "pincode": "560001",
}


@pytest.fixture
def guard_client(tmp_path):
    tms = AsyncMock(spec=Tms)
    tms.client = AsyncMock(spec=TmsClient)
    tms.get_ndr.side_effect = lambda awb, key: NdrEvent(
        f"NDR_{awb}", awb, reason_code=ReasonCode.ADDRESS_ISSUE,
        address=Address("Old St", city="Bengaluru", pincode="560001"),
        customer=Customer(phone=f"90000{awb[-5:]}", preferred_language="en"),
    )
    tms.get_shipment.side_effect = lambda awb, key: Shipment(awb=awb, opted_out=False)
    tms.check_pincode.side_effect = lambda pin, key: {"serviceable": pin == "560001"}
    tms.update_address.side_effect = lambda awb, addr, key: (Shipment(awb=awb, opted_out=False), False)
    tms.opt_out.side_effect = lambda awb, key: (Shipment(awb=awb, opted_out=True), False)

    cfg = Config(database=str(tmp_path / "guards.sqlite3"), eval_hooks=True,
                 ops_password="secret", tms=TmsConfig(default_key=""))
    with TestClient(create_app(cfg, tms)) as client:
        yield client, tms


def _start(client: TestClient, awb: str) -> str:
    cid = client.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": "k"}).json()["conversation_id"]
    assert client.get(f"/api/chat/{cid}").json()["needs_address"] is True
    return cid


def _assert_blocked_form_and_stale_state(client: TestClient, cid: str) -> None:
    assert client.post(f"/api/chat/{cid}/address", json=VALID_FORM).status_code == 409
    c = client.app.state.desk.store.chats[cid]
    c.slots["needs_address"] = True
    assert client.get(f"/api/chat/{cid}").json()["needs_address"] is False


def test_address_form_409_and_stale_needs_address_for_opt_out_variants(guard_client):
    client, tms = guard_client

    cid_stop = _start(client, "DLVG10001")
    assert client.post(f"/api/chat/{cid_stop}/messages", json={"text": "STOP"}).status_code == 200
    assert client.app.state.desk.store.chats[cid_stop].phase == "opted_out"
    _assert_blocked_form_and_stale_state(client, cid_stop)

    cid_tms = _start(client, "DLVG10002")
    tms.get_shipment.side_effect = lambda awb, key: Shipment(awb=awb, opted_out=True)
    assert client.post(f"/api/chat/{cid_tms}/messages", json={"text": "Is the parcel already paid?"}).status_code == 200
    assert client.app.state.desk.store.chats[cid_tms].phase == "opted_out"
    _assert_blocked_form_and_stale_state(client, cid_tms)


def test_address_form_409_and_stale_needs_address_for_takeover_done_closed(guard_client):
    client, _ = guard_client

    cid_takeover = _start(client, "DLVG10003")
    assert client.post(
        f"/api/conversations/{cid_takeover}/takeover", auth=("desk", "secret"), json={"action": "takeover"},
    ).is_success
    assert client.app.state.desk.store.chats[cid_takeover].takeover is True
    _assert_blocked_form_and_stale_state(client, cid_takeover)

    cid_done = _start(client, "DLVG10004")
    assert client.post(f"/api/chat/{cid_done}/address", json=VALID_FORM).status_code == 200
    assert client.post(f"/api/chat/{cid_done}/messages", json={"text": "yes"}).status_code == 200
    assert client.app.state.desk.store.chats[cid_done].phase == "done"
    _assert_blocked_form_and_stale_state(client, cid_done)

    cid_closed = _start(client, "DLVG10005")
    assert client.post(f"/api/chat/{cid_closed}/messages", json={"text": "fuck off"}).status_code == 200
    assert client.app.state.desk.store.chats[cid_closed].phase == "closed"
    _assert_blocked_form_and_stale_state(client, cid_closed)
