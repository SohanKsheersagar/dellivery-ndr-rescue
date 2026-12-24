import pytest

from dellivery_ndr import brands
from dellivery_ndr.agent.policy import opening
from dellivery_ndr.types import Conversation, Language, OutcomeAction, ReasonCode


@pytest.mark.parametrize("reason", ReasonCode)
@pytest.mark.parametrize(("language", "greeting", "missed_delivery"), [
    (Language.EN, "Hi!", "We couldn't deliver your parcel."),
    (Language.HINGLISH, "Hi!", "Aapka parcel deliver nahi ho paaya."),
    (Language.HI, "नमस्ते!", "आपका पार्सल नहीं पहुँच पाया।"),
    (Language.TA, "வணக்கம்!", "உங்கள் டெலிவரி நிறைவடையவில்லை."),
])
def test_opening_introduces_assistant_and_asks_one_question(reason, language, greeting, missed_delivery):
    text = opening(Conversation("id", "awb", reason=reason, language=language))

    assert text.startswith(greeting + " ") and text.count(greeting) == 1
    assert text.count("Dellivery") == 1 and missed_delivery in text
    assert text.endswith("?") and text.count("?") == 1


def test_warm_opening_asks_about_allowed_actions(monkeypatch):
    monkeypatch.setitem(brands._POLICIES, "warm", brands.BrandPolicy(
        tone="warm", allowed_actions={OutcomeAction.REATTEMPT},
    ))
    c = Conversation("id", "awb", brand="warm", reason=ReasonCode.CUSTOMER_REFUSED)

    assert opening(c) == (
        "Hi there! I'm Dellivery’s virtual assistant. We couldn't deliver your parcel. "
        "Would you like help with another delivery attempt?"
    )
