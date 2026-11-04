-- Yearly plans with WhatsApp messages included (decided 5 Nov 2026), and add-on
-- message packs. See docs/superpowers/specs/2026-11-05-pricing-caps-video-design.md.
--
-- price_version picks a shop's price list (app/models.py plan_limits):
--   '2026-10' = the monthly plans every existing shop is on (they keep them)
--   '2026-11' = yearly: Lite Rs 7,999 / 500 msgs a month, Collect Rs 10,999 /
--               1,500, Recover Rs 14,999 / 3,000, all + GST
-- Existing rows are pinned to 2026-10; the column then defaults to 2026-11, so
-- only shops created from now on get the yearly list. The code reads a missing
-- column as 2026-10, so running the app before this migration changes nothing.
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS price_version text;
UPDATE businesses SET price_version = '2026-10' WHERE price_version IS NULL;
ALTER TABLE businesses ALTER COLUMN price_version SET DEFAULT '2026-11';
ALTER TABLE businesses ALTER COLUMN price_version SET NOT NULL;

-- Add-on messages: Rs 399 + GST buys 1,000, spent only after the month's plan
-- allowance, valid until the shop's renewal (addon_expires_on).
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS addon_messages integer NOT NULL DEFAULT 0;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS addon_expires_on date;

-- Add bought messages in one statement, so a concurrent send's decrement is
-- never overwritten. Expiry moves to the shop's current renewal date.
CREATE OR REPLACE FUNCTION add_message_addon(p_business_id uuid, p_messages integer)
RETURNS json
LANGUAGE sql
SET search_path = public, pg_temp
AS $$
    UPDATE businesses
    SET addon_messages = addon_messages + p_messages,
        addon_expires_on = plan_expires_on
    WHERE id = p_business_id
    RETURNING json_build_object('addon_messages', addon_messages, 'expires_on', addon_expires_on);
$$;

-- increment_usage_if_allowed (002) plus the add-on spill-over, under the same
-- row lock, so two sends at once can never both spend the last message.
CREATE OR REPLACE FUNCTION consume_message_quota(p_business_id uuid, p_limit integer)
RETURNS json
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
    v_month date := date_trunc('month', now())::date;
    v_count integer;
    v_addon integer;
    v_exp   date;
BEGIN
    INSERT INTO usage (business_id, period_month, message_count)
    VALUES (p_business_id, v_month, 0)
    ON CONFLICT (business_id, period_month) DO NOTHING;

    SELECT message_count INTO v_count FROM usage
    WHERE business_id = p_business_id AND period_month = v_month
    FOR UPDATE;

    IF v_count < p_limit THEN
        UPDATE usage SET message_count = message_count + 1
        WHERE business_id = p_business_id AND period_month = v_month;
        RETURN json_build_object('allowed', true, 'count', v_count + 1, 'source', 'plan');
    END IF;

    SELECT addon_messages, addon_expires_on INTO v_addon, v_exp
    FROM businesses WHERE id = p_business_id
    FOR UPDATE;

    IF COALESCE(v_addon, 0) > 0 AND (v_exp IS NULL OR v_exp >= current_date) THEN
        UPDATE businesses SET addon_messages = addon_messages - 1 WHERE id = p_business_id;
        RETURN json_build_object('allowed', true, 'count', v_count, 'source', 'addon',
                                 'addon_left', v_addon - 1);
    END IF;

    RETURN json_build_object('allowed', false, 'count', v_count, 'source', 'none',
                             'addon_left', COALESCE(v_addon, 0));
END;
$$;
