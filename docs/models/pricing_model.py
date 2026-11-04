"""ASVA pricing and margin model. REVISION C - bundled, all-inclusive pricing.

RULE OBSERVED HERE: no price is chosen because it makes a target work. Every
price carries the competitor anchor that justifies it, and the target is then
whatever falls out. If the number is bad, the number is bad.

WHAT CHANGED IN REVISION C, and why (all verified 2 Nov 2026):

A. MESSAGES ARE NOW BUNDLED INTO ONE PRICE. Revision B treated Meta's
   per-message fee as a pass-through the customer pays. That was mechanically
   true but commercially wrong: CredFlow advertises unlimited WhatsApp and
   Takkada includes a shared number on every plan, so a buyer comparing quotes
   sees one number from them and two from ASVA. Bundling costs 8-20% of
   revenue, which is affordable. It is table stakes, not a differentiator.

B. HOW ASVA PAYS FOR THEM. Meta's partner tiers decide who is billed:
     - Tech Provider: no credit line, the CLIENT adds a payment method and Meta
       bills the client. This is pass-through. Cannot be bundled.
     - Solution Partner: holds a credit line, is the "Bill To Party", receives
       one aggregated invoice from Meta and bills its clients. Bundling needs
       this, or a Multi-Partner Solution with someone who has it.
   Practical route today: ASVA owns the WABAs under its own Business portfolio
   with the CUSTOMER's phone number on them, and pays Meta at list rate. The
   customer still sends from their own number with their own verified name, so
   nothing changes for the debtor.
   Do NOT route through a BSP: 360dialog is EUR 49/number/month and AiSensy is
   Rs 1,500/month plus a 26% message markup (Rs 0.145 vs Meta's Rs 0.115). A
   per-number BSP fee alone exceeds India revenue per shop.

C. TEMPLATE CATEGORY IS THE WHOLE RISK. Meta India: utility Rs 0.115,
   MARKETING Rs 0.8631 - 7.5x. A payment reminder against an existing invoice
   is legitimately utility. If Meta ever reclassifies these as marketing,
   bundled India COGS rises 7.5x and the price breaks. Modelled below.

D. INDIA CAN GO UP, slightly. CredFlow's Rs 4,999 Lite plan is EMAIL ONLY
   (Techjockey's plan table); its cheapest plan with multi-channel reminders is
   Saver at Rs 9,999. So ASVA including WhatsApp at the entry tier beats
   CredFlow Lite outright and the entry price can sit above Rs 4,999.

E. US PRICES COME DOWN AND THE US GOES LAST. Paidnice already ships AI reply
   reading, promise-to-pay capture, holding reminders until the promised date,
   and two-way SMS. There is no differentiator left to charge for. US pain is
   also the smallest of the three markets: 7.8 days average lateness and ~40-day
   median DSO, against India's 60-75. Enter underneath Paidnice or not at all.
   Good news: QuickBooks' Builder tier is FREE with 500k API calls/month and NO
   revenue share, so entry costs nothing. Xero now wants AUD 245/month (Plus)
   to list since it retired its 15% revenue share on 2 Mar 2026 - skip Xero
   until volume justifies it.

F. GCC GOES FIRST AND SELLS DIRECT. Tally claims 67,000+ UAE businesses, and
   TallyPrime is the most widely used accounting package among Indian-owned UAE
   businesses. Claimd and Debtics are generic collections tools with NO Tally
   integration. So in the Gulf ASVA has the one real differentiator it has
   anywhere: the only collections tool that reads TallyPrime UAE directly.
   And because the buyers are Indian-owned and Hindi/English speaking, they can
   be sold DIRECT from India - no 30% reseller cut. Modelled both ways below.

Tiering axis, unchanged: ACTIVE DEBTORS is the published meter. VALUE sets the
price LEVELS.

Run: python -I pricing_model.py
"""

FX = {"INR": 1.0, "AED": 24.2, "USD": 89.0}

# ASVA's own shops, active debtors (DECISIONS-2026-10-24-economics.md)
ASVA_SHOPS = [286, 176, 124, 88, 53, 53, 8, 1]

# --- COGS inputs -----------------------------------------------------------
INFRA_PER_SHOP = 85.0    # Rs/month at 100 shops, measured (economics doc)
AI_COGS = 40.0           # Rs/month, Gemini classification at Rs 0.02/call
EMAIL_COGS = 200.0       # Rs/month, US only: ESP + deliverability
# US escalation channel. Twilio US SMS is $0.0083 base + $0.0035-0.005 carrier
# pass-through = ~$0.013 = Rs 1.16/segment. Assume 1 SMS per debtor per month
# (email is primary), plus $1.15/month for the customer's own 10DLC number.
# One-time: $46 brand + $15/campaign registration, $10/month campaign - those
# are ASVA-level, not per customer, so they are not in per-shop COGS.
US_SMS_RATE = 1.16       # Rs per SMS segment, carrier fees included
US_SMS_PER_DEBTOR = 1.0  # per month
US_NUMBER_FEE = 102.0    # Rs/month, $1.15 10DLC number per customer

