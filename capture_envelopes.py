"""Capture SDK envelopes to files instead of sending (for surrogate relay)."""

import os, sys

os.environ.setdefault("SENTRY_DSN", "https://publickey@o0.ingest.sentry.io/0")

import sentry_sdk

from sentry_sdk.transport import Transport

class Capture(Transport):

    def __init__(self, options=None): self.envelopes=[]

    def capture_envelope(self, envelope): self.envelopes.append(envelope)

cap = Capture(); orig = sentry_sdk.init

sentry_sdk.init = lambda **kw: orig(transport=cap, **kw)

import run_agent

run_agent.main()

os.makedirs("envelopes", exist_ok=True)

variant = os.environ.get("AGENT_VARIANT", "after")

for i, e in enumerate(cap.envelopes):

    path = f"envelopes/{variant}-{i}.envelope"

    with open(path, "wb") as f: f.write(e.serialize())

    print(path, len(e.serialize()))
