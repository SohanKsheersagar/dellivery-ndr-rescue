"""Localized customer-facing copy, ordered English, Hinglish, Hindi and Tamil."""
from ..types import Language

LANGS = (Language.EN, Language.HINGLISH, Language.HI, Language.TA)
GREETING = ("Hi! ", "Hi! ", "नमस्ते! ", "வணக்கம்! ")
OPENING_INTRO = (
    "I'm Dellivery’s virtual assistant. We couldn't deliver your parcel. ",
    "Main Dellivery ki virtual assistant hoon. Aapka parcel deliver nahi ho paaya. ",
    "मैं Dellivery की वर्चुअल असिस्टेंट हूँ। आपका पार्सल नहीं पहुँच पाया। ",
    "நான் Dellivery-யின் டெலிவரி உதவியாளர். உங்கள் டெலிவரி நிறைவடையவில்லை. ",
)
WARM = {
    "opening": ("Hi there! ", "Namaste! ", "नमस्ते! ", "வணக்கம்! "),
    "reminder": ("Hello again! ", "Phir se namaste! ", "फिर से नमस्ते! ", "மீண்டும் வணக்கம்! "),
}
COPY = {
    "CUSTOMER_NOT_REACHABLE": (
        "I can help arrange another delivery. When would be a good time to try again?",
        "Kya main dobara delivery ke liye aapka pasandida time le sakti hoon?",
        "हम आपका पार्सल दोबारा कब ला सकते हैं?",
        "மீண்டும் டெலிவரி செய்ய உதவ முடியும். பார்சலை எப்போது கொண்டு வரலாம்?",
    ),
    "FUTURE_DELIVERY_REQUESTED": (
        "I can help reschedule it. What day and time work for you?",
        "Dobara delivery ke liye kaunsa din aur time aapko theek lagega?",
        "हम फिर से कोशिश कर सकते हैं। कौन सा दिन और समय ठीक रहेगा?",
        "டெலிவரி நேரத்தை மாற்ற உதவ முடியும். உங்களுக்கு எந்த நாள், எந்த நேரம் வசதியாக இருக்கும்?",
    ),
    "ADDRESS_ISSUE": (
        "I can help update the address. Could you send the house number, street, nearby landmark and 6-digit PIN?",
        "Main pata update karne mein madad kar sakta hoon. Ghar ka number, gali, paas ka landmark aur 6-digit PIN bhej sakte hain?",
        "मैं पता बदलने में मदद कर सकता हूँ। क्या आप मकान नंबर, गली, पास की निशानी और 6 अंकों का पिनकोड भेज सकते हैं?",
        "முகவரியை மாற்ற உதவ முடியும். வீட்டு எண், தெரு, அருகிலுள்ள அடையாளம், 6 இலக்க பின்கோடு ஆகியவற்றை அனுப்ப முடியுமா?",
    ),
    "CUSTOMER_REFUSED": (
        "I can help with the next step. Would you like us to try again or send the parcel back?",
        "Main aage ki madad kar sakta hoon. Parcel dobara bhejein ya wapas kar dein?",
        "मैं आगे की कार्रवाई में मदद कर सकता हूँ। पार्सल दोबारा लाएँ या वापस भेजें?",
        "அடுத்து என்ன செய்வது என்பதில் உதவ முடியும். பார்சலை மீண்டும் கொண்டு வரவா, திருப்பி அனுப்பவா?",
    ),
    "COD_NOT_READY": (
        "I can help with payment or delivery. Would you prefer to pay online or try delivery later?",
        "Main payment ya delivery mein madad kar sakta hoon. Online payment karna chahenge ya baad mein delivery chahiye?",
        "मैं भुगतान या डिलीवरी में मदद कर सकता हूँ। आप ऑनलाइन भुगतान करना चाहेंगे या बाद में डिलीवरी लेना चाहेंगे?",
        "பணம் செலுத்தவோ டெலிவரி நேரத்தை மாற்றவோ உதவ முடியும். ஆன்லைனில் செலுத்த விரும்புகிறீர்களா அல்லது பிறகு கொண்டு வரவா?",
    ),
    "clarify": (
        "I can help with this delivery. Would you like another attempt, an address change, online payment or a return?",
        "Delivery mein kya madad chahiye? Dobara bhejein, pata badlein, online payment karein ya wapas bhejein?",
        "इस डिलीवरी में क्या मदद चाहिए? फिर से लाएँ, पता बदलें, ऑनलाइन भुगतान करें या वापस भेजें?",
        "இந்த டெலிவரிக்கு உதவ முடியும். மீண்டும் அனுப்பவா, முகவரியை மாற்றவா, ஆன்லைனில் செலுத்தவா அல்லது திருப்பி அனுப்பவா?",
    ),
    "out_of_scope": (
        "Sorry, I can't help with that. I can only help with your Dellivery parcel: reschedule, address update, prepaid, or return.",
        "Maaf kijiye, main ismein madad nahi kar sakta. Main sirf aapke Dellivery parcel mein madad kar sakta hoon: reschedule, address update, prepaid, ya return.",
        "माफ़ कीजिए, मैं इसमें मदद नहीं कर सकता। मैं केवल आपके Dellivery पार्सल में मदद कर सकता हूँ: रीशेड्यूल, पता बदलना, ऑनलाइन भुगतान, या वापसी।",
        "மன்னிக்கவும், என்னால் இதில் உதவ முடியாது. உங்கள் Dellivery பார்சல் தொடர்பாக மட்டுமே உதவ முடியும்: தேதி மாற்றம், முகவரி மாற்றம், ஆன்லைன் கட்டணம், அல்லது திருப்பி அனுப்புதல்.",
    ),
    "change_what": (
        "Okay, I haven't made that change. What would you like instead — reschedule, address update, online payment, or return?",
        "Theek hai, woh change nahi kiya. Iske bajaye kya karein — reschedule, address update, online payment, ya return?",
        "ठीक है, मैंने वह बदलाव नहीं किया। इसके बजाय क्या करें — रीशेड्यूल, पता बदलना, ऑनलाइन भुगतान, या वापसी?",
        "சரி, அந்த மாற்றத்தைச் செய்யவில்லை. வேறு என்ன செய்யலாம் — தேதி மாற்றம், முகவரி மாற்றம், ஆன்லைன் கட்டணம், அல்லது திருப்பி அனுப்புதல்?",
    ),
    "repeat_help": (
        "I want to make sure I help properly. Would you like to reschedule, update the address, pay online, or return this parcel?",
        "Main sahi madad karna chahta hoon. Kya aap reschedule, address update, online payment, ya return chahte hain?",
        "मैं सही मदद करना चाहता हूँ। क्या आप रीशेड्यूल, पता बदलना, ऑनलाइन भुगतान, या वापसी चाहते हैं?",
        "சரியாக உதவ விரும்புகிறேன். தேதி மாற்றம், முகவரி மாற்றம், ஆன்லைன் கட்டணம், அல்லது திருப்பி அனுப்புதல் — எது வேண்டும்?",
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
    "city": (
        "Which city is this address in?",
        "Yeh address kis shahar mein hai?",
        "यह पता किस शहर में है?",
        "இந்த முகவரி எந்த நகரத்தில் உள்ளது?",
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
