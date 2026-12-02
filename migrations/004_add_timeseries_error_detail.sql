-- Additive migration for full technical-failure breakdown.
-- Run manually on staging first. No existing table or row is deleted.
BEGIN;

CREATE TABLE IF NOT EXISTS public.call_timeseries_error_detail
(
    bucket_time  TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    carrier      VARCHAR(50) NOT NULL,
    error_code   VARCHAR(50) NOT NULL,
    calls_failed INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (bucket_time, carrier, error_code)
);

CREATE INDEX IF NOT EXISTS idx_timeseries_error_detail_carrier_time
    ON public.call_timeseries_error_detail (carrier, bucket_time);
CREATE INDEX IF NOT EXISTS idx_timeseries_error_detail_error_time
    ON public.call_timeseries_error_detail (error_code, bucket_time);

COMMIT;
