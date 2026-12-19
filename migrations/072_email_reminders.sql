-- 072: email reminders (20 Dec 2026). Run in the Supabase SQL editor, then set MAIL_FROM + MAIL_SMTP_* on the server.
-- A customer's email comes from their Tally ledger (the connector sends it); the reminder sweep emails the same
-- consolidated reminder as WhatsApp, from ASVA's mail domain with the shop's name, replies to the shop's email.
alter table clients    add column if not exists email text;
alter table businesses add column if not exists reply_email text;                    -- the shop's own address
alter table businesses add column if not exists email_reminders boolean not null default true;
