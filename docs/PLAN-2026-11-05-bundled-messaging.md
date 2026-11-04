# Bundled WhatsApp messages: pricing, billing under ASVA, and the signup flow

**Date:** 5 November 2026. **Model:** `docs/models/annual_plan_model.py` (self-checking).
**Supersedes:** the reseller terms and "shop pays Meta" line in
`PLAN-2026-11-05-india-sales-kit.md` section 3-4.

---

## 1. The pricing (Lakshya's plan) - it works

All yearly, + 18% GST. 15-day free trial.

| Plan | Yearly | Messages a month | Active debtors | ASVA keeps, direct | Worst case* |
|---|---|---|---|---|---|
| Lite | **Rs 7,999** | 500 | 100 | 73% | still profitable |
| Collect | **Rs 10,999** | 1,500 | 250 | 72% | still profitable |
| Recover | **Rs 14,999** | 3,000 | 500 | 71% | still profitable |
| Add-on | **Rs 399** | +1,000 | - | 47-69% | - |

*Every shop sends its full allowance every month, at the higher partner markup,
through a reseller.

Why the prices hold against competitors:
- Collect is **Rs 0.61 per included message**; CredFlow Saver is **Rs 1.43 per
  credit** (Rs 9,999 for 7,000 SMS/IVR credits a year).
- Recover equals CredFlow Premium (Rs 14,999) and sits far under Takkada
  Enterprise (Rs 24,000).
- Takkada includes messages too, but from a **shared** number; your own number is
  their paid add-on. ASVA includes both.

### Three adjustments

1. **Reseller terms: Rs 2,999 assisted setup (the shop pays, 100% to the reseller)
   plus 10% of every year.** At these prices, 20% of year one drops the 3-year
   margin under 60%; 10% keeps it at 61-62%. The reseller still gets **Rs 4,099
   (Collect) or Rs 4,499 (Recover) at signing** - more than the Rs 2,997 under the
   old 30% terms. Lite stays direct-only. Self-serve setup stays free.
2. **Cap the 15-day trial at 500 messages.** The trial runs on full features;
   without a cap one trial could cost ASVA several hundred rupees. Capped, the
   worst case is Rs 102.
3. **Add-on rules:** used only after the monthly allowance runs out, valid until
   renewal, utility reminders only.

**Existing customers keep their current price.** The website says so.

### "Shall we increase a little?" - decided 5 Nov: not now

The model at +10% (Lite 8,999 / Collect 11,999 / Recover 16,499): direct margin
73-76% (from 71-73%), 3-year partner margin 63-66% (from 61-63%), worst case
+Rs 5,200 a shop a year (from +Rs 4,300). That is about Rs 1,000 more a shop a
year, which does not matter with one paying shop; conversion of the 13 is the
constraint. And it breaks two anchors: Recover would sit above CredFlow Premium
(Rs 14,999), and Lite's per-message price (Rs 1.50) would pass CredFlow Saver's
(Rs 1.43 a credit).

**When:** at the week-12 gate, if 3 or more of the 13 pay. Raise Lite to Rs 8,999
and Collect to Rs 11,999 for new shops only (a new `price_version`; grandfathering
is built), keep Recover at Rs 14,999 as the CredFlow anchor.

## 2. "They are billed under us" - how it actually works

ASVA must be the one Meta bills, while each shop still owns its own WhatsApp
account (so a single policy flag can never switch off every customer, and a shop
that leaves keeps its number).

Meta's partner rules decide how:

| Route | Who Meta bills | Status |
|---|---|---|
| Tech Provider alone | the shop (it must add a card) | not bundled - rejected |
| ASVA owns every account | ASVA | bundled, but one flag kills everyone - rejected |
| **Multi-Partner Solution** | **a Solution Partner's credit line, which bills ASVA** | **the route** |
| ASVA becomes a Solution Partner | ASVA directly | later - Meta calls it "a lengthy process" |

**Multi-Partner Solution, in plain words:** ASVA (Tech Provider) partners with a
WhatsApp provider that already has a Meta credit line. The shop signs up through
ASVA's Embedded Signup, configured with the joint solution; Meta attaches the
partner's credit line automatically; the partner sends ASVA one invoice a month.
The shop never sees a Meta bill.

