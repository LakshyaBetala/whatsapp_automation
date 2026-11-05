-- AI reads per shop per month (app/services/ai_budget.py). Every Gemini call
-- made for a shop takes one, under a row lock, so two at once can never both
-- spend the last one. Over the allowance, llm.generate returns None and the
-- caller does what it already does when the AI is down: the owner reads the
-- message, ASVA never guesses. The code allows everything until this runs.
CREATE TABLE IF NOT EXISTS ai_usage (
  business_id   uuid NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
  period_month  date NOT NULL,
  calls         integer NOT NULL DEFAULT 0,
  PRIMARY KEY (business_id, period_month)
);

-- Deny the public anon key, as every ASVA table does (037_rls_lockdown.sql).
ALTER TABLE public.ai_usage ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION consume_ai_call(p_business_id uuid, p_limit integer)
RETURNS json
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
    v_month date := date_trunc('month', now())::date;
    v_calls integer;
BEGIN
    INSERT INTO ai_usage (business_id, period_month, calls)
    VALUES (p_business_id, v_month, 0)
    ON CONFLICT (business_id, period_month) DO NOTHING;

    SELECT calls INTO v_calls FROM ai_usage
    WHERE business_id = p_business_id AND period_month = v_month
    FOR UPDATE;

    IF v_calls < p_limit THEN
        UPDATE ai_usage SET calls = calls + 1
        WHERE business_id = p_business_id AND period_month = v_month;
        RETURN json_build_object('allowed', true, 'count', v_calls + 1);
    END IF;
    RETURN json_build_object('allowed', false, 'count', v_calls);
END;
$$;
