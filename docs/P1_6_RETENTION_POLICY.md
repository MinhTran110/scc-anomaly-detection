# P1.6 bounded state and retention policy

## Scope status after 2026-12-17 audit

**SIMPLIFY.** Retain only the minimum in-process/shadow ledger and replay
recovery needed to validate Bytewax windows and late events. Do not turn this
document into a formal enterprise retention, archive, compliance or lifecycle
program. SQL remains the temporary validation baseline.

Status: **implemented in isolated shadow path; cleanup/recovery evidence required before closure**.

## Rules

- Retention is based on Event Time.
- The cleanup cutoff is `watermark - allowed_lateness - recovery_safety_margin`.
- Event state is retained through the maximum window end that can still be affected.
- Revision/window metadata is retained while its window end is inside the recovery horizon.
- Finalized alone is never sufficient for cleanup.
- Only materialized and ACKed ledger rows may be archived.
- Archived source IDs remain deduplication records; replay of an archived ID is ACKed without rematerialization.
- Cleanup is explicit, auditable, and must precede no ACK or destructive source action.

## Recovery invariant

After cleanup and restart, pending Redis messages are reclaimed, active and archived ledger identity is checked, and no valid observation is lost or materialized twice.

The isolated implementation uses `streaming.retention.cleanup_aggregation_state` and `archive_and_purge_ledger`. Production activation remains deferred; SQL and Dashboard are unchanged.
