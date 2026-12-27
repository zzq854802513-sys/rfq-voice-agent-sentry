"""Optional free-API LLM enrichment. Off by default. Enable RFQ_LLM=1. Never invents prices/terms."""

import json, os, subprocess

CONNECTORS=[("~/workspace/custom-connectors/custom.tencent-tokenhub/bin/chat.py","hy4-flash","1200"),("~/workspace/custom-connectors/custom.google-gemini/bin/chat.py","gemini-3.5-flash-lite","1200")]

FIELDS=("product","specs","quantity","quantity_unit","destination_country","destination_port","target_price","delivery_time","company","contact_name")

def enrich(rfq):

    if os.environ.get("RFQ_LLM")!="1" or not rfq.transcript: return rfq

    prompt="Extract an RFQ from this transcript. Reply ONLY JSON keys "+",".join(FIELDS)+". Null if not stated. Never invent prices.\n"+"\n".join(rfq.transcript)

    for script,model,tokens in CONNECTORS:

        try:

            out=subprocess.run(["python3",os.path.expanduser(script),prompt,model,tokens],capture_output=True,text=True,timeout=60)

            data=json.loads(out.stdout[out.stdout.index("{"):out.stdout.rindex("}")+1])

            for k in FIELDS:

                if data.get(k) and getattr(rfq,k) is None: setattr(rfq,k,data[k])

            return rfq

        except Exception: continue

    return rfq
