"""P1.5-A Bytewax compatibility smoke flow.

This flow uses TestingSource only. It does not connect to Redis, PostgreSQL,
or any alerting service. The live Redis source is deliberately a later phase.
"""
from bytewax import operators as op
from bytewax.dataflow import Dataflow
from bytewax.testing import TestingSource


flow = Dataflow("scc-p1-5-runtime-smoke")
input_stream = op.input(
    "testing-source",
    flow,
    TestingSource([{"event": "p1.5-smoke", "value": 1}, {"event": "p1.5-smoke", "value": 2}]),
)
op.inspect("smoke-output", input_stream)
