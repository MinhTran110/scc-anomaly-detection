-- Cleanup duplicate auto-generated foreign keys on public.calls_stream
-- while preserving canonical named constraints (fk_calls_stream_employee,
-- fk_calls_stream_campaign). Safe and idempotent across all environments.
BEGIN;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'fk_calls_stream_employee'
          AND conrelid = 'public.calls_stream'::regclass
    ) AND EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'calls_stream_employee_id_fkey'
          AND conrelid = 'public.calls_stream'::regclass
    ) THEN
        ALTER TABLE public.calls_stream DROP CONSTRAINT calls_stream_employee_id_fkey;
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'fk_calls_stream_campaign'
          AND conrelid = 'public.calls_stream'::regclass
    ) AND EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'calls_stream_campaign_id_fkey'
          AND conrelid = 'public.calls_stream'::regclass
    ) THEN
        ALTER TABLE public.calls_stream DROP CONSTRAINT calls_stream_campaign_id_fkey;
    END IF;
END $$;

COMMIT;
