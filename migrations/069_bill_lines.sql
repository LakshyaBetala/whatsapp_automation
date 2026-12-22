-- Rate Book: the item lines of every sales invoice.
--
-- Why this table exists: in the shops seen so far Tally carries NO Standard
-- Selling Price on any stock item (RISHAB TRADING COMPANY: 1,463 items, zero
-- priced), and the same item goes to different customers at different rates
-- (107 of 164 repeat items vary more than 10%). So Tally cannot answer "what
-- do I charge this party for this item" - only the shop's own history can.
--
-- Every row is an OBSERVATION, dated, never overwritten with "the price". The
-- current rate is the latest observation; the typical rate is the median of
-- recent ones. A price change needs no recompute and nothing goes stale: the
-- next invoice simply adds a newer observation. That is what keeps the rate
-- book free of AI entirely.
--
-- Fed by the Tally agent from the Voucher Register it already fetches
-- (ALLINVENTORYENTRIES.LIST), so no extra load on Tally's single-threaded
-- HTTP server. The code treats a missing table as "no rate book", so this
-- file can be applied late.

CREATE TABLE IF NOT EXISTS bill_lines (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  business_id  uuid NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
  bill_id      uuid REFERENCES bills(id) ON DELETE CASCADE,
  client_id    uuid REFERENCES clients(id) ON DELETE SET NULL,
  -- Tally's own item name, exactly as the shop typed it (misspellings and all:
  -- the same shop has both "Mx No/volt Coil" and "Mx No Votl Coil"). Matching
  -- to stock_items is done by the order matcher, not here - this table stores
  -- what the invoice actually said.
  item_name    text NOT NULL,
  -- How this shop really prices, verified on 201 of 201 test-shop lines:
  --   amount = billed_qty x rate x (1 - discount_pct/100)
  -- `rate` is the LIST price, the same for every customer (170 of 174
  -- item-months had one rate across all parties). The customer's own price is
  -- their discount_pct, agreed per brand. qty > billed_qty is free goods
  -- (28 shipped for 25 billed).
  qty          numeric(14,3),
  billed_qty   numeric(14,3),
  unit         text,
  rate         numeric(14,2),
  discount_pct numeric(6,2),
  amount       numeric(14,2),
  invoice_date date NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  -- One row per item per bill. A re-synced invoice overwrites its own lines
  -- instead of duplicating them (sync replays the whole FY every time).
  UNIQUE (business_id, bill_id, item_name)
);

-- "what did THIS party pay for THIS item last time" - the hot path.
CREATE INDEX IF NOT EXISTS idx_bill_lines_party_item
  ON bill_lines(business_id, client_id, item_name, invoice_date DESC);
-- "what is the typical rate for this item across all parties"
CREATE INDEX IF NOT EXISTS idx_bill_lines_item
  ON bill_lines(business_id, item_name, invoice_date DESC);

-- Re-runnable on a database that got an earlier draft of this file.
ALTER TABLE bill_lines ADD COLUMN IF NOT EXISTS billed_qty   numeric(14,3);
ALTER TABLE bill_lines ADD COLUMN IF NOT EXISTS discount_pct numeric(6,2);

-- The stock group (usually the brand) each item sits under in Tally. A
-- customer's discount is agreed per group, so an item they have never bought
-- still gets their discount from its siblings.
ALTER TABLE stock_items ADD COLUMN IF NOT EXISTS group_name text;

-- The invoice's other ledger lines, {"CGST": 2349.2, "Coolie Expenses": 69,
-- "ROUNDED OFF +/-": 0.47}. Line amounts + these = the invoice total, checked
-- on the test shop. A bill made from the phone needs the coolie charge.
ALTER TABLE bills ADD COLUMN IF NOT EXISTS charges jsonb;

-- Deny the public anon key, as every ASVA table does (037_rls_lockdown.sql).
ALTER TABLE public.bill_lines ENABLE ROW LEVEL SECURITY;