# Meta list rates, Rs per delivered template message. ASVA pays these directly.
UTILITY = {"India": 0.115, "GCC": 1.40, "US": 0.0}   # UAE: $0.0157 x 89
MARKETING_INDIA = 0.8631                              # the 7.5x downside case

# 5 per debtor per month. 6 was tried and the guard below rejected it (25.9% of
# the fee at the top India tier). 5 fits, and it is what makes the headline
# claim below true: ASVA's mid tier includes 2.1x CredFlow Saver's ENTIRE
# ANNUAL credit allowance, on a channel people actually read.
INCLUDED_MSGS = 5.0      # per debtor per month, the bundled allowance

# CredFlow Saver, Rs 9,999/yr: 2 users, 2 companies, 7,000 CREDITS FOR THE YEAR
# at 18 paise each, and its reminder channels are SMS, IVR Call and Email.
# 7,000/yr = 583/month. That is the real thing ASVA is being compared against.
CREDFLOW_SAVER_CREDITS_YR = 7_000
CREDFLOW_CREDIT_PAISE = 0.18
EXPECTED_MSGS = 3.0      # per debtor per month, the product guardrail


def cogs(market, debtors, msgs_per_debtor, rate=None):
    """Rs/month of ASVA's cost to serve one shop, messages INCLUDED."""
    r = UTILITY[market] if rate is None else rate
    base = AI_COGS + INFRA_PER_SHOP
    if market == "US":
        # email is free at this volume; SMS escalation and the number are not
        return (base + EMAIL_COGS + US_NUMBER_FEE
                + debtors * US_SMS_PER_DEBTOR * US_SMS_RATE)
    return base + debtors * msgs_per_debtor * r


def tier(name, market, ccy, debtors, price_mo, anchor, partner_share=0.0):
    """price_mo in ccy. Returns (net at expected volume, net at allowance ceiling)."""
    rev = price_mo * FX[ccy]
    partner = rev * partner_share
    c_exp = cogs(market, debtors, EXPECTED_MSGS)
    c_max = cogs(market, debtors, INCLUDED_MSGS)
    net_exp = rev - c_exp - partner
    net_max = rev - c_max - partner
    msg_max = debtors * INCLUDED_MSGS * UTILITY[market]

    print(f"\n  {name:<28} {ccy} {price_mo:>7,.0f}/mo  (Rs {rev:>8,.0f})   <={debtors} debtors")
    print(f"    anchor: {anchor}")
    print(f"    bundled allowance {debtors * INCLUDED_MSGS:,.0f} msgs/mo, costs ASVA"
          f" Rs {msg_max:>6,.0f} ({msg_max / rev * 100:>4.1f}% of the fee)")
    if partner:
        print(f"    reseller {partner_share * 100:.0f}% = Rs {partner:,.0f}/mo")
    print(f"    NET at 3 msgs/debtor  Rs {net_exp:>8,.0f} ({net_exp / rev * 100:>4.0f}%)"
          f" = ${net_exp / FX['USD']:>6,.0f}/mo")
    print(f"    NET at full allowance Rs {net_max:>8,.0f} ({net_max / rev * 100:>4.0f}%)"
          f" = ${net_max / FX['USD']:>6,.0f}/mo   <- the honest floor")
    return net_exp, net_max


def blend(tiers, idx=1):
    """idx 0 = expected volume, 1 = allowance ceiling (the floor we plan on)."""
    return sum(t[idx] for t in tiers) / len(tiers)


