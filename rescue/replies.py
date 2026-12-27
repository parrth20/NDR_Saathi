"""Every message the agent can send, in English, Hinglish, Hindi (Devanagari) and Tamil.

The LLM never writes customer-facing text: replies only come from here. So no reply can
promise a refund, discount or free delivery (brand rule) or be steered by prompt injection.
To add a language: add one entry per key below.
"""
from django.conf import settings

SLOTS = {
    "en": {"morning": "morning (9 am-12 pm)", "afternoon": "afternoon (12-4 pm)", "evening": "evening (4-8 pm)"},
    "hinglish": {"morning": "subah (9-12)", "afternoon": "dopahar (12-4)", "evening": "shaam (4-8)"},
    "hi": {"morning": "सुबह (9-12)", "afternoon": "दोपहर (12-4)", "evening": "शाम (4-8)"},
    "ta": {"morning": "காலை (9-12)", "afternoon": "மதியம் (12-4)", "evening": "மாலை (4-8)"},
}
WEEKDAY_NAMES = {
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "hinglish": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    "ta": ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"],
}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

T = {
    # ---- openers, one per failure reason ----
    "open_CUSTOMER_NOT_REACHABLE": {
        "en": "Hi {name}, this is Dellivery about your {brand} order. Our courier couldn't reach you today. When should we deliver? Tell us the day (today to {max_days} days ahead) and time: morning, afternoon or evening.",
        "hinglish": "Namaste {name} ji, Dellivery se baat kar rahe hain, aapke {brand} order ke baare mein. Aaj courier aap tak nahi pahunch paya. Kab deliver karein? Din (aaj se {max_days} din tak) aur time batayein: subah, dopahar ya shaam.",
        "hi": "नमस्ते {name} जी, Dellivery से आपके {brand} ऑर्डर के बारे में। आज हमारा कूरियर आप तक नहीं पहुँच पाया। कब डिलीवर करें? दिन (आज से {max_days} दिन तक) और समय बताइए: सुबह, दोपहर या शाम।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் பற்றி Dellivery. இன்று எங்கள் கூரியர் உங்களை தொடர்பு கொள்ள முடியவில்லை. எப்போது டெலிவரி செய்யலாம்? நாள் (இன்று முதல் {max_days} நாட்களுக்குள்) மற்றும் நேரம் சொல்லுங்கள்: காலை, மதியம் அல்லது மாலை.",
    },
    "open_FUTURE_DELIVERY_REQUESTED": {
        "en": "Hi {name}, this is Dellivery about your {brand} order. You asked us to come later. Which day (today to {max_days} days ahead) and time suits you: morning, afternoon or evening?",
        "hinglish": "Namaste {name} ji, Dellivery se, aapke {brand} order ke baare mein. Aapne baad mein aane ko kaha tha. Kaunsa din (aaj se {max_days} din tak) aur time theek rahega: subah, dopahar ya shaam?",
        "hi": "नमस्ते {name} जी, Dellivery से आपके {brand} ऑर्डर के बारे में। आपने बाद में आने को कहा था। कौन सा दिन (आज से {max_days} दिन तक) और समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் பற்றி Dellivery. பின்னர் வரச் சொன்னீர்கள். எந்த நாள் (இன்று முதல் {max_days} நாட்களுக்குள்), எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
    },
    "open_ADDRESS_ISSUE": {
        "en": "Hi {name}, this is Dellivery about your {brand} order. Our courier couldn't find your address. Please send the full address: house/flat number, area, a nearby landmark and the 6-digit pincode.",
        "hinglish": "Namaste {name} ji, Dellivery se, aapke {brand} order ke baare mein. Courier ko aapka address nahi mila. Poora address bhejiye: ghar/flat number, area, paas ka landmark aur 6 digit pincode.",
        "hi": "नमस्ते {name} जी, Dellivery से आपके {brand} ऑर्डर के बारे में। कूरियर को आपका पता नहीं मिला। कृपया पूरा पता भेजिए: मकान/फ़्लैट नंबर, इलाका, पास का लैंडमार्क और 6 अंकों का पिनकोड।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் பற்றி Dellivery. கூரியருக்கு உங்கள் முகவரி கிடைக்கவில்லை. முழு முகவரியை அனுப்புங்கள்: வீடு/பிளாட் எண், பகுதி, அருகிலுள்ள அடையாளம் மற்றும் 6 இலக்க பின்கோடு.",
    },
    "open_COD_NOT_READY": {
        "en": "Hi {name}, this is Dellivery about your {brand} order (cash on delivery, {currency} {amount}). Cash wasn't ready today. You can pay online instead (we'll send a secure link), or pick a new day and time for delivery.",
        "hinglish": "Namaste {name} ji, Dellivery se, aapke {brand} order (COD, {currency} {amount}) ke baare mein. Aaj cash ready nahi tha. Aap online pay kar sakte hain (secure link bhejenge), ya delivery ka naya din aur time bata sakte hain.",
        "hi": "नमस्ते {name} जी, Dellivery से आपके {brand} ऑर्डर (कैश ऑन डिलीवरी, {currency} {amount}) के बारे में। आज नकद तैयार नहीं था। आप ऑनलाइन भुगतान कर सकते हैं (सुरक्षित लिंक भेजेंगे), या डिलीवरी का नया दिन और समय बता सकते हैं।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் (கேஷ் ஆன் டெலிவரி, {currency} {amount}) பற்றி Dellivery. இன்று பணம் தயாராக இல்லை. ஆன்லைனில் செலுத்தலாம் (பாதுகாப்பான லிங்க் அனுப்புவோம்), அல்லது புதிய நாள் மற்றும் நேரம் சொல்லுங்கள்.",
    },
    "open_CUSTOMER_REFUSED": {
        "en": "Hi {name}, this is Dellivery about your {brand} order, which was refused at the door today. Was there a problem? If you'd still like it, tell us a day and time; if not, we can return it.",
        "hinglish": "Namaste {name} ji, Dellivery se, aapka {brand} order aaj door pe refuse hua. Koi problem thi? Agar abhi bhi chahiye to din aur time batayein, nahi to hum wapas bhej denge.",
        "hi": "नमस्ते {name} जी, Dellivery से। आपका {brand} ऑर्डर आज दरवाज़े पर लौटा दिया गया। कोई समस्या थी? अगर अब भी चाहिए तो दिन और समय बताइए, नहीं तो हम इसे वापस भेज देंगे।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் இன்று வாசலில் மறுக்கப்பட்டது, Dellivery தொடர்பு கொள்கிறது. ஏதாவது பிரச்சனையா? இன்னும் வேண்டுமென்றால் நாள், நேரம் சொல்லுங்கள்; இல்லையென்றால் திருப்பி அனுப்புவோம்.",
    },
    # ---- collecting ----
    "ask_slot": {
        "en": "Sure. What time on {date}: morning, afternoon or evening?",
        "hinglish": "Theek hai. {date} ko kis time: subah, dopahar ya shaam?",
        "hi": "ठीक है। {date} को किस समय: सुबह, दोपहर या शाम?",
        "ta": "சரி. {date} அன்று எந்த நேரம்: காலை, மதியம் அல்லது மாலை?",
    },
    "ask_day": {
        "en": "Sure. Which day should we come (today to {max_days} days ahead)?",
        "hinglish": "Theek hai. Kis din aayein (aaj se {max_days} din tak)?",
        "hi": "ठीक है। किस दिन आएँ (आज से {max_days} दिन तक)?",
        "ta": "சரி. எந்த நாள் வரலாம் (இன்று முதல் {max_days} நாட்களுக்குள்)?",
    },
    "bad_day": {
        "en": "Sorry, we can deliver only from today to {max_days} days ahead, and not on Sundays. Which other day works?",
        "hinglish": "Maaf kijiye, hum sirf aaj se {max_days} din tak deliver kar sakte hain, Sunday ko nahi. Koi aur din batayein?",
        "hi": "माफ़ कीजिए, हम सिर्फ़ आज से {max_days} दिन तक डिलीवर कर सकते हैं, रविवार को नहीं। कोई और दिन बताइए?",
        "ta": "மன்னிக்கவும், இன்று முதல் {max_days} நாட்களுக்குள் மட்டுமே டெலிவரி செய்ய முடியும், ஞாயிறு அன்று இல்லை. வேறு எந்த நாள்?",
    },
    "ask_address": {
        "en": "Please send the full address: house/flat number and area, a nearby landmark, and the 6-digit pincode.",
        "hinglish": "Poora address bhejiye: ghar/flat number aur area, paas ka landmark, aur 6 digit pincode.",
        "hi": "कृपया पूरा पता भेजिए: मकान/फ़्लैट नंबर और इलाका, पास का लैंडमार्क, और 6 अंकों का पिनकोड।",
        "ta": "முழு முகவரியை அனுப்புங்கள்: வீடு/பிளாட் எண் மற்றும் பகுதி, அருகிலுள்ள அடையாளம், 6 இலக்க பின்கோடு.",
    },
    "ask_landmark": {
        "en": "Thanks. What is a landmark near your house (a shop, temple, ATM ...)?",
        "hinglish": "Shukriya. Ghar ke paas koi landmark batayein (dukaan, mandir, ATM ...)?",
        "hi": "धन्यवाद। घर के पास कोई लैंडमार्क बताइए (दुकान, मंदिर, ATM ...)?",
        "ta": "நன்றி. உங்கள் வீட்டின் அருகில் ஒரு அடையாளம் சொல்லுங்கள் (கடை, கோயில், ATM ...)?",
    },
    "ask_pincode": {
        "en": "Thanks. What is the 6-digit pincode?",
        "hinglish": "Shukriya. 6 digit pincode kya hai?",
        "hi": "धन्यवाद। 6 अंकों का पिनकोड क्या है?",
        "ta": "நன்றி. 6 இலக்க பின்கோடு என்ன?",
    },
    "bad_pincode": {
        "en": "{pincode} doesn't look like a valid pincode. Please send the correct 6-digit pincode.",
        "hinglish": "{pincode} sahi pincode nahi lag raha. Kripya sahi 6 digit pincode bhejiye.",
        "hi": "{pincode} सही पिनकोड नहीं लगता। कृपया सही 6 अंकों का पिनकोड भेजिए।",
        "ta": "{pincode} சரியான பின்கோடு அல்ல. சரியான 6 இலக்க பின்கோடை அனுப்புங்கள்.",
    },
    "unserviceable_pincode": {
        "en": "Sorry, we don't deliver to pincode {pincode}. Could you check it, or share a nearby address we can reach?",
        "hinglish": "Maaf kijiye, pincode {pincode} par hum deliver nahi karte. Pincode check karein, ya paas ka koi address batayein?",
        "hi": "माफ़ कीजिए, पिनकोड {pincode} पर हम डिलीवर नहीं करते। पिनकोड जाँच लें, या पास का कोई पता बताएँ?",
        "ta": "மன்னிக்கவும், {pincode} பின்கோடுக்கு டெலிவரி இல்லை. சரிபார்க்கவும், அல்லது அருகிலுள்ள முகவரியைச் சொல்லுங்கள்?",
    },
    # ---- confirm back before any write ----
    "confirm_reattempt": {
        "en": "Re-attempt on {date}, {slot}. Is that correct? (yes / no)",
        "hinglish": "{date}, {slot} delivery dobara karenge. Sahi hai? (haan / nahi)",
        "hi": "{date}, {slot} दोबारा डिलीवरी करेंगे। सही है? (हाँ / नहीं)",
        "ta": "{date}, {slot} மீண்டும் டெலிவரி செய்வோம். சரியா? (ஆம் / இல்லை)",
    },
    "confirm_address": {
        "en": "New address: {line1}, near {landmark}, pincode {pincode}. Is that correct? (yes / no)",
        "hinglish": "Naya address: {line1}, {landmark} ke paas, pincode {pincode}. Sahi hai? (haan / nahi)",
        "hi": "नया पता: {line1}, {landmark} के पास, पिनकोड {pincode}। सही है? (हाँ / नहीं)",
        "ta": "புதிய முகவரி: {line1}, {landmark} அருகில், பின்கோடு {pincode}. சரியா? (ஆம் / இல்லை)",
    },
    "confirm_prepaid": {
        "en": "We'll switch your order to online payment and send you a secure payment link. Is that correct? (yes / no)",
        "hinglish": "Aapka order online payment par kar denge aur secure payment link bhejenge. Sahi hai? (haan / nahi)",
        "hi": "आपका ऑर्डर ऑनलाइन भुगतान पर कर देंगे और सुरक्षित भुगतान लिंक भेजेंगे। सही है? (हाँ / नहीं)",
        "ta": "உங்கள் ஆர்டரை ஆன்லைன் கட்டணத்திற்கு மாற்றி பாதுகாப்பான லிங்க் அனுப்புவோம். சரியா? (ஆம் / இல்லை)",
    },
    "confirm_rto": {
        "en": "Understood. We'll cancel the delivery and return the order. Is that correct? (yes / no)",
        "hinglish": "Samajh gaye. Delivery cancel karke order wapas bhej denge. Sahi hai? (haan / nahi)",
        "hi": "समझ गए। डिलीवरी रद्द करके ऑर्डर वापस भेज देंगे। सही है? (हाँ / नहीं)",
        "ta": "புரிந்தது. டெலிவரியை ரத்து செய்து ஆர்டரை திருப்பி அனுப்புவோம். சரியா? (ஆம் / இல்லை)",
    },
    "changed_mind": {
        "en": "No problem. Please tell us again what you'd like.",
        "hinglish": "Koi baat nahi. Kripya dobara batayein kya chahiye.",
        "hi": "कोई बात नहीं। कृपया फिर से बताइए क्या चाहिए।",
        "ta": "பரவாயில்லை. என்ன வேண்டும் என்று மீண்டும் சொல்லுங்கள்.",
    },
    # ---- after the write ----
    "done_reattempt": {
        "en": "Done! Your delivery is booked for {date}, {slot}. Please keep {currency} {amount} ready if paying cash.",
        "hinglish": "Ho gaya! Aapki delivery {date}, {slot} ke liye book hai. Cash dena ho to {currency} {amount} ready rakhein.",
        "hi": "हो गया! आपकी डिलीवरी {date}, {slot} के लिए बुक है। नकद देना हो तो {currency} {amount} तैयार रखें।",
        "ta": "முடிந்தது! உங்கள் டெலிவரி {date}, {slot} பதிவு செய்யப்பட்டது. பணமாக செலுத்தினால் {currency} {amount} தயாராக வைத்திருங்கள்.",
    },
    "done_address": {
        "en": "Done! Your address is updated. The courier will use it on the next attempt.",
        "hinglish": "Ho gaya! Aapka address update ho gaya. Courier agli baar isi par aayega.",
        "hi": "हो गया! आपका पता अपडेट हो गया। कूरियर अगली बार इसी पते पर आएगा।",
        "ta": "முடிந்தது! உங்கள் முகவரி புதுப்பிக்கப்பட்டது. அடுத்த முறை கூரியர் இதைப் பயன்படுத்துவார்.",
    },
    "done_payment_mode": {
        "en": "Done! Your order is now prepaid. You'll get a secure payment link from Dellivery shortly.",
        "hinglish": "Ho gaya! Order ab prepaid hai. Dellivery se jaldi secure payment link aayega.",
        "hi": "हो गया! आपका ऑर्डर अब प्रीपेड है। Dellivery से जल्द सुरक्षित भुगतान लिंक आएगा।",
        "ta": "முடிந்தது! உங்கள் ஆர்டர் இப்போது முன்பணம் செலுத்தும் முறையில் உள்ளது. விரைவில் பாதுகாப்பான கட்டண லிங்க் வரும்.",
    },
    "done_rto": {
        "en": "Done. The order will be returned. Thank you for letting us know.",
        "hinglish": "Ho gaya. Order wapas bhej diya jayega. Batane ke liye shukriya.",
        "hi": "हो गया। ऑर्डर वापस भेज दिया जाएगा। बताने के लिए धन्यवाद।",
        "ta": "முடிந்தது. ஆர்டர் திருப்பி அனுப்பப்படும். தெரிவித்ததற்கு நன்றி.",
    },
    "write_pending": {
        "en": "Got it, we're updating this now. You'll get a confirmation here shortly.",
        "hinglish": "Theek hai, abhi update kar rahe hain. Thodi der mein yahan confirmation milega.",
        "hi": "ठीक है, अभी अपडेट कर रहे हैं। थोड़ी देर में यहाँ पुष्टि मिलेगी।",
        "ta": "சரி, இப்போது புதுப்பிக்கிறோம். விரைவில் இங்கே உறுதிப்படுத்தல் வரும்.",
    },
    "write_failed": {
        "en": "Sorry, we couldn't save that right now. Our delivery team will contact you to sort it out.",
        "hinglish": "Maaf kijiye, abhi save nahi ho paya. Hamari delivery team aapse contact karegi.",
        "hi": "माफ़ कीजिए, अभी सेव नहीं हो पाया। हमारी डिलीवरी टीम आपसे संपर्क करेगी।",
        "ta": "மன்னிக்கவும், இப்போது சேமிக்க முடியவில்லை. எங்கள் டெலிவரி குழு உங்களை தொடர்பு கொள்ளும்.",
    },
    "handoff": {
        "en": "Sorry for the confusion. Someone from our delivery team will contact you about this order.",
        "hinglish": "Confusion ke liye maaf kijiye. Hamari delivery team aapse is order ke baare mein contact karegi.",
        "hi": "उलझन के लिए माफ़ कीजिए। हमारी डिलीवरी टीम इस ऑर्डर के बारे में आपसे संपर्क करेगी।",
        "ta": "குழப்பத்திற்கு மன்னிக்கவும். இந்த ஆர்டர் பற்றி எங்கள் டெலிவரி குழு உங்களை தொடர்பு கொள்ளும்.",
    },
    "slot_passed": {
        "en": "That time has already started today. Please pick a later time today, or another day.",
        "hinglish": "Aaj ka woh time shuru ho chuka hai. Aaj ka baad ka time ya koi aur din batayein.",
        "hi": "आज का वह समय शुरू हो चुका है। आज का बाद का समय या कोई और दिन बताइए।",
        "ta": "இன்றைய அந்த நேரம் ஏற்கனவே தொடங்கிவிட்டது. இன்று பின்னர் ஒரு நேரம் அல்லது வேறு நாளைச் சொல்லுங்கள்.",
    },
    "hint_cod": {
        "en": "Reply \"pay online\" for a secure payment link, or tell us a day and time for delivery.",
        "hinglish": "Payment link ke liye \"online pay\" likhiye, ya delivery ka din aur time batayein.",
        "hi": "भुगतान लिंक के लिए \"ऑनलाइन भुगतान\" लिखिए, या डिलीवरी का दिन और समय बताइए।",
        "ta": "கட்டண லிங்க் வேண்டுமென்றால் \"ஆன்லைன்\" என்று எழுதுங்கள், அல்லது டெலிவரி நாள், நேரம் சொல்லுங்கள்.",
    },
    "hint_refused": {
        "en": "Tell us a day and time if you still want it, or say \"return\" and we'll send it back.",
        "hinglish": "Abhi bhi chahiye to din aur time batayein, nahi to \"wapas\" likhiye.",
        "hi": "अब भी चाहिए तो दिन और समय बताइए, नहीं तो \"वापस\" लिखिए।",
        "ta": "இன்னும் வேண்டுமென்றால் நாள், நேரம் சொல்லுங்கள், இல்லையென்றால் \"திருப்பி\" என்று எழுதுங்கள்.",
    },
    "change_to_ops": {
        "en": "Your earlier request is already booked. To change it, someone from our delivery team will contact you.",
        "hinglish": "Aapki pichhli request book ho chuki hai. Badalne ke liye hamari delivery team aapse contact karegi.",
        "hi": "आपका पिछला अनुरोध बुक हो चुका है। बदलने के लिए हमारी डिलीवरी टीम आपसे संपर्क करेगी।",
        "ta": "உங்கள் முந்தைய கோரிக்கை ஏற்கனவே பதிவு செய்யப்பட்டது. மாற்ற, எங்கள் டெலிவரி குழு உங்களை தொடர்பு கொள்ளும்.",
    },
    # ---- guard rails ----
    "opt_out": {
        "en": "Okay, you won't get any more messages from us about this order.",
        "hinglish": "Theek hai, is order ke baare mein aapko ab koi message nahi aayega.",
        "hi": "ठीक है, इस ऑर्डर के बारे में आपको अब कोई संदेश नहीं आएगा।",
        "ta": "சரி, இந்த ஆர்டர் பற்றி இனி உங்களுக்கு செய்திகள் வராது.",
    },
    "abuse_close": {
        "en": "Sorry for the trouble. We'll stop here. If you need help with this order, you can reach {ops}.",
        "hinglish": "Pareshani ke liye maaf kijiye. Hum yahin rukte hain. Order mein madad chahiye to {ops} se baat karein.",
        "hi": "परेशानी के लिए माफ़ कीजिए। हम यहीं रुकते हैं। ऑर्डर में मदद चाहिए तो {ops} से संपर्क करें।",
        "ta": "சிரமத்திற்கு மன்னிக்கவும். இங்கே நிறுத்துகிறோம். இந்த ஆர்டருக்கு உதவி தேவைப்பட்டால் {ops} ஐ தொடர்பு கொள்ளுங்கள்.",
    },
    "redirect": {
        "en": "I can only help with your delivery. Shall we fix a new delivery day and time?",
        "hinglish": "Main sirf aapki delivery mein madad kar sakta hoon. Delivery ka naya din aur time fix karein?",
        "hi": "मैं सिर्फ़ आपकी डिलीवरी में मदद कर सकता हूँ। डिलीवरी का नया दिन और समय तय करें?",
        "ta": "உங்கள் டெலிவரியில் மட்டுமே உதவ முடியும். புதிய டெலிவரி நாள் மற்றும் நேரத்தை முடிவு செய்யலாமா?",
    },
    "no_promise": {
        "en": "Sorry, we can't offer discounts or refunds. We can deliver again at a time that suits you, or return the order. Which would you like?",
        "hinglish": "Maaf kijiye, hum discount ya refund nahi de sakte. Aapke time par dobara deliver kar sakte hain, ya order wapas bhej sakte hain. Kya karein?",
        "hi": "माफ़ कीजिए, हम छूट या रिफ़ंड नहीं दे सकते। आपके समय पर दोबारा डिलीवर कर सकते हैं, या ऑर्डर वापस भेज सकते हैं। क्या करें?",
        "ta": "மன்னிக்கவும், தள்ளுபடி அல்லது பணம் திரும்ப தர இயலாது. உங்களுக்கு வசதியான நேரத்தில் மீண்டும் டெலிவரி செய்யலாம், அல்லது ஆர்டரை திருப்பி அனுப்பலாம். எதை விரும்புகிறீர்கள்?",
    },
    "unclear": {
        "en": "Sorry, I didn't get that. {hint}",
        "hinglish": "Maaf kijiye, samajh nahi aaya. {hint}",
        "hi": "माफ़ कीजिए, समझ नहीं आया। {hint}",
        "ta": "மன்னிக்கவும், புரியவில்லை. {hint}",
    },
    "reminder": {
        "en": "Hi {name}, a quick reminder from Dellivery about your {brand} order. Reply here so we can deliver it.",
        "hinglish": "Namaste {name} ji, Dellivery se ek reminder, aapke {brand} order ke liye. Yahan reply karein taaki hum deliver kar sakein.",
        "hi": "नमस्ते {name} जी, Dellivery की ओर से आपके {brand} ऑर्डर का रिमाइंडर। यहाँ जवाब दीजिए ताकि हम डिलीवर कर सकें।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் பற்றி Dellivery நினைவூட்டல். நாங்கள் டெலிவரி செய்ய இங்கே பதில் அளியுங்கள்.",
    },
    "already_done": {
        "en": "This order is already taken care of. For anything else, please reach {ops}.",
        "hinglish": "Yeh order ho chuka hai. Kuch aur ho to {ops} se baat karein.",
        "hi": "यह ऑर्डर पहले ही निपट गया है। और कुछ हो तो {ops} से संपर्क करें।",
        "ta": "இந்த ஆர்டர் ஏற்கனவே கவனிக்கப்பட்டது. வேறு ஏதாவது இருந்தால் {ops} ஐ தொடர்பு கொள்ளுங்கள்.",
    },
}

# A short hint to repeat when the customer's reply was unclear, per failure reason.
HINT_KEY = {
    "CUSTOMER_NOT_REACHABLE": "ask_day",
    "FUTURE_DELIVERY_REQUESTED": "ask_day",
    "ADDRESS_ISSUE": "ask_address",
    "COD_NOT_READY": "hint_cod",
    "CUSTOMER_REFUSED": "hint_refused",
}


def date_text(lang, day):
    return f"{WEEKDAY_NAMES[lang][day.weekday()]} {day.day} {MONTHS[day.month - 1]}"


def render(key, lang, **values):
    lang = lang if lang in T[key] else settings.DEFAULT_LANGUAGE
    values.setdefault("max_days", settings.REATTEMPT_MAX_DAYS_AHEAD)
    values.setdefault("currency", "₹" if settings.CURRENCY == "INR" else settings.CURRENCY)
    values.setdefault("ops", settings.OPS_CONTACT)
    if "slot" in values and values["slot"] in SLOTS[lang]:
        values["slot"] = SLOTS[lang][values["slot"]]
    if "date" in values and hasattr(values["date"], "weekday"):
        values["date"] = date_text(lang, values["date"])
    return T[key][lang].format(**values)
