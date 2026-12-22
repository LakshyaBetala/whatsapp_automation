# ASVA Accounts Desk v7: v6 with every round-4 fix

Date: 12 December 2026. Builds on v6 (PLAN-2026-12-12-asva-managed-v6.md); everything not listed here is unchanged. v4's five legal fixes are preconditions.

## 1. Who posts: the shop's own CA, inside ASVA
- **Draft:** entries are drafted in **ASVA's review queue, not in Tally**. No optional vouchers, so there is no question of bulk regularising in Tally.
- **Associate:** reviews each draft.
- **CA or accountant:** a named reviewer on the shop's side (usually the shop's CA, or the accountant if there is one) approves each entry in ASVA. They can approve several at once only when each row is shown on screen (ledger, GST rate, amount, source document).
- **Post:** only then does the desktop agent post a **regular** voucher, tagged "ASVA, approved by <name>, <time>".
- **Who carries the GST responsibility:** the person who approves, not Almmatix.
- **The CA's fee:** a fixed review-and-post fee (typically ₹2-4k a month, set by the CA) is billed by the CA directly to the shop. This is a normal client-to-CA engagement: no fee-sharing and no commission. We quote it to the owner as one monthly total, "ASVA ₹12,000 + your CA's review fee".
- **Weekly approval deadline:** the shop's reviewer clears the queue every 7 days. If two weeks in a row are missed, the guarantee is void for that period, and the owner is told before that happens.

## 2. Enforced in code, with tests
- **Posting without approval is impossible.** The agent posts only a voucher with an approval record from a shop-side reviewer login. Associates' logins cannot approve; a test proves it.
- **Filed GST periods are blocked.** A draft dated in a GST period already filed (a closed-period flag set by the CA) is refused. A re-dated version needs explicit approval and carries a visible flag.
- **Entries made by the shop are never altered or deleted.** Every ASVA voucher can be reversed from a log.
- **Bank and GST data:** raw bank files are deleted within 24 hours, and only matched rows are kept. The GSTR-2B JSON is uploaded by the shop or its CA. No portal credentials are ever held.

## 3. Scope, stated plainly
- **Included:** purchase entries, receipt entries, bank reconciliation, GSTR-2B mismatch list, reminders and calls, the Monday report.
- **Excluded:** sales billing at the counter, e-way bills, cheque deposits, cash tally, bank visits.
- **Positioning:** "This is the back-office half of an accounts executive. Your billing person keeps the counter." Priced against a part-time junior plus overdue risk, not a full executive.

## 4. Price
| Plan | Vouchers a month | Monthly (+GST) | Setup (refundable, 90-day guarantee) |
|---|---|---|---|
| Accounts Desk | up to 300 | ₹12,000 | ₹14,999 |
| Accounts Desk Plus | 300-600 | ₹17,000 | ₹19,999 |

- **Annual prepay:** 1 month free. This blunts the "stopgap until we hire" churn.
- **Billing:** month 1 by invoice and UPI. Then AutoPay for the ₹12k plan, eNACH for Plus.
- **Conversion fee (replaces the non-solicit):** if the shop hires our associate within 12 months, it pays 2 months of that associate's salary. The associate's own contract has no restraint after they leave (Section 27).

## 5. Fixed costs only after scale
- **Adarsh:** paid **₹500 per active shop per month** for training material and checklists. No flat fee, and his firm does no client work.
- **Desk Lead:** the founder acts as Desk Lead until **15 shops**. A Desk Lead (₹28,750 with on-costs) is hired only then.
- **First associate:** hired after **2 shops have paid** month 1 (not 4). Founder hours go to selling and building, not to entering vouchers.

## 6. Calling and outreach
- **Service calls to the shop's customers:** from a 1601-series number (TRAI Aug 2026 direction for non-financial sectors), with Almmatix registered on DLT as the principal entity, "calling on behalf of <shop>", 10:00-13:00, with a weekly cap per customer and a do-not-call list.
- **Sales outreach to new shops found through job posts:** by email or the job platform's own messaging, never from the service number.

## 7. Shop agreement (signed before go-live)
- Prepare-only scope; the shop's reviewer approves before anything is posted.
- Liability capped at 3 months' fees.
- The shop must review before approving, and must meet the weekly approval deadline.
- DPDP terms: 24-hour breach notice; sub-processors named (Meta, Supabase, Gemini); students and associates are Almmatix personnel.
- Professional indemnity insurance bound before the first live shop. Get a quote now and replace the ₹600 compliance line with the real premium.

## 8. Ramp (monthly, ex-GST, average fee ₹14,000)
Variable cost per shop is about ₹4,800: partner ₹700, bad debt ₹840, training ₹270, AI and tooling ₹600, server ₹400, compliance and professional indemnity ₹600, churn ₹900, Adarsh ₹500. An associate costs ₹18,400 per 5 shops.

| Shops | Revenue | Associates | Desk Lead | To founder (includes founder doing QA and lead work) |
|---|---|---|---|---|
| 2 | 28,000 | 18,400 | founder | about 0 |
| 5 | 70,000 | 18,400 | founder | about 27,600 |
| 10 | 1,40,000 | 36,800 | founder | about 55,200 |
| 15 | 2,10,000 | 55,200 | 28,750 | about 54,000 |
| 20 | 2,80,000 | 73,600 | 28,750 | about 81,600 |
| 25 | 3,50,000 | 92,000 | 28,750 | about 1,09,000 |

- ₹1 lakh a month at about 24 shops.
- Cash: the only fixed outlay before revenue is the first associate after 2 paid shops, about ₹18k a month, which those 2 shops cover.

## 9. Gates (unchanged from v6, plus one)
- **31 January:** 3 refundable setups paid (at least 2 for the Accounts Desk, at least 1 found through a job post), and **at least 1 shop's CA agrees in writing** to the review-and-post role.
- **Day 60:** under 25 associate hours per small shop a month; error rate in reviewed drafts under 2%; weekly approval deadline met on 80% of weeks.
- **Day 90:** guarantee met on 2 of 3 shops; no GST notice traced to a draft.
