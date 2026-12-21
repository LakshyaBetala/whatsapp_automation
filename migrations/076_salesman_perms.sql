-- What the owner lets each salesman do: {"dues", "collect", "bills", "rates"} -> true/false.
-- Empty = everything allowed, so salesmen added before this keep working as they did.
ALTER TABLE salesmen ADD COLUMN IF NOT EXISTS perms jsonb NOT NULL DEFAULT '{}'::jsonb;
