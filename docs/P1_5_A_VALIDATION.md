# P1.5-A validation

## Scope completed

P1.5-A adds only the dependency/version decision and pure replay/event-time
contracts. It does not create a Bytewax dataflow, connect to Redis, ACK Redis
messages, write PostgreSQL, add a migration, or alter SQL aggregation.

`requirements.txt` pins core `bytewax==0.21.1`. The separate `bytewax-redis`
package was intentionally not added: it is a separate connector with a
licensing and source/acknowledgment semantics decision still required. A
reviewed custom Redis source is preferred for compatibility with the existing
consumer-group recovery contract.

## Contracts added

`p1_5_streaming_contract.py` provides:

* canonical CDR validation through the existing `cdr_contract`;
* `start_time` as UTC event time;
* call-id identity independent of Redis message ID;
* 1/5/15-minute tumbling-window boundaries;
* receive-delay measurement;
* p50/p95/p99 summary with negative-clock/skew visibility;
* duplicate replay acceptance and conflicting-payload quarantine;
* a deterministic comparison observation shape.

## Current environment finding

The development host did not have `bytewax` or the `redis` Python package
installed in the host interpreter during audit. The repository already pins
`redis==5.0.3` for application/container dependencies. Installation and flow
execution are intentionally deferred until the selected runtime image and
connector are approved.

## P1.5-A gate

Pure contract tests are the only automated validation in this phase. The next
required action is to build/test the runtime image with Bytewax 0.21.1 and
validate a separate Redis consumer group in an isolated stream or disposable
Redis instance. Do not use `scc_aggregator_group` for that test and do not ACK
messages from the operational stream.

Status: **P1.5-A code contract complete; runtime connector validation pending.**
