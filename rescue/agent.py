"""Transformer: turns customer messages into a confirmed fix, then writes it to the TMS.

One customer message in -> a list of reply texts out (usually one).

Flow:   opener -> collect details (day/slot, or address, ...) -> read the fix back ->
        customer says yes -> outbox write to the TMS -> "done" message.
Rules first (nlp.py, free and instant). Claude Haiku (llm.py) only when the rules can't tell.
The LLM only picks a label; all decisions, dates and replies are made here, in code.

Guard rails, checked in this order on every message:
1. Opted out / closed / taken over by ops -> the bot stays silent.
2. STOP -> opt-out written to the TMS and stored by phone hash; nothing is sent after that.
3. Abuse -> one polite closing line, then silence.
4. Discount / refund asks -> polite "no", never a promise.
"""
from datetime import date, timedelta

from django.conf import settings
from django.utils import timezone

from . import llm, nlp, replies
from .models import Conversation, Message, OptOut, TmsWrite, phone_hash, record
from .pii import mask
from .tms import TmsError, TmsUnavailable
from .writeback import DONE, queue_write, send_write

S = Conversation.State
SILENT = (S.OPTED_OUT, S.CLOSED, S.TAKEN_OVER, S.HANDED_TO_OPS)
MAX_UNCLEAR = 2  # after this many unclear replies, hand the chat to the ops desk
CHANGE_INTENTS = {"reschedule", "give_address", "pay_online", "dont_want", "not_ordered"}
WAITING_FOR = {"reattempt": "delivery day and time", "address": "full address with pincode"}


def is_opted_out(ndr):
    return OptOut.objects.filter(phone_hash=phone_hash(ndr.phone)).exists()


def _amount(value):
    return f"{value:,.0f}" if value == int(value) else f"{value:,.2f}"


def _say(conv, key, **values):
    """Render a template in the chat's language, store it, and log only the template key."""
    ndr = conv.ndr
    values.setdefault("name", (ndr.customer_name or "").split(" ")[0])
    values.setdefault("brand", ndr.brand)
    values.setdefault("amount", _amount(ndr.cod_amount))
    text = replies.render(key, conv.language, **values)
    Message.objects.create(conversation=conv, sender=Message.Sender.AGENT, text=text)
    record(ndr, "agent_reply", key=key)
    return text


def start(conv):
    """Send the opener for this NDR's failure reason (or nothing if the customer opted out)."""
    ndr = conv.ndr
    if is_opted_out(ndr):
        conv.state = S.OPTED_OUT
        conv.save()
        record(ndr, "skipped_opted_out")
        return []
    if ndr.preferred_language in settings.LANGUAGES_SUPPORTED:
        conv.language = ndr.preferred_language
    out = [_say(conv, f"open_{ndr.reason_code}")]
    conv.state = S.ASKED
    conv.last_message_at = timezone.now()
    conv.save()
    return out


def handle(conv, text, client, today=None, classify=llm.classify, client_msg_id=None, message=None):
    """Process one customer message. `client` is a TmsClient for this NDR's account.

    Pass `message` when the message row was already saved (chat API); otherwise it is created.
    """
    today = today or timezone.localdate()  # in settings.TIME_ZONE
    ndr = conv.ndr
    if message is None:
        message = Message.objects.create(conversation=conv, sender=Message.Sender.CUSTOMER,
                                         text=(text or "")[:nlp.MAX_CHARS], client_msg_id=client_msg_id)
    text = message.text
    masked = mask(text, ndr.customer_name)
    record(ndr, "message_in", text=masked)
    conv.last_message_at = timezone.now()
    try:
        replies = _decide(conv, text, masked, client, today, classify)
        message.handled_at = timezone.now()
        message.save(update_fields=["handled_at"])
        return replies
    finally:
        conv.save()


