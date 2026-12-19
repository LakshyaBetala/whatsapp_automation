-- Bills a salesman makes on their phone (app/services/team_bills.py), and whether
-- the salesman is on duty. Run after 073.
--
--   waiting   the salesman sent it; the owner has not looked yet
--   approved  the owner said yes: Tally Voice offers to type it the next time Tally is open
--   typing    one PC has taken it and is typing it on Tally's screen
--   done      saved in Tally (tally_number), or the owner marked it done
--   rejected  the owner said no (reason)
--
-- These never go through `orders`: the desktop connector posts confirmed orders
-- silently, and the owner wants to SEE a salesman's bill being made.

CREATE TABLE IF NOT EXISTS salesman_bills (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  business_id   uuid NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
  salesman_id   uuid REFERENCES salesmen(id) ON DELETE SET NULL,
  client_id     uuid REFERENCES clients(id) ON DELETE SET NULL,
  client_key    text,
  party         text NOT NULL,
  party_ledger  text NOT NULL,
  salesman_name text NOT NULL,
  lines         jsonb NOT NULL,
  total         numeric(14,2) NOT NULL DEFAULT 0,
  note          text,
  status        text NOT NULL DEFAULT 'waiting'
                CHECK (status IN ('waiting', 'approved', 'typing', 'done', 'rejected')),
  reason        text,
  tally_number  text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  decided_at    timestamptz,
  typing_at     timestamptz,
  done_at       timestamptz,
  -- the phone's own id for a submission: a retry on a bad network is the same bill
  UNIQUE (salesman_id, client_key)
);
CREATE INDEX IF NOT EXISTS idx_salesman_bills_open ON salesman_bills(business_id, status, created_at DESC);

-- The duty switch. On: the app shares where they are (Recover) and they can work.
-- Off: they can only look, and the owner sees the spot where it was turned off.
-- Only the latest position is kept, never a trail. duty_at = when the switch last moved.
ALTER TABLE salesmen ADD COLUMN IF NOT EXISTS on_duty      boolean NOT NULL DEFAULT false;
ALTER TABLE salesmen ADD COLUMN IF NOT EXISTS duty_at      timestamptz;
ALTER TABLE salesmen ADD COLUMN IF NOT EXISTS last_lat     double precision;
ALTER TABLE salesmen ADD COLUMN IF NOT EXISTS last_lng     double precision;
ALTER TABLE salesmen ADD COLUMN IF NOT EXISTS last_seen_at timestamptz;

-- Visits the owner planned for a salesman (their Agenda). Done = they logged something
-- at that party on or after the day, so there is nothing to tick.
CREATE TABLE IF NOT EXISTS salesman_plans (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  business_id  uuid NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
  salesman_id  uuid NOT NULL REFERENCES salesmen(id) ON DELETE CASCADE,
  client_id    uuid NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
  day          date NOT NULL,
  note         text,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (salesman_id, client_id, day)
);

ALTER TABLE salesman_bills ENABLE ROW LEVEL SECURITY;
ALTER TABLE salesman_plans ENABLE ROW LEVEL SECURITY;
