"""Live check against the TMS sandbox: reads, pincode, and an idempotent write.

    docker compose run --rm api python manage.py tms_check --pages 2

Creates one fresh test NDR in the sandbox, books its re-attempt TWICE through the outbox,
and confirms the TMS shows exactly ONE booking.
"""
from datetime import timedelta
from itertools import islice

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from rescue.ingest import upsert_ndr
from rescue.models import TmsAccount
from rescue.tms import TmsClient
from rescue.writeback import queue_write, send_write


def next_delivery_day():
    day = timezone.localdate() + timedelta(days=1)
    while day.weekday() in settings.NO_DELIVERY_WEEKDAYS:
        day += timedelta(days=1)
    return day.isoformat()


class Command(BaseCommand):
    help = "Check the TMS client against the live sandbox."

    def add_arguments(self, parser):
        parser.add_argument("--pages", type=int, default=2)

    def handle(self, *args, pages, **opts):
        if not settings.TMS_DEV_API_KEY:
            raise CommandError("Set TMS_DEV_API_KEY in .env first.")
        account, _ = TmsAccount.objects.get_or_create(api_key=settings.TMS_DEV_API_KEY)
        tms = TmsClient(settings.TMS_DEV_API_KEY)

        ndrs = list(islice(tms.iter_open_ndrs(), pages * 50))
        self.stdout.write(f"1. read {len(ndrs)} open NDRs over {pages} page(s)")
        self.stdout.write(f"2. pincode 400013 -> {tms.pincode('400013')}, 41102 -> {tms.pincode('41102')}")

        created = tms.request("POST", "/v1/sandbox/ndr", body={
            "reason_code": "CUSTOMER_NOT_REACHABLE", "language": "en", "customer_name": "Check Run"})
        awb = created.get("awb") or created.get("data", {}).get("awb")
        ndr, _ = upsert_ndr(account, tms.get_ndr(awb))
        self.stdout.write(f"3. fresh sandbox NDR {ndr.ndr_id} / {awb}")

        payload = {"date": next_delivery_day(), "slot": "morning", "note": "ndr-saathi tms_check"}
        first = send_write(queue_write(ndr, "reattempt", payload), tms)
        again = send_write(queue_write(ndr, "reattempt", payload), tms)  # must not book twice
        bookings = [e for e in tms.shipment(awb)["timeline"] if e["event"] == "REATTEMPT_SCHEDULED"]
        self.stdout.write(f"4. write: {first.status} (tries {first.tries}); again: {again.status}; "
                          f"TMS shows {len(bookings)} booking(s)")
        if len(bookings) != 1:
            raise CommandError("Expected exactly 1 booking in the TMS timeline.")
        self.stdout.write(self.style.SUCCESS("TMS CHECK PASSED"))
