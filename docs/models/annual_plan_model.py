"""ASVA India plans, WhatsApp messages INCLUDED and capped: does Lakshya's plan work?

His plan (5 Nov 2026), all yearly + 18% GST:
  Lite    Rs 7,999   500 messages a month   (up to 100 active parties)
  Collect Rs 10,999  1,500 a month          (up to 250)
  Recover Rs 14,999  3,000 a month          (up to 500)
  Add-on  Rs 399 for 1,000 more messages. 15-day free trial.

Billing "under us": each shop keeps its own WhatsApp account (coexistence, own
number) and signs up through ASVA; a Solution Partner's credit line pays Meta
(Multi-Partner Solution) and bills ASVA. ASVA is liable for every message, so the
monthly cap - already enforced in app/services/whatsapp.py - is what bounds cost.

Resellers: the shop pays an optional Rs 2,999 assisted setup, 100% to the
reseller, plus a share of each year. Lite is direct-only.

Run: python -I annual_plan_model.py
"""

PLANS = [  # name, yearly Rs, active parties, monthly message allowance
    ("Lite", 7999, 100, 500),
    ("Collect", 10999, 250, 1500),
    ("Recover", 14999, 500, 3000),
]
ADDON_PRICE, ADDON_MSGS = 399, 1000
AI_PER_MONTH = 40             # Rs, Gemini reply classification
INFRA_AT_100 = 85             # Rs/shop/month at 100 shops (economics doc)
GATEWAY = 0.02                # Razorpay standard; 0 by bank transfer / UPI
MSG_RATE = 0.145              # Rs/utility message via a partner's credit line (AiSensy's published rate)
MSG_RATE_HIGH = 0.204         # Meta Rs 0.115 + $0.001 markup
MSG_RATE_OWN = 0.115          # once ASVA is a Solution Partner itself
EXPECTED_PER_PARTY = 3        # product guardrail
TRIAL_CAP = 500               # messages a 15-day trial may send
SETUP_FEE = 2999              # optional assisted setup, same on every tier, 100% to the reseller
RENEWAL_SHARE = 0.10          # decided 5 Nov: 10% of every year, every tier
PARTNER_PLANS = ("Lite", "Collect", "Recover")
EMAIL_PER_MSG = 0.009         # Rs, Amazon SES at $0.10 per 1,000 - for the Basic question

CREDFLOW_SAVER = (9999, 7000)        # Rs/yr, SMS+IVR credits/yr
TAKKADA = {"Copilot": 9000, "Enterprise": 24000}
BUSY_ADDON_ONE_TIME = (2900, 3900)


def year_net(price, msgs_month, share, rate=MSG_RATE):
    return (price - msgs_month * 12 * rate - 12 * (AI_PER_MONTH + INFRA_AT_100)
            - price * GATEWAY - price * share)


def three_year(price, msgs_month, y1_share):
    return (year_net(price, msgs_month, y1_share)
            + 2 * year_net(price, msgs_month, RENEWAL_SHARE)) / (3 * price)


def main():
    y1 = RENEWAL_SHARE                      # 10% in year one too: Rs 2,999 setup is the upfront reward
    for share in (0.20, 0.15, 0.10):        # why not more: 3-year partner margin at each first-year share
        worst3 = min(three_year(p, n * EXPECTED_PER_PARTY, share) for _, p, n, _ in PLANS)
        print(f"  first-year share {share:.0%}: lowest 3-year partner margin {worst3:.0%}")
    print()

    print(f"{'plan':<8}{'yearly':>8}{'msgs/mo':>8}{'expected':>9}"
          f"{'direct':>15}{'partner yr1':>15}{'3-yr partner':>14}{'worst case':>12}")
    for name, price, parties, cap in PLANS:
        exp = parties * EXPECTED_PER_PARTY
        d = year_net(price, exp, 0)
        share = y1 if name in PARTNER_PLANS else 0
        worst = year_net(price, cap, share, MSG_RATE_HIGH)
        partner = (f"{year_net(price, exp, y1):>8,.0f} ({year_net(price, exp, y1)/price:.0%})"
                   f"{three_year(price, exp, y1):>13.0%}" if share else f"{'direct only':>15}{'':>14}")
        print(f"{name:<8}{price:>8,}{cap:>8,}{exp:>9,}{d:>8,.0f} ({d/price:.0%}){partner}{worst:>12,.0f}")
        assert d / price >= 0.70, f"{name}: direct margin under 70%"
        assert worst > 0, f"{name}: loses money if every shop hits its cap"

    print(f"\nReseller terms (decided): Rs {SETUP_FEE:,} setup on every tier + {y1:.0%} of every year.")
    for name, price, *_ in PLANS:
        print(f"  {name}: Rs {SETUP_FEE + price * y1:,.0f} at signing, Rs {price*RENEWAL_SHARE:,.0f} a year after")

    for rate, label in ((MSG_RATE, "partner markup"), (MSG_RATE_HIGH, "high markup"),
                        (MSG_RATE_OWN, "as a Solution Partner")):
        cost = ADDON_MSGS * rate
        keep = ADDON_PRICE - cost - ADDON_PRICE * GATEWAY
        print(f"Add-on Rs {ADDON_PRICE} / {ADDON_MSGS:,} msgs at {label}: costs Rs {cost:,.0f}, keeps Rs {keep:,.0f} ({keep/ADDON_PRICE:.0%})")
    print(f"Worst-case cost of one 15-day trial capped at {TRIAL_CAP} messages: Rs {TRIAL_CAP * MSG_RATE_HIGH:,.0f}")

    # The Rs 3,999 email-only Basic tier he asked about (not offered - see the spec)
    basic = 3999
    for label, infra in (("at 100 shops", INFRA_AT_100), ("at today's ~15 shops", 3690 / 15)):
        keep = basic - 100 * 5 * 12 * EMAIL_PER_MSG - 12 * (AI_PER_MONTH + infra) - basic * GATEWAY
        print(f"Basic Rs {basic:,} email-only {label}: keeps Rs {keep:,.0f} ({keep/basic:.0%})")

    collect = next(p for p in PLANS if p[0] == "Collect")
    per_msg = collect[1] / (collect[3] * 12)
    print(f"Collect: Rs {per_msg:.2f} per included message vs CredFlow Saver Rs {CREDFLOW_SAVER[0]/CREDFLOW_SAVER[1]:.2f} a credit")

    assert per_msg < CREDFLOW_SAVER[0] / CREDFLOW_SAVER[1]
    assert all(p[1] < TAKKADA["Enterprise"] for p in PLANS)
    assert BUSY_ADDON_ONE_TIME[0] <= SETUP_FEE <= BUSY_ADDON_ONE_TIME[1]
    assert all(three_year(p, n * EXPECTED_PER_PARTY, y1) >= 0.60 for _, p, n, _ in PLANS), "3-yr partner >= 60%"
    assert all(SETUP_FEE + p[1] * y1 > 2997 for p in PLANS if p[0] in PARTNER_PLANS), "resellers paid more upfront"
    assert ADDON_PRICE - ADDON_MSGS * MSG_RATE_HIGH > 0, "add-on profitable even at the high markup"
    print("\nchecks: direct >= 70%, worst case profitable, 3-yr partner >= 60%, more message per rupee than "
          "CredFlow, under Takkada Enterprise, setup fee in the Busy add-on band, resellers paid more "
          "upfront, add-on profitable  OK")


if __name__ == "__main__":
    main()
