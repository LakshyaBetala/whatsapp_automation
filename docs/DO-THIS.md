# DO THIS

One page. Open it every morning. **Updated 5 November 2026 - this replaces every
earlier version of this page.**

---

## The decision

**Continue ASVA. Prove it in India first. The UAE comes after.**

- ASVA is not dead. 13 of 14 shops left because **messages didn't arrive** (46%
  delivery), not because they rejected the product. The reply handling - the
  part people pay for - has never been seen working by a customer.
- The e-invoicing tool idea (4 Nov) **is** dead - TallyPrime 7.2 already does it.
  That was a side idea, never ASVA.
- "Just sending reminders" is free inside Tally and Zoho. **ASVA is sold on the
  replies:** *Tally sends the reminder. ASVA handles what happens next.*

## The 12 weeks (9 November 2026 - 29 January 2027)

| Weeks | What | Done when |
|---|---|---|
| **1-4** | Fix the website first (remove "recovery agent", fix the "Rs 0L+" placeholders). Then move WhatsApp sending onto the **official Meta API**, on your server, always on | Your paying customer runs on it |
| **5-6** | Measure sending - change nothing in it. Meanwhile build the free **Money Stuck Report** upload page (sales kit section 7) | **95%+ delivered for 14 days straight** |
| **7-8** | Call all **13 shops that left**. Start messaging the **82 Tally resellers** with the free report | 5 of the 13 agree to try |
| **9-12** | Run their trials. Day-30 call: *"Will you pay?"* Keep messaging resellers and the 1,046 leads (20 a day) | Their answer |

Sales kit (WhatsApp cost, Meta steps, reseller terms, messages, leads):
`PLAN-2026-11-05-india-sales-kit.md`.

## Week 12 decision (29 January 2027)

| Result | Do |
|---|---|
| **3+ of the 13 paying** | ASVA works. Start `PLAN-2026-11-05-uae-16-weeks.md` with them as proof |
| **1-2 paying** | Ask them what's missing. Fix it. Decide again in 8 weeks |
| **0 paying** | **Stop ASVA.** 13 real users said no to a working product |

## Rules for these 12 weeks

- No UAE work. No new ideas. **Pricing decided 5 Nov** (`PLAN-2026-11-05-bundled-messaging.md`):
  yearly + GST, WhatsApp messages included - Lite Rs 7,999 (500 msgs/month),
  Collect Rs 10,999 (1,500), Recover Rs 14,999 (3,000); add-on Rs 399 for 1,000;
  15-day trial capped at 500 messages. Existing customers keep their price.
- Resellers: Rs 2,999 setup on every tier (shop pays, 100% to the reseller)
  + 10% of every year, every tier. Self-serve setup is free. No email-only tier.
- Before the first new-price trial converts: trial-end and renewal messages must
  quote yearly prices (spec: `superpowers/specs/2026-11-05-pricing-caps-video-design.md`).
- Messages are billed under ASVA through a Meta Multi-Partner Solution: call
  Interakt, Gupshup and AiSensy with the four questions in that doc this week.
- Messages go from the **owner's own number** via Meta's coexistence flow - the owner
  keeps using the WhatsApp Business app on their phone. They must be on WhatsApp
  Business (not personal WhatsApp) and open the app at least every 13 days.
- Never put a discount or "try ASVA" line inside a reminder - it turns the message
  into "marketing" at 7.5x the price.
- Charge the 13 shops what they paid before.
- Never describe ASVA as "debt collection" or "recovery" - WhatsApp's policy bans it.

## This week (9-13 November)

0. **Put the new website live.** It is committed and pushed to GitHub (e9a3fb9) but
   Cloudflare refused the deploy: wrangler on this laptop is logged in as
   lakshbetala15@gmail.com, and tryasva.com lives in the **Almmatix** Cloudflare
   account. In `C:\Users\laksh\asva-website` run `npx wrangler logout`, then
   `npx wrangler login` **as the Almmatix account**, then
   `npx wrangler@4 pages deploy . --project-name asva --branch main`.
   Then run migrations **065 and 066** in Supabase and deploy the app, so the new
   prices, caps and add-ons apply to new shops.
   From then on, answer every "free Money Stuck Report" request by hand within a
   working day, and every "partner program" message the same day.
1. Register the business (Almmatix LLP + GST) - Meta verification needs it.
2. Start Meta business verification (takes up to 10 working days).
3. Start the Meta Cloud API connection (plan: `AUDIT-2026-11-05-uae.md` section 6, item 7).
4. Tell your paying customer what's changing and why.
5. Make the list of the 13 shops that left: name, owner, phone, why they said they left.
