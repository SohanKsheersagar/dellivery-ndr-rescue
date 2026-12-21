"""Approved alternatives when the usual message offers a disabled action."""
from ..types import OutcomeAction as Action, ReasonCode as Reason

_LABELS = {
    Action.REATTEMPT: ("another delivery attempt", "dobara delivery", "फिर से डिलीवरी", "மீண்டும் டெலிவரி"),
    Action.ADDRESS_UPDATE: ("address change", "pata badalna", "पता बदलना", "முகவரி மாற்றம்"),
    Action.PREPAID: ("online payment", "online payment", "ऑनलाइन भुगतान", "ஆன்லைன் கட்டணம்"),
    Action.RTO: ("return to sender", "parcel wapas", "पार्सल वापसी", "பார்சலைத் திருப்பி அனுப்புதல்"),
}
_REQUIRED = {
    Reason.CUSTOMER_NOT_REACHABLE: {Action.REATTEMPT},
    Reason.FUTURE_DELIVERY_REQUESTED: {Action.REATTEMPT},
    Reason.ADDRESS_ISSUE: {Action.ADDRESS_UPDATE},
    Reason.CUSTOMER_REFUSED: {Action.REATTEMPT, Action.RTO},
    Reason.COD_NOT_READY: {Action.REATTEMPT, Action.PREPAID},
    "no_promise": {Action.REATTEMPT, Action.RTO},
    "clarify": set(_LABELS),
}
_LEAD = {
    Reason.CUSTOMER_NOT_REACHABLE: (
        "Dellivery couldn't reach you.", "Dellivery aapse baat nahi kar paya.",
        "Dellivery से आपका संपर्क नहीं हो पाया।", "Dellivery உங்களைத் தொடர்புகொள்ள முடியவில்லை.",
    ),
    Reason.FUTURE_DELIVERY_REQUESTED: (
        "You asked Dellivery for a later delivery.", "Aapne Dellivery se baad mein delivery maangi thi.",
        "आपने Dellivery से बाद में डिलीवरी माँगी थी।", "Dellivery பார்சலைப் பிறகு கொண்டு வரச் சொன்னீர்கள்.",
    ),
    Reason.ADDRESS_ISSUE: (
        "Dellivery couldn't find your address.", "Dellivery ko pata nahi mila.",
        "Dellivery को पता नहीं मिला।", "Dellivery உங்கள் முகவரியைக் கண்டுபிடிக்க முடியவில்லை.",
    ),
    Reason.CUSTOMER_REFUSED: (
        "Dellivery recorded a refusal.", "Dellivery ko bataya gaya ki aapne parcel nahi liya.",
        "Dellivery को बताया गया कि आपने पार्सल नहीं लिया।", "Dellivery பார்சலை நீங்கள் ஏற்கவில்லை எனப் பதிவாகியுள்ளது.",
    ),
    Reason.COD_NOT_READY: (
        "Dellivery couldn't collect cash.", "Dellivery ko cash nahi mil paya.",
        "Dellivery को नकद भुगतान नहीं मिल पाया।", "Dellivery பணத்தைப் பெற முடியவில்லை.",
    ),
    "no_promise": (
        "I can't change the charges or arrange a refund.", "Charges badalna ya refund dena mere haath mein nahi hai.",
        "मैं शुल्क नहीं बदल सकता या पैसे वापस नहीं दे सकता।", "கட்டணத்தை மாற்றவோ பணத்தைத் திருப்பித் தரவோ என்னால் முடியாது.",
    ),
}
_CHOOSE = ("Please choose", "Chuniye", "कृपया चुनें", "தேர்ந்தெடுக்கவும்")


def restricted_offer(key: str, allowed: frozenset[Action], index: int, handoff: str) -> str | None:
    if key not in _REQUIRED or _REQUIRED[key] <= allowed:
        return None
    options = [labels[index] for action, labels in _LABELS.items() if action in allowed]
    lead = _LEAD[key][index] + " " if key in _LEAD else ""
    if not options:
        return lead + handoff
    return f"{lead}{_CHOOSE[index]} — {' / '.join(options)}."