def _decide(conv, text, masked, client, today, classify):
    if conv.state in SILENT:
        return []
    p = nlp.parse(text, today, conv.language)
    if p.language in settings.LANGUAGES_SUPPORTED:
        conv.language = p.language  # reply in the language the customer writes
    if p.stop:
        return [_opt_out(conv, client)]
    if conv.state == S.RESOLVED:
        if p.rule_intent in CHANGE_INTENTS:
            # A second write for the same NDR could double-book, so a person handles changes.
            conv.state = S.HANDED_TO_OPS
            record(conv.ndr, "handed_to_ops", reason="customer wants to change a done fix")
            return [_say(conv, "change_to_ops")]
        return [_say(conv, "already_done")]
    if conv.state == S.WRITING:
        return [_say(conv, "write_pending")]

    intent = p.rule_intent
    action = conv.pending.get("action")
    if intent == "unclear" and conv.state == S.CONFIRMING:
        if p.yes and not p.no:
            return _commit(conv, client)
        if p.no:
            intent = "no"
    if intent == "unclear" and action == "address" and (p.line1 or p.landmark or p.pincode):
        intent = "give_address"  # e.g. just "800012" after we asked for the pincode
    if intent == "unclear" and action == "reattempt" and (p.day_offset is not None or p.slot):
        intent = "reschedule"  # e.g. just "parso" after we asked for the day
    if intent == "unclear":
        label = classify(conv, masked, WAITING_FOR.get(action, ""))
        if label:
            intent = label["intent"]
            p.day_offset = p.day_offset if p.day_offset is not None else label["day_offset"]
            p.slot = p.slot or label["slot"]
            if intent == "yes" and conv.state == S.CONFIRMING:
                return _commit(conv, client)
    record(conv.ndr, "intent", intent=intent)

    if intent == "abusive":
        conv.state, conv.pending = S.CLOSED, {}
        return [_say(conv, "abuse_close")]
    if intent == "wants_discount":
        return [_say(conv, "no_promise")]
    if intent == "not_ordered":
        return [_confirm(conv, "rto", {"reason": "customer says not ordered"}, "confirm_rto")]
    if intent == "dont_want":
        return [_confirm(conv, "rto", {"reason": "customer refused"}, "confirm_rto")]
    if intent == "pay_online":
        return [_confirm(conv, "payment_mode", {"mode": "prepaid"}, "confirm_prepaid")]
    if intent == "give_address":
        return [_address(conv, p, client)]
    if intent == "reschedule":
        return [_reschedule(conv, p, today)]
    if intent == "off_topic":
        return [_say(conv, "redirect")]
    if intent == "no" and conv.state == S.CONFIRMING:
        conv.state, conv.pending = S.COLLECTING, {}
        return [_say(conv, "changed_mind")]
    return [_unclear(conv)]


def _unclear(conv):
    strikes = conv.pending.get("strikes", 0) + 1
    conv.pending = {**conv.pending, "strikes": strikes}
    if strikes >= MAX_UNCLEAR:
        return _hand_off(conv, "not understood")
    hint_key = replies.HINT_KEY.get(conv.ndr.reason_code, "ask_day")
    hint = _say_text(conv, hint_key)
    return _say(conv, "unclear", hint=hint)


def _say_text(conv, key):
    """A template rendered but not sent (used inside another message)."""
    ndr = conv.ndr
    return replies.render(key, conv.language, name=(ndr.customer_name or "").split(" ")[0],
                          brand=ndr.brand, amount=_amount(ndr.cod_amount))


def _hand_off(conv, reason):
    conv.state = S.HANDED_TO_OPS
    record(conv.ndr, "handed_to_ops", reason=reason)
    return _say(conv, "handoff")


def _confirm(conv, action, payload, key, **values):
    conv.pending = {"action": action, "payload": payload}
    conv.state = S.CONFIRMING
    return _say(conv, key, **values)


def valid_day(day, today):
    offset = (day - today).days
    return (0 <= offset <= settings.REATTEMPT_MAX_DAYS_AHEAD
            and day.weekday() not in settings.NO_DELIVERY_WEEKDAYS)


def slot_passed(day, slot, now=None):
    """True when the slot is today and has already started (local time)."""
    now = now or timezone.localtime()
    return day == now.date() and now.hour >= settings.SLOT_START_HOURS.get(slot, 24)


def _reschedule(conv, p, today):
    pend = conv.pending if conv.pending.get("action") == "reattempt" else {"action": "reattempt"}
    conv.state = S.COLLECTING
    if p.day_offset is not None:
        day = today + timedelta(days=p.day_offset)
        if not valid_day(day, today):
            pend.pop("date", None)
            conv.pending = pend
            return _say(conv, "bad_day")
        pend["date"] = day.isoformat()
    if p.slot:
        pend["slot"] = p.slot
    conv.pending = pend
    if "date" not in pend:
        return _say(conv, "ask_day")
    day = date.fromisoformat(pend["date"])
    if "slot" not in pend:
        return _say(conv, "ask_slot", date=day)
    if slot_passed(day, pend["slot"]):
        pend.pop("slot")
        return _say(conv, "slot_passed")
    payload = {"date": pend["date"], "slot": pend["slot"], "note": "chosen by customer in chat"}
    return _confirm(conv, "reattempt", payload, "confirm_reattempt", date=day, slot=pend["slot"])


