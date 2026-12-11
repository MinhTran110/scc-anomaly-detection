"""P1.5-B live shadow flow; opt-in and not used by the default service CMD."""
import os

from bytewax import operators as op
from bytewax.dataflow import Dataflow

from .jsonl_sink import JSONLAckSink
from .redis_stream_source import source_from_env
from .live_stateful_aggregation import aggregate_mapper
from .analytics_sink import AnalyticsSink


flow = Dataflow("scc-p1-5-redis-shadow")
events = op.input("redis-shadow-source", flow, source_from_env())
keyed_events = op.key_on("key-by-global-state", events, lambda item: "global")
aggregates = op.stateful_flat_map("event-time-aggregation", keyed_events, aggregate_mapper)
op.output(
    "jsonl-shadow-sink",
    aggregates,
    AnalyticsSink(
        os.getenv("BYTEWAX_OUTPUT_PATH", "/var/lib/bytewax/output/analytics.jsonl"),
        os.getenv("REDIS_HOST", "redis"),
        int(os.getenv("REDIS_PORT", "6379")),
        int(os.getenv("REDIS_DB", "0")),
        os.getenv("BYTEWAX_LEDGER_PATH", "/var/lib/bytewax/checkpoint/source_ledger.sqlite3"),
    ),
)
