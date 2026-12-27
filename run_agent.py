"""Run real inquiry scenarios through the voice agent, fully traced.

Usage:
  SENTRY_DSN=... AGENT_VARIANT=before python3 run_agent.py   # bug traces
  SENTRY_DSN=... AGENT_VARIANT=after  python3 run_agent.py   # fixed traces
  python3 run_agent.py                                       # no DSN: local only

Each scenario is one gen_ai.invoke_agent trace; every caller turn gets a
gen_ai.execute_tool span for extract_rfq carrying the field diff, so a
wrong overwrite is visible in the trace without replaying the call.
Optional RFQ_LLM=1 adds a gen_ai.chat span around the free-API enrichment.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import telemetry
from agent import InquiryAgent

SCENARIOS = {
    # Passing mention of another product must not flip the order.
    "product-flip": [
        "I need 5000 bath towels for Germany",
        "we also sell gloves, actually 8000 pieces",
        "yes correct",
    ],
    # Spoken composite quantity must not collapse 100,000 -> 100.
    "spoken-quantity": [
        "one hundred thousand towels to France",
        "yes",
    ],
    # A correction turn must not duplicate already-known specs.
    "spec-duplication": [
        "5000 cotton towels 70x140 cm to Germany",
        "actually 6000 cotton towels",
        "yes",
    ],
    # Ordinary multi-turn collection, one missing field at a time.
    "happy-path": [
        "Hello, we need hotel linen",
        "twenty thousand pieces",
        "delivered to the Netherlands, port of Rotterdam",
        "yes correct",
    ],
}

TRACKED = ("product", "specs", "quantity", "quantity_unit",
           "destination_country", "destination_port")


def _set(span_obj, key, value):
    if hasattr(span_obj, "set_attribute"):
        span_obj.set_attribute(key, value)
    elif hasattr(span_obj, "set_data"):
        span_obj.set_data(key, value)


def snapshot(rfq):
    return {k: getattr(rfq, k) for k in TRACKED}


def run_scenario(name, turns):
    variant = os.environ.get("AGENT_VARIANT", "after")
    conv_id = f"{variant}-{name}-{int(time.time())}"
    telemetry.set_conversation(conv_id)
    agent = InquiryAgent(call_sid=conv_id, rfq_dir="rfqs")
    with telemetry.span("gen_ai.invoke_agent", f"invoke_agent rfq-voice-agent {name}",
                        **{"gen_ai.agent.name": "rfq-voice-agent",
                           "gen_ai.system": "rfq-voice-agent",
                           "gen_ai.conversation.id": conv_id,
                           "rfq.scenario": name, "rfq.variant": variant}) as root:
        reply = agent.greeting()
        telemetry.log("info", "call started", scenario=name, variant=variant)
        for i, utterance in enumerate(turns, 1):
            before = snapshot(agent.rfq)
            with telemetry.span(
                    "gen_ai.execute_tool", "execute_tool extract_rfq",
                    **{"gen_ai.tool.name": "extract_rfq",
                       "gen_ai.tool.call.arguments": utterance,
                       "rfq.turn": i, "rfq.state_before": agent.state}) as tool:
                reply, finished = agent.handle(utterance)
                after = snapshot(agent.rfq)
                diff = {k: [before[k], after[k]] for k in TRACKED
                        if before[k] != after[k]}
                _set(tool,"rfq.field_diff", json.dumps(diff))
                _set(tool,"rfq.state_after", agent.state)
                _set(tool,"gen_ai.tool.call.result", reply)
            telemetry.log("info", "turn handled", scenario=name, turn=i,
                          state=agent.state, diff=json.dumps(diff))
            print(f"[{name}] caller: {utterance}\n[{name}] agent:  {reply}")
            if finished:
                break
        if os.environ.get("RFQ_LLM") == "1":
            from llm import enrich
            with telemetry.span("gen_ai.chat", "chat rfq-enrichment",
                                **{"gen_ai.request.model": "hy4-flash",
                                   "gen_ai.operation.name": "chat"}):
                enrich(agent.rfq)
        result = agent.rfq.to_dict()
        _set(root,"rfq.complete", result["complete"])
        _set(root,"rfq.final", json.dumps(
            {k: result[k] for k in TRACKED}))
        telemetry.log("info", "call finished", scenario=name,
                      complete=result["complete"],
                      product=result["product"], quantity=result["quantity"])
    print(f"[{name}] RFQ: {json.dumps({k: result[k] for k in TRACKED})}\n")
    return result


def main():
    live = telemetry.init_sentry()
    print(f"Sentry tracing: {'ON' if live else 'OFF (no SENTRY_DSN)'}; "
          f"variant={os.environ.get('AGENT_VARIANT', 'after')}\n")
    names = sys.argv[1:] or list(SCENARIOS)
    results = {n: run_scenario(n, SCENARIOS[n]) for n in names}
    telemetry.flush()
    if live:
        print("Traces flushed to Sentry. Open Explore > Traces / Agents.")
    return results


if __name__ == "__main__":
    main()
