-- Durable schema/migration metadata and aggregate rebuild requests.
-- This migration is additive and must be run by the deployment migration job.
BEGIN;

CREATE TABLE IF NOT EXISTS public.schema_migrations (
    version       VARCHAR(100) PRIMARY KEY,
    applied_at    TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    checksum      VARCHAR(128) NOT NULL
);

CREATE TABLE IF NOT EXISTS public.aggregate_rebuild_queue (
    bucket_time       TIMESTAMP WITHOUT TIME ZONE PRIMARY KEY,
    status            VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    attempts          INTEGER NOT NULL DEFAULT 0,
    requested_at      TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    locked_at         TIMESTAMP WITHOUT TIME ZONE,
    completed_at      TIMESTAMP WITHOUT TIME ZONE,
    last_error        TEXT,
    CONSTRAINT ck_aggregate_rebuild_status
        CHECK (status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED'))
);

CREATE INDEX IF NOT EXISTS idx_aggregate_rebuild_queue_status
    ON public.aggregate_rebuild_queue (status, requested_at);

COMMIT;
