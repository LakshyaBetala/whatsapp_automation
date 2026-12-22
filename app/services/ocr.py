"""Photo-bill OCR and payment-screenshot reading.

Gemini with a JSON response schema, through llm.generate: Vertex AI first
(billed to the Google Cloud account, keyless on the VM), the AI Studio key as
fallback. With no AI configured the bot tells the owner the feature is off;
everything else keeps working.
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from pydantic import BaseModel

from app.config import settings
from app.services import llm

log = logging.getLogger(__name__)

# Fallback model on the AI Studio key (Vertex uses settings.vertex_vision_model).
GEMINI_MODEL = "gemini-2.5-flash"


class BillExtract(BaseModel):
    party_name: Optional[str] = None    # customer/buyer name on the bill
    phone: Optional[str] = None         # customer phone if printed/written
    amount: Optional[float] = None      # grand total payable
    bill_number: Optional[str] = None
    bill_date: Optional[str] = None     # YYYY-MM-DD if readable
    readable: bool = True               # False if the photo is too unclear


PROMPT = """This is a photo of a handwritten or printed bill/invoice from an
Indian wholesale shop. Extract:
- party_name: the CUSTOMER the bill is made out to (not the shop issuing it)
- phone: the customer's phone number if visible (10-digit Indian mobile)
- amount: the grand total payable in rupees (numeric only, no commas)
- bill_number: bill/invoice number if present
- bill_date: date in YYYY-MM-DD format if readable
Set readable=false only if the image is too blurry or dark to extract anything.
If a field is not present or not legible, use null. Never guess values."""

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "party_name": {"type": "STRING", "nullable": True},
        "phone": {"type": "STRING", "nullable": True},
        "amount": {"type": "NUMBER", "nullable": True},
        "bill_number": {"type": "STRING", "nullable": True},
        "bill_date": {"type": "STRING", "nullable": True},
        "readable": {"type": "BOOLEAN"},
    },
    "required": ["readable"],
}


def is_configured() -> bool:
    return llm.is_configured()


async def extract_bill(image_b64: str, media_type: str = "image/jpeg") -> Optional[BillExtract]:
    """Run vision extraction on a bill photo. Returns None on failure."""
    if not is_configured():
        return None
    payload = {
        "contents": [{
            "parts": [
                {"inline_data": {"mime_type": media_type, "data": image_b64}},
                {"text": PROMPT},
            ],
        }],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": RESPONSE_SCHEMA,
            "temperature": 0,
        },
    }
    data = await llm.generate(payload, vertex_model=settings.vertex_vision_model,
                              studio_model=GEMINI_MODEL, timeout=60)
    text = llm.text_of(data)
    if not text:
        log.warning("Bill OCR: no answer from any AI provider")
        return None
    try:
        return BillExtract(**json.loads(text))
    except Exception:
        log.exception("Bill OCR returned an unreadable answer")
        return None


# Order photo -> plain text. This does NOT match or price anything: it only
# transcribes what the customer wrote, so the existing Order Desk pipeline
# (line parser, short forms, matcher, AI second read, owner confirm) reads it
# exactly like a typed order. shortcut: the original photo is not stored on the
# order yet, so the owner checks the drafted lines, not the image; add image
# storage to `orders` when handwriting misreads need eyeballing.
_ORDER_PROMPT = (
    "A wholesale customer sent this photo to PLACE AN ORDER - a handwritten chit, "
    "a typed list, or goods written on paper. Transcribe ONLY the items being "
    "ordered, one per line, exactly as written, keeping the quantity and unit with "
    "each item (e.g. '10 box 2.5 finolex'). Do NOT translate. Do NOT add prices, "
    "totals, or items that are not there. Ignore greetings, names, phone numbers, "
    "addresses and any shop letterhead. Return JSON {\"lines\": [...]}; an empty "
    "list if nothing orderable is legible. Never guess.")
_ORDER_SCHEMA = {
    "type": "OBJECT",
    "properties": {"lines": {"type": "ARRAY", "items": {"type": "STRING"}}},
    "required": ["lines"],
}


async def extract_order_text(image_b64: str, media_type: str = "image/jpeg") -> Optional[str]:
    """Transcribe a customer's ORDER photo to plain text (one item per line), or
    None when not configured / unreadable / no items. The caller feeds the text
    into the normal order pipeline; this never matches, prices or writes."""
    if not is_configured():
        return None
    payload = {
        "contents": [{
            "parts": [
                {"inline_data": {"mime_type": media_type, "data": image_b64}},
                {"text": _ORDER_PROMPT},
            ],
        }],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": _ORDER_SCHEMA,
            "temperature": 0,
        },
    }
    data = await llm.generate(payload, vertex_model=settings.vertex_vision_model,
                              studio_model=GEMINI_MODEL, timeout=60)
    text = llm.text_of(data)
    if not text:
        log.warning("Order photo OCR: no answer from any AI provider")
        return None
    try:
        lines = [str(x).strip() for x in (json.loads(text).get("lines") or [])]
    except Exception:
        log.exception("Order photo OCR returned an unreadable answer")
        return None
    out = "\n".join(l for l in lines if l)
    return out or None


class PaymentExtract(BaseModel):
    is_payment: bool = False             # is this image ACTUALLY proof of a payment?
    kind: Optional[str] = None           # upi / bank / cheque / bill / other
    amount: Optional[float] = None       # rupees paid (only when is_payment)
    payer: Optional[str] = None          # name on the UPI/bank screenshot
    ref: Optional[str] = None            # UPI reference / UTR / txn id (proof + dedupe key)
    confidence: float = 0.0              # 0-1 how sure the read is (drives auto-prefill vs "please check")


# Classify FIRST, extract second. A customer in a reminder thread may send all
# sorts of images - a product photo, a selfie, a photographed bill, a meme - not
# just a UPI receipt. Blindly "reading an amount" off a non-payment image
# hallucinates a number, queues a bogus receipt, and wrongly pauses a debtor's
# reminders. So the model must first say whether this is genuinely proof of a
# payment before any amount is trusted.
_PAY_PROMPT = (
    "A customer sent this image during a payment-reminder chat. FIRST decide if it "
    "is genuine PROOF OF PAYMENT: a UPI app success screen (GPay/PhonePe/Paytm/BHIM), "
    "a bank transfer/NEFT/IMPS confirmation, or a cheque. Return JSON:\n"
    "- is_payment: true ONLY if it clearly shows the customer paid/transferred money "
    "(a completed/success transaction). A product photo, selfie, a bill/invoice they "
    "were sent, a screenshot of a chat, or anything ambiguous -> false.\n"
    "- kind: one of \"upi\", \"bank\", \"cheque\", \"bill\", \"other\".\n"
    "- amount: the RUPEE amount PAID (number only, no commas/symbols). null unless "
    "is_payment is true and the amount is legible.\n"
    "- payer: the name of the person/firm who PAID (the sender), or null.\n"
    "- ref: the UPI reference / UTR / transaction id (digits, often 12), or null.\n"
    "- confidence: 0.0-1.0 for the amount (1 = crisp and certain; low = blurry/ambiguous; "
    "0 if not a payment).\n"
    "Never guess. Return only these fields.")
_PAY_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "is_payment": {"type": "BOOLEAN"},
        "kind": {"type": "STRING", "nullable": True},
        "amount": {"type": "NUMBER", "nullable": True},
        "payer": {"type": "STRING", "nullable": True},
        "ref": {"type": "STRING", "nullable": True},
        "confidence": {"type": "NUMBER"},
    },
    "required": ["is_payment"],
}


async def extract_payment(image_b64: str, media_type: str = "image/jpeg") -> Optional[PaymentExtract]:
    """Classify + read an image a customer sent. Returns None if not configured /
    the call failed (caller then treats the image as 'unknown'). When it succeeds,
    `is_payment` says whether it is genuinely a payment proof - the caller must
    NOT pause reminders or queue a receipt unless it is. The confidence is a
    SUGGESTION for the app; ASVA never posts to Tally on this alone."""
    if not is_configured():
        return None
    payload = {
        "contents": [{
            "parts": [
                {"inline_data": {"mime_type": media_type, "data": image_b64}},
                {"text": _PAY_PROMPT},
            ],
        }],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": _PAY_SCHEMA,
            "temperature": 0,
        },
    }
    data = await llm.generate(payload, vertex_model=settings.vertex_vision_model,
                              studio_model=GEMINI_MODEL, timeout=60)
    text = llm.text_of(data)
    if not text:
        log.warning("Payment-screenshot OCR: no answer from any AI provider")
        return None
    try:
        raw = json.loads(text)
        is_pay = bool(raw.get("is_payment"))
        amt = raw.get("amount")
        amt = float(amt) if amt is not None else None
        # Trust an amount ONLY when the model says it is a payment. This is the
        # guard against a hallucinated number off a non-payment photo.
        amt = amt if (is_pay and amt and amt > 0) else None
        return PaymentExtract(
            is_payment=is_pay,
            kind=(str(raw.get("kind")).strip().lower() or None) if raw.get("kind") else None,
            amount=amt,
            payer=(raw.get("payer") or None) if is_pay else None,
            ref=(str(raw.get("ref")).strip() or None) if raw.get("ref") else None,
            confidence=float(raw.get("confidence") or 0.0),
        )
    except Exception:
        log.exception("Payment-screenshot OCR failed")
        return None


async def extract_payment_amount(image_b64: str, media_type: str = "image/jpeg") -> Optional[float]:
    """Back-compat thin wrapper: just the amount (used by the reply pipeline)."""
    r = await extract_payment(image_b64, media_type)
    return r.amount if r else None
