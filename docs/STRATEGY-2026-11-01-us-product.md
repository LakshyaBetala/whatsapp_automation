# The US version: what it is, what changes, how it scales

**Date:** 1 November 2026
**Premise:** the same engine, in a market where it already sells for $69-499/mo.

---

## 1. The reframe that makes this cheap

> "ASVA is a WhatsApp reminder bot - everywhere else it becomes hard to sell."

WhatsApp is a **transport**, not the product. The product is the chase loop, and
every step of it is channel-agnostic:

```
read the ledger -> decide who to chase -> send on the right channel
   -> read the reply -> detect a promise -> pause -> escalate -> reconcile
```

That loop is `reminder_sweep.py` + `markers.py` + `reply_rules.py` +
`intent.py` + `today.py` - roughly the most valuable code in the repo, and none
of it knows what WhatsApp is. What knows about WhatsApp is `wa_service/`,
`wa_outbox`, and the Baileys child processes.

**So the US build is not a rewrite. It is one new transport adapter and one new
ledger adapter behind the interfaces that already exist.** The `/tally/*`
boundary in `app/routers/tally.py` is already described in the SYSTEM doc as
"the most important contract in the repo" - that is exactly the seam to extend.

## 2. What changes, layer by layer

| Layer | India today | US version | Verdict |
|---|---|---|---|
| Ledger | Tally XML over local HTTP :9000 | **QuickBooks Online / Xero REST, OAuth2, webhooks** | **easier** |
| Deployment | Electron + PyInstaller on the shop's PC | **none - pure cloud** | **easier** |
| Onboarding | installer, setup code, pick company, scan QR | **one-click OAuth from the app store** | **far easier** |
| Transport | Baileys, shop's own number | **reply-threaded email from their domain + SMS + AI voice** | new adapter |
| Payment | UPI deep link, `/pay` page | **Stripe / ACH link** | smaller |
| Write-back | desktop exe writes receipt into Tally | **API call, no desktop** | **easier** |
| Reply NLU | English, Hinglish, Hindi, Tamil | English only | **smaller** |
| Price | Rs 999-14,999 | $79-399 | - |

### The tech news is good

Tally was tractable because it spoke XML over HTTP. QuickBooks Online and Xero
both expose **REST APIs with OAuth2, webhooks and sandboxes** - strictly better
than Tally on every axis:

- **No month-by-month fetch.** The SYSTEM doc records that Tally ignores
  `SVFROMDATE`/`SVTODATE` over HTTP, returns UTF-16-with-BOM or UTF-8
  unpredictably, leaves the top-level `AMOUNT` empty in Voucher Register, and
  wedges for minutes after an aborted large request. None of that exists here.
- **No tree walking.** No Sundry Debtors subgroup tree with 154 route subgroups.
- **No sign flipping**, no `OpeningBalance` vs `ClosingBalance` trap, no
  financial-year rollover detection.
- **Webhooks replace polling**, so the daily-sync job class mostly disappears.
- **No Electron, no PyInstaller, no auto-update splash.** The entire desktop
  surface - and the update-loader problem where a silent Electron update makes
  ASVA vanish for 60 seconds and a shopkeeper reads it as data loss - is gone.
- **No QR session to lose.** The Baileys reconnect, warm-up ramp, ban controls,
  `.baileys_auth` sessions and per-shop child processes are all unnecessary.

**OAuth is the real unlock.** Self-serve signup is what makes marketplace
distribution function, and it is impossible with an installer plus a QR scan.

### What gets harder

1. **10DLC registration** for US SMS (A2P brand and campaign vetting). Weeks,
   not days. Start it in week 1 of the US build, not at launch.
2. **Email deliverability.** Reminders must thread as replies from the
   customer's own domain, which means per-tenant sending identity, SPF/DKIM
   guidance, and a real ESP. A noreply blast will not get paid.
3. **First-party collections law.** ASVA sends *on the client's behalf*; the
   client is the sender. First-party B2B collections largely sits outside FDCPA,
   but never position as a collections agency (that triggers state-by-state
   licensing), honour opt-outs, and keep calls inside 8am-9pm local. **One hour
   of US counsel before voice calls go live.**
4. **SOC 2 will be asked for** by larger customers and possibly by Intuit's
   security review. Not needed to list; budget for it in year 2.

## 3. The voice agent is the differentiator