def _address(conv, p, client):
    pend = conv.pending if conv.pending.get("action") == "address" else {"action": "address"}
    conv.state = S.COLLECTING
    for field in ("line1", "landmark", "pincode"):
        if getattr(p, field):
            pend[field] = getattr(p, field)
    conv.pending = pend
    if not pend.get("line1"):
        return _say(conv, "ask_address")
    if not pend.get("landmark"):
        return _say(conv, "ask_landmark")
    pin = pend.get("pincode")
    if not pin:
        return _say(conv, "ask_pincode")
    if len(pin) != settings.PINCODE_DIGITS or not pin.isdigit():
        pend.pop("pincode")
        return _say(conv, "bad_pincode", pincode=pin)
    try:
        check = client.pincode(pin)
    except TmsError:
        check = {"valid": False}
    except TmsUnavailable:
        check = None  # can't check now; the TMS validates again on write (BAD_PINCODE)
    if check and not check.get("valid"):
        pend.pop("pincode")
        record(conv.ndr, "pincode_rejected", reason="invalid")
        return _say(conv, "bad_pincode", pincode=pin)
    if check and not check.get("serviceable"):
        pend.pop("pincode")
        record(conv.ndr, "pincode_rejected", reason="not serviceable")
        return _say(conv, "unserviceable_pincode", pincode=pin)
    payload = {"line1": pend["line1"], "landmark": pend["landmark"],
               "city": conv.ndr.address.get("city", ""), "pincode": pin}
    return _confirm(conv, "address", payload, "confirm_address",
                    line1=pend["line1"], landmark=pend["landmark"], pincode=pin)


def _commit(conv, client):
    """Customer said yes: write to the TMS through the outbox, then tell them the result."""
    action, payload = conv.pending["action"], conv.pending["payload"]
    conv.state = S.WRITING
    conv.save()
    row = send_write(queue_write(conv.ndr, action, payload), client)
    return after_write(conv, row)


def after_write(conv, row):
    """Tell the customer how the write went. Also called by the writer when a retry lands."""
    action, payload = row.action, row.payload
    if row.status in DONE:
        conv.state, conv.outcome_action = S.RESOLVED, action
        conv.resolved_at, conv.pending = timezone.now(), {}
        values = {}
        if action == "reattempt":
            values = {"date": date.fromisoformat(payload["date"]),
                      "slot": payload["slot"]}
        return [_say(conv, f"done_{action}", **values)]
    if row.status == TmsWrite.Status.FAILED:
        if action == "reattempt" and "BAD_DATE" in row.last_error:
            conv.state, conv.pending = S.COLLECTING, {"action": "reattempt"}
            return [_say(conv, "bad_day")]
        if action == "address" and "PINCODE" in row.last_error:
            keep = {k: v for k, v in payload.items() if k in ("line1", "landmark")}
            conv.state, conv.pending = S.COLLECTING, {"action": "address", **keep}
            return [_say(conv, "bad_pincode", pincode=payload["pincode"])]
        conv.state = S.HANDED_TO_OPS
        record(conv.ndr, "handed_to_ops", reason=f"TMS rejected {action}")
        return [_say(conv, "write_failed")]
    # TMS down and reply unknown: the row stays pending; the writer retries it (tasks.py).
    return [_say(conv, "write_pending")]


def remind_or_hand_off(conv, now):
    """Silent customer: one reminder, then the ops desk. Returns the reminder text or None."""
    if conv.reminder_sent_at is None:
        if is_opted_out(conv.ndr):
            conv.state = S.OPTED_OUT
            conv.save()
            return None
        text = _say(conv, "reminder")
        conv.reminder_sent_at = now
        conv.save()
        return text
    conv.state = S.HANDED_TO_OPS
    conv.save()
    record(conv.ndr, "handed_to_ops", reason="no reply after reminder")
    return None


def _opt_out(conv, client):
    ndr = conv.ndr
    OptOut.objects.get_or_create(phone_hash=phone_hash(ndr.phone))
    conv.state, conv.pending = S.OPTED_OUT, {}
    conv.save()
    send_write(queue_write(ndr, "opt_out", {}), client)
    return _say(conv, "opt_out")  # the last message this customer will ever get from us
