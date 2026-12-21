import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic_ai.exceptions import ModelHTTPError

from dellivery_ndr.agent.gemini import Decision
from dellivery_ndr.eval import paced


@pytest.fixture
def pilot(tmp_path):
    path = tmp_path / "input.jsonl"
    samples = [([], {"action": "no_reply"}),
               (["parso subah", "haan"], {"action": "reattempt", "day_offset": 2, "slot": "morning"}),
               ([], {"action": "no_reply"})]
    path.write_text("\n".join(json.dumps(dict(
        conversation_id=str(i), language="hinglish", brand="Demo", city="Pune",
        reason_code="FUTURE_DELIVERY_REQUESTED", customer_turns=turns, gold=gold,
    )) for i, (turns, gold) in enumerate(samples)))
    return path


def progress(folder):
    return json.loads((folder / "progress.json").read_text())


async def test_retry_resume_and_private_output(tmp_path, pilot, monkeypatch):
    monkeypatch.setattr(paced, "INTERVAL", 0)
    agent = AsyncMock()
    result = SimpleNamespace(output=Decision(
        language="hinglish", intent="reattempt", day_offset=2, slot="morning",
    ))
    agent.run.side_effect = [ModelHTTPError(429, "model", {"error": "private body"}), result]
    await paced.run(agent, pilot, tmp_path)
    await paced.run(agent, pilot, tmp_path)
    summary = progress(tmp_path)
    assert summary["completed"] == 3 and summary["status"] == "complete"
    assert agent.run.await_count == summary["gemini_requests"] == 2
    assert summary["provider_errors"] == 1 and summary["gemini_decisions"] == 1
    raw = (tmp_path / "results.json").read_text()
    assert "private body" not in raw and "customer_turns" not in raw
    cases = json.loads(raw)["cases"]
    assert [r["row"] for r in cases] == [1, 2, 3]
    assert cases[1]["write"] == "reattempt" and cases[1]["reply_language"] == "hinglish"
    assert cases[2]["write"] is None and cases[2]["reply_language"] is None


async def test_deadline_survives_restart(tmp_path, pilot, monkeypatch):
    monkeypatch.setattr(paced, "BUDGET", 0)
    agent = AsyncMock()
    await paced.run(agent, pilot, tmp_path)
    monkeypatch.setattr(paced, "BUDGET", 36000)
    await paced.run(agent, pilot, tmp_path)
    assert progress(tmp_path)["status"] == "deadline_reached"
    agent.run.assert_not_awaited()


async def test_blocked_case_remains_pending(tmp_path, pilot):
    agent = AsyncMock()
    agent.run.side_effect = ModelHTTPError(403, "model", {})
    await paced.run(agent, pilot, tmp_path)
    assert progress(tmp_path)["completed"] == 1
    assert progress(tmp_path)["status"] == "blocked"


async def test_provider_delay_beats_jitter_and_respects_deadline(tmp_path, pilot, monkeypatch):
    monkeypatch.setattr(paced, "BUDGET", 0.15)
    agent = AsyncMock()
    agent.run.side_effect = ModelHTTPError(503, "model", headers={"Retry-After": "240"})
    await paced.run(agent, pilot, tmp_path)
    summary = progress(tmp_path)
    assert summary["status"] == "deadline_reached"
    assert summary["completed"] == 1 and summary["cases_with_provider_errors"] == 1
    state = json.loads((tmp_path / "results.json").read_text())
    assert state["next_request"] >= state["started"] + 240
    agent.run.assert_awaited_once()


def test_retry_after_dates_and_malformed_values():
    assert paced.retry_at("Thu, 01 Jan 1970 00:02:00 GMT") == 120
    assert paced.retry_at("bad value") == 0
