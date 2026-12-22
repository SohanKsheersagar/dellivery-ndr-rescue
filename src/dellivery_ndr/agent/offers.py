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
_NO_PROMISE = (
    "I can't change the charges or arrange a refund. ", "Charges badalna ya refund dena mere haath mein nahi hai. ",
    "मैं शुल्क नहीं बदल सकता या पैसे वापस नहीं दे सकता। ", "கட்டணத்தை மாற்றவோ பணத்தைத் திருப்பித் தரவோ என்னால் முடியாது. ",
)
_COD = (
    "I can help with your cash-on-delivery parcel. ", "Main aapke cash-on-delivery parcel mein madad kar sakta hoon. ",
    "मैं आपके नकद भुगतान वाले पार्सल में मदद कर सकता हूँ। ", "பணம் செலுத்திப் பெறும் உங்கள் பார்சலில் உதவ முடியும். ",
)
_OPENING_QUESTION = (
    "Would you like help with {options}?", "Kya aapko {options} mein madad chahiye?",
    "क्या आपको {options} में मदद चाहिए?", "{options} வேண்டுமா?",
)
_OR = (" or ", " ya ", " या ", " அல்லது ")
_CHOOSE = ("Please choose", "Chuniye", "कृपया चुनें", "தேர்ந்தெடுக்கவும்")


def restricted_offer(key: str, allowed: frozenset[Action], index: int, handoff: str) -> str | None:
    if key not in _REQUIRED or _REQUIRED[key] <= allowed:
        return None
    options = [labels[index] for action, labels in _LABELS.items() if action in allowed]
    if isinstance(key, Reason):
        if not options:
            return handoff
        choices = _OR[index].join(filter(None, (", ".join(options[:-1]), options[-1])))
        lead = _COD[index] if key == Reason.COD_NOT_READY else ""
        return lead + _OPENING_QUESTION[index].format(options=choices)
    lead = _NO_PROMISE[index] if key == "no_promise" else ""
    if not options:
        return lead + handoff
    return f"{lead}{_CHOOSE[index]} — {' / '.join(options)}."
