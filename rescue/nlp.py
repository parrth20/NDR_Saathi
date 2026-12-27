"""Rule-based understanding of customer messages (free, instant, no data leaves the server).

Covers the 4 pilot languages: English, Hinglish (Roman script), Hindi (Devanagari), Tamil.
The LLM (llm.py) is only asked when these rules cannot decide the intent.
Word lists live here so ops can extend them without touching the agent logic.
"""
import re
from dataclasses import dataclass, field

from django.conf import settings

MAX_CHARS = 1000  # longer messages are cut: protects the LLM bill and the parser

TAMIL = re.compile(r"[஀-௿]")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
HINGLISH_WORDS = {
    "hai", "nahi", "nahin", "haan", "han", "kal", "parso", "parson", "subah", "shaam", "sham",
    "dopahar", "ghar", "tha", "thi", "karo", "bhej", "bhejo", "bhaiya", "chahiye", "mein", "ke",
    "paas", "pass", "galat", "sahi", "theek", "thik", "kya", "toh", "lunga", "hoon", "kiya",
    "maine", "abhi", "karta", "aaj", "baar", "kyun", "pagal", "bekaar", "dimaag", "mat", "khao",
    "jeeta", "kaun", "aap", "wapas", "kab", "jao", "aana", "phir", "pehle", "sakta", "aao",
    "ho", "log", "tum", "bhi", "kar", "ka", "ki", "pe", "dunga", "dungi", "doonga", "karunga",
    "karungi", "denge", "lenge", "rakhna", "bolo", "bata", "batao", "chalega", "nhi",
}


def detect_language(text, current=None):
    """en | hinglish | hi | ta, or None when the text gives no signal (e.g. just 'STOP').

    `current` is the chat's language: a Hinglish chat stays Hinglish while the customer
    uses any Hinglish word ("online pay kar dunga"), so replies don't flip to English.
    """
    if TAMIL.search(text):
        return "ta"
    if DEVANAGARI.search(text):
        return "hi"
    words = re.findall(r"[a-z]+", text.lower())
    hits = sum(w in HINGLISH_WORDS for w in words)
    if hits >= 2 or (hits and current == "hinglish"):
        return "hinglish"
    return "en" if len(words) >= 3 else None  # "Yes, correct" alone does not switch language


def _has(text, words):
    low = text.lower()
    return any((re.search(rf"\b{re.escape(w)}\b", low) if w.isascii() else w in text) for w in words)


# ---- vocab (add words here; order matters where noted) ----
DAY_WORDS = [  # checked in this order: "day after tomorrow" before "tomorrow"
    (2, ["day after tomorrow", "parso", "parson", "परसों", "நாளை மறுநாள்"]),
    (1, ["tomorrow", "kal", "कल", "நாளை"]),
    (0, ["today", "aaj", "आज", "இன்று", "இன்றைக்கு"]),
]
WEEKDAYS = [
    ["monday", "somvar", "सोमवार", "திங்கள்"], ["tuesday", "mangalvar", "मंगलवार", "செவ்வாய்"],
    ["wednesday", "budhvar", "बुधवार", "புதன்"], ["thursday", "guruvar", "गुरुवार", "வியாழன்"],
    ["friday", "shukravar", "शुक्रवार", "வெள்ளி"], ["saturday", "shanivar", "शनिवार", "சனி"],
    ["sunday", "ravivar", "रविवार", "ஞாயிறு"],
]
SLOT_WORDS = {
    "morning": ["morning", "subah", "सुबह", "காலை"],
    "afternoon": ["afternoon", "noon", "dopahar", "दोपहर", "மதியம்"],
    "evening": ["evening", "shaam", "sham", "raat", "night", "शाम", "रात", "மாலை", "இரவு"],
}
YES = ["yes", "yeah", "yep", "correct", "right", "ok", "okay", "sure", "confirm", "haan", "han",
       "ha", "ji", "sahi", "theek", "thik", "हाँ", "हां", "सही", "ठीक", "ஆம்", "சரி", "ஆமாம்"]