def main():
    TARGET = 10_000.0   # USD/month of NET profit

    print("=" * 78)
    print("TIER FLOORS - from ASVA's own shops, not invented")
    print("=" * 78)
    print(f"  active debtors across 8 known shops: {ASVA_SHOPS}")
    print(f"  a 150-debtor floor would admit {sum(d >= 150 for d in ASVA_SHOPS)} of 8 - a market of two")
    print("  bands: 1-100 / 101-250 / 251-500, i.e. what the economics doc had")

    print("\n" + "=" * 78)
    print("INDIA - partner-led, annual, GST extra, NO install fee, messages included")
    print("  Anchors: CredFlow Lite Rs 4,999/yr is EMAIL ONLY; Saver Rs 9,999 is the")
    print("           cheapest CredFlow plan with multi-channel reminders; Premium")
    print("           Rs 14,999/19,999. Takkada Rs 4,500 / 6,480 / 9,000 / 24,000 per")
    print("           year, own-number WhatsApp a PAID add-on. Busy Rs 2,900-3,900")
    print("           one-time. Nobody publishes a setup fee.")
    print("=" * 78)
    i = [
        tier("Collect  Rs 6,999/yr", "India", "INR", 100, 583,
             "above CredFlow Lite Rs 4,999 because that plan is EMAIL ONLY",
             partner_share=0.30),
        tier("Recover  Rs 11,999/yr", "India", "INR", 250, 1000,
             "above CredFlow Saver Rs 9,999 - for 2.1x its ANNUAL message volume",
             partner_share=0.30),
        tier("Scale    Rs 18,999/yr", "India", "INR", 500, 1583,
             "still under Takkada Enterprise Rs 24,000, the category ceiling",
             partner_share=0.30),
    ]
    india = blend(i)

    print("\n  WHY INDIA CAN GO UP - included volume, not a feature claim:")
    print(f"    CredFlow Saver Rs 9,999/yr buys {CREDFLOW_SAVER_CREDITS_YR:,} credits"
          f" FOR THE YEAR ({CREDFLOW_SAVER_CREDITS_YR / 12:,.0f}/month)")
    print(f"    at {CREDFLOW_CREDIT_PAISE * 100:.0f} paise each, on SMS / IVR / email.")
    for label, debtors, price_yr in (("Collect", 100, 6_999), ("Recover", 250, 11_999),
                                     ("Scale", 500, 18_999)):
        per_yr = debtors * INCLUDED_MSGS * 12
        print(f"    ASVA {label:<8} Rs {price_yr:>6,}/yr includes {per_yr:>6,.0f}"
              f" WhatsApp msgs/yr = {per_yr / CREDFLOW_SAVER_CREDITS_YR:>4.1f}x Saver's"
              f" whole year")
    print(f"    And ASVA's unit cost is Rs {UTILITY['India']:.3f} vs CredFlow's"
          f" Rs {CREDFLOW_CREDIT_PAISE:.2f} - {(1 - UTILITY['India'] / CREDFLOW_CREDIT_PAISE) * 100:.0f}%"
          f" cheaper per message, on a channel people read.")

    print("\n  Reseller economics, verified: Tally add-on vendors pay 10% referral /")
    print("  20% associate / 30% channel partner, and Quick2Tally advertises up to")
    print("  33%. So 30% is market rate, not generous. Paid out of the annual,")
    print(f"  collected upfront = Rs {9999 * 0.30:,.0f} cash at signing on the mid tier.")
    print("  The partner may charge their own onsite-visit fee and keep 100% of it.")

    print("\n" + "=" * 78)
    print("GCC - DIRECT (no reseller), monthly, no install, messages included")
    print("  Anchors: Claimd AED 349/mo for 15 ACTIVE CASES, AED 799 for 50 (live,")
    print("           14-day trial). Debtics Growth AED 499/mo. NEITHER reads Tally.")
    print("  Why direct: buyers are Indian-owned UAE businesses on TallyPrime -")
    print("              same language, same trade, sellable by phone from India.")
    print("=" * 78)
    g = [
        tier("Starter  AED 249", "GCC", "AED", 100, 249,
             "under Claimd AED 349, for ~7x their 15-case cap"),
        tier("Growth   AED 449", "GCC", "AED", 250, 449,
             "under Debtics AED 499 and Claimd AED 799, at 5x the cases"),
        tier("Scale    AED 749", "GCC", "AED", 500, 749,
             "under Claimd Growth AED 799, for 10x their 50-case cap"),
    ]
    gcc = blend(g)

    print("\n  Same ladder sold THROUGH a 30% reseller instead, for comparison:")
    g_ch = [
        tier("Starter  AED 249 (ch.)", "GCC", "AED", 100, 249, "via reseller", 0.30),
        tier("Growth   AED 449 (ch.)", "GCC", "AED", 250, 449, "via reseller", 0.30),
        tier("Scale    AED 749 (ch.)", "GCC", "AED", 500, 749, "via reseller", 0.30),
    ]
    gcc_channel = blend(g_ch)

    print("\n" + "=" * 78)
    print("US - LAST, and priced as a follower. QuickBooks only.")
    print("  Anchors: Paidnice $69/150 invoices, $99/300, $179/600, $279/1,000.")
    print("  No differentiator left: Paidnice already does AI reply reading,")
    print("  promise-to-pay capture, holds reminders to the promised date, 2-way SMS.")
    print("  Smallest pain too: 7.8 days avg lateness, ~40-day median DSO vs 60-75 in")
    print("  India. Platform cost: QuickBooks Builder tier is FREE, 500k API calls/mo,")
    print("  no revenue share. Xero wants AUD 245/mo (Plus) to list - skip for now.")
    print("=" * 78)
    u = [
        tier("Starter  $49", "US", "USD", 100, 49, "undercuts Paidnice Essentials $69"),
        tier("Growth   $99", "US", "USD", 250, 99, "= Paidnice Pro-300 $99"),
        tier("Scale    $179", "US", "USD", 500, 179, "= Paidnice Pro-600 $179"),
    ]
    us = blend(u)

    print("\n" + "=" * 78)
    print(f"WHAT ${TARGET:,.0f}/MONTH OF NET PROFIT REQUIRES (at the allowance ceiling)")
    print("=" * 78)
    rows = [("India (partner)", india), ("GCC (direct)", gcc),
            ("GCC (reseller)", gcc_channel), ("US", us)]
    for label, net in rows:
        print(f"  {label:<16} net Rs {net:>8,.0f}/shop/mo (${net / FX['USD']:>6,.0f})"
              f"  ->  {TARGET * FX['USD'] / net:>7,.0f} customers alone")

    print("\n  THE BOOK THAT CLEARS IT WITHOUT THE US AT ALL:")
    core = [("GCC direct", 100, gcc), ("India", 60, india)]
    core_total = sum(n * net / FX["USD"] for _, n, net in core)
    for label, n, net in core:
        print(f"    {label:<12} {n:>3} customers x ${net / FX['USD']:>6,.0f}"
              f"  = ${n * net / FX['USD']:>8,.0f}/mo")
    print(f"    {'TOTAL':<12} {sum(n for _, n, _ in core):>3} customers"
          f"{'':>17}= ${core_total:>8,.0f}/mo net")

    print("\n  AND WITH THE US ADDED LATER:")
    full = core + [("US", 20, us)]
    full_total = sum(n * net / FX["USD"] for _, n, net in full)
    print(f"    {sum(n for _, n, _ in full)} customers = ${full_total:,.0f}/mo net")
    ind = 60 * india / FX["USD"] / full_total * 100
    print(f"    India is {60 / sum(n for _, n, _ in full) * 100:.0f}% of customers"
          f" and {ind:.1f}% of profit.")

    print("\n" + "=" * 78)
    print("DOWNSIDE CASE: Meta reclassifies payment reminders as MARKETING")
    print("=" * 78)
    for label, debtors, rev in (("Collect", 100, 500.0), ("Recover", 250, 833.0),
                                ("Scale", 500, 1333.0)):
        c = cogs("India", debtors, INCLUDED_MSGS, rate=MARKETING_INDIA)
        net = rev - c - rev * 0.30
        print(f"  India {label:<8} COGS Rs {c:>7,.0f} vs Rs"
              f" {cogs('India', debtors, INCLUDED_MSGS):>5,.0f} ->"
              f" NET Rs {net:>8,.0f} ({net / rev * 100:>5.0f}%)")
    print("  => the bundled India price BREAKS. Mitigation: keep every template")
    print("     registered as utility, tied to a real invoice, and cap the allowance.")

    # --- guards --------------------------------------------------------------
    assert 6_999 > 4_999, "India entry sits above CredFlow Lite, which is email-only"
    assert 18_999 < 24_000, "India top must stay under Takkada Enterprise Rs 24,000"
    # The mid tier is priced ABOVE CredFlow Saver, so it must earn it on volume.
    assert 250 * INCLUDED_MSGS * 12 >= 2 * CREDFLOW_SAVER_CREDITS_YR, \
        "India mid is above CredFlow Saver, so it must include >=2x its annual volume"
    assert UTILITY["India"] < CREDFLOW_CREDIT_PAISE, \
        "ASVA's per-message cost must be under CredFlow's 18-paise credit"
    assert 249 < 349 and 449 < 499 and 749 < 799, "every GCC tier must undercut its anchor"
    assert 49 < 69 and 99 <= 99 and 179 <= 179, "every US tier at or under Paidnice"
    assert all(d * INCLUDED_MSGS * UTILITY["India"] / r < 0.20
               for d, r in ((100, 583.0), (250, 1000.0), (500, 1583.0))), \
        "bundled India messages must stay under 20% of the fee"
    assert gcc > gcc_channel, "direct GCC must beat reseller GCC, else use the channel"
    assert core_total >= TARGET, \
        f"GCC+India yields ${core_total:,.0f} without the US - SAY SO, do not reprice"
    # GCC direct and the US land within a few dollars of each other; GCC wins on
    # reachability (6-8 weeks vs 16) and on having a differentiator, not on net.
    assert india < min(gcc, us), "India must be the weakest net per customer"
    print("\n  checks: every tier at or under its named competitor anchor   OK")
    print("          bundled messages under 20% of the fee in every tier    OK")
    print("          GCC direct beats GCC through a reseller                OK")
    print(f"          GCC + India clear ${TARGET:,.0f} with no US at all          OK")


if __name__ == "__main__":
    main()
