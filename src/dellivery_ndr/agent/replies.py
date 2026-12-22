"""Select localized customer-facing copy with brand policy checks."""
from ..brands import policy_for
from ..types import Conversation, Language, ReasonCode
from .copy import COPY as _COPY, LANGS as _LANGS
from .copy_extra import GREETING, OPENING_INTRO, WARM
from .offers import restricted_offer


def standard_reminder(language: Language) -> str:
    """Return the wording used in the bundled voice recordings."""
    return _COPY["reminder"][_LANGS.index(language)]


def reply(c: Conversation, key: str) -> str:
    policy = policy_for(c.brand)
    if c.language not in policy.languages:
        c.language = policy.languages[0]
    index = _LANGS.index(c.language)
    offer = restricted_offer(key, policy.allowed_actions, index, _COPY["handoff"][index])
    text = offer or _COPY[key][index]
    if isinstance(key, ReasonCode):
        greeting = WARM["opening"] if policy.tone == "warm" else GREETING
        return greeting[index] + OPENING_INTRO[index] + text
    if policy.tone == "warm" and key in WARM:
        return WARM[key][index] + text
    return text
