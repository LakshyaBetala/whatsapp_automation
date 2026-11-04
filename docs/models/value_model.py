"""ASVA value model: answers 'does month 2 still justify the price?'

Month 1 recovers an aged backlog (a one-time stock). Months 2+ hold DSO down
(a recurring flow). The flow is the thing worth a subscription, and it does not
decay, because outstanding refills every month from new credit sales.

CORRECTION 2 Nov 2026: RISHAB's outstanding is Rs 40 lakh, not the Rs 5.13 crore
recorded in SYSTEM-2026-11-01.md section 15. That figure is wrong (most likely
synthetic OB bills, or counted across the whole fleet). Every number below uses
Rs 40 lakh. The earlier 86x ROI claim was an artefact of the bad input.

Run: python -I value_model.py
"""

OWNER_HOUR = 500.0      # Rs value of an owner-hour spent chasing
AGED_RECOVERY = 0.12    # share of the overdue pile ASVA converts in month 1
DSO_GAIN = 0.20         # DSO reduction ASVA holds, as a fraction

# Rs per unit of foreign currency, Nov 2026
FX = {"INR": 1.0, "AED": 24.2, "USD": 89.0}


def model(name, outstanding, dso_0, overdue_share, calls_per_day, price,
          ccy="INR", carry_rate=0.13):
    """outstanding is in Rs. carry_rate: local cost of working capital.
    India OD ~13%, GCC ~7%, US ~9%."""
    rate = FX[ccy]
    sales_m = outstanding * 30.0 / dso_0
    dso_1 = dso_0 * (1 - DSO_GAIN)
    freed = sales_m * (dso_0 - dso_1) / 30.0

    m1 = outstanding * overdue_share * AGED_RECOVERY
    carry_m = freed * carry_rate / 12.0
    hours_m = calls_per_day * 2 / 60.0 * 26
    # an owner-hour is worth more in a richer market; scale by FX
    time_m = hours_m * OWNER_HOUR * (rate if ccy != "INR" else 1.0)
    recurring = carry_m + time_m
    price_inr = price * rate

    print(f"\n{'='*64}\n{name}\n{'='*64}")
    print(f"  outstanding              Rs {outstanding:>13,.0f}")
    print(f"  implied credit sales/mo  Rs {sales_m:>13,.0f}")
    print(f"  DSO                      {dso_0:.0f} -> {dso_1:.0f} days")
    print(f"  working capital freed    Rs {freed:>13,.0f}  (permanent)")
    print(f"  MONTH 1  one-off         Rs {m1:>13,.0f}")
    print(f"  MONTH 2+ carry saved     Rs {carry_m:>13,.0f}")
    print(f"           time saved      Rs {time_m:>13,.0f}  ({hours_m:.0f} h)")
    print(f"           RECURRING/mo    Rs {recurring:>13,.0f}")
    print(f"  price                    {ccy} {price:>12,.0f}  (Rs {price_inr:,.0f})")
    print(f"  price as % of value      {price_inr/recurring*100:>13.1f}%")
    print(f"  recurring ROI            {recurring/price_inr:>13.1f}x")
    print(f"  justified @ 10% of value {ccy} {recurring*0.10/rate:>12,.0f}")
    return recurring, price_inr


def main():
    # --- India. RISHAB is the only real datapoint: Rs 40 lakh, corrected.
    r_val, r_price = model(
        "RISHAB TRADING, India (live customer, CORRECTED to Rs 40L)",
        40_00_000, 75, 0.85, 12, 1499)

    model("India small shop", 12_00_000, 60, 0.60, 6, 999)
    model("India large distributor", 2_00_00_000, 85, 0.85, 30, 3999)

    # --- GCC. Same Tally, same WhatsApp, no new integration at all.
    # A Dubai wholesale trader carrying AED 1.5M on 70-day terms.
    model("Dubai wholesale trader (AED 1.5M outstanding)",
          1_500_000 * FX["AED"], 70, 0.60, 12, 499, ccy="AED", carry_rate=0.07)

    # --- US. Avg small business is owed $17.7k (Intuit 2026). Value is LABOUR,
    # not carry: DSO is ~29-38 days, so there is little interest to save.
    model("US small business ($17.7k owed)",
          17_700 * FX["USD"], 38, 0.59, 4, 199, ccy="USD", carry_rate=0.09)
    model("US mid business ($120k owed)",
          120_000 * FX["USD"], 45, 0.59, 10, 399, ccy="USD", carry_rate=0.09)

    print(f"\n{'='*64}\nThe decay question\n{'='*64}")
    print("  Month 1 one-off is large but NOT the reason to keep paying.")
    print("  Months 2+ are a flow: outstanding refills from new credit sales,")
    print("  so holding DSO down is permanent work with permanent value.")
    print("  Stop ASVA -> DSO drifts back -> the freed capital re-locks.")

    # Guard: the corrected India price must sit in a defensible band, 5-20x.
    roi = r_val / r_price
    assert 5 <= roi <= 20, f"RISHAB ROI {roi:.1f}x outside defensible 5-20x band"
    print(f"\n  check: RISHAB ROI {roi:.1f}x is inside the 5-20x band  OK")
    print("  => Rs 1,499 is close to correctly priced for a Rs 40 lakh shop.")


if __name__ == "__main__":
    main()
