-- P1.4 H1/H2 additive validation contract. Not executed automatically.
-- All timestamps are UTC timestamptz. No detector or delivery code writes here.
BEGIN;
CREATE TABLE IF NOT EXISTS public.detection_incidents (
    incident_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    incident_key VARCHAR(150) NOT NULL UNIQUE,
    entity_type VARCHAR(20) NOT NULL,
    entity_id VARCHAR(150),
    start_time TIMESTAMPTZ NOT NULL,
    end_time TIMESTAMPTZ,
    error_signature VARCHAR(150),
    review_label VARCHAR(30) NOT NULL DEFAULT 'UNREVIEWED',
    evidence_source VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_detection_incident_entity CHECK (entity_type IN ('SYSTEM','CARRIER','CAMPAIGN')),
    CONSTRAINT ck_detection_incident_label CHECK (review_label IN ('UNREVIEWED','CONFIRMED','FALSE_POSITIVE','INCONCLUSIVE')),
    CONSTRAINT ck_detection_incident_time CHECK (end_time IS NULL OR end_time >= start_time)
);
CREATE INDEX IF NOT EXISTS idx_detection_incident_scope_time ON public.detection_incidents(entity_type, entity_id, start_time);

CREATE TABLE IF NOT EXISTS public.detection_evidence (
    evidence_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    incident_id BIGINT REFERENCES public.detection_incidents(incident_id) ON DELETE CASCADE,
    candidate_id VARCHAR(200), bucket_time TIMESTAMPTZ NOT NULL,
    entity_type VARCHAR(20) NOT NULL, entity_id VARCHAR(150), error_signature VARCHAR(150),
    calls_total INTEGER NOT NULL, technical_failures INTEGER NOT NULL,
    technical_failure_rate NUMERIC(12,8), error_count INTEGER,
    error_code_rate NUMERIC(12,8), error_code_share NUMERIC(12,8),
    correlation_id VARCHAR(255), source_reference VARCHAR(500) NOT NULL,
    captured_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_detection_evidence_entity CHECK (entity_type IN ('SYSTEM','CARRIER','CAMPAIGN')),
    CONSTRAINT ck_detection_evidence_counts CHECK (calls_total >= 0 AND technical_failures >= 0 AND (error_count IS NULL OR error_count >= 0)),
    CONSTRAINT uq_detection_evidence_snapshot UNIQUE(candidate_id, bucket_time, entity_type, entity_id, error_signature)
);
CREATE INDEX IF NOT EXISTS idx_detection_evidence_candidate ON public.detection_evidence(candidate_id, bucket_time);

CREATE TABLE IF NOT EXISTS public.detection_reviews (
    review_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    incident_id BIGINT NOT NULL REFERENCES public.detection_incidents(incident_id) ON DELETE CASCADE,
    candidate_id VARCHAR(200), review_label VARCHAR(30) NOT NULL,
    reviewer_id INTEGER REFERENCES public.employees(employee_id) ON DELETE SET NULL,
    reviewer_reference VARCHAR(150), rationale TEXT, submitted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    idempotency_key VARCHAR(200) NOT NULL UNIQUE,
    CONSTRAINT ck_detection_review_label CHECK (review_label IN ('CONFIRMED','FALSE_POSITIVE','INCONCLUSIVE'))
);
CREATE INDEX IF NOT EXISTS idx_detection_reviews_incident ON public.detection_reviews(incident_id, submitted_at);
COMMIT;
