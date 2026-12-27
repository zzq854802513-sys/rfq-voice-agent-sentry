# RFQ Voice Agent + Sentry Agent Tracing

A phone inquiry agent for a small factory: callers state a product,
quantity and destination country; the agent collects missing fields one
at a time, reads the RFQ back for confirmation, and saves structured
JSON for the sales team. Rule-based extraction is the tested path; an
optional free-API LLM pass (`RFQ_LLM=1`) can enrich fields and never
invents prices, certificates or terms.

## Tracing

Manual `gen_ai.*` spans via `sentry-sdk` 3.x (`telemetry.py`), because
this is a hand-written harness, not a supported agent framework:

```
invoke_agent rfq-voice-agent <scenario>     gen_ai.invoke_agent
  execute_tool extract_rfq   (per turn)     gen_ai.execute_tool
  chat rfq-enrichment        (RFQ_LLM=1)    gen_ai.chat
```

Every turn span carries `rfq.field_diff` (before/after per field), the
state transition, and the tool arguments/result. Structured logs mirror
turn outcomes. Tracing is off unless `SENTRY_DSN` is set; the DSN is
read from the environment only and never logged. No caller phone
numbers are attached to spans.

## Run

```bash
pip install -r requirements.txt
python3 run_agent.py                       # local, no DSN
AGENT_VARIANT=before python3 run_agent.py  # reproduce the three bugs
SENTRY_DSN=... AGENT_VARIANT=after python3 run_agent.py
python3 test_agent.py                      # before/after regression check
```

`capture_envelopes.py` writes SDK envelopes to files for relay through
a credential surrogate instead of a direct DSN connection.

## Bugs the traces exposed

1. **Product flip**: "we also sell gloves, actually 8000 pieces" turned
   an order for 5,000 bath towels into gloves. The turn span's field
   diff showed `product: bath towel -> glove` on a passing mention.
   Fix: a known product is only replaced on an explicit "instead"
   correction.
2. **Spoken quantity collapse**: "one hundred thousand" parsed as 100.
   Fix: composite number-word parsing (100,000).
3. **Spec duplication**: a correction turn appended "cotton" again.
   Fix: dedupe merged specs.
