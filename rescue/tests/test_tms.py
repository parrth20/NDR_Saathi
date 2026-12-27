"""TMS client + write-back against a fake, deliberately unreliable TMS (no network)."""
import uuid

import requests
from django.test import SimpleTestCase, TestCase

from rescue.models import TmsAccount, TmsWrite
from rescue.ratelimit import RateLimiter
from rescue.tms import MAX_TRIES, TmsClient, TmsError, TmsUnavailable, idempotency_key
from rescue.writeback import queue_write, send_write

from .test_models import make_ndr


class Resp:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}
        self.content = b"x" if body is not None else b""
        self.text = str(body)

    def json(self):
        return self._body


class FakeSession:
    """Plays back scripted responses (or exceptions) and records every request."""

    def __init__(self, *script):
        self.script, self.calls = list(script), []

    def request(self, method, url, params=None, json=None, headers=None, timeout=None):
        self.calls.append({"method": method, "url": url, "params": params, "json": json,
                           "headers": dict(headers or {})})
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


class NoLimit:
    def acquire(self, bucket, limit, sleep=None):
        pass


def client(*script):
    slept = []
    c = TmsClient("test-key", base_url="https://tms.test", session=FakeSession(*script),
                  limiter=NoLimit(), sleep=slept.append)
    return c, slept


class ClientTests(SimpleTestCase):
    def test_retries_500_then_succeeds_with_growing_backoff(self):
        c, slept = client(Resp(500, {}), Resp(503, {}), Resp(200, {"ok": True}))
        self.assertEqual(c.shipment("AWB1"), {"ok": True})
        self.assertEqual(len(c.session.calls), 3)
        self.assertLess(slept[0], slept[1])  # 0.5-0.75 s, then 1-1.5 s

    def test_429_waits_retry_after(self):
        c, slept = client(Resp(429, {}, {"Retry-After": "7"}), Resp(200, {"ok": True}))
        c.shipment("AWB1")
        self.assertEqual(slept, [7.0])

    def test_lost_reply_is_retried_with_the_same_idempotency_key(self):
        c, _ = client(requests.ReadTimeout(), Resp(200, {"status": "REATTEMPT_SCHEDULED"}))
        c.write("AWB1", "reattempt", {"date": "2026-12-28", "slot": "morning"}, idem_key="k-123")
        keys = [call["headers"]["Idempotency-Key"] for call in c.session.calls]
        self.assertEqual(keys, ["k-123", "k-123"])
        self.assertTrue(c.session.calls[0]["url"].endswith("/v1/shipments/AWB1/reattempt"))

    def test_4xx_is_not_retried_and_keeps_the_tms_error_code(self):
        c, _ = client(Resp(422, {"error": {"code": "BAD_DATE", "message": "date must be ..."}}))
        with self.assertRaises(TmsError) as ctx:
            c.write("AWB1", "reattempt", {"date": "2027-01-03", "slot": "morning"}, idem_key="k")
        self.assertEqual(ctx.exception.code, "BAD_DATE")
        self.assertEqual(len(c.session.calls), 1)

    def test_gives_up_after_max_tries(self):
        c, _ = client(*[Resp(500, {})] * MAX_TRIES)
        with self.assertRaises(TmsUnavailable):
            c.shipment("AWB1")
        self.assertEqual(len(c.session.calls), MAX_TRIES)

    def test_pagination_follows_next_page_until_null(self):
        c, _ = client(
            Resp(200, {"data": [{"ndr_id": "1"}, {"ndr_id": "2"}], "next_page": 2}),
            Resp(500, {}),  # a flaky page in the middle is retried, not skipped
            Resp(200, {"data": [{"ndr_id": "3"}], "next_page": None}),
        )
        self.assertEqual([n["ndr_id"] for n in c.iter_open_ndrs()], ["1", "2", "3"])
        self.assertEqual([call["params"]["page"] for call in c.session.calls], [1, 2, 2])

    def test_idempotency_key_is_stable_and_payload_sensitive(self):
        a = idempotency_key(1, "AWB1", "reattempt", {"slot": "morning", "date": "2026-12-28"})
        b = idempotency_key(1, "AWB1", "reattempt", {"date": "2026-12-28", "slot": "morning"})
        c = idempotency_key(1, "AWB1", "reattempt", {"date": "2026-12-29", "slot": "morning"})
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)


