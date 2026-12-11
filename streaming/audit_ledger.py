"""Source/output/ACK reconciliation for controlled shadow runs."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any


def summarize_jsonl(path: str | Path) -> dict[str, Any]:
    rows = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    return {
        "rows": len(rows),
        "windows": Counter(row.get("window_minutes") for row in rows),
        "scopes": Counter(row.get("scope") for row in rows),
        "revisions": Counter(row.get("revision") for row in rows),
        "finalized": Counter(row.get("finalized") for row in rows),
        "too_late": sum(row.get("kind") == "TOO_LATE_EVENT" for row in rows),
    }
