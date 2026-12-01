-- Non-destructive consistency migration. Review and run manually.
-- It must not be executed automatically by the application.
BEGIN;

-- calls_stream is the raw recovery source and needs employee_id to rebuild
-- n_employees. NULL is allowed for legacy or external records.
ALTER TABLE public.calls_stream
    ADD COLUMN IF NOT EXISTS employee_id INTEGER;

-- Recover the raw employee mapping where the same call exists in the
-- business table. Legacy rows that have no matching business row remain NULL.
UPDATE public.calls_stream s
SET employee_id = c.employee_id
FROM public.calls c
WHERE c.call_id::bigint = s.call_id
  AND s.employee_id IS NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'fk_calls_stream_employee'
          AND conrelid = 'public.calls_stream'::regclass
    ) THEN
        ALTER TABLE public.calls_stream
            ADD CONSTRAINT fk_calls_stream_employee
            FOREIGN KEY (employee_id)
            REFERENCES public.employees(employee_id)
            ON DELETE SET NULL;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_calls_stream_start_time_employee
    ON public.calls_stream (start_time, employee_id);

-- Re-check the range before changing the identity column type. This raises a
-- clear error instead of silently truncating or deleting any value.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM public.calls
        WHERE call_id < 0 OR call_id > 9223372036854775807
    ) THEN
        RAISE EXCEPTION 'calls.call_id contains values outside BIGINT range';
    END IF;
END $$;

-- Preserve existing values while standardizing the high-volume call ID.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
              WHERE table_schema='public' AND table_name='calls'
                AND column_name='call_id' AND data_type='integer') THEN
        ALTER TABLE public.calls ALTER COLUMN call_id TYPE BIGINT;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_calls_start_time
    ON public.calls (start_time);

-- Keep runtime-created and clean-install defaults aligned.
ALTER TABLE public.call_timeseries
    ALTER COLUMN failed_carrier SET DEFAULT '-',
    ALTER COLUMN specific_error SET DEFAULT '-',
    ALTER COLUMN avg_duration SET DEFAULT 0.0;

-- Existing rows may contain NULL because the old runtime schema allowed it.
UPDATE public.call_timeseries
SET failed_carrier = COALESCE(failed_carrier, '-'),
    specific_error = COALESCE(specific_error, '-'),
    avg_duration = COALESCE(avg_duration, 0.0)
WHERE failed_carrier IS NULL
   OR specific_error IS NULL
   OR avg_duration IS NULL;

ALTER TABLE public.call_timeseries
    ALTER COLUMN failed_carrier SET NOT NULL,
    ALTER COLUMN specific_error SET NOT NULL,
    ALTER COLUMN avg_duration SET NOT NULL;

-- Explicit sequence synchronization for identity-backed calls.call_id.
DO $$
DECLARE
    seq_name text;
    max_id bigint;
BEGIN
    SELECT pg_get_serial_sequence('public.calls', 'call_id') INTO seq_name;
    SELECT COALESCE(MAX(call_id), 0) INTO max_id FROM public.calls;
    IF seq_name IS NOT NULL THEN
        PERFORM setval(seq_name::regclass, GREATEST(max_id, 1), max_id > 0);
    END IF;
END $$;

COMMIT;
