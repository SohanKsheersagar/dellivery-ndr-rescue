import sqlite3
from unittest.mock import AsyncMock

import httpx
import pytest

from dellivery_ndr import kajal
from dellivery_ndr.agent.policy import opening
from dellivery_ndr.types import Address, Conversation, Language, Outcome, OutcomeAction


@pytest.fixture
def polly(monkeypatch):
    monkeypatch.setenv("KAJAL_KEY", "test")
    monkeypatch.setenv("KAJAL_URL", "https://example.invalid")
    response = httpx.Response(200, content=bytes(3200), headers={"Content-Type": "audio/pcm"},
                              request=httpx.Request("POST", "https://example.invalid"))
    post = AsyncMock(return_value=response)
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    return post


@pytest.mark.parametrize("language", [Language.HI, Language.HINGLISH])
async def test_cache_survives_restart_and_guards_budget(tmp_path, polly, language, monkeypatch):
    db = sqlite3.connect(tmp_path / "private")
    c = Conversation("c", "awb", language=language)
    text = opening(c)
    audio = await kajal.synthesize(db, c, text)
    assert audio.startswith(b"RIFF")
    db.close()
    db = sqlite3.connect(tmp_path / "private")
    monkeypatch.setattr(kajal, "CHARACTER_LIMIT", len(text))
    assert await kajal.synthesize(db, c, text) == audio
    c.timeline.append({"event": "Assistant answered a question"})
    assert await kajal.synthesize(db, c, "Another answer") is None
    polly.assert_awaited_once()
    db.close()


async def test_no_address_or_transcript_to_polly(polly):
    c = Conversation("c", "awb", language=Language.HI)
    assert await kajal.synthesize(None, c, "untrusted speech") is None
    c.pending = Outcome(OutcomeAction.ADDRESS_UPDATE, address=Address("secret"))
    assert await kajal.synthesize(None, c, "Confirm secret?") is None
    polly.assert_not_awaited()