# Any negation counts as "no", even next to a yes-word: "that is not correct" must never
# confirm a booking. The agent only writes when yes is found and no is not.
NO = ["no", "not", "nope", "don't", "dont", "isn't", "wrong", "incorrect", "nahi", "nahin", "nhi",
      "mat", "galat", "नहीं", "गलत", "இல்லை", "தவறு", "வேண்டாம்"]
# (Not "ना"/"मत": Hindi matches by substring, and they sit inside common words like "भेजना".)
PREPAID = ["online", "upi", "gpay", "paytm", "phonepe", "card", "prepaid", "pay now", "payment link",
           "ऑनलाइन", "भुगतान", "ஆன்லைன", "செலுத்த"]
NOT_ORDERED = ["never ordered", "not ordered", "didn't order", "did not order", "order hi nahi",
               "order nahi kiya", "maine order nahi", "ऑर्डर नहीं", "नहीं किया", "ஆர்டர் செய்யவில்லை"]
DONT_WANT = ["cancel", "return", "send it back", "take it back", "don't want", "do not want", "nahi chahiye",
             "wapas", "वापस", "नहीं चाहिए", "रद्द", "வேண்டாம்", "ரத்து", "திருப்பி"]
MONEY_ASK = ["discount", "refund", "% off", "cashback", "chhoot", "chhut", "छूट", "रिफंड",
             "தள்ளுபடி", "பணம் திரும்ப"]
ABUSE = ["idiot", "idiots", "useless", "stupid", "nonsense", "shut up", "bloody", "go to hell", "worst", "pagal", "bekaar",
         "bakwas", "dimaag mat", "बेकार", "पागल", "बकवास", "परेशान मत", "பயனற்ற", "தொல்லை", "முட்டாள்"]
DELIVER_VERBS = ["deliver", "send", "come", "bhej", "aa jao", "aa jaana", "aana", "le aao", "भेज",
                 "आ जाइए", "आइए", "வாருங்கள்", "அனுப்புங்கள்", "கொண்டு வா"]
STOP_MESSAGES = {"stop", "unsubscribe", "please stop", "stop all"}
STOP_PHRASES = ["unsubscribe", "bhejna band", "message band", "messages band", "msg band",
                "मत भेजो", "भेजना बंद", "मैसेज बंद", "அனுப்ப வேண்டாம்", "நிறுத்துங்கள்"]

PIN_LABEL = r"(?:pin\s*code|pincode|pin|पिनकोड|पिन|பின்கோடு|பின்)"
LANDMARK_PATTERNS = [
    re.compile(r"\bnear\s+([^,।.\n]+)", re.I),
    re.compile(r"\blandmark\s*[:\-]?\s*([^,।.\n]+)", re.I),
    re.compile(r"([^,।.\n]+?)\s+(?:ke paas|ke pass|के पास|அருகில்|அருகே)", re.I),
]
INTRO = re.compile(r"^\s*(?:it is|it's|full address|new address|correct address|my address is|"
                   r"address is|address|पता|முகவரி)\s*[:\-]?\s*", re.I)


@dataclass
class Parsed:
    text: str
    language: str | None = None
    stop: bool = False
    yes: bool = False
    no: bool = False
    day_offset: int | None = None
    slot: str | None = None
    pincode: str | None = None
    line1: str | None = None
    landmark: str | None = None
    intents: set = field(default_factory=set)

    @property
    def rule_intent(self):
        """One clear intent, or 'unclear' (then the LLM is asked)."""
        order = ["opt_out", "abusive", "wants_discount", "not_ordered", "give_address", "pay_online",
                 "reschedule", "dont_want"]
        found = [i for i in order if i in self.intents]
        return found[0] if found else "unclear"


