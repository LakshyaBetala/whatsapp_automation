-- A shop's WhatsApp account on Meta's Cloud API, recorded when the owner finishes
-- Embedded Signup v4 (app/services/meta_signup.py). Holds ids only: the shop's
-- business token is used once at signup and never stored. Later calls use
-- ASVA's own system user, given MANAGE on the account at signup.
CREATE TABLE IF NOT EXISTS wa_cloud_accounts (
  business_id      uuid PRIMARY KEY REFERENCES businesses(id) ON DELETE CASCADE,
  waba_id          text NOT NULL,
  phone_number_id  text NOT NULL,
  coexistence      boolean NOT NULL DEFAULT true,   -- number stays in the WhatsApp Business app
  two_step_pin     text,                            -- set only for a Cloud-API-only number we registered
  status           text NOT NULL DEFAULT 'connected',
  connected_at     timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE wa_cloud_accounts IS
  'Shops connected to the WhatsApp Cloud API via Embedded Signup. One row per shop.';

-- Deny the public anon key, as every ASVA table does (037_rls_lockdown.sql); the
-- app's service-role key bypasses RLS.
ALTER TABLE public.wa_cloud_accounts ENABLE ROW LEVEL SECURITY;
