import json

import httpx
import pytest

from dellivery_ndr.eval.bedrock import Bedrock, MAX_REQUESTS, MAX_TOKENS, RESERVE


async def test_cache_and_spend_cap(tmp_path):
    def respond(request):
        assert request.url.host == "bedrock-mantle.ap-south-1.api.aws"
        assert json.loads(request.content)["max_tokens"] == MAX_TOKENS
        result = dict(language="en", intent="redirect", day_offset=None, slot=None)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps(result)}}],
            "usage": {"prompt_tokens": 210, "completion_tokens": 20},
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        agent = Bedrock(client, tmp_path)
        first = await agent.run("test input", timeout=1)
        resumed = Bedrock(client, tmp_path)
        assert (await resumed.run("test input", timeout=1)).output == first.output
        assert resumed.state["attempts"] == 1 and resumed.state["input"] == 210
        assert "test input" not in (tmp_path / "usage.json").read_text()
        assert RESERVE * MAX_REQUESTS < 8
        resumed.state["attempts"] = MAX_REQUESTS
        with pytest.raises(RuntimeError, match="budget"):
            await resumed.run("new input", timeout=1)


async def test_live_limit_survives_restart_and_cache_hit(monkeypatch):
    import sqlite3
    from dellivery_ndr.agent import bedrock

    monkeypatch.setattr(bedrock, "LIVE_LIMIT", 1)
    db = sqlite3.connect(":memory:")
    data = {"choices": [{"message": {"tool_calls": [{"function": {
        "name": "switch_to_prepaid", "arguments": '{"language":"en"}'}}]}}],
        "usage": {"prompt_tokens": 210, "completion_tokens": 20}}
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=data))
    async with httpx.AsyncClient(transport=transport) as client:
        agent = bedrock.LiveBedrock(client, db)
        await agent.run("masked", timeout=1)
        resumed = bedrock.LiveBedrock(client, db)
        assert (await resumed.run("masked", timeout=1)).output.intent == "prepaid"
        with pytest.raises(bedrock.AgentRunError, match="limit"):
            await resumed.run("another", timeout=1)
        assert resumed.usage() == dict(
            attempts=1, cache_hits=1, failed_attempts=0, limit=1, reported_tokens=230
        )
        assert resumed.estimated_usd() == pytest.approx((210 * 0.18 + 20 * 1.41) / 1e6)
        assert "masked" not in "".join(db.iterdump())
    db.close()


@pytest.mark.parametrize("status", [200, 403, 429, 503])
async def test_live_failure_hands_off_without_write(status):
    from unittest.mock import AsyncMock
    from dellivery_ndr.agent.bedrock import LiveBedrock
    from dellivery_ndr.service import Desk
    from dellivery_ndr.store import Store
    from dellivery_ndr.types import NdrEvent

    store = Store(":memory:")
    transport = httpx.MockTransport(lambda _: httpx.Response(status, text="private"))
    async with httpx.AsyncClient(transport=transport) as client:
        agent = LiveBedrock(client, store.db)
        desk = Desk(store, AsyncMock(), agent=agent)
        c = await desk.start(NdrEvent("1234", "TEST"), "key")
        await desk.receive(c, "Can I pay online?")
        assert c.takeover and not desk.tms.method_calls
        assert "private" not in str(c.timeline)
        assert agent.usage()["attempts"] == 1
        assert agent.estimated_usd() is None
    store.db.close()


def test_metrics_show_inference_only_until_all_in_cost_is_set(tmp_path):
    from fastapi.testclient import TestClient
    from dellivery_ndr.config import Config, AgentConfig, TmsConfig
    from dellivery_ndr.main import create_app
    from dellivery_ndr.types import Conversation, Message, Outcome, OutcomeAction

    for cost, expected in [(0, 0.004158), (2.5, 5.0)]:
        cfg = Config(agent=AgentConfig(bedrock_token="unused"), database=":memory:",
                     tms=TmsConfig(default_key=""), contact_cost=cost, usd_inr=90, ops_password="demo")
        with TestClient(create_app(cfg)) as client:
            store = client.app.state.desk.store
            client.portal.call(store.db.execute, "INSERT INTO bedrock_calls(tokens,output_tokens) VALUES(120,20)")
            for i in range(2):
                c = Conversation(str(i), str(i), messages=[Message("agent", "Hello", "now")])
                if i:
                    c.outcome = Outcome(OutcomeAction.REATTEMPT)
                client.portal.call(store.save, c)
            data = client.get("/api/metrics", auth=("desk", "demo")).json()
            assert data["cost_per_rescue"] == pytest.approx(expected)
            assert bool(data.get("inference_only")) == (not cost)
