-- 079: recovery (25 Dec 2026). Additive: nothing existing changes.
-- payment_replies: ASVA answers a customer's reply to a reminder with fixed words (services/pay_answers.py). Off until
-- the owner turns it on in the app.
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS payment_replies boolean NOT NULL DEFAULT false;
-- push_subs: phones that allowed notifications (services/push.py). salesman_id empty = the owner's phone.
CREATE TABLE IF NOT EXISTS push_subs (
  endpoint text PRIMARY KEY,
  business_id uuid NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
  salesman_id uuid REFERENCES salesmen(id) ON DELETE CASCADE,
  title text, body text, url text,              -- what the phone shows next; it asks for this when we ring it
  sent_on jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {"morning": "2026-12-26"}: one of each a day
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS push_subs_business_idx ON push_subs (business_id);
ALTER TABLE push_subs ENABLE ROW LEVEL SECURITY;   -- server only, like every other table
-- party_notes: what the owner wrote about a customer: why they were not reminded today, or what they said on a call.
CREATE TABLE IF NOT EXISTS party_notes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  business_id uuid NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
  client_id uuid NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
  why text NOT NULL DEFAULT 'call' CHECK (why IN ('call', 'skip')),
  body text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS party_notes_client_idx ON party_notes (business_id, client_id, created_at DESC);
ALTER TABLE party_notes ENABLE ROW LEVEL SECURITY;
