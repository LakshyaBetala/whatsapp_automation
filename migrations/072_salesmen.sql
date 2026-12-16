-- Salesmen on the phone (17 Dec 2026).
--
-- The owner adds a salesman by name in the phone app and sends him his link.
-- The link carries the salesman's own key, never the shop's token: with it he
-- can only find a party, see what that party owes, and put in an order. The
-- order lands on the owner's Today as a normal Order Desk card, marked with
-- who took it; the owner confirms it like any other. Removing a salesman
-- (revoked_at) kills his link at once.

CREATE TABLE IF NOT EXISTS salesmen (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  business_id  uuid NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
  name         text NOT NULL,
  key          text NOT NULL UNIQUE,
  created_at   timestamptz NOT NULL DEFAULT now(),
  revoked_at   timestamptz
);
CREATE INDEX IF NOT EXISTS salesmen_biz ON salesmen (business_id);
ALTER TABLE salesmen ENABLE ROW LEVEL SECURITY;      -- service role only, like every other table

ALTER TABLE orders ADD COLUMN IF NOT EXISTS taken_by text;   -- the salesman's name; NULL = the customer's own message
