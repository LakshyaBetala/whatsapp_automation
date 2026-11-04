"""WhatsApp message templates in Hindi / Gujarati / Marathi.

Every message is a Meta **utility** template (₹0.145), pre-approved via AiSensy.
Each entry below pairs:
  - `aisensy_name`: the approved template/campaign name AiSensy sends by, and
  - `body`: a local rendering of the same copy, used for previews, logs, and
    the dev console sender when AiSensy is not configured.

Placeholders use {curly} names. Keep the local body and the approved template
parameter order in sync when you submit templates to Meta.

12 templates × 3 languages = 36. Submit all before launch (24-48h approval).
"""
from __future__ import annotations

from datetime import date as _date, timedelta as _timedelta

from app.models import Lang


def inr_digits(amount) -> str:
    """Indian-grouped DIGITS only: 843000 -> '8,43,000'. No currency glyph, for
    the many places that already print their own Rs/₹. Python's own ',' format
    is WESTERN (843,000) and misreads at a glance to anyone counting in lakhs.
    This is the single source of truth for Indian grouping."""
    try:
        n = int(round(float(amount)))
    except (TypeError, ValueError):
        return str(amount)
    s = str(abs(n))
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        parts = []
        while len(rest) > 2:
            parts.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.insert(0, rest)
        s = ",".join(parts) + "," + last3
    return ("-" if n < 0 else "") + s


def inr(amount) -> str:
    """Indian-grouped rupees WITH the glyph: 843000 -> '₹8,43,000'."""
    try:
        float(amount)
    except (TypeError, ValueError):
        return str(amount)
    d = inr_digits(amount)
    return ("-" + "₹" + d[1:]) if d.startswith("-") else ("₹" + d)


_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def days_late(bill: dict, today: _date) -> int:
    """Days past the bill's due date; negative while it is not due yet. A bill
    with no due date is due on its invoice date, as the reminder sweep treats it."""
    raw = bill.get("due_date") or bill.get("invoice_date")
    try:
        return (today - _date.fromisoformat(str(raw)[:10])).days
    except (TypeError, ValueError):
        return 0


def due_status(bill: dict, today: _date, en: bool = True) -> str:
    """Where a bill stands against its due date: 'due 20 Nov', 'due today' or
    '12 days overdue'. A customer inside their credit period is not late, so a
    reminder must never call a not-yet-due bill outstanding by its age."""
    late = days_late(bill, today)
    if late < 0:
        due = today + _timedelta(days=-late)
        when = f"{due.day} {_MONTHS[due.month - 1]}"     # not %b: that follows the OS locale
        return f"due {when}" if en else f"{when} tak due"
    if late == 0:
        return "due today" if en else "aaj due"
    if en:
        return f"{late} day{'s' if late != 1 else ''} overdue"
    return f"{late} din se overdue"


def balance_confirm_text(shop: str, amount, *, en: bool = False) -> str:
    """A gentle, payment-free balance-confirmation for a customer. Asks them to
    confirm what they owe (reconciliation), NOT to pay - so it never reads as yet
    another dues reminder. Owner-initiated and rare by design."""
    amt = inr(amount)
    shop = shop or "your supplier"
    if en:
        return (f"Namaste, this is a message from {shop}.\n\n"
                f"As per our records, {amt} is outstanding in your name. "
                f"Could you please confirm if this is correct?\n\n"
                f"If it matches your books, reply OK. If it looks different, "
                f"just reply and let us know - we will check it together. Thank you.")
    return (f"Namaste, {shop} ki taraf se.\n\n"
            f"Hamare hisaab se aap ke naam par abhi {amt} baaki hai. "
            f"Kya yeh sahi hai?\n\n"
            f"Aap ke hisaab se theek ho to OK bhej dijiye. Alag lage to reply "
            f"karke bataiye - hum saath me check kar lenge. Dhanyavaad.")


