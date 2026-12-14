"""Pipe into the running proxy's python; output explicitly excludes secrets."""
import json
import config

names = "CAPTCHA_ALWAYS RATE_LIMIT CAPTCHA SCORING BLOCK CHECKOUT_GUARD RATE MIN_RATE BURST RL_ADAPTIVE EVIDENCE_RUN_ID RL_IDLE_TTL RL_MAX_KEYS".split()
print(json.dumps({name: getattr(config, name) for name in names}, indent=2))
