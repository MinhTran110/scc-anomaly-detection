# P1.5 integration evidence

The opt-in runner `scripts/p1_5_real_redis_integration.py` contains exactly two
real-Redis scenarios and prints a JSON evidence record.

## Scenario A — happy path, duplicate/conflict and late event

It checks source message count, received count, duplicate/conflict statuses,
ACK/pending state, event-time window observations and too-late classification.

## Scenario B — pending reclaim after consumer restart

It leaves one CDR pending under consumer A, creates consumer B, reclaims the
message with `XAUTOCLAIM`, ACKs it once and requires final pending count zero.

The runner uses only `p1_5_real_integration_stream` and
`p1_5_real_integration_v1`, and cleans both in a `finally`-equivalent cleanup
path after each scenario. It does not use operational SCC streams, PostgreSQL,
migrations, Telegram or alerts.

The runner is not part of the default unit suite because it requires a Redis
container. Execute it inside the Bytewax image on the SCC Docker network:

```bash
docker run --rm --network scc-outbound-timeseries_default \
  scc_bytewax:p1.5-c2 \
  python scripts/p1_5_real_redis_integration.py
```

The result is PASS only when both scenario records have `pass: true`.
