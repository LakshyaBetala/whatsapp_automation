-- Voice commands per month (20 Dec 2026): each paid plan includes some (app/models.py "voice"), and a refill adds
-- 2,500 more. Same shape as messages (066): the month's own number first, then the refill.
-- Run after 074. Safe to run twice. The app works without it: nothing is counted and nobody is locked.
ALTER TABLE usage      ADD COLUMN IF NOT EXISTS voice_count            integer NOT NULL DEFAULT 0;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS addon_voice            integer NOT NULL DEFAULT 0;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS addon_voice_expires_on date;
-- Salesmen bought beyond the plan's own number (Rs 99 a month each).
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS extra_salesmen         integer NOT NULL DEFAULT 0;

-- A refill lasts a year from the day it is added: a shop on a monthly plan must not lose it at the next renewal.
CREATE OR REPLACE FUNCTION add_voice_addon(p_business_id uuid, p_count integer)
RETURNS json LANGUAGE sql SET search_path = public, pg_temp AS $$
    UPDATE businesses
    SET addon_voice = CASE WHEN addon_voice_expires_on < current_date THEN 0 ELSE addon_voice END + p_count,
        addon_voice_expires_on = (current_date + interval '1 year')::date
    WHERE id = p_business_id
    RETURNING json_build_object('addon_voice', addon_voice, 'expires_on', addon_voice_expires_on);
$$;

CREATE OR REPLACE FUNCTION add_message_addon(p_business_id uuid, p_messages integer)
RETURNS json LANGUAGE sql SET search_path = public, pg_temp AS $$
    UPDATE businesses
    SET addon_messages = CASE WHEN addon_expires_on < current_date THEN 0 ELSE addon_messages END + p_messages,
        addon_expires_on = (current_date + interval '1 year')::date
    WHERE id = p_business_id
    RETURNING json_build_object('addon_messages', addon_messages, 'expires_on', addon_expires_on);
$$;

-- One spoken command that was understood. Never refuses: the words are already answered.
CREATE OR REPLACE FUNCTION spend_voice(p_business_id uuid, p_limit integer)
RETURNS json LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    v_month date := date_trunc('month', now() AT TIME ZONE 'Asia/Kolkata')::date;
    v_count integer;
    v_addon integer;
BEGIN
    INSERT INTO usage (business_id, period_month, voice_count)
    VALUES (p_business_id, v_month, 1)
    ON CONFLICT (business_id, period_month) DO UPDATE SET voice_count = usage.voice_count + 1
    RETURNING voice_count INTO v_count;

    IF v_count > p_limit THEN
        UPDATE businesses SET addon_voice = addon_voice - 1
        WHERE id = p_business_id AND addon_voice > 0
          AND (addon_voice_expires_on IS NULL OR addon_voice_expires_on >= current_date);
    END IF;
    SELECT CASE WHEN addon_voice_expires_on < current_date THEN 0 ELSE addon_voice END
      INTO v_addon FROM businesses WHERE id = p_business_id;
    RETURN json_build_object('used', v_count, 'refill', COALESCE(v_addon, 0));
END;
$$;
