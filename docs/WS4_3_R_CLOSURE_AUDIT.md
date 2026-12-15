# WS4.3-R – HST Experimental Review & Closure Audit

## Decision

The three identified blockers were audited. The offline HST contract is now
closed for experimental execution, with one explicit limitation: a real
statistical baseline artifact was not available in the repository run, so the
baseline comparison report is `BASELINE_UNAVAILABLE`, not a claimed aligned
comparison.

## Results

### Input and schema

- Frozen WS4.2 dataset ID is validated against the optional dataset manifest.
- `feature_schema_version` must equal `ws4.1.sql.v1`.
- Exact feature key set is validated against `FEATURE_ORDER`.
- Window size and window boundary contract are validated.
- Duplicate observation IDs are rejected.

### Prequential and warm-up

Protocol is explicitly:

```text
WARMUP: update only, no score
after warm-up: score, emit, then update
```

The current experiment configuration is five observations per entity. Output
records include `status`, `history_before_observation`, and
`warmup_observations`. The rebuilt artifact recorded:

```text
rows:         7,976
warmup rows:     20
scored rows:  7,956
unscored:         0
```

### Synthetic separation

Synthetic scenarios remain behavior-only artifacts and are marked
`not_real_world_evaluation=true`. They never replace real SQL-derived
evaluation and never produce accuracy claims.

### Determinism and provenance

Experiment manifest records dataset ID, dataset manifest path, feature schema,
feature order, HST version, output schema, trees, depth, seed, warm-up policy,
protocol and experiment ID. Targeted reruns are deterministic.

### Baseline adapter

`load_baseline_jsonl()` and `baseline_adapter()` are implemented. They validate
baseline observation IDs, reject duplicate/missing IDs in the supplied artifact,
and emit `ALIGNED` or `BASELINE_MISSING` without fabricating values.

The current evaluation run supplied no statistical baseline artifact:

```text
status:  BASELINE_UNAVAILABLE
aligned: 0
missing: 7,976
```

Therefore statistical comparison is contract-ready but not empirically aligned
in this run. This is a limitation, not an accuracy result.

## Evidence

```text
/home/admin/scc-outbound-timeseries/p1_6_evidence/ws4_3_hst-offline-20261215-03/
```

Targeted tests:

```text
5 passed
```

Python compilation and `git diff --check` passed.

## Final status

```text
Input/schema enforcement:       PASS
Fixed feature order:            PASS
Score-before-update:            PASS
Warm-up/learning eligibility:  PASS
Synthetic/real separation:     PASS
Deterministic configuration:    PASS
Baseline adapter implementation: PASS (JSONL contract)
Real baseline alignment:        NOT AVAILABLE in current artifact
Real-world accuracy:            UNAVAILABLE (no trusted labels)
```

WS4.3-R is **CLOSED for offline experimental foundation**, not for production
deployment or statistical-performance claims. A future evaluation run may
provide a concrete statistical baseline JSONL artifact; until then its status
must remain `BASELINE_UNAVAILABLE`.

HST production deployment, online scoring, Bytewax ML integration, ADWIN,
Learning Controller, alerting, Telegram, SQL changes and Dashboard changes
remain disabled.
