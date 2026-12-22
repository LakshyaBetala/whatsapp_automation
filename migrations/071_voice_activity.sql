-- Tally Voice on the owner's phone (the one dashboard for voice + ASVA).
--
-- Tally Voice runs on the shop PC next to Tally: the owner holds Ctrl+Space and
-- speaks, and it works in Tally's own screen. Each turn (what was heard, what it
-- answered) is sent here by the PC, so the phone's Today screen can show what
-- happened at the counter: bills made, questions asked, reminders sent.
--
-- One row per spoken/typed turn. Text is capped by the API (300 chars). Rows
-- older than 30 days are of no use to the card; prune with:
--   DELETE FROM voice_events WHERE at < now() - interval '30 days';
--
-- Code treats a missing table as "voice not connected yet": the card simply
-- does not show, so this can be applied late.

CREATE TABLE IF NOT EXISTS voice_events (
  id           bigserial PRIMARY KEY,
  business_id  uuid NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
  at           timestamptz NOT NULL DEFAULT now(),
  heard        text NOT NULL DEFAULT '',
  said         text NOT NULL DEFAULT '',
  kind         text NOT NULL DEFAULT '',
  via          text NOT NULL DEFAULT 'voice'
);
CREATE INDEX IF NOT EXISTS voice_events_biz_at ON voice_events (business_id, at DESC);
ALTER TABLE voice_events ENABLE ROW LEVEL SECURITY;   -- service role only, like every other table
