# P1.5 — Bytewax Streaming Processing: Architecture and Implementation Plan

## Scope reset — 2026-12-17

This plan is retained only for the parts that directly support the approved
objectives: diverse/reproducible CDR data engineering, 1m/5m/15m event-time
aggregation, watermarks/late events, and later adaptive detection evaluation.

Classification of the current P1/WS4 work:

```text
KEEP:       canonical CDR/result mappings, raw-to-SQL reconciliation,
            1m/5m/15m event-time semantics, bounded shadow replay tests
FINISH:     producer data diversity/reproducibility, live time semantics,
            fixed-range watermark/late-event evidence, minimal shadow ledger
SIMPLIFY:   Bytewax storage/API to one isolated output contract and minimum
            replay/recovery ledger; SQL remains the temporary validation baseline
DEFER:      official-source conversion, React promotion, Incident Copilot/RAG,
            ADWIN adaptation, any online learning activation
DROP:       enterprise observability/SLA/retention/governance work and any
            duplicate aggregation layer or chatbot implementation in this repo
```

The former activation/promotion language in this document is superseded by
the rule that Bytewax remains shadow-only until the two approved objectives
are stable. This is not authorization to change SQL, Producer, Redis, schema,
or runtime configuration in a planning audit.

## Canonical roadmap after scope reset

```text
1. Data diversity and reproducible fixtures
2. Shared CDR/result/campaign contracts and raw-source reconciliation
3. 1m/5m/15m event-time windows, watermark and late-event correction
4. Call-duration and Golden Hour analytics
5. Dynamic thresholds for irregular campaign schedules
6. Synthetic ground-truth evaluation
7. HST offline continuation and ADWIN research evaluation
8. Read-only Incident Copilot/RAG design, only after 1–7 are stable
```

SQL remains a temporary validation baseline during this roadmap. It must not
be expanded into a permanent duplicate analytics pipeline.

## 1. Scope and decision

This document is an audit and implementation plan only. It does not add a
Bytewax dependency, change source code, run a migration, change PostgreSQL,
enable alerts, or remove SQL aggregation.

The recommended first implementation is a **parallel Bytewax shadow pipeline**.
The existing Redis → PostgreSQL raw CDR → incremental SQL aggregate path remains
the baseline and source of operational truth. Bytewax produces independent
one-minute/five-minute/fifteen-minute observations for reconciliation only.

Bytewax must not replace `call_timeseries`, alter System detection thresholds,
or feed Carrier production alerts until correctness and latency evidence exists.

## 2. Audited current architecture

### Current data flow

```text
producer.py
  ├─ validate_cdr()
  ├─ Redis XADD: scc_call_stream
  ├─ DBWriter.save_calls_batch()
  │    ├─ calls_stream (raw CDR)
  │    └─ calls (compatibility table, when present)
  ├─ DBWriter.sync_timeseries_aggregation([affected 15-min bucket])
  │    ├─ call_timeseries
  │    └─ call_timeseries_error_detail
  └─ existing System/Telegram simulation/report path

dashboard_monitor.py / dashboard_data.py
  ├─ bounded raw calls_stream reads
  ├─ call_timeseries reads
  ├─ error_detail carrier/error breakdown
  └─ existing System detection and Carrier shadow analysis
```

### Redis details verified from source

`stream_engine.py` uses:

```text
stream key:    scc_call_stream
group:         scc_aggregator_group
new messages:  XREADGROUP ... >
pending:       XREADGROUP ... 0
recovery:      XAUTOCLAIM after min_idle_ms (default 60 seconds)
ack:           XACK only after persistence callback succeeds
```

Producer serialization goes through `serialize_cdr()`. Redis payload fields are
string values. Redis XADD has bounded exponential retries (three by default).
If Redis is unavailable, `publish_call()` returns false; it does not claim the
in-memory fallback is durable success. `StreamEngine` has an in-memory deque,
but the current publish path does not use it as a durable substitute.

### Important current-state finding

