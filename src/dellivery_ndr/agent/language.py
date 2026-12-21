"""Local character n-gram classifier for Roman Hindi and English chat."""
from collections import Counter
from math import hypot
import re
import unicodedata

from ..types import Language

# Synthetic chat samples keep customer data out of the model.
_EN = """
Could you bring my parcel tomorrow morning? I am away from home today.
I did not place this order and I would like to return it. Please cancel.
The delivery driver missed my building. My address is incorrect.
I forgot to include the house number. Here is the full address.
Can I pay online instead of cash? Send me the payment link please.
Please try again in the afternoon or come back on Friday evening.
Yes that's right. No thanks. I do want it. Sorry I couldn't answer your call.
Why are you calling me again? This is a waste of time. What is the price?
"""
_HINGLISH = """
Bhai mera parcel kab aayega? Aaj main bahar hoon kal ghar pe milunga.
Mujhe ye nahi chahiye maine kuch bhi order nahin kiya tha wapas kar do.
Aap delivery wale ko bol dena ki sahi pata yahan hai. Address galat likha hai.
Mere ghar ka darwaza band tha phir se aana. Haan ji bilkul theek hai.
Abhi paise nahi hain kya mai UPI se bhej sakta hu? Link bhej dena.
Kal subah jaldi aa jana ya parso dopahar ko. Shaam mein bhi chalega.
Tum kyun itni baar pooch rahe ho? Mat karo yaar. Ye kya ho raha hai?
Thoda kam karoge toh le sakta hu. Agar mil gaya toh rakh lunga. Ji haan mujhe lena hai. Thik hai bhaiya.
"""


def profile(text: str) -> dict[str, float]:
    normalized = unicodedata.normalize("NFKD", text.casefold())
    words = re.findall("[a-z\u0900-\u097f\u0b80-\u0bff]+", normalized)
    counts = Counter(
        word[i:i + n]
        for word in (f" {w} " for w in words)
        for n in (2, 3, 4)
        for i in range(len(word) - n + 1)
    )
    norm = hypot(*counts.values())
    return {gram: count / norm for gram, count in counts.items()}


_PROFILES = {Language.EN: profile(_EN), Language.HINGLISH: profile(_HINGLISH)}


def detect_language(text: str, preferred: str | None = None) -> Language:
    """Use script for native text and cosine similarity for Latin text."""
    for char in text:
        if char.isalpha():
            if "\u0900" <= char <= "\u097f":
                return Language.HI
            if "\u0b80" <= char <= "\u0bff":
                return Language.TA

    # Street names can overwhelm a short correction before an address.
    if any(c.isdigit() for c in text):
        intro = text.partition(".")[0]
        if sum(c.isalpha() for c in intro) >= 8:
            text = intro
    sample = profile(text)
    scores = {
        lang: sum(weight * model.get(gram, 0) for gram, weight in sample.items())
        for lang, model in _PROFILES.items()
    }
    if max(scores.values()) < 0.06 or abs(scores[Language.EN] - scores[Language.HINGLISH]) < 0.025:
        return _from_preferred(preferred)
    return max(scores, key=scores.get)


def _from_preferred(preferred: str | None) -> Language:
    if not preferred:
        return Language.EN
    value = preferred.strip().lower()
    if value in ("hi", "hin", "hindi"):
        return Language.HI
    if value in ("ta", "tam", "tamil"):
        return Language.TA
    if value in ("hinglish", "roman", "hi-latn"):
        return Language.HINGLISH
    return Language.EN


def pick_language(texts: list[str], preferred: str | None = None) -> Language:
    """Keep the last language through ambiguous replies such as a pincode."""
    language = _from_preferred(preferred)
    for text in texts:
        language = detect_language(text, language)
    return language
