# RFQ Voice Agent + Sentry Agent Tracing

![Python](https://img.shields.io/badge/Python-3.12-blue) ![Sentry](https://img.shields.io/badge/Sentry-Agent%20Tracing-purple) ![Tests](https://img.shields.io/badge/tests-PASS-brightgreen) ![License](https://img.shields.io/badge/license-MIT-green)

**5,000 bath towels walked in, 8,000 gloves walked out — and nothing ever errored.** Sentry traces pinpointed the exact turn where a passing mention flipped the order. This repo reproduces that bug, the fix, and two more, with a regression test asserting both.

![Before/after field diff](before-after-field-diff.png)

![Terminal demo: before bug, after fix, tests PASS](demo.gif)

A phone inquiry agent for a small factory: callers state a product, quantity and destination country; the agent collects missing fields one at a time, reads the RFQ back for confirmation, and saves structured JSON for the sales team. Rule-based extraction is the tested path; an optional free-API LLM pass (`RFQ_LLM=1`) can enrich fields and never invents prices, certificates or terms. The telephony layer is intentionally out of scope here; `run_agent.py` drives the same `InquiryAgent.handle()` turn loop the call server calls.

## Try it in 60 seconds

```bash
git clone https://github.com/zzq854802513-sys/rfq-voice-agent-sentry
cd rfq-voice-agent-sentry
pip install -r requirements.txt
AGENT_VARIANT=before python3 run_agent.py product-flip   # bug: glove, 8,000
AGENT_VARIANT=after  python3 run_agent.py product-flip   # fixed: bath towel, 8,000
python3 test_agent.py                                    # PASS before/after
SENTRY_DSN=... AGENT_VARIANT=after python3 run_agent.py  # optional: your traces
```

## Tracing

Manual `gen_ai.*` spans via `sentry-sdk` 3.x (`telemetry.py`), because this is a hand-written harness, not a supported agent framework:

```
invoke_agent rfq-voice-agent <scenario>     gen_ai.invoke_agent
  execute_tool extract_rfq   (per turn)     gen_ai.execute_tool
  chat rfq-enrichment        (RFQ_LLM=1)    gen_ai.chat
```

Every turn span carries `rfq.field_diff` (before/after per field), the state transition, and the tool arguments/result. Structured logs mirror turn outcomes. Tracing is off unless `SENTRY_DSN` is set; the DSN is read from the environment only and never logged. No caller phone numbers are attached to spans.

![Architecture](architecture.png)

### Real Sentry waterfalls

Before trace `ddb8e8042e6c44d8bea937e2157ad7bd` (environment=before) — turn 2 diff: `product: bath towel -> glove`, quantity 5000 -> 8000.

![Sentry before trace](sentry-before-1.png)

After trace `ae9466bd1da74fc7b96aa3a0d29fbe83` (environment=after) — only quantity changes; product stays bath towel.

![Sentry after trace](sentry-after-1.png)

## Bugs the traces exposed

| Scenario | Before | After |
|---|---|---|
| product-flip | glove, 8,000 | bath towel, 8,000 |
| spoken-quantity | 100 | 100,000 (1000x under-quote prevented) |
| spec-duplication | cotton, 70x140 cm, cotton | cotton, 70x140 cm |
| happy-path | correct | correct |

1. **Product flip**: "we also sell gloves, actually 8000 pieces" turned an order for 5,000 bath towels into gloves. Fix: a known product is only replaced on an explicit "instead" correction.
2. **Spoken quantity collapse**: "one hundred thousand" parsed as 100. Fix: composite number-word parsing (100,000).
3. **Spec duplication**: a correction turn appended "cotton" again. Fix: dedupe merged specs.

4 scenarios · 3 bugs pinpointed to 1 turn each · regression asserts bug in `before`, fixed in `after`.

DEV post: https://dev.to/odjcwbqvmnsl/sentry-traces-caught-my-voice-agent-turning-bath-towels-into-gloves-1m59

`capture_envelopes.py` writes SDK envelopes to files for relay through a credential surrogate instead of a direct DSN connection.