The repository contains a reliable consumer API in `StreamEngine`, but the
current `producer.py` only instantiates the engine and publishes records. A
search of the current source found no running `process_once()` consumer loop
connected to the producer's Redis stream. The producer persists the same CDR
directly through `DBWriter.save_calls_batch()` and calls incremental SQL
aggregation itself.

Therefore the actual current operational path is not:

```text
Redis consumer → PostgreSQL
```

It is:

```text
producer → Redis (transport/replay path)
producer → PostgreSQL raw + SQL aggregates
```

Bytewax must not assume that a Redis consumer already owns persistence or that
the existing consumer group is safe to share. A new Bytewax consumer identity
and an explicit ownership/acknowledgment design are required.

## 3. Canonical CDR contract

`cdr_contract.py` is the boundary shared by producer, Redis and DB writer.

Required fields:

```text
call_id, start_time, end_time, duration,
result_code, carrier, employee_id
```

Rules include:

* `call_id` is non-negative; `employee_id` is positive; duration is
  non-negative.
* `end_time` must not precede `start_time`.
* `duration` must equal `end_time - start_time`.
* timestamps must use consistent timezone semantics.
* `result_code` and `carrier` must be non-empty.
* `campaign_id` is optional and must be a positive integer when present.
* Raw `result_code` is preserved; semantic classification is separate.

Serialization is stable string-valued mapping. Bytewax should call the same
deserializer/validator and must not create a second CDR schema.

## 4. Existing persistence and idempotency

`DBWriter.save_calls_batch()` writes `calls_stream` with:

```sql
ON CONFLICT (call_id) DO NOTHING
```

Before insertion it compares an existing `call_id` payload. Identical replay is
accepted as idempotent; a different payload for the same `call_id` is rejected
as a data-integrity conflict. Dual-write success requires every configured DB
target to succeed; partial success remains retryable.

SQL aggregation is bucket-scoped and idempotent:

* affected 15-minute buckets are recomputed from raw `calls_stream`;
* `call_timeseries` uses `ON CONFLICT (bucket_time) DO UPDATE`;
* error detail uses the `(bucket_time, carrier, error_code)` key;
* a durable `aggregate_rebuild_queue` coalesces affected buckets;
* reconciliation methods compare raw CDRs with summary/detail rows.

This raw-recompute model is the correctness baseline for Bytewax.

## 5. Canonical metrics and dimensions

The existing classification in `result_mapping.py` must be reused:

```text
technical failures:
  503_CONGESTION, 500_SERVER_ERROR, 504_GATEWAY_TIMEOUT,
  429_TOO_MANY_REQUESTS, 408_REQUEST_TIMEOUT
business failures:
  BUSY, NO_ANSWER, VOICEMAIL, WRONG_NUMBER
connected:
  ANSWERED, CALLBACK_REQUESTED, NOT_INTERESTED
```

For every window and scope, Bytewax must calculate the same counts as
`canonical_metrics.metric_counts()`:

```text
calls_total
calls_answered
calls_connected
technical_failures / calls_failed alias
business_failures
unknown_results
avg_duration
n_employees
```

Canonical rates remain distinct:

```text
answer_rate
connection_rate
technical_failure_rate
business_failure_rate
unknown_result_rate
```

For error code `e`:

```text
error_code_rate  = error_count(e) / calls_total
error_code_share = error_count(e) / technical_failures
```

Metrics are required at:

```text
SYSTEM
CARRIER (raw denominator must be carrier's all CDRs)
ERROR_CODE
SYSTEM + ERROR_CODE
CARRIER + ERROR_CODE
```

Campaign remains excluded from the initial Bytewax scope. It may be added only
after campaign identity coverage and activity semantics are validated.

## 6. Proposed Bytewax architecture

