"""Dellivery TMS client. Every call to the TMS goes through here.

- Rate limit: shared across all workers (see ratelimit.py); reads get only part of the budget.
- Retries: 429 (waits Retry-After), 5xx, timeouts and dropped connections, with exponential
  backoff + jitter. 4xx is bad input: no retry, raised as TmsError with the TMS error code.
- Writes always send an Idempotency-Key; the caller passes the SAME key on every retry, so a
  write whose reply got lost is never applied twice.
- Pagination: iter_open_ndrs() follows next_page until it is null.
"""
import hashlib
import json
import random
import time

import requests
from django.conf import settings

from .ratelimit import RateLimiter

MAX_TRIES = 6
BACKOFF_BASE_S = 0.5  # 0.5, 1, 2, 4, 8 s (+ jitter): ~16 s worst case before giving up
BACKOFF_CAP_S = 8
TIMEOUT = (5, 15)  # connect, read (seconds)
READ_SHARE = 2 / 3  # polling may use 20 of 30 calls/min; writes can always use all 30


class TmsError(Exception):
    """The TMS said no (4xx). Retrying will not help; the input must change."""

    def __init__(self, status, code, message):
        super().__init__(f"{status} {code}: {message}")
        self.status, self.code, self.message = status, code, message


class TmsUnavailable(Exception):
    """Still failing after all retries (5xx, 429 or network). The outcome is unknown for writes."""


def idempotency_key(account_id, awb, action, payload):
    """Same inputs -> same key, so a re-sent write is recognised by the TMS as a duplicate."""
    raw = f"{account_id}:{awb}:{action}:{json.dumps(payload, sort_keys=True, separators=(',', ':'))}"
    return hashlib.sha256(raw.encode()).hexdigest()


class TmsClient:
    def __init__(self, api_key, base_url=None, rate_per_min=None, session=None,
                 limiter=None, sleep=time.sleep):
        self.api_key = api_key
        self.base_url = (base_url or settings.TMS_BASE_URL).rstrip("/")
        self.rate = rate_per_min or settings.TMS_RATE_PER_MIN
        self.session = session or requests.Session()
        self.limiter = limiter or RateLimiter()
        self.sleep = sleep
        self.bucket = hashlib.sha256(api_key.encode()).hexdigest()[:16]  # key never stored in Redis

    # ---------- core ----------

    def _backoff(self, attempt):
        delay = min(BACKOFF_CAP_S, BACKOFF_BASE_S * 2 ** attempt)
        self.sleep(delay + random.uniform(0, delay / 2))

    def request(self, method, path, *, params=None, body=None, idem_key=None):
        is_write = method != "GET"
        limit = self.rate if is_write else max(1, int(self.rate * READ_SHARE))
        headers = {"Authorization": f"Bearer {self.api_key}"}
        if idem_key:
            headers["Idempotency-Key"] = idem_key
        last = "no attempt made"
        for attempt in range(MAX_TRIES):
            self.limiter.acquire(self.bucket, limit, sleep=self.sleep)
            try:
                resp = self.session.request(method, self.base_url + path, params=params, json=body,
                                            headers=headers, timeout=TIMEOUT)
            except (requests.ConnectionError, requests.Timeout) as e:
                last = f"{type(e).__name__}"
                self._backoff(attempt)
                continue
            if resp.status_code < 300:
                return resp.json() if resp.content else {}
            if resp.status_code == 429:
                last = "429 rate limited"
                retry_after = resp.headers.get("Retry-After")
                if retry_after and retry_after.replace(".", "", 1).isdigit():
                    self.sleep(float(retry_after))
                else:
                    self._backoff(attempt)
                continue
            if resp.status_code >= 500:
                last = f"{resp.status_code} server error"
                self._backoff(attempt)
                continue
            try:
                err = resp.json().get("error", {})
            except ValueError:
                err = {}
            raise TmsError(resp.status_code, err.get("code", "HTTP_%d" % resp.status_code),
                           err.get("message", resp.text[:200]))
        raise TmsUnavailable(f"{method} {path} failed {MAX_TRIES} times, last: {last}")

    # ---------- reads ----------

    def iter_open_ndrs(self, per_page=50):
        """Every open NDR, page by page (50 per page by default)."""
        page = 1
        while page:
            data = self.request("GET", "/v1/ndr", params={"status": "open", "page": page, "per_page": per_page})
            yield from data.get("data", [])
            page = data.get("next_page")

    def get_ndr(self, awb):
        rows = self.request("GET", "/v1/ndr", params={"awb": awb}).get("data", [])
        return rows[0] if rows else None

    def shipment(self, awb):
        return self.request("GET", f"/v1/shipments/{awb}")

    def pincode(self, pincode):
        """{"pincode", "valid", "serviceable"}"""
        return self.request("GET", f"/v1/pincodes/{pincode}")

    # ---------- writes (always with an Idempotency-Key) ----------

    WRITE_PATHS = {
        "reattempt": "reattempt",
        "address": "address",
        "payment_mode": "payment-mode",
        "rto": "rto",
        "opt_out": "opt-out",
    }

    def write(self, awb, action, payload, idem_key):
        return self.request("POST", f"/v1/shipments/{awb}/{self.WRITE_PATHS[action]}",
                            body=payload, idem_key=idem_key)
