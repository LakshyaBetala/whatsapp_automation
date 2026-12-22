# User journey: how a shop owner lives with ASVA and Tally Voice

Written 22 Dec 2026 from: the father's shop voice log (126 commands, 19 to 21 Dec), a product audit of
setup and daily use, Codex's notes and suggestions, and web research on how Indian traders use Tally.
Update this file when a journey step changes. Pair with PROJECT_STATUS.md and ENGINEERING_PLAN.md.

## Who uses it

- **Owner.** Runs the shop. Sees Tally rarely, often through a munim (accountant). Lives on WhatsApp.
  Wants to know who owes money and to get paid without awkward calls.
- **Munim or counter staff.** Types bills in TallyPrime all day. Uses the voice bubble on the Tally PC.
- **Salesman.** On the road with the sales app (phone). Takes orders and payments.

## The day, as it should feel

| When | Who | What they do | Which product |
|---|---|---|---|
| Morning | Owner | Reads one WhatsApp message: today's reminder list. Replies OK, PAID 1 or HOLD. | ASVA chat |
| All day | Munim | Holds Ctrl+Space and says the bill; watches it fill in Tally's own screen. | Tally Voice |
| All day | Salesman | Books orders and payments in the sales app; owner approves on the phone. | Sales app, ASVA |
| Any time | Owner | Asks "Gupta ka balance" (voice) or CHECK Gupta (chat); "Gupta ko statement bhej do" suggests a reminder to confirm. | Voice, ASVA chat |
| Evening | Owner | Reads the digest: who paid, who to chase tomorrow. | ASVA chat |

## Principles (decided 22 Dec)

1. **What they see is what they trust.** Every voice step happens on Tally's own screen; the bubble only
   shows what Tally is asking now. No questions Tally is not asking.
2. **Nothing over 4 to 5 seconds.** A slow answer is a failed answer; people repeat themselves (26% did).
3. **Value on day 0.** The first-sync welcome already lists who ASVA will remind first (since dc210f9).
4. **Nothing reaches a customer without the owner's yes.** Chat phrases suggest; the owner confirms.
5. **One code, one line.** Setup is one install line with the shop's code inside (since 494b3d3).

## Measured problems (father's log, 19 to 21 Dec)

- Median answer 3.8 s, p90 10.1 s; 56 of 120 commands over 4 s.
- Stock questions: median 11.7 s (max 89.8 s). Balance: 4.3 to 5.1 s. Cold start: 3 to 10 s.
- 47 of 126 clearly succeeded. Failures: the word "voucher" (fixed d1d02c7), a reference number read as a
  customer (fixed earlier; said late it now explains where to type it, d1d02c7), misheard names, and bad
  learnt aliases ("account", "vaucher", "ssc" became item "E"; fixed 6b99c72).
- No log said which speaking mode was used; logged per turn since cabf1ac.

## Ranked changes still to make

| # | Change | Needs | Done when |
|---|---|---|---|
| 1 | Stock answer under 4 s, balance under 2 s, from the warm cache first | Real Tally (RISHAB) to measure | p90 under 4 s on RISHAB |
| 2 | Skip first-time bill questions the shop already answered (register, class, GST) | Real Tally | A second bill asks only customer and items |
| 3 | PC-off alert earlier in the day. Today: the sweep holds stale shops and asks the owner (reply CHASE), and the digest notes a missed sync | ASVA only | Owner told by mid-morning, once a day |
| 4 | One installer (stable installer still lacks the code-in-line support) | Beta proven on a shop PC | Stable = beta |
| 5 | Port 9000 guidance when Tally's XML server is off | Tally Voice only | Plain steps shown in the bubble |

Not to build now: new voice features or dashboard growth. Gates first: beta of current main on the father's
PC, Google billing by 10 Jan, the production reconcile (ENGINEERING_PLAN A1).

## Codex ideas and where they stand

Built: state phases, catalogue matching, register numbering, "bas" to finish, bubble bill preview, order
details, order integrity. Suggested and still open: a latency harness, business memory (usual order, repeat
bill, last rate), verifying every Tally action, splitting agent.py, the owner's morning home screen,
order-to-payment chain, and fixing the website price mismatch (waits for SES and the owner's yes).