```text
                         +------------------------------+
                         | Existing producer            |
                         | validate → XADD Redis        |
                         | direct raw DB write           |
                         +---------------+--------------+
                                         |
                                         v
                         +------------------------------+
                         | Redis Stream scc_call_stream  |
                         | existing group retained      |
                         +---------------+--------------+
                                         |
                     new Bytewax group/consumer identity
                                         |
                                         v
       +------------------+   +-----------------------------+
       | CDR deserialize  |-->| event-time assigner          |
       | canonical validate|  | start_time + watermark       |
       +------------------+   +--------------+--------------+
                                             |
                         +-------------------+-------------------+
                         |                                       |
                         v                                       v
                keyed window state                         late-event side output
                SYSTEM/CARRIER/ERROR                        metrics + replay queue
                         |                                       |
                         +-------------------+-------------------+
                                             v
                         Bytewax shadow sink / comparison output
                                             |
                +----------------------------+----------------------------+
                | no production schema initially; bounded audit output    |
                | compare against calls_stream and SQL aggregates          |
                +---------------------------------------------------------+

Existing PostgreSQL SQL aggregate and dashboard remain unchanged baseline.
```

The first Bytewax source should read a dedicated Redis consumer group, not the
existing `scc_aggregator_group`, to avoid stealing pending messages from any
future persistence consumer. Redis acknowledgment ownership must be specified
before enabling the flow. The safest first mode is a non-destructive shadow
reader whose operational replay/ack policy is tested independently.

## 7. Event time, windows and watermarks

### Event timestamp

Use the validated CDR `start_time` as event time because all current aggregate
and detection logic groups by call start. `end_time` is retained for data
quality and latency analysis, not used as the aggregate timestamp.

The fact that a completed CDR is emitted only after the call ends means:

```text
receive delay = receive/processing time - start_time
```

This must be measured, not replaced by a fixed assumption. In the current
producer simulation, records are generated with both timestamps and published
before a simulated bucket delay completes; real feeds may differ. P1.5 must
measure the actual distribution from production-like input.

### Recommended initial windows

| Window | Type | Purpose | Initial evaluation |
|---|---|---|---|
| 1 minute | tumbling | near-real-time operational metric | every minute |
| 5 minutes | tumbling | smoothing and anomaly context | every minute, finalized by event time |
| 15 minutes | tumbling | direct comparison with current SQL baseline | every minute, final at watermark |

Use tumbling windows first. Sliding windows add state and reconciliation
complexity without being necessary to prove the first Bytewax path. A later
anomaly layer may evaluate the last completed 15-minute window every minute,
but must not count a partially finalized window as equivalent to SQL.

### Initial watermark/allowed lateness proposal

Do not hard-code the value before measuring. Use a configurable starting
proposal of:

```text
watermark lag:       p99 measured receive delay + safety margin
allowed lateness:    15 minutes initially, configurable
```

For a first staging experiment, a practical provisional value is 5 minutes of
watermark lag plus 15 minutes allowed lateness, subject to observed data. The
watermark must be based on event-time progress, not wall-clock bucket length.

Late events within allowed lateness update the corresponding in-memory window
and emit a correction. Events later than allowed lateness go to a late-event
reconciliation path and must not silently disappear.

## 8. Late events and correction model

Bytewax should maintain a keyed state record such as:

```text
(window_end, dimension_scope, dimension_key, result_code/error_code)
```

For every event:

1. Validate and deduplicate by `call_id`.
2. Assign `start_time` event time.
3. Update the 1/5/15-minute in-memory state.
4. Emit provisional updates as permitted by the watermark.
5. Emit a correction when a late event arrives within allowed lateness.
6. Route too-late events to a bounded audit/reconciliation output.

The first phase should not write corrections into existing production aggregate
tables. It should compare corrected Bytewax output against a fresh raw SQL
recompute. If a future sink is introduced, it must use a version or revision
per `(window, scope, dimension)` so an old correction cannot overwrite a newer
one.

## 9. Deduplication and restart

`call_id` is the natural event identity, but the implementation must distinguish:

```text
same call_id + same payload       idempotent duplicate
same call_id + different payload  data-integrity conflict
different call_id                 distinct event
```

Bytewax state/checkpointing must persist enough identity to prevent a replayed
Redis message from incrementing window counts twice. Redis message ID alone is
not sufficient because the same CDR may be republished with a new stream ID.

Restart requirements:

* restore Bytewax state/checkpoint;
* resume from the correct Redis group position;
* replay pending messages safely;
* deduplicate by `call_id`;
* do not double-count a finalized window;
* re-emit deterministic corrections where needed.

