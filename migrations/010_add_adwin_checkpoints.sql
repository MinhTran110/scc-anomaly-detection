-- Additive ADWIN shadow checkpoint state. Never used for production learning.
BEGIN;
CREATE TABLE IF NOT EXISTS public.adwin_signal_checkpoint
(
    signal_name          VARCHAR(64) NOT NULL,
    detector_version     VARCHAR(64) NOT NULL,
    state_version        VARCHAR(32) NOT NULL DEFAULT 'ad5.adwin.state.v1',
    last_event_time      TIMESTAMP WITH TIME ZONE,
    last_observation_id  VARCHAR(256),
    state                JSONB NOT NULL DEFAULT '{}'::jsonb,
    revision             INTEGER NOT NULL DEFAULT 0,
    mode                 VARCHAR(32) NOT NULL DEFAULT 'SHADOW_ONLY',
    updated_at           TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    PRIMARY KEY (signal_name, detector_version)
);
CREATE INDEX IF NOT EXISTS idx_adwin_checkpoint_event_time
    ON public.adwin_signal_checkpoint (last_event_time);
COMMIT;
