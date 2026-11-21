"""Sales + Collections bundle: what it costs to run per shop, and what it can sell for.

Proposal from 21 Nov 2026 (Order Desk on top of today's collections plans). Nothing
here is decided; the point is to see whether a Rs 25-30k/year bundle holds a 70%+
direct margin once order replies, order AI and extra support are paid for.

Reuses the per-message, AI, infra and gateway costs from annual_plan_model.py so the
two models cannot drift apart.

Run: python -I sales_bundle_model.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from annual_plan_model import (AI_PER_MONTH, GATEWAY, INFRA_AT_100,  # noqa: E402
                               MSG_RATE, MSG_RATE_HIGH, RENEWAL_SHARE, EXPECTED_PER_PARTY)

# --- assumptions this model adds (all labelled guesses unless noted) ---
RECOVER = (14999, 500, 3000)        # collections tier inside the bundle: Rs/yr, parties, msg cap
SALES_ADDON = 14999                 # Sales alone; at 12,000 buying Recover + Sales would undercut the bundle
ORDERS_PER_DAY = 30                 # typical credit-selling wholesaler (guess)
ORDERS_PER_DAY_BUSY = 130           # busy shop, worst case
REPLY_PER_ORDER = 1                 # one "order noted" after the owner confirms
FREE_SERVICE = 1000                 # Meta free service replies / number / month (secondary sources)
AI_PER_ORDER = 0.0                  # code reads orders (order_match.py); no AI call per order
EXTRA_INFRA = 15                    # Rs/shop/month for stock items, aliases, orders (guess)
SUPPORT_COLLECT = 50                # Rs/shop/month: Rs 25,000 support salary / 500 shops (memory)
SUPPORT_BUNDLE = 100                # order matching doubles support load (guess)
PHOTO_INDEX_ONCE = 90               # Rs, 10,000 designs x ~$0.0001 (secondary price listing)
FIXED_AT_100 = 8150                 # Rs/month, all shops: box, disk, network, Supabase Pro (Oct economics)

BUNDLE_PRICES = (24999, 27999, 29999)
ONBOARDING = 9999                   # one-time, Day 0 done for you (proposal); a partner keeps it
DAY0_HOURS_DIRECT = 3               # ASVA runs Day 0 on a video call; practice orders do step 5
STAFF_PER_HOUR = 150                # Rs: Rs 25,000 a month support salary / ~170 hours


def monthly_cost(orders_per_day, reminders, rate, billed_free=True):
    replies = orders_per_day * 30 * REPLY_PER_ORDER
    billed = max(0, replies - FREE_SERVICE) if billed_free else replies
    return (reminders * rate + billed * rate
            + AI_PER_MONTH + orders_per_day * 30 * AI_PER_ORDER
            + INFRA_AT_100 + EXTRA_INFRA + SUPPORT_BUNDLE)


def year_net(price, orders_per_day, reminders, rate=MSG_RATE, share=0.0, billed_free=True):
    return price - 12 * monthly_cost(orders_per_day, reminders, rate, billed_free) \
        - price * GATEWAY - price * share


def main():
    _, parties, cap = RECOVER
    expected = parties * EXPECTED_PER_PARTY
    print(f"{'bundle Rs/yr':>13}{'direct':>17}{'via partner':>17}{'busy shop':>15}{'worst case':>13}")
    for price in BUNDLE_PRICES:
        d = year_net(price, ORDERS_PER_DAY, expected)
        p = year_net(price, ORDERS_PER_DAY, expected, share=RENEWAL_SHARE)
        busy = year_net(price, ORDERS_PER_DAY_BUSY, expected)
        # worst: every reminder at the cap, busy orders, every reply billed, high markup
        worst = year_net(price, ORDERS_PER_DAY_BUSY, cap, MSG_RATE_HIGH, RENEWAL_SHARE, billed_free=False)
        print(f"{price:>13,}{d:>9,.0f} ({d/price:.0%}){p:>9,.0f} ({p/price:.0%})"
              f"{busy:>9,.0f} ({busy/price:.0%}){worst:>13,.0f}")
        assert d / price >= 0.70, f"{price}: direct margin under 70%"
        assert worst > 0, f"{price}: loses money in the worst case"

    mid = BUNDLE_PRICES[1]
    per_month = year_net(mid, ORDERS_PER_DAY, expected) / 12
    print(f"\nAt Rs {mid:,}: about Rs {per_month:,.0f} a month kept per direct shop.")
    print(f"Fixed cost at 100 shops (Rs {FIXED_AT_100:,}/month) is covered by "
          f"{-(-FIXED_AT_100 // per_month):.0f} bundle shops.")
    for shops in (25, 50, 100):
        print(f"  {shops:>3} bundle shops: Rs {shops * mid / 1e5:,.1f} lakh a year in subscriptions, "
              f"plus Rs {shops * ONBOARDING / 1e5:,.1f} lakh one-time onboarding")
    print(f"Rs 10 lakh a month needs about {-(-1_000_000 * 12 // mid):,.0f} bundle shops.")

    alone = year_net(SALES_ADDON, ORDERS_PER_DAY, 0)
    print(f"\nSales alone at Rs {SALES_ADDON:,}: keeps Rs {alone:,.0f} ({alone/SALES_ADDON:.0%}).")
    print(f"Photo index for 10,000 designs: about Rs {PHOTO_INDEX_ONCE}, once.")

    day0 = DAY0_HOURS_DIRECT * STAFF_PER_HOUR
    y1 = year_net(mid, ORDERS_PER_DAY, expected) + ONBOARDING - day0
    print("")
    print(f"Sold direct (no partner): Day 0 costs about Rs {day0:,} of staff time against "
          f"Rs {ONBOARDING:,} charged. Year one keeps Rs {y1:,.0f}.")
    for opd in (ORDERS_PER_DAY, ORDERS_PER_DAY_BUSY):
        replies = opd * 30
        print(f"  {opd} orders a day: {replies:,} replies a month, "
              f"{max(0, replies - FREE_SERVICE):,} past the included {FREE_SERVICE:,} (metered)")
    assert alone / SALES_ADDON >= 0.70, "Sales alone under 70%"
    print("\nchecks: bundle direct >= 70% at every price, worst case profitable, sales alone >= 70%  OK")


if __name__ == "__main__":
    main()
