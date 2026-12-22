from unittest.mock import AsyncMock

import pytest

from dellivery_ndr import brands
from dellivery_ndr.main import STATIC
from dellivery_ndr.service import Desk
from dellivery_ndr.store import Store
from dellivery_ndr.types import Customer, Language, NdrEvent
from dellivery_ndr.voice import voice_reminder


@pytest.mark.parametrize("language", list(Language))
async def test_only_one_unanswered_voice_reminder(language):
    desk = Desk(Store(":memory:"), AsyncMock())
    c = await desk.start(NdrEvent("demo", "TEST", customer=Customer(preferred_language=language)), "k")
    assert not voice_reminder(c, False)
    await desk.tick(0)
    call = voice_reminder(c, False)
    assert call["language"] == language and call["text"] == c.messages[-1].text
    audio = STATIC / call["audio_url"].split("/")[-1]
    assert audio.read_bytes().startswith(b"RIFF") and audio.stat().st_size > 10000
    assert not voice_reminder(c, True)
    await desk.tick(0)
    assert c.takeover and not voice_reminder(c, False) and len(c.messages) == 2
    desk.store.db.close()


async def test_warm_reminder_uses_exact_text_without_standard_recording(monkeypatch):
    monkeypatch.setitem(brands._POLICIES, "warm", brands.BrandPolicy(tone="warm"))
    desk = Desk(Store(":memory:"), AsyncMock())
    c = await desk.start(NdrEvent("demo", "TEST", brand="warm"), "k")
    await desk.tick(0)
    call = voice_reminder(c, False)
    assert call["text"] == c.messages[-1].text
    assert call["text"].startswith("Hello again!")
    assert "audio_url" not in call
    desk.store.db.close()
