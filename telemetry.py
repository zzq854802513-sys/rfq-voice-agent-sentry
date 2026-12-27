"""Sentry Agent Tracing for a hand-written agent harness.

Manual gen_ai.* spans (no supported agent framework here):
  gen_ai.invoke_agent  one per call / scenario
    gen_ai.execute_tool  extract_rfq / llm_enrich / save_rfq, per turn
Logs mirror turn outcomes so a trace can be read without the transcript.
Tracing is OFF unless SENTRY_DSN is set; the DSN is never logged or
written into span attributes. Caller phone numbers are never attached.
"""
import os
import re

try:
    import sentry_sdk
    from sentry_sdk import logger as sentry_logger
except ImportError:  # agent still runs without the SDK installed
    sentry_sdk = None
    sentry_logger = None

ENABLED = False
_SECRET = re.compile(r"(https://[0-9a-f]+@|sk-[A-Za-z0-9_-]+|Token\s+\S+)")


def _redact(text):
    return _SECRET.sub("[redacted]", str(text))[:500]


def init_sentry():
    """Init from SENTRY_DSN env only. Returns True if tracing is live."""
    global ENABLED
    dsn = os.environ.get("SENTRY_DSN", "").strip()
    if not dsn or sentry_sdk is None:
        ENABLED = False
        return False
    sentry_sdk.init(
        dsn=dsn,
        traces_sample_rate=1.0,          # demo volume; lower in production
        # SDK 3.x: sentry_sdk.logger works with no option (enable_logs removed)
        # SDK 3.x removed send_default_pii; data_collection below limits gen_ai data
        environment=os.environ.get("AGENT_VARIANT", "after"),
        release=os.environ.get("SENTRY_RELEASE", "rfq-voice-agent@1.0.0"),
        data_collection={"gen_ai": {"inputs": True, "outputs": True}},
    )
    ENABLED = True
    return True


class _NoopSpan:
    def set_data(self, *a, **k):
        pass

    def set_attribute(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def span(op, name, **attrs):
    """Context manager for one gen_ai.* span; no-op when tracing is off."""
    if not ENABLED:
        return _NoopSpan()
    # SDK 3.x: op travels as the sentry.op attribute
    ctx = sentry_sdk.start_span(name=name, attributes={"sentry.op": op})
    return _SpanCtx(ctx, attrs)


class _SpanCtx:
    def __init__(self, ctx, attrs):
        self.ctx, self.attrs, self.span = ctx, attrs, None

    def __enter__(self):
        self.span = self.ctx.__enter__()
        for k, v in self.attrs.items():
            if v is not None:
                val = _redact(v) if isinstance(v, str) else v
                if hasattr(self.span, "set_attribute"):
                    self.span.set_attribute(k, val)
                else:
                    self.span.set_data(k, val)
        return self.span

    def __exit__(self, *exc):
        if exc[0] is not None and ENABLED:
            sentry_sdk.capture_exception(exc[1])
        return self.ctx.__exit__(*exc)


def set_conversation(conv_id):
    if ENABLED:
        try:
            sentry_sdk.ai.set_conversation_id(conv_id)
        except Exception:
            pass


def log(level, message, **attrs):
    if ENABLED and sentry_logger is not None:
        getattr(sentry_logger, level)(_redact(message), attributes={
            k: (_redact(v) if isinstance(v, str) else v)
            for k, v in attrs.items() if v is not None})


def flush(timeout=5):
    if ENABLED:
        sentry_sdk.flush(timeout=timeout)
