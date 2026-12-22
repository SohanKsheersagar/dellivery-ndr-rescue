import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from dellivery_ndr.config import Config, TmsConfig
from dellivery_ndr.main import create_app
from dellivery_ndr.tms.client import TmsClient
from dellivery_ndr.tms.endpoints import Tms

HOOK = "/api/eval/conversations"
AUTH = ("desk", "secret")


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    requests = []
    applied = set()
    monkeypatch.setattr("dellivery_ndr.tms.retry.backoff_s", lambda _: 0)

    def handle(request):
        requests.append(request)
        path = request.url.path
        if path == "/v1/ndr":
            awb = request.url.params["awb"]
            return httpx.Response(200, json={"data": [{
                "awb": awb, "ndr_id": awb, "reason_code": "ADDRESS_ISSUE",
                "address": {"city": "Pune"}, "customer": {"phone": "9000000000"}
            }]})
        if path.startswith("/v1/pincodes/"):
            return httpx.Response(200, json={"serviceable": path.endswith("411001")})
        if request.method == "POST":
            key = request.headers["Idempotency-Key"]
            if key not in applied:
                applied.add(key)
                raise httpx.ReadTimeout("lost response")
            return httpx.Response(200, json={}, headers={"idempotent-replay": "true"})
        return httpx.Response(200, json={"opted_out": False})

    def make(enabled=True):
        cfg = Config(database=str(tmp_path / "test.sqlite3"), eval_hooks=enabled,
                     ops_password=AUTH[1], tms=TmsConfig(default_key=""))
        client = TmsClient(cfg.tms)
        client._client = httpx.AsyncClient(base_url="https://mock", transport=httpx.MockTransport(handle))
        return TestClient(create_app(cfg, Tms(client)))

    return make, requests, applied


def start(client, awb="TEST"):
    data = client.post(HOOK, json={"awb": awb, "tms_api_key": "fake-key"}).json()
    assert set(data) == {"conversation_id", "messages"}
    return data["conversation_id"]


def send(client, cid, text):
    return client.post(f"{HOOK}/{cid}/messages", json={"text": text}).json()["messages"]


def test_lost_response_and_restart(sandbox):
    make, requests, applied = sandbox
    day = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
    if day.weekday() == 6:
        day += timedelta(days=1)
    with make() as client:
        cid = start(client)
        assert send(client, cid, f"Deliver {day} morning")
        assert not applied
        assert send(client, cid, "yes")
        assert not send(client, cid, "yes")
        posts = [r for r in requests if r.method == "POST"]
        assert len(posts) == 2 and len(applied) == 1
        assert json.loads(posts[0].content)["date"] == str(day)
        assert client.get("/api/metrics").status_code == 401
        assert client.get("/api/metrics", auth=AUTH).json()["rescued"] == 1
    with make(False) as client:
        assert client.post(HOOK).status_code == 404
        result = client.get(f"/api/conversations/{cid}", auth=AUTH)
        assert result.json()["phase"] == "done"
        assert "fake-key" not in result.text


def test_stop_overrides_takeover_and_blocks_other_shipments(sandbox):
    make, requests, applied = sandbox
    with make() as client:
        cid = start(client)
        path = f"/api/conversations/{cid}/takeover"
        assert client.post(path, auth=AUTH).is_success
        assert not send(client, cid, "cancel order")
        assert not applied
        assert client.post(path, auth=AUTH, json={"action": "clarify"}).is_success
        assert not send(client, cid, "STOP")
        assert requests[-1].url.path.endswith("/opt-out")
        assert not send(client, cid, "hello")
        assert client.post(path, auth=AUTH).status_code == 409
    with make() as client:
        cid = start(client, "OTHER")
        assert not client.get(f"/api/chat/{cid}").json()["messages"]
        assert not send(client, cid, "yes")
        assert len(applied) == 1


def test_address_rechecked_before_write(sandbox):
    make, requests, applied = sandbox
    with make() as client:
        cid = start(client)
        send(client, cid, "Address is wrong. 4 Pine St, near Mall, PIN 123456")
        assert requests[-1].url.path.endswith("123456")
        send(client, cid, "yes")
        assert not applied
        send(client, cid, "411001")
        send(client, cid, "yes")
        assert len(applied) == 1
        assert requests[-3].url.path.endswith("/pincodes/411001")
        assert requests[-1].url.path.endswith("/address")


def test_late_stop_preserves_prior_rescue(sandbox):
    make, _, applied = sandbox
    with make() as client:
        cid = start(client)
        send(client, cid, "Switch to prepaid")
        send(client, cid, "yes")
        assert not send(client, cid, "STOP")
        assert len(applied) == 2
        assert client.get("/api/metrics", auth=AUTH).json()["rescued"] == 1


def test_takeover_cannot_reuse_stale_confirmation(sandbox):
    make, _, applied = sandbox
    with make() as client:
        cid = start(client)
        path = f"/api/conversations/{cid}/takeover"
        send(client, cid, "Please return my order")
        client.post(path, auth=AUTH)
        send(client, cid, "Actually I want the order")
        client.post(path, auth=AUTH, json={"action": "resume"})
        send(client, cid, "yes")
        assert not applied


def test_resume_restarts_idle_window_without_another_reminder(sandbox):
    make, _, _ = sandbox
    with make() as client:
        cid = start(client)
        desk = client.app.state.desk
        c = desk.store.chats[cid]
        client.portal.call(desk.tick, 0)
        client.portal.call(desk.tick, 0)
        assert c.takeover and c.reminders == 1
        c.messages[-1].at = "2020-01-01T00:00:00+00:00"
        path = f"/api/conversations/{cid}/takeover"
        client.post(path, auth=AUTH, json={"action": "resume"}).raise_for_status()
        client.portal.call(desk.tick, 1800)
        assert not c.takeover
        client.portal.call(desk.tick, 0)
        assert c.takeover and len(c.messages) == 2


def test_expired_date_requires_new_consent(sandbox):
    make, _, applied = sandbox
    with make() as client:
        cid = start(client)
        send(client, cid, "Deliver tomorrow morning")
        c = client.app.state.desk.store.chats[cid]
        c.pending.date = "2020-01-01"
        assert send(client, cid, "yes")
        assert c.phase == "collecting" and c.pending.date is None
        assert not applied


async def test_poll_checks_consent_before_first_contact_and_retries_unknown():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from dellivery_ndr.main import ingest_new
    from dellivery_ndr.service import Desk
    from dellivery_ndr.store import Store
    from dellivery_ndr.types import NdrEvent

    async def feed(api_key):
        for awb in ("unknown", "blocked"):
            yield NdrEvent(awb, awb)

    check = AsyncMock(side_effect=[ValueError(), SimpleNamespace(opted_out=True),
                                   SimpleNamespace(opted_out=False)])
    desk = Desk(Store(":memory:"), SimpleNamespace(iter_ndr=feed, get_shipment=check))
    await ingest_new(desk, "tenant")
    blocked, = desk.store.chats.values()
    assert blocked.phase == "opted_out" and not blocked.messages
    await ingest_new(desk, "tenant")
    assert check.await_count == 3 and sum(bool(c.messages) for c in desk.store.chats.values()) == 1
    desk.store.db.close()
