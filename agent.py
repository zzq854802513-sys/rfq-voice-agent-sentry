"""Dialogue state machine for the overseas-buyer inquiry voice agent.

States: GREET -> COLLECT (ask for missing required fields, one at a time)
-> CONFIRM (read the RFQ back, caller confirms or corrects) -> DONE.
Pure logic, no I/O: the WebSocket server and the mock test both drive it.
"""
import json
import os
import time

from rfq import RFQ, extract

QUESTIONS = {
    "product": "Which product are you interested in? For example towels, "
               "safety shoes, gloves, or hotel linen.",
    "quantity": "How many units do you need for this order?",
    "destination_country": "Which country should we deliver to?",
}
GREETING = ("Hello, thank you for calling. I can take your inquiry and "
            "have our sales team send a written quotation within "
            "twenty-four hours. What product are you looking for?")
MAX_TURNS = 12


class InquiryAgent:
    def __init__(self, call_sid="local", from_number=None, rfq_dir=None):
        self.state = "GREET"
        self.turns = 0
        self.call_sid = call_sid
        self.rfq = RFQ(callback=from_number)
        self.rfq_dir = rfq_dir
        self.saved_path = None

    def greeting(self):
        self.state = "COLLECT"
        return GREETING

    def handle(self, utterance: str):
        """Return (reply_text, finished_bool)."""
        self.turns += 1
        text = utterance.strip().lower()
        if self.state == "CONFIRM":
            if any(w in text for w in ("yes", "correct", "right", "confirm", "okay", "ok")) \
                    and not any(w in text for w in ("no", "wrong", "not ")):
                return self._finish()
            extract(self.rfq, utterance)  # caller is correcting a field
            if self.rfq.complete():
                return (f"Updated. So that is {self.rfq.summary_sentence()}. "
                        "Is that correct now?"), False
            self.state = "COLLECT"
            return self._ask_next(), False

        extract(self.rfq, utterance)
        if self.rfq.complete() or self.turns >= MAX_TURNS:
            if self.rfq.complete():
                self.state = "CONFIRM"
                return (f"Let me confirm: {self.rfq.summary_sentence()}. "
                        "Is that correct?"), False
            return self._finish(partial=True)
        return self._ask_next(), False

    def _ask_next(self):
        missing = self.rfq.missing()
        ack = ""
        if self.rfq.product and "product" not in missing:
            ack = f"Got it, {self.rfq.product}. "
        return ack + QUESTIONS[missing[0]]

    def _finish(self, partial=False):
        self.state = "DONE"
        if self.rfq_dir:
            os.makedirs(self.rfq_dir, exist_ok=True)
            name = f"rfq-{self.call_sid}-{int(time.time())}.json"
            self.saved_path = os.path.join(self.rfq_dir, name)
            with open(self.saved_path, "w", encoding="utf-8") as f:
                json.dump(self.rfq.to_dict(), f, ensure_ascii=False, indent=2)
        if partial:
            return ("Thank you. I have noted what you shared, and our sales "
                    "team will follow up for the remaining details. Goodbye."), True
        return ("Perfect, thank you. Our sales team will send a written "
                "quotation within twenty-four hours. Goodbye."), True
