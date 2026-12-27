"""Turn a shipment's timeline events into plain-English rows for the ops console.

Each row: title, detail (one short line), tone (dot colour), time. "intent" events are
folded into the customer message they belong to, as a small tag.
"""
REPLY_LABELS = {
    "unclear": "Asked again: didn't understand",
    "handoff": "Told the customer the team will call",
    "redirect": "Steered back to the delivery",
    "no_promise": "Declined a discount or refund ask",
    "abuse_close": "Closed politely after abuse",
    "opt_out": "Confirmed the opt-out",
    "reminder": "Sent the one reminder",
    "ask_day": "Asked which day", "ask_slot": "Asked what time", "bad_day": "Asked for a valid day",
    "slot_passed": "Asked for a later time today",
    "ask_address": "Asked for the full address", "ask_landmark": "Asked for a landmark",
    "ask_pincode": "Asked for the pincode", "bad_pincode": "Pincode looked wrong, asked again",
    "unserviceable_pincode": "Pincode not served, asked again",
    "changed_mind": "Customer said no, asked again",
    "write_pending": "Said the update is in progress",
    "write_failed": "Couldn't save, said the team will call",
    "already_done": "Said it's already done",
    "change_to_ops": "Customer wants a change, told them the team will call",
}
INTENT_LABELS = {
    "reschedule": "new day/time", "give_address": "address", "pay_online": "pay online",
    "not_ordered": "not ordered", "dont_want": "doesn't want it", "wants_discount": "discount ask",
    "abusive": "abusive", "off_topic": "off topic", "yes": "yes", "no": "no", "unclear": "unclear",
}
ACTION_LABELS = {"reattempt": "re-attempt", "address": "address", "payment_mode": "prepaid",
                 "rto": "return (RTO)", "opt_out": "opt-out"}


def _reply(key):
    if key.startswith("open_"):
        return "Sent the opening message"
    if key.startswith("confirm_"):
        return "Read the fix back for a yes/no"
    if key.startswith("done_"):
        return "Confirmed it's done"
    return REPLY_LABELS.get(key, key.replace("_", " "))


def _payload(action, p):
    if action == "reattempt":
        return f"{p.get('date')} · {p.get('slot')}"
    if action == "address":
        return f"{p.get('line1')} · {p.get('pincode')}"
    return ""


def describe(e):
    """(title, detail, tone) for one event. Tones: bot, customer, good, warn, bad, ops."""
    d, t = e.detail or {}, e.type
    action = ACTION_LABELS.get(d.get("action"), d.get("action", ""))
    if t == "ndr_ingested":
        return "Failed delivery received", f"{d.get('reason_code', '').replace('_', ' ').title()} · attempt {d.get('attempt_no', 1)}", "warn"
    if t == "message_in":
        return "Customer wrote", f"“{d.get('text', '')}”", "customer"
    if t == "agent_reply":
        return "Bot replied", _reply(d.get("key", "")), "bot"
    if t == "outcome_queued":
        return f"Customer confirmed: {action}", _payload(d.get("action"), d.get("payload") or {}), "good"
    if t == "tms_write_succeeded":
        return f"Saved in TMS: {action}", f"after {d.get('tries', 1)} tr{'y' if d.get('tries', 1) == 1 else 'ies'}", "good"
    if t == "tms_write_verified":
        return f"Saved in TMS: {action}", "reply was lost; checked the shipment and it's there", "good"
    if t == "tms_write_retry_later":
        return f"TMS unreachable: {action}", "will retry automatically", "warn"
    if t == "tms_write_rejected":
        return f"TMS rejected: {action}", d.get("message") or d.get("code", ""), "bad"
    if t == "pincode_rejected":
        return "Pincode rejected", d.get("reason", ""), "warn"
    if t == "handed_to_ops":
        return "Handed to ops", d.get("reason", ""), "bad"
    if t == "taken_over":
        return f"Taken over by {d.get('by')}", "bot paused", "ops"
    if t == "handed_back_to_bot":
        return f"Handed back to the bot by {d.get('by')}", "", "ops"
    if t == "resolved_by_ops":
        return f"Marked resolved by {d.get('by')}", "", "good"
    if t == "ops_message":
        return f"{d.get('by')} replied", "", "ops"
    if t == "skipped_opted_out":
        return "Not messaged", "this number opted out earlier", "bad"
    return t.replace("_", " ").capitalize(), "", "bot"


def activity(ndr):
    """Rows for the timeline, newest first."""
    rows = []
    for e in ndr.timeline.all():  # oldest first
        if e.type == "intent":
            for row in reversed(rows):
                if row["type"] == "message_in":
                    row["tag"] = INTENT_LABELS.get(e.detail.get("intent"), e.detail.get("intent"))
                    break
            continue
        title, detail, tone = describe(e)
        rows.append({"type": e.type, "title": title, "detail": detail, "tone": tone, "at": e.at, "tag": ""})
    return rows[::-1]

