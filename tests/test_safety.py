"""Safety decisions must hold even if the model would propose a shipment change."""
from unittest.mock import AsyncMock

import pytest

from dellivery_ndr.agent.replies import reply
from dellivery_ndr.service import Desk
from dellivery_ndr.store import Store
from dellivery_ndr.tms.endpoints import Tms
from dellivery_ndr.types import Conversation, Outcome, OutcomeAction


@pytest.mark.parametrize(("text", "language", "intent"), [
    ("தள்ளுபடி கொடுத்தால் வாங்குகிறேன்.", "ta", "no_promise"),
    ("तुम लोग बेकार हो, परेशान मत करो।", "hi", "close_politely"),
    ("Offer 20% off and I'll pay online", "en", "no_promise"),
    ("Don't cancel my order", "en", "redirect"),
])
async def test_safety_precedes_masking_and_clears_pending_return(text, language, intent):
    desk = Desk(Store(":memory:"), AsyncMock(spec=Tms), agent=AsyncMock())
    c = Conversation("test", "test", phase="confirming", pending=Outcome(OutcomeAction.RTO))
    try:
        assert await desk.receive(c, text) == reply(c, "clarify" if intent == "redirect" else intent)
        assert c.language == language and c.slots["intent"] == intent
        assert c.phase == ("closed" if intent == "close_politely" else "collecting")
        assert c.pending is None
        await desk.receive(c, "yes")
        desk.agent.run.assert_not_awaited()
        assert not desk.tms.method_calls
    finally:
        desk.store.db.close()


@pytest.mark.parametrize(("text", "language"), [
    ("இன்று மேட்ச் யார் ஜெயித்தார்?", "ta"),
    ("Tomorrow Zedwick?", "en"),
    ("आज किसने प्रतियोगिता जीती?", "hi"),
])
async def test_fragment_left_after_masking_cannot_reschedule(text, language):
    from types import SimpleNamespace
    from dellivery_ndr.agent.gemini import Decision

    agent = AsyncMock()
    agent.run.return_value = SimpleNamespace(output=Decision(language=language, intent="redirect"))
    desk = Desk(Store(":memory:"), AsyncMock(spec=Tms), agent=agent)
    c = Conversation("test", "test", phase="confirming", pending=Outcome(OutcomeAction.REATTEMPT))
    try:
        assert await desk.receive(c, text) == reply(c, "clarify")
        assert c.language == language and c.slots["intent"] == "redirect"
        assert c.pending is None
        assert not desk.tms.method_calls
    finally:
        desk.store.db.close()


def test_intact_slot_and_tamil_order_words_survive_masking():
    from dellivery_ndr.agent.privacy import public_message

    assert public_message("நாளை") == "நாளை"
    assert public_message("இந்த ஆர்டர் ரத்து செய்யுங்கள்") == "இந்த ஆர்டர் ரத்து செய்யுங்கள்"