If Bytewax cannot provide the required checkpoint/source semantics for the
selected Redis integration, it must remain a read-only comparison consumer and
not become the owner of persistence.

## 10. PostgreSQL integration strategy

### Phase 1: no new table and no migration

Bytewax writes comparison results to a bounded file/object or test sink, or
keeps them in a staging-only adapter. Existing PostgreSQL tables remain the
baseline. This satisfies the requirement not to create a large replacement for
`call_timeseries` before proving need.

### Phase 2: controlled comparison persistence

Only after Phase 1 proves the output contract should a small additive comparison
store be considered. It must retain a bounded window and include:

```text
window_start/window_end
scope and dimension
metric counts
watermark/finalization status
revision
source/evaluation version
```

No migration is proposed now. The need, retention, indexes and write volume
must be demonstrated by Phase 1 results.

### Existing SQL baseline

`calls_stream`, `call_timeseries` and `call_timeseries_error_detail` remain
authoritative for reconciliation. `DBWriter.reconcile_timeseries()`,
`reconcile_error_detail()` and `reconcile_detail_rollups()` should be reused
or mirrored as comparison queries rather than replaced.

## 11. Reconciliation strategy

For each completed comparison interval, query raw `calls_stream` using the same
event-time half-open interval and canonical result sets as Bytewax. Compare at
these grains:

```text
window
window + carrier
window + error_code
window + carrier + error_code
```

Required checks:

* total row counts;
* technical/business/unknown counts;
* average duration with a defined rounding rule;
* every carrier denominator;
* every error count;
* error rate and error share;
* late-event corrections;
* duplicate/conflict counts;
* missing windows versus intentionally empty windows.

Acceptance should be exact for integer counts and use an explicit numeric
tolerance only for average/rate representation. Any mismatch must be
classified as one of:

```text
validation/filter mismatch
timezone or boundary mismatch
late-event finalization mismatch
duplicate handling mismatch
source lag/missing data
SQL implementation defect
Bytewax implementation defect
```

Do not average away Carrier-specific mismatches: a matching System total can
hide a wrong Carrier denominator or an error-code assignment.

## 12. Implementation phases and dependencies

### P1.5-A — audit and measurement (first implementation phase)

No production behavior change.

Deliverables:

1. Confirm the selected Bytewax version and Redis input integration.
2. Add a replayable test fixture from canonical CDR records, without changing
   the CDR contract.
3. Measure receive delay (`received_at - start_time`) and event lateness from a
   representative stream sample.
4. Define the Bytewax output record and exact metric contract.
5. Prove Redis consumer-group isolation in a disposable/staging stream.

Dependencies: Bytewax compatibility decision, staging Redis or isolated stream,
representative CDR sample, and no production alert enablement.

### P1.5-B — pure streaming operator

Implement a local/replayable Bytewax flow with no PostgreSQL writes:

* deserialize through `cdr_contract`;
* deduplicate by `call_id`;
* event-time assignment;
* 1/5/15-minute tumbling windows;
* System, Carrier and Error metrics;
* watermark/late-event outputs;
* deterministic serialized results.

Dependencies: P1.5-A output contract and measured delay distribution.

### P1.5-C — shadow Redis source and reconciliation

Run a separate Bytewax consumer group in parallel with the existing pipeline.
Compare finalized and corrected outputs against raw SQL recomputation and the
existing aggregate/detail tables. No production aggregate writes.

Dependencies: P1.5-B, isolated consumer group, replay/restart test harness.

### P1.5-D — optional staging sink

Only if comparison output volume and operational queries justify it, design a
small additive staging comparison sink. Do not turn it into the production
aggregate source yet.

### P1.5-E — decision gate

Decide whether Bytewax is sufficiently correct and lower-latency to feed a
non-alerting analytics view. SQL remains the fallback and source of truth until
the gate passes.

## 13. Test plan

### Correctness

* One valid CDR produces one count per relevant dimension.
* Every canonical result category maps identically to SQL.
* Carrier denominator includes all carrier CDRs, not only failures.
* Error detail counts only technical failures.
* Empty windows are distinguished from missing data.
* Campaign is absent from the initial flow.

