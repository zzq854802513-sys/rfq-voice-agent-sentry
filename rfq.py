"""RFQ extraction + structured output for the voice inquiry agent.

Rule-based extraction first (deterministic, testable offline). An optional
free-API LLM pass (see llm.py) can enrich fields when enabled; it never
invents prices/certificates/terms — unknown fields stay null.
"""
import os
import re
from dataclasses import dataclass, field, asdict

PRODUCT_KEYWORDS = [
    "towel", "bath towel", "hotel linen", "bed sheet", "safety shoe",
    "work glove", "glove", "helmet", "safety vest", "vest", "bearing",
    "apron", "raincoat",
]
COUNTRIES = [
    "germany", "france", "spain", "italy", "netherlands", "poland",
    "united states", "usa", "america", "canada", "mexico", "brazil",
    "uae", "dubai", "saudi arabia", "qatar", "kuwait", "oman",
    "australia", "japan", "korea", "india", "turkey", "egypt",
    "south africa", "nigeria", "kenya", "united kingdom", "uk",
]
NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100,
    "thousand": 1000,
}


@dataclass
class RFQ:
    product: str | None = None
    specs: str | None = None          # size / material / weight as spoken
    quantity: int | None = None
    quantity_unit: str | None = None  # pieces / pairs / cartons ...
    destination_country: str | None = None
    destination_port: str | None = None
    target_price: str | None = None   # only if caller states it
    delivery_time: str | None = None  # only if caller states it
    company: str | None = None
    contact_name: str | None = None
    callback: str | None = None       # filled from Twilio From number
    notes: list = field(default_factory=list)
    transcript: list = field(default_factory=list)

    REQUIRED = ("product", "quantity", "destination_country")

    def missing(self):
        return [f for f in self.REQUIRED if getattr(self, f) is None]

    def complete(self):
        return not self.missing()

    def summary_sentence(self):
        parts = []
        if self.quantity:
            parts.append(f"{self.quantity:,} {self.quantity_unit or 'units'}")
        if self.product:
            parts.append(f"of {self.product}" + (f" ({self.specs})" if self.specs else ""))
        if self.destination_country:
            dest = self.destination_country.title()
            if self.destination_port:
                dest += f", port of {self.destination_port.title()}"
            parts.append(f"delivered to {dest}")
        return " ".join(parts) or "your inquiry"

    def to_dict(self):
        d = asdict(self)
        d["complete"] = self.complete()
        d["missing_fields"] = self.missing()
        return d


def _parse_quantity(text):
    if os.environ.get("AGENT_VARIANT", "after") == "after":
        m = re.search(r"\b(one|two|three|four|five|six|seven|eight|nine)\s+"
                      r"hundred\s+thousand\b\s*(pieces|pcs|pairs|units|cartons|boxes|sets)?", text)
        if m:
            return NUMBER_WORDS[m.group(1)] * 100_000, m.group(2)
    m = re.search(r"(\d[\d,\.]*)\s*(thousand|million|k)?\s*"
                  r"(pieces|pcs|pairs|units|cartons|boxes|sets|tons|kg)?", text)
    if m and m.group(1):
        qty = float(m.group(1).replace(",", ""))
        mult = {"thousand": 1000, "k": 1000, "million": 1_000_000}.get(m.group(2), 1)
        return int(qty * mult), m.group(3)
    m = re.search(r"\b(" + "|".join(NUMBER_WORDS) + r")\s+"
                  r"(thousand|hundred)?\s*(pieces|pcs|pairs|units|cartons|boxes|sets)?", text)
    if m:
        qty = NUMBER_WORDS[m.group(1)]
        if m.group(2):
            qty *= NUMBER_WORDS[m.group(2)]
        return qty, m.group(3)
    return None, None


def extract(rfq: RFQ, utterance: str) -> RFQ:
    """Merge whatever the caller just said into the RFQ. Never overwrites
    a known field with a guess; corrections ('actually 5000') do overwrite
    quantity because the caller explicitly restated it."""
    text = utterance.lower()
    rfq.transcript.append(utterance)

    after = os.environ.get("AGENT_VARIANT", "after") == "after"
    correction = any(w in text for w in ("actually", "instead", "change", "sorry"))
    for kw in sorted(PRODUCT_KEYWORDS, key=len, reverse=True):
        if kw in text:
            # AFTER fix: a passing mention must not flip a confirmed product;
            # only an explicit correction may replace it.
            if not after or rfq.product is None or correction and "instead" in text or kw == rfq.product:
                rfq.product = kw
            break
    for c in sorted(COUNTRIES, key=len, reverse=True):
        if re.search(r"\b" + re.escape(c) + r"\b", text):
            if not after or rfq.destination_country is None or correction:
                rfq.destination_country = c
            break
    qty, unit = _parse_quantity(text)
    if qty:
        rfq.quantity = qty
        if unit:
            rfq.quantity_unit = unit
    specs = re.findall(r"\d+\s*(?:x|by)\s*\d+\s*(?:cm|mm|inch|inches)?"
                       r"|\d+\s*(?:gsm|g/m|grams|gram)"
                       r"|100%\s*cotton|pure cotton|cotton|microfiber|polyester", text)
    if specs:
        existing = [x.strip() for x in (rfq.specs or "").split(",") if x.strip()]
        merged = existing + [x for x in dict.fromkeys(specs) if x not in existing] \
            if os.environ.get("AGENT_VARIANT", "after") == "after" else \
            existing + list(dict.fromkeys(specs))
        rfq.specs = ", ".join(merged)
    m = re.search(r"port of ([a-z ]+?)(?:\.|,|$)", text)
    if m:
        rfq.destination_port = m.group(1).strip()
    m = re.search(r"(?:company|from|we are|i am with|i'm with)\s+"
                  r"([A-Z][A-Za-z0-9& ]{2,40})", utterance)
    if m and not rfq.company:
        rfq.company = m.group(1).strip()
    return rfq
