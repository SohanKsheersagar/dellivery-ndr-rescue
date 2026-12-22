"""Customer-facing copy, ordered English, Hinglish, Hindi and Tamil."""
from ..brands import policy_for
from ..types import Conversation, Language, ReasonCode
from .offers import restricted_offer

_LANGS = (Language.EN, Language.HINGLISH, Language.HI, Language.TA)
_COPY = {
    "CUSTOMER_NOT_REACHABLE": (
        "Dellivery couldn't reach you with your parcel. When can we try again?",
        "Dellivery se aapka parcel deliver nahi ho paya. Dobara kab aayein?",
        "Dellivery से आपका संपर्क नहीं हो पाया। पार्सल फिर कब लाएँ?",
        "Dellivery உங்களைத் தொடர்புகொள்ள முடியவில்லை. பார்சலை மீண்டும் எப்போது கொண்டு வரலாம்?",
    ),
    "FUTURE_DELIVERY_REQUESTED": (
        "Dellivery here. You asked for a later delivery. Which day and time work?",
        "Dellivery se message hai. Aapne baad mein delivery maangi thi. Kaunsa din aur time theek hai?",
        "आपने Dellivery से बाद में डिलीवरी माँगी थी। कौन सा दिन और समय ठीक रहेगा?",
        "Dellivery பார்சலைப் பிறகு கொண்டு வரச் சொன்னீர்கள். எந்த நாள், எந்த நேரம் வசதியாக இருக்கும்?",
    ),
    "ADDRESS_ISSUE": (
        "Dellivery couldn't find your address. Please send your house number, street, nearby landmark and 6-digit PIN.",
        "Dellivery ko pata nahi mila. Ghar ka number, gali, paas ka landmark aur 6-digit PIN bhejiye.",
        "Dellivery को पता नहीं मिला। मकान नंबर, गली, पास की निशानी और 6 अंकों का पिनकोड भेजें।",
        "Dellivery உங்கள் முகவரியைக் கண்டுபிடிக்க முடியவில்லை. வீட்டு எண், தெரு, அருகிலுள்ள அடையாளம், 6 இலக்க பின்கோடு அனுப்பவும்.",
    ),
    "CUSTOMER_REFUSED": (
        "Dellivery here. Our courier recorded a refusal. Do you want another delivery attempt or a return to the sender?",
        "Dellivery ko bataya gaya ki aapne parcel nahi liya. Dobara bhejein ya wapas karein?",
        "Dellivery को बताया गया कि आपने पार्सल नहीं लिया। दोबारा लाएँ या वापस भेजें?",
        "Dellivery பார்சலை நீங்கள் ஏற்கவில்லை எனப் பதிவாகியுள்ளது. மீண்டும் கொண்டு வரவா, திருப்பி அனுப்பவா?",
    ),
    "COD_NOT_READY": (
        "Dellivery couldn't collect cash for your parcel. Would you prefer to pay online or try delivery later?",
        "Dellivery ko cash nahi mil paya. Online pay karenge ya baad mein delivery chahiye?",
        "Dellivery को नकद भुगतान नहीं मिल पाया। ऑनलाइन भुगतान करेंगे या बाद में डिलीवरी चाहेंगे?",
        "Dellivery பணத்தைப் பெற முடியவில்லை. ஆன்லைனில் செலுத்த விரும்புகிறீர்களா அல்லது பிறகு கொண்டு வரவா?",
    ),
    "clarify": (
        "I can help with this delivery. Would you like another attempt, an address change, online payment or a return?",
        "Delivery mein kya madad chahiye? Dobara bhejein, pata badlein, online payment karein ya wapas bhejein?",
        "इस डिलीवरी में क्या मदद चाहिए? फिर से लाएँ, पता बदलें, ऑनलाइन भुगतान करें या वापस भेजें?",
        "இந்த டெலிவரிக்கு உதவ முடியும். மீண்டும் அனுப்பவா, முகவரியை மாற்றவா, ஆன்லைனில் செலுத்தவா அல்லது திருப்பி அனுப்பவா?",
    ),
    "close_politely": (
        "Sorry for the trouble. I'll close this chat. You can contact Dellivery support for help.",
        "Takleef ke liye maaf kijiye. Chat yahin band karte hain. Madad ke liye Dellivery support se baat kar sakte hain.",
        "असुविधा के लिए खेद है। बातचीत यहीं समाप्त करते हैं। मदद के लिए Dellivery सहायता टीम से संपर्क करें।",
        "சிரமத்திற்கு மன்னிக்கவும். உரையாடலை இத்துடன் முடிக்கிறேன். உதவிக்கு Dellivery குழுவைத் தொடர்புகொள்ளலாம்.",
    ),
    "no_promise": (
        "I can't change the charges or arrange a refund. Would you prefer another delivery attempt or a return?",
        "Charges badalna ya refund dena mere haath mein nahi hai. Dobara delivery chahiye ya wapas bhejein?",
        "मैं शुल्क नहीं बदल सकता या पैसे वापस नहीं दे सकता। दोबारा डिलीवरी चाहिए या वापस भेजें?",
        "கட்டணத்தை மாற்றவோ பணத்தைத் திருப்பித் தரவோ என்னால் முடியாது. மீண்டும் கொண்டு வரவா அல்லது திருப்பி அனுப்பவா?",
    ),
    "day": (
        "Please choose a day from today through the next three days, excluding Sunday.",
        "Aaj se agle 3 din tak ka din chuniye, Sunday ko chhodkar.",
        "आज से अगले तीन दिन तक कोई दिन चुनें। रविवार को डिलीवरी नहीं होती।",
        "இன்று முதல் அடுத்த மூன்று நாட்களுக்குள் ஞாயிறு தவிர ஒரு நாளைத் தேர்வு செய்யவும்.",
    ),
    "slot": (
        "Which time works, morning, afternoon or evening?",
        "Subah, dopahar ya shaam?",
        "सुबह, दोपहर या शाम?",
        "காலை, மதியம் அல்லது மாலை?",
    ),
    "morning": ("morning", "subah", "सुबह", "காலை"),
    "afternoon": ("afternoon", "dopahar", "दोपहर", "மதியம்"),
    "evening": ("evening", "shaam", "शाम", "மாலை"),
    "street": (
        "Please send the house or flat number and street.",
        "Ghar ya flat number aur gali bhejiye.",
        "मकान या फ्लैट नंबर और गली का नाम भेजें।",
        "வீட்டு எண், தெரு பெயர் அனுப்பவும்.",
    ),
    "landmark": (
        "What's a nearby landmark?",
        "Paas mein kaunsa landmark hai?",
        "पास की कोई निशानी बताएँ।",
        "அருகிலுள்ள அடையாளம் என்ன?",
    ),
    "invalid_pin": (
        "Please send a valid 6-digit PIN for an area we serve.",
        "Service area ka sahi 6-digit PIN bhejiye.",
        "हमारे सेवा क्षेत्र का सही 6 अंकों का पिनकोड भेजें।",
        "எங்கள் சேவைப் பகுதியின் சரியான 6 இலக்க பின்கோடை அனுப்பவும்.",
    ),
    "confirm_reattempt": (
        "Try delivery again on {date}, {slot}? Reply yes to confirm.",
        "{date} ko {slot} delivery dobara karein? Confirm karne ke liye haan likhiye.",
        "{date} को {slot} फिर से डिलीवरी करें? पुष्टि के लिए हाँ लिखें।",
        "{date} அன்று {slot} மீண்டும் கொண்டு வரவா? உறுதிப்படுத்த ஆம் எனப் பதிலளிக்கவும்.",
    ),
    "confirm_address_update": (
        "Update the address to {address}? Reply yes to confirm.",
        "Pata {address} kar dein? Confirm karne ke liye haan likhiye.",
        "पता बदलकर {address} कर दें? पुष्टि के लिए हाँ लिखें।",
        "முகவரியை {address} என மாற்றவா? உறுதிப்படுத்த ஆம் எனப் பதிலளிக்கவும்.",
    ),
    "confirm_prepaid": (
        "Switch from cash to prepaid and request a payment link? Reply yes to confirm.",
        "Cash ki jagah prepaid karein aur payment link mangayein? Haan likh kar confirm karein.",
        "नकद की जगह ऑनलाइन भुगतान का लिंक मँगाएँ? पुष्टि के लिए हाँ लिखें।",
        "பணத்துக்குப் பதிலாக ஆன்லைன் கட்டண இணைப்பைக் கோரவா? உறுதிப்படுத்த ஆம் எனப் பதிலளிக்கவும்.",
    ),
    "confirm_rto": (
        "Return this parcel to the sender? Reply yes to confirm.",
        "Parcel wapas bhej dein? Haan likh kar confirm karein.",
        "पार्सल वापस भेज दें? पुष्टि के लिए हाँ लिखें।",
        "பார்சலைத் திருப்பி அனுப்பவா? உறுதிப்படுத்த ஆம் எனப் பதிலளிக்கவும்.",
    ),
    "reminder": (
        "A quick reminder about your Dellivery parcel. Please reply to the message above.",
        "Dellivery ke parcel ki yaad dila rahe hain. Upar wale message ka jawab dijiye.",
        "आपके Dellivery पार्सल का अनुस्मारक। कृपया ऊपर के संदेश का जवाब दें।",
        "உங்கள் Dellivery பார்சல் குறித்த நினைவூட்டல். மேலுள்ள செய்திக்குப் பதிலளிக்கவும்.",
    ),
    "handoff": (
        "The Dellivery team will take it from here.",
        "Ab Dellivery team aapki madad karegi.",
        "अब Dellivery टीम आपकी मदद करेगी।",
        "இனி Dellivery குழு உதவும்.",
    ),
    "reattempt": (
        "Your next delivery attempt is scheduled. Thank you!",
        "Agli delivery ka time book ho gaya. Shukriya!",
        "अगली डिलीवरी का समय तय हो गया है। धन्यवाद!",
        "அடுத்த டெலிவரி நேரம் பதிவு செய்யப்பட்டது. நன்றி!",
    ),
    "address_update": (
        "Your delivery address has been updated. Thank you!",
        "Delivery ka pata badal diya gaya hai. Shukriya!",
        "डिलीवरी का पता बदल दिया गया है। धन्यवाद!",
        "டெலிவரி முகவரி மாற்றப்பட்டது. நன்றி!",
    ),
    "prepaid": (
        "Switched to prepaid. Dellivery will send the payment link.",
        "Prepaid ho gaya hai. Payment link Dellivery se aayega.",
        "ऑनलाइन भुगतान चुना गया है। Dellivery आपको भुगतान लिंक भेजेगा।",
        "ஆன்லைன் கட்டணம் தேர்ந்தெடுக்கப்பட்டது. Dellivery கட்டண இணைப்பை அனுப்பும்.",
    ),
    "rto": (
        "The return to the sender is confirmed. Thank you for letting us know.",
        "Parcel wapas bhejna confirm ho gaya hai. Batane ke liye shukriya.",
        "पार्सल वापस भेजने की पुष्टि हो गई है। बताने के लिए धन्यवाद।",
        "பார்சலைத் திருப்பி அனுப்புவது உறுதி செய்யப்பட்டது. தெரிவித்ததற்கு நன்றி.",
    ),
    "opt_out": (
        "You have opted out of messages.",
        "Aapke messages band kar diye gaye hain.",
        "आपके संदेश बंद कर दिए गए हैं।",
        "உங்களுக்குச் செய்திகள் அனுப்புவது நிறுத்தப்பட்டது.",
    ),
    "error": (
        "I couldn't verify the change. The Dellivery team will check it.",
        "Badlaav confirm nahi ho paya. Dellivery team check karegi.",
        "बदलाव की पुष्टि नहीं हो पाई। Dellivery टीम जाँच करेगी।",
        "மாற்றத்தை உறுதிப்படுத்த முடியவில்லை. Dellivery குழு சரிபார்க்கும்.",
    ),
}


_WARM = {
    "opening": ("Hi there! ", "Namaste! ", "नमस्ते! ", "வணக்கம்! "),
    "reminder": ("Hello again! ", "Phir se namaste! ", "फिर से नमस्ते! ", "மீண்டும் வணக்கம்! "),
}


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
    tone_key = "opening" if isinstance(key, ReasonCode) else key
    if policy.tone == "warm" and tone_key in _WARM:
        return _WARM[tone_key][index] + text
    return text
