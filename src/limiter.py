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
