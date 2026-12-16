-- Order Desk (docs/PLAN-2026-11-21-order-desk.md).
--
-- A known customer types an order on the shop's WhatsApp ("20 box finolex 2.5
-- sqmm"). ASVA matches it to the shop's own items and shows the owner one card.
-- The owner confirms; only then does the customer get "order noted", and only
-- then (where switched on) does the desktop app write a Sales Order into Tally.
--
-- Off for every shop until the operator switches it on at onboarding. The code
-- treats a missing table or column as "off", so this file can be applied late.

ALTER TABLE businesses ADD COLUMN IF NOT EXISTS order_desk_enabled     boolean NOT NULL DEFAULT false;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS order_desk_tally_write boolean NOT NULL DEFAULT false;
-- ASVA answers customers itself (app/services/desk.py): "which one?" on an unclear
-- item, where an order is, and questions the shop has saved an answer for.
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS order_desk_auto_reply  boolean NOT NULL DEFAULT false;
-- The shop's own short forms, {"bl": "black"}: applied to every order before matching.
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS order_desk_shorthand   jsonb   NOT NULL DEFAULT '{}';

-- The shop's items, from Tally (desktop app) or an item list uploaded from any
-- other software. `aliases` are the shop's own words for an item, learned each
-- time the owner picks the right item on an order card.
CREATE TABLE IF NOT EXISTS stock_items (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  business_id  uuid NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
  name         text NOT NULL,
  unit         text,
  stock        numeric(14,3),
  rate         numeric(14,2),
  aliases      text[] NOT NULL DEFAULT '{}',
  source       text NOT NULL DEFAULT 'tally' CHECK (source IN ('tally', 'upload')),
  active       boolean NOT NULL DEFAULT true,
  updated_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (business_id, name)
);
CREATE INDEX IF NOT EXISTS idx_stock_items_business ON stock_items(business_id) WHERE active;

-- One row per order. `lines` is a list of
-- {words, qty, unit, item_id, item_name, rate, match, candidates}; lines are only
-- ever read and written with their order, so they live with it.
CREATE TABLE IF NOT EXISTS orders (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  business_id       uuid NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
  client_id         uuid REFERENCES clients(id) ON DELETE SET NULL,
  party_display     text,
  party_ledger      text,
  raw_text          text NOT NULL,
  lines             jsonb NOT NULL DEFAULT '[]',
  total             numeric(14,2),
  status            text NOT NULL DEFAULT 'drafted'
                    CHECK (status IN ('drafted', 'confirmed', 'posting', 'posted',
                                      'failed', 'noted', 'billed', 'rejected')),
  reply_sent        boolean NOT NULL DEFAULT false,
  tally_voucher_id  text,
  error             text,
  created_at        timestamptz NOT NULL DEFAULT now(),
  confirmed_at      timestamptz,
  posting_at        timestamptz,
  posted_at         timestamptz
);
-- Re-runnable: a database that got an earlier draft of this file gets the
-- current list of statuses too.
ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_status_check;
ALTER TABLE orders ADD CONSTRAINT orders_status_check
  CHECK (status IN ('drafted', 'confirmed', 'posting', 'posted', 'failed', 'noted', 'billed', 'rejected'));
-- 'billed': a bill for that customer arrived from Tally on or after the confirm
-- day (or the owner said so), so the order's money is now chased like any bill.
CREATE INDEX IF NOT EXISTS idx_orders_business_status ON orders(business_id, status, created_at DESC);
-- a customer's past orders: their usual items and "same as last time"
CREATE INDEX IF NOT EXISTS idx_orders_client ON orders(business_id, client_id, created_at DESC);

-- What the shop answers customers with. Three kinds of row:
--   topic set          one fixed subject (address, timings, ...), answer typed by the owner
--   question, no answer  a customer asked something ASVA had no answer for: the owner's to answer
--   question + answer    the owner answered; `keywords` non-empty = reuse it for the same question
CREATE TABLE IF NOT EXISTS kb_entries (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  business_id    uuid NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
  topic          text,
  keywords       text[] NOT NULL DEFAULT '{}',
  question       text,
  answer         text,
  client_id      uuid REFERENCES clients(id) ON DELETE SET NULL,
  party_display  text,
  created_at     timestamptz NOT NULL DEFAULT now(),
  answered_at    timestamptz,
  UNIQUE (business_id, topic)
);
CREATE INDEX IF NOT EXISTS idx_kb_entries_business ON kb_entries(business_id, created_at);

-- Deny the public anon key, as every ASVA table does (037_rls_lockdown.sql).
ALTER TABLE public.stock_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.orders      ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kb_entries  ENABLE ROW LEVEL SECURITY;
