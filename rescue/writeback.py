"""Write-back through an outbox: a fix is saved here first, then sent to the TMS.

Guarantees (each covered by a test):
- At most one row per NDR + action (DB constraint), so we never queue a second re-attempt.
- The idempotency key is derived from the payload and reused on every retry.
- If the TMS loses the reply, we read the shipment and mark the row "verified" when our
  change is there. If it is not there, the row stays pending and is retried later.
- A payload may only be replaced after the TMS clearly rejected it (status "failed").
"""
from django.db import transaction

from .models import TmsWrite, record
from .tms import TmsError, TmsUnavailable, idempotency_key

DONE = (TmsWrite.Status.SUCCEEDED, TmsWrite.Status.VERIFIED)


def queue_write(ndr, action, payload):
    """Create (or return) the outbox row for this NDR + action."""
    key = idempotency_key(ndr.account_id, ndr.awb, action, payload)
    with transaction.atomic():
        row, created = TmsWrite.objects.select_for_update().get_or_create(
            ndr=ndr, action=action, defaults={"payload": payload, "idempotency_key": key})
        if not created and row.status == TmsWrite.Status.FAILED and row.payload != payload:
            # The TMS rejected the old payload (4xx), so nothing was booked: safe to replace.
            row.payload, row.idempotency_key = payload, key
            row.status, row.last_error = TmsWrite.Status.PENDING, ""
            row.save()
            created = True
    if created:
        record(ndr, "outcome_queued", action=action, payload=payload)
    return row


def matches(action, payload, shipment):
    """Does the TMS shipment already show our change? Used when a reply was lost."""
    if action == "reattempt":
        return shipment.get("next_attempt") == {"date": payload["date"], "slot": payload["slot"]}
    if action == "address":
        addr = shipment.get("address") or {}
        return addr.get("pincode") == payload["pincode"] and addr.get("line1") == payload["line1"]
    if action == "payment_mode":
        # The sandbox reports "PREPAID_PENDING" until the customer pays the link.
        return str(shipment.get("payment_mode", "")).lower().startswith(payload["mode"])
    if action == "rto":
        return "RTO" in str(shipment.get("status", "")).upper()
    if action == "opt_out":
        return shipment.get("opted_out") is True
    return False


def send_write(row, client):
    """Send one outbox row. Safe to call again and again: done rows are never resent."""
    # ponytail: the row lock is held during the HTTP call so only one worker sends a row;
    # fine at pilot volume. At scale: mark "sending" + lease, release the lock before the call.
    with transaction.atomic():
        row = TmsWrite.objects.select_for_update().select_related("ndr").get(pk=row.pk)
        if row.status in DONE or row.status == TmsWrite.Status.FAILED:
            return row
        ndr = row.ndr
        row.tries += 1
        try:
            client.write(ndr.awb, row.action, row.payload, row.idempotency_key)
            row.status, row.last_error = TmsWrite.Status.SUCCEEDED, ""
            record(ndr, "tms_write_succeeded", action=row.action, tries=row.tries)
        except TmsError as e:
            row.status, row.last_error = TmsWrite.Status.FAILED, f"{e.code}: {e.message}"
            record(ndr, "tms_write_rejected", action=row.action, code=e.code, message=e.message)
        except TmsUnavailable as e:
            row.last_error = str(e)
            try:
                landed = matches(row.action, row.payload, client.shipment(ndr.awb))
            except (TmsError, TmsUnavailable):
                landed = False
            if landed:
                row.status = TmsWrite.Status.VERIFIED
                record(ndr, "tms_write_verified", action=row.action, tries=row.tries)
            else:
                record(ndr, "tms_write_retry_later", action=row.action, tries=row.tries, error=str(e))
        row.save()
    return row
