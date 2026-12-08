# P1.4 hardening readiness review

H1-H5 are implemented as additive contracts and pure shadow-only logic. No
migration was run, no historical data was changed, no Telegram message was
sent, and no Carrier production alert or incident was created. System
detection behavior remains unchanged.

Implemented: UTC incident/candidate identity, nullable entity/error fields,
explicit `UNREVIEWED`, immutable evidence/review concepts with idempotency,
evaluation-id state idempotency, deduplicated shadow alert lifecycle, and
lightweight latency calculations that preserve missing timestamps.

Carrier Production Detection remains **NO-GO**. Trusted NOC/operations labels
are unavailable, so precision, recall, false-positive rate and true
end-to-end detection latency cannot be claimed. PostgreSQL adapter execution,
crash/restart and concurrent-worker fencing, operational delivery retry tests,
and measured production timestamps remain outstanding.

Before reconsidering GO: run migrations only in approved staging; review real
candidates against trusted incident records; validate replay/crash behavior;
measure actual ingestion-to-persistence latency; and obtain explicit
production enablement and rollback approval.
