# DDE-2 Global / Carrier / Error Reconciliation

Status: **CLOSED for fixture scope; campaign runtime deferred**

## Scope

This phase validates the multidimensional fixture against one canonical raw
record set. It does not add a database table, run a migration, alter the live
Producer, enable alerting or claim production accuracy.

Validated dimensions:

```text
GLOBAL/SYSTEM
CARRIER
ERROR_CODE
```

Campaign IDs are retained in fixtures but campaign runtime schema/mapping is
explicitly deferred because the active `calls_stream` table does not contain
`campaign_id`.

## Acceptance

- deterministic profiles and labels: PASS;
- carrier dimension coverage: PASS;
- canonical technical error mapping: PASS;
- global/carrier/error count reconciliation: PASS;
- duration validity: PASS;
- Golden Hour coverage: PASS;
- duplicate/missing/late delivery plan: PASS in replay fixture;
- raw `start_time`/`end_time`/duration contract: PASS;
- no SQL/schema/runtime changes: PASS.

Artifact:

```text
p1_8_evidence/dde1_multidimensional_audit.json
```

## Runtime boundary

The live database was audited read-only. `calls_stream` has complete raw
carrier/time/result fields but the active runtime table lacks `campaign_id`;
`call_timeseries_campaign` is also absent in that runtime. The live Producer
was not restarted for this audit and production alerting/Telegram was not
triggered.

## Decision

DDE-2 Global/Carrier/Error reconciliation is ready to close. The next phase
is DDE-3 event-time windows/watermarks/late correction over these verified
dimensions. Campaign runtime integration remains a separate deferred gate and
must not expand the current phase.