def apply_discount(amount, pct, language: str = "hinglish"):
    """Given an outstanding `amount` and an early-payment discount `pct`,
    return (pay_amount, discount_line).

    pay_amount is what the customer pays today (used for the shown amount and
    the UPI QR); discount_line is the message line to append (empty if pct<=0).
    """
    from decimal import Decimal, ROUND_HALF_UP
    amt = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    try:
        p = Decimal(str(pct or 0))
    except Exception:
        p = Decimal(0)
    if p <= 0:
        return amt, ""
    disc = (amt * p / Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    pay = amt - disc
    pstr = f"{float(p):g}"
    if str(language).lower() == "english":
        line = f"Pay today and get {pstr}% off: settle at just {inr(pay)} (you save {inr(disc)})."
    else:
        line = f"Aaj pay karein aur {pstr}% chhoot payein: sirf {inr(pay)} me settle (bachat {inr(disc)})."
    return pay, line


# (template_key, lang) -> {"aisensy_name": str, "body": str}
TEMPLATES: dict[tuple[str, Lang], dict[str, str]] = {
    # --- EOD digest (owner-facing -> simple English). The WORTH A CALL
    # action list + "Send LIST" tail are appended by eod_digest._build_digest.
    ("eod_digest", Lang.hi): {
        "aisensy_name": "eod_digest_hi",
        "body": (
            "{business}\n"
            "Daily summary - {date}\n\n"
            "New bills today: {bills_count} ({bills_total})\n"
            "Payments today: {payments_total} (from {payers_count} customers)\n"
            "Reminders sent today: {reminders_today}\n"
            "Total to collect: {outstanding_total}"
        ),
    },
    # --- Invoice delivery ----------------------------------------------
    ("invoice", Lang.hi): {
        "aisensy_name": "invoice_delivery_hi",
        "body": (
            "Namaste {client} ji,\n"
            "{business} ki taraf se aapka bill:\n\n"
            "Bill {invoice_number} - {amount} ({date})\n"
            "UPI se pay karein: {upi_link}\n\n"
            "Bill PDF saath mein hai. Dhanyavaad."
        ),
    },
    ("invoice", Lang.gu): {
        "aisensy_name": "invoice_delivery_gu",
        "body": (
            "Namaste {client}! {business} taraf thi tamaru bill.\n\n"
            "Bill no: {invoice_number}\n"
            "Rakam: {amount}\n"
            "Taarikh: {date}\n\n"
            "Payment mate: {upi_link}\n"
            "Bill PDF: {pdf_url}"
        ),
    },
    ("invoice", Lang.mr): {
        "aisensy_name": "invoice_delivery_mr",
        "body": (
            "Namaskar {client}! {business} kadun tumche bill.\n\n"
            "Bill no: {invoice_number}\n"
            "Rakkam: {amount}\n"
            "Dinank: {date}\n\n"
            "Payment sathi: {upi_link}\n"
            "Bill PDF: {pdf_url}"
        ),
    },
    # --- Reminders (one approved template per cadence day) --------------
    ("reminder", Lang.hi): {
        "aisensy_name": "reminder_hi",
        "body": (
            "Namaste {client} ji,\n"
            "{business} ki taraf se vinamra reminder.\n\n"
            "Bill {invoice_number} ka {outstanding} abhi baaki hai.\n"
            "Suvidha anusaar payment kar dein:\n"
            "{upi_link}\n\n"
            "Payment ho chuka ho to PAID reply karein. Dhanyavaad."
        ),
    },
    ("reminder", Lang.gu): {
        "aisensy_name": "reminder_gu",
        "body": (
            "Namaste {client}, {business} taraf thi yaad.\n\n"
            "Bill no {invoice_number} nu {outstanding} baaki chhe "
            "({days_overdue} divas thaya).\n"
            "Payment mate: {upi_link}\n\n"
            "Payment thai gayu hoy to PAID reply karo."
        ),
    },
    ("reminder", Lang.mr): {
        "aisensy_name": "reminder_mr",
        "body": (
            "Namaskar {client}, {business} kadun athvan.\n\n"
            "Bill no {invoice_number} che {outstanding} baki aahe "
            "({days_overdue} divas zaale).\n"
            "Payment sathi: {upi_link}\n\n"
            "Payment zhaala asel tar PAID reply kara."
        ),
    },
    # --- Overdue (firm but respectful, after due date) -------------------
    ("overdue", Lang.hi): {
        "aisensy_name": "overdue_hi",
        "body": (
            "Namaste {client} ji,\n"
            "{business} ka bill {invoice_number} {days_overdue} din se pending hai.\n"
            "Baaki: {outstanding}\n\n"
            "Kripya jald payment kar dein:\n"
            "{upi_link}\n\n"
            "Payment ho gaya ho to PAID reply karein. Dhanyavaad."
        ),
    },
    # --- English variants (msg_language = 'english', the default) ---
    ("reminder_en", Lang.hi): {
        "aisensy_name": "reminder_en",
        "body": (
            "Dear {client},\n"
            "A payment reminder from {business}.\n\n"
            "Invoice {invoice_number} of {outstanding} is currently outstanding.\n"
            "Kindly arrange the payment at your convenience:\n"
            "{upi_link}\n\n"
            "If already paid, please reply PAID. Thank you."
        ),
    },
    ("overdue_en", Lang.hi): {
        "aisensy_name": "overdue_en",
        "body": (
            "Dear {client},\n"
            "Invoice {invoice_number} from {business} is now {days_overdue} days overdue.\n"
            "Outstanding: {outstanding}\n\n"
            "Kindly arrange payment at the earliest:\n"
            "{upi_link}\n\n"
            "If already paid, please reply PAID. Thank you."
        ),
    },
    ("reminder_en_gentle", Lang.hi): {
        "aisensy_name": "reminder_en_gentle",
        "body": (
            "Dear {client},\n"
            "A gentle reminder from {business}. No urgency.\n\n"
            "Whenever convenient, kindly review invoice {invoice_number} of {outstanding}:\n"
            "{upi_link}\n\n"
            "If already paid, please reply PAID. Thank you."
        ),
    },
    ("reminder_en_firm", Lang.hi): {
        "aisensy_name": "reminder_en_firm",
        "body": (
            "Dear {client},\n"
            "A payment reminder from {business}.\n\n"
            "Invoice {invoice_number} of {outstanding} is due. Kindly clear it today:\n"
            "{upi_link}\n\n"
            "If already paid, please reply PAID. Thank you."
        ),
    },
    ("overdue_en_gentle", Lang.hi): {
        "aisensy_name": "overdue_en_gentle",
        "body": (
            "Dear {client},\n"
            "Invoice {invoice_number} of {outstanding} from {business} is pending "
            "({days_overdue} days).\n"
            "Whenever you can, kindly clear it:\n"
            "{upi_link}\n\n"
            "Please let us know if there is any issue. If already paid, reply PAID."
        ),
    },
    ("overdue_en_firm", Lang.hi): {
        "aisensy_name": "overdue_en_firm",
        "body": (
            "Dear {client},\n"
            "Invoice {invoice_number} from {business} is now {days_overdue} days overdue.\n"
            "Outstanding: {outstanding}\n\n"
            "Kindly settle it today:\n"
            "{upi_link}\n\n"
            "If already paid, please reply PAID. Thank you."
        ),
    },
    ("invoice_en", Lang.hi): {
        "aisensy_name": "invoice_en",
        "body": (
            "Hello {client},\n"
            "Your new bill from {business}.\n\n"
            "Bill number: {invoice_number}\n"
            "Amount: {amount}\n"
            "Date: {date}\n\n"
            "Pay online (UPI, GPay, PhonePe or bank transfer):\n"
            "{upi_link}\n\n"
            "The bill PDF is attached. Thank you!"
        ),
    },
    # --- Reminder tone variants (style = gentle | firm; standard = above) ---
    ("reminder_gentle", Lang.hi): {
        "aisensy_name": "reminder_gentle_hi",
        "body": (
            "Namaste {client} ji,\n"
            "{business} ki taraf se ek chhoti si yaad. Koi jaldi nahi.\n\n"
            "Jab suvidha ho, bill {invoice_number} ka {outstanding} dekh lijiyega:\n"
            "{upi_link}\n\n"
            "Payment ho chuka ho to PAID reply karein. Dhanyavaad."
        ),
    },
    ("reminder_firm", Lang.hi): {
        "aisensy_name": "reminder_firm_hi",
        "body": (
            "Namaste {client} ji,\n"
            "{business} ka bill {invoice_number} ka {outstanding} baaki hai.\n\n"
            "Kripya aaj payment kar dein:\n"
            "{upi_link}\n\n"
            "Payment ho gaya ho to PAID reply karein. Dhanyavaad."
        ),
    },
    ("overdue_gentle", Lang.hi): {
        "aisensy_name": "overdue_gentle_hi",
        "body": (
            "Namaste {client} ji,\n"
            "{business} ka bill {invoice_number} ka {outstanding} baaki hai "
            "({days_overdue} din).\n"
            "Jab ho sake, payment kar dijiyega:\n"
            "{upi_link}\n\n"
            "Koi dikkat ho to bata dijiye. Payment ho gaya ho to PAID reply karein."
        ),
    },
    ("overdue_firm", Lang.hi): {
        "aisensy_name": "overdue_firm_hi",
        "body": (
            "Namaste {client} ji,\n"
            "{business} ka bill {invoice_number} ab {days_overdue} din se pending hai.\n"
            "Baaki: {outstanding}\n\n"
            "Kripya aaj hi payment kar dein:\n"
            "{upi_link}\n\n"
            "Payment ho gaya ho to PAID reply karein. Dhanyavaad."
        ),
    },
    # --- Payment confirmation ------------------------------------------
    ("payment_confirmation", Lang.hi): {
        "aisensy_name": "payment_confirmation_hi",
        "body": (
            "Dhanyavaad {client} ji! 🙏\n"
            "Aapka payment {paid_amount} mil gaya hai.\n"
            "Ab baaki: {outstanding}."
        ),
    },
    ("payment_confirmation", Lang.gu): {
        "aisensy_name": "payment_confirmation_gu",
        "body": (
            "Payment maḷyo {client}, dhanyavaad! 🙏\n"
            "Maḷyu: {paid_amount}. Baaki: {outstanding}."
        ),
    },
    ("payment_confirmation", Lang.mr): {
        "aisensy_name": "payment_confirmation_mr",
        "body": (
            "Payment milale {client}, dhanyavaad! 🙏\n"
            "Milale: {paid_amount}. Baki: {outstanding}."
        ),
    },
    # --- Post-payment pitch --------------------------------------------
    ("post_payment_pitch", Lang.hi): {
        "aisensy_name": "post_payment_pitch_hi",
        "body": (
            "Ek baat {client}, aapke jaisa hi ek aur business bhi yeh system "
            "use karta hai. Automatic bill aur reminder, ₹599/mahine mein. "
            "👉 {website}. Interest ho to HAAN reply karo."
        ),
    },
    ("post_payment_pitch", Lang.gu): {
        "aisensy_name": "post_payment_pitch_gu",
        "body": (
            "Tamne pan aa system gamse {client}, automatic bill ane reminder, "
            "₹599/mahine. 👉 {website}. Interest hoy to HA reply karo."
        ),
    },
    # --- Owner alert (new HAAN lead, day-45 escalation, payment) --------
    ("owner_alert", Lang.hi): {
        "aisensy_name": "owner_alert_hi",
        "body": "{business}: {alert}",
    },
    # --- Low stock ------------------------------------------------------
    ("low_stock", Lang.hi): {
        "aisensy_name": "low_stock_hi",
        "body": "Stock alert: {item} sirf {qty} bacha hai (threshold {threshold}).",
    },
    # --- Monthly P&L ----------------------------------------------------
    ("monthly_pnl", Lang.hi): {
        "aisensy_name": "monthly_pnl_hi",
        "body": "{month} mein net income: {net_income}.",
    },
    # --- New customer welcome ------------------------------------------
    ("welcome", Lang.hi): {
        "aisensy_name": "welcome_hi",
        "body": (
            "Namaste! Aap {business} ke customer ban gaye hain. "
            "Credit limit: {credit_limit}."
        ),
    },
}


def render(key: str, lang: Lang, style: str = "standard", **params) -> tuple[str, str]:
    """Return (aisensy_template_name, rendered_body).

    ``style`` (gentle | standard | firm) selects a tone variant: a non-standard
    style tries the ``{key}_{style}`` template first. Falls back to the standard
    key, and then to Hindi, so a missing variant never breaks a send.
    """
    # Preference order: correct language beats tone. Try the styled variant in
    # the caller's language, then the base in that language, then fall back to
    # Hindi (styled, then base). So a Gujarati customer on 'gentle' with no gu
    # gentle variant gets the Gujarati base - never Hindi-by-accident.
    styled = style and style != "standard"
    lookups: list[tuple[str, Lang]] = []
    if styled:
        lookups.append((f"{key}_{style}", lang))
    lookups.append((key, lang))
    if styled:
        lookups.append((f"{key}_{style}", Lang.hi))
    lookups.append((key, Lang.hi))

    entry = next((TEMPLATES[k] for k in lookups if k in TEMPLATES), None)
    if entry is None:
        raise KeyError(f"No template for key={key!r}")
    try:
        body = entry["body"].format(**params)
    except KeyError as exc:
        raise KeyError(f"Missing template param {exc} for {key}/{lang}") from exc
    return entry["aisensy_name"], body
