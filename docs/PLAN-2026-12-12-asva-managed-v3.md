# ASVA Managed v3: redesigned to fix what the critics scored down

Date: 12 December 2026. Replaces v2. Nothing is built, sold or signed yet.

## The five changes from v2

1. **No percentage fee. Sell the outcome as a guarantee.**
   - Flat monthly fee by shop size, plus a one-time setup fee.
   - Guarantee: "If the overdue money older than 60 days hasn't dropped by 20% at day 90, month 3 is free."
   - Both numbers come from Tally: outstanding by bill age, the same ageing ASVA already reads.
   - This removes "1% of my own money", the attribution fights, and the risk that Meta sees a contingency-fee collector.
   - The result is still what's sold, but as a guarantee rather than a commission.

2. **Bigger shops only.**
   - Who: ₹50 lakh+ outstanding, 120+ credit customers, an accountant who enters receipts weekly. That is like Rishab (176 customers) and Supreme (286), not the 53-customer shops.
   - Why: these shops already pay or need a collection person at ₹15-20k a month, so ₹5-9k is clearly cheaper.

   | Plan | Outstanding | Monthly | Setup (one time) |
   |---|---|---|---|
   | Desk | ₹50L-1Cr | ₹5,000 | ₹9,999 |
   | Desk Plus | ₹1Cr-2.5Cr | ₹8,000 | ₹14,999 |

   All prices + GST. Maximum ₹9,440 with GST, so it fits under the UPI AutoPay limit.

3. **Partners sell; Almmatix delivers.**
   - CA firms (starting with Adarsh's network) and Tally partners sell it.
   - The partner keeps 60% of the setup fee (₹6,000-9,000 per shop, the deal size they already handle) plus 10% of the monthly fee.
   - This answers "who are you?" with someone the owner already trusts, and it makes the cost of finding a shop about zero, because setup pays for it.

4. **AI does the routine work; people handle only the exceptions.**
   - **Build 1, auto-reconciliation:** the accountant uploads the bank statement (CSV or PDF) weekly, or forwards bank SMS. ASVA matches UPI/NEFT credits to customers and bills by amount, UTR, name and date. Only the unmatched ones go to a person.
   - **Build 2, auto-triage:** replies are already classified by intent.py. Promises, "paid" claims and disputes are filed automatically. A person sees only low-confidence items.
   - **Build 3, an exception queue per associate**, with scoped logins, an audit log and no export.
   - Target: under 12 minutes per shop a day after month 2, so one person covers 20-25 shops.

5. **Staffing: a cell is 1 full-time Desk Lead plus 2 part-time student associates per 25 shops.**
   - **Desk Lead:** a recent graduate, ideally a DoItForMe student who has just finished, at ₹22,000 a month. Works 10:00-18:00 and makes the calls, as the shop's accounts staff, with written authority and a disclosed name.
   - **Students:** contractors at ₹8,000 a month, 4-7 pm. They do setup, data cleanup, exception queues and Monday reports.
   - Students still get paid experience, but the calls and anything time-critical sit with someone full-time.
   - A student who does well becomes the next cell's Desk Lead.

## Economics (per shop per month, average plan mix ₹6,200)

| Line | ₹ |
|---|---|
| Fee (mix of 70% Desk, 30% Desk Plus) | 5,900 |
| Partner 10% of monthly | -590 |
| Bad debt, failed debits, guarantee refunds (8%) | -470 |
| Cell staff (₹22k + 2×₹8k = ₹38k ÷ 25 shops) | -1,520 |
| Staff churn and retraining | -250 |
| AI, server, Supabase (the shop pays Meta directly) | -400 |
| Compliance and calling number | -200 |
| Founder QA (the Desk Lead does first-line QA) | -300 |
| **Contribution** | **about 2,170** |

- Setup fee: we keep 40%, ₹4,000-6,000, which covers onboarding (4-8 student hours) and leaves the cost of finding a shop near zero.
- Ramp: a cell loses about ₹25k a month until about 12 shops. The pilot runs without a Desk Lead (founder calls), so there is no hired cost until 8+ shops.
- ₹1 lakh a month to the founder needs about 46 shops (2 cells).
- With Order Desk added later at ₹2,000 flat, and AI exceptions falling so one cell covers 35 shops, it needs about 30 shops.

## What stays from v2
- Never use the words "collection" or "recovery". Messages stay the shop's own payment reminders on the Cloud API, and no shop runs on Baileys.
- The owner taps to confirm every payment and approves every letter. Money never touches Almmatix.
- The data contract: Almmatix tells the shop within 24 hours of a breach, sub-processors are named, students are Almmatix personnel.
- Month 1 is paid by UPI against an invoice. AutoPay starts at month 3, with eNACH as the fallback.
- Order Desk: a flat add-on only after 10 shops have stayed 3 months. No sales outreach and no stock workflow.

## Pilot (Jan to Mar)
- **Shops:** Rishab plus 2 big old shops (Supreme 286 customers, G AND G 124), sold with Adarsh present.
- **Proof before price:** show each owner, on their own Tally ageing, what we would work on.
- **Build first:** auto-reconciliation, scoped logins, the guarantee report.
- **Pass if:**
  - 2 of 3 pay month 2;
  - overdue money older than 60 days falls 20% by day 90 on at least 2 shops;
  - under 15 minutes per shop a day by week 8;
  - at least 1 CA or Tally partner signs a referral.

## Risks still open
- Bank statement uploads depend on the accountant. Fallback: weekly manual matching by a student.
- The guarantee can cost money on shops whose customers are truly broke. The size limits reduce this.
- Bigger shops are fewer and harder to reach. The partners are the bet.
- Founder time: the pilot needs about 10 hours a week from the founder for 10 weeks, alongside the CA mock (90-day rule to 3 Mar).
