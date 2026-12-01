-- SCC OUTBOUND - MINIMAL DEMO INCIDENT MIGRATION
--
-- Giữ nguyên toàn bộ schema hiện tại trong timeseries.sql.
-- Migration này chỉ tạo một bảng incidents tối thiểu để phục vụ demo.
-- Không tạo incident_events, incident_notes, incident_evidence hoặc
-- incident_resolutions vì hệ thống hiện chưa có dữ liệu/backend tương ứng.

BEGIN;

CREATE TABLE IF NOT EXISTS public.incidents (
    incident_id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    incident_key     VARCHAR(150) NOT NULL UNIQUE,

    priority         VARCHAR(10) NOT NULL DEFAULT 'P2',
    status           VARCHAR(20) NOT NULL DEFAULT 'NEW',

    error_code       VARCHAR(50),
    anomaly_type     VARCHAR(50),
    affected_service VARCHAR(100) NOT NULL,
    affected_scope   VARCHAR(100),
    carrier          VARCHAR(50),

    detected_at      TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    last_seen_at     TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    assigned_to      INTEGER,
    detection_rule   VARCHAR(150),

    created_at       TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    updated_at       TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),

    CONSTRAINT ck_incidents_priority
        CHECK (priority IN ('P1', 'P2', 'P3')),

    CONSTRAINT ck_incidents_status
        CHECK (status IN ('NEW', 'ACKNOWLEDGED', 'INVESTIGATING', 'MITIGATED', 'RESOLVED')),

    CONSTRAINT ck_incidents_time_order
        CHECK (last_seen_at >= detected_at),

    CONSTRAINT fk_incidents_assigned_to
        FOREIGN KEY (assigned_to)
        REFERENCES public.employees(employee_id)
        ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_incidents_status_priority
    ON public.incidents (status, priority);

CREATE INDEX IF NOT EXISTS idx_incidents_detected_at
    ON public.incidents (detected_at DESC);

CREATE INDEX IF NOT EXISTS idx_incidents_error_code
    ON public.incidents (error_code);

CREATE INDEX IF NOT EXISTS idx_incidents_anomaly_type
    ON public.incidents (anomaly_type);

CREATE INDEX IF NOT EXISTS idx_incidents_assigned_to
    ON public.incidents (assigned_to);

CREATE INDEX IF NOT EXISTS idx_incidents_carrier
    ON public.incidents (carrier);

CREATE OR REPLACE FUNCTION public.set_incident_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_incidents_updated_at
    ON public.incidents;

CREATE TRIGGER trg_incidents_updated_at
BEFORE UPDATE ON public.incidents
FOR EACH ROW
EXECUTE FUNCTION public.set_incident_updated_at();

COMMIT;

-- Các bảng hiện tại không bị thay đổi:
-- customers, employees, campaigns, campaign_targets, call_results,
-- calls, calls_stream, call_timeseries.
