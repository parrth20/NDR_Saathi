"""One rate limit shared by every worker on every machine: at most N TMS calls in any 60 s.

A Redis sorted set per API key holds the time of each call in the last 60 s (a "sliding
window"). The check-and-add runs as one Lua script, so two workers can never both take
the last slot. Reads (polling) may only use part of the budget, so writes always have room.
"""
import time
import uuid

import redis
from django.conf import settings

WINDOW_MS = 60_000

# Returns 0 if the call may go now, else how many ms to wait.
_SCRIPT = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local window = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, now - window)
if redis.call('ZCARD', KEYS[1]) < tonumber(ARGV[2]) then
  redis.call('ZADD', KEYS[1], now, ARGV[3])
  redis.call('PEXPIRE', KEYS[1], window)
  return 0
end
local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
return tonumber(oldest[2]) + window - now + 1
"""


class RateLimiter:
    def __init__(self, url=None, window_ms=WINDOW_MS):
        self.redis = redis.Redis.from_url(url or settings.REDIS_URL)
        self.script = self.redis.register_script(_SCRIPT)
        self.window_ms = window_ms

    def try_acquire(self, bucket, limit):
        """0 = go now; otherwise milliseconds to wait before trying again."""
        return int(self.script(keys=[f"tms_rate:{bucket}"], args=[self.window_ms, limit, uuid.uuid4().hex]))

    def acquire(self, bucket, limit, sleep=time.sleep):
        while (wait_ms := self.try_acquire(bucket, limit)) > 0:
            sleep(wait_ms / 1000)
