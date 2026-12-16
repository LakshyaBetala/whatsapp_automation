-- Billing from the phone (docs/BUILD-CHECKLIST.md, module 5).
--
-- A bill made on the phone rides the Order Desk pipeline: the owner confirms,
-- the desktop app claims it and writes it into Tally, reports back, and the
-- next sync brings the invoice home, where it is chased like any other bill.
-- The only difference is WHAT gets written: a Sales Order ('order') or a
-- Sales Invoice ('invoice').
--
-- `bill` freezes what the owner saw and approved: the GST lines, charges
-- (coolie), rounding and total. The desktop app writes exactly that, never a
-- recomputation, so the invoice in Tally is the one on his screen.
--
-- Code treats a missing column as "phone billing not available yet": orders
-- keep working, only "Make bill" is refused, so this can be applied late.

ALTER TABLE orders ADD COLUMN IF NOT EXISTS voucher_kind text NOT NULL DEFAULT 'order';
ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_voucher_kind_check;
ALTER TABLE orders ADD CONSTRAINT orders_voucher_kind_check
  CHECK (voucher_kind IN ('order', 'invoice'));
ALTER TABLE orders ADD COLUMN IF NOT EXISTS bill jsonb;
