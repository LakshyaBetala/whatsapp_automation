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
                                      'failed', 'noted', 'rejected')),
  reply_sent        boolean NOT NULL DEFAULT false,
  tally_voucher_id  text,
  error             text,
  created_at        timestamptz NOT NULL DEFAULT now(),
  confirmed_at      timestamptz,
  posting_at        timestamptz,
  posted_at         timestamptz
);
CREATE INDEX IF NOT EXISTS idx_orders_business_status ON orders(business_id, status, created_at DESC);

-- Deny the public anon key, as every ASVA table does (037_rls_lockdown.sql).
ALTER TABLE public.stock_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.orders      ENABLE ROW LEVEL SECURITY;
