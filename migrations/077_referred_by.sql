-- 077: the credit chain. A shop that signs up from another shop's reminder (pay page "Start free") is credited to it.
-- Additive and nullable: nothing existing changes.
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS referred_by uuid REFERENCES businesses(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS businesses_referred_by_idx ON businesses (referred_by) WHERE referred_by IS NOT NULL;