class RateLimiterTests(SimpleTestCase):
    """Uses the real Redis from docker compose."""

    def test_sliding_window_allows_limit_then_says_how_long_to_wait(self):
        limiter, bucket = RateLimiter(window_ms=60_000), f"test-{uuid.uuid4().hex}"
        self.assertEqual([limiter.try_acquire(bucket, 3) for _ in range(3)], [0, 0, 0])
        wait = limiter.try_acquire(bucket, 3)
        self.assertTrue(59_000 < wait <= 60_001, wait)

    def test_reads_use_a_smaller_share_so_writes_keep_room(self):
        limiter, bucket = RateLimiter(), f"test-{uuid.uuid4().hex}"
        for _ in range(2):
            self.assertEqual(limiter.try_acquire(bucket, 2), 0)  # reads: limit 2
        self.assertGreater(limiter.try_acquire(bucket, 2), 0)  # reads blocked
        self.assertEqual(limiter.try_acquire(bucket, 3), 0)  # a write still gets through


SHIPMENT_WITH_OUR_REATTEMPT = {"status": "REATTEMPT_SCHEDULED",
                               "next_attempt": {"date": "2026-12-28", "slot": "morning"}}
PAYLOAD = {"date": "2026-12-28", "slot": "morning", "note": "customer confirmed"}


class WritebackTests(TestCase):
    def setUp(self):
        self.ndr = make_ndr(TmsAccount.objects.create(api_key="key-1"))

    def test_success_then_resend_does_nothing(self):
        row = queue_write(self.ndr, "reattempt", PAYLOAD)
        c, _ = client(Resp(200, SHIPMENT_WITH_OUR_REATTEMPT))
        self.assertEqual(send_write(row, c).status, TmsWrite.Status.SUCCEEDED)
        send_write(row, c)  # second call: no new request
        self.assertEqual(len(c.session.calls), 1)

    def test_second_reattempt_for_same_ndr_is_not_queued(self):
        first = queue_write(self.ndr, "reattempt", PAYLOAD)
        second = queue_write(self.ndr, "reattempt", {**PAYLOAD, "slot": "evening"})
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(TmsWrite.objects.count(), 1)

    def test_lost_reply_is_verified_from_the_shipment(self):
        row = queue_write(self.ndr, "reattempt", PAYLOAD)
        c, _ = client(*[requests.ReadTimeout()] * MAX_TRIES, Resp(200, SHIPMENT_WITH_OUR_REATTEMPT))
        row = send_write(row, c)
        self.assertEqual(row.status, TmsWrite.Status.VERIFIED)
        self.assertEqual(c.session.calls[-1]["method"], "GET")  # checked, did not POST again

    def test_unknown_outcome_stays_pending_for_a_later_retry(self):
        row = queue_write(self.ndr, "reattempt", PAYLOAD)
        c, _ = client(*[Resp(500, {})] * MAX_TRIES, Resp(200, {"next_attempt": None}))
        self.assertEqual(send_write(row, c).status, TmsWrite.Status.PENDING)

    def test_rejected_payload_can_be_corrected(self):
        row = queue_write(self.ndr, "reattempt", {**PAYLOAD, "date": "2027-01-03"})
        c, _ = client(Resp(422, {"error": {"code": "BAD_DATE", "message": "too far"}}))
        self.assertEqual(send_write(row, c).status, TmsWrite.Status.FAILED)
        fixed = queue_write(self.ndr, "reattempt", PAYLOAD)
        self.assertEqual((fixed.pk, fixed.status), (row.pk, TmsWrite.Status.PENDING))
        self.assertEqual(fixed.idempotency_key, idempotency_key(self.ndr.account_id, self.ndr.awb,
                                                                "reattempt", PAYLOAD))


class MatchesTest(SimpleTestCase):
    """Shapes seen on the live sandbox, used to verify writes whose reply was lost."""

    def test_live_shapes(self):
        from rescue.writeback import matches
        self.assertTrue(matches("payment_mode", {"mode": "prepaid"}, {"payment_mode": "PREPAID_PENDING"}))
        self.assertFalse(matches("payment_mode", {"mode": "prepaid"}, {"payment_mode": "COD"}))
        self.assertTrue(matches("reattempt", {"date": "2026-12-28", "slot": "evening", "note": "x"},
                                {"next_attempt": {"date": "2026-12-28", "slot": "evening"}}))
        self.assertTrue(matches("address", {"line1": "House 14", "pincode": "411021"},
                                {"address": {"line1": "House 14", "pincode": "411021", "city": "Pune"}}))
