# P1.5 controlled integration validation

Two deterministic integration tests were added in
`tests/test_p1_5_controlled_integration.py`.

## Test 1 — happy path, duplicate and conflict

It uses an isolated in-memory Redis Streams model and verifies:

* one source CDR creates one aggregate count;
* identical replay is ACKed without incrementing the count;
* conflicting payload for the same `call_id` is not ACKed or aggregated;
* a source CDR has one ACK boundary even when it produces output.

## Test 2 — crash, restart, replay and late classification

It injects a failure after state update but before output/checkpoint/ACK, then
restarts with the same durable state. Replay does not increment the count a
second time and the source message is ACKed exactly once after recovery. The
same controlled run verifies a too-late event is classified explicitly rather
than silently dropped.

These tests validate the consistency contract without touching operational
Redis, PostgreSQL, migrations, Telegram or alerts. They are not a replacement
for the later Docker/real-Redis integration run; that run must use one worker,
an isolated stream/group, a persistent checkpoint volume and controlled crash
injection.
