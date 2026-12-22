"""Resolve shipment identity against the current chat, never a model-supplied ID."""
from ..brands import policy_for
from ..store import event
from ..types import Language


def identify(c, language):
    policy = policy_for(c.brand)
    c.language = language if language in policy.languages else policy.languages[0]
    if c.phase == "confirming":
        c.phase = "collecting"
    event(c, "Parcel reference shown")
    # Never send these values to the model or include them in shared speech.
    brand = c.brand.strip() or "Dellivery"
    suffix = c.awb[-4:] if len(c.awb) > 4 else ""
    if not suffix:
        return {
            Language.EN: f"I'm helping with your {brand} parcel that couldn't be delivered.",
            Language.HINGLISH: f"Yeh aapke {brand} ke parcel ke baare mein hai. Delivery nahi ho paayi.",
            Language.HI: f"यह आपके {brand} के पार्सल के बारे में है। डिलीवरी नहीं हो पाई।",
            Language.TA: f"இது உங்களிடம் சேர்க்க முடியாத {brand} பார்சல் பற்றியது.",
        }[c.language]
    repeated = len(c.slots.get("dialogue", [])) > 1 and c.slots["dialogue"][-2]["intent"] == "identify"
    if repeated:
        return {
            Language.EN: f"Look for your {brand} order with tracking ending in {suffix}. If you don't recognize it, please don't share your address.",
            Language.HINGLISH: f"{brand} ke order mein tracking ke aakhri chaar akshar {suffix} dekhiye. Agar order yaad nahi hai, apna pata share mat kijiye.",
            Language.HI: f"{brand} के ऑर्डर में ट्रैकिंग के अंत में {suffix} देखें। ऑर्डर पहचान में नहीं आता तो पता साझा न करें।",
            Language.TA: f"{brand} ஆர்டரில் {suffix} என முடியும் எண்ணைச் சரிபாருங்கள். ஆர்டர் நினைவில் இல்லை என்றால் முகவரியைப் பகிர வேண்டாம்.",
        }[c.language]
    return {
        Language.EN: f"It's your parcel from {brand}. The tracking number ends in {suffix}.",
        Language.HINGLISH: f"Yeh {brand} ka parcel hai. Tracking number ke end mein {suffix} hai.",
        Language.HI: f"यह {brand} का पार्सल है। ट्रैकिंग नंबर के अंत में {suffix} है।",
        Language.TA: f"இது {brand} அனுப்பிய பார்சல். இதன் கண்காணிப்பு எண் {suffix} என முடிகிறது.",
    }[c.language]
