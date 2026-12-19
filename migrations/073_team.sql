-- Salesmen (app/services/team.py). The owner adds a salesman and shares a link;
-- the salesman opens it on their phone, sees the parties given to them with what
-- each owes, and logs visits, promises and money collected. Money collected goes
-- into pending_receipts for the owner to confirm - it is never posted to Tally
-- on the salesman's word. The code treats a missing table as "no salesmen".

CREATE TABLE IF NOT EXISTS salesmen (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  business_id  uuid NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
  name         text NOT NULL,
  phone        text,
  token        text NOT NULL UNIQUE,
  active       boolean NOT NULL DEFAULT true,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_salesmen_business ON salesmen(business_id) WHERE active;

ALTER TABLE clients          ADD COLUMN IF NOT EXISTS salesman_id uuid REFERENCES salesmen(id) ON DELETE SET NULL;
ALTER TABLE pending_receipts ADD COLUMN IF NOT EXISTS salesman_id uuid REFERENCES salesmen(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_clients_salesman ON clients(salesman_id) WHERE salesman_id IS NOT NULL;

-- One row per visit or collection. lat/lng only on plans that keep them, and only
-- when the salesman's phone allowed it at that moment (no background tracking).
CREATE TABLE IF NOT EXISTS salesman_visits (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  business_id  uuid NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
  salesman_id  uuid NOT NULL REFERENCES salesmen(id) ON DELETE CASCADE,
  client_id    uuid REFERENCES clients(id) ON DELETE SET NULL,
  kind         text NOT NULL DEFAULT 'visit' CHECK (kind IN ('visit', 'collect')),
  amount       numeric(14,2),
  mode         text,
  note         text,
  promised_on  date,
  lat          double precision,
  lng          double precision,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_salesman_visits_day ON salesman_visits(business_id, created_at DESC);

ALTER TABLE salesmen        ENABLE ROW LEVEL SECURITY;
ALTER TABLE salesman_visits ENABLE ROW LEVEL SECURITY;