**The call to make this week** - ask Interakt, Gupshup and AiSensy partnerships:
1. Do you support a Multi-Partner Solution with a Tech Provider?
2. Your per-message price for India **utility** templates, and any per-number or
   monthly fee? (Published markups run from Meta's Rs 0.115 at cost to about
   Rs 0.20; a per-number monthly fee would break the Lite plan.)
3. Does it work with coexistence numbers (WhatsApp Business app numbers)?
4. Credit terms: monthly invoice, deposit, or prepaid wallet?

Pick the one that says yes to 1 and 3 with the lowest number for 2 and no
per-number fee. Later, at volume, apply to become a Solution Partner and drop the
markup (the model shows add-on margin rising from 62% to 69%).

## 3. "We register for them" - assisted onboarding

With coexistence, **the owner must confirm on their own phone** - nobody can do
it for them silently. So "we register for them" means ASVA (or the reseller, who
earns the Rs 2,999) runs the signup **with** the owner:

1. Check the owner is on the **WhatsApp Business app** (not personal WhatsApp),
   updated. If personal, move them to the Business app first - chats carry over.
2. Operator opens `GET /connect/whatsapp-link?business_id=<id>` (signed in to /ops)
   and sends the owner the 72-hour link - or the reseller opens it on the shop PC.
3. The owner presses **Connect WhatsApp**, enters their number, confirms the code
   Meta shows on their phone, presses **Finish**.
4. ASVA's server finishes the rest in under 30 seconds (section 5).
5. Tell the owner: WhatsApp on Windows gets logged out once, and they must open
   the Business app at least every 13 days.

## 4. Caps - BUILT 5 Nov 2026

**Done** (`migrations/066_yearly_plans_and_addons.sql`, `app/models.py`,
`app/services/whatsapp.py`, `test_quota.py` - 19 tests, full suite 1,280 passed):
- `businesses.price_version`: every existing shop pinned to `2026-10` (monthly,
  unchanged); new shops default to `2026-11` (yearly, 500 / 1,500 / 3,000 a month)
- `consume_message_quota`: allowance first, then add-on messages, under one row
  lock; falls back to the old function if 066 has not run
- owner messages (digest, alerts, assistant replies) no longer use the allowance
- yearly trial capped at 500 messages in total, across a month boundary
- owner told once at 80% and once at 100% (yearly shops only)
- `POST /ops/addon {admin_key, business_id, packs}` adds 1,000 per pack atomically,
  expiring at the shop's renewal date
- trial-end, renewal and `/pay` quote the shop's own price; yearly prices add GST
  only when `GST_RATE_PCT` is set (keep 0 until the GSTIN exists)
- heartbeat reports the shop's allowance and add-on balance

**To switch on:** run migrations 065 and 066 in Supabase, deploy the app.

**Cloud API send/receive transport - BUILT 5 Nov 2026** (`app/services/cloud_api.py`,
`test_cloud_api.py` - 15 tests; full suite 1,294 passed). Off while
`META_SIGNUP_ENABLED=false`; then, for a shop with a `wa_cloud_accounts` row:
- signup submits two English UTILITY templates to the shop's account for Meta's
  review: `asva_payment_reminder` and `asva_new_bill` (fixed wording, five
  single-line fields, the last one the pay link / bank details / cash line)
- reminders and bill notices go out as those templates, from the server, not the
  outbox. The discount and closing lines stay out (they would make it marketing);
  the QR stays out (the pay link holds it)
- any other customer send (formal letter, etc.) goes as plain text, which Meta
  only delivers within 24 hours of the customer's last message
- `/webhooks/meta` feeds replies and payment screenshots into the same silent
  capture as Baileys, limited to that shop's customers, once each; delivery
  receipts move `messages.delivery_status` to delivered / read / failed

**Not built yet:** Hinglish template versions, a promise follow-up template and a
formal-letter template. Test against a live account before the pilot.

## 4a. Caps - the original design notes

**Already built:** `app/services/whatsapp.py` stops sending at the plan's monthly
limit (`PLAN_LIMITS[plan]["messages"]`, reason `limit_reached`).

