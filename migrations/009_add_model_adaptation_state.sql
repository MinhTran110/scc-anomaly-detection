-- AD-5 shadow candidate/evaluation persistence. No production model mutation.
BEGIN;
CREATE TABLE IF NOT EXISTS public.model_adaptation_state
(
    candidate_id             VARCHAR(128) PRIMARY KEY,
    parent_model             VARCHAR(128) NOT NULL,
    algorithm                VARCHAR(128) NOT NULL,
    feature_name             VARCHAR(128) NOT NULL,
    window_size              INTEGER NOT NULL,
    adaptation_window_start  TIMESTAMP WITHOUT TIME ZONE,
    adaptation_window_end    TIMESTAMP WITHOUT TIME ZONE,
    controller_action        VARCHAR(64) NOT NULL,
    evaluation_status        VARCHAR(32) NOT NULL,
    recommendation           VARCHAR(64),
    accepted                 BOOLEAN NOT NULL DEFAULT false,
    model_update             BOOLEAN NOT NULL DEFAULT false,
    threshold_update         BOOLEAN NOT NULL DEFAULT false,
    candidate_payload        JSONB NOT NULL DEFAULT '{}'::jsonb,
    evaluation_payload       JSONB NOT NULL DEFAULT '{}'::jsonb,
    provenance               JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at               TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at               TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_model_adaptation_parent_time
    ON public.model_adaptation_state (parent_model, created_at);
CREATE INDEX IF NOT EXISTS idx_model_adaptation_recommendation
    ON public.model_adaptation_state (recommendation, evaluation_status);
COMMIT;