def parse_day_offset(text, today):
    for offset, words in DAY_WORDS:
        if _has(text, words):
            return offset
    for weekday, words in enumerate(WEEKDAYS):
        if _has(text, words):
            return (weekday - today.weekday()) % 7 or 7
    m = re.search(r"\b(?:in|after)\s+(\d)\s+days?\b|\b(\d)\s+din\s+(?:baad|bad)\b", text.lower())
    return int(m.group(1) or m.group(2)) if m else None


NEGATED_BEFORE = re.compile(r"(?:\bnot|\bno|\bnahi|नहीं)\s+$", re.I)  # right before, no comma
NEGATED_AFTER = re.compile(r"^\s*(?:nahi|nahin|नहीं|வேண்டாம்|இல்லை)", re.I)


def parse_slot(text):
    """The last slot the customer asked for, skipping negated ones:
    "tomorrow, not morning, evening please" -> evening."""
    low = text.lower()
    found = []  # (position, slot)
    for slot, words in SLOT_WORDS.items():
        if slot not in settings.DELIVERY_SLOTS:
            continue
        for w in words:
            pattern = rf"\b{re.escape(w)}\b" if w.isascii() else re.escape(w)
            for m in re.finditer(pattern, low):
                negated = NEGATED_BEFORE.search(low[:m.start()]) or NEGATED_AFTER.search(low[m.end():])
                if not negated:
                    found.append((m.start(), slot))
    return max(found)[1] if found else None


def parse_address(text):
    """(line1, landmark, pincode) from free text; any part may be None."""
    pin = re.search(PIN_LABEL + r"\s*[:\-]?\s*(\d{3,8})", text, re.I)
    pincode = pin.group(1) if pin else None
    if not pincode:
        bare = re.findall(r"(?<![\d-])\d{5,7}(?![\d-])", text)
        pincode = bare[-1] if bare else None

    landmark = None
    for pattern in LANDMARK_PATTERNS:
        m = pattern.search(text)
        if m:
            landmark = m.group(1).strip(" ,")
            break

    line1 = None
    sentences = [s for s in re.split(r"(?<=[.।])\s+|\n", text) if s.strip()]
    for sentence in sentences:
        if not (pincode and pincode in sentence) and not (landmark and landmark in sentence):
            continue
        parts = []
        for seg in sentence.strip(" .।").split(","):
            seg = seg.strip()
            if not seg or (landmark and landmark in seg) or (pincode and pincode in seg):
                continue
            parts.append(INTRO.sub("", seg).strip())
        parts = [p for p in parts if p]
        if parts and (len(parts) >= 2 or re.search(r"\d", parts[0])):
            line1 = ", ".join(parts)
        break
    return line1, landmark, pincode


def parse(text, today, language_hint=None):
    text = (text or "")[:MAX_CHARS]
    p = Parsed(text=text, language=detect_language(text, language_hint) or language_hint)
    norm = re.sub(r"[^\w\s]", "", text.lower()).strip()
    words = norm.split()
    # Legal rule: STOP must always work, so we read it generously ("stop", "STOP please",
    # "stop bhejna band karo"). A short message that starts with "stop" counts.
    p.stop = (norm in STOP_MESSAGES or (words[:1] == ["stop"] and len(words) <= 6)
              or _has(text, STOP_PHRASES))
    if p.stop:
        p.intents.add("opt_out")
        return p
    p.yes, p.no = _has(text, YES), _has(text, NO)
    p.day_offset, p.slot = parse_day_offset(text, today), parse_slot(text)
    p.line1, p.landmark, p.pincode = parse_address(text)

    if _has(text, ABUSE):
        p.intents.add("abusive")
    if _has(text, MONEY_ASK):
        p.intents.add("wants_discount")
    if _has(text, NOT_ORDERED):
        p.intents.add("not_ordered")
    if p.line1 or p.landmark:
        p.intents.add("give_address")
    if _has(text, PREPAID):
        p.intents.add("pay_online")
    if p.slot or (p.day_offset is not None and _has(text, DELIVER_VERBS)):
        p.intents.add("reschedule")
    if _has(text, DONT_WANT):
        p.intents.add("dont_want")
    return p