**To change when the new prices go live** (not done yet, on purpose - changing
`PLAN_LIMITS` today would re-price the existing customer's renewal):
- new-plan shops: 500 / 1,500 / 3,000 a month; existing shops keep theirs
  (needs a per-shop price/plan version, since prices are global today)
- an add-on balance per shop, spent after the monthly allowance
- WhatsApp the owner at 80% used ("add 1,000 for Rs 399") and at 100%
- trial cap of 500 messages
- trial-end and renewal messages in **yearly** prices - today
  `jobs/subscription_check.py` and `services/subscription.py` say "Rs X a month"
- the template-category monitor (a reminder silently moved to "marketing" costs
  7.5x)

## 5. The new signup flow - checked and built

**Meta's current flow is Embedded Signup v4.** v2 and v3 were retired on 15 October
2026. v4 is "Phone Number First": the owner enters and verifies the number before
choosing accounts. Coexistence is **off unless requested** with
`featureType: "whatsapp_business_app_onboarding"`; without it, a Business-app
number is rejected as not eligible.

**Built (5 Nov 2026), all tests passing:**

| File | What |
|---|---|
| `app/routers/wa_connect.py` | the owner's page (loads Meta's SDK, launches v4 with coexistence, listens for `WA_EMBEDDED_SIGNUP`), the completion endpoint, and the operator link endpoint |
| `app/services/meta_signup.py` | signed 72-hour links; exchange the code (it expires in 30 s); subscribe ASVA's app to the account's webhooks; give ASVA's system user MANAGE; register the number only for a non-coexistence signup; record the ids |
| `app/routers/webhooks.py` | `GET/POST /webhooks/meta`, rejecting anything without a valid `X-Hub-Signature-256` |
| `migrations/065_wa_cloud_accounts.sql` | one row per connected shop: ids only |
| `test_meta_signup.py` | 15 tests; full suite 1,261 passed |

**Security choice:** the shop's business token is used once at signup and never
stored (the database has no row-level security). Later calls use ASVA's own system
user token from the server's settings.

**Switched OFF** (`META_SIGNUP_ENABLED=false`): Meta disables unofficial
integrations when a number onboards, so connecting a live shop today would cut its
current (Baileys) sending and replies before the Cloud API transport exists.

**To switch it on, in order:**
1. Almmatix LLP registered, then Meta business verification.
2. Meta app: add WhatsApp; register as Tech Provider; App Review for
   `whatsapp_business_management` and `whatsapp_business_messaging`.
3. Facebook Login for Business -> Configurations -> "WhatsApp Embedded Signup
   Configuration With 60 Expiration Token" (or the Multi-Partner Solution's
   configuration once a partner signs). Put its ID in `META_CONFIG_ID`.
4. Allowed domains and valid OAuth redirect URIs: `app.tryasva.com`, HTTPS.
5. Webhook URL `https://app.tryasva.com/webhooks/meta`, verify token =
   `WEBHOOK_VERIFY_TOKEN`; subscribe `account_update` and `messages`.
6. Create a system user, put its id and token in `META_SYSTEM_USER_ID` /
   `META_SYSTEM_USER_TOKEN`; app id and secret in `META_APP_ID` / `META_APP_SECRET`.
7. Run migration 065.
8. The Cloud API transport is built (section 4). Run
   `python deploy/rehearse_meta_signup.py` first: it drives the whole flow in a
   real browser against ASVA's real code with Meta and the database simulated
   (connect page -> popup -> code exchange, webhooks, MANAGE, both templates ->
   account saved -> a real reminder sent as the template -> a reply and a
   delivery receipt back). 18/18 on 5 Nov 2026. Then set
   `META_SIGNUP_ENABLED=true` and connect one shop as a pilot; wait for both
   templates to show "Approved" in that shop's WhatsApp Manager before its first
   reminder day.

## 6. Not verified

- Which Indian provider offers a Multi-Partner Solution with coexistence and no
  per-number fee - nobody publishes it. The four questions above settle it.
- The `assigned_users` step (giving ASVA's system user access) follows Meta's
  partner onboarding pattern but must be checked against the live docs in the
  Meta dashboard before the pilot.
- Meta's v4-preview page documents the coexistence opt-in as `featureType`; v3
  introduced a `features` list. Confirm the exact key in the dashboard; it is one
  line in `wa_connect.py`.
- GST: show "+ GST" only once the GSTIN is issued, and put it on every invoice.
