# Persistent Event and Shadow State Integration — Phase Contract

Status: **APPROVED BOUNDARY / DESIGN GATE**

## Authorization

This phase may add schema, migrations, persistence, read-only API endpoints and
dashboard integration. It must not replace SQL baseline, modify P1.4
production detection, promote AD-2/ML/HST, activate ADWIN or infer campaign
identity.

## Required state families

### Event processing state

```text
event_id/call_id
source_stream_id
event_time
received_at
processed_at
output_written_at
ack_status
duplicate_status
conflict_status
late_status
revision
processing_status
error_code
```

### Shadow detection state

```text
bucket_time
window_minutes
scope/entity/error_code
detector_name
detector_version
status
score
threshold
candidate_state
persistence_streak
recovery_streak
revision
provenance
```

Detector names must remain distinct:

```text
P1_4_STATIC
AD2_DYNAMIC
ML_IF_ONLY
ML_ENGINE_FULL
HST_OFFLINE
```

## Delivery gates

Before migration execution:

1. write the versioned data contract and grain/key definitions;
2. add forward migration and explicit rollback script/plan;
3. add idempotent insert, duplicate/conflict, revision and query tests;
4. reconcile persisted results with raw CDR and SQL baseline;
5. verify Streamlit/API reads shadow state only;
6. capture a migration/runtime evidence artifact.

Campaign tables and `campaign_id` mapping are not included in this phase.
