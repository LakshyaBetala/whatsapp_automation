-- 078: e-mail reminders from the SHOP's own address (23 Dec 2026). The owner connects their mailbox once with an
-- app password (Gmail: myaccount.google.com/apppasswords); ASVA keeps it encrypted (settings.mailbox_key, Fernet)
-- and sends that shop's reminders through it, so customers see the shop and reply to it. Empty = ASVA's relay.
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS mailbox_user text;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS mailbox_pass text;     -- encrypted, never shown again
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS mailbox_host text;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS mailbox_port integer;