### Duplicate/replay

* Same Redis message replayed after crash does not double-count.
* Same CDR with a new Redis message ID does not double-count.
* Conflicting payload for one `call_id` is quarantined and visible.
* Duplicate evaluation does not emit a second finalized result.

### Time and lateness

* Event in the same window before watermark is counted.
* Event arriving late but within allowed lateness creates a correction.
* Event beyond allowed lateness is visible in a late-event output.
* Boundary timestamps use half-open intervals consistently.
* `start_time` event time is not replaced by processing time.
* CDRs received after call completion are measured by actual delay.

### Recovery

* Restart restores state/checkpoint.
* Redis pending messages are replayed safely.
* A partial sink failure does not advance the source acknowledgment incorrectly.
* Missing Redis input or database comparison output is observable.
* Reconciliation after restart converges to raw SQL results.

## 14. Evaluation criteria

### Correctness gate

For a representative replay and staging stream:

```text
integer count mismatch: 0
Carrier denominator mismatch: 0
error-code count mismatch: 0
unclassified mismatch: 0
unexplained late/missing events: 0
```

Rate and average differences must be within a documented serialization
tolerance after counts match.

### Latency gate

Measure, do not claim, at least:

```text
CDR start_time → Redis receive
Redis receive → Bytewax process
event time → provisional metric
event time → finalized metric
late correction delay
```

Report p50/p95/p99 and missing timestamp counts. Compare with the current
15-minute SQL update behavior. A 15-minute bucket duration is not itself a
latency measurement.

### Throughput gate

Measure:

```text
events/sec input and output
batch size
CPU/memory
state size growth
Redis pending count
checkpoint duration
reconciliation lag
```

Use realistic bursts and the largest expected carrier/error cardinality. Do not
accept a throughput result that drops late events or duplicates counts.

## 15. Risks and decisions required

### Risks

* Current source has Redis publishing and Redis consumer primitives but no
  active Redis consumer persistence loop; Bytewax ownership must be explicit.
* Sharing `scc_aggregator_group` could steal or reorder messages.
* Completed-call emission creates receive delay relative to `start_time`.
* Bytewax correction semantics may differ from current SQL recomputation.
* In-memory state without a proven checkpoint can lose or double-count windows.
* Existing timestamp columns are `timestamp without time zone`; timezone policy
  must be fixed before cross-process event-time comparison.
* Producer currently performs direct PostgreSQL persistence and incremental SQL
  aggregation, so a Bytewax shadow path may observe the same event independently
  rather than replace an existing consumer.
* Existing Telegram/System paths are outside this streaming plan and must remain
  unchanged.

### Decisions required before implementation

1. Which Redis stream is the supported source: existing `scc_call_stream` or a
   new dedicated stream?
2. Should Bytewax use a separate consumer group and never ACK shared messages
   in Phase 1?
3. What is the approved Bytewax version and Redis connector/API?
4. What staging/replay dataset represents real receive delay and late events?
5. What watermark and allowed lateness are justified by measured data?
6. How should ambiguous timezone-naive database timestamps be interpreted?
7. What is the bounded shadow output sink for Phase 1?
8. What exact revision/correction semantics are required by consumers?
9. Is a database integration test environment available, without changing the
   current operational database?
10. What evidence is sufficient to consider Bytewax for non-alerting analytics?

## 16. Recommended first implementation

Implement **P1.5-A only** first:

```text
Bytewax dependency/version decision
→ canonical CDR replay fixture
→ receive-delay measurement
→ isolated Redis consumer-group proof
→ output schema and reconciliation contract
```

Do not yet add PostgreSQL writes, migrations, alert integration, anomaly
threshold changes, Campaign processing or removal of SQL aggregation. After
P1.5-A is reviewed, implement the pure replayable flow in P1.5-B and require
exact System/Carrier/Error reconciliation before connecting a live shadow
consumer.

Current recommendation: **PLAN / NO IMPLEMENTATION STARTED**.
