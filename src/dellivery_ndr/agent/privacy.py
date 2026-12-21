"""Only public delivery vocabulary can cross the model boundary."""
import re
import unicodedata

from .intent import _EXAMPLES
from .language import _EN, _HINGLISH
from .replies import _COPY

# Extend the public vocabulary with synthetic utterances, never customer transcripts.
_DIALOGUE = """
I won't be around until tomorrow night. Could somebody else accept it on my behalf?
My mother father wife brother sister will be there but they don't have change with them.
Is there any other way to settle up digitally before the courier arrives?
Can we move it to the day after tomorrow instead? Not before noon. After lunch is better.
No one ordered anything here. Don't return it yet. Keep my order. Actually please wait, I changed my mind.
I would rather speak with a human operator. Why did the driver leave without calling?
I was travelling yesterday. Missed your call. Please ring again next week or next month.
Monday Tuesday Wednesday Thursday Friday Saturday Sunday. Tonight, later, this weekend.
The pin code is wrong. Free shipping, discount, cashback, refund, coupon, price.
Do you know who won the cricket match? Weather news. Stop wasting my time you idiots.
Bhai kal office hai mummy ghar pe hongi lekin unke paas cash nahi hoga kuch aur option hai
kya kar sakte ho karna hain hoga bhejo bhejdo dena parso subah shaam dopahar aa jaana
agar possible hai toh theek hai mera phone nahi laga paisa abhi payment kar dunga
maine order hi nahi kiya wapas le jao mujhe parcel chahiye cancel mat karo
कल परसों आज सुबह दोपहर शाम को आना आ जाइए भेज देना मेरा फोन बंद था पैसे नकद नहीं हैं
मुझे चाहिए मैंने यह ऑर्डर नहीं किया इसे वापस ले जाओ भेज दीजिए नहीं लेना रद्द करो
माफ़ कीजिए कल घर पर कोई नहीं होगा क्या ऑनलाइन पैसे दे सकता हूँ छूट चाहिए
ஆன்லைனில் பணம் செலுத்தலாமா கட்டலாமா செலுத்துகிறேன் செலுத்துவேன் செலுத்துவது எப்படி
கட்டணம் கட்ட வேண்டும் இணைப்பு அனுப்புவீர்களா முடியாதா முடியாது வேண்டாம்
இந்த ஆர்டர் சரியா? இதை ரத்து செய்யுங்கள்.
நாளை மறுநாள் இன்று காலை மதியம் மாலை வீட்டில் இல்லை வரவும் வாருங்கள் அனுப்புங்கள்
பணம் இல்லை ஆன்லைனில் செலுத்த முடியுமா இந்த ஆர்டரை நான் செய்யவில்லை வேண்டாம் திருப்பி அனுப்புங்கள்
"""


def _words(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", text.casefold()).replace("’", "'")
    return re.findall(r"[a-z'\u0900-\u0963\u0b80-\u0bf0]+", normalized)


_PUBLIC = set(_words(" ".join([_EN, _HINGLISH, _DIALOGUE] + [
    phrase for group in (*_EXAMPLES.values(), *_COPY.values()) for phrase in group
])))


def public_message(text: str) -> str:
    """Omit numbers, identifiers, punctuation and unknown words, including proper names."""
    words = _words(text)
    visible = sum(word in _PUBLIC for word in words)
    hidden = len(words) - visible
    # A lone surviving word like "today" can change an unrelated question into a booking.
    if hidden and (visible < 2 or hidden > visible):
        return ""
    return " ".join(word if word in _PUBLIC else "[redacted]" for word in words)
