-- P1.4 H3-H5 shadow persistence only. No production delivery.
BEGIN;
CREATE TABLE IF NOT EXISTS public.detection_shadow_state (
    state_key VARCHAR(255) PRIMARY KEY, entity_type VARCHAR(20) NOT NULL, entity_id VARCHAR(150),
    metric VARCHAR(100) NOT NULL, evaluation_version VARCHAR(50) NOT NULL,
    last_evaluation_id VARCHAR(255), state VARCHAR(40) NOT NULL,
    persistence_streak INTEGER NOT NULL DEFAULT 0, recovery_streak INTEGER NOT NULL DEFAULT 0,
    bucket_time TIMESTAMPTZ, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_shadow_state_entity CHECK (entity_type IN ('SYSTEM','CARRIER','CAMPAIGN')),
    CONSTRAINT ck_shadow_state_streak CHECK (persistence_streak >= 0 AND recovery_streak >= 0)
);
CREATE TABLE IF NOT EXISTS public.detection_shadow_alerts (
    alert_key VARCHAR(255) PRIMARY KEY, entity_type VARCHAR(20) NOT NULL, entity_id VARCHAR(150),
    metric VARCHAR(100) NOT NULL, error_signature VARCHAR(150), candidate_id VARCHAR(200), incident_id BIGINT,
    state VARCHAR(30) NOT NULL, first_detected_at TIMESTAMPTZ NOT NULL, last_observed_at TIMESTAMPTZ NOT NULL,
    acknowledged_at TIMESTAMPTZ, recovered_at TIMESTAMPTZ, resolved_at TIMESTAMPTZ,
    CONSTRAINT fk_shadow_alert_incident FOREIGN KEY (incident_id) REFERENCES public.detection_incidents(incident_id) ON DELETE SET NULL,
    CONSTRAINT ck_shadow_alert_state CHECK (state IN ('OPEN','ACKNOWLEDGED','RECOVERING','RESOLVED'))
);
CREATE TABLE IF NOT EXISTS public.detection_latency_samples (
    latency_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, candidate_id VARCHAR(200), alert_key VARCHAR(255),
    event_time TIMESTAMPTZ, received_at TIMESTAMPTZ, processed_at TIMESTAMPTZ,
    aggregation_completed_at TIMESTAMPTZ, detection_evaluation_at TIMESTAMPTZ, alert_created_at TIMESTAMPTZ,
    alert_delivered_at TIMESTAMPTZ, recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_latency_sample UNIQUE (candidate_id, detection_evaluation_at)
);
COMMIT;
