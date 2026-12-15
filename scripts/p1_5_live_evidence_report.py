"""Summarize preserved live Bytewax output and ledger evidence."""
from __future__ import annotations

import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path


def main(output_path: str, ledger_path: str):
    rows = [json.loads(line) for line in Path(output_path).read_text().splitlines() if line.strip()]
    ledger = sqlite3.connect(ledger_path)
    ledger_rows = ledger.execute("SELECT source_message_id, materialized, acked FROM source_ledger").fetchall()
    report = {
        "output_rows": len(rows),
        "unique_observations": len({(r.get("source_message_id"), r.get("window_minutes"), r.get("window_start"), r.get("scope"), r.get("dimension"), r.get("revision")) for r in rows}),
        "unique_source_messages": len({r.get("source_message_id") for r in rows}),
        "classifications": dict(Counter(r.get("classification") for r in rows)),
        "windows": dict(Counter(r.get("window_minutes") for r in rows)),
        "finalized": dict(Counter(r.get("finalized") for r in rows)),
        "revision_counts": dict(Counter(r.get("revision") for r in rows)),
        "ledger_rows": len(ledger_rows),
        "ledger_materialized": sum(row[1] for row in ledger_rows),
        "ledger_acked": sum(row[2] for row in ledger_rows),
    }
    report["pass"] = report["unique_observations"] == report["output_rows"] and report["ledger_materialized"] == report["ledger_rows"] and report["ledger_acked"] == report["ledger_rows"]
    print(json.dumps(report, sort_keys=True))
    if not report["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
