"""PII guard: what is allowed to leave our servers.

Legal rule from the client: no phone numbers or addresses in third-party AI logs.
mask() replaces phone numbers, emails, the customer's name, address lines, landmarks,
pincodes and any other long number with placeholders. Only masked text is sent to the
LLM and written to logs/timeline.
"""
import re

from .nlp import parse_address

PHONE = re.compile(r"(?:\+?91[\s-]?)?(?<!\d)[6-9]\d{9}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
LONG_NUMBER = re.compile(r"\d{3,}")


def mask(text, customer_name=""):
    text = text or ""
    line1, landmark, pincode = parse_address(text)
    for value, tag in ((line1, "<ADDRESS>"), (landmark, "<LANDMARK>")):
        if value:
            text = text.replace(value, tag)
    if line1:  # the parser joins segments; mask each segment too in case spacing differs
        for seg in line1.split(", "):
            text = text.replace(seg, "<ADDRESS>")
    text = PHONE.sub("<PHONE>", text)
    text = EMAIL.sub("<EMAIL>", text)
    if pincode:
        text = text.replace(pincode, "<PIN>")
    text = LONG_NUMBER.sub("<NUM>", text)
    for part in (customer_name or "").split():
        if len(part) >= 3:
            text = re.sub(rf"\b{re.escape(part)}\b", "<NAME>", text, flags=re.I)
    return text


def mask_phone(phone):
    """For the ops console: 9167021521 -> 91******21."""
    digits = re.sub(r"\D", "", phone or "")[-10:]
    return f"{digits[:2]}******{digits[-2:]}" if len(digits) == 10 else "**********"