Email reminders are a commodity: Paidnice starts at $69 and does them. Chaser at
$259 escalates to human collectors. **Nobody serves an AI follow-up phone call
at SMB prices** - and `ai_voice_agent` already exists, multi-tenant, built for
outbound lead qualification.

Repointing it from lead-qual to invoice follow-up is a prompt and a data source,
not a new product. That is what holds the $199 tier, and it is the one thing in
the US plan a competitor cannot copy in a weekend.

Keep the existing discipline: the model answers facts, the owner approves
anything else. The SYSTEM doc's rule - *"the model never decides to chase
someone"* - matters more in a market with collections law, not less.

## 4. The build, in order

Weeks are relative to the US track starting (master strategy Phase 2, week 8).

**Weeks 1-2. The seam.** Extract two interfaces from what exists: `LedgerSource`
(list open invoices, parties, terms; post a receipt) and `Transport` (send,
delivery status, inbound). Make Tally and Baileys the first implementations and
**change no behaviour** - the 1,245 tests are the proof that nothing moved.

**Weeks 3-5. QuickBooks Online.** OAuth2 app, invoice + customer + payment read,
webhooks, payment write-back. Sandbox first. Start 10DLC in week 3.

**Weeks 5-6. Email transport.** ESP, per-tenant identity, reply threading,
inbound parsing into the existing `inbound_messages` path.

**Weeks 7-8. Stripe + the US `/pay` page.** Reuse the existing pay-link,
part-payment and `pay_link_events` machinery; swap UPI for Stripe.

**Weeks 9-10. Xero.** Second `LedgerSource`. Cheap once the interface is real.

**Weeks 11-12. Voice.** Repoint `ai_voice_agent`. Owner-approved, opt-out
honoured, call window enforced.

**Weeks 13-14. Marketplace submission.** Listing copy, screenshots, demo
account, security questionnaire. Submit to both.

**Weeks 15-16. Buffer.** Intuit's review will need it.

## 5. How it scales - the three ceilings to raise

The US version removes the two scariest India ceilings (a Windows app per
customer and an unofficial WhatsApp session per customer). Three remain, all
already named in the SYSTEM doc's known debt:

1. **One uvicorn worker.** APScheduler runs in the web process, so a second
   worker duplicates every send. This is the first thing that breaks. **Move the
   14 jobs out into a separate scheduler process before 20 customers** - it is
   also a prerequisite for the US track, because US sends are time-zone-spread
   and India's single `Asia/Kolkata` assumption will not hold.
2. **No RLS.** Tenancy is one forgotten `.eq("business_id", ...)` from a
   cross-tenant read, on every query, forever. Tolerable with one customer and
   indefensible with a hundred paying US businesses - and it is the question an
   Intuit security review and every acquirer will ask. Add RLS policies and a
   non-service-role path for anything browser-facing.
3. **Supabase free tier and a single GCP VM.** The economics doc already models
   the move (e2-standard-2 + Supabase Pro, ~Rs 8,150/month at 100 shops, Rs 85
   per shop). Nothing to redesign; just do it when the second ten arrive.

Fourth, smaller: `railway.json` and `Procfile` are still in the repo for a cloud
move nothing uses. The US version is the reason to either use them or delete
them.

## 6. Does it scale commercially?

| | India | US |
|---|---|---|
| Onboarding | installer + QR + Tally pairing, founder-assisted | **OAuth, self-serve** |
| Support per customer | high - a PC, a Tally, a WhatsApp session | **low - an API token** |
| Acquisition | partners, travel, calls | **marketplace listing** |
| Price | Rs 999-14,999 | $79-399 |
| Customers for $300k ARR | ~2,200 at old prices | **125 at $199** |

That last row is the whole argument. The India architecture requires a human on
every install; the US architecture does not. **Only one of these two reaches
$1M, and it is the one that can be sold while asleep.**

## 7. Risks, stated plainly

- **Intuit's security review is the schedule risk**, not the code. Assume a
  month and start the questionnaire the week the OAuth app is created.
- **A marketplace listing generates nothing by itself.** Listing copy,
  screenshots and the first twenty reviews are the actual product there.
- **Splitting focus across two markets is the real danger.** The mitigation is
  the sequencing: India is phone calls, the US is code, and one person can do
  both only because they use different hours of the day. If either slips, India
  revenue wins - it pays for the US listing.
- **Current US competitors could add voice.** They probably will, eventually.
  The window is maybe 18 months, which is exactly the window this plan needs.
