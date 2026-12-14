import asyncio
import time

import config


class Limiter:
    """Token bucket per session. Higher bot score = slower refill."""

    def __init__(self):
        self.tokens = {}
        self.last = {}

    async def wait(self, session, score):
        rate = max(config.RATE * (1 - score), config.MIN_RATE)
        now = time.monotonic()
        tokens = self.tokens.get(session, config.BURST)
        tokens = min(config.BURST, tokens + (now - self.last.get(session, now)) * rate)
        # take the token before sleeping so parallel requests queue behind each other
        tokens -= 1
        self.tokens[session], self.last[session] = tokens, now
        delay = -tokens / rate if tokens < 0 else 0
        if delay:
            await asyncio.sleep(delay)
        return delay

    def reset(self, session):
        self.tokens.pop(session, None)
        self.last.pop(session, None)


limiter = Limiter()


# Independent IP admission budget; legacy per-session wait/reset above are retained.
import math
import time
from collections import OrderedDict
from dataclasses import dataclass

import config


@dataclass(frozen=True)
class Decision:
    allowed: bool
    remaining: float
    rate: float
    retry_after: int = 0
    reason: str = "allowed"


class AdmissionLimiter:
    def __init__(self, rate=None, burst=None, min_rate=None,
                 adaptive=None, idle_ttl=None, max_keys=None, clock=time.monotonic):
        self.rate = config.RATE if rate is None else rate
        self.burst = config.BURST if burst is None else burst
        self.min_rate = config.MIN_RATE if min_rate is None else min_rate
        self.adaptive = config.RL_ADAPTIVE if adaptive is None else adaptive
        self.idle_ttl = config.RL_IDLE_TTL if idle_ttl is None else idle_ttl
        self.max_keys = config.RL_MAX_KEYS if max_keys is None else max_keys
        if not (math.isfinite(self.rate) and math.isfinite(self.min_rate)
                and 0 < self.min_rate <= self.rate):
            raise ValueError("Require finite 0 < MIN_RATE <= RATE")
        if not isinstance(self.burst, int) or self.burst < 1:
            raise ValueError("BURST must be a positive integer")
        if not math.isfinite(self.idle_ttl) or self.idle_ttl < self.burst / self.min_rate:
            raise ValueError("RL_IDLE_TTL must be >= BURST / MIN_RATE")
        if not isinstance(self.max_keys, int) or self.max_keys < 1:
            raise ValueError("RL_MAX_KEYS must be a positive integer")
        self.clock = clock
        self.buckets = OrderedDict()

    def check(self, key, score=0.0):
        now = self.clock()
        # Ordered by last attempt, including rejected attempts.
        while self.buckets:
            first = next(iter(self.buckets))
            if now - self.buckets[first][1] < self.idle_ttl:
                break
            self.buckets.popitem(last=False)
        risk = float(score) if self.adaptive else 0.0
        risk = max(0.0, min(1.0, risk)) if math.isfinite(risk) else 1.0
        rate = max(self.rate * (1 - risk), self.min_rate)
        previous = self.buckets.get(key)
        if previous is None:
            if len(self.buckets) >= self.max_keys:
                return Decision(False, 0.0, rate, 1, "capacity")
            tokens = float(self.burst)
        else:
            tokens, last, previous_rate = previous
            # Credit elapsed time using the previous rate, not a new risk score.
            tokens = min(float(self.burst), tokens + max(0.0, now-last) * previous_rate)
        allowed = tokens >= 1.0
        if allowed:
            tokens -= 1.0
        self.buckets[key] = (tokens, now, rate)
        self.buckets.move_to_end(key)
        retry = 0 if allowed else max(1, math.ceil((1.0-tokens) / rate))
        return Decision(allowed, tokens, rate, retry,
                        "allowed" if allowed else "exhausted")

    def reset(self, key):
        """Administrative/test helper only; CAPTCHA does not reset budgets."""
        self.buckets.pop(key, None)


ip_limiter = AdmissionLimiter()
