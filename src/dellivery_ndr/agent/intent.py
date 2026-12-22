"""Nearest-example classifier. Only the policy can authorize an action."""
import re

from .language import profile

# Short synthetic examples, split by meaning and language to keep the vectors sparse.
_EXAMPLES = {
    "reattempt": (
        "please retry delivery", "can you come back later", "reschedule my order", "reschedule",
        "phir se bhejna", "dobara aao", "दोबारा भेजें", "फिर से आइए", "மீண்டும் அனுப்பவும்",
    ),
    "address_update": (
        "change my address", "wrong house number", "update the landmark", "galat pata hai",
        "address badalna hai", "पता बदलना है", "गलत पता", "முகவரியை மாற்ற வேண்டும்",
    ),
    "prepaid": (
        "pay online", "switch to prepaid", "payment link", "send me a link", "send a UPI request",
        "paise online bhejne hain", "link bhejo", "ऑनलाइन पेमेंट", "भुगतान लिंक",
        "ஆன்லைனில் பணம் செலுத்த", "பணம் செலுத்தும் லிங்க்",
    ),
    "rto": (
        "send it back", "please cancel the order", "I refuse this parcel", "decline delivery",
        "I never placed an order", "I did not order this", "return to sender", "mujhe nahi lena", "waapas bhejo",
        "मुझे नहीं लेना है", "यह मेरा ऑर्डर नहीं है", "वापिस भेजो", "இது என் பார்சல் இல்லை",
        "திருப்பி அனுப்பவும்", "எனக்கு வேண்டாம்",
    ),
    "close_politely": (
        "you are useless", "idiot", "get lost", "go to hell", "your service is rubbish",
        "bakwas hai", "tum pagal ho", "bekaar log", "आप बेकार हैं", "बकवास बंद करो",
        "பயனற்ற சேவை", "தொல்லை தராதே", "முட்டாள்கள்",
    ),
}
_VECTORS = [(intent, profile(sample)) for intent, samples in _EXAMPLES.items() for sample in samples]


def classify(text: str) -> str:
    vector = profile(text)
    score, intent = max(
        (sum(weight * vector.get(g, 0) for g, weight in model.items()), intent)
        for intent, model in _VECTORS
    )
    return intent if score >= 0.68 else "redirect"


def is_stop(text: str) -> bool:
    return bool(re.search(
        r"(?:^|[,;.!?]\s*|^no\s+)\W*(?:please\s+)?stop\b"
        r"(?!\s+(?:(?:the|my|this)\s+)?(?:delivery|shipment|order|parcel|package|courier|wasting)\b)"
        r"|\bstop\s+(?:all\s+)?(?:delivery|shipment|order|parcel)\s+(?:messages?|alerts?|notifications?|updates?|calls?)\b"
        r"|\bstop\s+(?:texting|messaging|sending|calling|contacting)\b|\b(?:unsubscribe|opt[ -]?out)\b"
        r"|(?<!don't )(?<!not )\bstop\s*(?:please)?[.!?]*$"
        r"|message[s]? (?:bhejna )?band karo|मैसेज बंद|செய்தி அனுப்ப வேண்டாம்",
        text, re.I,
    ))


_SEVERE_ABUSE = re.compile(
    r"\b(?:fuck\w*|bastard|chutiya|madarchod|behenchod|bhosdike|harami|kutta|kamina|gandu)\b"
    r"|go to hell|चूतिया|हरामी|मादरचोद|बहनचोद|भोसड़ी|தேவடியா|புண்டை|சூத்து",
    re.I,
)
_MILD_ABUSE = re.compile(
    r"\b(?:idiots?|useless|stupid|pagal|bakwaas|bekaar|bakwas)\b"
    r"|बेकार|बकवास|पागल|முட்டாள்|பயனற்ற|தொல்லை செய்யாத",
    re.I,
)
_ACTION_CUE = re.compile(
    r"\b(?:tomorrow|today|kal|aaj|naalai|morning|afternoon|evening|subah|dopahar|shaam"
    r"|deliver|send|bhej|reschedule|address|prepaid|online|return|rto|pin(?:code)?|landmark)\b"
    r"|\b\d{1,2}\s*(?:am|pm|baje)\b",
    re.I,
)
_NEGATION_RE = re.compile(
    r"\b(?:don't|do not|dont|never) (?:cancel|return|send back|reschedule|switch|pay)"
    r"|(?:not|no|already paid|don't want) (?:prepaid|online|to pay|a return)"
    r"|cancel mat|रद्द मत|ரத்து செய்ய வேண்டாம்",
    re.I,
)
_POSITIVE_CUE = re.compile(
    r"\b(?:deliver|tomorrow|today|kal|aaj|naalai|morning|afternoon|evening|subah|dopahar|shaam"
    r"|address|prepaid|online|bhej|send|reschedule)\b|\b\d{1,2}\s*(?:am|pm|baje)\b",
    re.I,
)


def safety_intent(text: str) -> str | None:
    """Only local vetoes. None of these outcomes can authorize a write."""
    if _SEVERE_ABUSE.search(text):
        return "close_politely"
    if _MILD_ABUSE.search(text) and not _ACTION_CUE.search(text):
        return "close_politely"
    if re.search(
        r"discount|refund|cashback|free (?:delivery|shipping)|coupon|chhoot|%|छूट|मुफ़?्त"
        r"|रिफंड|पैसे वापस|தள்ளுபடி|இலவச|பணத்தைத் திருப்ப",
        text,
        re.I,
    ):
        return "no_promise"
    if _NEGATION_RE.search(text):
        remainder = _NEGATION_RE.sub(" ", text)
        return None if _POSITIVE_CUE.search(remainder) else "redirect"
    return None


def intent_for(text: str) -> str:
    prediction = classify(text)
    if prediction != "redirect":
        return prediction
    if re.search(
        r"\b(?:cancel|return|refuse|wapas|waapas|rto)\b|(?:never|not|n't|nt) (?:order|want)"
        r"|not my order|(?:did not|didn't|never) place|order (?:hi )?nahin? kiya|nahin? chahiye|नहीं चाहिए|ऑर्डर नहीं किया|रद्द|वापस"
        r"|வேண்டாம்|ரத்து|செய்யவில்லை|திருப்பி அனுப்ப",
        text,
    ):
        return "rto"
    if re.search(r"\b(?:upi|prepaid|pre-paid|online|payment link)\b|ऑनलाइन|यूपीआई|ஆன்லைன்|ஆன்லைனில்", text):
        return "prepaid"
    if re.search(r"\b(?:address|pincode|landmark|flat|house|plot|near)\b|पता|मकान|முகவரி", text):
        return "address_update"
    return "redirect"
