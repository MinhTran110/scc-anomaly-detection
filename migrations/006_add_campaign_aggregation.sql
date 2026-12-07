-- Additive campaign identity and aggregate. Legacy raw rows remain NULL.
BEGIN;

ALTER TABLE public.calls_stream
    ADD COLUMN IF NOT EXISTS campaign_id INTEGER;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'fk_calls_stream_campaign'
          AND conrelid = 'public.calls_stream'::regclass
    ) THEN
        ALTER TABLE public.calls_stream
            ADD CONSTRAINT fk_calls_stream_campaign
            FOREIGN KEY (campaign_id)
            REFERENCES public.campaigns(campaign_id)
            ON DELETE SET NULL;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_calls_stream_start_campaign
    ON public.calls_stream (start_time, campaign_id);

CREATE TABLE IF NOT EXISTS public.call_timeseries_campaign (
    bucket_time         TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    campaign_id         INTEGER NOT NULL DEFAULT 0,
    calls_total         INTEGER NOT NULL DEFAULT 0,
    calls_answered      INTEGER NOT NULL DEFAULT 0,
    calls_connected     INTEGER NOT NULL DEFAULT 0,
    technical_failures  INTEGER NOT NULL DEFAULT 0,
    business_failures   INTEGER NOT NULL DEFAULT 0,
    unknown_results     INTEGER NOT NULL DEFAULT 0,
    avg_duration        NUMERIC(12, 2) NOT NULL DEFAULT 0.0,
    n_employees         INTEGER NOT NULL DEFAULT 0,
    is_imputed          BOOLEAN NOT NULL DEFAULT false,
    created_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    PRIMARY KEY (bucket_time, campaign_id)
);

CREATE INDEX IF NOT EXISTS idx_timeseries_campaign_id_time
    ON public.call_timeseries_campaign (campaign_id, bucket_time);

COMMIT;
